#!/usr/bin/env python3
"""EventStorming DML → HTML ビルダー（YAML-only）

`.dml.yaml`（DML）を **唯一の入力** とし、HTML 全セクションを DML だけから生成する。
v5 で `.md` 入力サポートを廃止し、v8 でハッピーパス散文 `story` を `narratives[kind:happy]` に統合：
散文（narratives）/ 次のアクション（actions）/ オープンクエスチョン（questions）/
BC 散文（contexts[].description）/ リードモデル（queries）も DML 内に保持される。glossary_index（語彙の英→日変換）は DML `contexts[].lang` を
全 BC 走査して機械的に生成する。

使い方:
    python3 scripts/eventstorming_build.py <yaml_path>            # 個別ビルド
    python3 scripts/eventstorming_build.py --all                  # 全件ビルド（*.dml.yaml）
    python3 scripts/eventstorming_build.py --watch [<dir>]        # 監視モード
    python3 scripts/eventstorming_build.py <yaml_path> --artifact # Artifact 互換 HTML
    python3 scripts/eventstorming_build.py <yaml_path> --artifact --copy
                                                                  # pbcopy でクリップボードへ
"""

from __future__ import annotations

import argparse
import html
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

from dml_filters.checks import language_coverage
from dml_filters.flow_walk import index_policies_by_trg, narrative_via, pick_active_branch, via_rejection
from dml_filters.shared import external_contexts, from_states, policies_exclusive, to_list

try:
    # DML を構造化して読むためのオプション依存（validate_dml.py と同じ依存）。
    # 不在時は §3/§9/§7 は描画スキップ（§11 の生 DML 表示にフォールバック）。
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]

# このスクリプトは .claude/skills/eventstorming-facilitator/scripts/ に配置されている想定
# SCRIPT_DIR = scripts/ なので SCRIPT_DIR.parents:
#   [0]=eventstorming-facilitator, [1]=skills, [2]=.claude, [3]=プロジェクトルート
SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
PROJECT_ROOT = SCRIPT_DIR.parents[3]
DEFAULT_INPUT_DIR = PROJECT_ROOT / "docs" / "eventstorming"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "dist" / "eventstorming"
TEMPLATE_PATH = SKILL_ROOT / "templates" / "event-flow.html"

KIND_LABEL = {
    "actor": "Actor",
    "command": "Command",
    "event": "Event",
    "policy": "Policy",
    "readmodel": "Read Model",
    "gateway": "分岐 X",
    "rejected": "断られる",
}
# アクター名が `System` のシナリオでは actor 付箋を省略して図のノイズを減らす
# （ポリシー駆動の連鎖は前段のポリシー付箋で文脈が伝わるため）。
SKIP_SYSTEM_ACTOR = True
LANE_COLOR_CLASSES = [
    "bc-default-1",
    "bc-default-2",
    "bc-default-3",
    "bc-default-4",
    "bc-default-5",
]


# ============================================================
# データクラス
# ============================================================


@dataclass
class Note:
    kind: str  # actor/command/event/policy/readmodel
    label: str
    is_async: bool = False
    is_fanout: bool = False  # *> 後段。スタック描画 + ×N バッジ
    is_pivotal: bool = False  # scenarios[].pivotal 由来。節目イベントの強調描画
    untranslated: bool = False  # contexts[].lang に日本語ラベルが無く、英語の識別子のまま出ている
    # 付箋の下に並べる小さな印（期限 ⏱・前提・取り消し・繰り返し など）。
    # 要素は (種類, 表示文字列, title 属性)。種類は CSS クラス `nb-<種類>` になる。
    badges: list = field(default_factory=list)
    # POLICY の付箋で、結果の EVT も引き継ぎ先のシナリオも無い（通知だけ・副作用だけ）。
    # EVT のみビューで、印を次の無関係な EVT ではなく、きっかけの EVT に付けるために使う
    no_result: bool = False


@dataclass
class Lane:
    bc_name: str
    description: str
    notes: list[Note] = field(default_factory=list)
    joins_into_next: bool = False  # 行末 &>>。次レーンへ Join 遷移（BPMN シンクバー描画）
    join_mode: str = "all"  # joins_into_next の種類。all=Σ（全部そろったら）／any=OR（どれか 1 つで）


@dataclass
class Flow:
    title: str
    lanes: list[Lane] = field(default_factory=list)
    kind: str = ""  # narratives[].kind（happy / alt）
    warnings: list[str] = field(default_factory=list)  # 図の上に小さく出す注意（via 未指定・terminal の誤用など）


@dataclass
class DMLDocument:
    """`.dml.yaml` を構造化した HTML ビルダー入力。

    各フィールドはレンダラがそのまま消費するため、`load_dml_document` で
    YAML 由来の構造を取り回しやすい形に正規化する。
    """
    session: dict = field(default_factory=dict)
    narratives: list[dict] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    qrys: list[dict] = field(default_factory=list)
    dml_text: str = ""              # 元 YAML 全文（§11 表示用）
    dml_errors: list[str] = field(default_factory=list)
    # dist/verify/<session>.check.json（モデル検査の結果要約）。読めなければ None（＝未検査）。
    check_result: dict | None = None
    check_path: str = ""            # 表示用（探した／読んだファイルのパス）
    check_error: str = ""           # ファイルはあるが読めなかったときの理由
    model: dict | None = None       # yaml.safe_load 結果（contexts/aggregates/scenarios/policies/narratives/decisions の参照元）


def load_dml_document(yaml_text: str) -> DMLDocument:
    """YAML 全文を DMLDocument に正規化する。

    解析失敗・PyYAML 不在は空ドキュメントを返す（呼び出し側でフォールバック）。
    """
    doc = DMLDocument(dml_text=yaml_text)
    if yaml is None or not yaml_text.strip():
        return doc
    try:
        loaded = yaml.safe_load(yaml_text)
    except yaml.YAMLError as e:  # type: ignore[attr-defined]
        print(f"⚠ DML YAML 解析失敗: {e}", file=sys.stderr)
        return doc
    if not isinstance(loaded, dict):
        return doc

    doc.model = loaded
    doc.session = loaded.get("session") or {}
    doc.narratives = [n for n in (loaded.get("narratives") or []) if isinstance(n, dict)]
    doc.actions = [a for a in (loaded.get("actions") or []) if isinstance(a, dict)]
    doc.questions = [q for q in (loaded.get("questions") or []) if isinstance(q, dict)]
    doc.qrys = [q for q in (loaded.get("queries") or []) if isinstance(q, dict)]
    return doc


def _format_dml_deps(deps: list) -> tuple[str, list[str]]:
    """DML `contexts[].up` / `dn` のリストを表示用文字列と slug リストに変換する。"""
    if not deps:
        return "(none)", []
    parts: list[str] = []
    slugs: list[str] = []
    for d in deps:
        if not isinstance(d, dict):
            continue
        ctx_name = str(d.get("ctx", "?"))
        rel = str(d.get("rel", ""))
        note = str(d.get("note", ""))
        s = ctx_name
        if rel:
            s += f" ({rel})"
        if note:
            s += f" — {note}"
        parts.append(s)
        slugs.append(ctx_name)
    if not parts:
        return "(none)", []
    return " · ".join(parts), slugs


# ============================================================
# DML 駆動の生成（フロー / 集約 / 意思決定ログ）
# ============================================================
#
# `.dml.yaml` を yaml.safe_load した dict（MDSections.dml_model）から、
# HTML §3（イベントフロー）・§9（集約カード）・§7（意思決定ログ）を組み立てる。
# 旧来の手書き event-flow-svg DSL や `.md` §5 (旧)= §9 (新) Zod ブロックは廃止。
#
# 共有公開関数:
#   - build_glossary_index_from_dml(model) → {EN識別子: 日本語ラベル}（DML contexts[].lang 走査）
#   - localize(identifier, glossary_idx)   → 日本語ラベル or 英語フォールバック
#   - build_flows_from_dml(model, gloss)  → list[Flow]（render_flow 再利用）
#   - aggregates_from_dml(model)          → 集約情報（下流スキル to-issues も利用）
#
# 描画関数:
#   - render_agg_cards_from_dml(...)      → HTML §7 集約カード
#   - render_decisions(...)               → HTML 意思決定ログ


# `contexts[].lang` のカテゴリ別キーと表示名の対応
LANG_CATEGORIES: list[tuple[str, str]] = [
    ("aggs", "集約"),
    ("vos", "値オブジェクト"),
    ("actors", "アクター"),
    ("cmds", "コマンド"),
    ("evts", "イベント"),
    ("pols", "ポリシー"),
    ("qrys", "リードモデル"),
    ("states", "状態"),
]


def build_glossary_index_from_dml(model: dict | None) -> dict[str, str]:
    """DML model 全体を走査して `{英語識別子: 日本語ラベル}` を機械的に生成する。

    `contexts[].lang` はカテゴリ別 dict-of-dicts 構造:
      lang:
        aggs:   { EnId: jp, ... }
        actors: { EnId: jp, ... }
        cmds:   { EnId: jp, ... }
        evts:   { EnId: jp, ... }
        pols:   { EnId: jp, ... }
        qrys:   { EnId: jp, ... }
        vos:    { EnId: jp, ... }

    全 BC・全カテゴリを横断して `{en: jp}` の平坦 dict に畳み込む。同一識別子が
    複数 BC に登場した場合は最初の登録を優先（後勝ちだとフロー描画ラベルが BC 順序
    依存になり不安定）。HTML §4 用語集セクションは廃止済みで、本 index は
    フロー図ラベル・§6 意思決定ログの affects 表示で英語識別子を日本語に置換する
    用途にのみ使う。
    """
    index: dict[str, str] = {}
    if not model:
        return index
    contexts = model.get("contexts") or []
    for ctx in contexts:
        if not isinstance(ctx, dict):
            continue
        lang = ctx.get("lang") or {}
        if not isinstance(lang, dict):
            continue
        for cat_key, _label in LANG_CATEGORIES:
            cat_dict = lang.get(cat_key) or {}
            if not isinstance(cat_dict, dict):
                continue
            for term, definition in cat_dict.items():
                key = str(term).strip()
                value = str(definition).strip()
                if not key or not value:
                    continue
                index.setdefault(key, value)
    return index


def localize(identifier: str, glossary_index: dict[str, str]) -> str:
    """英語識別子（PascalCase 等）を用語集経由で日本語化。無ければ英語のまま。"""
    if not identifier:
        return ""
    return glossary_index.get(identifier, identifier)


def _note(kind: str, identifier: str, glossary_index: dict[str, str], **kw) -> "Note":
    """識別子から付箋を作る。日本語ラベルが無ければ英語のまま出し、`untranslated` を立てる。"""
    return Note(
        kind=kind,
        label=localize(identifier, glossary_index),
        untranslated=bool(identifier) and identifier not in glossary_index,
        **kw,
    )


def _collect_pivotal_evts(model: dict) -> set[str]:
    """scenarios[].pivotal: true の scenario が発火する EVT 名（evt / brs[].evt）を集める。

    policy 経由で同名 EVT が描画されるケース（pol.evt が pivotal scenario の evt と一致）
    でも強調が落ちないよう、Note 生成は「pivotal scenario への所属」ではなく
    「EVT 名がこの集合に含まれるか」で判定する。
    """
    evts: set[str] = set()
    for sc in model.get("scenarios") or []:
        if not isinstance(sc, dict) or not sc.get("pivotal"):
            continue
        if sc.get("evt"):
            evts.add(sc["evt"])
        for br in sc.get("brs") or []:
            if isinstance(br, dict) and br.get("evt"):
                evts.add(br["evt"])
    return evts


# ------------------------------------------------------------
# v10: 期限（⏱）・前提（requires）・AI の印 の共通ヘルパー
# ------------------------------------------------------------

DECIDED_BY_AI = ("ai-default", "ai-persona", "ai-assumed")
TRGS_ANY_MODES = ("any", "or", "exclusive", "inclusive")  # OR 合流として描く trgs.mode


def state_label(agg: str | None, state: str, glossary_index: dict[str, str]) -> str:
    """状態名の日本語ラベル。`lang.states` の `Agg.STATE` キーを優先し、無ければ `STATE`。

    同じ BC の 2 集約が同名の状態を持つとき（S3-#13）、`Slot.OPEN: 空き` と
    `Visit.OPEN: 受付中` のように書き分けられる。どちらも無ければ状態名をそのまま返す。
    """
    state = str(state)
    if agg:
        qualified = glossary_index.get(f"{agg}.{state}")
        if qualified:
            return qualified
    if state == "NONE" and state not in glossary_index:
        return "まだ無い"  # transitions[].from の「生成前」の擬似状態（S1: 「来院が NONE のとき」）
    return glossary_index.get(state, state)


def as_state_list(value) -> list[str]:
    """`brs[].to` / `transitions[].to` の単一 or 配列を配列に揃える（shared.to_list と同じ規約）。
    `transitions[].from` は `shared.from_states(tr)` を使う。"""
    return [str(v).strip() for v in to_list(value) if str(v).strip()]


def instances_of(model: dict | None) -> dict[str, int]:
    """`aggregates[].instances`（モデル検査で同時に扱う件数。既定 1）の索引。"""
    out: dict[str, int] = {}
    for a in (model or {}).get("aggregates") or []:
        if isinstance(a, dict) and a.get("name"):
            k = a.get("instances", 1)
            out[str(a["name"])] = k if isinstance(k, int) and not isinstance(k, bool) and k >= 1 else 1
    return out


def requires_text(reqs, glossary_index: dict[str, str], *, max_states: int = 0,
                  instances: dict[str, int] | None = None) -> str:
    """`requires[]`（{agg, in:[状態], every?, none?}）を「請求が 完了／支払済 のとき」の形の文にする。

    複数の条件は「、かつ」でつなぐ。空なら空文字。max_states > 0 なら、状態を先頭の
    その数だけ出して「ほか N」と縮める（フロー図の付箋用）。instances（集約 → 件数）を渡すと、
    多重の集約（2 件以上）の既定の条件を「いずれかの…が」、every を「すべての…が」、none を「どの…も … でない」
    と読む。1 件の集約では every は既定と同じ、none は「… でない」。instances が無いときは
    every / none だけ「すべての」「どの…も」を付ける。"""
    parts: list[str] = []
    for r in reqs or []:
        if not isinstance(r, dict):
            continue
        agg = str(r.get("agg") or "")
        states = r.get("in") or []
        if isinstance(states, str):
            states = [states]
        agg_ja = localize(agg, glossary_index) or agg
        shown = list(states)
        rest = 0
        if max_states and len(shown) > max_states + 1:
            rest = len(shown) - max_states
            shown = shown[:max_states]
        st = "／".join(state_label(agg, s, glossary_index) for s in shown)
        if rest:
            st += f" ほか {rest}"
        many = instances is None or instances.get(agg, 1) > 1
        if r.get("none") is True:
            parts.append(f"どの{agg_ja}も {st} でないとき" if many else f"{agg_ja}が {st} でないとき")
        elif r.get("every") is True and many:
            parts.append(f"すべての{agg_ja}が {st} のとき")
        elif instances is not None and instances.get(agg, 1) > 1:
            parts.append(f"いずれかの{agg_ja}が {st} のとき")
        else:
            parts.append(f"{agg_ja}が {st} のとき")
    return "、かつ ".join(parts)


def requires_badges(reqs, glossary_index: dict[str, str],
                    instances: dict[str, int] | None = None) -> list[tuple[str, str, str]]:
    """フロー図の付箋用の「前提: …」の印（状態が多いときは縮め、全文は title に入れる）。"""
    full = requires_text(reqs, glossary_index, instances=instances)
    if not full:
        return []
    short = requires_text(reqs, glossary_index, max_states=2, instances=instances)
    return [("req", f"前提: {short}",
             f"requires: {full}。この前提を満たさないときは実行されない（モデル検査は拒否として扱う）")]


def assumed_suffix(decided_by) -> str:
    """値が AI の仮置き（decided_by: ai-assumed）なら「仮置き（要確認）」を添える。"""
    return "・仮置き（要確認）" if decided_by == "ai-assumed" else ""


def policy_time_badges(pol: dict, glossary_index: dict[str, str]) -> list[tuple[str, str, str]]:
    """POLICY の `within` / `timer`（after・cancel_on・repeat）を ⏱ などの印にする。"""
    badges: list[tuple[str, str, str]] = []
    timer = pol.get("timer") if isinstance(pol.get("timer"), dict) else None
    if timer and timer.get("after"):
        cls = "timer assumed" if timer.get("decided_by") == "ai-assumed" else "timer"
        cal = f"（{timer['calendar']}で数える）" if timer.get("calendar") else ""
        badges.append((cls, f"⏱ {timer['after']}{cal} 待って起動{assumed_suffix(timer.get('decided_by'))}",
                       "timer.after: きっかけの後、この時間だけ待ってから起動する"
                       + ("。timer.calendar: 日数を数える暦" if cal else "")))
    if pol.get("within"):
        cls = "timer assumed" if pol.get("decided_by") == "ai-assumed" else "timer"
        badges.append((cls, f"⏱ 遅くとも {pol['within']}{assumed_suffix(pol.get('decided_by'))}",
                       "within: 遅れても、この範囲までに動く（最大の遅れ）"))
    if timer:
        cancel = [localize(str(e), glossary_index) for e in (timer.get("cancel_on") or []) if e]
        if cancel:
            badges.append(("cancel", f"✕ {'・'.join(cancel)} が起きたら取り消し",
                           "timer.cancel_on: 待っている間にこれが起きたら起動しない"))
        if timer.get("repeat"):
            badges.append(("repeat", "🔁 繰り返す",
                           "timer.repeat: 起動した後も同じ条件で繰り返す（止める条件は cancel_on / requires）"))
    return badges


def branch_badges(br: dict, glossary_index: dict[str, str],
                  instances: dict[str, int] | None = None) -> list[tuple[str, str, str]]:
    """`brs[]` の `after`（⏱）と `requires`（前提）を印にする。"""
    badges: list[tuple[str, str, str]] = []
    if br.get("after"):
        cls = "timer assumed" if br.get("decided_by") == "ai-assumed" else "timer"
        badges.append((cls, f"⏱ {br['after']}{assumed_suffix(br.get('decided_by'))}",
                       "brs[].after: この分岐は時間が過ぎたときに起きる"))
    badges.extend(requires_badges(br.get("requires"), glossary_index, instances))
    return badges


def decided_by_badge(by, *, what: str = "") -> str:
    """decided_by が ai-* の要素に付ける印（HTML 片）。user / 未指定なら空文字。

    ai-persona / ai-default は「AI が決めた（要確認）」、ai-assumed は「仮置き（要確認）」。
    """
    if by not in DECIDED_BY_AI:
        return ""
    if by == "ai-assumed":
        return ('<span class="ai-mark is-assumed" title="AI が仮に置いた値です。本人の確認が必要です">'
                "仮置き（要確認）</span>")
    title = {
        "ai-persona": "自動実行で AI が顧客像に沿って決めました。本人の確認が必要です",
        "ai-default": "「おまかせ」で AI が決めました。本人の確認が必要です",
    }[by]
    cls = "ai-mark is-default" if by == "ai-default" else "ai-mark"
    return f'<span class="{cls}" title="{esc(title + (f"（{what}）" if what else ""))}">AI が決めた（要確認）</span>'


def badges_html(badges) -> str:
    """付箋・カード共通の印の並び。"""
    if not badges:
        return ""
    items = "".join(
        f'<span class="nb nb-{" nb-".join(cls.split())}" title="{esc(title)}">{esc(text)}</span>'
        for cls, text, title in badges
    )
    return f'<span class="note-badges">{items}</span>'


def group_exclusive_policies(pols: list[dict]) -> list[list[dict]]:
    """同じきっかけの POLICY を「排他なものどうし」のグループに分ける（出現順を保つ）。

    グループ内の POLICY は互いに requires が排他（どれか 1 つしか起動しない＝分岐 X）。
    排他でない POLICY はそれぞれ 1 件のグループになる（従来どおり順に描く）。"""
    groups: list[list[dict]] = []
    for p in pols:
        for g in groups:
            if all(policies_exclusive(p, q) for q in g):
                g.append(p)
                break
        else:
            groups.append([p])
    return groups


def _scenario_steps_to_notes(
    sc: dict,
    gloss: dict[str, str],
    active_br: dict | None = None,
    pivotal_evts: set[str] | None = None,
    instances: dict[str, int] | None = None,
) -> list[Note]:
    """1 つの SCENARIO ステップを Note リストに展開する。

    順序: actor → qry[] → cmd → (active_br.evt | scenario.evt | brs[].evt 全列挙)。
    actor=System は省略可（クラッタ抑制）。

    `active_br` が指定された時はその evt のみを採用（フロー別描画）。
    指定なし時は従来動作: scenario.evt があればそれを採用、無ければ brs[] 全列挙
    （brMode=concurrent では 2 件目以降を fanout 化）。
    `pivotal_evts` に含まれる EVT の付箋は is_pivotal=True で強調描画される。
    """
    pivotal_evts = pivotal_evts or set()

    def _evt_note(ev: str) -> Note:
        return _note("event", ev, gloss, is_pivotal=ev in pivotal_evts)

    notes: list[Note] = []
    actor = sc.get("actor") or ""
    if actor and not (SKIP_SYSTEM_ACTOR and actor == "System"):
        notes.append(_note("actor", actor, gloss))
    for q in sc.get("qry") or []:
        notes.append(_note("readmodel", q, gloss))
    cmd = sc.get("cmd")
    if cmd:
        cmd_note = _note("command", cmd, gloss)
        # v10: シナリオの前提（requires）はコマンドの付箋に「前提: …」で添える
        cmd_note.badges.extend(requires_badges(sc.get("requires"), gloss, instances))
        notes.append(cmd_note)
    if active_br is not None:
        # フロー別描画: アクティブな brs.evt のみ
        ev = active_br.get("evt")
        if ev:
            n = _evt_note(ev)
            n.badges.extend(branch_badges(active_br, gloss, instances))
            notes.append(n)
    elif sc.get("evt"):
        notes.append(_evt_note(sc["evt"]))
    elif sc.get("brs"):
        mode = sc.get("brMode", "exclusive")
        for i, br in enumerate(sc["brs"]):
            if not isinstance(br, dict):
                continue
            ev = br.get("evt")
            if not ev:
                continue
            n = _evt_note(ev)
            n.badges.extend(branch_badges(br, gloss, instances))
            if mode == "concurrent" and i > 0:
                n.is_fanout = True
            notes.append(n)
    return notes


def _policy_steps_to_notes(
    pol: dict, gloss: dict[str, str], pivotal_evts: set[str] | None = None,
    instances: dict[str, int] | None = None,
) -> list[Note]:
    """1 つの POLICY ステップを Note リストに展開する。

    順序: policy → qry? → evt?。`pol.cmd` は後続シナリオの cmd と重複するため
    意図的に**出力しない**（フロー DSL の伝統的な見せ方 `$Policy > !cmd > [evt]` で
    cmd 付箋は 1 枚のみ、というのと整合）。
    側壁: 副作用専用 POLICY が cmd を持つ稀少ケースでは cmd 付箋が省略されるが、
    pol.evt が立つことで結果は可視化される（cmd の同定は §11 生 DML を参照）。
    bulk: true の場合 evt 付箋を fanout 化（×N スタック）。
    trgs（join）の表示は呼び出し側で前レーン `joins_into_next=True` として処理する。
    """
    pivotal_evts = pivotal_evts or set()
    notes: list[Note] = []
    bulk = bool(pol.get("bulk"))
    pol_name = pol.get("name", "")
    pol_note = _note("policy", pol_name, gloss)
    # v10: 期限（within / timer）と前提（requires）を POLICY の付箋に添える
    pol_note.badges.extend(policy_time_badges(pol, gloss))
    pol_note.badges.extend(requires_badges(pol.get("requires"), gloss, instances))
    notes.append(pol_note)
    qry = pol.get("qry")
    if qry:
        notes.append(_note("readmodel", qry, gloss))
    if pol.get("evt"):
        ev = pol["evt"]
        n = _note("event", ev, gloss, is_pivotal=ev in pivotal_evts)
        if bulk:
            n.is_fanout = True
        notes.append(n)
    return notes


def _mark_prev_async(flow: Flow, *, join: bool = False, join_mode: str = "all") -> None:
    """直前 Lane の末尾 Note を非同期境界にする（新レーン追加の前段共通処理）。

    join=True かつ直前 Lane が存在すれば joins_into_next（BPMN シンクバー）も立てる。
    join_mode="any" は OR 合流（trgs.mode: any / or。どれか 1 つで起動）として描く。
    """
    if flow.lanes and flow.lanes[-1].notes:
        flow.lanes[-1].notes[-1].is_async = True
        if join:
            flow.lanes[-1].joins_into_next = True
            flow.lanes[-1].join_mode = join_mode


def _append_lane(flow: Flow, bc_name: str, notes: list) -> None:
    """notes を持つ新規 Lane を flow に追加する。"""
    lane = Lane(bc_name=bc_name, description="")
    lane.notes = list(notes)
    flow.lanes.append(lane)


def _choose_branch(sc: dict, flow_id: str, via: dict) -> tuple[dict | None, str]:
    """フロー上でたどる分岐と、その決め方を返す。

    分岐の選び方は view（flow-causality）と同じ `flow_walk.pick_active_branch(sc, flow_id, via)`
    （via > terminal == flow_id > terminal 無し > 先頭）。2 つ目の返り値は決め方:
      "via" / "via-miss"（via に指定があるが一致する分岐が無い）/ "terminal" / "default" / "none"
    """
    brs = [b for b in (sc.get("brs") or []) if isinstance(b, dict)]
    if not brs:
        return None, "none"
    br = pick_active_branch(sc, flow_id, via or None)
    want = via.get(sc.get("name")) if isinstance(via, dict) else None
    if want:
        return br, ("via" if br is not None and br.get("evt") == want else "via-miss")
    if br is not None and br.get("terminal") == flow_id:
        return br, "terminal"
    return br, "default"


def _add_badge(flow: Flow, badge: tuple[str, str, str]) -> None:
    """フローの最後の付箋に印を足す（繰り返しの戻り印など）。"""
    if flow.lanes and flow.lanes[-1].notes:
        last = flow.lanes[-1].notes[-1]
        if badge not in last.badges:
            last.badges.append(badge)


def build_flows_from_dml(model: dict, glossary_index: dict[str, str]) -> list[Flow]:
    """DML の `narratives[].entry` を起点に scenarios[].next を辿り、フロー描画用の
    `list[Flow]` を組み立てる（v6）。policy ステップは scenario.evt → policy.trg
    のマッチで自動挿入する（再帰的に policy.evt → 後続 policy.trg も辿る）。

    既存の `render_flow()`（Big Picture グリッド HTML 生成）が消費する Flow/Lane/Note
    dataclass を作るだけで、HTML 生成本体は再利用する。

    フロー連鎖の解釈:
      - narratives[].entry: フロー開始 scenario.name
      - scenarios[].next: string → 全フロー共通の次 / dict → narratives[].id 別の次
      - scenarios[].brs[].terminal: <flow_id> → このフローはこの brs 発火後に終端
      - scenarios[].brs[] の active 選択（v10）: narratives[].via[<scenario名>] の evt
        > terminal が当フロー一致 > terminal 無し > 先頭

    レーン併合ルール:
      - 同一 ctx で sync な継続（scenarios→scenarios かつ前段の最後の遷移が非同期でない）→ 同一 Lane に Note 連結
      - ctx が変わる、または次が policy ステップ（EVENTUAL-TX）→ 新規 Lane。前 Lane 末尾の Note を is_async=True
      - 次が trgs（join）policy → 前 Lane の joins_into_next=True（mode all は Σ、any / or は OR 合流）

    v10 の描き分け:
      - 同じきっかけの POLICY どうしで requires が排他なら、分岐（X）の付箋を置いて 1 本だけたどる
        （via に POLICY 名か、その POLICY の evt があればそれを、無ければ先頭を選ぶ）
      - POLICY の cmd を実行するシナリオがあれば、POLICY の付箋に evt を描かず、そのシナリオへ引き継ぐ
        （next が無ければそこへ進む。EVT は 1 回だけ。flow-causality view と同じ規則。S2-#5, S3-#15）
      - 既に描いた POLICY / シナリオに戻る連鎖は、たどらずに「↩ 〜に戻る（繰り返し）」の印を付ける
      - 図の上の注意: alt の entry が via 無しでハッピーパスと同じ分岐をたどる／
        ハッピーパスの本線が terminal によって途中で終わる
    """
    scenarios = model.get("scenarios") or []
    narratives = model.get("narratives") or []
    pivotal_evts = _collect_pivotal_evts(model)
    instances = instances_of(model)  # 多重の集約の前提を「いずれかの…が」と読む

    scenarios_by_name: dict[str, dict] = {}
    scenarios_by_cmd: dict[str, list[dict]] = {}
    for s in scenarios:
        if not isinstance(s, dict):
            continue
        name = s.get("name")
        if not name:
            continue
        if name in scenarios_by_name:
            print(f"⚠ DML scenarios: 重複した name: {name}", file=sys.stderr)
        scenarios_by_name[name] = s
        if s.get("cmd"):
            scenarios_by_cmd.setdefault(s["cmd"], []).append(s)

    happy_id = next(
        (n.get("id") for n in narratives
         if isinstance(n, dict) and n.get("kind") == "happy" and n.get("id")),
        None,
    )

    happy_via = narrative_via(model, happy_id) if happy_id else {}

    # evt 名 → トリガーされる policies のリスト
    policies_by_trg = index_policies_by_trg(model)

    out: list[Flow] = []
    for n in narratives:
        if not isinstance(n, dict):
            continue
        entry = n.get("entry")
        if not entry:
            continue  # entry 無し narrative は §2 散文のみで §3 には描画しない
        flow_id = n.get("id", "")
        kind = n.get("kind") or ""
        via = n.get("via") if isinstance(n.get("via"), dict) else {}
        flow = Flow(title=n.get("title") or flow_id, kind=kind)
        ctx_box = [None]  # [prev_ctx] — closure 経由で更新するため list
        visited_scenarios: list[str] = []
        visited_policies: set[str] = set()
        excluded_cmds: set[str] = set()  # 排他の分岐 X で選ばなかった POLICY の CMD
        # (POLICY の Lane, POLICY, 引き継ぎ先のシナリオ名) — 引き継ぎ先へ進まなかった POLICY の結果を描くため
        pending_results: list[tuple[Lane, dict, list[str]]] = []

        def emit_policies(evt: str, chain: tuple[str, ...] = ()) -> list[str]:
            """evt をきっかけとする policy を再帰的に挿入し、引き継ぎ先のシナリオ名を返す。

            view（flow-causality）と同じ規則: POLICY の cmd を実行するシナリオ（同じ cmd）が
            あれば、POLICY の付箋には evt を描かず、そのシナリオを「引き継ぎ先」として返す
            （EVT はシナリオ側で 1 回だけ描く。S2-#5・S3-#15）。無ければ POLICY の evt を描き、
            その evt からの連鎖を再帰でたどる。"""
            handoffs: list[str] = []
            if not evt:
                return handoffs

            for group in group_exclusive_policies(policies_by_trg.get(evt, [])):
                pol = group[0]
                gateway: Note | None = None
                if len(group) > 1:
                    # requires が排他な POLICY 群 = 分岐 X。via の指定があればそれをたどる
                    for cand in group:
                        if cand.get("name") in via or (cand.get("evt") and cand.get("evt") in via.values()):
                            pol = cand
                            break
                    lines = ["前提で分かれる（どれか 1 つ）"]
                    for cand in group:
                        mark = "✓ " if cand is pol else "・"
                        cond = requires_text(cand.get("requires"), glossary_index, instances=instances)
                        lines.append(
                            f"{mark}{localize(cand.get('name', ''), glossary_index)}"
                            + (f"（{cond}）" if cond else "")
                        )
                    gateway = Note(kind="gateway", label="\n".join(lines))
                    excluded_cmds.update(
                        c.get("cmd") for c in group
                        if c is not pol and c.get("cmd") and c.get("cmd") != pol.get("cmd")
                    )
                pol_name = pol.get("name")
                if not pol_name:
                    continue
                if pol_name in chain:
                    # 自分の後段から自分に戻ってくる輪（督促の繰り返しなど）
                    _add_badge(flow, ("loop", f"↩ 「{localize(pol_name, glossary_index)}」に戻る（繰り返し）",
                                      "POLICY の連鎖が輪になっている"))
                    continue
                if pol_name in visited_policies:
                    continue
                visited_policies.add(pol_name)
                runs = [x["name"] for x in scenarios_by_cmd.get(pol.get("cmd"), [])] if pol.get("cmd") else []
                drawn = {k: v for k, v in pol.items() if k != "evt"} if runs else pol
                pol_notes = _policy_steps_to_notes(drawn, glossary_index, pivotal_evts=pivotal_evts,
                                                   instances=instances)
                if not runs and not pol.get("evt"):
                    pol_notes[0].no_result = True
                if gateway is not None:
                    pol_notes.insert(0, gateway)
                pol_ctx = pol.get("ctx", "")
                trgs = pol.get("trgs") if isinstance(pol.get("trgs"), dict) else None
                join_mode = "any" if trgs and str(trgs.get("mode") or "all") in TRGS_ANY_MODES else "all"
                _mark_prev_async(flow, join=bool(trgs), join_mode=join_mode)
                _append_lane(flow, pol_ctx, pol_notes)
                ctx_box[0] = pol_ctx
                if runs:
                    handoffs.extend(r for r in runs if r not in handoffs)
                    if pol.get("evt"):
                        # 引き継ぎ先へ進まなければ、あとで POLICY の付箋の後ろに evt を描き足す（M1）
                        pending_results.append((flow.lanes[-1], pol, runs))
                elif pol.get("evt"):
                    # 再帰: この policy が emit する evt で更に triggering policies を辿る
                    handoffs.extend(
                        h for h in emit_policies(pol["evt"], chain + (pol_name,)) if h not in handoffs
                    )
            return handoffs

        def _flush_unfollowed_results(next_name: str | None) -> None:
            """引き継ぎ先のシナリオへ進まなかった POLICY に、その結果（evt）の付箋を描き足す。

            POLICY の CMD を実行するシナリオがあると POLICY の付箋には evt を描かない（EVT を 1 回に
            するため）が、フローが別のシナリオ（next）へ進むと、その結果がどこにも描かれず
            前提の吹き出しだけが残る（M1: 分納の図で売上計上が消えた）。"""
            for lane, pol, runs in pending_results:
                if next_name in runs:
                    continue
                ev = pol["evt"]
                note = _note("event", ev, glossary_index, is_pivotal=ev in pivotal_evts)
                if pol.get("bulk"):
                    note.is_fanout = True
                note.is_async = bool(lane.notes and lane.notes[-1].is_async)
                if lane.notes:
                    lane.notes[-1].is_async = False
                lane.notes.append(note)
            pending_results.clear()

        current = entry
        while current:
            if current in visited_scenarios:
                _add_badge(flow, ("loop", f"↩ 「{current}」に戻る（繰り返し）",
                                  "scenarios[].next が前の手順に戻る"))
                break
            visited_scenarios.append(current)
            sc = scenarios_by_name.get(current)
            if not sc:
                print(
                    f"⚠ DML narratives[{flow_id}]: 未解決の entry/next scenario: {current}",
                    file=sys.stderr,
                )
                break

            rej = via_rejection(sc, via)
            if rej is not None:
                # via が errs[].err を指す: この流れではこの操作が断られて終わる（S1 T37）
                notes = [n for n in _scenario_steps_to_notes(sc, glossary_index, active_br=None,
                                                             pivotal_evts=pivotal_evts, instances=instances)
                         if n.kind != "event"]
                rnote = Note(kind="rejected", label=localize(rej.get("err", ""), glossary_index))
                why = str(rej.get("cond") or "")
                rnote.badges.append(("err", f"✕ {why}" if why else "✕ 断られる",
                                     "narratives[].via が errs[].err を指す: この流れではこの操作は断られる"
                                     + (f"（{rej.get('when')}）" if rej.get("when") else "")))
                notes.append(rnote)
                ctx = sc.get("ctx", "")
                if flow.lanes and ctx == ctx_box[0]:
                    flow.lanes[-1].notes.extend(notes)
                else:
                    _mark_prev_async(flow)
                    _append_lane(flow, ctx, notes)
                ctx_box[0] = ctx
                break
            active_br, how = _choose_branch(sc, flow_id, via)
            n_brs = len([b for b in (sc.get("brs") or []) if isinstance(b, dict)])
            if how == "via-miss":
                flow.warnings.append(
                    f"narratives[].via の「{current}: {via.get(current)}」に一致する分岐がありません。"
                    "先頭の分岐をたどっています"
                )
            elif (
                kind == "alt" and current == entry and how == "default" and n_brs > 1
                and happy_id and pick_active_branch(sc, happy_id, happy_via or None) is active_br
            ):
                ev_label = localize((active_br or {}).get("evt", ""), glossary_index)
                flow.warnings.append(
                    f"via 未指定: 「{current}」には分岐が {n_brs} つあり、ハッピーパスと同じ"
                    f"「{ev_label}」の分岐をたどっています。この流れが通る分岐は "
                    "narratives[].via で指定します"
                )
            if kind == "happy" and how == "terminal":
                continues = bool(sc.get("next")) or any(
                    isinstance(b, dict) and b is not active_br and b.get("next")
                    for b in sc.get("brs") or []
                )
                if continues:
                    flow.warnings.append(
                        f"ハッピーパスの本線が「{current}」の分岐「"
                        f"{localize(active_br.get('evt', ''), glossary_index)}」"
                        f"（terminal: {flow_id}）で終わっています。続きの分岐があるのに描かれていません。"
                        "terminal には、その分岐を通る代替の流れの id を書きます（ハッピーパスの id は書かない）"
                    )

            cur_evt = active_br.get("evt") if active_br else sc.get("evt")
            notes = _scenario_steps_to_notes(
                sc, glossary_index, active_br=active_br, pivotal_evts=pivotal_evts, instances=instances
            )
            if notes:
                ctx = sc.get("ctx", "")
                if flow.lanes and ctx == ctx_box[0]:
                    flow.lanes[-1].notes.extend(notes)
                else:
                    _mark_prev_async(flow)
                    _append_lane(flow, ctx, notes)
                ctx_box[0] = ctx

            handoffs = emit_policies(cur_evt) if cur_evt else []

            # active_br が当フローの終端宣言なら、ここで終わる
            if active_br and active_br.get("terminal") == flow_id:
                break

            # 次の scenario を決定: active_br.next を優先、無ければ sc.next
            br_next = active_br.get("next") if active_br else None
            if br_next:
                next_name = br_next
            else:
                next_value = sc.get("next")
                if isinstance(next_value, str):
                    next_name = next_value
                elif isinstance(next_value, dict):
                    next_name = next_value.get(flow_id)
                else:
                    next_name = None
            # next が無いとき（または next が分岐 X で選ばなかった側の CMD のシナリオのとき）は
            # POLICY の引き継ぎ先へ進む（view の _route と同じ。既出なら上の「戻る」印になる）
            nxt_sc = scenarios_by_name.get(next_name) if next_name else None
            if nxt_sc and nxt_sc.get("cmd") in excluded_cmds:
                next_name = None
            if not next_name and handoffs:
                next_name = handoffs[0]
            _flush_unfollowed_results(next_name)
            current = next_name
        _flush_unfollowed_results(None)  # terminal などで途中で止まったとき

        if flow.lanes:
            out.append(flow)
    return out


PROVISIONAL_FLOW_TITLE = "暫定フロー — DML 記載順（連鎖未定義）"


def build_provisional_flow(model: dict, glossary_index: dict[str, str]) -> Flow | None:
    """`narratives[].entry` が未設定でも `scenarios[]` を並べた暫定フローを組む。

    フェーズ 3（イベント発見）の時点では entry/next がまだ決まっておらず
    `build_flows_from_dml()` は空を返すため、そのままでは §2 が「フロー未定義」の
    ままになる。連鎖が確定する前でも拾ったイベントを俯瞰できるよう、
    **DML の記載順**をそのまま時系列と見なした 1 本のフローを描画する。

    確定フローとの違い（意図的に持たない性質）:
      - 分岐追跡をしない。`brs[]` は全 evt を並記するだけで、どれが本流かは示さない
      - policy の自動挿入をしない（`policies[]` はフェーズ 4 の成果物）
      - 非同期境界（is_async）を立てない。連鎖が未定義なので同期/非同期を判定できない

    描画できる scenario が 1 つも無ければ None を返す（呼び出し側は placeholder を出す）。
    """
    scenarios = model.get("scenarios") or []
    pivotal_evts = _collect_pivotal_evts(model)

    flow = Flow(title=PROVISIONAL_FLOW_TITLE)
    prev_ctx = None
    for sc in scenarios:
        if not isinstance(sc, dict):
            continue
        notes = _scenario_steps_to_notes(sc, glossary_index, pivotal_evts=pivotal_evts,
                                         instances=instances_of(model))
        if not notes:
            continue
        ctx = sc.get("ctx", "")
        if flow.lanes and ctx == prev_ctx:
            flow.lanes[-1].notes.extend(notes)
        else:
            _append_lane(flow, ctx, notes)
        prev_ctx = ctx

    return flow if flow.lanes else None


def select_flows(model: dict, glossary_index: dict[str, str]) -> tuple[list[Flow], bool]:
    """§2 に描画するフローと、それが暫定描画かどうかを返す。

    確定フロー（`narratives[].entry` 起点）が 1 本でもあればそれを優先し、
    1 本も無いときだけ `build_provisional_flow()` にフォールバックする。
    """
    flows = build_flows_from_dml(model, glossary_index)
    if flows:
        return flows, False
    provisional = build_provisional_flow(model, glossary_index)
    if provisional is not None:
        return [provisional], True
    return [], False


def aggregates_from_dml(model: dict) -> list[dict]:
    """DML から集約情報を導出する公開ヘルパー（下流スキル to-issues も利用）。

    出力は集約 1 件あたり以下のキーを持つ dict のリスト:
      name / ctx / purpose / background / constraints
      states / transitions / attrs / events
      invariants (=scenarios[].rules で agg 一致) / errors (=scenarios[].errs で agg 一致)
      related_scenarios (=該当 scenarios[].name のリスト)

    `aggregates[].events` が空のときは scenarios[] から **イベント名のみ**を自動補完する
    （params は空のまま）。明示的に declare 済みの events[] はそのまま使う。
    `aggregates[].transitions[]` は設計判断（from/to/via の組み合わせ）が必要なため
    自動補完しない — 空のときは空のまま返す。
    """
    aggregates = model.get("aggregates") or []
    scenarios = model.get("scenarios") or []
    # AGG 名で scenarios を集計
    rules_by_agg: dict[str, list[dict]] = {}
    errs_by_agg: dict[str, list[dict]] = {}
    rel_by_agg: dict[str, list[str]] = {}
    evt_names_by_agg: dict[str, list[str]] = {}  # 重複除去で順序保持
    for s in scenarios:
        a = s.get("agg")
        if not a:
            continue
        rel_by_agg.setdefault(a, []).append(s.get("name") or "")
        for r in s.get("rules") or []:
            rules_by_agg.setdefault(a, []).append(r)
        for e in s.get("errs") or []:
            errs_by_agg.setdefault(a, []).append(e)
        # evt の収集（scenarios[].evt と scenarios[].brs[].evt の両方）
        seen = evt_names_by_agg.setdefault(a, [])
        cand = []
        if s.get("evt"):
            cand.append(s["evt"])
        for br in s.get("brs") or []:
            if br.get("evt"):
                cand.append(br["evt"])
        for e in cand:
            if e and e not in seen:
                seen.append(e)
    out: list[dict] = []
    for ag in aggregates:
        name = ag.get("name", "")
        declared_events = list(ag.get("events") or [])
        # フォールバック: events[] が未記述なら scenarios[].evt から名前だけ補完（params は空）
        if not declared_events:
            derived = [{"name": ev} for ev in evt_names_by_agg.get(name, [])]
        else:
            derived = declared_events
        out.append({
            "name": name,
            "ctx": ag.get("ctx", ""),
            "purpose": ag.get("purpose", ""),
            "background": ag.get("background", ""),
            "constraints": list(ag.get("constraints") or []),
            "states": list(ag.get("states") or []),
            "transitions": list(ag.get("transitions") or []),
            "attrs": list(ag.get("attrs") or []),
            "events": derived,
            "note": ag.get("note", ""),
            "initial": ag.get("initial", ""),
            "decided_by": ag.get("decided_by", ""),
            "invariants": rules_by_agg.get(name, []),
            "errors": errs_by_agg.get(name, []),
            "related_scenarios": [n for n in rel_by_agg.get(name, []) if n],
        })
    return out


# ============================================================
# HTML レンダラ
# ============================================================


def esc(s: str) -> str:
    """DML 由来の文字列を HTML へ埋め込む前にエスケープする。

    引用符も含めてエスケープする（`html.escape(quote=True)` 相当）。現状の
    呼び出し箇所はすべてテキストノードだが、将来 `title="..."` などの属性値へ
    埋め込まれても DML 側の `"` / `'` で属性を抜け出せないようにしておく。
    """
    if not isinstance(s, str):
        s = str(s)
    return html.escape(s, quote=True)


PHASE_DONE_COUNT = {
    "1": 1, "2": 2, "3": 3, "4": 4,
    "4.5": 5, "4.6": 6,
    "5": 7, "6": 8, "7": 9,
}


# レガシー status 文字列 → done_count の対応（具体度の高い順。先頭一致優先）。
# 各要素は `phase_kw\s*` に続く正規表現サフィックスと、そのとき点灯するステップ数。
_LEGACY_PHASE_PATTERNS = [
    (r"7.*完了", 9),
    (r"6", 8),
    (r"5", 7),
    (r"4\.6", 6),
    (r"4\.5", 5),
    (r"4", 4),
    (r"3", 3),
    (r"2", 2),
    (r"1", 1),
]


def render_progress(status: str, phase: str | None = None) -> str:
    """SKILL.md のワークフロー（9 ステップ）と整合する進捗バーを生成。

    v7: 構造化フィールド `session.phase`（"1".."7"）があれば最優先で使う。
    後方互換のため `status` 文字列の regex 解釈も残す（`session.phase` 未設定時）。
    """
    phases = [
        "1. スコープ",
        "2. ストーリー",
        "3. イベント発見",
        "4. CMD-EVT-POLICY",
        "4.5. BC 境界",
        "4.6. 目的・背景・制約",
        "5. 不変条件・エラー＋属性",
        "6. 意思決定ログ",
        "7. 整合性チェック",
    ]
    done_count = 0
    # 構造化フィールド優先（v7）
    if phase and str(phase) in PHASE_DONE_COUNT:
        done_count = PHASE_DONE_COUNT[str(phase)]
    else:
        # レガシー: status 文字列の regex 解釈
        # 順序は具体度の高いものから（"フェーズ4.6" は "フェーズ4" にもマッチするため先行評価）
        # 「フェーズ」「Phase」両表記を許容。数字との間は半角/全角の空白を許容する。
        phase_kw = r"(?:フェーズ|Phase)"
        for suffix, cnt in _LEGACY_PHASE_PATTERNS:
            if re.search(rf"{phase_kw}\s*{suffix}", status):
                done_count = cnt
                break

    last_idx = len(phases) - 1
    items = []
    for i, name in enumerate(phases):
        if i < done_count:
            cls = "phase done"
            label = name + (" ✅" if i == last_idx else "")
        elif i == done_count:
            cls = "phase current"
            label = name
        else:
            cls = "phase"
            label = name
        items.append(f'<div class="{cls}">{esc(label)}</div>')
    return "\n    ".join(items)


def render_narratives(narratives: list[dict]) -> str:
    """`narratives[]` をストーリーとして描画（kind:happy 先頭・黄背景、kind:alt 後続・白カード）。"""
    if not narratives:
        return '<div class="todo-placeholder">まだストーリーはありません。質問に答えると、ここに業務の流れの文章が育ちます。</div>'
    # happy を先頭、alt を後続。kind 不在は alt 扱いで末尾。
    ordered = sorted(
        narratives,
        key=lambda n: 0 if n.get("kind") == "happy" else (1 if n.get("kind") == "alt" else 2),
    )
    parts = []
    for n in ordered:
        title = n.get("title") or n.get("id") or ""
        prose = n.get("prose") or ""
        if n.get("kind") == "happy":
            paragraphs = [p.strip() for p in prose.split("\n\n") if p.strip()]
            inner = "\n    ".join(f"<p>{esc(p)}</p>" for p in paragraphs)
            heading = f'<h3 class="story-title">{esc(title)}</h3>\n    ' if title else ""
            parts.append(f'<div class="story">\n    {heading}{inner}\n  </div>')
        else:
            text_html = "\n    ".join(
                f"<p>{esc(line.strip())}</p>"
                for line in prose.split("\n")
                if line.strip()
            )
            parts.append(
                f'<div class="scenario-card">\n'
                f'    <h3>{esc(title)}</h3>\n'
                f"    {text_html}\n"
                f"  </div>"
            )
    return "\n  ".join(parts)


def render_flows(
    flows: list[Flow], provisional: bool = False, bc_labels: dict[str, str] | None = None
) -> str:
    """§2 Event Walkthrough を描画する。

    `provisional=True` は `build_provisional_flow()` 由来の暫定フロー（DML 記載順）で、
    確定フローと見間違えないよう図の上に警告バッジを出す。
    `bc_labels` があれば、レーン見出しを「日本語名＋英語の BC 名」で出す。
    """
    if not flows:
        return (
            '<div class="todo-placeholder">'
            "フロー未定義 — フェーズ3でイベント（scenarios）を拾うと、"
            "ここに DML 記載順の暫定フローが描画されます"
            "</div>"
        )

    # 凡例 + ビュー切替トグル。トグルは checkbox 1 個で、JS が body に
    # `events-only` class を付け外しするだけ（描画自体は CSS が担当）。
    legend = (
        '<div class="flow-toolbar">\n'
        '    <div class="legend">\n'
        '      <span class="note-mini actor">Actor</span>\n'
        '      <span class="note-mini command">Command</span>\n'
        '      <span class="note-mini event">Event</span>\n'
        '      <span class="note-mini policy">Policy</span>\n'
        '      <span class="note-mini readmodel">Read Model</span>\n'
        '      <span class="legend-divider"></span>\n'
        '      <span class="note-mini event fanout-mini">×N (BULK)</span>\n'
        '      <span class="legend-sync">Σ N (Join)</span>\n'
        '      <span class="legend-sync legend-or">OR どれか (any)</span>\n'
        '      <span class="nb nb-timer">⏱ 期限・タイマー</span>\n'
        '      <span class="nb nb-req">前提</span>\n'
        '      <span class="nb nb-loop">↩ 繰り返し</span>\n'
        '      <span class="note-mini gateway-mini">X 排他の分岐</span>\n'
        '      <span class="note-mini event pivotal-mini">⭐ Pivotal (節目)</span>\n'
        "    </div>\n"
        '    <label class="view-toggle" title="イベント付箋だけに絞って時系列を俯瞰する（キーボード: e）">\n'
        '      <input type="checkbox" id="events-only-toggle" checked>\n'
        '      <span class="view-toggle-track"><span class="view-toggle-knob"></span></span>\n'
        '      <span class="view-toggle-text">イベントのみ <kbd>e</kbd></span>\n'
        "    </label>\n"
        "  </div>"
    )

    out_parts = [legend]
    if provisional:
        out_parts.append(
            '<div class="provisional-flow-badge">'
            "⚠ 暫定 — 連鎖未定義。DML の記載順をそのまま時系列として並べています。"
            "フェーズ4で <code>narratives[].entry</code> と <code>scenarios[].next</code> を"
            "繋ぐと、分岐とポリシーを含む正式なフローに置き換わります。"
            "</div>"
        )
    for flow in flows:
        out_parts.append(render_flow(flow, bc_labels))
    return "\n  ".join(out_parts)


def render_flow(flow: Flow, bc_labels: dict[str, str] | None = None) -> str:
    """1 つの Flow を Big Picture グリッド HTML に変換。

    同じ Flow を 2 ビュー分レンダリングして DOM に両方残す:
      - `.flow-view-full`   … 全付箋（Actor / Command / Event / Policy / Read Model）
      - `.flow-view-events` … EVT 付箋のみ（§2 の「イベントのみ」トグル用）
    表示切替は CSS（`body.events-only`）だけで行うため、JS は body の class 付替えのみ。
    """
    unique_bcs, bc_to_row, bc_to_color = _flow_lane_rows(
        [lane.bc_name for lane in flow.lanes]
    )
    full_body = _render_flow_body(
        unique_bcs, bc_to_row, bc_to_color,
        _flow_notes_full(flow, bc_to_row),
        "flow-view-full", bc_labels,
    )
    events_body = _render_flow_body_events(flow, bc_labels)
    warnings_html = "".join(
        f'    <div class="flow-warning" role="note">⚠ {esc(w)}</div>\n'
        for w in flow.warnings
    )
    return (
        f'<div class="flow">\n'
        f'    <div class="flow-title">{esc(flow.title)}</div>\n'
        f"{warnings_html}"
        f"{full_body}\n"
        f"{events_body}\n"
        f"  </div>"
    )


def _flow_lane_rows(
    bc_names: list[str],
) -> tuple[list[str], dict[str, int], dict[str, str]]:
    """レーン BC 名列 → (unique BC 列, BC→grid-row, BC→カラー class)。

    同じ BC が複数回出現しても同じ grid-row / 同じ色に統合する。
    """
    unique_bcs: list[str] = []
    bc_to_row: dict[str, int] = {}
    for bc in bc_names:
        if bc not in bc_to_row:
            bc_to_row[bc] = len(unique_bcs) + 1
            unique_bcs.append(bc)
    bc_to_color = {
        bc: LANE_COLOR_CLASSES[i % len(LANE_COLOR_CLASSES)]
        for i, bc in enumerate(unique_bcs)
    }
    return unique_bcs, bc_to_row, bc_to_color


def _render_note(note: Note, row: int, col: int) -> str:
    """1 枚の付箋 div。fanout / pivotal の修飾 class を付ける。"""
    kind_label = KIND_LABEL[note.kind]
    label_html = esc(note.label).replace("\n", "<br>")
    note_cls = f"note {note.kind}"
    if note.is_fanout:
        note_cls += " fanout"
    if note.is_pivotal:
        note_cls += " pivotal"
    untr_html = (
        '<span class="untr" title="日本語ラベルが未登録です（contexts[].lang）">訳未登録</span>'
        if note.untranslated else ""
    )
    return (
        f'<div class="{note_cls}" style="grid-row: {row}; grid-column: {col};">'
        f'<span class="kind">{kind_label}</span>{label_html}{untr_html}{badges_html(note.badges)}</div>'
    )


def _render_v_transition(
    prev_row: int, row: int, col: int, *, join: bool = False, label: bool = True,
    join_mode: str = "all",
) -> str:
    """レーンを跨ぐ縦遷移（非同期矢印 or BPMN シンクバー or OR 合流）の div。

    join_mode="any"（trgs.mode: any / or）は Σ（全部そろったら）ではなく
    「OR（どれか 1 つで）」の合流として描く（S3-#15）。
    """
    arrow_dir = "down" if row > prev_row else "up"
    r1, r2 = (prev_row, row) if row > prev_row else (row, prev_row)
    if join and join_mode == "any":
        cls = f"sync-bar or-merge {arrow_dir}"
        text = "OR どれか" if label else ""
    else:
        cls = f"sync-bar {arrow_dir}" if join else f"arrow-v {arrow_dir}"
        text = ("Σ N" if join else "⚡ async") if label else ""
    inner = f'<span class="async-label">{text}</span>' if text else ""
    return (
        f'<div class="{cls}" style="grid-row: {r1} / {r2 + 1}; grid-column: {col};">'
        f"{inner}</div>"
    )


def _flow_notes_full(flow: Flow, bc_to_row: dict[str, int]) -> list[str]:
    """全付箋ビュー（`.flow-view-full`）のグリッド要素列。grid-column は 1 から。"""
    note_elements: list[str] = []
    col = 1
    prev_lane: Lane | None = None
    for lane in flow.lanes:
        row = bc_to_row[lane.bc_name]
        # 前レーンとの非同期遷移
        if prev_lane is not None and prev_lane.notes and prev_lane.notes[-1].is_async:
            prev_row = bc_to_row[prev_lane.bc_name]
            if prev_row == row and not prev_lane.joins_into_next:
                # 同じ BC の中の非同期境界（POLICY が同じ BC で動く）は横向きの ⚡ 矢印
                note_elements.append(
                    f'<div class="arrow-h async" style="grid-row: {row}; grid-column: {col};">'
                    f'<span class="async-label">⚡</span></div>'
                )
            else:
                note_elements.append(
                    _render_v_transition(
                        prev_row, row, col, join=prev_lane.joins_into_next,
                        join_mode=prev_lane.join_mode,
                    )
                )
            col += 1

        for ni, note in enumerate(lane.notes):
            if ni > 0:
                # 同期矢印: 非 fanout → fanout の境界で fork 矢印に切替
                prev_note = lane.notes[ni - 1]
                if note.is_fanout and not prev_note.is_fanout:
                    arrow_cls = "arrow-h fork"
                else:
                    arrow_cls = "arrow-h"
                note_elements.append(
                    f'<div class="{arrow_cls}" style="grid-row: {row}; grid-column: {col};"></div>'
                )
                col += 1
            note_elements.append(_render_note(note, row, col))
            col += 1
        prev_lane = lane

    # 右端スペーサー: 横スクロール時に padding-right が効かない(Grid + overflow)
    # ブラウザ挙動の対策として、最終 column に幅 48px のダミー要素を入れる。
    note_elements.append(
        f'<div class="end-spacer" style="grid-row: 1; grid-column: {col};"></div>'
    )
    return note_elements


# EVT のみビューで、落とした付箋（POLICY・コマンドなど）から次の EVT へ引き継ぐ印の種類
_CARRY_BADGE_KINDS = ("timer", "cancel", "repeat", "loop", "req", "gw")


def _events_only_steps(flow: Flow) -> list[tuple[str, Note, bool, bool]]:
    """EVT 付箋だけを時系列に平坦化する。

    返り値は `(bc_name, note, gap_async, gap_join)` の列。`gap_*` は「直前の EVT から
    この EVT に至るまでに非同期境界 / Join 境界を跨いだか」を表す（間に落ちた
    Actor / Command / Policy / Read Model の情報は捨てるが、TX 境界は保持する）。
    `gap_join` は Join の種類（"all"=Σ / "any"=OR）か False。
    落とした付箋の期限（⏱）・取り消し・繰り返し・前提・分岐 X の印は、次の EVT の付箋へ
    引き継ぐ（後ろに EVT が無ければ直前の EVT に付ける）。元の Note は書き換えない。
    """
    steps: list[tuple[str, Note, bool, bool]] = []
    gap_async = False
    gap_join: bool | str = False
    pending: list = []
    prev_lane: Lane | None = None
    for lane in flow.lanes:
        if prev_lane is not None and prev_lane.notes and prev_lane.notes[-1].is_async:
            gap_async = True
            if prev_lane.joins_into_next:
                gap_join = prev_lane.join_mode or "all"
        for idx, note in enumerate(lane.notes):
            if note.kind == "policy" and note.no_result:
                # 結果の EVT を出さない POLICY（通知だけ・タイマーの通知など）の印は、次の無関係な EVT ではなく
                # きっかけの EVT（直前）に「↳ POLICY 名: 印」として付ける（S1: リマインドの ⏱ が受付のカードに付いた）
                own = [b for b in note.badges if b[0].split()[0] in _CARRY_BADGE_KINDS]
                if steps and own:
                    side = [(b[0], f"↳ {note.label}: {b[1]}", b[2]) for b in own]
                    bc, last, ga, gj = steps[-1]
                    steps[-1] = (bc, replace(last, badges=_merge_badges(last.badges, side)), ga, gj)
                elif own:
                    pending.extend(own)
                continue
            if note.kind not in ("event", "rejected"):
                if note.kind == "gateway":
                    pending.append(("gw", "X 前提で分岐", note.label))
                pending.extend(
                    b for b in note.badges if b[0].split()[0] in _CARRY_BADGE_KINDS
                )
                continue
            if pending:
                note = replace(note, badges=_merge_badges(pending, note.badges))
                pending = []
            steps.append((lane.bc_name, note, gap_async, gap_join))
            gap_async = False
            gap_join = False
        prev_lane = lane
    if pending and steps:
        bc, last, ga, gj = steps[-1]
        steps[-1] = (bc, replace(last, badges=_merge_badges(last.badges, pending)), ga, gj)
    return steps


def _merge_badges(first: list, second: list) -> list:
    out: list = []
    for b in list(first) + list(second):
        if b not in out:
            out.append(b)
    return out


def _render_flow_body_events(flow: Flow, bc_labels: dict[str, str] | None = None) -> str:
    """EVT のみビュー（`.flow-view-events`）の `.flow-body` を組み立てる。

    連続 EVT 間の繋ぎは、間に非同期境界を挟むかで矢印を切替える:
      - レーンを跨ぐ    … `.arrow-v`（Join なら `.sync-bar`）
      - 同レーンで非同期 … `.arrow-h.async`（⚡ ラベル付き）
      - 同レーンで同期   … `.arrow-h`
    """
    steps = _events_only_steps(flow)
    if not steps:
        return (
            '    <div class="flow-body flow-view-events flow-view-empty">\n'
            "      イベント付箋なし（EVT 未定義のフロー）\n"
            "    </div>"
        )

    unique_bcs, bc_to_row, bc_to_color = _flow_lane_rows([bc for bc, _, _, _ in steps])

    note_elements: list[str] = []
    col = 1
    prev_row: int | None = None
    prev_note: Note | None = None
    for bc, note, gap_async, gap_join in steps:
        row = bc_to_row[bc]
        if prev_row is not None:
            if row != prev_row:
                note_elements.append(
                    _render_v_transition(
                        prev_row, row, col, join=bool(gap_join),
                        join_mode=gap_join if isinstance(gap_join, str) else "all",
                    )
                )
            elif gap_async:
                note_elements.append(
                    f'<div class="arrow-h async" style="grid-row: {row}; grid-column: {col};">'
                    f'<span class="async-label">⚡</span></div>'
                )
            else:
                fork = note.is_fanout and prev_note is not None and not prev_note.is_fanout
                arrow_cls = "arrow-h fork" if fork else "arrow-h"
                note_elements.append(
                    f'<div class="{arrow_cls}" style="grid-row: {row}; grid-column: {col};"></div>'
                )
            col += 1
        note_elements.append(_render_note(note, row, col))
        col += 1
        prev_row = row
        prev_note = note

    note_elements.append(
        f'<div class="end-spacer" style="grid-row: 1; grid-column: {col};"></div>'
    )
    return _render_flow_body(
        unique_bcs, bc_to_row, bc_to_color, note_elements, "flow-view-events", bc_labels
    )


def _lane_label_html(bc: str, label_ja: str | None) -> str:
    """レーン見出し。BC に日本語名があれば「日本語名＋英語の BC 名」で出す。"""
    if not label_ja:
        return esc(bc)
    return f'{esc(label_ja)}<span class="lane-id">{esc(bc)}</span>'


def _render_flow_body(
    unique_bcs: list[str],
    bc_to_row: dict[str, int],
    bc_to_color: dict[str, str],
    note_elements: list[str],
    view_cls: str,
    bc_labels: dict[str, str] | None = None,
) -> str:
    """レーンヘッダ + 横スクロールグリッドの `.flow-body` を組み立てる。"""
    # === 左カラム: レーンヘッダ(横スクロール対象外) ===
    lane_header_items = [
        f'<div class="lane-name {bc_to_color[bc]}" style="grid-row: {bc_to_row[bc]};">'
        f"{_lane_label_html(bc, (bc_labels or {}).get(bc))}</div>"
        for bc in unique_bcs
    ]
    lane_header_html = "\n        ".join(lane_header_items)
    notes_html = "\n          ".join(note_elements)
    # .flow-body の grid-template-rows を動的生成。
    # minmax(80px, auto) で各行は最低 80px、内容が大きければ自動拡張。
    # subgrid 設定により .lane-header / .flow-scroll は同じ行高さを共有する。
    rows_template = " ".join(["minmax(80px, auto)"] * len(unique_bcs))
    return (
        f'    <div class="flow-body {view_cls}" style="grid-template-rows: {rows_template};">\n'
        f'      <div class="lane-header">\n'
        f"        {lane_header_html}\n"
        f"      </div>\n"
        f'      <div class="flow-scroll">\n'
        f"        {notes_html}\n"
        f"      </div>\n"
        f"    </div>"
    )


def bc_cards_from_dml(model: dict | None) -> list[dict]:
    """DML `contexts[]` から BC カード表示用 dict 列を組み立てる。

    各カードは slug/name/description（導入散文）/purpose/background/constraints
    /upstream/downstream/downstream_slugs/languages_by_cat を持つ。purpose/background/
    constraints は render_intent_blocks で色付きブロックに描画される。
    """
    if not model:
        return []
    contexts = model.get("contexts") or []
    # domains[].subs[] の種別（中核・支援・汎用）を BC の sub から引けるようにする
    sub_types: dict[str, str] = {}
    sub_visions: dict[str, str] = {}
    for dom in model.get("domains") or []:
        if not isinstance(dom, dict):
            continue
        for sd in dom.get("subs") or []:
            if isinstance(sd, dict) and sd.get("name"):
                sub_types.setdefault(str(sd["name"]), str(sd.get("type") or ""))
                sub_visions.setdefault(str(sd["name"]), str(sd.get("vision") or ""))
    externals = external_contexts(model)
    cards: list[dict] = []
    for ctx in contexts:
        if not isinstance(ctx, dict):
            continue
        slug = str(ctx.get("name") or "").strip()
        if not slug:
            continue

        languages_by_cat: list[tuple[str, list[tuple[str, str]]]] = []
        lang_dict = ctx.get("lang") or {}
        if isinstance(lang_dict, dict):
            for cat_key, cat_label in LANG_CATEGORIES:
                cat_dict = lang_dict.get(cat_key) or {}
                if not isinstance(cat_dict, dict) or not cat_dict:
                    continue
                rows: list[tuple[str, str]] = []
                for term, definition in cat_dict.items():
                    en = str(term).strip()
                    jp = str(definition).strip()
                    if en and jp:
                        rows.append((en, jp))
                if rows:
                    languages_by_cat.append((cat_label, rows))

        upstream_str, _ = _format_dml_deps(ctx.get("up") or [])
        downstream_str, downstream_slugs = _format_dml_deps(ctx.get("dn") or [])

        label_ja = str(ctx.get("label_ja") or "").strip()
        sub = str(ctx.get("sub") or "").strip()
        cards.append(
            {
                "slug": slug,
                "name": slug,
                "label_ja": label_ja,
                "type": str(ctx.get("type") or ""),
                "external": slug in externals,
                "sub": sub,
                "sub_type": sub_types.get(sub, ""),
                "sub_vision": sub_visions.get(sub, ""),
                "note": str(ctx.get("note") or ""),
                "vision": str(ctx.get("vision") or ""),
                "decided_by": str(ctx.get("decided_by") or ""),
                "up": [d for d in (ctx.get("up") or []) if isinstance(d, dict)],
                "dn": [d for d in (ctx.get("dn") or []) if isinstance(d, dict)],
                "description": ctx.get("description") or "",
                "purpose": ctx.get("purpose") or "",
                "background": ctx.get("background") or "",
                "constraints": ctx.get("constraints") or [],
                "upstream": upstream_str,
                "downstream": downstream_str,
                "downstream_slugs": downstream_slugs,
                "languages_by_cat": languages_by_cat,
            }
        )
    return cards


def _render_markdown_prose(text: str) -> str:
    """description 内の素朴な Markdown（段落 / `- ` 箇条書き / `**強調**`）を HTML 化する。

    本格的な MD パーサは導入しない（依存最小化のため）。description はテンプレ準拠の
    bullet と段落を想定。改行 1 つを段落区切りとし、`- ` 行は <ul><li> として纏める。
    `**...**` を <strong> に変換、それ以外はテキストとしてエスケープ済みで出力する。
    """
    if not text.strip():
        return ""
    lines = [ln.rstrip() for ln in text.split("\n")]
    out: list[str] = []
    bullet_buffer: list[str] = []

    def flush_bullets() -> None:
        if bullet_buffer:
            items = "\n      ".join(f"<li>{ln}</li>" for ln in bullet_buffer)
            out.append(f"<ul>\n      {items}\n    </ul>")
            bullet_buffer.clear()

    para_buffer: list[str] = []

    def flush_para() -> None:
        if para_buffer:
            # 1 段落の中の改行は <br> で残す（S3-#15: **境界の理由**: … と **背景**: … を
            # 改行で分けて書いたのに 1 行に連結されていた）
            joined = "<br>\n".join(para_buffer).strip()
            if joined:
                out.append(f"<p>{joined}</p>")
            para_buffer.clear()

    for raw in lines:
        s = raw.strip()
        if not s:
            flush_bullets()
            flush_para()
            continue
        if s.startswith("- "):
            flush_para()
            bullet_buffer.append(_inline_md(s[2:].strip()))
            continue
        flush_bullets()
        para_buffer.append(_inline_md(s))
    flush_bullets()
    flush_para()
    return "\n    ".join(out)


_INLINE_MD_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")


def _inline_md(text: str) -> str:
    """インライン MD（`**強調**` のみ）を HTML 化。それ以外はエスケープ。"""
    parts: list[str] = []
    pos = 0
    for m in _INLINE_MD_BOLD_RE.finditer(text):
        parts.append(esc(text[pos:m.start()]))
        parts.append(f"<strong>{esc(m.group(1))}</strong>")
        pos = m.end()
    parts.append(esc(text[pos:]))
    return "".join(parts)


def _slug_heading(label_ja: str, slug: str) -> str:
    """カード見出し: label_ja があれば「日本語 — slug」、無ければ slug のみ。

    §6 BC カードと §7 AGG カードで共通。呼び出し側は「見出しに使う label_ja」を
    決めて渡す（空文字なら slug 単独）。
    """
    if label_ja:
        return (
            f'<span class="label-ja">{esc(label_ja)}</span>'
            f' <span class="dash">—</span> '
            f'<span class="slug">{esc(slug)}</span>'
        )
    return f'<span class="slug">{esc(slug)}</span>'


# コンテキストマップの関係（contexts[].up / dn の rel）と役割（roles / prRoles）の日本語
REL_JA: dict[str, str] = {
    "Customer-Supplier": "顧客と供給者",
    "Conformist": "順応者（相手に合わせる）",
    "Shared-Kernel": "共有カーネル",
    "ACL": "腐敗防止層（翻訳する）",
    "Partnership": "パートナーシップ",
    "Upstream-Downstream": "上流と下流",
    "Open-Host-Service": "公開ホストサービス",
    "Published-Language": "公表された言語",
    "Separate-Ways": "別々の道（連携しない）",
}
REL_SHORT: dict[str, str] = {
    "Customer-Supplier": "C/S",
    "Conformist": "CF",
    "Shared-Kernel": "SK",
    "ACL": "ACL",
    "Partnership": "P",
    "Upstream-Downstream": "U/D",
    "Open-Host-Service": "OHS",
    "Published-Language": "PL",
    "Separate-Ways": "SW",
}
ROLE_JA: dict[str, str] = {
    "U": "上流", "D": "下流", "S": "供給者", "C": "顧客", "OHS": "公開ホスト",
    "PL": "公表された言語", "ACL": "腐敗防止層", "CF": "順応者", "SK": "共有カーネル",
    "P": "パートナー",
}
SUBDOMAIN_JA: dict[str, str] = {
    "CORE_SUBDOMAIN": "中核", "CORE_DOMAIN": "中核",
    "SUPPORTING_SUBDOMAIN": "支援", "SUPPORTING_DOMAIN": "支援",
    "GENERIC_SUBDOMAIN": "汎用",
}
BC_TYPE_JA: dict[str, str] = {
    "FEATURE": "機能", "APPLICATION": "アプリケーション", "SYSTEM": "システム",
    "MICROSERVICE": "マイクロサービス",
}


def rel_label(rel: str) -> str:
    """`ACL` → `ACL（腐敗防止層（翻訳する））` のように英語と日本語を併記する。"""
    if not rel:
        return ""
    ja = REL_JA.get(rel)
    return f"{rel}（{ja}）" if ja else rel


def roles_label(roles) -> str:
    """`[D, ACL]` → `D 下流・ACL 腐敗防止層`。"""
    out = []
    for r in roles or []:
        r = str(r)
        ja = ROLE_JA.get(r)
        out.append(f"{r} {ja}" if ja else r)
    return "・".join(out)


def _bc_dep_items(deps: list[dict], labels: dict[str, str]) -> str:
    """BC カードの上流・下流の 1 行（相手の日本語名・関係・役割・注記）。"""
    if not deps:
        return "なし"
    parts = []
    for d in deps:
        ctx_name = str(d.get("ctx") or "?")
        ja = labels.get(ctx_name)
        who = f"{esc(ja)} <code>{esc(ctx_name)}</code>" if ja else f"<code>{esc(ctx_name)}</code>"
        bits = [who]
        if d.get("rel"):
            bits.append(f'<span class="rel-chip">{esc(rel_label(str(d["rel"])))}</span>')
        if d.get("roles"):
            bits.append(f'<span class="why">自分: {esc(roles_label(d["roles"]))}</span>')
        if d.get("prRoles"):
            bits.append(f'<span class="why">相手: {esc(roles_label(d["prRoles"]))}</span>')
        if d.get("note"):
            bits.append(f'<span class="why">— {esc(str(d["note"]))}</span>')
        parts.append(" ".join(bits))
    return "<br>".join(parts)


def render_bc_cards(cards: list[dict]) -> str:
    if not cards:
        return '<div class="todo-placeholder">TODO: フェーズ4完了後に追記</div>'
    labels = {c["slug"]: c.get("label_ja") or "" for c in cards}
    out = []
    for c in cards:
        desc_html = _render_markdown_prose(c.get("description") or "")
        intent_html = render_intent_blocks(c)
        lang_html = _render_bc_languages(c.get("languages_by_cat") or [], external=bool(c.get("external")))
        heading = _slug_heading(c.get("label_ja") or "", c["name"])
        heading += decided_by_badge(c.get("decided_by"), what="境界の切り方")
        chips: list[str] = []
        if c.get("external"):
            chips.append('<span class="bc-chip is-external" title="contexts[].external: 自社で変えられない外部システム・他社">外部システム</span>')
        if c.get("type"):
            t = c["type"]
            ja = BC_TYPE_JA.get(t)
            chips.append(f'<span class="bc-chip">種類: {esc(t)}{f"（{esc(ja)}）" if ja else ""}</span>')
        if c.get("sub"):
            st = c.get("sub_type") or ""
            st_ja = SUBDOMAIN_JA.get(st, "")
            cls = {"中核": " is-core", "支援": " is-supporting", "汎用": " is-generic"}.get(st_ja, "")
            sub_txt = f"サブドメイン: {esc(c['sub'])}"
            if st:
                sub_txt += f"（{esc(st_ja or st)}）"
            title = c.get("sub_vision") or ""
            chips.append(f'<span class="bc-chip{cls}" title="{esc(title)}">{sub_txt}</span>')
        chips_html = f'<div class="bc-chips">{"".join(chips)}</div>' if chips else ""
        vision_html = (
            f'<div class="bc-vision"><strong>ビジョン:</strong> {esc(c["vision"])}</div>'
            if c.get("vision") else ""
        )
        note_html = (
            f'<div class="bc-note"><strong>注記:</strong> {esc(c["note"]).replace(chr(10), "<br>")}</div>'
            if c.get("note") else ""
        )
        if c.get("up") is not None or c.get("dn") is not None:
            dep_html = (
                f'<div class="dep bc-deps"><div><strong>上流（受け取る相手）:</strong> '
                f'{_bc_dep_items(c.get("up") or [], labels)}</div>'
                f'<div><strong>下流（渡す相手）:</strong> {_bc_dep_items(c.get("dn") or [], labels)}</div></div>'
            )
        else:
            dep_html = (
                f'<div class="dep"><strong>UPSTREAM:</strong> {esc(c["upstream"])} · '
                f'<strong>DOWNSTREAM:</strong> {esc(c["downstream"])}</div>'
            )
        cls = "bc-card is-external" if c.get("external") else "bc-card"
        out.append(
            f'<div class="{cls}">\n'
            f'    <h3>{heading}</h3>\n'
            f"    {chips_html}\n"
            f"    {vision_html}\n"
            f"    {desc_html}\n"
            f"    {note_html}\n"
            f"    {dep_html}\n"
            f"    {intent_html}\n"
            f"    {lang_html}\n"
            f"  </div>"
        )
    return "\n  ".join(out)


def _render_bc_languages(
    languages_by_cat: list[tuple[str, list[tuple[str, str]]]], *, external: bool = False
) -> str:
    """BC カードの LANGUAGE をカテゴリ別タイプ表として描画する。

    各カテゴリごとに `日本語ラベル | 英語識別子` の 2 列表を出す。
    順序は LANG_CATEGORIES の宣言順（集約→VO→Actor→CMD→EVT→POL→QRY）。
    """
    if not languages_by_cat:
        return ""
    sections: list[str] = []
    for cat_label, rows in languages_by_cat:
        body_rows = "\n        ".join(
            f"<tr><td>{esc(jp)}</td><td class=\"code-cell\">{esc(en)}</td></tr>"
            for en, jp in rows
        )
        sections.append(
            f'<div class="lang-cat">\n'
            f"      <h4>{esc(cat_label)}</h4>\n"
            f'      <table class="lang-table">\n'
            f"        <thead><tr><th>日本語</th><th>英語</th></tr></thead>\n"
            f"        <tbody>\n        {body_rows}\n        </tbody>\n"
            f"      </table>\n"
            f"    </div>"
        )
    body = "\n    ".join(sections)
    return (
        '<div class="lang-section">\n'
        + (
            '      <div class="lang-section-label"><strong>相手の言葉</strong>'
            '（外部システムの呼び名。自社の言葉とは ACL などで対応づける）</div>\n'
            if external else
            '      <div class="lang-section-label"><strong>用語集</strong></div>\n'
        )
        + f"      {body}\n"
        f"    </div>"
    )


def render_intent_blocks(card: dict) -> str:
    """目的・背景・制約サブセクションを HTML として描画する共通関数。

    AGG カード・BC カードのいずれにも使う。3 項目すべてが空なら空文字を返す。
    """
    purpose = card.get("purpose", "") or ""
    background = card.get("background", "") or ""
    constraints = card.get("constraints", []) or []
    if not (purpose or background or constraints):
        return ""
    parts: list[str] = []
    if purpose:
        parts.append(
            f'<div class="purpose-section">'
            f"<strong>目的:</strong> {esc(purpose)}"
            f"</div>"
        )
    if background:
        parts.append(
            f'<div class="background-section">'
            f"<strong>背景:</strong> {esc(background)}"
            f"</div>"
        )
    if constraints:
        items = "\n      ".join(f"<li>{esc(x)}</li>" for x in constraints)
        parts.append(
            f'<div class="constraints-section">'
            f"<strong>制約:</strong>"
            f"<ul>\n      {items}\n    </ul>"
            f"</div>"
        )
    return "\n    ".join(parts)


def context_map_edges(cards: list[dict]) -> list[dict]:
    """`contexts[].up` / `dn` から、上流 → 下流の関係を 1 本ずつに畳み込む。

    A.dn に B、B.up に A の両方が書かれていれば 1 本にまとめる（双方向の宣言の重複を除く）。
    各辺: {up, dn, rels[], up_roles[], dn_roles[], notes[], sides{"up","dn"}}
    `sides` はどちら側の BC が宣言したか（片側だけの宣言を見分けるため）。
    相手が contexts[] に無い参照は捨てる。
    """
    known = {c["slug"] for c in cards}
    edges: dict[tuple[str, str], dict] = {}

    def _edge(up: str, dn: str) -> dict:
        e = edges.get((up, dn))
        if e is None:
            e = {"up": up, "dn": dn, "rels": [], "up_roles": [], "dn_roles": [],
                 "notes": [], "sides": set()}
            edges[(up, dn)] = e
        return e

    def _add(lst: list, items) -> None:
        for x in items or []:
            if x and x not in lst:
                lst.append(x)

    for c in cards:
        me = c["slug"]
        for d in c.get("dn") or []:
            other = str(d.get("ctx") or "")
            if other not in known or other == me:
                continue
            e = _edge(me, other)
            e["sides"].add("up")
            _add(e["rels"], [d.get("rel")])
            _add(e["up_roles"], d.get("roles"))
            _add(e["dn_roles"], d.get("prRoles"))
            _add(e["notes"], [d.get("note")])
        for d in c.get("up") or []:
            other = str(d.get("ctx") or "")
            if other not in known or other == me:
                continue
            e = _edge(other, me)
            e["sides"].add("dn")
            _add(e["rels"], [d.get("rel")])
            _add(e["dn_roles"], d.get("roles"))
            _add(e["up_roles"], d.get("prRoles"))
            _add(e["notes"], [d.get("note")])
    return list(edges.values())


def _context_map_layers(slugs: list[str], edges: list[dict]) -> dict[str, int]:
    """上流 → 下流の向きで層（行）を決める。

    層 = 上流からの最長距離。輪（A→B→A）は DFS の戻り辺を無視して切る。
    上流を持たない BC（外部の供給元など）は、いちばん近い下流の 1 つ上の層まで下げて、
    長い矢印が図を縦断しないようにする。
    """
    succ: dict[str, list[str]] = {s: [] for s in slugs}
    for e in edges:
        succ[e["up"]].append(e["dn"])
    # 輪を切る（DFS の戻り辺を除いた DAG）
    dag: dict[str, list[str]] = {s: [] for s in slugs}
    state: dict[str, int] = {}

    def dfs(u: str) -> None:
        state[u] = 1
        for v in succ[u]:
            if state.get(v) == 1:
                continue  # 戻り辺
            dag[u].append(v)
            if v not in state:
                dfs(v)
        state[u] = 2

    for s in slugs:
        if s not in state:
            dfs(s)
    preds: dict[str, list[str]] = {s: [] for s in slugs}
    for u, vs in dag.items():
        for v in vs:
            preds[v].append(u)
    layer: dict[str, int] = {}

    def depth(u: str, stack: tuple = ()) -> int:
        if u in layer:
            return layer[u]
        if u in stack:
            return 0
        d = 0
        for p in preds[u]:
            d = max(d, depth(p, stack + (u,)) + 1)
        layer[u] = d
        return d

    for s in slugs:
        depth(s)
    # 源（上流を持たない BC）を下流の近くへ下げる
    for _ in range(2):
        for s in slugs:
            if not preds[s] and dag[s]:
                layer[s] = max(layer[s], min(layer[v] for v in dag[s]) - 1)
    # 空いた層を詰める
    used = sorted(set(layer.values()))
    remap = {v: i for i, v in enumerate(used)}
    return {s: remap[layer[s]] for s in slugs}


def _text_w(text: str, size: float) -> float:
    """SVG 文字列のおおよその幅（全角 1em、半角 0.6em）。"""
    return sum(size if ord(ch) > 0x2E7F else size * 0.6 for ch in text)


def render_context_map(cards: list[dict]) -> str:
    """BC の関係を層状に並べた SVG（コンテキストマップ）として描画する。

    - 上流 → 下流の向きで層（行）を作り、同じ層の BC を横に並べる（縦一列にしない）
    - 矢印は上流から下流へ。ラベルに rel（英語の略称＋日本語）、両端に roles / prRoles
    - 外部の BC（contexts[].external）は破線の枠と「外部」の札
    - Separate-Ways は矢印なしの点線
    - 図の下に関係の一覧表（rel・役割・注記）を出す
    """
    if not cards:
        return ""
    slugs = [c["slug"] for c in cards]
    by_slug = {c["slug"]: c for c in cards}
    edges = context_map_edges(cards)
    layers = _context_map_layers(slugs, edges)

    rows: dict[int, list[str]] = {}
    for s in slugs:
        rows.setdefault(layers[s], []).append(s)
    n_rows = max(rows) + 1 if rows else 1

    box_w, box_h = 200, 58
    dummy_w = 36            # 層を 2 つ以上またぐ矢印の通り道（箱の間に場所を取る）
    gap_x, gap_y = 56, 112
    margin_x, margin_y = 30, 30

    # 2 層以上またぐ辺には、途中の層ごとに「通り道」の点を置く（箱を横切らないように）
    waypoints: dict[int, list[str]] = {}
    for i, e in enumerate(edges):
        lo, hi = sorted((layers[e["up"]], layers[e["dn"]]))
        pts = []
        for r in range(lo + 1, hi):
            did = f"__via{i}_{r}"
            rows.setdefault(r, []).append(did)
            pts.append(did)
        if layers[e["up"]] > layers[e["dn"]]:
            pts.reverse()
        waypoints[i] = pts

    def w_of(item: str) -> int:
        return dummy_w if item.startswith("__via") else box_w

    def row_width(items: list[str]) -> int:
        return sum(w_of(x) for x in items) + max(0, len(items) - 1) * gap_x

    width = max(560, margin_x * 2 + max(row_width(v) for v in rows.values()))

    # 並び順: 隣の層の位置の平均（重心法）で並べ替え、交差を減らす
    pos_x: dict[str, float] = {}   # 左端
    center: dict[str, float] = {}

    def place_row(r: int) -> None:
        items = rows.get(r, [])
        x = (width - row_width(items)) / 2
        for it in items:
            pos_x[it] = x
            center[it] = x + w_of(it) / 2
            x += w_of(it) + gap_x

    # 隣接（通り道を含む）: 各点の上の層・下の層の相手
    nbr_up: dict[str, list[str]] = {}
    nbr_dn: dict[str, list[str]] = {}
    for i, e in enumerate(edges):
        chain = [e["up"]] + waypoints[i] + [e["dn"]]
        if layers[e["up"]] > layers[e["dn"]]:
            chain = list(reversed(chain))  # 上の層 → 下の層の順に
        for a_, b_ in zip(chain, chain[1:]):
            nbr_dn.setdefault(a_, []).append(b_)
            nbr_up.setdefault(b_, []).append(a_)

    for r in range(n_rows):
        place_row(r)
    for _ in range(4):
        for r in range(1, n_rows):
            rows[r].sort(key=lambda it: (sum(center[x] for x in nbr_up.get(it, [])) / len(nbr_up[it]))
                         if nbr_up.get(it) else center[it])
            place_row(r)
        for r in range(n_rows - 2, -1, -1):
            rows[r].sort(key=lambda it: (sum(center[x] for x in nbr_dn.get(it, [])) / len(nbr_dn[it]))
                         if nbr_dn.get(it) else center[it])
            place_row(r)
    row_y = {r: margin_y + r * (box_h + gap_y) for r in range(n_rows)}
    pos_y = {s: row_y[layers[s]] for s in slugs}
    height = margin_y * 2 + n_rows * box_h + (n_rows - 1) * gap_y + 20

    # 各箱の上下の辺で、矢印の出入り位置を散らす
    out_edges: dict[str, list[int]] = {}
    in_edges: dict[str, list[int]] = {}

    def _first_hop_x(i: int, from_up: bool) -> float:
        e = edges[i]
        pts = waypoints[i]
        if from_up:
            return center[pts[0]] if pts else center[e["dn"]]
        return center[pts[-1]] if pts else center[e["up"]]

    for i, e in enumerate(edges):
        out_edges.setdefault(e["up"], []).append(i)
        in_edges.setdefault(e["dn"], []).append(i)
    for s_, es in out_edges.items():
        es.sort(key=lambda i: _first_hop_x(i, True))
    for s_, es in in_edges.items():
        es.sort(key=lambda i: _first_hop_x(i, False))

    def port(s_: str, i: int, lst: dict[str, list[int]]) -> float:
        es = lst.get(s_, [])
        k = es.index(i)
        return pos_x[s_] + box_w * (k + 1) / (len(es) + 1)

    def _curve(pts: list[tuple[float, float]]) -> str:
        """縦に進む点列を、各区間を縦向きの 3 次ベジェでつないだ path にする。"""
        d = f"M{pts[0][0]:.0f} {pts[0][1]:.0f}"
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            dy = (yb - ya) / 2
            d += f" C{xa:.0f} {ya + dy:.0f}, {xb:.0f} {yb - dy:.0f}, {xb:.0f} {yb:.0f}"
        return d

    lines_svg: list[str] = []
    labels_svg: list[str] = []
    for i, e in enumerate(edges):
        u, d = e["up"], e["dn"]
        x1 = port(u, i, out_edges)
        x2 = port(d, i, in_edges)
        separate = "Separate-Ways" in e["rels"]
        down = layers[d] > layers[u]
        if layers[d] != layers[u]:
            y1 = pos_y[u] + box_h if down else pos_y[u]
            y2 = (pos_y[d] - 2) if down else (pos_y[d] + box_h + 2)
            pts = [(x1, y1)]
            for k, wp in enumerate(waypoints[i]):
                # 通り道は、その層の箱の上端と下端の高さで 1 点ずつ（縦にまっすぐ抜ける）
                r = layers[u] + (k + 1) * (1 if down else -1)
                top, bottom = row_y[r], row_y[r] + box_h
                pts.append((center[wp], top if down else bottom))
                pts.append((center[wp], bottom if down else top))
            pts.append((x2, y2))
            path = _curve(pts)
            mid_a, mid_b = pts[0], pts[1]
        else:
            # 同じ層: 箱の下側を弧で回る
            y1 = pos_y[u] + box_h
            y2 = pos_y[d] + box_h
            path = f"M{x1:.0f} {y1} C{x1:.0f} {y1 + 60}, {x2:.0f} {y2 + 60}, {x2:.0f} {y2 + 2}"
            mid_a, mid_b = (x1, y1 + 45), (x2, y2 + 45)
        style = (
            'stroke="#90A4AE" stroke-width="2" stroke-dasharray="3 5" fill="none"'
            if separate else
            'stroke="#455A64" stroke-width="2" fill="none" marker-end="url(#cm-arr)"'
        )
        title = (
            f"{u} → {d}: " + " / ".join(rel_label(r) for r in e["rels"])
            + (f"｜{' / '.join(e['notes'])}" if e["notes"] else "")
        )
        lines_svg.append(f'<path class="cm-edge" d="{path}" {style}><title>{esc(title)}</title></path>')
        # 最初の区間の中ほどに関係（rel）のラベル
        mx = (mid_a[0] + mid_b[0]) / 2
        my = (mid_a[1] + mid_b[1]) / 2
        rel_txt = " + ".join(
            f"{REL_SHORT.get(r, r)} {REL_JA.get(r, '').split('（')[0]}".strip() for r in e["rels"]
        ) or "関係未記入"
        tw = _text_w(rel_txt, 11) + 12
        labels_svg.append(
            f'<g class="cm-rel"><title>{esc(title)}</title>'
            f'<rect x="{mx - tw / 2:.0f}" y="{my - 10:.0f}" width="{tw:.0f}" height="18" rx="9" '
            f'fill="#FFFFFF" stroke="#78909C" stroke-width="1"/>'
            f'<text x="{mx:.0f}" y="{my + 3:.0f}" text-anchor="middle" font-size="11" '
            f'font-weight="700" fill="#37474F">{esc(rel_txt)}</text></g>'
        )
        # 両端の役割
        if e["up_roles"]:
            labels_svg.append(
                f'<text class="cm-role" x="{x1 + 4:.0f}" y="{(y1 + 14) if down or layers[d] == layers[u] else (y1 - 6):.0f}" '
                f'font-size="10" fill="#546E7A">{esc("・".join(e["up_roles"]))}</text>'
            )
        if e["dn_roles"]:
            labels_svg.append(
                f'<text class="cm-role" x="{x2 + 4:.0f}" y="{(y2 - 6) if down else (y2 + 14):.0f}" '
                f'font-size="10" fill="#546E7A">{esc("・".join(e["dn_roles"]))}</text>'
            )

    boxes: list[str] = []
    for s in slugs:
        c = by_slug[s]
        x, y = pos_x[s], pos_y[s]
        ext = bool(c.get("external"))
        rect_style = (
            'fill="#FFFFFF" stroke="#78909C" stroke-width="2" stroke-dasharray="6 4"'
            if ext else 'fill="#CFD8DC" stroke="#37474F" stroke-width="2"'
        )
        ja = c.get("label_ja") or ""
        main = ja or s
        sub_line = s if ja else ""
        boxes.append(
            f'<g class="cm-box{" is-external" if ext else ""}">'
            f'<rect x="{x:.0f}" y="{y}" width="{box_w}" height="{box_h}" rx="8" {rect_style}/>'
            f'<text x="{x + box_w / 2:.0f}" y="{y + (24 if sub_line else 34)}" text-anchor="middle" '
            f'font-size="14" font-weight="700" fill="#263238">{esc(main)}</text>'
            + (f'<text x="{x + box_w / 2:.0f}" y="{y + 44}" text-anchor="middle" font-size="11" '
               f'fill="#607D8B" font-family="monospace">{esc(sub_line)}</text>' if sub_line else "")
            + (f'<rect x="{x + box_w - 40:.0f}" y="{y - 9}" width="40" height="18" rx="9" fill="#FFF3E0" '
               f'stroke="#E65100" stroke-width="1"/><text x="{x + box_w - 20:.0f}" y="{y + 4}" '
               f'text-anchor="middle" font-size="11" font-weight="700" fill="#E65100">外部</text>' if ext else "")
            + "</g>"
        )

    svg = (
        f'<svg class="context-map" viewBox="0 0 {width:.0f} {height:.0f}" width="100%" '
        f'style="max-width: {width:.0f}px; background: #FAFAFA; '
        f'border: 1px solid #CFD8DC; border-radius: 6px;" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="コンテキストマップ">\n'
        f"  <defs>\n"
        f'    <marker id="cm-arr" viewBox="0 0 10 10" refX="9" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M0 0L10 5L0 10z" fill="#455A64"/></marker>\n'
        f"  </defs>\n"
        f"  {' '.join(lines_svg)}\n"
        f"  {' '.join(boxes)}\n"
        f"  {' '.join(labels_svg)}\n"
        f"</svg>"
    )
    legend = (
        '<div class="cm-legend">矢印は <strong>上流 → 下流</strong>（モデル・データを渡す向き）。'
        "ラベルは関係の種類（rel）、矢印の両端の小さな文字は上流側・下流側の役割（roles）。"
        '<span class="cm-legend-ext">破線の箱</span> は外部システム（contexts[].external）、'
        "点線（矢印なし）は Separate-Ways（連携しない）。</div>"
    )

    rows_html: list[str] = []
    for e in edges:
        def _who(slug: str) -> str:
            ja = by_slug[slug].get("label_ja") or ""
            ext = ' <span class="bc-chip is-external">外部</span>' if by_slug[slug].get("external") else ""
            return (f"{esc(ja)} <code>{esc(slug)}</code>" if ja else f"<code>{esc(slug)}</code>") + ext
        one_side = ""
        if e["sides"] != {"up", "dn"}:
            side = "上流側" if "up" in e["sides"] else "下流側"
            one_side = f' <span class="why">（{side}だけに記入）</span>'
        rows_html.append(
            "<tr>"
            f"<td>{_who(e['up'])}</td><td>{_who(e['dn'])}</td>"
            f"<td>{'<br>'.join(esc(rel_label(r)) for r in e['rels']) or '—'}{one_side}</td>"
            f"<td>{esc(roles_label(e['up_roles'])) or '—'}</td>"
            f"<td>{esc(roles_label(e['dn_roles'])) or '—'}</td>"
            f"<td>{'<br>'.join(esc(n) for n in e['notes'])}</td>"
            "</tr>"
        )
    table = ""
    if rows_html:
        table = (
            '<table class="attr-table cm-rel-table">\n'
            "      <thead><tr><th>上流</th><th>下流</th><th>関係（rel）</th>"
            "<th>上流側の役割</th><th>下流側の役割</th><th>注記</th></tr></thead>\n"
            "      <tbody>\n        " + "\n        ".join(rows_html) + "\n      </tbody>\n"
            "    </table>"
        )
    return f"<h3>コンテキストマップ</h3>\n  {svg}\n  {legend}\n  {table}"


def _render_attr_table(rows: list[dict], header_class: str = "") -> str:
    """`aggregates[].attrs` / `events[].params` の共通属性表レンダリング。

    各行は dict（{name, type, required, note}）。空リストなら ""（呼び出し側で抑制）。
    """
    if not rows:
        return ""
    body = "\n        ".join(
        f"<tr>"
        f"<td class=\"code-cell\">{esc(r.get('name', ''))}</td>"
        f"<td class=\"code-cell\">{esc(str(r.get('type', '')))}</td>"
        f"<td>{'✓' if r.get('required') else ''}</td>"
        f"<td>{esc(r.get('note', '') or '')}</td>"
        f"</tr>"
        for r in rows
    )
    cls = f'attr-table {header_class}'.strip()
    return (
        f'<table class="{cls}">\n'
        f"      <thead><tr><th>属性</th><th>型</th><th>必須</th><th>備考</th></tr></thead>\n"
        f"      <tbody>\n        {body}\n      </tbody>\n"
        f"    </table>"
    )


def _render_state_diagram(agg: dict, glossary_index: dict[str, str]) -> str:
    """AGG の states / transitions から Mermaid stateDiagram-v2 ブロックを生成する。

    Mermaid 構文:
        stateDiagram-v2
            state "計算済み" as CALCULATED
            CALCULATED --> CONSUMED : PlaceOrder
            CALCULATED --> EXPIRED : ExpireQuote

    transitions が無い AGG は空文字を返す（HTML 側で何も描画されない）。
    v10: `transitions[].from` の配列（どの状態からでも同じ CMD で移る）は from ごとに 1 本ずつ描く。
    `aggregates[].initial`（範囲外で生まれる集約の初期状態）は `[*] --> 初期状態` で描く。
    状態のラベルは `lang.states` の `Agg.STATE` を優先して引く。
    """
    transitions = agg.get("transitions") or []
    states = agg.get("states") or []
    if not transitions:
        return ""
    agg_name = agg.get("name") or ""

    lines: list[str] = ["stateDiagram-v2"]

    def _decl(s_name: str) -> None:
        label = state_label(agg_name, s_name, glossary_index)
        # ラベル/識別子は信頼できない DML 由来。esc() で HTML エスケープし、
        # <pre class="mermaid"> からの要素脱出（</pre> 注入による stored XSS）を防ぐ
        lines.append(f'    state "{esc(label)}" as {esc(s_name)}')
        declared.add(s_name)

    # 状態に日本語ラベルを与える
    declared: set[str] = set()
    for s in states:
        _decl(str(s))

    initial = str(agg.get("initial") or "").strip()
    if initial:
        if initial not in declared:
            _decl(initial)
        lines.append(f"    [*] --> {esc(initial)}")

    # 遷移行（from -> to : via）
    for t in transitions:
        if not isinstance(t, dict):
            continue
        froms = [str(x) for x in from_states(t)]
        targets = as_state_list(t.get("to"))
        via = str(t.get("via", "")).strip()
        if not froms or not targets:
            continue
        for frm in froms:
            for tgt in targets:
                for needed in (frm, tgt):
                    if needed and needed not in declared:
                        _decl(needed)
                if via:
                    via_jp = localize(via, glossary_index)
                    via_label = via_jp if via_jp and via_jp != via else via
                    lines.append(f"    {esc(frm)} --> {esc(tgt)} : {esc(via_label)}")
                else:
                    lines.append(f"    {esc(frm)} --> {esc(tgt)}")

    return (
        '<div class="state-diagram">\n'
        '      <div class="state-diagram-label">状態遷移図</div>\n'
        '      <pre class="mermaid">\n' + "\n".join(lines) + "\n      </pre>\n"
        "    </div>"
    )


def render_agg_cards_from_dml(
    model: dict, glossary_index: dict[str, str]
) -> str:
    """DML `aggregates[]` から集約カードを描画する（旧 Zod ブロックは廃止）。

    各カード: コンテキスト · 関連シナリオ → 目的/背景/制約 → 属性表 → 状態/状態遷移 →
    不変条件（scenarios[].rules を agg 一致で集約）→ エラーケース（scenarios[].errs を agg 一致で集約）
    → イベントごとのペイロード表（events[].params）。
    """
    enriched = aggregates_from_dml(model)
    if not enriched:
        return '<div class="todo-placeholder">TODO: DML に aggregates[] 未記述</div>'

    out: list[str] = []
    for a in enriched:
        rel = "・".join(f"`{n}`" for n in a["related_scenarios"]) or "—"
        meta = (
            f'<div class="dep"><strong>コンテキスト:</strong> '
            f'<code>{esc(a["ctx"])}</code> · '
            f'<strong>関連シナリオ:</strong> {esc(rel)}</div>'
        )
        intent_html = render_intent_blocks({
            "purpose": a["purpose"],
            "background": a["background"],
            "constraints": a["constraints"],
        })

        attr_html = _render_attr_table(a["attrs"])
        if not attr_html:
            attr_html = (
                '<div class="agg-subsection"><em style="color:#90A4AE;">'
                "属性未記述（DML aggregates[].attrs[] 追記）</em></div>"
            )

        def _state_label(state: str, _agg: str = a["name"]) -> str:
            """状態を「日本語 (CODE)」形式に整形（日本語名を左、英語名を右に）。"""
            jp = state_label(_agg, state, glossary_index)
            if jp and jp != state:
                return f'{esc(jp)} <code class="state-code">{esc(state)}</code>'
            return f'<code>{esc(state)}</code>'

        state_diagram_html = _render_state_diagram(a, glossary_index)

        states_html = ""
        if a["states"]:
            states_html = (
                '<div class="agg-subsection"><strong>状態:</strong> '
                + " → ".join(_state_label(s) for s in a["states"])
                + "</div>"
            )
        if a.get("initial"):
            states_html += (
                '<div class="agg-subsection"><strong>初期状態:</strong> '
                + _state_label(str(a["initial"]))
                + ' <span class="why">（モデルの範囲外で生まれる集約。この状態から始まる）</span></div>'
            )

        transitions_html = ""
        if a["transitions"]:
            items = []
            for t in a["transitions"]:
                frm_html = " | ".join(_state_label(str(x)) for x in from_states(t)) or "?"
                to = t.get("to", "")
                to_html = (
                    " | ".join(_state_label(str(x)) for x in to)
                    if isinstance(to, list) else _state_label(str(to))
                )
                via = esc(str(t.get("via", "")))
                via_jp = esc(localize(str(t.get("via", "")), glossary_index))
                when = t.get("when") or t.get("note") or ""
                when_html = f' <span class="why">（{esc(when)}）</span>' if when else ""
                via_label = f"<code>{via}</code>" + (
                    f" <span class=\"why\">({via_jp})</span>" if via_jp and via_jp != via else ""
                )
                items.append(
                    f"<li>{frm_html} → {to_html} via {via_label}{when_html}</li>"
                )
            transitions_html = (
                '<details class="agg-subsection transitions-details">'
                '<summary><strong>状態遷移（詳細）</strong> '
                '<span class="why">— POL / when 補足を含む</span></summary>'
                f"<ul>\n      " + "\n      ".join(items) + "\n    </ul></details>"
            )

        inv_html = ""
        if a["invariants"]:
            items = []
            for r in a["invariants"]:
                base = esc(r.get("rule", ""))
                why = r.get("why") or ""
                why_html = f' <span class="why">— {esc(why)}</span>' if why else ""
                items.append(f"<li>{base}{why_html}</li>")
            inv_html = (
                '<div class="inv-section"><strong>✓ 不変条件:</strong>'
                f"<ul>\n      " + "\n      ".join(items) + "\n    </ul></div>"
            )

        err_html = ""
        if a["errors"]:
            items = []
            for e in a["errors"]:
                err = esc(e.get("err", ""))
                cond = esc(e.get("cond", ""))
                when = e.get("when") or e.get("note") or ""
                when_html = f' <span class="why">（{esc(when)}）</span>' if when else ""
                items.append(
                    f'<li><code class="err-code">{err}</code>: {cond}{when_html}</li>'
                )
            err_html = (
                '<div class="err-section"><strong>⚠ エラーケース:</strong>'
                f"<ul>\n      " + "\n      ".join(items) + "\n    </ul></div>"
            )

        events_html = ""
        if a["events"]:
            parts = []
            for ev in a["events"]:
                name = ev.get("name", "")
                name_jp = localize(name, glossary_index)
                title = esc(name) + (
                    f" <span class=\"why\">({esc(name_jp)})</span>"
                    if name_jp and name_jp != name else ""
                )
                params_html = _render_attr_table(
                    ev.get("params") or [], header_class="payload-table"
                )
                if not params_html:
                    params_html = (
                        '<div class="agg-subsection"><em style="color:#90A4AE;">'
                        "ペイロード未記述（params[] 追記）</em></div>"
                    )
                note = ev.get("note") or ""
                note_html = (
                    f'<div class="agg-subsection" style="margin-top:4px;color:#455A64;">'
                    f"{esc(note)}</div>" if note else ""
                )
                parts.append(
                    f'<div class="agg-event">\n'
                    f"      <h4>{title}</h4>\n"
                    f"      {note_html}\n"
                    f"      {params_html}\n"
                    f"    </div>"
                )
            events_html = (
                '<div class="agg-events">\n'
                "    <strong>イベントペイロード:</strong>\n    "
                + "\n    ".join(parts)
                + "\n  </div>"
            )

        sections = [
            meta, intent_html, attr_html, states_html,
            state_diagram_html, transitions_html, inv_html, err_html, events_html,
        ]
        agg_label_ja = glossary_index.get(a["name"], "")
        heading = _slug_heading(agg_label_ja if agg_label_ja != a["name"] else "", a["name"])
        heading += decided_by_badge(a.get("decided_by"), what="集約の切り方")
        out.append(
            f'<div class="bc-card">\n'
            f'    <h3>{heading}</h3>\n'
            "    " + "\n    ".join(s for s in sections if s)
            + "\n  </div>"
        )
    return "\n  ".join(out)


def render_decisions(model: dict, glossary_index: dict[str, str]) -> str:
    """DML `decisions[]` から意思決定ログを描画する。

    各カード: トピック・採用 ・影響要素 / 各オプション（採用 ✓ 緑 ／ 不採用 灰・取り消し線）。
    decisions[] が空なら "" を返し、呼び出し側で見出しごと抑制する。
    """
    decisions = (model or {}).get("decisions") or []
    if not decisions:
        return ""
    out: list[str] = []
    for d in decisions:
        did = esc(d.get("id", ""))
        topic = esc(d.get("topic", ""))
        chosen = d.get("chosen", "")
        options = d.get("options") or []
        # chosen に対応する option を引き、label があれば「label (name)」形式で見出しに反映
        chosen_label = ""
        for opt in options:
            if opt.get("name") == chosen:
                chosen_label = opt.get("label") or ""
                break
        chosen_html = (
            f'<code>{esc(chosen_label)}</code> <code class="opt-id">({esc(str(chosen))})</code>'
            if chosen_label else f'<code>{esc(str(chosen))}</code>'
        )
        affects = d.get("affects") or []
        affects_html = ""
        if affects:
            chips = " ".join(
                f"<code>{esc(localize(str(a), glossary_index))}</code>"
                for a in affects
            )
            affects_html = f" · <strong>影響:</strong> {chips}"
        opts_html_parts: list[str] = []
        for opt in options:
            name = opt.get("name", "")
            label = opt.get("label") or ""
            adopted = opt.get("adopted")
            if adopted is None:
                adopted = (name == chosen)
            cls = "adopted" if adopted else "rejected"
            if adopted:
                reason = opt.get("why") or ""
                marker = "✓ "
                reason_html = (
                    f'<span class="opt-why">{esc(reason)}</span>' if reason else ""
                )
            else:
                reason = opt.get("why_not") or opt.get("why") or ""
                marker = ""
                reason_html = (
                    f'<span class="opt-why-not">{esc(reason)}</span>' if reason else ""
                )
            # label があれば日本語ラベルを左、英語識別子をその右の括弧書きに
            if label:
                name_html = (
                    f'<span class="opt-name">{marker}{esc(label)}'
                    f' <span class="opt-id">({esc(name)})</span></span>'
                )
            else:
                name_html = f'<span class="opt-name">{marker}{esc(name)}</span>'
            opts_html_parts.append(
                f'<div class="opt {cls}">'
                f'{name_html}'
                f"{reason_html}"
                f"</div>"
            )
        opts_html = "\n      ".join(opts_html_parts)
        note = d.get("note") or ""
        note_html = (
            f'<div class="decision-note">{esc(note)}</div>' if note else ""
        )
        by = d.get("decided_by")
        by_html = ""
        if by == "ai-assumed":
            by_html = ' <span class="ai-badge" title="AI が仮に置いた値です。本人の確認が必要です">仮置き（要確認）</span>'
        elif by == "ai-persona":
            by_html = ' <span class="ai-badge" title="自動実行で AI が顧客像に沿って選びました。本人の確認が必要です">AI が選択（要確認）</span>'
        elif by == "ai-default":
            by_html = ' <span class="ai-badge is-default" title="「おまかせ」で AI が選びました">AI が選択（おまかせ）</span>'
        out.append(
            f'<div class="decision-card">\n'
            f'    <h3>{did}. {topic}{by_html}</h3>\n'
            f'    <div class="dep"><strong>採用:</strong> '
            f'{chosen_html}{affects_html}</div>\n'
            f'    <div class="decision-options">\n      {opts_html}\n    </div>\n'
            f"    {note_html}\n"
            f"  </div>"
        )
    return "\n  ".join(out)


def _ident_html(identifier: str, glossary_index: dict[str, str]) -> str:
    """識別子を「日本語 <code>English</code>」で出す（ラベルが無ければ code だけ）。"""
    if not identifier:
        return ""
    ja = localize(identifier, glossary_index)
    if ja and ja != identifier:
        return f'{esc(ja)} <code class="opt-id">{esc(identifier)}</code>'
    return f"<code>{esc(identifier)}</code>"


def _trigger_html(pol: dict, glossary_index: dict[str, str]) -> str:
    """POLICY のきっかけ（trg / trgs と mode）の 1 行。"""
    if pol.get("trg"):
        return _ident_html(str(pol["trg"]), glossary_index)
    trgs = pol.get("trgs") if isinstance(pol.get("trgs"), dict) else None
    if not trgs:
        return "—"
    evts = [str(e) for e in trgs.get("evts") or []]
    mode = str(trgs.get("mode") or "all")
    joined = " と ".join(_ident_html(e, glossary_index) for e in evts)
    if mode in TRGS_ANY_MODES:
        joined = " か ".join(_ident_html(e, glossary_index) for e in evts)
        return f'{joined} <span class="rel-chip">OR どれか 1 つで起動</span>'
    return f'{joined} <span class="rel-chip">Σ 全部そろったら起動</span>'


def _rules_html(rules) -> str:
    items = []
    for r in rules or []:
        if not isinstance(r, dict):
            continue
        why = r.get("why") or ""
        items.append(
            f"<li>{esc(r.get('rule', ''))}"
            + (f' <span class="why">— {esc(why)}</span>' if why else "")
            + "</li>"
        )
    if not items:
        return ""
    return "<ul>" + "".join(items) + "</ul>"


def render_policy_cards(model: dict, glossary_index: dict[str, str]) -> str:
    """`policies[]` を 1 枚ずつのカードにする（きっかけ・命令・期限 ⏱・前提・ガード・AI の印）。"""
    pols = [p for p in (model or {}).get("policies") or [] if isinstance(p, dict)]
    if not pols:
        return '<div class="todo-placeholder">自動処理（policies[]）はまだありません</div>'
    out: list[str] = []
    for p in pols:
        name = str(p.get("name") or "")
        ja = localize(name, glossary_index)
        heading = _slug_heading(ja if ja != name else "", name)
        heading += decided_by_badge(p.get("decided_by"), what="この自動処理")
        rows: list[str] = [
            f'<div><strong>きっかけ:</strong> {_trigger_html(p, glossary_index)}</div>'
        ]
        act = []
        if p.get("cmd"):
            act.append(_ident_html(str(p["cmd"]), glossary_index))
        if p.get("evt"):
            act.append("→ " + _ident_html(str(p["evt"]), glossary_index))
        if act:
            agg = f' <span class="why">（集約 {_ident_html(str(p["agg"]), glossary_index)}）</span>' if p.get("agg") else ""
            rows.append(f'<div><strong>すること:</strong> {" ".join(act)}{agg}</div>')
        elif not p.get("cmd"):
            rows.append('<div><strong>すること:</strong> <span class="why">通知などの副作用のみ（命令なし）</span></div>')
        if p.get("qry"):
            rows.append(f'<div><strong>参照:</strong> {_ident_html(str(p["qry"]), glossary_index)}</div>')
        if p.get("bulk"):
            rows.append('<div><strong>一括:</strong> 対象ごとに × N 回</div>')
        badges = policy_time_badges(p, glossary_index)
        if badges:
            rows.append(f'<div class="card-badges">{badges_html(badges)}</div>')
        timer = p.get("timer") if isinstance(p.get("timer"), dict) else None
        if timer and timer.get("note"):
            rows.append(f'<div class="why">⏱ {esc(timer["note"])}</div>')
        req = requires_text(p.get("requires"), glossary_index, instances=instances_of(model))
        if req:
            rows.append(f'<div class="req-line"><strong>前提:</strong> {esc(req)}'
                        ' <span class="why">（満たさないときは起動しない）</span></div>')
        rules = _rules_html(p.get("rules"))
        if rules:
            rows.append(f'<div class="constraints-section"><strong>ガード（いつ起動する・しない）:</strong>{rules}</div>')
        if p.get("note"):
            rows.append(f'<div class="decision-note">{esc(p["note"])}</div>')
        ctx = f' <code class="ctx-code">{esc(p.get("ctx", ""))}</code>' if p.get("ctx") else ""
        out.append(
            f'<div class="bc-card policy-card">\n'
            f'    <h3><span class="h3-main">{heading}</span>{ctx}</h3>\n    '
            + "\n    ".join(rows)
            + "\n  </div>"
        )
    return "\n  ".join(out)


def render_scenario_cards(model: dict, glossary_index: dict[str, str]) -> str:
    """`scenarios[]` を 1 枚ずつのカードにする（分岐・期限 ⏱・前提・行き先・AI の印）。

    rules / errs は §7 集約カードに出るので、ここでは件数だけ添える。"""
    scs = [s for s in (model or {}).get("scenarios") or [] if isinstance(s, dict)]
    if not scs:
        return ""
    out: list[str] = []
    for sc in scs:
        name = str(sc.get("name") or "")
        heading = f'<span class="label-ja">{esc(name)}</span>'
        if sc.get("pivotal"):
            heading += ' <span class="nb nb-pivotal">⭐ 節目</span>'
        heading += decided_by_badge(sc.get("decided_by"), what="このシナリオ")
        rows: list[str] = []
        who = []
        if sc.get("actor"):
            who.append(f'<strong>だれが:</strong> {_ident_html(str(sc["actor"]), glossary_index)}')
        if sc.get("cmd"):
            who.append(f'<strong>命令:</strong> {_ident_html(str(sc["cmd"]), glossary_index)}')
        if sc.get("agg"):
            who.append(f'<strong>集約:</strong> {_ident_html(str(sc["agg"]), glossary_index)}')
        if who:
            rows.append("<div>" + " · ".join(who) + "</div>")
        req = requires_text(sc.get("requires"), glossary_index, instances=instances_of(model))
        if req:
            rows.append(f'<div class="req-line"><strong>前提:</strong> {esc(req)}'
                        ' <span class="why">（満たさないときは断る）</span></div>')
        if sc.get("evt"):
            rows.append(f'<div><strong>起きること:</strong> {_ident_html(str(sc["evt"]), glossary_index)}</div>')
        brs = [b for b in sc.get("brs") or [] if isinstance(b, dict)]
        if brs:
            mode = str(sc.get("brMode") or "exclusive")
            mode_ja = {"exclusive": "どれか 1 つ（X）", "concurrent": "全部同時に（+）",
                       "inclusive": "当てはまるものすべて（O）"}.get(mode, mode)
            items = []
            for br in brs:
                bits = []
                if br.get("cond"):
                    bits.append(f'<span class="br-cond">{esc(br["cond"])}</span>')
                if br.get("evt"):
                    bits.append("→ " + _ident_html(str(br["evt"]), glossary_index))
                if br.get("err"):
                    bits.append(f'→ <code class="err-code">{esc(br["err"])}</code>')
                bb = branch_badges(br, glossary_index, instances_of(model))
                if bb:
                    bits.append(badges_html(bb))
                tos = as_state_list(br.get("to"))
                if tos:
                    bits.append('<span class="why">状態 → '
                                + "／".join(esc(state_label(sc.get("agg"), t, glossary_index)) for t in tos)
                                + "</span>")
                if br.get("next"):
                    bits.append(f'<span class="why">次: {esc(br["next"])}</span>')
                if br.get("terminal"):
                    bits.append(f'<span class="why">この分岐で「{esc(br["terminal"])}」の流れが終わる</span>')
                if br.get("note"):
                    bits.append(f'<span class="why">— {esc(br["note"])}</span>')
                bits.append(decided_by_badge(br.get("decided_by"), what="この分岐の値"))
                items.append("<li>" + " ".join(b for b in bits if b) + "</li>")
            rows.append(f'<div><strong>分岐（{esc(mode_ja)}）:</strong><ul>{"".join(items)}</ul></div>')
        nxt = sc.get("next")
        if isinstance(nxt, str) and nxt:
            rows.append(f'<div class="why">次: {esc(nxt)}</div>')
        elif isinstance(nxt, dict) and nxt:
            rows.append('<div class="why">次（流れごと）: '
                        + " · ".join(f"{esc(k)} → {esc(v)}" for k, v in nxt.items()) + "</div>")
        n_rules = len(sc.get("rules") or [])
        n_errs = len(sc.get("errs") or [])
        if n_rules or n_errs:
            rows.append(f'<div class="why">決まり {n_rules} 件・エラー {n_errs} 件（§7 集約カード）</div>')
        if sc.get("note"):
            rows.append(f'<div class="decision-note">{esc(sc["note"])}</div>')
        ctx = f' <code class="ctx-code">{esc(sc.get("ctx", ""))}</code>' if sc.get("ctx") else ""
        out.append(
            f'<div class="bc-card scenario-detail-card">\n'
            f'    <h3><span class="h3-main">{heading}</span>{ctx}</h3>\n    '
            + "\n    ".join(rows)
            + "\n  </div>"
        )
    return "\n  ".join(out)


CHECK_OVERALL_JA: dict[str, tuple[str, str]] = {
    "verified": ("網羅して違反なし", "ok"),
    "bounded": ("決めた手数まで網羅（打ち切り・保証ではない）", "partial"),
    "counterexample": ("反例あり", "ng"),
    "incomplete": ("確かめきれていない", "partial"),
    "error": ("検査の実行に失敗", "ng"),
}


def _cond_text(cond, glossary_index: dict[str, str]) -> str:
    """stateCondition 1 つを「支払が 支払済」の形に（every は「すべての…が」、none は「どの…も … でない」）。"""
    if not isinstance(cond, dict):
        return ""
    agg = str(cond.get("agg") or "")
    states = cond.get("in") or []
    if isinstance(states, str):
        states = [states]
    st = "／".join(state_label(agg, s, glossary_index) for s in states)
    if cond.get("none") is True:
        return f"どの{localize(agg, glossary_index)}も {st} でない"
    if cond.get("every") is True:
        return f"すべての{localize(agg, glossary_index)}が {st}"
    return f"{localize(agg, glossary_index)}が {st}"


def _check_result_class(result: str) -> str:
    r = (result or "").lower()
    if r in ("ok", "pass", "passed", "verified", "holds", "satisfied"):
        return "ok"
    if r in ("counterexample", "violated", "fail", "failed", "ng"):
        return "ng"
    return "partial"


def render_invariants(
    model: dict | None,
    glossary_index: dict[str, str],
    check_result: dict | None = None,
    check_path: str = "",
    check_error: str = "",
) -> str:
    """`invariants[]`（集約をまたぐ決まり）と、モデル検査の結果要約を描画する。

    safety は「同時に成り立ってはならない」、liveness は「〜なら、いずれ〜」と日本語で書く。
    検査の結果は `dist/verify/<session>.check.json` を読めたときだけ出し、無ければ「未検査」。
    """
    invs = [i for i in (model or {}).get("invariants") or [] if isinstance(i, dict)]
    # --- 検査結果の帯 ---
    per_inv: dict[str, dict] = {}
    if check_result is not None:
        overall = str(check_result.get("overall") or "")
        ja, cls = CHECK_OVERALL_JA.get(overall, (overall or "不明", "partial"))
        at = check_result.get("checked_at") or ""
        summary = check_result.get("summary") or ""
        # 前提つきの結果（--fuse-human など）は、見出しにも前提つきと出す
        assumptions = [str(a) for a in check_result.get("assumptions") or [] if a]
        if assumptions and overall in ("verified", "bounded", "incomplete"):
            ja += "（前提つき）"
        banner = (
            f'<div class="check-banner is-{cls}"><strong>モデル検査: {esc(ja)}</strong>'
            + (f' <span class="why">（{esc(at)}）</span>' if at else "")
            + (f'<div class="check-summary">{esc(summary)}</div>' if summary else "")
            + "".join(f'<div class="why">前提: {esc(a)}</div>' for a in assumptions)
            + (f'<div class="why">結果ファイル: <code>{esc(check_path)}</code></div>' if check_path else "")
            + "</div>"
        )
        for r in check_result.get("invariants") or []:
            if isinstance(r, dict) and r.get("name"):
                per_inv[str(r["name"])] = r
    elif check_error:
        banner = (
            f'<div class="check-banner is-partial"><strong>モデル検査: 結果を読めません</strong>'
            f'<div class="why">{esc(check_error)}</div></div>'
        )
    else:
        hint = f"（<code>{esc(check_path)}</code> がありません）" if check_path else ""
        banner = (
            '<div class="check-banner is-none"><strong>モデル検査: 未検査</strong> '
            f'<span class="why">{hint} <code>dmlctl quint &lt;file&gt; --check</code> で検査できます</span></div>'
        )
    if not invs:
        body = ('<div class="todo-placeholder">集約をまたぐ決まり（invariants[]）はまだありません。'
                "フェーズ 5 で「同時に起きてはいけない組み合わせ」「〜なら必ず〜になる」を書くと、ここに出ます</div>")
        return banner + "\n  " + body
    cards: list[str] = []
    for inv in invs:
        name = str(inv.get("name") or "")
        kind = inv.get("kind")
        if kind == "safety":
            conds = [c for c in (_cond_text(x, glossary_index) for x in inv.get("never") or []) if c]
            kind_html = '<span class="inv-kind is-safety">安全性（safety）</span>'
            # 同じ条件を 2 回以上書くのは「別々の 2 件が同時に」（aggregates[].instances）。S1 の OnePromotionPerSlot
            counted: dict[str, int] = {}
            for c in conds:
                counted[c] = counted.get(c, 0) + 1
            stmt = (" かつ ".join(f"「{esc(c)}」" + (f"が {n} 件同時に" if n > 1 else "") for c, n in counted.items())
                    + ' — <strong>この組み合わせが同時に成り立ってはならない</strong>')
        elif kind == "liveness":
            w = _cond_text(inv.get("when"), glossary_index)
            ev = _cond_text(inv.get("eventually"), glossary_index)
            kind_html = '<span class="inv-kind is-liveness">いずれ必ず（liveness）</span>'
            stmt = f"「{esc(w)}」なら、<strong>いずれ</strong>「{esc(ev)}」になる"
        else:
            kind_html = f'<span class="inv-kind">{esc(str(kind or "?"))}</span>'
            stmt = ""
        res = per_inv.get(name)
        if res:
            raw = str(res.get("result") or "")
            rc = CHECK_OVERALL_JA.get(raw, ("", _check_result_class(raw)))[1]
            shown = f"{CHECK_OVERALL_JA[raw][0]}（{raw}）" if raw in CHECK_OVERALL_JA else raw
            res_html = (f'<div class="check-line is-{rc}"><strong>検査:</strong> {esc(shown)}'
                        + (f' — {esc(str(res.get("detail") or ""))}' if res.get("detail") else "")
                        + "</div>")
            sl = res.get("slice")
            if isinstance(sl, dict) and sl.get("text"):  # 不変条件ごとの切り出し（dml_to_quint の Slicer）
                res_html += f'<div class="why">{esc(str(sl["text"]))}</div>'

        elif check_result is not None:
            res_html = '<div class="check-line is-partial"><strong>検査:</strong> 結果ファイルにこの決まりがありません</div>'
        else:
            res_html = '<div class="check-line is-none"><strong>検査:</strong> 未検査</div>'
        note = inv.get("note") or ""
        cards.append(
            f'<div class="bc-card invariant-card">\n'
            f'    <h3><span class="h3-main"><span class="slug">{esc(name)}</span> {kind_html}'
            f'{decided_by_badge(inv.get("decided_by"), what="この決まりの選び方")}</span></h3>\n'
            f'    <div class="inv-statement">{stmt}</div>\n'
            + (f'    <div class="decision-note">{esc(note)}</div>\n' if note else "")
            + f"    {res_html}\n"
            f"  </div>"
        )
    return banner + "\n  " + "\n  ".join(cards)


def load_check_result(session_stem: str, out_dir: Path | None = None) -> tuple[dict | None, str, str]:
    """モデル検査の結果要約 `dist/verify/<session>.check.json` を探して読む。

    探す場所: `<out_dir>/../verify/`（既定の out_dir なら dist/verify/）→ リポジトリの dist/verify/。
    返り値: (結果 dict or None, 表示用パス, 読めなかった理由)。ファイルが無ければ (None, 既定のパス, "")。
    想定する形は RENDER_SPEC.md「モデル検査の結果ファイル」。
    """
    import json

    candidates: list[Path] = []
    if out_dir is not None:
        candidates.append(Path(out_dir).parent / "verify" / f"{session_stem}.check.json")
    candidates.append(PROJECT_ROOT / "dist" / "verify" / f"{session_stem}.check.json")
    seen: set[Path] = set()
    for cand in candidates:
        try:
            key = cand.resolve()
        except OSError:
            key = cand
        if key in seen:
            continue
        seen.add(key)
        if not cand.is_file():
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return None, _display_path(cand), f"{_display_path(cand)} を JSON として読めません: {e}"
        if not isinstance(data, dict):
            return None, _display_path(cand), f"{_display_path(cand)} の中身が object ではありません"
        return data, _display_path(cand), ""
    return None, _display_path(candidates[0]), ""


def render_qry_cards(qrys: list[dict]) -> str:
    """`queries[]`（旧 .md §9）をリードモデルカードとして描画。

    新スキーマでは name/ctx/purpose/users/sources/formula を持つ。
    """
    if not qrys:
        return '<div class="todo-placeholder">TODO: フェーズ4〜5完了後に追記</div>'
    out = []
    for q in qrys:
        name = q.get("name") or ""
        ctx = q.get("ctx") or ""
        purpose = q.get("purpose") or ""
        users = q.get("users") or ""
        sources_raw = q.get("sources") or []
        if isinstance(sources_raw, list):
            sources = " · ".join(str(s) for s in sources_raw if s)
        else:
            sources = str(sources_raw)
        formula = q.get("formula") or ""
        ctx_html = f' <code style="font-size: 0.75rem; color: #607D8B;">{esc(ctx)}</code>' if ctx else ""
        out.append(
            f'<div class="bc-card" style="border-left: 4px solid #2E7D32;">\n'
            f'    <h3 style="color: #2E7D32;">{esc(name)}{ctx_html}</h3>\n'
            f'    <p style="font-size: 0.875rem; color: #455A64; margin: 4px 0;"><strong>利用者:</strong> {esc(users)}</p>\n'
            f'    <p style="font-size: 0.875rem; color: #455A64; margin: 4px 0;"><strong>目的:</strong> {esc(purpose)}</p>\n'
            f'    <p style="font-size: 0.875rem; color: #455A64; margin: 4px 0;"><strong>ソース:</strong> {esc(sources)}</p>\n'
            f'    <p style="font-size: 0.875rem; color: #455A64; margin: 4px 0;"><strong>算出:</strong> {esc(formula)}</p>\n'
            f"  </div>"
        )
    return "\n  ".join(out)


def render_questions(questions: list[dict]) -> str:
    """`questions[]`（旧 .md §5）をオープン/クローズで色分け描画する。

    新スキーマ: { id, topic, why, status: open|closed, decision_id? }。
    旧 MD の番号 Q{n} 表記を維持するため id をそのまま使う（先頭が Q なら除去して表示）。
    """
    if not questions:
        return '<div class="todo-placeholder">未確認事項なし</div>'

    open_qs = [q for q in questions if q.get("status") != "closed"]
    closed_qs = [q for q in questions if q.get("status") == "closed"]

    parts: list[str] = []
    if not open_qs and closed_qs:
        parts.append(
            '<p style="color: #2E7D32; font-weight: 600;">✅ すべて解決済み</p>'
        )

    def _label(q: dict) -> str:
        qid = str(q.get("id") or "")
        return f"Q{qid[1:]}" if qid.startswith("Q") and qid[1:].isdigit() else qid

    def _body(q: dict) -> str:
        topic = q.get("topic") or ""
        why = q.get("why") or ""
        if topic and why:
            return f"{topic} — {why}"
        return topic or why

    for q in open_qs:
        parts.append(
            f'<div class="question"><strong>{esc(_label(q))}.</strong> {esc(_body(q))}</div>'
        )
    for q in closed_qs:
        suffix = ""
        did = q.get("decision_id")
        if did:
            suffix = f' <code style="color: #2E7D32; margin-left: 6px;">→ {esc(did)}</code>'
        parts.append(
            f'<div class="question" style="background: #E8F5E9; border-left-color: #2E7D32;">'
            f'<strong>[CLOSED] {esc(_label(q))}.</strong> {esc(_body(q))}{suffix}</div>'
        )

    return "\n  ".join(parts)


def render_actions(actions: list[dict], status: str) -> str:
    """`actions[]`（旧 .md §4）を次のアクションとして描画。

    新スキーマ: { id, text, owner?, done? }。done=true は取り消し線で表示。
    """
    if not actions:
        return '<div class="todo-placeholder">未定</div>'
    items: list[str] = []
    for a in actions:
        text = a.get("text") or ""
        done = bool(a.get("done"))
        owner = a.get("owner") or ""
        owner_html = f' <em style="color: #607D8B;">[{esc(owner)}]</em>' if owner else ""
        if done:
            items.append(
                f'<li style="text-decoration: line-through; color: #9E9E9E;">{esc(text)}{owner_html}</li>'
            )
        else:
            items.append(f"<li>{esc(text)}{owner_html}</li>")
    items_html = "\n      ".join(items)
    return f'<div class="next-actions">\n    <ul>\n      {items_html}\n    </ul>\n  </div>'


def render_dml(dml: str, errors: list[str] | None = None) -> str:
    banner = render_dml_banner(dml, errors)
    if not dml.strip():
        return banner + '<div class="todo-placeholder">TODO</div>'
    return banner + f'<pre class="code">{highlight_dml(dml)}</pre>'


def render_dml_banner(dml: str, errors: list[str] | None) -> str:
    """JSON Schema 検証結果のバナー。違反があれば一覧、無ければ ✅、未記述は何も出さない。"""
    if not dml.strip():
        return ""
    if errors:
        items = "\n".join(f"<li>{esc(e)}</li>" for e in errors)
        return (
            '<div class="dml-banner dml-banner-error">'
            f"⚠ DML スキーマ違反 {len(errors)} 件（構文のみ検証）"
            f"<ul>{items}</ul></div>"
        )
    return '<div class="dml-banner dml-banner-ok">✅ DML スキーマ OK（構文検証）</div>'


# ============================================================
# シンタックスハイライト
# ============================================================

# DML（YAML）の値を「キー名」に応じて付箋色クラスへ割り当てる
DML_VALUE_CLASS_BY_KEY = {
    "actor": "v-actor",
    "agg": "v-actor",
    "cmd": "v-cmd",
    "evt": "v-evt",
    # trg / trgs.evts は「POL が購読するトリガ参照」。発生したイベント (evt/emits) と
    # 同じ橙にすると因果連鎖が読みづらいので Amber (v-trg) で区別する。
    "trg": "v-trg",
    "emits": "v-evt",
    "evts": "v-trg",        # v2: trgs の join イベント（trg と同等の購読側）
    "qry": "v-qry",
    "pol": "v-pol",
    "err": "v-err",
    # v2 メタ（CML 由来の任意フィールド）
    "type": "v-meta",
    "vision": "v-meta",
    "sub": "v-meta",
    "resp": "v-meta",
    "tech": "v-meta",
    "purpose": "v-meta",
    "brMode": "v-meta",
    "mode": "v-meta",
    # v3: AGG トップレベル化（aggregates[].{transitions, attrs, events}）
    "via": "v-cmd",         # transition のトリガー CMD
    "from": "v-meta",       # 状態遷移の起点（upperSnake）
    "to": "v-meta",         # 状態遷移の終点
}

_YAML_KEY_RE = re.compile(r"^([\w-]+):(\s*)(.*)$")
_YAML_BLOCK_KEY_RE = re.compile(r"^([\w-]+):\s*$")


def _split_yaml_comment(s: str) -> tuple[str, str | None]:
    """行末コメント `# ...` を分離する（クォート内の # は無視）。"""
    in_single = in_double = False
    for i, ch in enumerate(s):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double and (i == 0 or s[i - 1] == " "):
            return s[:i].rstrip(), s[i:]
    return s, None


def _yaml_value_class(key: str, section: str) -> str:
    """key（と所属セクション）から値の色クラスを決める。"""
    if key == "name" and section == "policies":
        return "v-pol"
    return DML_VALUE_CLASS_BY_KEY.get(key, "v-str")


def _render_yaml_body(body: str, stack: list[tuple[int, str]], section: str) -> str:
    """list マーカー除去後の本体（`key: value` / 裸スカラー）を span 化する。"""
    if not body:
        return ""
    m = _YAML_KEY_RE.match(body)
    if m:
        key, gap, value = m.group(1), m.group(2), m.group(3)
        key_html = f'<span class="yk">{esc(key)}</span>:'
        if value == "":
            return key_html
        cls = _yaml_value_class(key, section)
        return f'{key_html}{gap}<span class="{cls}">{esc(value)}</span>'
    # 裸スカラー（リスト項目）: 直近の親キーで色付け（qry → 緑、pol → 紫 等）
    parent = stack[-1][1] if stack else ""
    cls = DML_VALUE_CLASS_BY_KEY.get(parent, "v-str")
    return f'<span class="{cls}">{esc(body)}</span>'


def highlight_dml(dml: str) -> str:
    """DML（YAML）を役割ベースの意味色でシンタックスハイライトする。

    値の色はキー名に対応（evt/trigger/emits=橙, cmd=青, actor/agg=黄,
    qry=緑, pol/policy=紫, error=赤）。キー名は淡色、コメントは灰イタリック。
    付箋フロー図と同じカラーパレットで DML を読めるようにする。
    """
    out: list[str] = []
    stack: list[tuple[int, str]] = []  # (列, ブロックキー名)
    section = ""  # トップレベル contexts / scenarios / policies
    for raw in dml.split("\n"):
        if not raw.strip():
            out.append("")
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        indent_str = raw[:indent]
        stripped = raw[indent:]

        # コメント専用行
        if stripped.startswith("#"):
            out.append(f'{indent_str}<span class="cm">{esc(stripped)}</span>')
            continue

        content, comment = _split_yaml_comment(stripped)

        marker = ""
        body = content
        if body.startswith("- "):
            marker, body = "- ", body[2:]
        elif body == "-":
            marker, body = "-", ""
        col = indent + len(marker)

        # スタック整理（同列以上のブロックキーを破棄）
        while stack and stack[-1][0] >= col:
            stack.pop()

        if indent == 0:
            mb = _YAML_BLOCK_KEY_RE.match(body)
            if mb and mb.group(1) in ("contexts", "aggregates", "scenarios", "policies"):
                section = mb.group(1)

        body_html = _render_yaml_body(body, stack, section)

        mb = _YAML_BLOCK_KEY_RE.match(body)
        if mb:
            stack.append((col, mb.group(1)))

        line = indent_str + (esc(marker) if marker else "") + body_html
        if comment is not None:
            sep = " " if (marker or body_html) else ""
            line += f'{sep}<span class="cm">{esc(comment)}</span>'
        out.append(line)
    return "\n".join(out)


# ============================================================
# テンプレ処理
# ============================================================


def load_template() -> str:
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"テンプレートが見つかりません: {TEMPLATE_PATH}")
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def render_html(doc: DMLDocument) -> str:
    template = load_template()

    session_dict = doc.session or {}
    title = session_dict.get("domain") or session_dict.get("id") or "EventStorming"
    session_id = session_dict.get("id") or ""
    goal = session_dict.get("goal") or ""
    status = session_dict.get("status") or ""
    phase = session_dict.get("phase")

    html = template

    # テンプレ冒頭の編集ガイド用コメント（v5 以前のワークフロー説明）を出力から除去する。
    # <!DOCTYPE html> の直後・<html> の前にある最初の HTML コメントブロックが対象。
    html = re.sub(
        r"(<!DOCTYPE html>\s*)<!--.*?-->\s*",
        r"\1",
        html,
        count=1,
        flags=re.DOTALL,
    )

    # 置換文字列は DML 由来（バックスラッシュを含みうる）なので、必ず callable で渡す。
    # 文字列で渡すと `\1` `\g<...>` が後方参照として解釈され、ビルドが
    # `re.error: invalid group reference` で落ちる／出力が壊れる。
    def _literal(replacement: str):
        return lambda _m: replacement

    # <title>（<head> 内）のプレースホルダーを差し替える
    html = re.sub(
        r"<title>EventStorming — \{\{ドメイン名\}\}</title>",
        _literal(f"<title>EventStorming — {esc(title)}</title>"),
        html,
    )

    # ヘッダー（テンプレのプレースホルダーを差し替える）
    html = re.sub(
        r"<h1>EventStorming — \{\{ドメイン名\}\}</h1>",
        _literal(f"<h1>EventStorming — {esc(title)}</h1>"),
        html,
    )
    html = re.sub(
        r"Session:\s*<code>\{\{eventstorming-YYYYMMDD-HHMM\}\}</code>\s*·\s*\n\s*Goal:\s*\{\{ゴール\}\}",
        _literal(f"Session: <code>{esc(session_id)}</code> · Goal: {esc(goal)}"),
        html,
    )

    body_html = build_body_html(doc, title, session_id, goal, status, phase)
    html = re.sub(
        r"<body>.*?</body>",
        _literal(f"<body>\n{body_html}\n</body>"),
        html,
        flags=re.DOTALL,
    )

    return html


def render_label_gaps(model: dict | None) -> str:
    """日本語ラベル（contexts[].lang）が未登録の識別子の件数を、ページ上部に 1 行で出す。

    ラベルが無い識別子は図や表で英語のまま表示される。日本語の読み手には表示の仕様に見えて
    しまうので、モデル側の不備（登録漏れ）であることをページ上で分かるようにする。"""
    if not isinstance(model, dict):
        return ""
    names: list[str] = []
    for f in language_coverage(model):
        ident = (f.slice or {}).get("identifier")
        if ident and ident not in names:
            names.append(ident)
    if not names:
        return ""
    shown = "、".join(f"<code>{esc(n)}</code>" for n in names[:8])
    more = f" ほか {len(names) - 8} 件" if len(names) > 8 else ""
    return (
        '<div class="label-gaps" role="note">'
        f'<strong>日本語ラベル未登録: {len(names)} 件</strong> — {shown}{more}。'
        "図では英語のまま「訳未登録」の印付きで表示しています（contexts[].lang に登録すると日本語になります）"
        "</div>"
    )


def render_empty_model(model: dict | None) -> str:
    """モデルがまだ空のとき（init 直後）に、これから何が育つかを示す案内を出す。"""
    if isinstance(model, dict) and any(
        model.get(k) for k in ("narratives", "scenarios", "contexts", "aggregates", "policies", "decisions")
    ):
        return ""
    return (
        '<div class="empty-model">'
        '<p class="empty-model-title">質問に答えると、ここにモデルが育ちます</p>'
        "<p>答えるたびに、業務のストーリー、出来事の流れ（だれが何をして、何が起きるか）、"
        "決めたことの記録が、このページの下に少しずつ書き足されていきます。</p>"
        "</div>"
    )


def build_body_html(
    doc: DMLDocument, title: str, session: str, goal: str, status: str,
    phase: str | None = None,
) -> str:
    progress_html = render_progress(status, phase)
    narratives_html = render_narratives(doc.narratives)
    # glossary_index は DML `contexts[].lang` を全 BC 走査して機械的に生成する。
    # フロー図ラベルや §6 意思決定ログの affects 表示で英語識別子を日本語に置換する。
    glossary_index = build_glossary_index_from_dml(doc.model)

    bc_cards = bc_cards_from_dml(doc.model)
    decisions_html = ""
    if doc.model is not None:
        flows, flows_provisional = select_flows(doc.model, glossary_index)
        flows_html = render_flows(
            flows, provisional=flows_provisional,
            bc_labels={c["slug"]: c["label_ja"] for c in bc_cards if c.get("label_ja")},
        )
        agg_cards_html = render_agg_cards_from_dml(doc.model, glossary_index)
        decisions_html = render_decisions(doc.model, glossary_index)
        policy_cards_html = render_policy_cards(doc.model, glossary_index)
        scenario_cards_html = render_scenario_cards(doc.model, glossary_index)
        invariants_html = render_invariants(
            doc.model, glossary_index, doc.check_result, doc.check_path, doc.check_error
        )
    else:
        flows_html = (
            '<div class="todo-placeholder">'
            "DML 解析不可（PyYAML 不在 / 未記述）— §11 を参照"
            "</div>"
        )
        agg_cards_html = (
            '<div class="todo-placeholder">DML 解析不可 — §11 を参照</div>'
        )
        policy_cards_html = agg_cards_html
        scenario_cards_html = ""
        invariants_html = render_invariants(None, {}, doc.check_result, doc.check_path, doc.check_error)

    context_map_html = render_context_map(bc_cards)
    bc_cards_html = render_bc_cards(bc_cards)
    qry_cards_html = render_qry_cards(doc.qrys)
    questions_html = render_questions(doc.questions)
    actions_html = render_actions(doc.actions, status)
    dml_html = render_dml(doc.dml_text, doc.dml_errors)

    scenario_block = ""
    if scenario_cards_html:
        n_sc = len([x for x in (doc.model or {}).get("scenarios") or [] if isinstance(x, dict)])
        scenario_block = (
            f'<details class="scenario-details" open>\n'
            f'    <summary><strong>シナリオ（{n_sc} 件）</strong> '
            f'<span class="why">— 分岐・期限 ⏱・前提・行き先</span></summary>\n'
            f"  {scenario_cards_html}\n  </details>"
        )

    # §5 意思決定ログ（v8 で §1/§2 統合・全体繰り上げ後の番号）。
    # decisions[] が空なら見出しごと非表示
    decisions_block = (
        f"\n  <h2>5. 意思決定ログ</h2>\n  {decisions_html}\n"
        if decisions_html else ""
    )

    return f"""
  <h1>EventStorming — {esc(title)}</h1>
  <div class="meta">
    Session: <code>{esc(session)}</code> ·
    Status: <strong>{esc(status)}</strong> ·
    Goal: {esc(goal)}
  </div>

  <div class="progress">
    {progress_html}
  </div>
  {render_empty_model(doc.model)}{render_label_gaps(doc.model)}

  <h2>1. ストーリー</h2>
  {narratives_html}

  <h2>2. Event Walkthrough</h2>
  {flows_html}

  <h2>3. 次のアクション</h2>
  {actions_html}

  <h2>4. オープンクエスチョン</h2>
  {questions_html}
{decisions_block}
  <h2>6. コンテキスト候補</h2>
  {context_map_html}
  {bc_cards_html}

  <h2>7. 集約候補</h2>
  {agg_cards_html}

  <h2>8. 自動処理（POLICY）とシナリオ</h2>
  <h3>自動処理（POLICY）</h3>
  {policy_cards_html}
  {scenario_block}

  <h2>9. 集約をまたぐ決まり（不変条件）とモデル検査</h2>
  {invariants_html}

  <h2>10. リードモデル候補</h2>
  {qry_cards_html}

  <details class="dml-details">
    <summary><h2>11. DML</h2></summary>
    {dml_html}
  </details>
""".strip()


# ============================================================
# ビルド本体
# ============================================================


def _validate_dml_warn(dml_text: str, dml_path: Path) -> list[str]:
    """DML を JSON Schema で検証し、違反を stderr に警告出力して一覧を返す。

    検証は **非ブロッキング**。validate_dml が import できない / スキーマが無い等は
    静かに空リストを返し、ビルドを止めない。
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from validate_dml import validate_dml_text

        errors = validate_dml_text(dml_text)
    except Exception as e:  # 検証基盤の不在・想定外は警告のみでスキップ
        print(f"⚠ DML 検証スキップ: {e}", file=sys.stderr)
        return []
    for e in errors:
        print(f"⚠ DML schema: {dml_path.name}: {e}", file=sys.stderr)
    return errors


def _display_path(path: Path) -> str:
    """表示用のパス。リポジトリ内ならルートからの相対、外（--out で別の場所を指定）なら絶対パス。"""
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _session_stem(yaml_path: Path) -> str:
    """`*.dml.yaml` からセッション識別子（`.dml.yaml` を剥がした名前）を取り出す。"""
    name = yaml_path.name
    if name.endswith(".dml.yaml"):
        return name[: -len(".dml.yaml")]
    return yaml_path.stem


def build(
    yaml_path: Path,
    out_dir: Path,
    *,
    artifact: bool = False,
) -> Path:
    """`*.dml.yaml` 1 つから HTML を生成する（YAML-only パイプライン）。

    artifact=True なら Artifact 版（`<session>-artifact.html`）だけ、False なら通常版だけを書く。
    両方を 1 回で書くときは `build_variants()`。
    """
    return build_variants(yaml_path, out_dir, artifact=artifact, page=not artifact)[0]


def render_page_from_path(yaml_path: Path, out_dir: Path | None = None) -> str:
    """`*.dml.yaml` を読み、検証とモデル検査の結果の読み込みまで済ませた HTML（通常版）を返す。"""
    yaml_text = yaml_path.read_text(encoding="utf-8")
    doc = load_dml_document(yaml_text)
    # JSON Schema 検証（警告のみ・non-blocking）。違反は §11 バナーと stderr に出すが
    # ビルドは止めない（編集途中の不完全 DML でも HTML プレビューを保つ）。
    doc.dml_errors = _validate_dml_warn(yaml_text, yaml_path)
    doc.check_result, doc.check_path, doc.check_error = load_check_result(
        _session_stem(yaml_path), out_dir
    )
    return render_html(doc)


def build_variants(
    yaml_path: Path,
    out_dir: Path,
    *,
    page: bool = True,
    artifact: bool = True,
) -> list[Path]:
    """1 回の描画から、通常版 `<session>.html` と Artifact 版 `<session>-artifact.html` の
    両方（または片方）を書き出す。書いたパスを page → artifact の順で返す。

    dmlctl の自動ビルドが Artifact 版も更新したいとき用（S2-#3）。CLI の
    `eventstorming_build.py <dml> [--artifact]` のインタフェースは変えない。
    """
    if not yaml_path.name.endswith(".dml.yaml"):
        raise ValueError(
            f"入力は *.dml.yaml である必要があります（received: {yaml_path.name}）。"
            " v5 以降 `.md` 入力はサポートされません。"
        )
    html = render_page_from_path(yaml_path, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = _session_stem(yaml_path)
    written: list[Path] = []
    if page:
        p = out_dir / (stem + ".html")
        p.write_text(html, encoding="utf-8")
        written.append(p)
    if artifact:
        p = out_dir / (stem + "-artifact.html")
        p.write_text(strip_for_artifact(html), encoding="utf-8")
        written.append(p)
    return written


GRILL_PANEL_PATH = SKILL_ROOT / "templates" / "grill-panel.html"


def strip_for_artifact(html: str) -> str:
    """Claude Artifact（Artifact ツールで公開するページ）向けに整形する。

    - `<meta http-equiv="refresh">` と `.reload-note` を除去（再公開で自動リロードされる）
    - `<!DOCTYPE>` / `<html>` / `<head>` / `<body>` の外枠と charset meta を除去
      （公開時に Artifact 側のスケルトンで包まれるため、中身だけを渡す）
    - Mermaid の CDN 読み込みと初期化を除去（Artifact は `<pre class="mermaid">` を自前で描画する）
    - ページ上部（進捗バーの直前）にグリル質問パネル `templates/grill-panel.html` を差し込む
    """
    html = re.sub(r'[ \t]*<meta http-equiv="refresh"[^>]*>\s*\n', "", html)
    html = re.sub(r'[ \t]*<div class="reload-note">.*?</div>\s*\n', "", html)
    html = re.sub(
        r"[ \t]*<!-- Mermaid:.*?-->\s*<script src=\"[^\"]*mermaid[^\"]*\"[^>]*></script>\s*"
        r"<script>.*?</script>\s*\n",
        "",
        html,
        count=1,
        flags=re.DOTALL,
    )
    html = re.sub(r"<!DOCTYPE html>\s*", "", html, count=1)
    html = re.sub(r"</?(?:html|head|body)(?:\s[^>]*)?>\s*\n?", "", html)
    html = re.sub(r'[ \t]*<meta charset="[^"]*">\s*\n', "", html, count=1)

    panel = GRILL_PANEL_PATH.read_text(encoding="utf-8")
    marker = '<div class="progress">'
    if marker in html:
        # 置換文字列にバックスラッシュが含まれても壊れないよう str.replace を使う
        html = html.replace(marker, panel + "\n  " + marker, 1)
    else:
        html = panel + "\n" + html
    return html.lstrip()


def copy_to_clipboard(path: Path) -> bool:
    """生成済み HTML を pbcopy でクリップボードに送る（macOS 限定）。"""
    if sys.platform != "darwin":
        print("⚠ --copy は macOS の pbcopy のみ対応", file=sys.stderr)
        return False
    try:
        with path.open("rb") as f:
            subprocess.run(["pbcopy"], stdin=f, check=True)
    except (FileNotFoundError, subprocess.CalledProcessError, OSError) as e:
        print(f"⚠ クリップボードへのコピー失敗: {e}", file=sys.stderr)
        return False
    print(f"📋 クリップボードへコピー: {path.name}")
    return True


def build_all(in_dir: Path, out_dir: Path, *, artifact: bool = False) -> list[Path]:
    results = []
    for yaml_path in sorted(in_dir.glob("*.dml.yaml")):
        try:
            out = build(yaml_path, out_dir, artifact=artifact)
            results.append(out)
            print(f"✅ {yaml_path.name} → {_display_path(out)}")
        except Exception as e:
            print(f"❌ {yaml_path.name}: {e}", file=sys.stderr)
    return results


def watch(in_dir: Path, out_dir: Path, interval: float = 1.0) -> None:
    print(f"👀 監視中: {in_dir} (Ctrl-C で停止)")
    mtimes: dict[Path, float] = {
        p: p.stat().st_mtime for p in in_dir.glob("*.dml.yaml")
    }
    try:
        while True:
            for yaml_path in in_dir.glob("*.dml.yaml"):
                mtime = yaml_path.stat().st_mtime
                prev = mtimes.get(yaml_path)
                if prev is None or mtime > prev:
                    mtimes[yaml_path] = mtime
                    try:
                        out = build(yaml_path, out_dir)
                        print(f"♻️  {yaml_path.name} → {_display_path(out)}")
                    except Exception as e:
                        print(f"❌ {yaml_path.name}: {e}", file=sys.stderr)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n👋 停止しました")


# ============================================================
# CLI
# ============================================================


def main() -> int:
    parser = argparse.ArgumentParser(
        description="EventStorming DML → HTML ビルダー（YAML-only）",
    )
    parser.add_argument("path", nargs="?", help="*.dml.yaml ファイルパス（省略時は --all か --watch）")
    parser.add_argument("--all", action="store_true", help="全 *.dml.yaml をビルド")
    parser.add_argument("--watch", action="store_true", help="ファイル変更を監視して自動ビルド")
    parser.add_argument(
        "--artifact",
        action="store_true",
        help="Claude Artifact 用 HTML を生成（外枠除去＋上部にグリル質問パネル / <session>-artifact.html）",
    )
    parser.add_argument(
        "--copy",
        action="store_true",
        help="生成した HTML をクリップボード(pbcopy)へコピー（macOS 限定）",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUTPUT_DIR),
        help=f"出力ディレクトリ (default: {DEFAULT_OUTPUT_DIR.relative_to(PROJECT_ROOT)})",
    )
    args = parser.parse_args()

    out_dir = Path(args.out)

    if args.watch:
        in_dir = Path(args.path) if args.path else DEFAULT_INPUT_DIR
        if not in_dir.is_dir():
            print(f"❌ ディレクトリではありません: {in_dir}", file=sys.stderr)
            return 1
        watch(in_dir, out_dir)
        return 0

    if args.all:
        build_all(DEFAULT_INPUT_DIR, out_dir, artifact=args.artifact)
        if args.copy:
            print("⚠ --copy は単一ファイル指定時のみ有効です", file=sys.stderr)
        return 0

    if not args.path:
        parser.print_help()
        return 1

    yaml_path = Path(args.path)
    # hook が `.md` を渡してきた場合は兄弟 `.dml.yaml` を入力として解決する。
    if yaml_path.suffix == ".md":
        sibling = yaml_path.with_name(yaml_path.stem + ".dml.yaml")
        if sibling.exists():
            yaml_path = sibling
        else:
            print(
                f"❌ v5 以降 `.md` 入力は廃止されました。{sibling.name} を作成してください",
                file=sys.stderr,
            )
            return 1
    if not yaml_path.exists():
        print(f"❌ ファイルが見つかりません: {yaml_path}", file=sys.stderr)
        return 1

    try:
        out = build(yaml_path, out_dir, artifact=args.artifact)
        print(f"✅ {yaml_path.name} → {_display_path(out)}")
        if args.copy:
            copy_to_clipboard(out)
        return 0
    except Exception as e:
        print(f"❌ ビルド失敗: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
