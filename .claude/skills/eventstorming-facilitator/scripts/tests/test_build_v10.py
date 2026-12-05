#!/usr/bin/env python3
"""HTML ビルダーの v10 対応（2026-12-04 の通しシミュレーション T2〜T4）の単体テスト。

- T2: brs[].after / policies[].within / policies[].timer の ⏱ 表示、cancel_on・repeat、ai-assumed の「仮置き」
- T3: invariants[] の節、検査結果ファイル（dist/verify/<session>.check.json）の読み取り、
      requires・rules・decided_by の表示、BC カード（type / external / sub / note / decided_by / 改行）、
      コンテキストマップ（層状の配置・rel と roles の日本語・外部の破線・双方向の 1 本化）
- T4: narratives[].via、terminal: happy の誤用の警告、via 未指定の注意、排他な POLICY の分岐 X、
      POLICY とシナリオの二重描画の解消、trgs.mode any の OR 合流、繰り返しの印、
      transitions[].from の配列、lang.states の `Agg.STATE`
- build_variants（通常版と Artifact 版を 1 回で書く）

依存: stdlib unittest + PyYAML。実行: python3 scripts/tests/test_build_v10.py
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import yaml  # noqa: E402

import eventstorming_build as eb  # noqa: E402
from validate_dml import validate_dml_text  # noqa: E402


def build_html(model: dict, *, check: dict | str | None = None, stem: str = "t") -> str:
    """model を一時ディレクトリでビルドして通常版 HTML を返す。check を渡すと検査結果ファイルも置く。"""
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "docs" / f"{stem}.dml.yaml"
        src.parent.mkdir(parents=True)
        src.write_text(yaml.safe_dump(model, allow_unicode=True, sort_keys=False), encoding="utf-8")
        out_dir = Path(d) / "out" / "eventstorming"
        if check is not None:
            vdir = Path(d) / "out" / "verify"
            vdir.mkdir(parents=True)
            text = check if isinstance(check, str) else json.dumps(check, ensure_ascii=False)
            (vdir / f"{stem}.check.json").write_text(text, encoding="utf-8")
        out = eb.build(src, out_dir)
        return out.read_text(encoding="utf-8")


def flows_of(model: dict):
    return eb.build_flows_from_dml(model, eb.build_glossary_index_from_dml(model))


def event_labels(flow) -> list[str]:
    return [n.label for lane in flow.lanes for n in lane.notes if n.kind == "event"]


def section(html: str, title_prefix: str) -> str:
    """<h2>N. …</h2> から次の <h2> までを切り出す。"""
    m = re.search(r"<h2>" + re.escape(title_prefix) + r".*?</h2>(.*?)(?=<h2>|$)", html, re.S)
    return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# 共通の小さなモデル
# ---------------------------------------------------------------------------

def claim_model() -> dict:
    """督促（タイマー・繰り返し・排他な POLICY）と支払期限（after）を持つ保険金請求の縮小版。"""
    return {
        "session": {"id": "t", "domain": "保険金請求"},
        "contexts": [{
            "name": "claims", "label_ja": "請求対応",
            "lang": {
                "aggs": {"Claim": "保険金請求"},
                "cmds": {"RequestDocuments": "書類を案内する", "SendReminder": "督促する",
                         "HoldClaim": "保留にする", "DetectOverdue": "期限切れを検知する"},
                "evts": {"DocumentsRequested": "書類が案内された", "DocumentsOverdue": "期限が過ぎた",
                         "ReminderSent": "督促した", "ClaimHeld": "保留になった",
                         "DocumentsArrived": "書類が届いた"},
                "pols": {"RemindOnOverdue": "期限切れなら督促する", "HoldOnThirdOverdue": "3 回目なら保留",
                         "WatchAfterRequest": "案内したら見張る", "RewatchAfterReminder": "督促したら再び見張る"},
                "states": {"WAITING": "書類待ち", "REMINDED_TWICE": "督促2回済み", "HELD": "保留"},
            },
        }],
        "aggregates": [{"name": "Claim", "ctx": "claims",
                        "states": ["WAITING", "REMINDED_TWICE", "HELD"],
                        "transitions": [{"from": ["WAITING", "REMINDED_TWICE"], "to": "HELD", "via": "HoldClaim"}]}],
        "narratives": [
            {"id": "happy", "kind": "happy", "title": "本線", "entry": "担当者が書類を案内する", "prose": "p"},
            {"id": "alt-overdue", "kind": "alt", "title": "督促", "entry": "システムが期限切れを検知する", "prose": "p"},
        ],
        "scenarios": [
            {"name": "担当者が書類を案内する", "ctx": "claims", "actor": "Handler",
             "cmd": "RequestDocuments", "evt": "DocumentsRequested", "agg": "Claim"},
            {"name": "システムが期限切れを検知する", "ctx": "claims", "actor": "System", "cmd": "DetectOverdue",
             "brs": [{"cond": "期限までに届かない", "after": "案内から30日", "decided_by": "ai-assumed",
                      "evt": "DocumentsOverdue", "next": "システムが督促する"}]},
            {"name": "システムが督促する", "ctx": "claims", "actor": "System",
             "cmd": "SendReminder", "evt": "ReminderSent", "agg": "Claim"},
        ],
        "policies": [
            {"name": "WatchAfterRequest", "ctx": "claims", "trg": "DocumentsRequested", "cmd": "DetectOverdue",
             "timer": {"after": "30日", "cancel_on": ["DocumentsArrived"], "decided_by": "ai-assumed"}},
            {"name": "RemindOnOverdue", "ctx": "claims", "trg": "DocumentsOverdue", "cmd": "SendReminder",
             "evt": "ReminderSent", "agg": "Claim", "within": "翌営業日",
             "requires": [{"agg": "Claim", "in": ["WAITING"]}],
             "rules": [{"rule": "督促は 2 回まで", "why": "3 回目は保留にする"}]},
            {"name": "HoldOnThirdOverdue", "ctx": "claims", "trg": "DocumentsOverdue", "cmd": "HoldClaim",
             "evt": "ClaimHeld", "agg": "Claim", "requires": [{"agg": "Claim", "in": ["REMINDED_TWICE"]}]},
            {"name": "RewatchAfterReminder", "ctx": "claims", "trg": "ReminderSent", "cmd": "DetectOverdue",
             "timer": {"after": "督促から30日", "repeat": True}, "decided_by": "ai-persona"},
        ],
    }


class ModelIsSchemaValidTest(unittest.TestCase):
    def test_fixture_follows_v10_schema(self):
        errors = validate_dml_text(yaml.safe_dump(claim_model(), allow_unicode=True))
        self.assertEqual(errors, [])


# ---------------------------------------------------------------------------
# T2: 期限 ⏱
# ---------------------------------------------------------------------------

class TimeBadgeTest(unittest.TestCase):
    def setUp(self):
        self.html = build_html(claim_model())

    def test_branch_after_is_drawn_on_flow_and_card(self):
        self.assertIn("⏱ 案内から30日", section(self.html, "2."))
        self.assertIn("⏱ 案内から30日", section(self.html, "8."))

    def test_within_is_drawn(self):
        self.assertIn("⏱ 遅くとも 翌営業日", section(self.html, "2."))
        self.assertIn("⏱ 遅くとも 翌営業日", section(self.html, "8."))

    def test_timer_after_cancel_on_repeat(self):
        sec2 = section(self.html, "2.")
        self.assertIn("⏱ 30日 待って起動", sec2)
        self.assertIn("✕ 書類が届いた が起きたら取り消し", sec2)
        self.assertIn("🔁 繰り返す", section(self.html, "8."))

    def test_ai_assumed_values_are_marked(self):
        self.assertIn("⏱ 案内から30日・仮置き（要確認）", self.html)
        self.assertIn("⏱ 30日 待って起動・仮置き（要確認）", self.html)
        self.assertIn("nb-assumed", self.html)

    def test_events_only_view_keeps_policy_timer(self):
        # EVT のみビューでは POLICY の付箋が落ちるが、⏱ は次の EVT（無ければ直前の EVT）に引き継ぐ
        flow = flows_of(claim_model())[0]
        steps = eb._events_only_steps(flow)
        texts = [b[1] for _, n, _, _ in steps for b in n.badges]
        self.assertTrue(any(t.startswith("⏱ 30日 待って起動") for t in texts), texts)


# ---------------------------------------------------------------------------
# T3: invariants / 検査結果 / requires / rules / decided_by
# ---------------------------------------------------------------------------

def model_with_invariants() -> dict:
    m = claim_model()
    m["aggregates"].append({"name": "Payment", "ctx": "claims", "states": ["PAID"], "decided_by": "ai-default"})
    m["contexts"][0]["lang"]["aggs"]["Payment"] = "支払"
    m["contexts"][0]["lang"]["states"]["PAID"] = "支払済"
    m["invariants"] = [
        {"name": "NoPayWhileHeld", "kind": "safety",
         "never": [{"agg": "Claim", "in": ["HELD"]}, {"agg": "Payment", "in": ["PAID"]}],
         "decided_by": "ai-persona", "note": "保留中に払わない"},
        {"name": "HeldIsResolved", "kind": "liveness",
         "when": {"agg": "Claim", "in": ["HELD"]}, "eventually": {"agg": "Payment", "in": ["PAID"]}},
    ]
    return m


class TimerCalendarTest(unittest.TestCase):
    """S4-F7: timer.calendar（開館日・営業日など、日数を数える暦）を ⏱ の印に添える。"""

    def test_calendar_in_badge(self):
        pol = {"name": "Expire", "trg": "Notified", "timer": {"after": "7日", "calendar": "開館日"}}
        badges = eb.policy_time_badges(pol, {})
        self.assertIn("⏱ 7日（開館日で数える） 待って起動", badges[0][1])
        m = {"policies": [dict(pol, ctx="c", cmd="X")]}
        self.assertEqual(validate_dml_text(yaml.safe_dump(m, allow_unicode=True)), [])


class S1DisplayFixesTest(unittest.TestCase):
    """S1 の移行で見つかった表示の問題。"""

    def test_none_state_label(self):
        self.assertEqual(eb.state_label("Visit", "NONE", {}), "まだ無い")
        self.assertIn("まだ無い", eb.requires_text([{"agg": "Visit", "in": ["NONE"]}], {}))

    def test_duplicate_never_reads_as_n_instances(self):
        m = {"aggregates": [{"name": "Entry", "ctx": "c", "instances": 2, "states": ["PROMOTED"]}],
             "invariants": [{"name": "One", "kind": "safety",
                             "never": [{"agg": "Entry", "in": ["PROMOTED"]}, {"agg": "Entry", "in": ["PROMOTED"]}]}]}
        html = build_html(m)
        self.assertIn("が 2 件同時に", html)

    def test_no_event_policy_badges_stay_on_trigger(self):
        m = {
            "narratives": [{"id": "happy", "kind": "happy", "entry": "予約する", "prose": "p"}],
            "scenarios": [
                {"name": "予約する", "ctx": "r", "actor": "Patient", "cmd": "Book", "evt": "Booked", "next": "受け付ける"},
                {"name": "受け付ける", "ctx": "r", "actor": "Clerk", "cmd": "CheckIn", "evt": "CheckedIn"},
            ],
            "policies": [{"name": "Remind", "ctx": "r", "trg": "Booked", "timer": {"after": "前日"}}],
        }
        steps = eb._events_only_steps(flows_of(m)[0])
        by = {n.label: [b[1] for b in n.badges] for _, n, _, _ in steps}
        self.assertTrue(any("Remind" in t and "⏱" in t for t in by["Booked"]))
        self.assertFalse(any("⏱" in t for t in by["CheckedIn"]))


class ViaRejectionTest(unittest.TestCase):
    """S1 T37: via に errs[].err を書くと「この流れでは断られて終わる」を描く。"""

    def model(self) -> dict:
        return {
            "narratives": [
                {"id": "happy", "kind": "happy", "entry": "受け付ける", "prose": "p"},
                {"id": "alt", "kind": "alt", "entry": "受け付ける", "prose": "p",
                 "via": {"取り消す": "CancelAfterCheckIn"}},
            ],
            "scenarios": [
                {"name": "受け付ける", "ctx": "r", "actor": "Clerk", "cmd": "CheckIn", "evt": "CheckedIn",
                 "next": "取り消す"},
                {"name": "取り消す", "ctx": "r", "actor": "Patient", "cmd": "Cancel", "evt": "Cancelled",
                 "errs": [{"cond": "受付済み", "err": "CancelAfterCheckIn"}], "next": "保留する"},
                {"name": "保留する", "ctx": "r", "actor": "Clerk", "cmd": "Hold", "evt": "Held"},
            ],
        }

    def test_flow_ends_with_rejection(self):
        alt = flows_of(self.model())[1]
        kinds = [(n.kind, n.label) for lane in alt.lanes for n in lane.notes]
        self.assertEqual(kinds[-1], ("rejected", "CancelAfterCheckIn"))
        self.assertNotIn(("event", "Cancelled"), kinds)
        self.assertNotIn(("event", "Held"), kinds)
        happy = flows_of(self.model())[0]
        self.assertIn(("event", "Held"), [(n.kind, n.label) for lane in happy.lanes for n in lane.notes])

    def test_view_and_check_accept_err(self):
        from dml_filters.checks import flow_chain_resolution
        from dml_filters.views import flow_causality
        self.assertEqual(flow_chain_resolution(self.model()), [])
        steps = flow_causality(self.model())["flows"][1]["steps"]
        self.assertEqual(steps[-1]["rejected"]["err"], "CancelAfterCheckIn")


class InvariantSectionTest(unittest.TestCase):
    def test_safety_and_liveness_in_japanese(self):
        html = build_html(model_with_invariants())
        sec = section(html, "9.")
        self.assertIn("同時に成り立ってはならない", sec)
        self.assertIn("「保険金請求が 保留」 かつ 「支払が 支払済」", sec)
        self.assertIn("「保険金請求が 保留」なら、<strong>いずれ</strong>「支払が 支払済」になる", sec)
        self.assertIn("AI が決めた（要確認）", sec)

    def test_unchecked_when_no_result_file(self):
        sec = section(build_html(model_with_invariants()), "9.")
        self.assertIn("モデル検査: 未検査", sec)
        self.assertIn("t.check.json", sec)

    def test_reads_check_json(self):
        check = {
            "checked_at": "2026-12-04T10:00:00Z", "overall": "counterexample",
            "summary": "liveness に反例",
            "invariants": [
                {"name": "NoPayWhileHeld", "kind": "safety", "result": "verified", "detail": "網羅"},
                {"name": "HeldIsResolved", "kind": "liveness", "result": "counterexample", "detail": "12 手"},
            ],
        }
        sec = section(build_html(model_with_invariants(), check=check), "9.")
        self.assertIn("モデル検査: 反例あり", sec)
        self.assertIn("liveness に反例", sec)
        self.assertIn("網羅して違反なし（verified）", sec)
        self.assertIn("反例あり（counterexample） — 12 手", sec)
        self.assertNotIn("未検査", sec)

    def test_broken_check_json_is_reported(self):
        sec = section(build_html(model_with_invariants(), check="{not json"), "9.")
        self.assertIn("結果を読めません", sec)

    def test_placeholder_without_invariants(self):
        sec = section(build_html(claim_model()), "9.")
        self.assertIn("invariants[]）はまだありません", sec)


class RequiresRulesDecidedByTest(unittest.TestCase):
    def setUp(self):
        m = model_with_invariants()
        m["scenarios"][0]["requires"] = [{"agg": "Payment", "in": ["PAID"]}]
        m["scenarios"][0]["decided_by"] = "ai-persona"
        m["scenarios"][1]["brs"][0]["requires"] = [{"agg": "Claim", "in": ["WAITING"]}]
        m["contexts"][0]["decided_by"] = "ai-default"
        self.html = build_html(m)

    def test_requires_on_cards(self):
        sec8 = section(self.html, "8.")
        self.assertIn("前提:</strong> 支払が 支払済 のとき", sec8)          # scenario.requires
        self.assertIn("前提:</strong> 保険金請求が 書類待ち のとき", sec8)    # policy.requires
        self.assertIn("前提: 保険金請求が 書類待ち のとき", sec8)             # brs[].requires（印）

    def test_policy_rules(self):
        sec8 = section(self.html, "8.")
        self.assertIn("ガード（いつ起動する・しない）", sec8)
        self.assertIn("督促は 2 回まで", sec8)

    def test_decided_by_marks_everywhere(self):
        for sec_no in ("6.", "7.", "8.", "9."):
            self.assertIn("AI が決めた（要確認）", section(self.html, sec_no), sec_no)


# ---------------------------------------------------------------------------
# T3: BC カードとコンテキストマップ
# ---------------------------------------------------------------------------

def map_model() -> dict:
    return {
        "session": {"id": "t", "domain": "受発注"},
        "domains": [{"name": "o2c", "subs": [
            {"name": "promising", "type": "CORE_SUBDOMAIN"},
            {"name": "bought", "type": "GENERIC_SUBDOMAIN"}]}],
        "contexts": [
            {"name": "partner-edi", "label_ja": "取引先EDI", "external": True, "type": "SYSTEM", "sub": "bought",
             "note": "自社では変えられない",
             "dn": [{"ctx": "edi-gateway", "rel": "Published-Language", "roles": ["U", "PL"], "prRoles": ["D", "ACL"]}]},
            {"name": "edi-gateway", "label_ja": "EDI連携",
             "up": [{"ctx": "partner-edi", "rel": "ACL", "roles": ["D", "ACL"], "note": "方言を翻訳"}],
             "dn": [{"ctx": "order-entry", "rel": "Customer-Supplier", "roles": ["U", "S"]}]},
            {"name": "order-entry", "label_ja": "受注管理", "sub": "promising", "decided_by": "ai-persona",
             "description": "**境界の理由**: 受注を持つ\n**含むシナリオ**: 受注登録",
             "up": [{"ctx": "edi-gateway", "rel": "Customer-Supplier", "roles": ["D", "C"]}],
             "dn": [{"ctx": "billing", "rel": "Customer-Supplier"}]},
            {"name": "billing", "label_ja": "請求",
             "up": [{"ctx": "accounting", "rel": "Conformist", "roles": ["D", "CF"]}]},
            {"name": "accounting", "label_ja": "会計パッケージ", "external": True},
            {"name": "hr", "label_ja": "人事", "dn": [{"ctx": "billing", "rel": "Separate-Ways"}]},
        ],
    }


class BcCardTest(unittest.TestCase):
    def setUp(self):
        self.sec = section(build_html(map_model()), "6.")

    def test_chips(self):
        self.assertIn("外部システム", self.sec)
        self.assertIn("種類: SYSTEM（システム）", self.sec)
        self.assertIn("サブドメイン: bought（汎用）", self.sec)
        self.assertIn("サブドメイン: promising（中核）", self.sec)
        self.assertIn('class="bc-card is-external"', self.sec)

    def test_note_label_and_decided_by(self):
        self.assertIn("自社では変えられない", self.sec)
        self.assertIn('<span class="label-ja">受注管理</span>', self.sec)
        self.assertIn("AI が決めた（要確認）", self.sec)

    def test_description_keeps_line_breaks(self):
        self.assertIn("受注を持つ<br>", self.sec)

    def test_dep_line_has_rel_in_japanese(self):
        self.assertIn("ACL（腐敗防止層（翻訳する））", self.sec)
        self.assertIn("自分: D 下流・ACL 腐敗防止層", self.sec)


class ContextMapTest(unittest.TestCase):
    def setUp(self):
        html = build_html(map_model())
        m = re.search(r'<svg class="context-map".*?</svg>', html, re.S)
        self.svg = m.group(0)
        self.html = html

    def test_bidirectional_declaration_is_one_edge(self):
        cards = eb.bc_cards_from_dml(map_model())
        edges = eb.context_map_edges(cards)
        pairs = [(e["up"], e["dn"]) for e in edges]
        self.assertEqual(len(pairs), len(set(pairs)))
        self.assertEqual(pairs.count(("edi-gateway", "order-entry")), 1)
        pe = next(e for e in edges if e["up"] == "partner-edi")
        self.assertEqual(pe["rels"], ["Published-Language", "ACL"])
        self.assertEqual(pe["sides"], {"up", "dn"})
        self.assertEqual(self.svg.count('class="cm-edge"'), len(edges))

    def test_rel_labels_and_roles(self):
        self.assertIn("ACL 腐敗防止層", self.svg)
        self.assertIn("CF 順応者", self.svg)
        self.assertIn("C/S 顧客と供給者", self.svg)
        self.assertIn("U・PL", self.svg)
        self.assertNotIn(">downstream<", self.svg)

    def test_external_boxes_are_dashed_and_labelled(self):
        self.assertEqual(self.svg.count('class="cm-box is-external"'), 2)
        self.assertIn(">外部<", self.svg)
        self.assertIn(">取引先EDI<", self.svg)  # label_ja

    def test_separate_ways_has_no_arrow(self):
        sw = [p for p in re.findall(r'<path class="cm-edge"[^>]*>', self.svg) if "stroke-dasharray" in p]
        self.assertEqual(len(sw), 1)
        self.assertNotIn("marker-end", sw[0])

    def test_not_a_single_column(self):
        xs = {float(x) for x in re.findall(r'<g class="cm-box[^"]*"><rect x="([\d.]+)"', self.svg)}
        ys = [float(y) for y in re.findall(r'<g class="cm-box[^"]*"><rect x="[\d.]+" y="([\d.]+)"', self.svg)]
        self.assertGreater(len(xs), 1)
        self.assertLess(len(set(ys)), len(ys))  # 同じ層に複数の BC が並ぶ

    def test_relation_table(self):
        self.assertIn('class="attr-table cm-rel-table"', self.html)
        self.assertIn("Separate-Ways（別々の道（連携しない））", self.html)


# ---------------------------------------------------------------------------
# T4: 代替の流れの描き方
# ---------------------------------------------------------------------------

def order_model() -> dict:
    """S3-T20 の再現用（在庫不足の分岐に terminal: happy を書くとハッピーパスが途中で終わる）。"""
    return {
        "contexts": [{"name": "order", "lang": {"evts": {
            "OrderPlaced": "受注した", "StockReserved": "引当した", "StockShort": "在庫が足りない",
            "Shipped": "出荷した", "Partial": "一部出荷", "Billed": "請求した"}}}],
        "narratives": [
            {"id": "happy", "kind": "happy", "entry": "受注する", "prose": "p"},
            {"id": "alt-short", "kind": "alt", "entry": "引き当てる", "prose": "p"},
            {"id": "alt-partial", "kind": "alt", "entry": "出荷する", "prose": "p",
             "via": {"出荷する": "Partial"}},
        ],
        "scenarios": [
            {"name": "受注する", "ctx": "order", "actor": "Clerk", "cmd": "PlaceOrder", "evt": "OrderPlaced",
             "next": "引き当てる"},
            {"name": "引き当てる", "ctx": "order", "actor": "Clerk", "cmd": "Reserve",
             "brs": [{"cond": "足りる", "evt": "StockReserved", "next": "出荷する"},
                     {"cond": "足りない", "evt": "StockShort"}]},
            {"name": "出荷する", "ctx": "order", "actor": "Clerk", "cmd": "Ship",
             "brs": [{"cond": "全数", "evt": "Shipped", "next": "請求する"},
                     {"cond": "一部", "evt": "Partial"}]},
            {"name": "請求する", "ctx": "order", "actor": "Clerk", "cmd": "Bill", "evt": "Billed"},
        ],
    }


class ViaAndTerminalTest(unittest.TestCase):
    def test_via_selects_branch(self):
        flows = {f.title: f for f in flows_of(order_model())}
        self.assertEqual(event_labels(flows["alt-partial"]), ["一部出荷"])
        self.assertEqual(flows["alt-partial"].warnings, [])

    def test_alt_without_via_following_happy_branch_is_noted(self):
        flows = {f.title: f for f in flows_of(order_model())}
        alt = flows["alt-short"]
        self.assertEqual(event_labels(alt)[0], "引当した")
        self.assertTrue(any("via 未指定" in w for w in alt.warnings), alt.warnings)
        self.assertEqual(flows["happy"].warnings, [])

    def test_via_on_middle_scenario_and_miss(self):
        m = order_model()
        m["narratives"][1]["via"] = {"引き当てる": "StockShort"}
        m["narratives"][0]["via"] = {"出荷する": "NoSuchEvent"}
        flows = {f.title: f for f in flows_of(m)}
        self.assertEqual(event_labels(flows["alt-short"]), ["在庫が足りない"])
        self.assertTrue(any("一致する分岐がありません" in w for w in flows["happy"].warnings))

    def test_terminal_happy_truncation_is_warned(self):
        # S3-T20: 在庫不足の分岐に terminal: happy → ハッピーパスが 2 手目で終わる
        m = order_model()
        m["scenarios"][1]["brs"][1]["terminal"] = "happy"
        flows = {f.title: f for f in flows_of(m)}
        happy = flows["happy"]
        self.assertEqual(event_labels(happy), ["受注した", "在庫が足りない"])
        self.assertTrue(any("ハッピーパスの本線" in w and "terminal: happy" in w for w in happy.warnings),
                        happy.warnings)
        html = build_html(m)
        self.assertIn('class="flow-warning"', html)
        self.assertIn("ハッピーパスの id は書かない", html)

    def test_terminal_on_last_step_is_not_warned(self):
        m = order_model()
        m["scenarios"][3] = {"name": "請求する", "ctx": "order", "actor": "Clerk", "cmd": "Bill",
                             "brs": [{"cond": "ok", "evt": "Billed", "terminal": "happy"}]}
        happy = {f.title: f for f in flows_of(m)}["happy"]
        self.assertEqual(happy.warnings, [])


class PolicyDrawingTest(unittest.TestCase):
    def test_exclusive_policies_become_gateway(self):
        flow = {f.title: f for f in flows_of(claim_model())}["督促"]
        notes = [n for lane in flow.lanes for n in lane.notes]
        gws = [n for n in notes if n.kind == "gateway"]
        self.assertEqual(len(gws), 1)
        self.assertIn("✓ 期限切れなら督促する", gws[0].label)
        self.assertIn("・3 回目なら保留", gws[0].label)
        # 排他のもう一方は直列に描かない
        self.assertNotIn("保留になった", event_labels(flow))

    def test_via_can_pick_exclusive_policy(self):
        m = claim_model()
        m["narratives"][1]["via"] = {"HoldOnThirdOverdue": "ClaimHeld"}
        flow = {f.title: f for f in flows_of(m)}["督促"]
        self.assertIn("保留になった", event_labels(flow))
        self.assertNotIn("督促した", event_labels(flow))

    def test_scenario_duplicating_policy_is_drawn_once(self):
        # 「システムが督促する」は POLICY RemindOnOverdue と同じ CMD・EVT → 二重に描かない
        flow = {f.title: f for f in flows_of(claim_model())}["督促"]
        self.assertEqual(event_labels(flow).count("督促した"), 1)

    def test_loop_is_marked(self):
        flow = {f.title: f for f in flows_of(claim_model())}["督促"]
        texts = [b[1] for lane in flow.lanes for n in lane.notes for b in n.badges]
        self.assertTrue(any(t.startswith("↩ 「システムが期限切れを検知する」に戻る") for t in texts), texts)

    def test_trgs_any_is_or_merge_not_sigma(self):
        m = {
            "narratives": [{"id": "happy", "kind": "happy", "entry": "A", "prose": "p"}],
            "scenarios": [{"name": "A", "ctx": "x", "actor": "U", "cmd": "DoA", "evt": "EvA"}],
            "policies": [
                {"name": "OnAny", "ctx": "y", "trgs": {"evts": ["EvA", "EvB"], "mode": "any"},
                 "cmd": "C1", "evt": "E1"},
                {"name": "OnAll", "ctx": "z", "trgs": {"evts": ["E1", "EvC"], "mode": "all"},
                 "cmd": "C2", "evt": "E2"},
            ],
        }
        html = eb.render_flows(flows_of(m))
        self.assertIn("sync-bar or-merge", html)
        self.assertIn("OR どれか", html)
        self.assertIn("Σ N", html)  # mode: all は従来どおり Σ

    def test_from_array_and_qualified_state_label(self):
        m = claim_model()
        m["contexts"][0]["lang"]["states"]["Claim.HELD"] = "請求の保留"
        html = build_html(m)
        sec7 = section(html, "7.")
        self.assertIn("WAITING --> HELD", sec7)
        self.assertIn("REMINDED_TWICE --> HELD", sec7)
        self.assertIn('state "請求の保留" as HELD', sec7)
        self.assertIn("書類待ち", sec7)

    def test_initial_state(self):
        m = claim_model()
        m["aggregates"][0]["initial"] = "WAITING"
        sec7 = section(build_html(m), "7.")
        self.assertIn("[*] --> WAITING", sec7)
        self.assertIn("初期状態:", sec7)


class PolicyHandoffMatchesViewTest(unittest.TestCase):
    """POLICY の cmd を実行するシナリオがあれば、そのシナリオへ引き継いで EVT を 1 回だけ描く
    （flow-causality view と同じ規則）。"""

    def model(self) -> dict:
        return {
            "narratives": [{"id": "happy", "kind": "happy", "entry": "承認する", "prose": "p"}],
            "scenarios": [
                {"name": "承認する", "ctx": "pay", "actor": "Clerk", "cmd": "Approve", "evt": "Approved"},
                {"name": "システムが振り込む", "ctx": "pay", "actor": "System", "cmd": "Pay", "evt": "Paid",
                 "next": "通知する"},
                {"name": "通知する", "ctx": "pay", "actor": "Clerk", "cmd": "Notify", "evt": "Notified"},
            ],
            "policies": [{"name": "PayOnApproved", "ctx": "pay", "trg": "Approved", "cmd": "Pay", "evt": "Paid"},
                         {"name": "CloseOnPaid", "ctx": "pay", "trg": "Paid", "cmd": "Close", "evt": "Closed"}],
        }

    def test_handoff_and_single_evt(self):
        flow = flows_of(self.model())[0]
        evts = [n.label for lane in flow.lanes for n in lane.notes if n.kind == "event"]
        self.assertEqual(evts, ["Approved", "Paid", "Closed", "Notified"])
        kinds = [n.kind for lane in flow.lanes for n in lane.notes]
        i = kinds.index("policy")
        self.assertEqual(kinds[i:i + 3], ["policy", "command", "event"])  # POLICY → 命令 → EVT

    def test_same_order_as_flow_causality_view(self):
        from dml_filters.views import flow_causality
        view = flow_causality(self.model())["flows"][0]["steps"]
        view_evts = [st.get("evt") for st in view if st.get("evt")]
        flow = flows_of(self.model())[0]
        self.assertEqual([n.label for lane in flow.lanes for n in lane.notes if n.kind == "event"], view_evts)


class UnfollowedHandoffTest(unittest.TestCase):
    """M1: POLICY の cmd を実行するシナリオがあっても、フローが next で別のシナリオへ進むときは
    POLICY の結果（evt）を POLICY の付箋の後ろに描く（売上計上が消え、前提が次の付箋に付いていた）。"""

    def model(self) -> dict:
        return {
            "narratives": [{"id": "happy", "kind": "happy", "entry": "出荷する", "prose": "p"}],
            "scenarios": [
                {"name": "出荷する", "ctx": "lg", "actor": "Clerk", "cmd": "Ship", "evt": "Shipped",
                 "next": "分納を手配する"},
                {"name": "システムが売上を計上する", "ctx": "bill", "actor": "System", "cmd": "Recognize",
                 "evt": "Recognized"},
                {"name": "分納を手配する", "ctx": "oe", "actor": "Clerk", "cmd": "Backorder", "evt": "Backordered"},
            ],
            "policies": [{"name": "RecognizeOnShipped", "ctx": "bill", "trg": "Shipped", "cmd": "Recognize",
                          "evt": "Recognized", "requires": [{"agg": "Period", "in": ["OPEN"]}]}],
        }

    def test_policy_result_drawn_when_handoff_not_followed(self):
        flow = flows_of(self.model())[0]
        evts = [n.label for lane in flow.lanes for n in lane.notes if n.kind == "event"]
        self.assertEqual(evts, ["Shipped", "Recognized", "Backordered"])
        pol_lane = next(l for l in flow.lanes if any(n.kind == "policy" for n in l.notes))
        self.assertEqual([n.kind for n in pol_lane.notes], ["policy", "event"])
        self.assertTrue(any(b[0] == "req" for b in pol_lane.notes[0].badges))


class BuildVariantsTest(unittest.TestCase):
    def test_writes_page_and_artifact(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "s.dml.yaml"
            src.write_text(yaml.safe_dump(claim_model(), allow_unicode=True), encoding="utf-8")
            paths = eb.build_variants(src, Path(d) / "out")
            self.assertEqual([p.name for p in paths], ["s.html", "s-artifact.html"])
            page = paths[0].read_text(encoding="utf-8")
            art = paths[1].read_text(encoding="utf-8")
            self.assertTrue(page.startswith("<!DOCTYPE html>"))
            self.assertNotIn("<!DOCTYPE html>", art)
            self.assertIn("⏱ 案内から30日", art)
            # 既存の build() は片方だけを書く
            only = eb.build(src, Path(d) / "out2", artifact=True)
            self.assertEqual(sorted(p.name for p in (Path(d) / "out2").iterdir()), ["s-artifact.html"])
            self.assertEqual(only.name, "s-artifact.html")


if __name__ == "__main__":
    unittest.main()
