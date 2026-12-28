#!/usr/bin/env python3
"""dml_to_quint.py の「同じ種類の集約を複数件」（aggregates[].instances）のテスト。

生成される .qnt の形は Quint CLI なしで確かめる。TLC での検査は QUINT_BIN と QUINT_TLC があるときだけ
（既存の test_dml_to_quint.py と同じ流儀）。
実行: python3 -m pytest -q scripts/tests/test_dml_to_quint_instances.py
"""

from __future__ import annotations

import contextlib
import copy
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from broken_models import PATTERNS, build_pattern  # noqa: E402
from dml_to_quint import (  # noqa: E402
    TlcResult, check, describe_trace, diagnose, inbox_reasons, report_quiet, run_tlc,
)

import dml_to_quint as _dq  # noqa: E402


# このファイルは生成の形（出す手と配送が別の手）を確かめる。発行と配送をまとめた形（既定）は
# test_dml_to_quint_fuse.py が確かめる
def build(dml: dict, duplicates: bool = False, fuse: bool | None = False):
    return _dq.build(dml, duplicates, fuse)


def generate(dml: dict, duplicates: bool = False, fuse: bool | None = False) -> str:
    return _dq.generate(dml, duplicates, fuse)


def double_booking(n: int = 2) -> dict:
    """予約（Booking）を 2 人が同じ枠に入れられる。前提なし → 2 件が同時に確定しうる。"""
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "患者が予約する", "prose": "x"}],
        "aggregates": [
            {"name": "Booking", "ctx": "r", "instances": n, "states": ["CONFIRMED", "CANCELLED"],
             "transitions": [{"from": "NONE", "to": "CONFIRMED", "via": "ConfirmBooking"},
                             {"from": "CONFIRMED", "to": "CANCELLED", "via": "CancelBooking"}]},
        ],
        "scenarios": [
            {"name": "患者が予約する", "ctx": "r", "actor": "Patient", "agg": "Booking", "cmd": "ConfirmBooking",
             "evt": "BookingConfirmed", "next": "患者が取り消す"},
            {"name": "患者が取り消す", "ctx": "r", "actor": "Patient", "agg": "Booking", "cmd": "CancelBooking",
             "evt": "BookingCancelled"},
        ],
        "invariants": [{"name": "NoDoubleBooking", "kind": "safety",
                        "never": [{"agg": "Booking", "in": ["CONFIRMED"]}, {"agg": "Booking", "in": ["CONFIRMED"]}]}],
    }


def slot_first(n: int = 2) -> dict:
    """枠（Slot・1 件）を先に押さえ、押さえた結果で申込を確定する（取り合いの正しい直し方）。"""
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "患者が申し込む", "prose": "x"}],
        "aggregates": [
            {"name": "Booking", "ctx": "r", "instances": n, "states": ["REQUESTED", "CONFIRMED"],
             "transitions": [{"from": "NONE", "to": "REQUESTED", "via": "RequestBooking"},
                             {"from": "REQUESTED", "to": "CONFIRMED", "via": "ConfirmBooking"}]},
            {"name": "Slot", "ctx": "r", "initial": "OPEN", "states": ["OPEN", "TAKEN"],
             "transitions": [{"from": "OPEN", "to": "TAKEN", "via": "TakeSlot"}]},
        ],
        "scenarios": [
            {"name": "患者が申し込む", "ctx": "r", "actor": "Patient", "agg": "Booking", "cmd": "RequestBooking",
             "evt": "BookingRequested"},
        ],
        "policies": [
            {"name": "TakeSlotOnRequest", "ctx": "r", "trg": "BookingRequested", "agg": "Slot", "cmd": "TakeSlot",
             "evt": "SlotTaken"},
            {"name": "ConfirmOnSlotTaken", "ctx": "r", "trg": "SlotTaken", "agg": "Booking", "cmd": "ConfirmBooking",
             "evt": "BookingConfirmed"},
        ],
        "invariants": [{"name": "NoDoubleBooking", "kind": "safety",
                        "never": [{"agg": "Booking", "in": ["CONFIRMED"]}, {"agg": "Booking", "in": ["CONFIRMED"]}]}],
    }


def expiring(n: int = 2, timer: bool = True) -> dict:
    """申込（多重）の EVT から同じ申込への自動処理（件を引き継ぐ）。liveness は件ごと。"""
    pol = {"name": "ExpireUnconfirmed", "ctx": "r", "trg": "BookingRequested", "agg": "Booking",
           "cmd": "ExpireBooking", "evt": "BookingExpired"}
    if timer:
        pol["timer"] = {"after": "P1D", "cancel_on": ["BookingConfirmed"]}
    else:
        pol["requires"] = [{"agg": "Booking", "in": ["CONFIRMED"]}]  # 対象自身の件の前提（わざと満たせない）
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "患者が申し込む", "prose": "x"}],
        "aggregates": [
            {"name": "Booking", "ctx": "r", "instances": n, "states": ["REQUESTED", "CONFIRMED", "EXPIRED"],
             "transitions": [{"from": "NONE", "to": "REQUESTED", "via": "RequestBooking"},
                             {"from": "REQUESTED", "to": "CONFIRMED", "via": "ConfirmBooking"},
                             {"from": "REQUESTED", "to": "EXPIRED", "via": "ExpireBooking"}]},
        ],
        "scenarios": [
            {"name": "患者が申し込む", "ctx": "r", "actor": "Patient", "agg": "Booking", "cmd": "RequestBooking",
             "evt": "BookingRequested", "next": "受付が確定する"},
            {"name": "受付が確定する", "ctx": "r", "actor": "Staff", "agg": "Booking", "cmd": "ConfirmBooking",
             "evt": "BookingConfirmed"},
        ],
        "policies": [pol],
        "invariants": [{"name": "RequestIsResolved", "kind": "liveness",
                        "when": {"agg": "Booking", "in": ["REQUESTED"]},
                        "eventually": {"agg": "Booking", "in": ["CONFIRMED", "EXPIRED"]}}],
    }


class SameOutputTest(unittest.TestCase):
    def test_instances_one_is_identical_to_unspecified(self):
        for name in PATTERNS:
            with self.subTest(name=name):
                m = build_pattern(name)
                if any(isinstance(a, dict) and "instances" in a for a in m.get("aggregates") or []):
                    continue
                one = copy.deepcopy(m)
                for a in one.get("aggregates") or []:
                    if isinstance(a, dict):
                        a["instances"] = 1
                try:
                    self.assertEqual(generate(m), generate(one))
                except SystemExit:
                    pass  # 条件の集約が無いパターン（exit 2）はどちらも同じく落ちる

    def test_instance_patterns_warn_as_expected(self):
        ws = build(build_pattern("b30_instances_more_conditions_than_instances"))[1].m.warnings
        self.assertTrue(any("決して破れません" in w for w in ws), ws)
        q, gen = build(build_pattern("b29_instances_correlated_timer"))
        self.assertIn('pend.contains("CancelUnpaid/1")', q)
        self.assertIn('pend.exclude(Set("CancelUnpaid/1"))', q)  # 同じ件の支払いで取り消す

    def test_invalid_instances_warns_and_uses_one(self):
        m = double_booking(5)
        q, gen = build(m)
        self.assertIn("var st_Booking: str", q)
        self.assertTrue(any("instances: 5" in w for w in gen.m.warnings), gen.m.warnings)


class MultiShapeTest(unittest.TestCase):
    def test_state_is_one_variable_per_instance(self):
        q, gen = build(double_booking(3))
        for i in range(3):
            self.assertIn(f"var st_Booking_{i}: str", q)
            self.assertIn(f"st_Booking_{i}' = \"NONE\"", q)
        self.assertNotIn("var st_Booking: str", q)
        self.assertTrue(any("instances: 3" in w and "状態数が急増" in w for w in gen.m.warnings), gen.m.warnings)

    def test_user_operation_is_one_move_per_instance(self):
        q, gen = build(double_booking())
        self.assertIn("action issue_0_ConfirmBooking_n0 = all {", q)
        self.assertIn("action issue_0_ConfirmBooking_n1 = all {", q)
        self.assertIn('inbox.union(Set("Booking.ConfirmBooking/1"))', q)
        # 配送は件ごと: 件 1 へのメッセージは件 1 の状態だけを動かす
        self.assertIn("action deliver_Booking_ConfirmBooking_n1_0_0 = all {", q)
        self.assertEqual(gen.meta["deliver_Booking_ConfirmBooking_n1_0_0"]["var"], "st_Booking_1")
        self.assertIn("Booking#1.ConfirmBooking を配送 → Booking#1: NONE → CONFIRMED（BookingConfirmed）",
                      gen.desc.values())

    def test_next_condition_is_per_instance_on_the_same_aggregate(self):
        q, _ = build(double_booking())
        # 件 0 の予約の後でだけ件 0 を取り消せる（覚える EVT に件の番号が付く）
        self.assertIn('emitted.union(Set("BookingConfirmed/0"))', q)
        block = q.split("action issue_1_CancelBooking_n0 = all {")[1].split("}")[0]
        self.assertIn('emitted.contains("BookingConfirmed/0")', block)
        self.assertNotIn('emitted.contains("BookingConfirmed/1")', block)

    def test_same_aggregate_twice_in_never_means_two_different_instances(self):
        q, gen = build(double_booking(3))
        line = next(ln for ln in q.splitlines() if "val inv_NoDoubleBooking" in ln)
        # 3 件から 2 件を選ぶ組み合わせ 3 通り（同じ件どうしの組は無い）
        self.assertEqual(line.count("and {"), 3, line)
        self.assertNotIn('(st_Booking_0 == "CONFIRMED"), (st_Booking_0 == "CONFIRMED")', line)
        self.assertEqual(len(gen.safety[0][1]), 3)

    def test_never_with_more_conditions_than_instances_warns(self):
        m = double_booking()
        m["invariants"][0]["never"].append({"agg": "Booking", "in": ["CONFIRMED"]})
        _, gen = build(m)
        self.assertTrue(any("決して破れません" in w and "instances は 2" in w for w in gen.m.warnings), gen.m.warnings)

    def test_single_condition_on_multi_aggregate_is_exists(self):
        m = slot_first()
        m["invariants"] = [{"name": "TakenOnlyIfConfirmed", "kind": "safety",
                            "never": [{"agg": "Slot", "in": ["OPEN"]}, {"agg": "Booking", "in": ["CONFIRMED"]}]}]
        q, _ = build(m)
        line = next(ln for ln in q.splitlines() if "val inv_TakenOnlyIfConfirmed" in ln)
        self.assertIn('st_Booking_0 == "CONFIRMED"', line)
        self.assertIn('st_Booking_1 == "CONFIRMED"', line)
        self.assertTrue(line.startswith("  val inv_TakenOnlyIfConfirmed = not(or {"), line)

    def test_uncorrelated_policy_is_delivered_to_an_accepting_instance(self):
        q, gen = build(slot_first())
        # Slot（1 件）の EVT から Booking へ: 件を引き継げないので「受け付けられる件へ」
        self.assertIn('inbox.union(Set("Booking.ConfirmBooking"))', q)
        self.assertIn("action deliver_Booking_ConfirmBooking_a0_0_0 = all {", q)
        self.assertIn("action deliver_Booking_ConfirmBooking_a1_0_0 = all {", q)
        rej = q.split("action reject_Booking_ConfirmBooking_a = all {")[1].split("\n  }")[0]
        self.assertIn('st_Booking_0 == "REQUESTED"', rej)
        self.assertIn('st_Booking_1 == "REQUESTED"', rej)
        self.assertTrue(any("ConfirmOnSlotTaken" in n and "引き継げません" in n for n in gen.m.notes), gen.m.notes)
        # Booking の EVT から Slot（1 件）へは件の番号が要らない
        self.assertIn('pend.union(Set("TakeSlotOnRequest"))', q)
        self.assertNotIn("TakeSlotOnRequest/", q)

    def test_correlated_policy_keeps_the_instance(self):
        q, gen = build(expiring())
        self.assertIn('pend.union(Set("ExpireUnconfirmed/1"))', q)
        fire = q.split("action fire_ExpireUnconfirmed_n1 = all {")[1].split("\n  }")[0]
        self.assertIn('pend.contains("ExpireUnconfirmed/1")', fire)
        self.assertIn('inbox.union(Set("Booking.ExpireBooking/1"))', fire)
        self.assertIn('st_Booking_1 == "REQUESTED"', fire)  # タイマーは同じ件が受け付けられるときに満了
        self.assertNotIn("st_Booking_0", fire.split("st_Booking_0' =")[0])
        # 取消（cancel_on）は同じ件のタイマーだけを取り消す
        conf = q.split("action deliver_Booking_ConfirmBooking_n0_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('pend.exclude(Set("ExpireUnconfirmed/0"))', conf)
        self.assertNotIn("ExpireUnconfirmed/1", conf)
        self.assertNotIn("Booking.ExpireBooking\"", q)  # 件の無いメッセージは出ない

    def test_requires_on_own_aggregate_is_the_target_instance(self):
        q, _ = build(expiring(timer=False))
        d = q.split("action deliver_Booking_ExpireBooking_n1_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('(st_Booking_1 == "CONFIRMED")', d)
        self.assertNotIn('st_Booking_0 == "CONFIRMED"', d)

    def test_requires_on_another_multi_aggregate_is_exists(self):
        m = slot_first()
        m["policies"][0]["requires"] = [{"agg": "Booking", "in": ["REQUESTED"]}]
        q, _ = build(m)
        d = q.split("action deliver_Slot_TakeSlot_0_0 = all {")[1].split("\n  }")[0]
        self.assertIn('((st_Booking_0 == "REQUESTED") or (st_Booking_1 == "REQUESTED"))', d)

    def test_liveness_is_per_instance(self):
        q, gen = build(expiring())
        line = next(ln for ln in q.splitlines() if "val quiet_RequestIsResolved" in ln)
        self.assertIn('(not((st_Booking_0 == "REQUESTED")) or (st_Booking_0 == "CONFIRMED" or st_Booking_0 == "EXPIRED"))',
                      line)
        self.assertIn('(not((st_Booking_1 == "REQUESTED")) or (st_Booking_1 == "CONFIRMED" or st_Booking_1 == "EXPIRED"))',
                      line)
        self.assertEqual(len(gen.liveness[0][1]), 2)

    def test_loop_module_trail_has_a_slot_per_instance(self):
        q = generate(double_booking(3))
        self.assertIn("var trail: Set[(str, str, str, Set[str], Set[str], Set[str], Set[str])]", q)

    def test_reject_reason_names_the_instance(self):
        _, gen = build(expiring(timer=False))
        st = {"st_Booking_0": '"NONE"', "st_Booking_1": '"REQUESTED"'}
        self.assertEqual(inbox_reasons("Booking.ExpireBooking/1", st, gen),
                         ["前提 requires: Booking#1 が CONFIRMED でない（いま REQUESTED）"])
        _, gen = build(slot_first())
        st = {"st_Booking_0": '"NONE"', "st_Booking_1": '"CONFIRMED"', "st_Slot": '"TAKEN"'}
        self.assertEqual(inbox_reasons("Booking.ConfirmBooking", st, gen),
                         ["どの Booking も REQUESTED でない（いま Booking#0 NONE・Booking#1 CONFIRMED）"])

    def test_trace_shows_instance_ids(self):
        _, gen = build(double_booking())
        init = {"st_Booking_0": '"NONE"', "st_Booking_1": '"NONE"', "inbox": "{}"}
        res = TlcResult(status="violation", elapsed=1.0, trace=[
            (None, init),
            ("issue_0_ConfirmBooking_n1", {**init, "inbox": '{"Booking.ConfirmBooking/1"}'}),
            ("deliver_Booking_ConfirmBooking_n1_0_0", {**init, "st_Booking_1": '"CONFIRMED"'}),
        ])
        text = "\n".join(describe_trace(res, gen))
        self.assertIn("（Booking#1.ConfirmBooking）を出す", text)
        self.assertIn("Booking#1: NONE → CONFIRMED", text)

    def test_diagnose_mentions_the_multi_aggregate(self):
        _, gen = build(double_booking())
        text = "\n".join(diagnose(gen))
        self.assertIn("Booking 3^2", text)
        self.assertIn("同時に扱う件数（instances）: Booking 2 件", text)

    def test_reach_is_any_instance(self):
        _, gen = build(double_booking())
        _, shown, _, alts = gen.reach[0]
        self.assertIn("Booking（2 件のどれか）", shown)
        self.assertEqual([v for v, _ in alts[0]], ["st_Booking_0", "st_Booking_1"])  # 1 項（ある件が）

    def test_typechecks_with_quint(self):
        quint = os.environ.get("QUINT_BIN")
        if not quint:
            self.skipTest("QUINT_BIN 未設定")
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            for name, m in [("db", double_booking(3)), ("sf", slot_first()), ("ex", expiring()),
                            ("ex2", expiring(timer=False))]:
                f = Path(d) / f"{name}.qnt"
                f.write_text(generate(m), encoding="utf-8")
                r = subprocess.run([quint, "typecheck", str(f)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, name + "\n" + r.stdout + r.stderr)


@unittest.skipUnless(os.environ.get("QUINT_BIN") and os.environ.get("QUINT_TLC"),
                     "QUINT_BIN / QUINT_TLC 未設定のため、多重の集約の TLC 結合テストは省略")
class MultiTlcTest(unittest.TestCase):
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

    def test_two_patients_take_the_same_slot(self):
        r, gen = self.tlc(double_booking())
        self.assertEqual(r.status, "violation")
        text = "\n".join(describe_trace(r, gen))
        self.assertIn("Booking#0: NONE → CONFIRMED", text)
        self.assertIn("Booking#1: NONE → CONFIRMED", text)
        self.assertEqual(r.trace_steps, 4)  # 2 人がそれぞれ予約して配送される
        # 1 件なら同じ集約を 2 回書いても「2 件」にならない（従来どおり、同じ 1 件が CONFIRMED で破れる）
        r1, _ = self.tlc(double_booking(1))
        self.assertEqual((r1.status, r1.trace_steps), ("violation", 2))

    def test_taking_the_slot_first_prevents_the_double_booking(self):
        self.assertEqual(self.tlc(slot_first())[0].status, "ok")

    def test_liveness_per_instance(self):
        self.assertEqual(self.tlc(expiring(), "allQuiescent", "stepLive")[0].status, "ok")
        r, gen = self.tlc(expiring(timer=False), "allQuiescent", "stepLive")
        self.assertEqual(r.status, "violation")
        self.assertRegex("\n".join(report_quiet(r, gen)), r"前提 requires: Booking#\d が CONFIRMED でない")

    def test_check_json_has_instance_counts(self):
        q, gen = build(double_booking())
        f = Path(self.tmp.name) / "m.qnt"
        f.write_text(q, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            rc = check(self.quint, f, gen, 120, 60, True)
        self.assertEqual(rc, 1)
        row = gen.check_summary["invariants"][0]
        self.assertEqual(row["result"], "violated")
        self.assertIn("件数: Booking 2", row["detail"])
        self.assertEqual(gen.check_summary["instances"], {"Booking": 2})


if __name__ == "__main__":
    unittest.main()
