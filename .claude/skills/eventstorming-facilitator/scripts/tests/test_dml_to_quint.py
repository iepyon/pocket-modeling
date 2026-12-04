#!/usr/bin/env python3
"""dml_to_quint.py と invariant_refs の単体テスト。

依存は stdlib + pyyaml。Quint CLI は無くても動く（QUINT_BIN があれば結合テストも走る）。
実行: python3 scripts/tests/test_dml_to_quint.py
"""

from __future__ import annotations

import contextlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dml_filters.checks import invariant_refs  # noqa: E402
from dml_to_quint import (  # noqa: E402
    EXIT_INCOMPLETE, MODULE, build, check, find_quint, generate, main, parse_tlc, report_safety, run_sim, run_tlc,
    verdict,
)


def model(**kw):
    base = {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "注文する", "prose": "x"}],
        "aggregates": [
            {"name": "Order", "ctx": "o", "states": ["PLACED", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "PLACED", "via": "PlaceOrder"},
                             {"from": "PLACED", "to": "CANCELLED", "via": "CancelOrder"}]},
            {"name": "Stock", "ctx": "s", "states": ["FREE", "RESERVED"],
             "transitions": [{"from": "NONE", "to": "FREE", "via": "OpenStock"},
                             {"from": "FREE", "to": "RESERVED", "via": "Reserve"}]},
        ],
        "scenarios": [
            {"name": "注文する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "PlaceOrder", "evt": "OrderPlaced"},
            {"name": "在庫を登録する", "ctx": "s", "actor": "U", "agg": "Stock", "cmd": "OpenStock", "evt": "StockOpened"},
            {"name": "在庫を引き当てる", "ctx": "s", "actor": "System", "agg": "Stock", "cmd": "Reserve", "evt": "Reserved"},
        ],
        "policies": [
            {"name": "ReserveOnPlaced", "ctx": "s", "trg": "OrderPlaced", "cmd": "Reserve", "agg": "Stock"},
        ],
    }
    base.update(kw)
    return base


class GenerateTest(unittest.TestCase):
    def test_structure_and_initial_states(self):
        q = generate(model())
        self.assertIn(f"module {MODULE} {{", q)
        self.assertIn("var st_Order: str", q)
        self.assertIn("st_Order' = \"NONE\"", q)  # NONE から出る遷移があれば初期は NONE
        self.assertIn("action step = any {", q)

    def test_policy_fires_after_trigger_and_sends_message(self):
        q = generate(model())
        # トリガー EVT の発行で pend に入り、発火で pend から出て cmd を送る
        self.assertIn('pend\' = pend.union(Set("ReserveOnPlaced"))', q)
        self.assertIn('pend.contains("ReserveOnPlaced")', q)
        self.assertIn('pend\' = pend.exclude(Set("ReserveOnPlaced"))', q)
        self.assertIn('inbox.union(Set("Stock.Reserve"))', q)
        self.assertNotIn('fired.contains("ReserveOnPlaced")', q)  # 1 回きりの発火ではない

    def test_all_mode_policy_fires_when_every_event_token_is_pending(self):
        m = model()
        m["policies"].append({"name": "ReserveWhenBoth", "ctx": "s", "agg": "Stock", "cmd": "Reserve",
                              "trgs": {"evts": ["OrderPlaced", "StockOpened"], "mode": "all"}})
        q = generate(m)
        # EVT ごとの札を pend に入れ、すべて揃ったら発火して札を取り除く（2 周目にも発火する）
        self.assertIn('pend.union(Set("ReserveOnPlaced", "ReserveWhenBoth@OrderPlaced"))', q)
        self.assertIn('pend.union(Set("ReserveWhenBoth@StockOpened"))', q)
        self.assertIn('pend.contains("ReserveWhenBoth@OrderPlaced"), pend.contains("ReserveWhenBoth@StockOpened")', q)
        self.assertIn('pend.exclude(Set("ReserveWhenBoth@OrderPlaced", "ReserveWhenBoth@StockOpened"))', q)
        self.assertNotIn("fired", q)

    def test_any_mode_policy_uses_pend_for_each_event(self):
        m = model()
        m["policies"].append({"name": "ReserveOnEither", "ctx": "s", "agg": "Stock", "cmd": "Reserve",
                              "trgs": {"evts": ["OrderPlaced", "StockOpened"], "mode": "any"}})
        q = generate(m)
        self.assertIn('pend.union(Set("ReserveOnEither", "ReserveOnPlaced"))', q)  # OrderPlaced の配送
        self.assertIn('pend.union(Set("ReserveOnEither"))', q)  # StockOpened の配送

    def test_policy_driven_scenario_has_no_user_issue_action(self):
        q = generate(model())
        self.assertIn("issue_0_PlaceOrder", q)       # entry は利用者が発行できる
        self.assertNotRegex(q, r"action issue_\d+_Reserve")  # POLICY 駆動の cmd は利用者から発行しない

    def test_reject_when_state_mismatch(self):
        q = generate(model())
        self.assertIn("action reject_Stock_Reserve", q)
        self.assertIn('st_Stock != "FREE"', q)

    def test_duplicates_keep_message_in_inbox(self):
        self.assertIn("inbox.exclude(", generate(model()))
        self.assertNotIn("inbox.exclude(", generate(model(), duplicates=True))

    def test_safety_and_liveness_properties(self):
        invs = [
            {"name": "NoCancelledReserved", "kind": "safety",
             "never": [{"agg": "Order", "in": ["CANCELLED"]}, {"agg": "Stock", "in": ["RESERVED"]}]},
            {"name": "CancelFrees", "kind": "liveness",
             "when": {"agg": "Order", "in": ["CANCELLED"]}, "eventually": {"agg": "Stock", "in": ["FREE"]}},
        ]
        q = generate(model(invariants=invs))
        self.assertIn("val inv_NoCancelledReserved = not(and {", q)
        self.assertNotIn("temporal live_", q)  # LTL は出さない（quiescence 検査のみ）
        self.assertIn("val allInvariants = and { inv_NoCancelledReserved }", q)
        self.assertIn("val quiet_CancelFrees = not(sysEnabled) implies", q)
        self.assertIn("val allQuiescent = and { quiet_CancelFrees }", q)
        self.assertIn("action stepLive = any {", q)
        # 到達確認: never の各条件と liveness の when（eventually は含めない）
        self.assertIn('val unreach_0 = not((st_Order == "CANCELLED"))', q)
        self.assertIn('val unreach_1 = not((st_Stock == "RESERVED"))', q)
        self.assertNotIn('not((st_Stock == "FREE"))', q)

    def test_unknown_agg_in_invariant_exits(self):
        invs = [{"name": "X", "kind": "safety", "never": [{"agg": "Ghost", "in": ["A"]}]}]
        with self.assertRaises(SystemExit):
            generate(model(invariants=invs))

    def test_brs_events_pair_with_transition_groups(self):
        m = model()
        m["aggregates"][0]["transitions"].append({"from": "PLACED", "to": "PLACED", "via": "Confirm"})
        m["scenarios"].append({"name": "確認する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "Confirm",
                               "brs": [{"evt": "Confirmed"}, {"evt": "NotConfirmed"}]})
        q = generate(m)
        self.assertIn('Set("Confirmed")', q)
        self.assertIn("deliver_Order_Confirm_noop_0", q)  # 余る brs は状態不変で EVT のみ


class RequiresTest(unittest.TestCase):
    def with_requires(self):
        m = model()
        m["scenarios"][2]["requires"] = [{"agg": "Order", "in": ["PLACED"]}]  # 在庫を引き当てる
        m["policies"][0]["requires"] = [{"agg": "Order", "in": ["PLACED"]}]
        return m

    def test_requires_guards_delivery_and_rejects_otherwise(self):
        q = generate(self.with_requires())
        self.assertIn('(st_Order == "PLACED")', q)  # 配送の前提
        self.assertIn("reject_Stock_Reserve", q)
        self.assertRegex(q, r"or \{ and \{ st_Stock != \"FREE\" \}, not\(and \{ \(st_Order == \"PLACED\"\) \}\) \}")

    def test_requires_only_on_one_sender_is_not_applied_to_the_other(self):
        # 指摘: scenario にだけある前提を policy が出すメッセージの配送にもかけていた（条件が強くなり、違反を見逃す）
        m = self.with_requires()
        del m["policies"][0]["requires"]
        q, gen = build(m)
        self.assertNotIn('(st_Order == "PLACED")', q)
        self.assertNotIn("not(and {", q)  # 前提による拒否も無い
        self.assertTrue(any("Stock.Reserve" in w and "requires が違う" in w for w in gen.m.warnings))

    def test_requires_common_part_is_kept_when_senders_differ(self):
        m = self.with_requires()
        m["scenarios"][2]["requires"].append({"agg": "Stock", "in": ["FREE"]})  # 片方にだけある前提
        q, gen = build(m)
        self.assertIn('(st_Order == "PLACED")', q)  # 共通の前提は残る
        self.assertNotIn('not(and { (st_Order == "PLACED"), (st_Stock == "FREE") })', q)
        self.assertEqual(len([w for w in gen.m.warnings if "requires が違う" in w]), 1)

    def test_same_requires_on_every_sender_does_not_warn(self):
        _, gen = build(self.with_requires())
        self.assertEqual(gen.m.warnings, [])

    def test_requires_refs_are_checked(self):
        m = self.with_requires()
        m["scenarios"][2]["requires"] = [{"agg": "Ghost", "in": ["X"]}]
        paths = [f.path for f in invariant_refs(m)]
        self.assertEqual(paths, ["scenarios[2].requires[0].agg"])


class InvariantRefsTest(unittest.TestCase):
    def test_clean_and_findings(self):
        good = [{"name": "I", "kind": "safety", "never": [{"agg": "Order", "in": ["PLACED"]}]}]
        self.assertEqual(invariant_refs(model(invariants=good)), [])
        bad = [
            {"name": "I1", "kind": "safety", "never": [{"agg": "Ghost", "in": ["A"]}]},
            {"name": "I2", "kind": "liveness", "when": {"agg": "Order", "in": ["NOPE"]},
             "eventually": {"agg": "Stock", "in": ["FREE"]}},
        ]
        paths = [f.path for f in invariant_refs(model(invariants=bad))]
        self.assertEqual(paths, ["invariants[0].never[0].agg", "invariants[1].when.in"])


def decide_model(brs):
    """1 つの遷移が複数の遷移先を持つ（ESCALATED → APPROVED / REJECTED）形。"""
    m = model()
    m["aggregates"].append({"name": "Case", "ctx": "c", "states": ["ESCALATED", "APPROVED", "REJECTED"],
                            "transitions": [{"from": "NONE", "to": "ESCALATED", "via": "Escalate"},
                                            {"from": "ESCALATED", "to": ["APPROVED", "REJECTED"], "via": "Decide"}]})
    m["scenarios"] += [
        {"name": "上げる", "ctx": "c", "actor": "U", "agg": "Case", "cmd": "Escalate", "evt": "Escalated"},
        {"name": "決める", "ctx": "c", "actor": "U", "agg": "Case", "cmd": "Decide", "brs": brs},
    ]
    return m


def deliver_lines(q, base):
    """deliver_<base>_* アクションの (遷移先, 発行 EVT の集合) を返す。"""
    import re
    out = []
    for m in re.finditer(rf"action deliver_{base}_\d+_\d+(?:_\d+)? = all \{{(.*?)\n  \}}", q, re.S):
        body = m.group(1)
        to = re.search(r"st_Case' = \"(\w+)\"", body).group(1)
        evts = set(re.findall(r'"(\w+)"', re.search(r"emitted' = (.*)", body).group(1)))
        out.append((to, evts))
    return sorted(out, key=lambda x: (x[0], sorted(x[1])))


class BranchPairingTest(unittest.TestCase):
    def test_multi_target_transition_pairs_each_target_in_order(self):
        # 旧実装の不具合: 1 つの遷移に複数の to があると、全遷移先が brs[0] の EVT になっていた
        q, gen = build(decide_model([{"evt": "Approved"}, {"evt": "Rejected"}]))
        self.assertEqual(deliver_lines(q, "Case_Decide"),
                         [("APPROVED", {"Approved"}), ("REJECTED", {"Rejected"})])
        self.assertTrue(any("出現順で対応づけました" in w for w in gen.m.warnings))

    def test_single_target_with_several_branches_warns_about_the_guess(self):
        # 指摘: 遷移先が 1 つだと、分岐が 2 つ以上あっても黙って「先頭の分岐 = 遷移」と決めていた
        # （失敗の分岐を先に書くと、失敗の EVT が遷移の側に割り当たる）
        m = decide_model([{"evt": "DecisionFailed"}, {"evt": "Approved"}])
        m["aggregates"][-1]["transitions"][1]["to"] = "APPROVED"
        q, gen = build(m)
        self.assertEqual(deliver_lines(q, "Case_Decide"), [("APPROVED", {"DecisionFailed"})])
        w = [w for w in gen.m.warnings if "Case.Decide" in w]
        self.assertEqual(len(w), 1)
        self.assertIn("APPROVED→DecisionFailed", w[0])
        self.assertIn("状態不変: Approved", w[0])

    def test_single_target_with_single_branch_does_not_warn(self):
        m = decide_model([{"evt": "Approved"}])
        m["aggregates"][-1]["transitions"][1]["to"] = "APPROVED"
        _, gen = build(m)
        self.assertEqual(gen.m.warnings, [])

    def test_explicit_to_wins_over_order(self):
        brs = [{"evt": "Rejected", "to": "REJECTED"}, {"evt": "Approved", "to": "APPROVED"}]
        q, gen = build(decide_model(brs))
        self.assertEqual(deliver_lines(q, "Case_Decide"),
                         [("APPROVED", {"Approved"}), ("REJECTED", {"Rejected"})])
        self.assertEqual(gen.m.warnings, [])

    def test_explicit_to_branch_without_to_is_noop(self):
        brs = [{"evt": "Approved", "to": "APPROVED"}, {"evt": "Rejected", "to": "REJECTED"}, {"evt": "Deferred"}]
        q, _ = build(decide_model(brs))
        self.assertIn("action deliver_Case_Decide_noop_0", q)
        self.assertIn('Set("Deferred")', q)

    def test_explicit_to_unknown_state_warns(self):
        brs = [{"evt": "Approved", "to": "APPROVED"}, {"evt": "Rejected", "to": "GONE"}]
        _, gen = build(decide_model(brs))
        self.assertTrue(any("GONE" in w for w in gen.m.warnings))
        self.assertTrue(any("REJECTED に対応する分岐" in w for w in gen.m.warnings))

    def test_fewer_branches_than_targets_overapproximates_with_warning(self):
        m = decide_model([{"evt": "Decided"}])
        m["aggregates"][-1]["states"].append("RETURNED")
        m["aggregates"][-1]["transitions"][1]["to"] = ["APPROVED", "REJECTED", "RETURNED"]
        m["scenarios"][-1]["brs"] = [{"evt": "Approved"}, {"evt": "Rejected"}]
        q, gen = build(m)
        lines = deliver_lines(q, "Case_Decide")
        self.assertEqual(len(lines), 6)  # 3 遷移先 × 2 分岐 EVT（非決定）
        self.assertTrue(any("過大近似" in w or "起きうる扱い" in w for w in gen.m.warnings))

    def test_action_descriptions_for_trace_summary(self):
        _, gen = build(decide_model([{"evt": "Approved"}, {"evt": "Rejected"}]))
        self.assertIn("Case.Decide を配送 → Case: ESCALATED → APPROVED（Approved）", gen.desc.values())
        self.assertTrue(any(d.startswith("U が「注文する」") for d in gen.desc.values()))
        self.assertTrue(any(d.startswith("自動処理 ReserveOnPlaced が発火") for d in gen.desc.values()))


TLC_VIOLATION = """Error: Invariant q_inv is violated.
Error: The behavior up to this point is:
State 1: <Initial predicate>
/\\ st_Order = "NONE"
/\\ inbox = {}

State 2: <issue_0_PlaceOrder line 1, col 1 to line 2, col 2 of module DmlModel>
/\\ st_Order = "NONE"
/\\ inbox = { "Order.PlaceOrder",
  "Stock.Reserve" }

State 3: <deliver_Order_PlaceOrder_0_0 line 1, col 1 to line 2, col 2 of module DmlModel>
/\\ st_Order = "CANCELLED"
/\\ inbox = {"Stock.Reserve"}

Progress(3) at 2026-12-04 00:00:00: 10 states generated, 7 distinct states found, 0 states left on queue.
[violation] Found an issue (100ms).
"""


class ParseTlcTest(unittest.TestCase):
    def test_violation_trace(self):
        r = parse_tlc(TLC_VIOLATION, False, 1.0)
        self.assertEqual(r.status, "violation")
        self.assertEqual([a for a, _ in r.trace], [None, "issue_0_PlaceOrder", "deliver_Order_PlaceOrder_0_0"])
        self.assertIn('"Stock.Reserve"', r.trace[1][1]["inbox"])  # 複数行の値をつなぐ
        self.assertEqual((r.depth, r.distinct), (3, 7))

    def test_loop_and_stuttering(self):
        lasso = TLC_VIOLATION.replace("Progress", "Back to state 2: <x line 1>\nProgress")
        self.assertEqual(parse_tlc(lasso, False, 1.0).loop_to, 1)
        stut = TLC_VIOLATION.replace("Progress", "State 4: Stuttering\nProgress")
        self.assertEqual(parse_tlc(stut, False, 1.0).loop_to, 2)

    def test_initial_state_violation(self):
        out = 'Error: Invariant q_inv is violated by the initial state:\nst_Order = "NONE"\n\nFinished\n'
        r = parse_tlc(out, False, 1.0)
        self.assertEqual((r.status, len(r.trace)), ("violation", 1))
        self.assertEqual(r.trace[0][1]["st_Order"], '"NONE"')

    def test_completed_and_timeout(self):
        done = "Model checking completed. No error has been found.\n1,234 distinct states found"
        self.assertEqual(parse_tlc(done, False, 1.0).status, "ok")
        self.assertEqual(parse_tlc(done, False, 1.0).distinct, 1234)
        part = "Progress(26) at x: 5 states generated, 4,314,589 distinct states found, 9 states left"
        r = parse_tlc(part, True, 75.0)
        self.assertEqual((r.status, r.depth, r.distinct), ("timeout", 26, 4314589))

    def test_timeout_claims_fewer_steps_than_the_progress_depth(self):
        # 指摘: Progress(N) の N は生成途中の段（初期状態が 1 段目）なのに、N-1 手まで網羅と報告していた
        part = "Progress(27) at x: 5 states generated, 4,514,633 distinct states found, 1,588,535 states left on queue."
        r = parse_tlc(part, True, 75.0)
        self.assertEqual(r.explored_steps, 24)
        self.assertIn("24 手までのすべての経路で違反なし", verdict("safety", r))
        for shallow in (1, 2, 3):  # 言い切れる手数が無いときは数字を出さない
            r = parse_tlc(f"Progress({shallow}) at x: 1 states generated, 1 distinct states found", True, 1.0)
            self.assertIsNone(r.explored_steps)
            self.assertIn("判定なし", verdict("safety", r))

    def test_report_names_broken_invariant(self):
        invs = [{"name": "NoCancelledReserved", "kind": "safety",
                 "never": [{"agg": "Order", "in": ["CANCELLED"]}, {"agg": "Stock", "in": ["RESERVED"]}]},
                {"name": "NeverCancelled", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        _, gen = build(model(invariants=invs))
        text = "\n".join(report_safety(parse_tlc(TLC_VIOLATION, False, 1.0), gen))
        self.assertIn("破れた不変条件: NeverCancelled", text)
        self.assertNotIn("NoCancelledReserved", text.splitlines()[0])
        self.assertIn("U が「注文する」（Order.PlaceOrder）を出す", text)
        self.assertIn("配送待ち: Stock.Reserve", text)


def fake_quint(d: Path, body: str) -> Path:
    """引数を無視して body を実行する偽の quint（プロセス処理の検査用）。"""
    exe = d / "bin" / "quint"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text("#!/bin/bash\n" + body, encoding="utf-8")
    exe.chmod(0o755)
    return exe


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # ゾンビ（回収待ち）は止まっている
    try:
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return False


PROGRESS = 'echo "Progress(5) at x: 10 states generated, 7 distinct states found, 1 states left on queue."\n'


class ProcessHandlingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.qnt = self.d / "out" / "m.qnt"
        self.qnt.parent.mkdir()
        self.qnt.write_text("module DmlModel {}", encoding="utf-8")
        self.cwd = os.getcwd()
        self.env = os.environ.get("QUINT_BIN")

    def tearDown(self):
        os.chdir(self.cwd)
        if self.env is None:
            os.environ.pop("QUINT_BIN", None)
        else:
            os.environ["QUINT_BIN"] = self.env
        self.tmp.cleanup()

    def test_relative_quint_bin_is_made_absolute(self):
        # 指摘: cwd を dist/verify に移して起動するので、相対パスの QUINT_BIN が FileNotFoundError になっていた
        fake_quint(self.d, PROGRESS + 'echo "Model checking completed. No error has been found."\n')
        os.chdir(self.d)
        os.environ["QUINT_BIN"] = "bin/quint"
        quint = find_quint()
        self.assertTrue(os.path.isabs(quint[0]))
        self.assertEqual(run_tlc(quint, self.qnt, "inv", "step", 30).status, "ok")

    def test_timeout_with_grandchild_holding_the_pipe(self):
        # 指摘: 孫がプロセスグループの外でパイプを握ると、communicate が 2 回とも打ち切られて out が未定義になっていた
        pidfile = self.d / "grandchild"
        exe = fake_quint(self.d, PROGRESS + f'setsid sleep 30 & echo $! > {pidfile}\nexec sleep 30\n')
        try:
            r = run_tlc([str(exe)], self.qnt, "inv", "step", timeout=0.3, grace=0.3)
            self.assertEqual((r.status, r.depth), ("timeout", 5))  # 途中までの出力から深さを読む
        finally:
            if pidfile.exists():
                os.kill(int(pidfile.read_text()), signal.SIGKILL)

    def test_ctrl_c_stops_the_process_group(self):
        # 指摘: 子は別セッションなので端末の Ctrl-C が届かず、中断すると JVM が残っていた
        pidfile = self.d / "child"
        exe = fake_quint(self.d, f"echo $$ > {pidfile}\nsleep 30 &\necho $! >> {pidfile}\nwait\n")

        def interrupt(*_):
            raise KeyboardInterrupt

        old = signal.signal(signal.SIGALRM, interrupt)
        signal.setitimer(signal.ITIMER_REAL, 0.3)
        try:
            with self.assertRaises(KeyboardInterrupt):
                run_tlc([str(exe)], self.qnt, "inv", "step", timeout=30, grace=2)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
        time.sleep(0.2)
        pids = [int(x) for x in pidfile.read_text().split()]
        self.assertEqual(len(pids), 2)
        self.assertFalse(any(alive(pid) for pid in pids))

    LIVE = [{"name": "L", "kind": "liveness", "when": {"agg": "Order", "in": ["PLACED"]},
             "eventually": {"agg": "Stock", "in": ["RESERVED"]}}]
    DONE = 'echo "Model checking completed. No error has been found."\n'

    def run_check(self, body: str, duplicates: bool = False, invariants=None, **kw) -> tuple[int, str, list[str]]:
        log = self.d / "calls"
        exe = fake_quint(self.d, f'echo "$@" >> {log}\n' + body)
        _, gen = build(model(invariants=self.LIVE if invariants is None else invariants), duplicates)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = check([str(exe)], self.qnt, gen, kw.get("timeout", 30), kw.get("reach_timeout", 30), True)
        return rc, buf.getvalue(), log.read_text().splitlines() if log.exists() else []

    def test_check_runs_liveness_normally(self):
        rc, out, calls = self.run_check(self.DONE)
        self.assertEqual(rc, 0)
        self.assertEqual(len([c for c in calls if "--step=stepLive" in c]), 1)
        self.assertIn("liveness（静止検査）: 網羅して違反なし", out)

    def test_check_does_not_claim_liveness_with_duplicates(self):
        # 指摘: --duplicates では配送がいつまでも可能で静止状態が無く、静止検査は必ず通る。
        # それを「網羅して違反なし」と報告していた
        rc, out, calls = self.run_check(self.DONE, duplicates=True)
        self.assertEqual([c for c in calls if "stepLive" in c or "allQuiescent" in c], [])
        self.assertIn("liveness: 未検査", out)
        self.assertNotIn("liveness（静止検査）: 網羅して違反なし", out)
        self.assertTrue(any("--invariant=allInvariants" in c for c in calls))  # safety は検査する

    def test_duplicates_without_liveness_says_nothing_about_it(self):
        safety = [{"name": "S", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        _, out, _ = self.run_check(self.DONE, duplicates=True, invariants=safety)
        self.assertNotIn("未検査", out)

    def test_check_timeout_is_not_reported_as_clean(self):
        # 指摘: 打ち切りでも終了コード 0 で、呼び出し側から「網羅して違反なし」と区別できなかった
        rc, out, _ = self.run_check(PROGRESS + "exec sleep 30\n", timeout=0.3, reach_timeout=0.3)
        self.assertEqual(rc, EXIT_INCOMPLETE)
        self.assertIn("打ち切り", out)
        self.assertNotIn("網羅して違反なし", out)

    def test_check_unconfirmed_reach_is_not_reported_as_clean(self):
        body = '[[ "$*" == *unreach_* ]] && exec sleep 30\n' + self.DONE
        rc, out, _ = self.run_check(body, reach_timeout=0.3)
        self.assertEqual(rc, EXIT_INCOMPLETE)
        self.assertIn("未確認", out)

    def test_check_violation_wins_over_incomplete(self):
        body = ('[[ "$*" == *stepLive* ]] && exec sleep 30\n'
                'echo "Error: Invariant q_inv is violated."\n')
        rc, _, _ = self.run_check(body, timeout=0.3, reach_timeout=0.3)
        self.assertEqual(rc, 1)

    def test_main_run_skips_liveness_with_duplicates(self):
        import yaml
        src = self.d / "m.dml.yaml"
        src.write_text(yaml.safe_dump(model(invariants=self.LIVE), allow_unicode=True), encoding="utf-8")
        log = self.d / "calls"
        exe = fake_quint(self.d, f'echo "$@" >> {log}\necho "[ok] No violation found"\n')
        os.environ["QUINT_BIN"] = str(exe)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([str(src), "--out", str(self.qnt), "--run", "--backend=typescript", "--duplicates"])
        self.assertEqual(rc, 0)
        self.assertEqual([c for c in log.read_text().splitlines() if "stepLive" in c], [])
        self.assertIn("liveness: 未検査", buf.getvalue())

    def test_unparsed_trace_reports_unknown_steps(self):
        r = parse_tlc("Error: Invariant q_inv is violated.\n(書式の変わった出力)\n", False, 1.0)
        self.assertEqual((r.status, r.trace), ("violation", []))
        self.assertIn("手数は読み取れず", verdict("safety", r))
        self.assertNotIn("-1", verdict("safety", r))

    def run_sim_with(self, body: str) -> tuple[int, list[str]]:
        log = self.d / "calls"
        exe = fake_quint(self.d, f'echo "$@" >> {log}\n' + body)
        rc, self.used = run_sim([str(exe)], self.qnt, "inv", "step", [], "auto")
        return rc, log.read_text().splitlines()

    def test_run_sim_falls_back_only_when_fetch_fails(self):
        rc, calls = self.run_sim_with('[[ "$*" == *rust* ]] && { echo "error: [QNT516] Release v0.8.0 not found"; exit 1; }\n'
                                      'echo "[ok] No violation found"\n')
        self.assertEqual(rc, 0)
        self.assertEqual([c.split()[-1] for c in calls], ["--backend=rust", "--backend=typescript"])
        self.assertEqual(self.used, "typescript")  # 次の検査は最初から TypeScript で走らせる

    def test_run_sim_keeps_rust_violation_mentioning_evaluator(self):
        # 指摘: 出力に "evaluator" を含むだけの本物の違反まで捨てて TypeScript でやり直していた
        rc, calls = self.run_sim_with('echo "[violation] Found an issue (evaluator: rust)"; exit 1\n')
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 1)


@unittest.skipUnless(os.environ.get("QUINT_BIN"), "QUINT_BIN 未設定のため Quint 結合テストは省略")
class QuintIntegrationTest(unittest.TestCase):
    def run_quint(self, invs):
        q = generate(model(invariants=invs))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.qnt"
            f.write_text(q, encoding="utf-8")
            tc = subprocess.run([os.environ["QUINT_BIN"], "typecheck", str(f)], capture_output=True, text=True)
            self.assertEqual(tc.returncode, 0, tc.stdout + tc.stderr)
            r = subprocess.run(
                [os.environ["QUINT_BIN"], "run", str(f), f"--main={MODULE}", "--invariant=allInvariants",
                 "--max-steps=15", "--max-samples=300",
                 # Rust 評価器は初回に GitHub から取得するので、取得の要らない TypeScript 評価器で回す
                 f"--backend={os.environ.get('QUINT_BACKEND', 'typescript')}"], capture_output=True, text=True)
            return r.returncode

    def test_true_invariant_holds_and_false_one_is_violated(self):
        # PLACED になる前に RESERVED にはなれない（Reserve は OrderPlaced が起点）→ 成り立つ
        ok = [{"name": "A", "kind": "safety",
               "never": [{"agg": "Order", "in": ["NONE"]}, {"agg": "Stock", "in": ["RESERVED"]}]}]
        # 注文確定と在庫引当の間に窓がある → 破れる
        ng = [{"name": "B", "kind": "safety",
               "never": [{"agg": "Order", "in": ["PLACED"]}, {"agg": "Stock", "in": ["FREE"]}]}]
        self.assertEqual(self.run_quint(ok), 0)
        self.assertNotEqual(self.run_quint(ng), 0)

    @unittest.skipUnless(os.environ.get("QUINT_TLC"), "QUINT_TLC 未設定のため TLC 結合テストは省略（Apalache の取得が要る）")
    def test_tlc_exhaustive_and_reach(self):
        invs = [{"name": "A", "kind": "safety",
                 "never": [{"agg": "Order", "in": ["NONE"]}, {"agg": "Stock", "in": ["RESERVED"]}]},
                {"name": "B", "kind": "safety",
                 "never": [{"agg": "Order", "in": ["PLACED"]}, {"agg": "Stock", "in": ["FREE"]}]}]
        q, gen = build(model(invariants=invs))
        quint = [os.environ["QUINT_BIN"]]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.qnt"
            f.write_text(q, encoding="utf-8")
            r = run_tlc(quint, f, "inv_A", "step", 120)
            self.assertEqual(r.status, "ok")  # 網羅して違反なし
            r = run_tlc(quint, f, "allInvariants", "step", 120)
            self.assertEqual(r.status, "violation")
            self.assertIn("破れた不変条件: B", report_safety(r, gen)[0])
            r = run_tlc(quint, f, "unreach_1", "step", 120)  # Stock RESERVED に届く
            self.assertEqual(r.status, "violation")

    @unittest.skipUnless(os.environ.get("QUINT_TLC"), "QUINT_TLC 未設定のため TLC 結合テストは省略（Apalache の取得が要る）")
    def test_tlc_liveness_violation_is_found_and_duplicates_would_hide_it(self):
        # 自動処理の起点が起きないので、注文が PLACED でも在庫は引き当たらない → 静止検査で反例
        m = model(invariants=[{"name": "L", "kind": "liveness", "when": {"agg": "Order", "in": ["PLACED"]},
                               "eventually": {"agg": "Stock", "in": ["RESERVED"]}}])
        m["policies"][0]["trg"] = "NeverHappens"
        quint = [os.environ["QUINT_BIN"]]
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.qnt"
            q, gen = build(m)
            f.write_text(q, encoding="utf-8")
            self.assertEqual(run_tlc(quint, f, "allQuiescent", "stepLive", 120).status, "violation")
            # --duplicates のモデルでは同じ性質が必ず通る（だから check はこの検査を回さない）
            q, gen = build(m, duplicates=True)
            f.write_text(q, encoding="utf-8")
            self.assertEqual(run_tlc(quint, f, "allQuiescent", "stepLive", 120).status, "ok")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                check(quint, f, gen, 120, 30, False)
            self.assertIn("liveness: 未検査", buf.getvalue())
            self.assertNotIn("liveness（静止検査）:", buf.getvalue())

    @unittest.skipUnless(os.environ.get("QUINT_TLC"), "QUINT_TLC 未設定のため TLC 結合テストは省略（Apalache の取得が要る）")
    def test_policy_fires_again_on_second_lap(self):
        # 注文が取り消し → 再開で 2 周すると OrderPlaced が 2 回起きる。自動処理が 2 回発火しないと
        # Lap は TWO に届かない（旧実装は 1 回きりで、2 周目の自動処理が消えていた）
        m = model()
        m["aggregates"][0]["transitions"].append({"from": "CANCELLED", "to": "PLACED", "via": "ReopenOrder"})
        m["aggregates"].append({"name": "Lap", "ctx": "o", "states": ["ONE", "TWO"],
                                "transitions": [{"from": "NONE", "to": "ONE", "via": "CountLap"},
                                                {"from": "ONE", "to": "TWO", "via": "CountLap"}]})
        m["scenarios"] += [
            {"name": "取り消す", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "CancelOrder", "evt": "OrderCancelled"},
            {"name": "再開する", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "ReopenOrder", "evt": "OrderPlaced"},
            {"name": "周回を数える", "ctx": "o", "actor": "System", "agg": "Lap", "cmd": "CountLap", "evt": "LapCounted"},
        ]
        m["policies"].append({"name": "CountOnPlaced", "ctx": "o", "trg": "OrderPlaced", "agg": "Lap", "cmd": "CountLap"})
        m["invariants"] = [{"name": "X", "kind": "safety", "never": [{"agg": "Lap", "in": ["TWO"]}]}]
        q, _ = build(m)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "m.qnt"
            f.write_text(q, encoding="utf-8")
            r = run_tlc([os.environ["QUINT_BIN"]], f, "unreach_0", "step", 120)
            self.assertEqual(r.status, "violation", r.log[-2000:])  # Lap TWO に到達できる


if __name__ == "__main__":
    unittest.main()
