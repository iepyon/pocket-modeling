#!/usr/bin/env python3
"""stateCondition の量化（every: すべての件が / none: どの件も…でない）のテスト。

多重の集約（aggregates[].instances）の既定の条件は「いずれかの件が」（∃）。every / none で ∀ を書ける。
変換（dml_to_quint.py）・反例の説明・到達確認・HTML の読み下し・スキーマ・dmlctl refs/rename・POLICY の排他判定。
TLC での検査は QUINT_BIN と QUINT_TLC があるときだけ。
実行: python3 -m pytest -q scripts/tests/test_dml_to_quint_forall.py
"""

from __future__ import annotations

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import eventstorming_build as eb  # noqa: E402
from dml_filters.refs import apply_rename, collect_refs  # noqa: E402
from dml_filters.shared import policies_exclusive  # noqa: E402
from dml_to_quint import build, describe_trace, inbox_reasons, run_tlc  # noqa: E402
from validate_dml import validate_dml_text  # noqa: E402

NOBODY_EVERY = {"agg": "WaitlistEntry", "every": True, "in": ["NONE", "CANCELLED", "FULFILLED"]}
NOBODY_NONE = {"agg": "WaitlistEntry", "none": True, "in": ["WAITING"]}
# ∃ で「誰も待っていない」を書こうとした回避策（S1 の書き方）: 「ある件が待っていない」にしかならない
NOBODY_EXISTS = {"agg": "WaitlistEntry", "in": ["NONE", "CANCELLED", "FULFILLED"]}


def clinic(nobody: dict, n: int = 2) -> dict:
    """S1 に似せた最小のモデル。取消で枠を保留（HELD）にし、キャンセル待ちがいれば繰り上げ、
    誰も待っていなければ枠を空き（OPEN）に戻す。空いた枠に待っている人がいてはならない。"""
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "患者が予約を取り消す", "prose": "x"}],
        "aggregates": [
            {"name": "Slot", "ctx": "c", "initial": "BOOKED", "states": ["BOOKED", "HELD", "OPEN"],
             "transitions": [{"from": "BOOKED", "to": "HELD", "via": "CancelBooking"},
                             {"from": "HELD", "to": "OPEN", "via": "ReleaseHeldSlot"},
                             {"from": "HELD", "to": "BOOKED", "via": "AssignSlot"}]},
            {"name": "WaitlistEntry", "ctx": "c", "instances": n, "states": ["WAITING", "CANCELLED", "FULFILLED"],
             "transitions": [{"from": "NONE", "to": "WAITING", "via": "JoinWaitlist"},
                             {"from": "WAITING", "to": "CANCELLED", "via": "LeaveWaitlist"},
                             {"from": "WAITING", "to": "FULFILLED", "via": "FulfillEntry"}]},
        ],
        "scenarios": [
            {"name": "患者が予約を取り消す", "ctx": "c", "actor": "Patient", "agg": "Slot", "cmd": "CancelBooking",
             "evt": "SlotHeld"},
            {"name": "患者がキャンセル待ちに登録する", "ctx": "c", "actor": "Patient", "agg": "WaitlistEntry",
             "cmd": "JoinWaitlist", "evt": "WaitlistJoined",
             "requires": [{"agg": "Slot", "in": ["BOOKED", "HELD"]}]},
            {"name": "患者がキャンセル待ちをやめる", "ctx": "c", "actor": "Patient", "agg": "WaitlistEntry",
             "cmd": "LeaveWaitlist", "evt": "WaitlistLeft"},
        ],
        "policies": [
            {"name": "PromoteWaitlistOnHold", "ctx": "c", "trg": "SlotHeld", "agg": "Slot", "cmd": "AssignSlot",
             "evt": "SlotAssigned", "requires": [{"agg": "WaitlistEntry", "in": ["WAITING"]}]},
            {"name": "ReleaseHeldSlotWhenNobodyWaits", "ctx": "c", "trg": "SlotHeld", "agg": "Slot",
             "cmd": "ReleaseHeldSlot", "evt": "SlotReleased", "requires": [copy.deepcopy(nobody)]},
            {"name": "FulfillOnAssign", "ctx": "c", "trg": "SlotAssigned", "agg": "WaitlistEntry",
             "cmd": "FulfillEntry", "evt": "EntryFulfilled"},
        ],
        "invariants": [{"name": "NobodyWaitsForAnOpenSlot", "kind": "safety",
                        "never": [{"agg": "Slot", "in": ["OPEN"]}, {"agg": "WaitlistEntry", "in": ["WAITING"]}]}],
    }


def body(q: str, action: str) -> str:
    return q.split(f"action {action} = all {{")[1].split("\n  }")[0]


class ConverterTest(unittest.TestCase):
    def test_every_is_a_conjunction_over_instances(self):
        q, _ = build(clinic(NOBODY_EVERY))
        d = body(q, "deliver_Slot_ReleaseHeldSlot_0_0")
        self.assertIn('((st_WaitlistEntry_0 == "NONE" or st_WaitlistEntry_0 == "CANCELLED" or '
                      'st_WaitlistEntry_0 == "FULFILLED") and (st_WaitlistEntry_1 == "NONE" or ', d)

    def test_none_is_every_over_the_complement(self):
        q, gen = build(clinic(NOBODY_NONE))
        d = body(q, "deliver_Slot_ReleaseHeldSlot_0_0")
        self.assertIn('(st_WaitlistEntry_0 == "NONE" or st_WaitlistEntry_0 == "CANCELLED" or '
                      'st_WaitlistEntry_0 == "FULFILLED") and (st_WaitlistEntry_1', d)
        self.assertNotIn('== "WAITING"', d)
        self.assertEqual(gen.m.eff_states(NOBODY_NONE), ["NONE", "CANCELLED", "FULFILLED"])

    def test_exists_stays_a_disjunction(self):
        q, _ = build(clinic(NOBODY_EXISTS))
        d = body(q, "deliver_Slot_ReleaseHeldSlot_0_0")
        self.assertIn(') or (st_WaitlistEntry_1 == "NONE"', d)

    def test_every_on_a_single_instance_is_the_plain_form(self):
        plain, _ = build(clinic(NOBODY_EXISTS, n=1))
        every, _ = build(clinic(NOBODY_EVERY, n=1))
        self.assertEqual(plain, every)

    def test_none_on_a_single_instance_is_not_in(self):
        q, _ = build(clinic(NOBODY_NONE, n=1))
        d = body(q, "deliver_Slot_ReleaseHeldSlot_0_0")
        self.assertIn('(st_WaitlistEntry == "NONE" or st_WaitlistEntry == "CANCELLED" or '
                      'st_WaitlistEntry == "FULFILLED")', d)

    def test_senders_with_different_quantifiers_are_different_messages(self):
        m = clinic(NOBODY_EVERY)
        m["scenarios"].append({"name": "受付が枠を戻す", "ctx": "c", "actor": "Staff", "agg": "Slot",
                               "cmd": "ReleaseHeldSlot", "evt": "SlotReleased", "requires": [NOBODY_EXISTS]})
        _, gen = build(m)
        self.assertEqual(len([x for x in gen.m.msgs if x.key == ("Slot", "ReleaseHeldSlot")]), 2)

    def test_every_and_none_in_never_cover_all_instances(self):
        m = clinic(NOBODY_EVERY)
        m["invariants"] = [{"name": "OpenWhileAllWaiting", "kind": "safety",
                            "never": [{"agg": "Slot", "in": ["OPEN"]},
                                      {"agg": "WaitlistEntry", "every": True, "in": ["WAITING"]}]}]
        q, gen = build(m)
        self.assertEqual(len(gen.safety[0][1]), 1)  # 件を選ばない: 組は 1 つ
        line = next(ln for ln in q.splitlines() if "val inv_OpenWhileAllWaiting" in ln)
        self.assertIn('(st_WaitlistEntry_0 == "WAITING"), (st_WaitlistEntry_1 == "WAITING")', line)
        # every / none は件を数えないので「instances より多く並べている」の警告は出ない
        m["invariants"][0]["never"] += [{"agg": "WaitlistEntry", "none": True, "in": ["FULFILLED"]}] * 2
        _, gen = build(m)
        self.assertFalse([w for w in gen.m.warnings if "決して破れません" in w], gen.m.warnings)

    def test_liveness_with_every(self):
        m = clinic(NOBODY_EVERY)
        m["invariants"] = [{"name": "HeldSlotEndsWhenNobodyWaits", "kind": "liveness",
                            "when": {"agg": "WaitlistEntry", "none": True, "in": ["WAITING"]},
                            "eventually": {"agg": "WaitlistEntry", "every": True, "in": ["NONE", "CANCELLED",
                                                                                         "FULFILLED"]}}]
        q, gen = build(m)
        self.assertEqual(len(gen.liveness[0][1]), 1)  # when が every / none なら件ごとに分けない
        line = next(ln for ln in q.splitlines() if "val quiet_HeldSlotEndsWhenNobodyWaits" in ln)
        self.assertIn("(not((", line)
        self.assertIn(" and (st_WaitlistEntry_1", line)

    def test_reject_reasons(self):
        _, gen = build(clinic(NOBODY_EVERY))
        st = {"st_Slot": '"HELD"', "st_WaitlistEntry_0": '"NONE"', "st_WaitlistEntry_1": '"WAITING"'}
        self.assertEqual(inbox_reasons("Slot.ReleaseHeldSlot", st, gen), [
            "前提 requires「すべての WaitlistEntry が NONE / CANCELLED / FULFILLED」: WaitlistEntry#1 が "
            "NONE / CANCELLED / FULFILLED でない（いま WaitlistEntry#0 NONE・WaitlistEntry#1 WAITING）"])
        _, gen = build(clinic(NOBODY_NONE))
        self.assertEqual(inbox_reasons("Slot.ReleaseHeldSlot", st, gen), [
            "前提 requires「どの WaitlistEntry も WAITING でない」: WaitlistEntry#1 が WAITING にある"
            "（いま WaitlistEntry#0 NONE・WaitlistEntry#1 WAITING）"])
        _, gen = build(clinic(NOBODY_NONE, n=1))
        st1 = {"st_Slot": '"HELD"', "st_WaitlistEntry": '"WAITING"'}
        self.assertEqual(inbox_reasons("Slot.ReleaseHeldSlot", st1, gen),
                         ["前提 requires: WaitlistEntry が WAITING にある（いま WAITING）"])

    def test_reach_text(self):
        m = clinic(NOBODY_EVERY)
        m["invariants"] = [{"name": "X", "kind": "liveness",
                            "when": {"agg": "WaitlistEntry", "every": True, "in": ["WAITING"]},
                            "eventually": {"agg": "Slot", "in": ["BOOKED"]}},
                           {"name": "Y", "kind": "liveness",
                            "when": {"agg": "WaitlistEntry", "none": True, "in": ["WAITING"]},
                            "eventually": {"agg": "Slot", "in": ["BOOKED"]}}]
        _, gen = build(m)
        shown = [r[1] for r in gen.reach]
        self.assertEqual(shown, ["WaitlistEntry（2 件すべて）が WAITING", "WaitlistEntry（2 件のどれも）が WAITING でない"])
        self.assertEqual(len(gen.reach[0][3]), 2)  # 件ごとに 1 項

    def test_branch_requires_some_and_none_cover_all_cases(self):
        m = clinic(NOBODY_EVERY)
        m["scenarios"][0].pop("evt")
        m["scenarios"][0]["brs"] = [
            {"evt": "SlotHeld", "requires": [{"agg": "WaitlistEntry", "in": ["WAITING"]}]},
            {"evt": "SlotReleasedAtOnce", "requires": [NOBODY_NONE]},
        ]
        _, gen = build(m)
        self.assertFalse([w for w in gen.m.warnings if "どの分岐の前提" in w], gen.m.warnings)
        m["scenarios"][0]["brs"][1]["requires"] = [NOBODY_EVERY]
        _, gen = build(m)
        self.assertFalse([w for w in gen.m.warnings if "どの分岐の前提" in w], gen.m.warnings)
        # 「ある件が WAITING」と「すべての件が WAITING」では、誰も待っていないときが漏れる
        m["scenarios"][0]["brs"][1]["requires"] = [{"agg": "WaitlistEntry", "every": True, "in": ["WAITING"]}]
        _, gen = build(m)
        self.assertTrue([w for w in gen.m.warnings if "どの分岐の前提" in w], gen.m.warnings)


class SurroundingsTest(unittest.TestCase):
    def test_schema(self):
        ok = {"invariants": [{"name": "A", "kind": "safety", "never": [NOBODY_EVERY, NOBODY_NONE]}]}
        self.assertEqual(validate_dml_text(yaml.safe_dump(ok, allow_unicode=True)), [])
        both = {"invariants": [{"name": "A", "kind": "safety",
                                "never": [{"agg": "W", "in": ["X"], "every": True, "none": True}]}]}
        self.assertTrue(validate_dml_text(yaml.safe_dump(both)))
        bad = {"policies": [{"name": "P", "ctx": "c", "requires": [{"agg": "W", "in": ["X"], "all": True}]}]}
        self.assertTrue(validate_dml_text(yaml.safe_dump(bad)))

    def test_requires_text(self):
        gl = {"WaitlistEntry": "キャンセル待ち", "WAITING": "待ち中"}
        inst = {"WaitlistEntry": 2}
        self.assertEqual(eb.requires_text([{"agg": "WaitlistEntry", "in": ["WAITING"]}], gl, instances=inst),
                         "いずれかのキャンセル待ちが 待ち中 のとき")
        self.assertEqual(eb.requires_text([{"agg": "WaitlistEntry", "every": True, "in": ["WAITING"]}], gl,
                                          instances=inst), "すべてのキャンセル待ちが 待ち中 のとき")
        self.assertEqual(eb.requires_text([NOBODY_NONE], gl, instances=inst), "どのキャンセル待ちも 待ち中 でないとき")
        one = {"WaitlistEntry": 1}
        self.assertEqual(eb.requires_text([NOBODY_NONE], gl, instances=one), "キャンセル待ちが 待ち中 でないとき")
        self.assertEqual(eb.requires_text([{"agg": "WaitlistEntry", "every": True, "in": ["WAITING"]}], gl,
                                          instances=one), "キャンセル待ちが 待ち中 のとき")
        self.assertEqual(eb.requires_text([{"agg": "WaitlistEntry", "in": ["WAITING"]}], gl),
                         "キャンセル待ちが 待ち中 のとき")  # 件数を知らなければ従来どおり

    def test_html_cards_read_the_quantifier(self):
        html = eb.render_policy_cards(clinic(NOBODY_NONE), {})
        self.assertIn("どのWaitlistEntryも WAITING でないとき", html)
        self.assertIn("いずれかのWaitlistEntryが WAITING のとき", html)

    def test_policies_exclusive_with_none(self):
        some = {"requires": [{"agg": "W", "in": ["WAITING"]}]}
        nobody = {"requires": [{"agg": "W", "none": True, "in": ["WAITING"]}]}
        self.assertTrue(policies_exclusive(some, nobody))
        self.assertTrue(policies_exclusive(nobody, some))
        self.assertFalse(policies_exclusive(nobody, {"requires": [{"agg": "W", "in": ["WAITING", "DONE"]}]}))
        self.assertFalse(policies_exclusive(nobody, nobody))

    def test_refs_and_rename_walk_quantified_conditions(self):
        m = clinic(NOBODY_NONE)
        occ = collect_refs(m, "WAITING")["occurrences"]
        self.assertTrue(any("policies[1].requires[0]" in str(o) for o in occ), occ)
        apply_rename(m, "WAITING", "QUEUED")
        self.assertEqual(m["policies"][1]["requires"][0], {"agg": "WaitlistEntry", "none": True, "in": ["QUEUED"]})


@unittest.skipUnless(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"),
                     "QUINT_BIN / QUINT_TLC 未設定のため、量化の TLC 結合テストは省略")
class ForallTlcTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.quint = [os.environ["QUINT_BIN"]]

    def tearDown(self):
        self.tmp.cleanup()

    def tlc(self, m):
        q, gen = build(m)
        f = Path(self.tmp.name) / "m.qnt"
        f.write_text(q, encoding="utf-8")
        r = run_tlc(self.quint, f, "allInvariants", "step", 120)
        self.assertNotEqual(r.status, "error", r.log[-1500:])
        return r, gen

    def test_exists_workaround_releases_the_slot_while_someone_waits(self):
        r, gen = self.tlc(clinic(NOBODY_EXISTS))
        self.assertEqual(r.status, "violation")
        text = "\n".join(describe_trace(r, gen))
        self.assertIn("Slot: HELD → OPEN", text)
        self.assertIn("WaitlistEntry#", text)

    def test_forall_is_verified(self):
        for nobody in (NOBODY_EVERY, NOBODY_NONE):
            with self.subTest(nobody=nobody):
                self.assertEqual(self.tlc(clinic(nobody))[0].status, "ok")


if __name__ == "__main__":
    unittest.main()
