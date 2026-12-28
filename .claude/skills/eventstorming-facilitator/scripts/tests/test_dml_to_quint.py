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

sys.path.insert(0, str(Path(__file__).resolve().parent))

from broken_models import PATTERNS, build_pattern  # noqa: E402
from dml_filters.checks import invariant_refs  # noqa: E402
from dml_to_quint import (  # noqa: E402
    EXIT_INCOMPLETE, LOOP_MODULE, MODULE, check, check_loop, describe_trace, find_quint, main,
    parse_tlc, report_quiet, report_safety, run_sim, run_tlc, verdict, verify_cmd,
)

import dml_to_quint as _dq  # noqa: E402


# このファイルは生成の形（出す手と配送が別の手）を確かめる。発行と配送をまとめた形（既定）は
# test_dml_to_quint_fuse.py が確かめる
def build(dml: dict, duplicates: bool = False, fuse: bool | None = False):
    return _dq.build(dml, duplicates, fuse)


def generate(dml: dict, duplicates: bool = False, fuse: bool | None = False) -> str:
    return _dq.generate(dml, duplicates, fuse)


def guesses(gen) -> list[str]:
    """model() に元からある「CancelOrder の遷移を出す CMD が無い」を除いた警告。"""
    return [w for w in gen.m.warnings if "via: CancelOrder を出す" not in w]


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
        self.assertIn('not(or { and { st_Stock == "FREE" } })', q)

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
        q, gen = build(m)
        self.assertEqual(gen.meta["deliver_Order_Confirm_0_0"]["evts"], ["Confirmed"])
        self.assertIn("deliver_Order_Confirm_noop_0", q)  # 余る brs は状態不変で EVT のみ
        self.assertEqual(gen.meta["deliver_Order_Confirm_noop_0"]["evts"], ["NotConfirmed"])


class RequiresTest(unittest.TestCase):
    def with_requires(self):
        m = model()
        m["scenarios"][2]["requires"] = [{"agg": "Order", "in": ["PLACED"]}]  # 在庫を引き当てる（System）
        m["policies"][0]["requires"] = [{"agg": "Order", "in": ["PLACED"]}]
        return m

    def test_requires_guards_delivery_and_rejects_otherwise(self):
        q = generate(self.with_requires())
        self.assertIn('(st_Order == "PLACED")', q)  # 配送の前提
        self.assertIn("reject_Stock_Reserve", q)
        self.assertIn('not(or { and { st_Stock == "FREE", (st_Order == "PLACED") } })', q)

    def test_requires_of_absorbed_system_scenario_guard_the_policy(self):
        # T1: POLICY と同じ CMD の System シナリオは POLICY に吸収され、その requires が POLICY の配送の前提になる
        m = self.with_requires()
        del m["policies"][0]["requires"]
        q, gen = build(m)
        self.assertIn('and { st_Stock == "FREE", (st_Order == "PLACED") }', q)
        self.assertEqual([msg.name for msg in gen.m.msgs if msg.key[1] == "Reserve"], ["Stock.Reserve"])

    def human_sender(self):
        m = self.with_requires()
        m["scenarios"][2]["actor"] = "Clerk"  # 人の操作。注文のあとに出せる
        m["scenarios"][0]["next"] = "在庫を引き当てる"
        return m

    def test_senders_with_different_requires_get_separate_messages(self):
        # 指摘（S1-#2）: 共通する前提だけを使うと、requires を書いたシナリオの名前で前提の効いていない反例が出た
        m = self.human_sender()
        m["scenarios"][2]["requires"] = [{"agg": "Order", "in": ["PLACED"]}, {"agg": "Stock", "in": ["FREE"]}]
        q, gen = build(m)
        msgs = [msg for msg in gen.m.msgs if msg.key[1] == "Reserve"]
        self.assertEqual([msg.name for msg in msgs], ["Stock.Reserve", "Stock.Reserve#2"])
        self.assertEqual(msgs[0].senders, ["「在庫を引き当てる」"])
        self.assertEqual(msgs[1].senders, ["POLICY ReserveOnPlaced"])
        self.assertIn('inbox.contains("Stock.Reserve#2")', q)
        self.assertIn("Stock.Reserve（POLICY ReserveOnPlaced から）を配送", "\n".join(gen.desc.values()))
        self.assertTrue(any("出し手の前提ごとに別のメッセージ" in n for n in gen.m.notes))
        self.assertFalse(any("requires が違う" in w for w in gen.m.warnings))

    def test_requires_only_on_one_sender_is_not_applied_to_the_other(self):
        m = self.human_sender()
        del m["policies"][0]["requires"]
        q, gen = build(m)
        body = q.split("action deliver_Stock_Reserve_v2_0_0")[1].split("}")[0]
        self.assertNotIn("st_Order ==", body)  # POLICY の配送には前提が無い
        body = q.split("action deliver_Stock_Reserve_0_0")[1].split("}")[0]
        self.assertIn('(st_Order == "PLACED")', body)  # シナリオの配送には前提がある

    def test_same_requires_on_every_sender_does_not_warn(self):
        _, gen = build(self.human_sender())
        self.assertEqual(guesses(gen), [])
        self.assertEqual(len([msg for msg in gen.m.msgs if msg.key[1] == "Reserve"]), 1)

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


def deliver_lines(gen, base):
    """deliver_<base>_* アクションの (遷移先, 発行 EVT の集合) を返す。"""
    import re
    out = [(mt["to"], set(mt["evts"])) for n, mt in gen.meta.items()
           if re.fullmatch(rf"deliver_{base}_\d+_\d+(?:_\d+)?", n)]
    return sorted(out, key=lambda x: (x[0], sorted(x[1])))


class BranchPairingTest(unittest.TestCase):
    def test_multi_target_transition_pairs_each_target_in_order(self):
        # 旧実装の不具合: 1 つの遷移に複数の to があると、全遷移先が brs[0] の EVT になっていた
        q, gen = build(decide_model([{"evt": "Approved"}, {"evt": "Rejected"}]))
        self.assertEqual(deliver_lines(gen, "Case_Decide"),
                         [("APPROVED", {"Approved"}), ("REJECTED", {"Rejected"})])
        self.assertTrue(any("出現順で対応づけました" in w for w in gen.m.warnings))

    def test_single_target_with_several_branches_warns_about_the_guess(self):
        # 指摘: 遷移先が 1 つだと、分岐が 2 つ以上あっても黙って「先頭の分岐 = 遷移」と決めていた
        # （失敗の分岐を先に書くと、失敗の EVT が遷移の側に割り当たる）
        m = decide_model([{"evt": "DecisionFailed"}, {"evt": "Approved"}])
        m["aggregates"][-1]["transitions"][1]["to"] = "APPROVED"
        q, gen = build(m)
        self.assertEqual(deliver_lines(gen, "Case_Decide"), [("APPROVED", {"DecisionFailed"})])
        w = [w for w in gen.m.warnings if "Case.Decide" in w]
        self.assertEqual(len(w), 1)
        self.assertIn("APPROVED→DecisionFailed", w[0])
        self.assertIn("状態不変: Approved", w[0])

    def test_single_target_with_single_branch_does_not_warn(self):
        m = decide_model([{"evt": "Approved"}])
        m["aggregates"][-1]["transitions"][1]["to"] = "APPROVED"
        _, gen = build(m)
        self.assertEqual(guesses(gen), [])

    def test_explicit_to_wins_over_order(self):
        brs = [{"evt": "Rejected", "to": "REJECTED"}, {"evt": "Approved", "to": "APPROVED"}]
        q, gen = build(decide_model(brs))
        self.assertEqual(deliver_lines(gen, "Case_Decide"),
                         [("APPROVED", {"Approved"}), ("REJECTED", {"Rejected"})])
        self.assertEqual(guesses(gen), [])

    def test_explicit_to_branch_without_to_is_noop(self):
        brs = [{"evt": "Approved", "to": "APPROVED"}, {"evt": "Rejected", "to": "REJECTED"}, {"evt": "Deferred"}]
        q, gen = build(decide_model(brs))
        self.assertIn("action deliver_Case_Decide_noop_0", q)
        self.assertEqual(gen.meta["deliver_Case_Decide_noop_0"]["evts"], ["Deferred"])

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
        lines = deliver_lines(gen, "Case_Decide")
        self.assertEqual(len(lines), 6)  # 3 遷移先 × 2 分岐 EVT（非決定）
        self.assertTrue(any("過大近似" in w or "起きうる扱い" in w for w in gen.m.warnings))

    def test_action_descriptions_for_trace_summary(self):
        _, gen = build(decide_model([{"evt": "Approved"}, {"evt": "Rejected"}]))
        self.assertIn("Case.Decide を配送 → Case: ESCALATED → APPROVED（Approved）", gen.desc.values())
        self.assertTrue(any(d.startswith("U が「注文する」") for d in gen.desc.values()))
        self.assertTrue(any(d.startswith("自動処理 ReserveOnPlaced が発火") for d in gen.desc.values()))


def warnings_of(name: str) -> list[str]:
    return build(build_pattern(name))[1].m.warnings


class BrokenModelWarningTest(unittest.TestCase):
    """壊れたモデル（broken_models.py）を変換したとき、黙って通さずに警告する。"""

    def assertWarns(self, name: str, *needles: str) -> None:
        ws = warnings_of(name)
        self.assertTrue(any(all(n in w for n in needles) for w in ws), f"{name}: {needles} を含む警告が無い: {ws}")

    def test_sound_model_has_no_warnings(self):
        self.assertEqual(warnings_of("a00_base"), [])
        self.assertEqual(guesses(build(model())[1]), [])
        self.assertTrue(any("via: CancelOrder を出す" in w for w in build(model())[1].m.warnings))  # 出し手のいない遷移

    def test_every_pattern_converts_without_crashing(self):
        for name in PATTERNS:
            with self.subTest(name):
                if name in ("a12_states_empty", "b11_requires_agg_typo", "b14_inv_agg_typo"):
                    with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(io.StringIO()):
                        build(build_pattern(name))
                    self.assertEqual(cm.exception.code, 2)  # 反例（1）と取り違えない
                else:
                    q, _ = build(build_pattern(name))
                    self.assertIn(f"module {MODULE}", q)
                    self.assertIn(f"module {LOOP_MODULE}", q)

    def test_action_and_val_names_are_unique_in_every_pattern(self):
        import re
        for name in PATTERNS:
            if name in ("a12_states_empty", "b11_requires_agg_typo", "b14_inv_agg_typo"):
                continue
            with self.subTest(name):
                q = build(build_pattern(name))[0].split(f"module {LOOP_MODULE}")[0]
                defs = re.findall(r"^  (?:action|val|var|temporal) (\w+)", q, re.M)
                self.assertEqual(len(defs), len(set(defs)), [d for d in defs if defs.count(d) > 1])

    # --- 集約の中の壊れ
    def test_transition_from_or_to_not_in_states(self):
        self.assertWarns("a01_from_typo", "Order", "from: PLACD", "states にありません")
        self.assertWarns("a02_to_typo", "Order", "to: PIAD", "states にありません")

    def test_transition_without_from_or_to(self):
        self.assertWarns("a06_missing_from", "via: PayOrder", "from がありません")
        self.assertWarns("a07_missing_to", "via: PayOrder", "to がありません")

    def test_transition_via_that_no_command_issues(self):
        # 遷移の via の綴り違い: 遷移は起きず、相手の CMD は「状態を変えずに EVT だけ」になる
        self.assertWarns("a03_via_typo", "via: PayOdrer", "Order の CMD PayOrder")

    def test_command_aimed_at_unknown_aggregate(self):
        self.assertWarns("a09_scenario_agg_typo", "Ordr.PayOrder", "aggregates[] にありません")
        self.assertWarns("b02_policy_agg_typo", "Stok.Ship", "aggregates[] にありません")

    def test_missing_agg_is_filled_from_the_transition_owner(self):
        # agg の無い POLICY は `_.Ship` という別のメッセージになり、scenario の Stock.Ship が
        # 「利用者がいつでも出せる操作」に化けて、支払い前に出荷できる偽の反例が出ていた
        for name, who in (("b04_policy_no_agg", "POLICY「ShipOnPaid」"), ("a10_scenario_no_agg", "シナリオ「客が支払う」")):
            with self.subTest(name):
                q, gen = build(build_pattern(name))
                self.assertNotIn('"_.', q)
                self.assertTrue(any(who in w and "と見なしました" in w for w in gen.m.warnings), gen.m.warnings)
        q, gen = build(build_pattern("b04_policy_no_agg"))
        self.assertFalse(any("システムが出荷する" in d for d in gen.issue_desc.values()))  # POLICY 駆動のまま
        self.assertEqual(q, build(build_pattern("a00_base"))[0])  # agg を書いたモデルと同じものになる

    def test_missing_agg_is_not_guessed_when_ambiguous_or_ownerless(self):
        m = build_pattern("a00_base")
        m["aggregates"][0]["transitions"].append({"from": "PAID", "to": "PAID", "via": "Ship"})  # Order にも Ship
        del m["policies"][1]["agg"]
        ws = build(m)[1].m.warnings
        self.assertTrue(any("決められません" in w and "Order / Stock" in w for w in ws), ws)
        # 集約を持たない CMD（通知など）は正当なので、何も言わない
        m = build_pattern("a00_base")
        m["scenarios"].append({"name": "係が知らせる", "ctx": "o", "actor": "U", "cmd": "Notify", "evt": "Notified"})
        self.assertEqual(build(m)[1].m.warnings, [])

    def test_command_without_transition_alone_is_legitimate(self):
        # 属性だけ変える CMD は遷移を持たない。遷移の書き漏れとは区別できないので警告しない
        # （届かなくなった状態は到達確認が「空振り」として知らせる）
        self.assertEqual(warnings_of("a04_cmd_without_transition"), [])

    def test_duplicate_aggregate(self):
        self.assertWarns("a11_dup_agg", "集約 Order が 2 回")

    def test_initial_state_guess_is_reported_for_watched_aggregates_only(self):
        self.assertWarns("a15_initial_state_guess", "Stock", "初期状態を states の先頭 RESERVED")
        m = build_pattern("a15_initial_state_guess")
        m["invariants"] = []
        self.assertFalse(any("初期状態" in w for w in build(m)[1].m.warnings))  # 検査の条件に出てこなければ黙る

    # --- 集約のあいだの壊れ
    def test_policy_trigger_that_nobody_emits(self):
        self.assertWarns("b01_trigger_never_emitted", "ShipOnPaid", "OrderPayed", "発火しない")
        self.assertWarns("b12_all_mode_missing_event", "ShipOnPaid", "Ghost", "発火しない")

    def test_policy_command_that_exists_nowhere(self):
        # CMD の綴り違い: 黙って通すと、本来の CMD（Ship）が利用者操作になって偽の反例が出る
        self.assertWarns("b03_policy_cmd_typo", "ShipOnPaid", "Stock.Shipp", "scenarios[] にも")

    def test_safety_that_can_never_be_violated(self):
        self.assertWarns("b15_inv_same_agg_twice", "NoShipWithoutPay", "Order", "決して破れません")
        m = build_pattern("a00_base")  # 同じ集約でも状態が重なれば成り立ちうる
        m["invariants"][0]["never"] = [{"agg": "Order", "in": ["PAID", "PLACED"]}, {"agg": "Order", "in": ["PLACED"]}]
        self.assertEqual(build(m)[1].m.warnings, [])

    def test_duplicate_policy_names_become_separate_policies(self):
        # 同名だと Quint の定義が衝突して「TLC の実行に失敗」になっていた
        q, gen = build(build_pattern("b07_dup_policy_name"))
        self.assertEqual(q.split(f"module {LOOP_MODULE}")[0].count("  action fire_ShipOnPaid"), 2)
        self.assertIn("action fire_ShipOnPaid_2 ", q)
        self.assertIn('pend.contains("ShipOnPaid#2")', q)
        self.assertTrue(any("ShipOnPaid が 2 つ" in w for w in gen.m.warnings))

    def test_unnamed_policy(self):
        q, _ = build(build_pattern("b08_policy_no_name"))
        self.assertIn("action fire_P1 ", q)

    def test_condition_state_not_in_states(self):
        self.assertWarns("b10_requires_state_typo", "Stock.Ship の requires", "PIAD")
        self.assertWarns("b13_inv_state_typo", "不変条件 NoShipWithoutPay", "SHIPED")
        self.assertWarns("b20_brs_to_typo", "to: PIAD", "遷移先にありません")

    def test_names_differing_only_in_symbols_do_not_collide(self):
        from dml_to_quint import Gen, Model
        gen = Gen(Model({}))
        for _ in range(3):
            gen.action("deliver_A_B", [], {})  # Order-A.B と Order_A.B のように、同じ識別子になる名前
        self.assertEqual(gen.sys_actions, ["deliver_A_B", "deliver_A_B_2", "deliver_A_B_3"])
        self.assertEqual(len(set(gen.enabled)), 3)

    def test_model_without_any_action_still_assigns_every_variable(self):
        q, _ = build(build_pattern("c02_no_scenarios"))
        self.assertIn("st_Order' = st_Order", q.split("action step")[1].split("}")[0])


class ActorKindTest(unittest.TestCase):
    """T1: 誰が起こすか（人 / 人でない / 外部）。"""

    def test_actor_classification(self):
        from dml_to_quint import actor_is_human
        for a in ("System", "Scheduler", "Timer", "NightlyBatch", "DraftingAgent", "ReceptionRobot", "ChatBot"):
            self.assertFalse(actor_is_human(a), a)
        for a in ("Patient", "ReceptionStaff", "ThirdPartyLogistics", "Accountant", "SystemAdmin", "EdiTranslator", None):
            self.assertTrue(actor_is_human(a), a)

    def test_system_scenario_with_policy_cmd_is_not_a_user_move(self):
        q, gen = build(build_pattern("b22_system_scenario_as_next_target"))
        self.assertNotRegex(q, r"action issue_\d+_Ship ")
        self.assertTrue(any("システムが出荷する" in w and "POLICY の配送でだけ" in w for w in gen.m.warnings))
        # 人の actor なら従来どおり環境の一手のまま
        m = build_pattern("b22_system_scenario_as_next_target")
        sc = next(s for s in m["scenarios"] if s["name"] == "システムが出荷する")
        sc["actor"] = "Clerk"
        q, gen = build(m)
        self.assertRegex(q, r"action issue_\d+_Ship ")
        self.assertFalse(any("POLICY の配送でだけ" in w for w in gen.m.warnings))

    def scheduler_model(self, external: bool = False):
        m = model()
        m["aggregates"].append({"name": "Period", "ctx": "b", "states": ["OPEN", "LOCKED"],
                                "transitions": [{"from": "NONE", "to": "OPEN", "via": "OpenPeriod"},
                                                {"from": "OPEN", "to": "LOCKED", "via": "LockPeriod"}]})
        m["scenarios"].append({"name": "システムが月を開く", "ctx": "b", "actor": "Scheduler", "agg": "Period",
                               "cmd": "OpenPeriod", "evt": "PeriodOpened"})
        if external:
            m["contexts"] = [{"name": "b", "external": True}]
        return m

    def test_spontaneous_non_human_scenario_is_forced_only_in_liveness(self):
        q, gen = build(self.scheduler_model())
        self.assertIn("issue_3_OpenPeriod", gen.groups["auto_step"])  # safety ではいつでも起きうる
        self.assertIn("auto_3_OpenPeriod", gen.groups["auto_live"])  # liveness ではシステム側の遷移
        self.assertNotIn("issue_3_OpenPeriod", gen.env_actions)
        live = q.split("action auto_3_OpenPeriod = all {")[1].split("}")[0]
        self.assertIn('not(autoRan.contains("S3"))', live)  # 人の操作のあいだに 1 回まで
        self.assertIn('st_Period == "NONE"', live)  # 受け付けられるときだけ
        self.assertIn("en_auto_3_OpenPeriod", q.split("val sysEnabled = ")[1].split("\n")[0])
        self.assertIn("autoRan' = Set()", q.split("action issue_0_PlaceOrder = all {")[1].split("}")[0])
        self.assertTrue(any("いずれ" in n or "必ず 1 回" in n for n in gen.m.notes))

    def test_external_context_scenario_stays_nondeterministic(self):
        q, gen = build(self.scheduler_model(external=True))
        self.assertIn("issue_3_OpenPeriod", gen.env_actions)
        self.assertEqual(gen.groups["auto_live"], [])
        self.assertTrue(any("外部の BC" in n for n in gen.m.notes))


class TimerTest(unittest.TestCase):
    def test_timer_waits_until_the_message_is_accepted_and_is_cancelled(self):
        q, gen = build(build_pattern("b23_timer_policy"))
        fire = q.split("action fire_ShipOnPaid = all {")[1].split("\n  }")[0]
        self.assertIn('pend.contains("ShipOnPaid")', fire)
        self.assertIn('st_Stock == "RESERVED"', fire)  # 遷移元にあるときだけ満了
        self.assertIn('(st_Order == "PAID")', fire)  # requires を満たすときだけ満了
        self.assertIn("タイマー ShipOnPaid（注文から3日）が満了", gen.desc["fire_ShipOnPaid"])
        cancel = q.split("action deliver_Order_CancelOrder_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('pend.exclude(Set("ShipOnPaid"))', cancel)  # 取消で保留タイマーを取り除く
        # タイマーでない POLICY は前提を待たずに発火する（配送で拒否されうる）
        fire = q.split("action fire_ReserveOnPlaced = all {")[1].split("\n  }")[0]
        self.assertNotIn("st_", fire.split("st_Order'")[0])

    def test_repeat_timer_leaves_an_again_token(self):
        m = build_pattern("b23_timer_policy")
        p = next(p for p in m["policies"] if p["name"] == "ShipOnPaid")
        p["timer"]["repeat"] = True
        q, gen = build(m)
        self.assertIn('pend.exclude(Set("ShipOnPaid")).union(Set("ShipOnPaid~again"))', q)
        again = q.split("action again_ShipOnPaid = all {")[1].split("\n  }")[0]
        self.assertIn('pend.contains("ShipOnPaid~again")', again)
        self.assertIn('not(inbox.contains("Stock.Ship"))', again)
        cancel = q.split("action deliver_Order_CancelOrder_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('"ShipOnPaid~again"', cancel)

    def test_cancel_and_trigger_by_the_same_event_rearms(self):
        m = build_pattern("b23_timer_policy")
        p = next(p for p in m["policies"] if p["name"] == "ShipOnPaid")
        p["timer"]["cancel_on"] = ["OrderPlaced"]  # 起点の EVT がまた起きたら、数え直す
        q, _ = build(m)
        self.assertIn('pend.exclude(Set("ShipOnPaid")).union(Set("ReserveOnPlaced", "ShipOnPaid"))', q)

    def test_timer_warnings(self):
        self.assertTrue(any("cancel_on の EVT OrderRefunded" in w for w in warnings_of("b24_timer_cancel_never_emitted")))

    def test_policy_with_event_but_no_command_emits_on_fire(self):
        m = model()
        m["policies"].append({"name": "Remind", "ctx": "o", "trg": "OrderPlaced", "evt": "Reminded",
                              "timer": {"after": "1日"}})
        m["policies"].append({"name": "AfterRemind", "ctx": "o", "trg": "Reminded", "agg": "Order", "cmd": "CancelOrder"})
        q, gen = build(m)
        fire = q.split("action fire_Remind = all {")[1].split("\n  }")[0]
        self.assertIn('pend.exclude(Set("Remind")).union(Set("AfterRemind"))', fire)
        self.assertNotIn("を出す scenario / policy がありません（発火しない）", " ".join(gen.m.warnings))


class ModelShapeTest(unittest.TestCase):
    def test_from_list_expands_to_one_transition_per_state(self):
        q, gen = build(build_pattern("b26_from_list"))
        self.assertEqual(gen.m.transitions(("Order", "CancelOrder")), [("PLACED", ["CANCELLED"]), ("PAID", ["CANCELLED"])])
        self.assertIn("deliver_Order_CancelOrder_1_0", q)
        self.assertEqual(warnings_of("b26_from_list"), [])

    def test_initial_state_is_used_without_warning(self):
        q, gen = build(build_pattern("b27_initial_instead_of_creation"))
        self.assertIn("st_Stock' = \"FREE\"", q)
        self.assertEqual(gen.m.warnings, [])
        m = build_pattern("b27_initial_instead_of_creation")
        m["aggregates"][1]["transitions"].insert(0, {"from": "NONE", "to": "FREE", "via": "OpenStock"})
        self.assertTrue(any("生成の遷移（from: NONE）は起きません" in w for w in build(m)[1].m.warnings))

    def test_branch_requires_select_the_branch(self):
        q, gen = build(build_pattern("b25_branch_requires_partial"))
        paid = q.split("action deliver_Order_PayOrder_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('(st_Stock == "FREE")', paid)
        noop = q.split("action deliver_Order_PayOrder_noop_0 = all {")[1].split("\n  }")[0]
        self.assertIn('(st_Stock == "NONE")', noop)
        reject = q.split("action reject_Order_PayOrder = all {")[1].split("\n  }")[0]
        self.assertIn('(st_Stock == "FREE")', reject)  # どの分岐の前提も満たさなければ拒否
        self.assertTrue(any("どの分岐の前提" in w for w in gen.m.warnings))

    def test_branch_requires_that_cover_every_state_do_not_warn(self):
        m = build_pattern("b25_branch_requires_partial")
        s = next(s for s in m["scenarios"] if s["name"] == "客が支払う")
        s["brs"][1]["requires"] = [{"agg": "Stock", "in": ["NONE", "RESERVED", "SHIPPED"]}]
        self.assertFalse(any("どの分岐の前提" in w for w in build(m)[1].m.warnings))

    def test_command_without_aggregate_is_shown_without_underscore(self):
        m = build_pattern("a00_base")
        m["scenarios"].append({"name": "係が知らせる", "ctx": "o", "actor": "U", "cmd": "Notify", "evt": "Notified"})
        q, gen = build(m)
        self.assertIn('inbox.contains("Notify")', q)
        self.assertNotIn('"_.', q)
        self.assertIn("U が「係が知らせる」（Notify）を出す", gen.desc.values())

    def test_same_event_from_two_scenarios_is_shown_once(self):
        m = model()
        m["scenarios"].append({"name": "電話で注文する", "ctx": "o", "actor": "Clerk", "agg": "Order", "cmd": "PlaceOrder",
                               "evt": "OrderPlaced"})
        _, gen = build(m)
        self.assertIn("Order.PlaceOrder を配送 → Order: NONE → PLACED（OrderPlaced）", gen.desc.values())

    def test_requires_excluding_a_transient_state_is_flagged(self):
        m = model()
        m["aggregates"][1]["states"].append("PICKED")
        m["aggregates"][1]["transitions"] += [{"from": "RESERVED", "to": "PICKED", "via": "Pick"},
                                              {"from": "PICKED", "to": "RESERVED", "via": "Unpick"}]
        m["policies"] += [{"name": "PickOnReserved", "ctx": "s", "trg": "Reserved", "agg": "Stock", "cmd": "Pick"},
                          {"name": "UnpickOnPicked", "ctx": "s", "trg": "Picked", "agg": "Stock", "cmd": "Unpick"}]
        m["scenarios"] += [{"name": "ピック", "ctx": "s", "actor": "System", "agg": "Stock", "cmd": "Pick", "evt": "Picked"},
                           {"name": "戻す", "ctx": "s", "actor": "System", "agg": "Stock", "cmd": "Unpick", "evt": "Unpicked"}]
        m["scenarios"][0]["requires"] = [{"agg": "Stock", "in": ["NONE", "FREE", "RESERVED"]}]
        ws = build(m)[1].m.warnings
        self.assertTrue(any("注文する" in w and "途中状態 PICKED" in w and "1 インスタンス" in w for w in ws), ws)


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

    def trace(self, *states):
        r = parse_tlc("", False, 1.0)
        r.status, r.trace = "violation", [(None if i == 0 else "stepLive", st) for i, st in enumerate(states)]
        return r

    def test_steps_on_the_scheduler_are_described_from_state_differences(self):
        # 指摘: stepLive の反例は個々のアクション名が出ず、「配送待ちの出し入れ・発火の記録のみ」としか出なかった
        _, gen = build(model())
        s = lambda order, inbox="{}", pend="{}", emitted="{}": {  # noqa: E731
            "st_Order": f'"{order}"', "st_Stock": '"NONE"', "inbox": inbox, "pend": pend, "emitted": emitted}
        r = self.trace(
            s("NONE"),
            s("NONE", inbox='{"Order.PlaceOrder"}'),
            s("PLACED", pend='{"ReserveOnPlaced"}', emitted='{"OrderPlaced"}'),
            s("PLACED", inbox='{"Stock.Reserve"}', emitted='{"OrderPlaced"}'),
            s("PLACED", emitted='{"OrderPlaced"}'),
        )
        text = describe_trace(r, gen)
        self.assertIn("U が「注文する」（Order.PlaceOrder）を出す", text[0])
        self.assertIn("Order.PlaceOrder を配送 → Order: NONE → PLACED（OrderPlaced）", text[1])
        self.assertIn("自動処理 ReserveOnPlaced が発火 → Stock.Reserve を送る", "\n".join(text))
        self.assertIn("Stock.Reserve を拒否 — Stock が FREE でない（いま NONE）", text[-1])
        self.assertNotIn("記録のみ", "\n".join(text))

    def test_all_mode_policy_tokens_are_shown_by_policy_name(self):
        _, gen = build(model())
        a = {"inbox": "{}", "pend": '{"Join@A", "Join@B"}', "emitted": "{}"}
        b = {"inbox": '{"Stock.Reserve"}', "pend": "{}", "emitted": "{}"}
        self.assertIn("自動処理 Join が発火 → Stock.Reserve を送る", describe_trace(self.trace(a, b), gen)[0])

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
        exe = fake_quint(self.d, PROGRESS + f'set -m\nsleep 30 & echo $! > {pidfile}\nexec sleep 30\n')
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
    # 到達確認は「届く」（= unreach_* が破れる）、ほかは「網羅して違反なし」と答える偽の quint
    DONE = ('[[ "$*" == *unreach_* ]] && { echo "Error: Invariant q_inv is violated."; exit 1; }\n'
            'echo "Model checking completed. No error has been found."\n')

    def run_check(self, body: str, duplicates: bool = False, invariants=None, **kw) -> tuple[int, str, list[str]]:
        log = self.d / "calls"
        log.unlink(missing_ok=True)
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
        safety = [{"name": "S", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        _, _, calls = self.run_check(self.DONE, duplicates=True, invariants=self.LIVE + safety)
        self.assertTrue(any("--invariant=allInvariants" in c for c in calls))  # safety は検査する

    def test_duplicates_without_liveness_says_nothing_about_it(self):
        safety = [{"name": "S", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        _, out, _ = self.run_check(self.DONE, duplicates=True, invariants=safety)
        self.assertNotIn("未検査", out)

    def test_check_idle_invariant_is_not_reported_as_clean(self):
        # 指摘: 条件に届かない（空振り）不変条件があっても終了コード 0 だった
        rc, out, _ = self.run_check('echo "Model checking completed. No error has been found."\n')
        self.assertEqual(rc, EXIT_INCOMPLETE)
        self.assertIn("空振り", out)

    def test_check_looks_for_endless_automation_when_liveness_exists(self):
        rc, out, calls = self.run_check(self.DONE)
        loop = [c for c in calls if "--invariant=noSysLoop" in c]
        self.assertEqual(len(loop), 1)
        self.assertIn(f"--main={LOOP_MODULE}", loop[0])
        self.assertIn("--step=stepLoop", loop[0])
        self.assertIn("止まらない自動処理: なし", out)
        # liveness が無ければ（または --duplicates なら）静止検査をしないので、輪も探さない
        safety = [{"name": "S", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        self.assertEqual([c for c in self.run_check(self.DONE, invariants=safety)[2] if "noSysLoop" in c], [])
        self.assertEqual([c for c in self.run_check(self.DONE, duplicates=True)[2] if "noSysLoop" in c], [])

    def test_endless_automation_makes_the_result_incomplete(self):
        body = ('[[ "$*" == *noSysLoop* ]] && { echo "Error: Invariant q_inv is violated."; exit 1; }\n' + self.DONE)
        rc, out, _ = self.run_check(body)
        self.assertEqual(rc, EXIT_INCOMPLETE)
        self.assertIn("止まらない自動処理: あり", out)
        self.assertIn("この経路を確かめていない", out)

    def test_each_run_uses_its_own_apalache_port(self):
        # 指摘: 既定のポート 8822 を奪い合い、検査を 2 つ同時に走らせると片方が「TLC の実行に失敗」になっていた
        import re
        ports = {re.search(r"--server-endpoint=localhost:(\d+)", " ".join(verify_cmd(["quint"], self.qnt, "i", "step")[0])).group(1)
                 for _ in range(5)}
        self.assertGreater(len(ports), 1)
        self.assertNotIn("8822", ports)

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
        safety = [{"name": "S", "kind": "safety", "never": [{"agg": "Order", "in": ["CANCELLED"]}]}]
        rc, _, _ = self.run_check(body, invariants=self.LIVE + safety, timeout=0.3, reach_timeout=0.3)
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

    def test_every_broken_pattern_still_typechecks(self):
        # 壊れたモデルでも、生成物が Quint として通らなければ「TLC の実行に失敗」としか言えない
        with tempfile.TemporaryDirectory() as d:
            for name in PATTERNS:
                if name in ("a12_states_empty", "b11_requires_agg_typo", "b14_inv_agg_typo"):
                    continue  # 条件の集約が無い → 変換の時点で断る
                with self.subTest(name):
                    f = Path(d) / f"{name}.qnt"
                    f.write_text(generate(build_pattern(name)), encoding="utf-8")
                    tc = subprocess.run([os.environ["QUINT_BIN"], "typecheck", str(f)], capture_output=True, text=True)
                    self.assertEqual(tc.returncode, 0, (tc.stdout + tc.stderr)[-1500:])  # 2 つのモジュールとも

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


@unittest.skipUnless(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"),
                     "QUINT_BIN / QUINT_TLC 未設定のため、壊れたモデルの TLC 結合テストは省略")
class BrokenModelTlcTest(unittest.TestCase):
    """壊れたモデルを実際に TLC にかけ、黙って「違反なし」にならないことを確かめる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.quint = [os.environ["QUINT_BIN"]]

    def tearDown(self):
        self.tmp.cleanup()

    def prepare(self, name: str):
        q, gen = build(build_pattern(name))
        f = Path(self.tmp.name) / f"{name}.qnt"
        f.write_text(q, encoding="utf-8")
        return f, gen

    def tlc(self, name: str, inv: str = "allInvariants", step: str = "step"):
        f, gen = self.prepare(name)
        r = run_tlc(self.quint, f, inv, step, 120)
        self.assertNotEqual(r.status, "error", r.log[-1500:])
        return r, gen

    def loop(self, name: str) -> tuple[int, str]:
        f, gen = self.prepare(name)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check_loop(self.quint, f, gen, 120)
        return rc, buf.getvalue()

    def test_sound_model(self):
        self.assertEqual(self.tlc("a00_base")[0].status, "ok")
        r, _ = self.tlc("a00_base", "allQuiescent", "stepLive")  # 在庫が未登録だと引当が拒否され、出荷に届かない
        self.assertEqual(r.status, "violation")
        rc, out = self.loop("a00_base")
        self.assertEqual(rc, 0, out)

    def test_policy_without_agg_no_longer_gives_a_false_counterexample(self):
        # 直す前は Stock.Ship が「いつでも出せる利用者操作」になり、支払い前の出荷が反例として出ていた
        self.assertEqual(self.tlc("b04_policy_no_agg")[0].status, "ok")

    def test_race_between_aggregates_is_found(self):
        r, gen = self.tlc("b17_race_cancel_after_reserve")
        self.assertEqual(r.status, "violation")
        self.assertIn("NoReserveForCancelled", report_safety(r, gen)[0])

    def test_endless_policy_cycle_is_found(self):
        rc, out = self.loop("b05_policy_cycle")
        self.assertEqual(rc, EXIT_INCOMPLETE, out)
        self.assertIn("止まらない自動処理: あり", out)
        self.assertRegex(out, r"自動処理 P[io]ngOn\w+ が発火")  # 輪の手順が読める

    def test_endless_policy_cycle_that_hides_a_liveness_violation(self):
        # 起点の EVT が起きないので出荷は決して起きない（b01 と同じ壊れ方）のに、別の自動処理が
        # 回り続けて静止しないため、静止検査は通ってしまう。輪の検査がそれを知らせる
        r, _ = self.tlc("b06_policy_cycle_hides_liveness", "allQuiescent", "stepLive")
        self.assertEqual(r.status, "ok")
        rc, out = self.loop("b06_policy_cycle_hides_liveness")
        self.assertEqual(rc, EXIT_INCOMPLETE, out)
        self.assertIn("Tick", out)

    def test_models_that_used_to_fail_to_compile(self):
        for name in ("b07_dup_policy_name", "c01_empty", "c02_no_scenarios", "c05_terminal_everything"):
            with self.subTest(name):
                self.tlc(name)  # error にならない

    def test_unreachable_condition_makes_the_whole_check_incomplete(self):
        f, gen = self.prepare("a01_from_typo")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check(self.quint, f, gen, 120, 60, True)
        self.assertEqual(rc, EXIT_INCOMPLETE, buf.getvalue())
        self.assertIn("空振り: PaidEventuallyShipped", buf.getvalue())

    def test_two_checks_can_run_at_the_same_time(self):
        # 直す前は Apalache のポート 8822 を奪い合い、片方が「TLC の実行に失敗」になっていた
        from concurrent.futures import ThreadPoolExecutor
        f, _ = self.prepare("a00_base")
        with ThreadPoolExecutor(3) as ex:
            results = list(ex.map(lambda _: run_tlc(self.quint, f, "allInvariants", "step", 120), range(3)))
        self.assertEqual([r.status for r in results], ["ok"] * 3, [r.log[-300:] for r in results if r.status != "ok"])


def timer_model(timer: bool = True):
    """在庫は範囲外で生まれる（initial: FREE）。注文から一定時間後、支払い済みなら出荷する。"""
    m = build_pattern("b27_initial_instead_of_creation")
    p = next(p for p in m["policies"] if p["name"] == "ShipOnPaid")
    p["trg"] = "OrderPlaced"
    p["requires"] = [{"agg": "Order", "in": ["PAID"]}]
    if timer:
        p["timer"] = {"after": "注文から3日", "cancel_on": ["OrderCancelled"]}
    return m


def period_model(opener: str = "Scheduler"):
    """在庫の引当は売上の月が開いているときだけ。月は opener が開く。"""
    m = build_pattern("b27_initial_instead_of_creation")
    m["aggregates"].append({"name": "Period", "ctx": "o", "states": ["OPEN"],
                            "transitions": [{"from": "NONE", "to": "OPEN", "via": "OpenPeriod"}]})
    m["scenarios"].append({"name": "月を開く", "ctx": "o", "actor": opener, "agg": "Period", "cmd": "OpenPeriod",
                           "evt": "PeriodOpened"})
    next(p for p in m["policies"] if p["name"] == "ReserveOnPlaced")["requires"] = [{"agg": "Period", "in": ["OPEN"]}]
    m["invariants"] = [{"name": "PlacedIsReserved", "kind": "liveness", "when": {"agg": "Order", "in": ["PLACED"]},
                        "eventually": {"agg": "Stock", "in": ["RESERVED", "SHIPPED"]}}]
    return m


def hold_model(pull_on_cancel: bool = True):
    """S4（図書館の取り置き）の縮小版。連絡済みの取り置きは 7 日のタイマーで期限切れになり棚から下ろされる。
    利用者は期限より前に取り消せる。取り消しで下ろす POLICY が無ければ、本は棚に残る。"""
    m = {
        "aggregates": [
            {"name": "Hold", "ctx": "r", "states": ["NOTIFIED", "CANCELLED", "EXPIRED"],
             "transitions": [{"from": "NONE", "to": "NOTIFIED", "via": "NotifyHold"},
                             {"from": "NOTIFIED", "to": "CANCELLED", "via": "CancelHold"},
                             {"from": "NOTIFIED", "to": "EXPIRED", "via": "ExpireHold"}]},
            {"name": "Book", "ctx": "c", "states": ["ON_HOLD_SHELF", "PULLED"], "initial": "ON_HOLD_SHELF",
             "transitions": [{"from": "ON_HOLD_SHELF", "to": "PULLED", "via": "PullBook"}]},
        ],
        "scenarios": [
            {"name": "職員が取り置きを連絡する", "ctx": "r", "actor": "Staff", "agg": "Hold", "cmd": "NotifyHold",
             "evt": "HoldNotified"},
            {"name": "利用者が取り置きを取り消す", "ctx": "r", "actor": "Patron", "agg": "Hold", "cmd": "CancelHold",
             "evt": "HoldCancelled"},
        ],
        "policies": [
            {"name": "ExpireOnDeadline", "ctx": "r", "trg": "HoldNotified", "agg": "Hold", "cmd": "ExpireHold",
             "evt": "HoldExpired", "timer": {"after": "7 開館日", "cancel_on": ["HoldCancelled"]}},
            {"name": "PullOnExpiry", "ctx": "c", "trg": "HoldExpired", "agg": "Book", "cmd": "PullBook",
             "evt": "BookPulled"},
        ],
        "invariants": [{"name": "EndedHoldLeavesShelf", "kind": "liveness",
                        "when": {"agg": "Hold", "in": ["CANCELLED", "EXPIRED"]},
                        "eventually": {"agg": "Book", "in": ["PULLED"]}}],
    }
    if pull_on_cancel:
        m["policies"].append({"name": "PullOnCancel", "ctx": "c", "trg": "HoldCancelled", "agg": "Book",
                              "cmd": "PullBook", "evt": "BookPulled"})
    return m


def shelve_race_model():
    """S4-F11 の縮小版。取り置きにすると自動処理が本を棚に置く。取り消しで下ろす自動処理は、本が棚に
    あるときだけ効く。棚に置く前に取り消されると、あとから棚に置かれた本が残る（配送と人の操作の競合）。"""
    return {
        "aggregates": [
            {"name": "Hold", "ctx": "r", "states": ["PLACED", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "PLACED", "via": "PlaceHold"},
                             {"from": "PLACED", "to": "CANCELLED", "via": "CancelHold"}]},
            {"name": "Book", "ctx": "c", "states": ["CHECKED_IN", "ON_HOLD_SHELF"], "initial": "CHECKED_IN",
             "transitions": [{"from": "CHECKED_IN", "to": "ON_HOLD_SHELF", "via": "ShelveBook"},
                             {"from": "ON_HOLD_SHELF", "to": "CHECKED_IN", "via": "PullBook"}]},
        ],
        "scenarios": [
            {"name": "職員が取り置きにする", "ctx": "r", "actor": "Staff", "agg": "Hold", "cmd": "PlaceHold",
             "evt": "HoldPlaced"},
            {"name": "利用者が取り置きを取り消す", "ctx": "r", "actor": "Patron", "agg": "Hold", "cmd": "CancelHold",
             "evt": "HoldCancelled"},
        ],
        "policies": [
            {"name": "ShelveOnPlaced", "ctx": "c", "trg": "HoldPlaced", "agg": "Book", "cmd": "ShelveBook",
             "evt": "BookShelved"},
            {"name": "PullOnCancel", "ctx": "c", "trg": "HoldCancelled", "agg": "Book", "cmd": "PullBook",
             "evt": "BookPulled", "requires": [{"agg": "Book", "in": ["ON_HOLD_SHELF"]}]},
        ],
        "invariants": [{"name": "CancelledHoldLeavesShelf", "kind": "liveness",
                        "when": {"agg": "Hold", "in": ["CANCELLED"]},
                        "eventually": {"agg": "Book", "in": ["CHECKED_IN"]}}],
    }


class LiveScheduleTest(unittest.TestCase):
    def test_deliveries_and_timers_are_not_prioritised_over_human_operations(self):
        q, gen = build(hold_model())
        live = q.split("action stepLive = any {")[1].split("\n  }")[0].splitlines()
        self.assertIn("autoEnabled", live[1])  # 人でない actor の自発操作だけが先
        for act in ("fire_ExpireOnDeadline", "fire_PullOnExpiry", "deliver_Book_PullBook_0_0", "issue_1_CancelHold"):
            self.assertIn(act, live[2])  # 配送・発火・タイマー・人の操作は同じ枝（順不同）
        self.assertIn("en_fire_ExpireOnDeadline", q.split("val sysEnabled = ")[1].split("\n")[0])  # 静止の判定には入る
        inst = q.split("action stepInstant = any {")[1].split("\n  }")[0].splitlines()
        self.assertIn("instEnabled", inst[1])
        self.assertNotIn("fire_ExpireOnDeadline", inst[1])  # --instant-first でもタイマーは優先しない
        self.assertIn("fire_PullOnExpiry", inst[1])
        self.assertIn("fire_ExpireOnDeadline", inst[2])

    def test_schedule_note(self):
        from dml_to_quint import live_schedule_note
        _, gen = build(hold_model())
        self.assertIn("配送の前に人の操作が割り込む競合も", live_schedule_note(gen, False))
        note = live_schedule_note(gen, True)
        self.assertIn("タイマーの満了は人の操作と順不同", note)
        self.assertIn("この検査では見ていない", note)


@unittest.skipUnless(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"),
                     "QUINT_BIN / QUINT_TLC 未設定のため、変換の扱い（T1・タイマー・合否一覧）の TLC 結合テストは省略")
class SemanticsTlcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.quint = [os.environ["QUINT_BIN"]]

    def tearDown(self):
        self.tmp.cleanup()

    def tlc(self, m, inv="allInvariants", step="step"):
        q, gen = build(m)
        f = Path(self.tmp.name) / "m.qnt"
        f.write_text(q, encoding="utf-8")
        r = run_tlc(self.quint, f, inv, step, 120)
        self.assertNotEqual(r.status, "error", r.log[-1500:])
        return r, gen

    def test_system_scenario_with_policy_cmd_gives_no_false_counterexample(self):
        # 直す前は System の出荷シナリオが next の行き先で「人の操作」になり、支払い前に出荷できた
        self.assertEqual(self.tlc(build_pattern("b22_system_scenario_as_next_target"))[0].status, "ok")

    def test_timer_waits_for_its_requires_instead_of_being_rejected(self):
        # S2-#8: 時間が流れない変換でタイマーが早すぎて拒否され、二度と来なかった
        live = [{"name": "PaidShipped", "kind": "liveness", "when": {"agg": "Order", "in": ["PAID"]},
                 "eventually": {"agg": "Stock", "in": ["SHIPPED"]}}]
        m = timer_model()
        m["invariants"] = live
        self.assertEqual(self.tlc(m, "allQuiescent", "stepLive")[0].status, "ok")
        m = timer_model(timer=False)  # ふつうの POLICY は起点の直後に発火して拒否されうる
        m["invariants"] = live
        r, gen = self.tlc(m, "allQuiescent", "stepLive")
        self.assertEqual(r.status, "violation")
        self.assertIn("前提 requires: Order が PAID でない", "\n".join(describe_trace(r, gen)))

    def test_cancelled_timer_does_not_fire_later(self):
        # 取消のあとに注文が復活して支払われても、取り消したタイマーは満了しない
        def cancel_model(cancel_on):
            m = timer_model()
            next(p for p in m["policies"] if p["name"] == "ShipOnPaid")["timer"]["cancel_on"] = cancel_on
            m["aggregates"][0]["transitions"].append({"from": "CANCELLED", "to": "PLACED", "via": "Reinstate"})
            m["aggregates"].append({"name": "Flag", "ctx": "o", "states": ["SET"],
                                    "transitions": [{"from": "NONE", "to": "SET", "via": "MarkCancelled"}]})
            m["scenarios"] += [{"name": "客が復活させる", "ctx": "o", "actor": "U", "agg": "Order", "cmd": "Reinstate",
                                "evt": "OrderReinstated"}]
            m["policies"].append({"name": "MarkOnCancel", "ctx": "o", "trg": "OrderCancelled", "agg": "Flag",
                                  "cmd": "MarkCancelled", "evt": "FlagSet"})
            m["invariants"] = [{"name": "NoShipAfterCancel", "kind": "safety",
                                "never": [{"agg": "Flag", "in": ["SET"]}, {"agg": "Stock", "in": ["SHIPPED"]}]}]
            return m
        self.assertEqual(self.tlc(cancel_model(["OrderCancelled"]))[0].status, "ok")
        self.assertEqual(self.tlc(cancel_model([]))[0].status, "violation")

    def test_scheduler_is_assumed_to_run_eventually_in_liveness(self):
        # S3-#10: 定時バッチ（Scheduler）が「誰もやらない」経路が liveness の反例になっていた
        for step in ("stepLive", "stepInstant"):  # 既定の順序でも、定時バッチは配送まで人の操作より先
            with self.subTest(step):
                self.assertEqual(self.tlc(period_model("Scheduler"), "allQuiescent", step)[0].status, "ok")
        r, gen = self.tlc(period_model("Accountant"), "allQuiescent", "stepLive")  # 人なら待たない
        self.assertEqual(r.status, "violation")
        text = "\n".join(report_quiet(r, gen))
        self.assertIn("PlacedIsReserved", text)
        self.assertIn("を拒否 — 前提 requires: Period が OPEN でない（いま NONE）", text)  # S3-#10

    def test_human_can_act_before_a_timer_expires_in_liveness(self):
        # S4-F13: タイマーの満了が人の操作より必ず先に起き、「期限内に取り消す」経路が探索されず、
        # 取り消しで下ろす POLICY を消しても「網羅して違反なし」のままだった
        for step in ("stepLive", "stepInstant"):
            with self.subTest(step):
                self.assertEqual(self.tlc(hold_model(), "allQuiescent", step)[0].status, "ok")
                r, gen = self.tlc(hold_model(pull_on_cancel=False), "allQuiescent", step)
                self.assertEqual(r.status, "violation")
                text = "\n".join(report_quiet(r, gen))
                self.assertIn("EndedHoldLeavesShelf", text)
                self.assertIn("利用者が取り置きを取り消す", text)
                self.assertNotIn("ExpireOnDeadline", text)  # 満了より先に取り消している

    def test_race_between_delivery_and_human_is_found(self):
        # S4-F11: 配送が必ず人の操作より先だと、棚に置く前の取り消しが探索されなかった。
        # 既定（stepLive）はその競合を反例にする。--instant-first（stepInstant）は見ない
        r, gen = self.tlc(shelve_race_model(), "allQuiescent", "stepLive")
        self.assertEqual(r.status, "violation")
        text = "\n".join(report_quiet(r, gen))
        self.assertIn("CancelledHoldLeavesShelf", text)
        self.assertIn("Book が ON_HOLD_SHELF でない", text)  # 取り消しで下ろす自動処理が早すぎて拒否された
        self.assertEqual(self.tlc(shelve_race_model(), "allQuiescent", "stepInstant")[0].status, "ok")

    def test_s1_close_while_promotion_in_flight_is_found(self):
        # S1: 休診で閉じる（人の操作）が繰り上げの配送中に割り込み、HELD / ASSIGNING の枠を閉じて
        # 繰り上げた患者が宙に浮く。配送を優先する順序では 1,613 状態で「違反なし」になっていた
        import yaml
        src = Path(__file__).resolve().parents[5] / "docs/eventstorming/eventstorming-20261204-1000.dml.yaml"
        if not src.exists():
            self.skipTest("S1 の DML が無い")
        m = yaml.safe_load(src.read_text(encoding="utf-8"))
        slot = next(a for a in m["aggregates"] if a["name"] == "Slot")
        close = next(t for t in slot["transitions"] if t["via"] == "CloseSlotsForAbsence")
        self.assertEqual(self.tlc(m, "allQuiescent", "stepLive")[0].status, "ok")  # D10 の守り（OPEN / BOOKED だけ）
        close["from"] = ["OPEN", "BOOKED", "HELD"]  # 守りを外した旧版
        r, gen = self.tlc(m, "allQuiescent", "stepLive")
        self.assertEqual(r.status, "violation")
        self.assertIn("休診", "\n".join(report_quiet(r, gen)))
        self.assertEqual(self.tlc(m, "allQuiescent", "stepInstant")[0].status, "ok")  # 配送優先では隠れる

    def test_check_reports_the_liveness_order(self):
        q, gen = build(hold_model(pull_on_cancel=False))
        f = Path(self.tmp.name) / "m.qnt"
        f.write_text(q, encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check(self.quint, f, gen, 120, 60, False)
        self.assertEqual(rc, 1, buf.getvalue())
        self.assertIn("ℹ liveness の順序", buf.getvalue())
        self.assertEqual(gen.check_summary["liveness_order"], "interleaved")

    def test_each_invariant_gets_its_own_result_and_json(self):
        m = build_pattern("b17_race_cancel_after_reserve")
        q, gen = build(m)
        f = Path(self.tmp.name) / "m.qnt"
        f.write_text(q, encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = check(self.quint, f, gen, 120, 60, True)
        out = buf.getvalue()
        self.assertEqual(rc, 1, out)
        res = {r["name"]: r["result"] for r in gen.check_summary["invariants"]}
        self.assertEqual(res["NoReserveForCancelled"], "violated")
        self.assertEqual(res["NoShipWithoutPay"], "ok")  # 破れた条件を除いて検査し直した
        self.assertEqual(gen.check_summary["overall"], "counterexample")
        self.assertIn("不変条件ごとの結果", out)
        self.assertIn("safety（残り", out)


if __name__ == "__main__":
    unittest.main()
