#!/usr/bin/env python3
"""改善計画 20261128-invariants-flows-and-grill-tooling の判断 1〜5 の単体テスト。

1. 生成は from: NONE の遷移（状態遷移図で [*] から、詳細に「（生成）」）
2. transitions[].for_check（HTML の「検査用」・note が無いと for_check_note が警告）
3. decisions[].chosen の配列（schema・decision_chosen_adopted・HTML・dmlctl decision の複数指定）
4. drafted_by（schema・view ai-decided の ai_drafted・HTML の「AI 下書き」）
5. brs[].flows（pick_active_branch・ビルダーの流れ・alt_flow_takes_default_branch・flow_chain_resolution）

実行: python3 scripts/tests/test_modeling_decisions.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import yaml  # noqa: E402

import eventstorming_build as b  # noqa: E402
import validate_dml  # noqa: E402
from dml_filters.checks import CHECKS  # noqa: E402
from dml_filters.flow_walk import pick_active_branch  # noqa: E402
from dml_filters.views import VIEWS  # noqa: E402

DMLCTL = SCRIPTS / "dmlctl.py"


def _schema_errors(model: dict) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".dml.yaml", delete=False, encoding="utf-8") as f:
        yaml.safe_dump(model, f, allow_unicode=True)
        path = f.name
    r = subprocess.run([sys.executable, str(SCRIPTS / "validate_dml.py"), path], capture_output=True, text=True)
    Path(path).unlink()
    return [] if r.returncode == 0 else [r.stdout + r.stderr]


AGG = {
    "name": "Consultation", "ctx": "a", "states": ["PENDING", "ANSWERED"],
    "transitions": [
        {"from": "NONE", "to": "PENDING", "via": "AskSpecialist"},
        {"from": "PENDING", "to": "ANSWERED", "via": "Answer"},
        {"from": "ANSWERED", "to": "PENDING", "via": "AskSpecialist", "for_check": True},
    ],
    "drafted_by": "ai-draft",
}


class TestCreationAndForCheck(unittest.TestCase):
    def test_schema_accepts(self):
        self.assertEqual(_schema_errors({"aggregates": [AGG]}), [])

    def test_state_diagram_uses_start_and_marks_check(self):
        html = b._render_state_diagram(AGG, {})
        self.assertIn("[*] --> PENDING", html)
        self.assertNotIn('as NONE', html)
        self.assertIn("（検査用）", html)

    def test_for_check_note_warns(self):
        f = CHECKS["for_check_note"]({"aggregates": [AGG]})
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0].severity, "warn")
        agg = {**AGG, "transitions": [dict(t, note="2 件目の相談を同じ記録で表すため") if t.get("for_check") else t
                                      for t in AGG["transitions"]]}
        self.assertEqual(CHECKS["for_check_note"]({"aggregates": [agg]}), [])

    def test_aggregate_card_shows_creation_check_and_draft(self):
        model = {"contexts": [{"name": "a", "aggs": ["Consultation"]}], "aggregates": [AGG]}
        html = b.render_agg_cards_from_dml(model, {})
        self.assertIn("（生成）", html)
        self.assertIn("検査用", html)
        self.assertIn("AI 下書き（要確認）", html)

    def test_reachability_ok_with_creation(self):
        self.assertEqual(CHECKS["state_reachability"]({"aggregates": [AGG]}), [])
        self.assertEqual(CHECKS["transition_state_integrity"]({"aggregates": [AGG]}), [])


class TestMultiChosen(unittest.TestCase):
    def _dec(self, chosen, adopted=("a", "b")):
        return {"id": "D1", "topic": "t", "chosen": chosen, "affects": ["session.goal"],
                "options": [{"name": n, **({"adopted": True} if n in adopted else {})} for n in ("a", "b", "c")]}

    def test_schema_and_check(self):
        m = {"decisions": [self._dec(["a", "b"])]}
        self.assertEqual(_schema_errors(m), [])
        self.assertEqual(CHECKS["decision_chosen_adopted"](m), [])
        bad = {"decisions": [self._dec(["a", "b"], adopted=("a",))]}
        self.assertEqual(len(CHECKS["decision_chosen_adopted"](bad)), 1)
        unknown = {"decisions": [self._dec(["a", "z"], adopted=())]}
        self.assertEqual(len(CHECKS["decision_chosen_adopted"](unknown)), 1)

    def test_html_marks_all_chosen(self):
        d = self._dec(["a", "b"], adopted=())
        html = b.render_decisions({"decisions": [d]}, {})
        self.assertEqual(html.count('class="opt adopted"'), 2)
        self.assertEqual(html.count('class="opt rejected"'), 1)

    def test_dmlctl_decision_multiple(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "t.dml.yaml"
            f.write_text(yaml.safe_dump({"decisions": [{
                "id": "D1", "topic": "t", "chosen": "a",
                "options": [{"name": "a", "adopted": True, "why": "w"}, {"name": "b"}, {"name": "c"}]}]}),
                encoding="utf-8")
            r = subprocess.run([sys.executable, str(DMLCTL), "decision", str(f), "--id=D1", "--choose=b",
                                "--choose=c", "--no-postprocess"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            d = yaml.safe_load(f.read_text(encoding="utf-8"))["decisions"][0]
            self.assertEqual(d["chosen"], ["b", "c"])
            a, bb, c = d["options"]
            self.assertNotIn("adopted", a)
            self.assertIn("当初の採用理由: w", a["why_not"])
            self.assertTrue(bb["adopted"] and c["adopted"])
            self.assertEqual(CHECKS["decision_chosen_adopted"]({"decisions": [d]}), [])


class TestDraftedBy(unittest.TestCase):
    def test_view_lists_drafts(self):
        model = {
            "aggregates": [AGG],
            "policies": [{"name": "Remind", "ctx": "a", "drafted_by": "ai-draft"}],
            "invariants": [{"name": "X", "kind": "safety", "never": [{"agg": "Consultation", "in": ["PENDING"]}],
                            "drafted_by": "user"}],
            "scenarios": [{"name": "提出する", "ctx": "a", "actor": "P", "cmd": "Submit",
                           "rules": [{"rule": "R", "drafted_by": "ai-draft"}]}],
        }
        self.assertEqual(_schema_errors(model), [])
        out = VIEWS["ai-decided"](model)
        paths = [r["path"] for r in out["ai_drafted"]]
        self.assertEqual(paths, ["aggregates[0]", "policies[0]", "scenarios[0].rules[0]"])
        self.assertEqual(out["count"], 3)


class TestBranchFlows(unittest.TestCase):
    def _model(self, flows=True):
        returned = {"cond": "差し戻し", "evt": "PlanReturned", "next": "直す"}
        if flows:
            returned["flows"] = ["alt-returned"]
        return {
            "narratives": [
                {"id": "happy", "kind": "happy", "entry": "提出する", "prose": "p"},
                {"id": "alt-returned", "kind": "alt", "entry": "判断する", "prose": "p"},
            ],
            "scenarios": [
                {"name": "提出する", "ctx": "a", "actor": "P", "cmd": "Submit", "evt": "Submitted", "next": "判断する"},
                {"name": "判断する", "ctx": "a", "actor": "B", "cmd": "Decide",
                 "brs": [returned, {"cond": "承認", "evt": "PlanApproved"}]},
                {"name": "直す", "ctx": "a", "actor": "AI", "cmd": "Revise", "evt": "Revised", "next": "提出する"},
            ],
        }

    def test_pick_active_branch(self):
        sc = self._model()["scenarios"][1]
        self.assertEqual(pick_active_branch(sc, "alt-returned")["evt"], "PlanReturned")
        # flows を持つ分岐は、メインの流れの既定の分岐には選ばれない（先頭にあっても）
        self.assertEqual(pick_active_branch(sc, "happy")["evt"], "PlanApproved")

    def test_schema_and_checks(self):
        m = self._model()
        self.assertEqual(_schema_errors(m), [])
        self.assertEqual(CHECKS["alt_flow_takes_default_branch"](m), [])
        self.assertEqual(CHECKS["flow_chain_resolution"](m), [])
        m["scenarios"][1]["brs"][0]["flows"] = ["alt-typo"]
        self.assertEqual(len(CHECKS["flow_chain_resolution"](m)), 1)

    def test_without_flows_is_warned(self):
        self.assertEqual(len(CHECKS["alt_flow_takes_default_branch"](self._model(flows=False))), 1)

    def test_builder_walks_returned_branch(self):
        flows = b.build_flows_from_dml(self._model(), {})
        alt = [f for f in flows if "alt-returned" in f.title or f.title == "alt-returned"]
        self.assertTrue(alt)
        text = repr(alt[0])
        self.assertIn("PlanReturned", text)
        self.assertIn("Revise", text)
        happy = [f for f in flows if f is not alt[0]][0]
        self.assertNotIn("PlanReturned", repr(happy))


if __name__ == "__main__":
    unittest.main()
