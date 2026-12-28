#!/usr/bin/env python3
"""dml_to_quint.py の「人の操作の発行と配送をまとめる」（fuse）のテスト。

既定では、まとめても判定が変わらないとき（人でない actor の自発操作が無く --duplicates でもない）だけまとめる。
--fuse-human は自発操作があっても前提としてまとめ、結果に前提を添える。--no-fuse はまとめない。
生成の形・前提の表示・check() の流れは Quint CLI なしで、判定が同じことは QUINT_BIN と QUINT_TLC があるときだけ
TLC で確かめる。
実行: python3 -m pytest -q scripts/tests/test_dml_to_quint_fuse.py
"""

from __future__ import annotations

import contextlib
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
    FUSE_ASSUMPTION, Model, TlcResult, build, check, describe_trace, main, run_tlc, verdict,
)
from test_dml_to_quint import fake_quint  # noqa: E402


def shop() -> dict:
    """注文（Order）を払ったら在庫（Stock）を出荷する。取り消しと出荷の競合で safety が破れる。
    出荷（Ship）は POLICY も人（倉庫係の手動出荷）も出す。"""
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "客が注文する", "prose": "x"}],
        "aggregates": [
            {"name": "Order", "ctx": "o", "states": ["PLACED", "PAID", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "PLACED", "via": "PlaceOrder"},
                             {"from": "PLACED", "to": "PAID", "via": "PayOrder"},
                             {"from": ["PLACED", "PAID"], "to": "CANCELLED", "via": "CancelOrder"}]},
            {"name": "Stock", "ctx": "o", "initial": "FREE", "states": ["FREE", "SHIPPED"],
             "transitions": [{"from": "FREE", "to": "SHIPPED", "via": "Ship"}]},
        ],
        "scenarios": [
            {"name": "客が注文する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PlaceOrder", "evt": "OrderPlaced",
             "next": "客が支払う"},
            {"name": "客が支払う", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PayOrder", "evt": "OrderPaid",
             "next": "倉庫係が手で出荷する"},
            {"name": "客が取り消す", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "CancelOrder", "evt": "OrderCancelled"},
            {"name": "倉庫係が手で出荷する", "ctx": "o", "actor": "Clerk", "agg": "Stock", "cmd": "Ship", "evt": "StockShipped"},
        ],
        "policies": [{"name": "ShipOnPaid", "ctx": "o", "trg": "OrderPaid", "agg": "Stock", "cmd": "Ship"}],
        "invariants": [
            {"name": "NoShipForCancelled", "kind": "safety",
             "never": [{"agg": "Order", "in": ["CANCELLED"]}, {"agg": "Stock", "in": ["SHIPPED"]}]},
            {"name": "PaidShipped", "kind": "liveness", "when": {"agg": "Order", "in": ["PAID"]},
             "eventually": {"agg": "Stock", "in": ["SHIPPED", "FREE"]}},
        ],
    }


def with_batch(m: dict) -> dict:
    """人でない actor の自発操作（定時バッチが注文を締める）を足す。"""
    m["aggregates"][0]["states"].append("CLOSED")
    m["aggregates"][0]["transitions"].append({"from": "PAID", "to": "CLOSED", "via": "CloseOrder"})
    m["scenarios"].append({"name": "バッチが注文を締める", "ctx": "o", "actor": "Batch", "agg": "Order",
                           "cmd": "CloseOrder", "evt": "OrderClosed"})
    return m


def action_block(q: str, name: str) -> str:
    return q.split(f"action {name} = all {{")[1].split("\n  }")[0]


class ModeTest(unittest.TestCase):
    def test_fused_by_default_when_it_cannot_change_verdicts(self):
        self.assertEqual(Model(shop()).fuse_mode, "exact")

    def test_not_fused_with_a_spontaneous_non_human_scenario_unless_asked(self):
        m = Model(with_batch(shop()))
        self.assertEqual(m.fuse_mode, "off")
        self.assertTrue(any("--fuse-human" in n for n in m.notes))
        self.assertEqual(Model(with_batch(shop()), fuse=True).fuse_mode, "assumed")

    def test_not_fused_with_duplicates_or_no_fuse(self):
        self.assertEqual(Model(shop(), duplicates=True).fuse_mode, "off")
        self.assertEqual(Model(shop(), duplicates=True, fuse=True).fuse_mode, "off")
        self.assertEqual(Model(shop(), fuse=False).fuse_mode, "off")

    def test_policy_absorbed_system_scenarios_do_not_block_fusing(self):
        # 基準の壊れたモデルの System のシナリオは POLICY と同じ CMD なので吸収され、自発操作ではない
        self.assertEqual(Model(build_pattern("a00_base")).fuse_mode, "exact")


class ShapeTest(unittest.TestCase):
    def test_human_only_message_is_issued_and_delivered_in_one_step(self):
        q, gen = build(shop())
        self.assertNotIn("action issue_0_PlaceOrder =", q)
        self.assertNotIn("action deliver_Order_PlaceOrder_0_0 =", q)  # 人だけが出すので単独の配送は無い
        body = action_block(q, "issue_0__deliver_Order_PlaceOrder_0_0")
        self.assertIn('st_Order == "NONE"', body)
        self.assertIn("st_Order' = \"PLACED\"", body)
        self.assertIn("inbox' = inbox", body)  # 配送待ちを通らない
        self.assertIn("autoRan' = Set()", body)
        self.assertIn("issue_0__deliver_Order_PlaceOrder_0_0", gen.groups["env"])
        # 次の手の発行条件（先行 EVT）は残る
        self.assertIn('emitted.contains("OrderPlaced")', action_block(q, "issue_1__deliver_Order_PayOrder_0_0"))

    def test_rejected_human_operations_are_dropped_when_exact(self):
        q, _ = build(shop())
        self.assertNotIn("reject_Order_PayOrder", q)  # 出してすぐ拒否される手は何も変えない

    def test_message_also_sent_by_a_policy_keeps_its_plain_delivery(self):
        q, gen = build(shop())
        self.assertIn("action deliver_Stock_Ship_0_0 =", q)  # POLICY が送った分
        self.assertIn("action reject_Stock_Ship =", q)
        fused = action_block(q, "issue_3__deliver_Stock_Ship_0_0")
        self.assertIn('not(inbox.contains("Stock.Ship"))', fused)  # POLICY の分が配送待ちのあいだは出せない
        self.assertNotIn("inbox.contains(\"Stock.Ship\"),", fused.replace("not(inbox", "x"))

    def test_assumed_mode_keeps_rejections_to_reset_auto_ran(self):
        q, _ = build(with_batch(shop()), fuse=True)
        self.assertIn("action issue_1__reject_Order_PayOrder =", q)
        self.assertIn("auto_4_CloseOrder", q)  # 自発操作は別の手のまま

    def test_no_fuse_keeps_the_separate_shape(self):
        q, _ = build(shop(), fuse=False)
        self.assertIn("action issue_0_PlaceOrder =", q)
        self.assertIn("action deliver_Order_PlaceOrder_0_0 =", q)
        self.assertNotIn("__deliver", q)

    def test_instances_fuse_per_instance(self):
        m = shop()
        m["aggregates"][0]["instances"] = 2
        q, _ = build(m)
        self.assertIn("action issue_0_n1__deliver_Order_PlaceOrder_n1_0_0 =", q)
        self.assertNotIn("action deliver_Order_PlaceOrder_n1_0_0 =", q)


class TraceTest(unittest.TestCase):
    def test_named_fused_step_reads_as_issue_and_delivery(self):
        _, gen = build(shop())
        st0 = {"st_Order": '"NONE"', "st_Stock": '"FREE"', "emitted": "{}", "inbox": "{}", "pend": "{}", "autoRan": "{}"}
        st1 = dict(st0, st_Order='"PLACED"', emitted='{"OrderPlaced"}')
        r = TlcResult(status="violation", elapsed=1, trace=[(None, st0), ("issue_0__deliver_Order_PlaceOrder_0_0", st1)])
        line = describe_trace(r, gen)[0]
        self.assertIn("U が「客が注文する」（Order.PlaceOrder）を出す → すぐ配送 → Order: NONE → PLACED", line)

    def test_scheduler_step_is_explained_from_state_differences(self):
        _, gen = build(shop())
        s = lambda order, stock="FREE", inbox="{}", pend="{}", emitted="{}": {  # noqa: E731
            "st_Order": f'"{order}"', "st_Stock": f'"{stock}"', "inbox": inbox, "pend": pend, "emitted": emitted,
            "autoRan": "{}"}
        r = TlcResult(status="violation", elapsed=1, trace=[
            (None, s("NONE")),
            (None, s("PLACED", emitted='{"OrderPlaced"}')),
            (None, s("PAID", emitted='{"OrderPlaced"}', pend='{"ShipOnPaid"}')),
            (None, s("PAID", emitted='{"OrderPlaced"}', inbox='{"Stock.Ship"}')),
        ])
        text = describe_trace(r, gen)
        self.assertIn("「客が注文する」", text[0])
        self.assertIn("すぐ配送 → Order: NONE → PLACED", text[0])
        self.assertIn("「客が支払う」", text[1])
        self.assertIn("自動処理 ShipOnPaid が発火", text[2])


class ReportTest(unittest.TestCase):
    DONE = 'echo "Model checking completed. No error has been found."\n'

    def run_check(self, m: dict, fuse: bool | None) -> tuple[int, str, object]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        exe = fake_quint(d, self.DONE)
        qnt = d / "m.qnt"
        text, gen = build(m, fuse=fuse)
        qnt.write_text(text, encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = check([str(exe)], qnt, gen, 30, 30, False)
        return rc, buf.getvalue(), gen

    def test_exact_fusing_is_reported_without_a_qualifier(self):
        rc, out, gen = self.run_check(shop(), None)
        self.assertEqual(rc, 0, out)
        self.assertIn("ℹ 人の操作: 出す手と配送を 1 手にまとめて探索", out)
        self.assertIn("総合: 網羅して違反なし — ", out)
        self.assertEqual(gen.check_summary["human_delivery"], "fused")
        self.assertNotIn("assumptions", gen.check_summary)

    def test_assumed_fusing_never_says_verified_without_the_assumption(self):
        rc, out, gen = self.run_check(with_batch(shop()), True)
        self.assertEqual(rc, 0, out)
        self.assertIn("⚠ 前提: 人の操作は出した直後に配送される（--fuse-human）", out)
        for line in out.splitlines():
            if "網羅して違反なし" in line and not line.startswith("⚠ 前提"):
                self.assertIn(FUSE_ASSUMPTION, line)
        s = gen.check_summary
        self.assertEqual(s["human_delivery"], "fused-assumed")
        self.assertEqual(s["assumptions"], [FUSE_ASSUMPTION])
        self.assertIn(FUSE_ASSUMPTION, s["summary"])
        for r in s["invariants"]:
            self.assertIn(FUSE_ASSUMPTION, r["detail"])

    def test_separate_delivery_is_recorded(self):
        _, _, gen = self.run_check(shop(), False)
        self.assertEqual(gen.check_summary["human_delivery"], "separate")

    def test_verdict_qualifier(self):
        r = TlcResult(status="ok", elapsed=3, distinct=10)
        _, gen = build(with_batch(shop()), fuse=True)
        self.assertIn(FUSE_ASSUMPTION, verdict("safety", r, gen))
        _, gen = build(shop())
        self.assertNotIn(FUSE_ASSUMPTION, verdict("safety", r, gen))

    def test_html_banner_shows_the_assumption(self):
        from eventstorming_build import render_invariants
        res = {"overall": "verified", "summary": "網羅して違反なし", "assumptions": [FUSE_ASSUMPTION], "invariants": []}
        html = render_invariants(shop(), {}, res)
        self.assertIn("前提つき", html)
        self.assertIn(FUSE_ASSUMPTION, html)

    def test_cli_flags_conflict(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "m.dml.yaml"
            src.write_text(yaml.safe_dump(shop(), allow_unicode=True), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main([str(src), "--out", str(Path(d) / "m.qnt"), "--fuse-human", "--no-fuse"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([str(src), "--out", str(Path(d) / "m.qnt"), "--no-fuse"]), 0)
            self.assertIn("action issue_0_PlaceOrder =", (Path(d) / "m.qnt").read_text(encoding="utf-8"))


TLC = bool(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"))
SCRIPT = HERE.parent / "dml_to_quint.py"


@unittest.skipUnless(TLC, "QUINT_BIN / QUINT_TLC 未設定のため、まとめの TLC 結合テストは省略")
class FuseTlcTest(unittest.TestCase):
    def test_same_violation_with_fewer_states(self):
        got = {}
        with tempfile.TemporaryDirectory() as d:
            for fuse in (None, False):
                q = Path(d) / f"m{fuse}.qnt"
                text, gen = build(shop(), fuse=fuse)
                q.write_text(text, encoding="utf-8")
                got[fuse] = (run_tlc([os.environ["QUINT_BIN"]], q, "inv_NoShipForCancelled", "step", 120), gen)
        (fused, gen), (sep, _) = got[None], got[False]
        self.assertEqual(fused.status, "violation", fused.log[-1500:])
        self.assertEqual(sep.status, "violation")
        self.assertLess(fused.trace_steps, sep.trace_steps)  # 出す手と配送が 1 手
        text = "\n".join(describe_trace(fused, gen))
        self.assertIn("「客が取り消す」", text)
        self.assertIn("すぐ配送", text)

    def test_verdicts_on_every_broken_pattern_are_the_same_with_and_without_fusing(self):
        """壊れたモデルの全パターンを、既定（まとめられるときはまとめる）/ --no-fuse で --check にかけて判定を比べる
        （切り出し・到達確認・輪の検査を含む。2 並列で約 20 分。FUSE_TEST_JOBS で並列数を変える）。"""
        tmp = tempfile.TemporaryDirectory()
        d = Path(tmp.name)

        def run(name: str, fuse: bool) -> tuple[int, dict | None]:
            src = d / f"{name}.dml.yaml"
            if not src.exists():
                src.write_text(yaml.safe_dump(build_pattern(name), allow_unicode=True), encoding="utf-8")
            sub = d / ("f" if fuse else "n") / name
            sub.mkdir(parents=True, exist_ok=True)
            js = sub / "r.json"
            p = subprocess.run([sys.executable, str(SCRIPT), str(src), "--out", str(sub / f"{name}.qnt"), "--check",
                                "--json", str(js), *([] if fuse else ["--no-fuse"])],
                               capture_output=True, text=True, timeout=1800)
            return p.returncode, json.loads(js.read_text()) if js.exists() else None

        jobs = [(n, f) for n in PATTERNS for f in (True, False)]
        with ThreadPoolExecutor(int(os.environ.get("FUSE_TEST_JOBS", "2"))) as ex:
            got = dict(zip(jobs, ex.map(lambda j: run(*j), jobs)))
        fused = 0
        for name in PATTERNS:
            with self.subTest(name):
                (rc_f, js_f), (rc_n, js_n) = got[(name, True)], got[(name, False)]
                self.assertEqual(rc_f, rc_n)
                if js_n is None:
                    self.assertIsNone(js_f)
                    continue
                fused += js_f.get("human_delivery") == "fused"
                self.assertEqual(js_f["overall"], js_n["overall"])
                self.assertEqual({r["name"]: r["result"] for r in js_f["invariants"]},
                                 {r["name"]: r["result"] for r in js_n["invariants"]})
        self.assertGreater(fused, 40)  # ほとんどのパターンで実際にまとめている
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
