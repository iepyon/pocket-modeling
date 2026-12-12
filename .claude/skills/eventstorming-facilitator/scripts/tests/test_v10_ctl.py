#!/usr/bin/env python3
"""2026-12-04 のシミュレーション（S1〜S3）由来の修正と schema v10 への追従のテスト。

- 構造チェック: bc_vocabulary_collision の重さ・呼び方／context_relation_symmetry／external の除外／
  happy_path_truncated／alt_narrative_without_via／flow_chain_resolution の via／next_bypasses_policy の actor／
  policy_cycle の停止条件／lang_ctx_mismatch（Agg.STATE）／フェーズに合わない error（run_check）／
  transitions[].from の配列／aggregates[].initial
- view: flow-causality（v10 フィールド・via・EVT の二重表示）／bc-language／ai-decided／--name 絞り込み／coverage
- refs / rename / purge
- hint
- dmlctl CLI: dry-run の文言・add --item-file のリスト・update --unset-key・null の警告・merge の警告・
  --no-postprocess の検証・`[` の案内・init の html_link・Artifact の再ビルド・quint の未知引数の転送・remove の複数 --where
- grill_pending.py の自由記述

実行: python3 -m pytest -q scripts/tests/test_v10_ctl.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import yaml  # noqa: E402

from dml_filters import checks as C  # noqa: E402
from dml_filters.hints import resolve_hint  # noqa: E402
from dml_filters.refs import apply_rename, collect_refs, plan_purge, apply_purge  # noqa: E402
from dml_filters.views import VIEWS, flow_causality, POLICY_STEP_RENAMED, SCENARIO_STEP_RENAMED  # noqa: E402
from validate_dml import validate_dml_text  # noqa: E402
import grill_pending  # noqa: E402

DMLCTL = SCRIPTS / "dmlctl.py"
SCHEMA = yaml.safe_load((SCRIPTS.parent / "references" / "dml.schema.yaml").read_text(encoding="utf-8"))


def sc(name, cmd=None, evt=None, nxt=None, brs=None, ctx="bc", actor="System", **kw):
    d = {"name": name, "ctx": ctx, "actor": actor}
    if cmd:
        d["cmd"] = cmd
    if evt:
        d["evt"] = evt
    if nxt is not None:
        d["next"] = nxt
    if brs is not None:
        d["brs"] = brs
    d.update(kw)
    return d


def run_ctl(*args, cwd=None):
    return subprocess.run([sys.executable, str(DMLCTL), *args], capture_output=True, text=True, cwd=cwd)


# ============================================================
# 構造チェック
# ============================================================


class VocabularyCollisionTest(unittest.TestCase):
    def test_cross_bc_same_label_is_warn_and_called_homonym(self):
        m = {"contexts": [
            {"name": "sales", "lang": {"evts": {"MonthClosed": "締め"}}},
            {"name": "accounting", "lang": {"evts": {"PeriodClosed": "締め"}}},
        ]}
        f = C.bc_vocabulary_collision(m)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0].severity, "warn")
        self.assertIn("同名異義", f[0].message)
        self.assertIn("'締め'", f[0].message)

    def test_same_bc_same_label_is_error(self):
        m = {"contexts": [{"name": "sales", "lang": {"evts": {"MonthClosed": "締め", "DayClosed": "締め"}}}]}
        f = C.bc_vocabulary_collision(m)
        self.assertEqual([x.severity for x in f], ["error"])
        self.assertIn("同じ BC の中", f[0].message)

    def test_same_identifier_different_labels_is_warn_synonym(self):
        m = {"contexts": [
            {"name": "a", "lang": {"aggs": {"Order": "注文"}}},
            {"name": "b", "lang": {"aggs": {"Order": "受注"}}},
        ]}
        f = C.bc_vocabulary_collision(m)
        self.assertEqual([x.severity for x in f], ["warn"])
        self.assertIn("異名同義", f[0].message)

    def test_external_bc_cross_is_warn_inside_is_silent(self):
        # 自社と外部で同じ言葉が違う意味 → warn（気づきを残す）
        m = {"contexts": [
            {"name": "sales", "lang": {"evts": {"MonthClosed": "締め"}}},
            {"name": "gl", "external": True, "lang": {"evts": {"PeriodClosed": "締め"}}},
        ]}
        self.assertEqual([f.severity for f in C.bc_vocabulary_collision(m)], ["warn"])
        # 外部 BC の中だけの食い違い → 自社で直せないので出さない
        m2 = {"contexts": [
            {"name": "gl", "external": True, "lang": {"evts": {"PeriodClosed": "締め", "DayClosed": "締め"}}},
        ]}
        self.assertEqual(C.bc_vocabulary_collision(m2), [])


class ContextRelationSymmetryTest(unittest.TestCase):
    def test_unknown_and_self_reference_are_errors(self):
        m = {"contexts": [{"name": "a", "up": [{"ctx": "zz"}], "dn": [{"ctx": "a"}]}]}
        f = C.context_relation_symmetry(m)
        self.assertEqual(sorted(x.severity for x in f), ["error", "error"])

    def test_one_sided_is_fine(self):
        m = {"contexts": [{"name": "a", "dn": [{"ctx": "b"}]}, {"name": "b"}]}
        self.assertEqual(C.context_relation_symmetry(m), [])

    def test_direction_conflict_is_warn(self):
        m = {"contexts": [{"name": "a", "dn": [{"ctx": "b"}]}, {"name": "b", "dn": [{"ctx": "a"}]}]}
        f = C.context_relation_symmetry(m)
        self.assertEqual([x.severity for x in f], ["warn"])
        self.assertIn("食い違って", f[0].message)

    def test_mutual_up_without_rel_warns(self):
        # 互いに up を持ち合う双方向の依存は、Partnership でなければ注意する（S4-F12, playbook §9）
        m = {"contexts": [
            {"name": "a", "dn": [{"ctx": "b"}], "up": [{"ctx": "b"}]},
            {"name": "b", "dn": [{"ctx": "a"}], "up": [{"ctx": "a"}]},
        ]}
        f = C.context_relation_symmetry(m)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0].severity, "warn")
        self.assertIn("双方向の依存", f[0].message)

    def test_bidirectional_partnership_is_fine(self):
        m = {"contexts": [
            {"name": "a", "dn": [{"ctx": "b", "rel": "Partnership"}], "up": [{"ctx": "b", "rel": "Partnership"}]},
            {"name": "b", "dn": [{"ctx": "a", "rel": "Partnership"}], "up": [{"ctx": "a", "rel": "Partnership"}]},
        ]}
        self.assertEqual(C.context_relation_symmetry(m), [])

    def test_side_patterns_pair_ok_but_kinds_conflict(self):
        ok = {"contexts": [
            {"name": "a", "dn": [{"ctx": "b", "rel": "Published-Language"}]},
            {"name": "b", "up": [{"ctx": "a", "rel": "ACL"}]},
        ]}
        self.assertEqual(C.context_relation_symmetry(ok), [])
        bad = {"contexts": [
            {"name": "a", "dn": [{"ctx": "b", "rel": "Customer-Supplier"}]},
            {"name": "b", "up": [{"ctx": "a", "rel": "Shared-Kernel"}]},
        ]}
        self.assertEqual([x.severity for x in C.context_relation_symmetry(bad)], ["warn"])


class ExternalContextTest(unittest.TestCase):
    def test_subdomain_classification_skips_external(self):
        m = {
            "domains": [{"name": "d", "subs": [{"name": "core", "type": "CORE_SUBDOMAIN"},
                                                {"name": "gen", "type": "GENERIC_SUBDOMAIN"}]}],
            "contexts": [{"name": "a", "sub": "core"}, {"name": "tpl", "external": True}],
        }
        self.assertEqual(C.subdomain_classification(m), [])

    def test_language_coverage_skips_external_elements(self):
        m = {"contexts": [{"name": "tpl", "external": True}],
             "scenarios": [sc("3PL が出荷する", cmd="Ship", evt="Shipped", ctx="tpl", actor="Carrier")]}
        self.assertEqual(C.language_coverage(m), [])

    def test_coverage_view_external_needs_only_description(self):
        m = {"contexts": [{"name": "tpl", "external": True, "description": "3PL"}]}
        cov = VIEWS["coverage"](m)["coverage"]["contexts"]
        self.assertEqual(cov["complete"], 1)


def _happy_model(term_on_fail="happy"):
    return {
        "narratives": [{"id": "happy", "kind": "happy", "entry": "受け付ける", "prose": "p"},
                       {"id": "alt-ng", "kind": "alt", "entry": "受け付ける", "prose": "p"}],
        "scenarios": [
            sc("受け付ける", cmd="Accept", brs=[
                {"cond": "NG", "evt": "Rejected", "terminal": term_on_fail},
                {"cond": "OK", "evt": "Accepted", "next": "出荷する"},
            ]),
            sc("出荷する", cmd="Ship", evt="Shipped"),
        ],
    }


class HappyPathTruncatedTest(unittest.TestCase):
    def test_terminal_happy_on_failure_branch(self):
        f = C.happy_path_truncated(_happy_model("happy"))
        self.assertEqual(len(f), 1)
        self.assertIn("1 手目", f[0].message)
        self.assertEqual(f[0].slice["continuing"], ["Accepted"])

    def test_correct_model_is_clean(self):
        self.assertEqual(C.happy_path_truncated(_happy_model("alt-ng")), [])

    def test_happy_ending_on_alt_terminal(self):
        m = {"narratives": [{"id": "happy", "kind": "happy", "entry": "x", "prose": "p"}],
             "scenarios": [sc("x", cmd="X", brs=[{"cond": "a", "evt": "A", "terminal": "alt-a"},
                                                  {"cond": "b", "evt": "B", "terminal": "alt-b"}])]}
        f = C.happy_path_truncated(m)
        self.assertEqual(len(f), 1)
        self.assertIn("alt-a", f[0].message)

    def test_via_overrides(self):
        m = _happy_model("happy")
        m["narratives"][0]["via"] = {"受け付ける": "Accepted"}
        self.assertEqual(C.happy_path_truncated(m), [])


class ViaTest(unittest.TestCase):
    def _model(self, via=None):
        m = {
            "narratives": [
                {"id": "happy", "kind": "happy", "entry": "確かめる", "prose": "p"},
                {"id": "alt-overdue", "kind": "alt", "entry": "確かめる", "prose": "p"},
            ],
            "scenarios": [
                sc("確かめる", cmd="Check", brs=[
                    {"cond": "期限内", "evt": "OnTime", "next": "払う"},
                    {"cond": "期限超過", "evt": "Overdue", "next": "利息を付ける"},
                ]),
                sc("払う", cmd="Pay", evt="Paid"),
                sc("利息を付ける", cmd="AddInterest", evt="InterestAdded"),
            ],
        }
        if via is not None:
            m["narratives"][1]["via"] = via
        return m

    def test_alt_without_via_following_happy_is_warned(self):
        f = C.alt_narrative_without_via(self._model())
        self.assertEqual([x.slice["narrative"] for x in f], ["alt-overdue"])

    def test_alt_with_via_is_clean(self):
        self.assertEqual(C.alt_narrative_without_via(self._model({"確かめる": "Overdue"})), [])

    def test_via_refs_resolved(self):
        f = C.flow_chain_resolution(self._model({"確かめる": "Nope", "無い": "Overdue"}))
        msgs = " / ".join(x.message for x in f)
        self.assertIn("'無い' が scenarios[].name にも policies[].name にも解決できません", msgs)
        self.assertIn("'Nope' はそのシナリオの brs[].evt にも errs[].err にもありません", msgs)

    def test_flow_causality_follows_via(self):
        flows = flow_causality(self._model({"確かめる": "Overdue"}), id="alt-overdue")["flows"]
        steps = flows[0]["steps"]
        self.assertEqual([s["step"] for s in steps], ["確かめる", "利息を付ける"])
        self.assertEqual(flows[0]["via"], {"確かめる": "Overdue"})


class NextBypassesPolicyActorTest(unittest.TestCase):
    def _model(self, actor):
        return {
            "policies": [{"name": "P", "ctx": "bc", "trg": "LowStock", "cmd": "Order"}],
            "scenarios": [sc("選ぶ", cmd="Pick", evt="Picked", nxt="発注する", actor="Master"),
                          sc("発注する", cmd="Order", evt="Ordered", actor=actor)],
        }

    def test_human_target_not_warned(self):
        self.assertEqual(C.next_bypasses_policy(self._model("Master")), [])

    def test_system_and_agent_targets_warned(self):
        self.assertEqual(len(C.next_bypasses_policy(self._model("System"))), 1)
        self.assertEqual(len(C.next_bypasses_policy(self._model("ShopAgent"))), 1)


class PolicyCycleStopTest(unittest.TestCase):
    def _model(self, **extra):
        p2 = {"name": "Restart", "ctx": "bc", "trg": "Reminded", "evt": "Overdue", **extra}
        return {"policies": [{"name": "Remind", "ctx": "bc", "trg": "Overdue", "evt": "Reminded"}, p2]}

    def test_cycle_without_stop_warns(self):
        self.assertEqual(len(C.policy_cycle(self._model())), 1)

    def test_cycle_with_requires_or_cancel_on_is_quiet(self):
        self.assertEqual(C.policy_cycle(self._model(requires=[{"agg": "Claim", "in": ["OPEN"]}])), [])
        self.assertEqual(C.policy_cycle(self._model(timer={"after": "14日", "cancel_on": ["Received"]})), [])


class LangCtxMismatchTest(unittest.TestCase):
    def test_label_left_in_other_bc(self):
        m = {"contexts": [{"name": "a", "lang": {"cmds": {}}}, {"name": "b", "lang": {"cmds": {"Ship": "出荷する"}}}],
             "scenarios": [sc("出荷する", cmd="Ship", ctx="a")]}
        f = C.lang_ctx_mismatch(m)
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0].slice["found_in"], ["b"])

    def test_qualified_state_keys(self):
        m = {"contexts": [{"name": "a", "lang": {"states": {
                "Order.OPEN": "受付中", "Shipment.OPEN": "出荷待ち", "Order.NOPE": "x", "GHOST": "y"}}}],
             "aggregates": [{"name": "Order", "ctx": "a", "states": ["OPEN"]},
                            {"name": "Shipment", "ctx": "a", "states": ["OPEN"]}]}
        keys = sorted(x.slice["key"] for x in C.lang_ctx_mismatch(m))
        self.assertEqual(keys, ["GHOST", "Order.NOPE"])

    def test_state_collision_uses_qualified_label(self):
        m = {"contexts": [{"name": "a", "lang": {"states": {"Order.OPEN": "受付中", "Shipment.OPEN": "出荷待ち"}}}],
             "aggregates": [{"name": "Order", "ctx": "a", "states": ["OPEN"]},
                            {"name": "Shipment", "ctx": "a", "states": ["OPEN"]}]}
        self.assertEqual(C.cross_bc_state_name_collision(m), [])


class PhaseDowngradeTest(unittest.TestCase):
    def _model(self, phase):
        m = {"session": {"id": "x"}, "contexts": [{"name": "a"}],
             "aggregates": [{"name": "A", "ctx": "a", "states": ["S1", "S2"]}]}
        if phase is not None:
            m["session"]["phase"] = phase
        return m

    def test_before_min_phase_is_warn(self):
        f = C.run_check("orphan_agg", self._model("4.5"))
        self.assertEqual([x.severity for x in f], ["warn"])
        self.assertIn("フェーズ 4.6 の完了後", f[0].message)
        self.assertEqual(C.run_check("subdomain_classification", self._model(None))[0].severity, "warn")

    def test_after_min_phase_is_error(self):
        self.assertEqual([x.severity for x in C.run_check("orphan_agg", self._model("4.6"))], ["error"])

    def test_no_session_is_not_downgraded(self):
        m = self._model("1")
        del m["session"]
        self.assertEqual([x.severity for x in C.run_check("orphan_agg", m)], ["error"])

    def test_min_phases_are_valid(self):
        for name, ph in C.CHECK_MIN_PHASE.items():
            self.assertIn(name, C.CHECKS)
            self.assertIn(ph, C.PHASES)


class TransitionFromArrayTest(unittest.TestCase):
    def _agg(self, **kw):
        return {"aggregates": [{"name": "Claim", "ctx": "bc", "states": ["A", "B", "CLOSED"],
                                "terminalStates": ["CLOSED"], "transitions": [
                                    {"from": "NONE", "to": "A", "via": "Open"},
                                    {"from": "A", "to": "B", "via": "Move"},
                                    {"from": ["A", "B"], "to": "CLOSED", "via": "Expire"}], **kw}]}

    def test_from_array_counts_as_outgoing_and_valid(self):
        m = self._agg()
        self.assertEqual(C.state_dead_end(m), [])
        self.assertEqual(C.transition_state_integrity(m), [])

    def test_from_array_unknown_state(self):
        m = self._agg()
        m["aggregates"][0]["transitions"][2]["from"] = ["A", "ZZ"]
        f = C.transition_state_integrity(m)
        self.assertEqual([x.slice.get("from") for x in f], ["ZZ"])

    def test_from_array_ambiguity_detected_per_state(self):
        m = self._agg()
        m["aggregates"][0]["transitions"].append({"from": "B", "to": "CLOSED", "via": "Expire"})
        self.assertTrue(any("曖昧" in x.message for x in C.transition_state_integrity(m)))

    def test_initial_is_not_unreachable(self):
        m = {"aggregates": [{"name": "X", "ctx": "bc", "states": ["Z", "P", "Q"], "initial": "Q",
                             "transitions": [{"from": "Q", "to": "Q", "via": "Touch"}]}]}
        self.assertEqual([x.slice["unreachable"] for x in C.state_reachability(m)], ["P"])

    def test_brs_requires_refs(self):
        m = {"aggregates": [{"name": "Claim", "ctx": "bc", "states": ["OPEN"]}],
             "scenarios": [sc("x", cmd="X", brs=[{"cond": "c", "evt": "E", "requires": [{"agg": "Claim", "in": ["NOPE"]}]}])]}
        f = C.invariant_refs(m)
        self.assertEqual(len(f), 1)
        self.assertIn("brs[0].requires", f[0].path)


# ============================================================
# view
# ============================================================


class FlowCausalityV10Test(unittest.TestCase):
    def _model(self):
        return {
            "narratives": [{"id": "happy", "kind": "happy", "entry": "承認する", "prose": "p"}],
            "scenarios": [
                sc("承認する", cmd="Approve", evt="Approved", actor="Adjuster", nxt="振り込む",
                   requires=[{"agg": "Claim", "in": ["OPEN"]}], decided_by="ai-persona", pivotal=True,
                   qry=["ClaimView"], rules=[{"rule": "r"}], errs=[{"cond": "c", "err": "AlreadyPaid"}],
                   agg="Claim", pol="ExecutePaymentOnApproved", note="n", brMode="exclusive",
                   brs=[{"cond": "ok", "evt": "Approved", "requires": [{"agg": "Claim", "in": ["OPEN"]}],
                         "to": "APPROVED", "after": "1日", "decided_by": "ai-assumed", "pol": "P",
                         "note": "n", "next": "振り込む"},
                        {"cond": "ng", "evt": "Denied", "terminal": "alt-ng"}]),
                sc("振り込む", cmd="ExecutePayment", evt="InsurancePaid"),
                sc("精算する", cmd="Settle", evt="Settled"),
            ],
            "policies": [
                {"name": "ExecutePaymentOnApproved", "ctx": "bc", "trg": "Approved", "cmd": "ExecutePayment",
                 "evt": "InsurancePaid", "agg": "Payment", "within": "翌日", "bulk": False, "qry": "Q",
                 "requires": [{"agg": "Claim", "in": ["APPROVED"]}],
                 "timer": {"after": "0日", "cancel_on": ["Withdrawn"]},
                 "rules": [{"rule": "保留中は払わない"}], "decided_by": "ai-default", "note": "n"},
                {"name": "SettleOnPaid", "ctx": "bc", "trgs": {"evts": ["InsurancePaid"]}, "cmd": "Settle"},
            ],
        }

    def test_schema_properties_all_appear(self):
        """回帰: schema の scenario / policy / branch のプロパティは flow-causality にすべて出る（S2-#6 の再発防止）。"""
        flow = flow_causality(self._model())["flows"][0]
        steps = flow["steps"]
        sc_step = next(s for s in steps if s["step"] == "承認する")
        pol_step = next(s for s in steps if s["step"] == "ExecutePaymentOnApproved")
        defs = SCHEMA["$defs"]
        for prop in defs["scenario"]["properties"]:
            shown = SCENARIO_STEP_RENAMED.get(prop, prop)
            if prop == "next":
                continue  # next は下の規則（dict のときだけ verbatim）。連鎖そのものは steps の並びに出る
            self.assertIn(shown, sc_step, f"scenario.{prop} が flow-causality に出ていません")
        pol_keys = {k for s in steps if s["kind"] == "policy" for k in s}  # trg と trgs は排他なので 2 本で
        self.assertIn("evt_at", pol_step)  # cmd を実行するシナリオがあるときは evt が evt_at に移る
        for prop in defs["policy"]["properties"]:
            shown = POLICY_STEP_RENAMED.get(prop, prop)
            if prop == "evt":
                shown = "evt_at"
            self.assertIn(shown, pol_keys, f"policy.{prop} が flow-causality に出ていません")
        br = sc_step["branches"][0]
        for prop in defs["branch"]["properties"]:
            if prop == "terminal":
                self.assertIn("terminal", sc_step["branches"][1])
                continue
            self.assertIn(prop, br, f"brs[].{prop} が flow-causality に出ていません")
        for prop in defs["narrative"]["properties"]:
            if prop in ("prose", "note", "entry"):
                continue  # 散文は narratives view、entry は steps の先頭
            key = {"id": "id", "title": "title", "kind": "kind", "via": "via"}[prop]
            if prop == "via":
                continue  # via は書かれているときだけ（ViaTest で確認）
            self.assertIn(key, flow)

    def test_policy_and_scenario_evt_not_duplicated_and_ordered(self):
        steps = flow_causality(self._model())["flows"][0]["steps"]
        names = [s["step"] for s in steps]
        # 承認 → POLICY（振込を起動）→ 振り込むシナリオ → その evt の POLICY → 精算
        self.assertEqual(names, ["承認する", "ExecutePaymentOnApproved", "振り込む", "SettleOnPaid", "精算する"])
        evts = [s.get("evt") for s in steps if s.get("evt")]
        self.assertEqual(evts.count("InsurancePaid"), 1)
        pol = steps[1]
        self.assertEqual(pol["runs"], ["振り込む"])
        self.assertEqual(pol["evt_at"], "InsurancePaid")
        self.assertEqual(steps[3]["trgs"]["mode"], "all")


class BcLanguageViewTest(unittest.TestCase):
    def test_context_meta_included(self):
        m = {"contexts": [{"name": "gl", "external": True, "note": "会計パッケージ", "description": "d",
                           "up": [{"ctx": "sales", "rel": "ACL"}], "lang": {"evts": {"Posted": "計上された"}}}]}
        out = VIEWS["bc-language"](m)
        self.assertEqual(out["langs"]["gl"]["evts"]["Posted"], "計上された")
        meta = out["contexts"]["gl"]
        self.assertTrue(meta["external"])
        self.assertEqual(meta["up"][0]["rel"], "ACL")
        self.assertEqual(meta["note"], "会計パッケージ")


class AiDecidedTest(unittest.TestCase):
    def test_elements_listed_with_values(self):
        m = {
            "aggregates": [{"name": "Claim", "ctx": "bc", "decided_by": "ai-persona"}],
            "contexts": [{"name": "bc", "decided_by": "ai-default"}],
            "invariants": [{"name": "I", "kind": "safety", "never": [{"agg": "Claim", "in": ["X"]}],
                            "decided_by": "ai-persona"}],
            "scenarios": [sc("x", cmd="X", brs=[{"cond": "c", "evt": "Late", "after": "3か月",
                                                  "decided_by": "ai-assumed"}])],
            "policies": [{"name": "P", "ctx": "bc", "trg": "E", "timer": {"after": "14日", "decided_by": "ai-assumed"}},
                         {"name": "Q", "ctx": "bc", "trg": "E", "decided_by": "user"}],
        }
        out = VIEWS["ai-decided"](m)
        kinds = sorted(e["kind"] for e in out["ai_elements"])
        self.assertEqual(kinds, ["aggregate", "branch", "context", "invariant", "timer"])
        timer = next(e for e in out["ai_elements"] if e["kind"] == "timer")
        self.assertEqual(timer["value"]["after"], "14日")
        self.assertIn("仮置き", timer["assumed"])
        br = next(e for e in out["ai_elements"] if e["kind"] == "branch")
        self.assertEqual(br["value"]["after"], "3か月")


class NameFilterTest(unittest.TestCase):
    def test_scenarios_and_policies_filter_by_name(self):
        m = {"scenarios": [sc("a", cmd="A"), sc("b", cmd="B")],
             "policies": [{"name": "P", "ctx": "bc", "trg": "E", "cmd": "B"}, {"name": "Q", "ctx": "bc", "trg": "E"}],
             "queries": [{"name": "V1"}, {"name": "V2"}],
             "decisions": [{"id": "D1"}, {"id": "D2"}],
             "narratives": [{"id": "happy"}, {"id": "alt"}]}
        self.assertEqual([s["name"] for s in VIEWS["scenarios"](m, name="b")["scenarios"]], ["b"])
        self.assertEqual([s["name"] for s in VIEWS["scenarios"](m, name="A")["scenarios"]], ["a"])  # cmd でも
        self.assertEqual([p["name"] for p in VIEWS["policies"](m, name="P")["policies"]], ["P"])
        self.assertEqual([q["name"] for q in VIEWS["queries"](m, name="V2")["queries"]], ["V2"])
        self.assertEqual([d["id"] for d in VIEWS["decisions"](m, id="D2")["decisions"]], ["D2"])
        self.assertEqual([n["id"] for n in VIEWS["narratives"](m, id="alt")["narratives"]], ["alt"])


# ============================================================
# refs / rename / purge
# ============================================================


def _rename_model():
    return {
        "contexts": [{"name": "claims", "lang": {"states": {"OPEN": "受付中"}, "aggs": {"Claim": "請求"}}},
                     {"name": "pay", "lang": {"states": {"OPEN": "未払い"}}}],
        "aggregates": [
            {"name": "Claim", "ctx": "claims", "states": ["OPEN", "CLOSED"],
             "transitions": [{"from": "NONE", "to": "OPEN", "via": "File"},
                             {"from": ["OPEN"], "to": "CLOSED", "via": "Close"}]},
            {"name": "Payment", "ctx": "pay", "states": ["OPEN"]},
        ],
        "scenarios": [sc("請求する", cmd="File", ctx="claims", agg="Claim",
                         brs=[{"cond": "c", "evt": "Filed", "to": "OPEN"}]),
                      sc("払う", cmd="Pay", ctx="pay", agg="Payment",
                         requires=[{"agg": "Claim", "in": ["OPEN"]}])],
        "policies": [{"name": "P", "ctx": "pay", "trg": "Filed", "cmd": "Pay",
                      "timer": {"after": "1日", "cancel_on": ["Filed"]},
                      "requires": [{"agg": "Claim", "in": ["OPEN"]}]}],
        "invariants": [{"name": "I", "kind": "safety", "never": [{"agg": "Claim", "in": ["OPEN"]},
                                                                  {"agg": "Payment", "in": ["OPEN"]}]}],
        "narratives": [{"id": "happy", "kind": "happy", "entry": "請求する", "via": {"請求する": "Filed"}, "prose": "p"}],
    }


class RefsRenameTest(unittest.TestCase):
    def _assert_principle(self, model, old, new, **scope):
        """原則: refs が拾う参照（occurrences）は rename がすべて置き換える。"""
        before = collect_refs(model, old, **scope)["occurrences"]
        replaced, _m, conflicts = apply_rename(model, old, new, **scope)
        self.assertEqual(conflicts, [])
        self.assertEqual(collect_refs(model, old, **scope)["occurrences"], [],
                         "rename の後にも refs が拾う参照が残っています")
        self.assertEqual(len(replaced), len(before))
        return before

    def test_principle_global(self):
        for old, new in (("Filed", "ClaimFiled"), ("請求する", "契約者が請求する"), ("Claim", "InsuranceClaim")):
            self._assert_principle(_rename_model(), old, new)

    def test_ctx_scope_includes_invariants_requires_and_from_array(self):
        m = _rename_model()
        before = self._assert_principle(m, "OPEN", "FILED", ctx="claims")
        paths = {o["path"] for o in before}
        self.assertIn("invariants[0].never[0].in[0]", paths)
        self.assertIn("scenarios[1].requires[0].in[0]", paths)
        self.assertIn("policies[0].requires[0].in[0]", paths)
        self.assertIn("aggregates[0].transitions[1].from[0]", paths)
        self.assertIn("scenarios[0].brs[0].to", paths)
        # 別 BC（pay）の OPEN は触らない
        self.assertEqual(m["aggregates"][1]["states"], ["OPEN"])
        self.assertEqual(m["invariants"][0]["never"][1]["in"], ["OPEN"])
        self.assertEqual(m["contexts"][1]["lang"]["states"], {"OPEN": "未払い"})
        self.assertEqual(m["contexts"][0]["lang"]["states"], {"FILED": "受付中"})

    def test_agg_scope_shared_state_label_split(self):
        m = _rename_model()
        m["aggregates"].append({"name": "Review", "ctx": "claims", "states": ["OPEN"]})
        self._assert_principle(m, "OPEN", "FILED", agg="Claim")
        self.assertEqual(m["aggregates"][2]["states"], ["OPEN"])  # 同じ BC の別集約は残る
        st = m["contexts"][0]["lang"]["states"]
        self.assertEqual(st["OPEN"], "受付中")  # 共有の素のキーは残す
        self.assertEqual(st["Claim.FILED"], "受付中")  # この集約用に書き分け

    def test_qualified_state_key_renamed(self):
        m = _rename_model()
        m["contexts"][0]["lang"]["states"] = {"Claim.OPEN": "受付中"}
        self._assert_principle(m, "OPEN", "FILED", ctx="claims")
        self.assertEqual(m["contexts"][0]["lang"]["states"], {"Claim.FILED": "受付中"})

    def test_timer_cancel_on_and_via_value(self):
        m = _rename_model()
        self._assert_principle(m, "Filed", "ClaimFiled")
        self.assertEqual(m["policies"][0]["timer"]["cancel_on"], ["ClaimFiled"])
        self.assertEqual(m["narratives"][0]["via"], {"請求する": "ClaimFiled"})


class PurgeTest(unittest.TestCase):
    def test_plan_and_apply(self):
        m = {
            "contexts": [{"name": "c", "aggs": ["A"], "lang": {"evts": {"E": "e"}}}],
            "scenarios": [sc("s1", cmd="X", evt="E", nxt="s2"),
                          sc("s2", cmd="Y", brs=[{"cond": "a", "evt": "E"}, {"cond": "b", "evt": "G"}])],
            "policies": [{"name": "P", "ctx": "c", "trg": "E", "cmd": "Y", "timer": {"after": "1日", "cancel_on": ["E"]}}],
            "aggregates": [{"name": "A", "ctx": "c", "events": [{"name": "E"}, {"name": "G"}]}],
        }
        ops = plan_purge(m, "E")
        by = {(o["op"], o["path"]) for o in ops}
        self.assertIn(("delete-key", "contexts[0].lang.evts.E"), by)
        self.assertIn(("delete-element", "scenarios[1].brs[0]"), by)
        self.assertIn(("delete-element", "aggregates[0].events[0]"), by)
        self.assertIn(("remove-item", "policies[0].timer.cancel_on[0]"), by)
        self.assertIn(("manual", "scenarios[0].evt"), by)
        self.assertIn(("manual", "policies[0].trg"), by)
        apply_purge([o for o in ops if o["op"] != "manual"])
        self.assertEqual(m["contexts"][0]["lang"]["evts"], {})
        self.assertEqual([b["evt"] for b in m["scenarios"][1]["brs"]], ["G"])
        self.assertEqual(m["aggregates"][0]["events"], [{"name": "G"}])
        self.assertEqual(m["policies"][0]["timer"]["cancel_on"], [])

    def test_scenario_purge_drops_next_and_entry(self):
        m = {"narratives": [{"id": "h", "kind": "happy", "entry": "s2", "prose": "p"}],
             "scenarios": [sc("s1", cmd="X", evt="E", nxt="s2"), sc("s2", cmd="Y", evt="F")]}
        ops = plan_purge(m, "s2")
        apply_purge([o for o in ops if o["op"] != "manual"])
        self.assertEqual([s["name"] for s in m["scenarios"]], ["s1"])
        self.assertNotIn("next", m["scenarios"][0])
        self.assertNotIn("entry", m["narratives"][0])


# ============================================================
# hint
# ============================================================


class HintV10Test(unittest.TestCase):
    def test_invariant_example_passes_schema(self):
        r = resolve_hint(SCHEMA, "invariants")
        cond = r["hint"]["items"]["conditional"]
        self.assertIn("kind が safety のとき never 必須、when / eventually は書けない", cond)
        lit = r["example"].split("--item='", 1)[1].rstrip("'")
        self.assertEqual(validate_dml_text(yaml.safe_dump({"invariants": [yaml.safe_load(lit)]})), [])
        self.assertIn("meaning", r)
        self.assertIn("correct_example", r)

    def test_meanings_for_v10_fields(self):
        for path in ("scenarios[].brs[].after", "policies[].within", "policies.timer", "policies[].timer.after",
                     "narratives.via", "contexts.external", "scenarios[].requires", "policies.requires",
                     "scenarios[].brs[].requires", "aggregates.decided_by", "policies[].timer.decided_by"):
            r = resolve_hint(SCHEMA, path)
            self.assertNotIn("error", r, path)
            self.assertIn("meaning", r, path)
            self.assertIn("correct_example", r, path)


# ============================================================
# dmlctl CLI
# ============================================================


class CtlTestBase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)
        self.f = self.dir / "t.dml.yaml"
        self.f.write_text(yaml.safe_dump({
            "session": {"id": "t", "domain": "d"},
            "scenarios": [{"name": "a", "ctx": "bc", "actor": "X", "cmd": "A", "evt": "E", "rules": [{"rule": "r"}]}],
            "questions": [{"id": "Q1", "topic": "t1"}, {"id": "Q2", "topic": "t2"}, {"id": "Q3", "topic": "t3"}],
        }, allow_unicode=True), encoding="utf-8")

    def tearDown(self):
        self._td.cleanup()

    def load(self):
        return yaml.safe_load(self.f.read_text(encoding="utf-8"))


class CtlTest(CtlTestBase):
    def test_dry_run_message_is_future_tense(self):
        r = run_ctl("add", str(self.f), "--to=questions", "--item={id: Q4, topic: t}", "--dry-run")
        first = r.stderr.splitlines()[0]
        self.assertIn("（dry-run）", first)
        self.assertIn("追加します", first)
        self.assertNotIn("しました", first)

    def test_add_item_file_list_appends_each(self):
        items = self.dir / "items.yaml"
        items.write_text("- {id: Q4, topic: a}\n- {id: Q5, topic: b}\n", encoding="utf-8")
        r = run_ctl("add", str(self.f), "--to=questions", f"--item-file={items}", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([q["id"] for q in self.load()["questions"]], ["Q1", "Q2", "Q3", "Q4", "Q5"])

    def test_update_unset_key(self):
        r = run_ctl("update", str(self.f), "--path=scenarios", "--where=name=a", "--unset-key=rules", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("rules", self.load()["scenarios"][0])

    def test_null_value_warns(self):
        r = run_ctl("update", str(self.f), "--path=questions", "--where=id=Q1", "--set-key=topic",
                    "--value=null", "--no-postprocess")
        self.assertIn("null", r.stderr)
        self.assertIn("--unset-key", r.stderr)

    def test_merge_yaml_list_replace_warns(self):
        r = run_ctl("update", str(self.f), "--path=scenarios", "--where=name=a",
                    "--merge-yaml={rules: [{rule: x}, {rule: y}]}", "--no-postprocess")
        self.assertIn("丸ごと置き換え", r.stderr)
        self.assertIn("rules（1 件 → 2 件）", r.stderr)

    def test_no_postprocess_still_validates(self):
        before = self.load()["session"].get("phase")
        # phase は文字列の enum。'9' は enum に無いので違反（数字は生テキストとして文字列で書かれる）
        r = run_ctl("set", str(self.f), "--path=session.phase", "--value=9", "--no-postprocess")
        self.assertEqual(r.returncode, 1)
        self.assertIn("schema 違反", r.stderr)
        # もともと schema OK のファイルを違反にする編集は書かない（S4-F4）。「更新しました」も出さない
        self.assertIn("書き込みを止めました", r.stderr)
        self.assertNotIn("✅", r.stderr)
        self.assertEqual(self.load()["session"].get("phase"), before)

    def test_invalid_file_can_still_be_edited(self):
        # すでに違反のあるファイルは、直すための編集ができるよう書き込みを止めない
        run_ctl("set", str(self.f), "--path=session.phase", "--value=9", "--no-postprocess")
        text = self.f.read_text(encoding="utf-8").replace("session:", "session:\n  phase: 3", 1)
        self.f.write_text(text, encoding="utf-8")
        r = run_ctl("set", str(self.f), "--path=session.status", "--value=x", "--no-postprocess")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.load()["session"]["status"], "x")

    def test_string_path_takes_raw_text(self):
        # 文字列だけを取る項目では、`[` や `: ` で始まる値も生テキストとして書く
        r = run_ctl("set", str(self.f), "--path=session.status", "--value=[外部] 会計: 取込", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["session"]["status"], "[外部] 会計: 取込")
        r = run_ctl("set", str(self.f), "--path=session.phase", "--value=3", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["session"]["phase"], "3")

    def test_bracket_value_hint(self):
        # 文字列でない項目では従来どおり YAML として読み、読めなければ案内する
        r = run_ctl("set", str(self.f), "--path=session", "--value=[外部] 会計: 取込", "--no-postprocess")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("先頭が `[`", r.stderr)
        self.assertIn("--value-file", r.stderr)

    def test_remove_multiple_where(self):
        r = run_ctl("remove", str(self.f), "--path=questions", "--where=id=Q1", "--where=id=Q3", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([q["id"] for q in self.load()["questions"]], ["Q2"])

    def test_remove_dict_key(self):
        r = run_ctl("remove", str(self.f), "--path=scenarios.0.rules", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("rules", self.load()["scenarios"][0])

    def test_view_scenarios_name(self):
        r = run_ctl("view", str(self.f), "--view=scenarios", "--name=a", "--out=json")
        self.assertEqual([s["name"] for s in json.loads(r.stdout)["scenarios"]], ["a"])

    def test_rename_agg_and_ctx_exclusive(self):
        r = run_ctl("rename", str(self.f), "--from=A", "--to=B", "--ctx=bc", "--agg=X", "--no-postprocess")
        self.assertEqual(r.returncode, 2)

    def test_purge_default_is_plan_only(self):
        before = self.f.read_text(encoding="utf-8")
        r = run_ctl("purge", str(self.f), "--name=a")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("計画のみ", r.stderr)
        self.assertEqual(self.f.read_text(encoding="utf-8"), before)
        r = run_ctl("purge", str(self.f), "--name=a", "--apply", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["scenarios"], [])

    def test_quint_passes_unknown_args(self):
        r = run_ctl("quint", str(self.f), "--definitely-unknown-flag", "--out", str(self.dir / "x.qnt"))
        # dmlctl 自身は拒否せず、dml_to_quint.py の parser が受け取って判断する
        self.assertNotIn("dmlctl: error", r.stderr)
        self.assertIn("--definitely-unknown-flag", r.stderr)

    def test_other_commands_reject_unknown_args(self):
        r = run_ctl("view", str(self.f), "--view=scenarios", "--bogus")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unrecognized arguments", r.stderr)


class InitTest(unittest.TestCase):
    def test_html_link_from_file_name_and_no_phase(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "eventstorming-20261204-1200.dml.yaml"
            r = run_ctl("init", str(f), "--session-id=other-id", "--domain=x", "--no-postprocess")
            self.assertEqual(r.returncode, 0, r.stderr)
            session = yaml.safe_load(f.read_text(encoding="utf-8"))["session"]
            self.assertEqual(session["html_link"], "../../dist/eventstorming/eventstorming-20261204-1200.html")
            self.assertNotIn("phase", session)


class ArtifactRebuildTest(unittest.TestCase):
    def test_existing_artifact_html_is_rebuilt(self):
        import dmlctl
        with tempfile.TemporaryDirectory() as d:
            stem = f"zz-test-artifact-{Path(d).name}"
            f = Path(d) / f"{stem}.dml.yaml"
            f.write_text(yaml.safe_dump({"session": {"id": "t", "domain": "d"}}), encoding="utf-8")
            art = dmlctl._artifact_html_path(f)
            plain = art.with_name(f"{stem}.html")
            art.parent.mkdir(parents=True, exist_ok=True)
            art.write_text("old", encoding="utf-8")
            try:
                r = run_ctl("set", str(f), "--path=session.status", "--value=x")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("Artifact を再公開してください", r.stderr)
                self.assertNotEqual(art.read_text(encoding="utf-8"), "old")
            finally:
                art.unlink(missing_ok=True)
                plain.unlink(missing_ok=True)

    def test_no_artifact_no_rebuild(self):
        with tempfile.TemporaryDirectory() as d:
            stem = f"zz-test-noart-{Path(d).name}"
            f = Path(d) / f"{stem}.dml.yaml"
            f.write_text(yaml.safe_dump({"session": {"id": "t", "domain": "d"}}), encoding="utf-8")
            import dmlctl
            plain = dmlctl._artifact_html_path(f).with_name(f"{stem}.html")
            try:
                r = run_ctl("set", str(f), "--path=session.status", "--value=x")
                self.assertNotIn("再公開", r.stderr)
                self.assertFalse(dmlctl._artifact_html_path(f).exists())
            finally:
                plain.unlink(missing_ok=True)


class ValidateListItemTest(unittest.TestCase):
    def test_list_as_item_message_is_factual(self):
        errs = validate_dml_text("scenarios:\n  - [{name: a, ctx: b, actor: X, cmd: C, evt: E}]\n")
        joined = " / ".join(errs)
        self.assertNotIn("同時に指定できません", joined)
        self.assertIn("リストを 1 要素として追加した可能性", joined)


class GrillPendingFullTextTest(unittest.TestCase):
    def test_free_text_not_truncated(self):
        long = "あ" * 300
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "answers").mkdir()
            (root / "answers" / "q-1--u.json").write_text(json.dumps({"qid": "q-1", "at": "2026-12-04T00:00:00Z",
                                                                       "text": long}), encoding="utf-8")
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(grill_pending.main([str(root)]), 1)
            self.assertIn(long, buf.getvalue())
            buf = io.StringIO()
            with redirect_stdout(buf):
                grill_pending.main([str(root), "--width=10"])
            self.assertIn("（全 300 字", buf.getvalue())


class ProseOpenMarkerTest(unittest.TestCase):
    """S4-F14: フェーズ 6 以降に散文へ残った「[?]」「仮決め」を知らせる（open の質問を指すものは除く）。"""

    def model(self, phase="6", status="closed") -> dict:
        return {
            "session": {"phase": phase},
            "questions": [{"id": "Q2", "topic": "t", "status": status}],
            "narratives": [
                {"id": "happy", "kind": "happy", "prose": "メールが出る（時刻は未確認 [?] Q2）"},
                {"id": "alt", "kind": "alt", "prose": "期限は 7 日と AI が仮決めした"},
            ],
        }

    def test_flags_after_phase6(self):
        f = C.prose_open_marker(self.model())
        self.assertEqual([x.path for x in f], ["narratives[0].prose", "narratives[1].prose"])
        self.assertIn("Q2 は closed", f[0].message)

    def test_open_question_reference_is_fine(self):
        f = C.prose_open_marker(self.model(status="open"))
        self.assertEqual([x.path for x in f], ["narratives[1].prose"])

    def test_before_phase6_silent(self):
        self.assertEqual(C.prose_open_marker(self.model(phase="5")), [])


if __name__ == "__main__":
    unittest.main()


class PathSelectorTest(CtlTestBase):
    """パス指定の改善（[N] の添字・複数条件・選択値の中のドット）と、失敗にしなくてよい操作。"""

    def setUp(self):
        super().setUp()
        self.f.write_text(yaml.safe_dump({
            "session": {"id": "t", "domain": "d"},
            "scenarios": [{"name": "v1.2 を公開する", "ctx": "bc", "actor": "X", "cmd": "A", "evt": "E",
                           "rules": [{"rule": "r0"}, {"rule": "r1"}]}],
            "aggregates": [{"name": "Order", "ctx": "bc", "states": ["NEW", "PAID", "SHIPPED"],
                            "transitions": [{"from": "NEW", "to": "PAID", "via": "Pay"},
                                            {"from": "PAID", "to": "SHIPPED", "via": "Ship"},
                                            {"from": "NEW", "to": "SHIPPED", "via": "Ship"}]}],
            "questions": [{"id": "Q1", "topic": "t1"}],
        }, allow_unicode=True), encoding="utf-8")

    def test_bracket_index(self):
        r = run_ctl("set", str(self.f), "--path=scenarios[0].rules[1].rule", "--value=x", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["scenarios"][0]["rules"][1]["rule"], "x")

    def test_dot_inside_selector_value(self):
        r = run_ctl("set", str(self.f), "--path=scenarios[name=v1.2 を公開する].rules.0.why", "--value=w",
                    "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["scenarios"][0]["rules"][0]["why"], "w")

    def test_multi_condition_selector(self):
        r = run_ctl("set", str(self.f), "--path=aggregates[name=Order].transitions[from=NEW,to=SHIPPED].when",
                    "--value=前払いなし: 直送", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        ts = self.load()["aggregates"][0]["transitions"]
        self.assertEqual(ts[2]["when"], "前払いなし: 直送")
        self.assertNotIn("when", ts[0])

    def test_update_where_multi_condition(self):
        r = run_ctl("update", str(self.f), "--path=aggregates[name=Order].transitions", "--where=from=NEW,to=PAID",
                    "--set-key=when", "--value=w", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["aggregates"][0]["transitions"][0]["when"], "w")

    def test_ambiguous_selector_fails(self):
        before = self.f.read_text(encoding="utf-8")
        r = run_ctl("set", str(self.f), "--path=aggregates[name=Order].transitions[from=NEW].when", "--value=w",
                    "--no-postprocess")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("2 件", r.stderr)
        self.assertEqual(self.f.read_text(encoding="utf-8"), before)

    def test_unset_missing_key_fails_with_keys(self):
        r = run_ctl("update", str(self.f), "--path=questions", "--where=id=Q1", "--unset-key=topik",
                    "--no-postprocess")
        self.assertEqual(r.returncode, 2)
        self.assertIn("topic", r.stderr)

    def test_string_value_keeps_hash_and_newline(self):
        for v in ["Issue #12 を直す", "a\nb"]:
            r = run_ctl("set", str(self.f), "--path=session.goal", f"--value={v}", "--no-postprocess")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(self.load()["session"]["goal"], v)
        r = run_ctl("set", str(self.f), "--path=session.goal", "--value='quoted: x'", "--no-postprocess")
        self.assertEqual(self.load()["session"]["goal"], "quoted: x")

    def test_remove_where_multi_condition(self):
        r = run_ctl("remove", str(self.f), "--path=aggregates[name=Order].transitions",
                    "--where=from=NEW,to=SHIPPED", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        ts = self.load()["aggregates"][0]["transitions"]
        self.assertEqual([(t["from"], t["to"]) for t in ts], [("NEW", "PAID"), ("PAID", "SHIPPED")])

    def test_oneof_violation_shows_quote_hint(self):
        run_ctl("add", str(self.f), "--to=contexts", "--item={name: bc}", "--no-postprocess")
        r = run_ctl("set", str(self.f), "--path=contexts[name=bc].resp", "--value=a: b", "--no-postprocess")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("クォート", r.stderr)

    def test_refs_exit_codes(self):
        self.assertEqual(run_ctl("refs", str(self.f), "--name=Nope").returncode, 0)
        self.assertEqual(run_ctl("refs", str(self.f), "--name=Nope", "--expect-none").returncode, 0)
        self.assertEqual(run_ctl("refs", str(self.f), "--name=Order", "--expect-none").returncode, 1)

    def test_flow_mapping_comma_split_warns(self):
        r = run_ctl("add", str(self.f), "--to=scenarios.0.rules", "--item={rule: Ship in 3 days, unless held}",
                    "--dry-run")
        self.assertIn("カンマで割れた", r.stderr)

    def test_value_file_reads_yaml_for_dict_path(self):
        lang = self.dir / "lang.yaml"
        lang.write_text("cmds:\n  A: えー\n", encoding="utf-8")
        run_ctl("add", str(self.f), "--to=contexts", "--item={name: bc}", "--no-postprocess")
        r = run_ctl("set", str(self.f), "--path=contexts[name=bc].lang", f"--value-file={lang}", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["contexts"][0]["lang"], {"cmds": {"A": "えー"}})

    def test_value_file_keeps_prose_raw_for_string_path(self):
        prose = self.dir / "p.txt"
        prose.write_text("**境界**: x\n- y", encoding="utf-8")
        r = run_ctl("set", str(self.f), "--path=session.goal", f"--value-file={prose}", "--no-postprocess")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.load()["session"]["goal"], "**境界**: x\n- y")
