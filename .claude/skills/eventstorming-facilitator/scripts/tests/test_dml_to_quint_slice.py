#!/usr/bin/env python3
"""dml_to_quint.py の「不変条件ごとの切り出し」（cone of influence・Slicer）のテスト。

依存の閉包・生成される写しの形・check() の流れは Quint CLI なしで確かめる。TLC での検査は QUINT_BIN と
QUINT_TLC があるときだけ（既存の test_dml_to_quint.py と同じ流儀）。
実行: python3 -m pytest -q scripts/tests/test_dml_to_quint_slice.py
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from broken_models import PATTERNS, build_pattern  # noqa: E402
from dml_to_quint import (  # noqa: E402
    Gen, Slicer, build, check, cone, cyclic_actions, describe_trace, report_safety, run_tlc,
)
from test_dml_to_quint import fake_quint  # noqa: E402


def chain_model() -> dict:
    """注文（Order）を取り消したのに出荷（Stock）される競合。出荷は支払い（Payment）の EVT から POLICY で起きる。
    メモ（Note）とそのタイマー・出荷の通知は不変条件に関係しない。"""
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "客が注文する", "prose": "x"}],
        "aggregates": [
            {"name": "Order", "ctx": "o", "states": ["PLACED", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "PLACED", "via": "PlaceOrder"},
                             {"from": "PLACED", "to": "CANCELLED", "via": "CancelOrder"}]},
            {"name": "Payment", "ctx": "o", "states": ["CAPTURED"],
             "transitions": [{"from": "NONE", "to": "CAPTURED", "via": "Capture"}]},
            {"name": "Stock", "ctx": "o", "initial": "FREE", "states": ["FREE", "SHIPPED"],
             "transitions": [{"from": "FREE", "to": "SHIPPED", "via": "Ship"}]},
            {"name": "Note", "ctx": "o", "states": ["WRITTEN", "ARCHIVED"],
             "transitions": [{"from": "NONE", "to": "WRITTEN", "via": "WriteNote"},
                             {"from": "WRITTEN", "to": "ARCHIVED", "via": "ArchiveNote"}]},
        ],
        "scenarios": [
            {"name": "客が注文する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PlaceOrder", "evt": "OrderPlaced",
             "next": "客が支払う"},
            {"name": "客が支払う", "ctx": "o", "actor": "U", "agg": "Payment", "cmd": "Capture", "evt": "PaymentCaptured"},
            {"name": "客が取り消す", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "CancelOrder", "evt": "OrderCancelled"},
            {"name": "係がメモを書く", "ctx": "o", "actor": "U", "agg": "Note", "cmd": "WriteNote", "evt": "NoteWritten"},
            {"name": "システムが出荷する", "ctx": "o", "actor": "System", "agg": "Stock", "cmd": "Ship", "evt": "StockShipped"},
        ],
        "policies": [
            {"name": "ShipOnCaptured", "ctx": "o", "trg": "PaymentCaptured", "agg": "Stock", "cmd": "Ship"},
            {"name": "NotifyOnShipped", "ctx": "o", "trg": "StockShipped", "evt": "CustomerNotified"},
            {"name": "ArchiveLater", "ctx": "o", "trg": "NoteWritten", "agg": "Note", "cmd": "ArchiveNote",
             "timer": {"after": "30日", "cancel_on": ["OrderCancelled"]}},
        ],
        "invariants": [
            {"name": "NoShipForCancelled", "kind": "safety",
             "never": [{"agg": "Order", "in": ["CANCELLED"]}, {"agg": "Stock", "in": ["SHIPPED"]}]},
            {"name": "NoteArchived", "kind": "liveness", "when": {"agg": "Note", "in": ["WRITTEN"]},
             "eventually": {"agg": "Note", "in": ["ARCHIVED"]}},
        ],
    }


def sc(m, name):
    return next(s for s in m["scenarios"] if s["name"] == name)


def pol(m, name):
    return next(p for p in m["policies"] if p["name"] == name)


def add_gate(m) -> None:
    """門（Gate）: 人が閉じられる。Stock 以外の誰も読まないので、ふつうは関係しない。"""
    m["aggregates"].append({"name": "Gate", "ctx": "o", "initial": "OPEN", "states": ["OPEN", "CLOSED"],
                            "transitions": [{"from": "OPEN", "to": "CLOSED", "via": "CloseGate"}]})
    m["scenarios"].append({"name": "係が門を閉じる", "ctx": "o", "actor": "U", "agg": "Gate", "cmd": "CloseGate",
                           "evt": "GateClosed"})


class Fixture:
    def __init__(self, m: dict):
        self.d = tempfile.TemporaryDirectory()
        self.qnt = Path(self.d.name) / "m.qnt"
        text, self.gen = build(m)
        self.qnt.write_text(text, encoding="utf-8")
        self.slicer = Slicer(self.gen, self.qnt)

    def info(self, name: str, rel: str | None = None) -> dict:
        rel = rel or ("step" if name in dict(self.gen.safety) else "live")
        return self.slicer.model(rel, self.slicer.props[name])[2]

    def model(self, name: str, rel: str | None = None) -> tuple[Gen, Path]:
        rel = rel or ("step" if name in dict(self.gen.safety) else "live")
        g, q, _ = self.slicer.model(rel, self.slicer.props[name])
        return g, q


class ClosureTest(unittest.TestCase):
    def test_chain_through_another_aggregate_is_kept_and_unrelated_parts_are_dropped(self):
        f = Fixture(chain_model())
        info = f.info("NoShipForCancelled")
        self.assertEqual(info["aggregates"], ["Order", "Payment", "Stock"])  # Payment は POLICY の起点の出し手
        self.assertEqual(info["dropped_aggregates"], ["Note"])
        self.assertEqual(info["policies"], ["ShipOnCaptured"])
        self.assertNotIn("係がメモを書く", info["scenarios"])
        self.assertEqual(info["counts"]["aggregates"], [3, 4])
        self.assertTrue(info["text"].startswith("切り出し: 集約 3/4・シナリオ 4/5・POLICY 1/3（うちタイマー 0/1）"),
                        info["text"])
        # liveness（Note だけ）は Note とそのタイマー。タイマーを取り消す OrderCancelled の出し手（Order）も残す
        info = f.info("NoteArchived")
        self.assertEqual(info["aggregates"], ["Order", "Note"])
        self.assertEqual(info["policies"], ["ArchiveLater"])

    def test_requires_pull_in_the_aggregate_they_read(self):
        m = chain_model()
        add_gate(m)
        self.assertNotIn("Gate", Fixture(m).info("NoShipForCancelled")["aggregates"])
        pol(m, "ShipOnCaptured")["requires"] = [{"agg": "Gate", "in": ["OPEN"]}]
        self.assertIn("Gate", Fixture(m).info("NoShipForCancelled")["aggregates"])

    def test_requires_of_an_absorbed_system_scenario_pull_in_the_aggregate(self):
        # 「システムが出荷する」は POLICY と同じ CMD なので POLICY に吸収され、その requires は配送の前提になる
        m = chain_model()
        add_gate(m)
        sc(m, "システムが出荷する")["requires"] = [{"agg": "Gate", "in": ["OPEN"]}]
        f = Fixture(m)
        self.assertIn("Gate", f.info("NoShipForCancelled")["aggregates"])
        self.assertFalse(any(a.startswith("issue_4_") for a in f.gen.rw))  # 人の操作にはならない

    def test_branch_requires_pull_in_the_aggregate(self):
        m = chain_model()
        add_gate(m)
        s = sc(m, "システムが出荷する")
        del s["evt"]
        s["brs"] = [{"evt": "StockShipped", "to": "SHIPPED", "requires": [{"agg": "Gate", "in": ["OPEN"]}]}]
        self.assertIn("Gate", Fixture(m).info("NoShipForCancelled")["aggregates"])

    def test_timer_cancel_on_pulls_in_the_emitter_of_the_cancelling_event(self):
        m = chain_model()
        add_gate(m)
        p = pol(m, "ShipOnCaptured")
        p["timer"] = {"after": "1日", "cancel_on": ["GateClosed"]}
        f = Fixture(m)
        info = f.info("NoShipForCancelled")
        self.assertIn("Gate", info["aggregates"])
        self.assertIn("係が門を閉じる", info["scenarios"])
        g, q = f.model("NoShipForCancelled")
        self.assertIn('pend.exclude(Set("ShipOnCaptured"))', q.read_text(encoding="utf-8"))  # 取り消しは残る

    def test_next_condition_pulls_in_the_emitter(self):
        # 客が支払う は OrderPlaced の後（next）。OrderPlaced を出す Order の配送が関係する
        m = chain_model()
        m["invariants"] = [{"name": "PaidOnce", "kind": "safety", "never": [{"agg": "Payment", "in": ["CAPTURED"]}]}]
        info = Fixture(m).info("PaidOnce")
        self.assertEqual(info["aggregates"], ["Order", "Payment"])
        self.assertEqual(info["policies"], [])

    def test_every_and_none_read_every_instance(self):
        m = chain_model()
        m["aggregates"].append({"name": "Seat", "ctx": "o", "instances": 2, "initial": "FREE", "states": ["FREE", "TAKEN"],
                                "transitions": [{"from": "FREE", "to": "TAKEN", "via": "TakeSeat"}]})
        m["scenarios"].append({"name": "客が席を取る", "ctx": "o", "actor": "U", "agg": "Seat", "cmd": "TakeSeat",
                               "evt": "SeatTaken"})
        for q in ("every", "none"):
            with self.subTest(q):
                pol(m, "ShipOnCaptured")["requires"] = [{"agg": "Seat", "in": ["TAKEN"], q: True}]
                f = Fixture(m)
                kept, atoms = f.slicer.cone("step", f.slicer.props["NoShipForCancelled"])
                self.assertLessEqual({("st", "st_Seat_0"), ("st", "st_Seat_1")}, atoms)
                self.assertIn("客が席を取る", f.info("NoShipForCancelled")["scenarios"])

    def test_instances_give_one_atom_per_instance(self):
        m = chain_model()
        next(a for a in m["aggregates"] if a["name"] == "Order")["instances"] = 2
        f = Fixture(m)
        self.assertEqual({v for _, v in f.slicer.props["NoShipForCancelled"]},
                         {"st_Order_0", "st_Order_1", "st_Stock"})
        self.assertNotIn("Note", f.info("NoShipForCancelled")["aggregates"])

    def test_spontaneous_non_human_scenario_keeps_every_human_operation_in_liveness_only(self):
        # 人でない actor の自発操作は人の操作のあいだに 1 回（autoRan）。人の操作が数え直すので、liveness では残す
        m = chain_model()
        m["aggregates"].append({"name": "Ledger", "ctx": "o", "initial": "OPEN", "states": ["OPEN", "CLOSED"],
                                "transitions": [{"from": "OPEN", "to": "CLOSED", "via": "CloseLedger"}]})
        m["scenarios"].append({"name": "定時バッチが締める", "ctx": "o", "actor": "Scheduler", "agg": "Ledger",
                               "cmd": "CloseLedger", "evt": "LedgerClosed"})
        m["invariants"] += [
            {"name": "LedgerSafe", "kind": "safety", "never": [{"agg": "Ledger", "in": ["CLOSED"]}]},
            {"name": "LedgerLive", "kind": "liveness", "when": {"agg": "Ledger", "in": ["OPEN"]},
             "eventually": {"agg": "Ledger", "in": ["CLOSED"]}}]
        f = Fixture(m)
        safe, _ = f.slicer.cone("step", f.slicer.props["LedgerSafe"])
        self.assertFalse(any(a in f.gen.groups["env"] for a in safe))
        live, _ = f.slicer.cone("live", f.slicer.props["LedgerLive"])
        self.assertLessEqual(set(f.gen.groups["env"]), live)

    def test_an_endless_cycle_outside_the_cone_is_kept_for_liveness(self):
        # 関係しない自動処理の輪（Tick）は静止を妨げるので、liveness の切り出しには残す（safety では落とす）
        m = chain_model()
        m["scenarios"].append({"name": "システムが時を刻む", "ctx": "o", "actor": "System", "cmd": "Tick", "evt": "Ticked"})
        m["policies"] += [{"name": "TickOnNote", "ctx": "o", "trg": "NoteWritten", "cmd": "Tick"},
                          {"name": "TickOnTicked", "ctx": "o", "trg": "Ticked", "cmd": "Tick"}]
        m["invariants"].append({"name": "OrderLive", "kind": "liveness", "when": {"agg": "Order", "in": ["PLACED"]},
                                "eventually": {"agg": "Order", "in": ["CANCELLED"]}})
        f = Fixture(m)
        self.assertNotIn("TickOnTicked", f.info("NoShipForCancelled")["policies"])
        info = f.info("OrderLive")
        self.assertIn("TickOnTicked", info["policies"])
        self.assertIn("TickOnNote", info["policies"])  # 輪に入る札を足す自動処理と、その起点の Note も
        self.assertIn("Note", info["aggregates"])
        dropped = [a for a in f.slicer.sys_live if a not in f.slicer.cone("live", f.slicer.props["OrderLive"])[0]]
        self.assertEqual(cyclic_actions(f.gen, dropped), set())

    def test_cycle_detection(self):
        f = Fixture(build_pattern("b06_policy_cycle_hides_liveness"))
        cyc = cyclic_actions(f.gen, f.slicer.sys_live)
        self.assertIn("fire_TickOnTicked", cyc)
        self.assertNotIn("fire_ShipOnPaid", cyc)
        self.assertEqual(cyclic_actions(Fixture(build_pattern("a00_base")).gen, f.slicer.sys_live[:0]), set())
        a00 = Fixture(build_pattern("a00_base"))
        self.assertEqual(cyclic_actions(a00.gen, a00.slicer.sys_live), set())

    def test_cone_is_closed(self):
        # 残したアクションのガードが読む原子はすべて残り、落としたアクションは残した原子を書かない
        for name in ("chain", *PATTERNS):
            with self.subTest(name):
                try:
                    f = Fixture(chain_model() if name == "chain" else build_pattern(name))
                except SystemExit:
                    continue
                for rel in ("step", "live"):
                    for inv, prop in f.slicer.props.items():
                        kept, atoms = f.slicer.cone(rel, prop)
                        kinds = {k for k, _ in atoms}
                        for a in f.slicer.universe[rel]:
                            reads, writes = f.gen.rw[a]
                            if a in kept:
                                self.assertLessEqual(reads, atoms, a)
                            else:
                                self.assertFalse(any(w in atoms or (w[1] == "*" and w[0] in kinds) for w in writes), a)


class SliceModuleTest(unittest.TestCase):
    def test_sliced_module_keeps_names_and_drops_unrelated_actions_and_tokens(self):
        f = Fixture(chain_model())
        g, q = f.model("NoShipForCancelled")
        text = q.read_text(encoding="utf-8")
        self.assertNotEqual(q, f.qnt)
        self.assertIn("// 切り出し: 集約 3/4", text)
        self.assertNotIn("DmlLoop", text)  # safety の写しに輪の検査の写しは要らない
        self.assertNotIn("WriteNote", text)
        self.assertNotIn("ArchiveLater", text)  # 落としたタイマーの札は、残した配送からも入れない
        self.assertNotIn("NotifyOnShipped", text)  # 誰も読まない札（通知だけの POLICY）も
        self.assertIn("var st_Note: str", text)  # 変数は残す（値は初期値のまま）。性質の val も全部残る
        self.assertIn("val quiet_NoteArchived", text)
        self.assertLessEqual(set(g.desc), set(f.gen.desc))  # 名前は切り出す前と同じ
        for a in g.desc:
            self.assertEqual(g.desc[a], f.gen.desc[a])
        self.assertEqual(g.slice_info["aggregates"], ["Order", "Payment", "Stock"])
        # 輪の検査用は DmlLoop も書く
        _, lq, _ = f.slicer.model("live", f.slicer.props["NoteArchived"], loop=True)
        self.assertIn("module DmlLoop", lq.read_text(encoding="utf-8"))

    def test_whole_model_is_reused_when_everything_is_relevant(self):
        f = Fixture(build_pattern("a00_base"))
        g, q = f.model("NoShipWithoutPay")
        self.assertIs(g, f.gen)
        self.assertEqual(q, f.qnt)
        self.assertIn("全体が関係する", f.info("NoShipWithoutPay")["text"])

    def test_slices_with_the_same_cone_share_one_module_and_old_slices_are_removed(self):
        m = chain_model()
        m["invariants"].append({"name": "NoShipForCancelled2", "kind": "safety",
                                "never": [{"agg": "Stock", "in": ["SHIPPED"]}, {"agg": "Order", "in": ["CANCELLED"]}]})
        f = Fixture(m)
        groups = f.slicer.groups("step", ["NoShipForCancelled", "NoShipForCancelled2"])
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0][0], ["NoShipForCancelled", "NoShipForCancelled2"])
        stale = f.qnt.parent / "m.slice9.qnt"
        stale.write_text("x", encoding="utf-8")
        Slicer(f.gen, f.qnt)
        self.assertFalse(stale.exists())
        self.assertTrue(Slicer(f.gen, f.qnt, enabled=False).groups("step", ["NoShipForCancelled"])[0][1] is f.gen)

    def test_trace_of_a_sliced_model_reads_with_kept_actions_only(self):
        from dml_to_quint import TlcResult
        f = Fixture(chain_model())
        g, _ = f.model("NoShipForCancelled")
        st0 = {"st_Order": '"NONE"', "st_Payment": '"NONE"', "st_Stock": '"FREE"', "st_Note": '"NONE"',
               "emitted": "{}", "inbox": "{}", "pend": "{}", "autoRan": "{}"}
        st1 = dict(st0, inbox='{"Order.PlaceOrder"}')
        res = TlcResult(status="violation", elapsed=1, trace=[(None, st0), ("issue_0_PlaceOrder", st1)])
        self.assertIn("客が注文する", "\n".join(describe_trace(res, g)))


class CheckFlowTest(unittest.TestCase):
    DONE = ('[[ "$*" == *unreach_* ]] && { echo "Error: Invariant q_inv is violated."; exit 1; }\n'
            'echo "Model checking completed. No error has been found."\n')

    def run_check(self, m: dict, slicing: bool = True) -> tuple[int, str, list[str], Gen, Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        log = d / "calls"
        exe = fake_quint(d, f'echo "$@" >> {log}\n' + self.DONE)
        qnt = d / "out" / "m.qnt"
        qnt.parent.mkdir()
        text, gen = build(m)
        qnt.write_text(text, encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = check([str(exe)], qnt, gen, 30, 30, True, slicing=slicing)
        return rc, buf.getvalue(), log.read_text().splitlines(), gen, qnt

    def test_each_invariant_is_checked_on_its_slice_and_recorded(self):
        rc, out, calls, gen, qnt = self.run_check(chain_model())
        self.assertEqual(rc, 0, out)
        self.assertIn("切り出し: 集約 3/4", out)
        safety = [c for c in calls if "--step=step " in c + " " and "unreach" not in c]
        self.assertEqual(len(safety), 1)
        self.assertIn("m.slice", safety[0])
        self.assertIn("--invariant=allInvariants", safety[0])  # 種類の不変条件が 1 組にまとまるなら全体の名前
        rows = {r["name"]: r for r in gen.check_summary["invariants"]}
        self.assertEqual(rows["NoShipForCancelled"]["slice"]["aggregates"], ["Order", "Payment", "Stock"])
        self.assertIn("切り出し", rows["NoteArchived"]["slice"]["text"])
        self.assertTrue(gen.check_summary["slicing"])
        loop = [c for c in calls if "noSysLoop" in c]
        self.assertEqual(len(loop), 1)
        self.assertIn("m.slice", loop[0])

    def test_groups_with_different_slices_are_checked_separately(self):
        m = chain_model()
        m["invariants"].append({"name": "PaidOnce", "kind": "safety", "never": [{"agg": "Payment", "in": ["CAPTURED"]}]})
        rc, out, calls, gen, _ = self.run_check(m)
        safety = [c for c in calls if "--step=step " in c + " " and "unreach" not in c]
        self.assertEqual(len(safety), 2)
        self.assertIn("--invariant=inv_NoShipForCancelled", " ".join(safety))
        self.assertIn("--invariant=inv_PaidOnce", " ".join(safety))
        self.assertIn("safety［PaidOnce］", out)

    def test_no_slice_checks_the_whole_model(self):
        rc, out, calls, gen, qnt = self.run_check(chain_model(), slicing=False)
        self.assertNotIn("切り出し", out)
        self.assertFalse(any("slice" in c for c in calls))
        self.assertTrue(any("--invariant=allInvariants" in c and str(qnt) in c for c in calls))
        self.assertFalse(gen.check_summary["slicing"])
        self.assertNotIn("slice", gen.check_summary["invariants"][0])


class HtmlTest(unittest.TestCase):
    def test_slice_is_shown_on_the_invariant_card(self):
        from eventstorming_build import render_invariants
        m = chain_model()
        res = {"overall": "verified", "invariants": [
            {"name": "NoShipForCancelled", "kind": "safety", "result": "ok", "detail": "",
             "slice": {"text": "切り出し: 集約 3/4・シナリオ 4/5・POLICY 1/3"}}]}
        html = render_invariants(m, {}, res)
        self.assertIn("切り出し: 集約 3/4", html)


TLC = bool(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"))
SCRIPT = HERE.parent / "dml_to_quint.py"


@unittest.skipUnless(TLC, "QUINT_BIN / QUINT_TLC 未設定のため、切り出しの TLC 結合テストは省略")
class SliceTlcTest(unittest.TestCase):
    def test_violation_through_another_aggregate_is_still_found(self):
        f = Fixture(chain_model())
        g, q = f.model("NoShipForCancelled")
        r = run_tlc([os.environ["QUINT_BIN"]], q, "inv_NoShipForCancelled", "step", 120)
        self.assertEqual(r.status, "violation", r.log[-1500:])
        text = "\n".join(report_safety(r, g))
        self.assertIn("NoShipForCancelled", text)
        self.assertIn("客が支払う", text)  # 支払い（別の集約）を経由する連鎖
        self.assertIn("ShipOnCaptured", text)
        self.assertNotIn("メモ", text)  # 落とした操作は出てこない
        full = run_tlc([os.environ["QUINT_BIN"]], f.qnt, "inv_NoShipForCancelled", "step", 120)
        self.assertEqual(full.status, "violation")
        self.assertLess(r.distinct, full.distinct)  # 状態が減る

    def test_verdicts_on_every_broken_pattern_are_the_same_with_and_without_slicing(self):
        """壊れたモデルの全パターンを、切り出しあり / --no-slice で --check にかけて判定を比べる
        （到達確認・輪の検査を含む。3 並列で約 20 分。SLICE_TEST_JOBS で並列数を変える）。"""
        tmp = tempfile.TemporaryDirectory()
        d = Path(tmp.name)

        def run(name: str, slicing: bool) -> tuple[int, dict | None]:
            src = d / f"{name}.dml.yaml"
            if not src.exists():
                src.write_text(yaml.safe_dump(build_pattern(name), allow_unicode=True), encoding="utf-8")
            sub = d / ("s" if slicing else "n") / name
            sub.mkdir(parents=True, exist_ok=True)
            js = sub / "r.json"
            p = subprocess.run([sys.executable, str(SCRIPT), str(src), "--out", str(sub / f"{name}.qnt"), "--check",
                                "--json", str(js), *([] if slicing else ["--no-slice"])],
                               capture_output=True, text=True, timeout=1800)
            return p.returncode, json.loads(js.read_text()) if js.exists() else None

        jobs = [(n, s) for n in PATTERNS for s in (True, False)]
        with ThreadPoolExecutor(int(os.environ.get("SLICE_TEST_JOBS", "3"))) as ex:
            got = dict(zip(jobs, ex.map(lambda j: run(*j), jobs)))
        for name in PATTERNS:
            with self.subTest(name):
                (rc_s, js_s), (rc_n, js_n) = got[(name, True)], got[(name, False)]
                self.assertEqual(rc_s, rc_n)
                if js_n is None:
                    self.assertIsNone(js_s)
                    continue
                self.assertEqual(js_s["overall"], js_n["overall"])
                self.assertEqual({r["name"]: r["result"] for r in js_s["invariants"]},
                                 {r["name"]: r["result"] for r in js_n["invariants"]})
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
