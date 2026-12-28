"""DML 観点別 view 関数群。

各 view は `model: dict` を入力に取り、観点に関連する **最小限の dict**（YAML / JSON / Markdown
にダンプ可能）を返す。AI は `dmlctl view --view=<name>` でこれを呼び出し、
全文 Read の代わりに観点別スライスだけを context に取り込む。
"""

from __future__ import annotations

from collections import deque
from typing import Any, Callable

from .flow_walk import (
    index_policies_by_trg as _index_policies_by_trg,
    pick_active_branch as _pick_active_branch,
    via_rejection,
)
from .shared import policies_exclusive, policy_triggers


# ============================================================
# view 関数本体
# ============================================================


def session_meta(model: dict, **_) -> Any:
    """セッションメタ（旧 .md ヘッダー相当）。"""
    return {"session": model.get("session") or {}}


def narratives(model: dict, *, id: str | None = None, **_) -> Any:
    """散文（ハッピーパス + 代替シナリオ）のみ抽出。kind:happy が先頭、kind:alt が後続。`--id` で 1 本に絞る。"""
    ns = model.get("narratives") or []
    if id:
        ns = [n for n in ns if isinstance(n, dict) and n.get("id") == id]
    ordered = sorted(
        ns,
        key=lambda n: 0 if isinstance(n, dict) and n.get("kind") == "happy"
        else (1 if isinstance(n, dict) and n.get("kind") == "alt" else 2),
    )
    return {"narratives": ordered}


def open_questions(model: dict, **_) -> Any:
    """status: open の question のみ。"""
    qs = model.get("questions") or []
    open_qs = [q for q in qs if isinstance(q, dict) and q.get("status") != "closed"]
    return {"questions": open_qs}


def all_questions(model: dict, **_) -> Any:
    """すべての question（クローズ済みも含む）。"""
    return {"questions": model.get("questions") or []}


def actions(model: dict, **_) -> Any:
    """次のアクション一覧。"""
    return {"actions": model.get("actions") or []}


def bc_summary(model: dict, **_) -> Any:
    """contexts[] の概要（lang を除外し name / description / up / dn / aggs に絞る）。

    LLM へ BC 構造を渡すときの軽量版。lang は容量が大きいので別 view（bc-language）で扱う。
    """
    contexts = model.get("contexts") or []
    summary = []
    for ctx in contexts:
        if not isinstance(ctx, dict):
            continue
        summary.append(
            {
                k: v
                for k, v in ctx.items()
                if k in ("name", "label_ja", "type", "external", "decided_by", "vision",
                         "description", "up", "dn", "aggs", "sub", "note")
            }
        )
    return {"contexts": summary}


# bc-language に添える BC の文脈（語彙の書き分けが意図的か＝ACL / Conformist / 外部かを判断する材料）
_BC_CONTEXT_KEYS = ("label_ja", "type", "external", "description", "note", "up", "dn")


def bc_language(model: dict, *, name: str | None = None, **_) -> Any:
    """`contexts[name].lang` と、語彙の判断に要る BC の文脈を抽出する。

    - `langs`: {BC 名: lang}（従来どおり）
    - `contexts`: {BC 名: {label_ja, type, external, description, note, up, dn}}（v10）。
      up/dn の rel（ACL / Conformist / Separate-Ways …）や note に「意図的な書き分け」が書かれていれば、
      それは表記ゆれではない。external: true の BC は自社で変えられない相手の言葉。
    name が指定されなければ全 BC。"""
    contexts = model.get("contexts") or []
    out: dict[str, dict] = {}
    meta: dict[str, dict] = {}
    for ctx in contexts:
        if not isinstance(ctx, dict):
            continue
        ctx_name = ctx.get("name")
        if name and ctx_name != name:
            continue
        out[ctx_name] = ctx.get("lang") or {}
        m = {k: ctx[k] for k in _BC_CONTEXT_KEYS if ctx.get(k) not in (None, "", [])}
        if m:
            meta[ctx_name] = m
    result: dict[str, Any] = {"langs": out}
    if meta:
        result["contexts"] = meta
    return result


def agg_detail(model: dict, *, name: str | None = None, **_) -> Any:
    """aggregates[] 単体または全体の詳細。"""
    aggregates = model.get("aggregates") or []
    if name:
        for agg in aggregates:
            if isinstance(agg, dict) and agg.get("name") == name:
                return {"agg": agg}
        return {"agg": None}
    return {"aggregates": aggregates}


# flow-causality に出すフィールド。schema に足したフィールドが view から落ちると
# 意味チェックが誤検知する（S2-#6: POLICY の requires/trgs 落ち）。test_flow_causality の
# 回帰テストが「schema のプロパティはすべて出すか、ここで明示的に別扱いにする」を縛る。
#   policy step   … name → step。それ以外はすべて verbatim
#   scenario step … name → step、brs → branches、next は下の規則で必要なときだけ。それ以外は verbatim
#   branch        … すべて verbatim（taken: true を注入）
POLICY_STEP_RENAMED = {"name": "step"}
SCENARIO_STEP_RENAMED = {"name": "step", "brs": "branches", "next": "next"}


def _policy_step(pol: dict, cmd_scenarios: list[str]) -> dict:
    """policy を step に。schema のキーはすべて出す（trgs の mode・requires・timer・rules など）。

    v10: POLICY の cmd を実行するシナリオがあるとき（同じ cmd のシナリオ）、その EVT はシナリオの
    step に出るので、policy step では `evt` を `evt_at` に移し、`runs: [シナリオ名]` を付ける
    （同じ EVT が 2 回並ぶ・順序が前後するのを防ぐ。S2-#5）。"""
    step: dict = {"step": pol.get("name"), "kind": "policy"}
    for k, v in pol.items():
        if k == "name":
            continue
        step[k] = v
    if pol.get("trgs") and isinstance(pol["trgs"], dict) and "mode" not in pol["trgs"]:
        # 省略時の mode（all = すべて揃ったら）を明示する
        _, mode = policy_triggers(pol)
        step["trgs"] = {**pol["trgs"], "mode": mode}
    if cmd_scenarios:
        step["runs"] = cmd_scenarios
        if "evt" in step:
            step["evt_at"] = step.pop("evt")
    return step


def _cmd_scenarios(sc_idx: dict[str, dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for name, sc in sc_idx.items():
        if isinstance(sc, dict) and sc.get("cmd") and name:
            out.setdefault(sc["cmd"], []).append(name)
    return out


def _emit_policy_chain(
    evt: str | None,
    steps: list,
    visited_pol: set,
    policies_by_trg: dict[str, list[dict]],
    by_cmd: dict[str, list[str]] | None = None,
) -> list[str]:
    """evt をトリガーとする policy ステップを再帰挿入する（policy.evt 連鎖も辿る）。

    POLICY の cmd を実行するシナリオがある場合は、その先（policy.evt からの連鎖）を
    ここでは辿らず、シナリオ名を「引き継ぎ先」として返す（呼び出し側がそのシナリオへ進む）。"""
    handoffs: list[str] = []
    if not evt:
        return handoffs
    by_cmd = by_cmd or {}
    siblings = policies_by_trg.get(evt, [])
    for pol in siblings:
        pname = pol.get("name")
        if not pname or pname in visited_pol:
            continue
        visited_pol.add(pname)
        runs = by_cmd.get(pol.get("cmd"), []) if pol.get("cmd") else []
        step = _policy_step(pol, runs)
        # 同じきっかけで requires が排他な POLICY（どちらか 1 つしか起動しない＝分岐 X。HTML と同じ判定）
        excl = [q.get("name") for q in siblings if q is not pol and q.get("name") and policies_exclusive(pol, q)]
        if excl:
            step["exclusive_with"] = excl
        steps.append(step)
        if runs:
            handoffs.extend(r for r in runs if r not in handoffs)
        elif pol.get("evt"):
            handoffs.extend(
                h for h in _emit_policy_chain(pol["evt"], steps, visited_pol, policies_by_trg, by_cmd)
                if h not in handoffs
            )
    return handoffs


def _branch_view(br: dict, taken: bool) -> dict:
    """brs 要素を verbatim（schema のキーすべて）で出し、選択分岐に taken: true を注入。"""
    out = dict(br)
    if taken:
        out["taken"] = True
    return out


def _scenario_step(name: str, sc: dict, cur_evt: str | None) -> dict:
    """scenario を step に。schema のキーはすべて出す（requires・rules・errs など）。"""
    step: dict = {"step": name, "kind": "scenario"}
    for k, v in sc.items():
        if k in SCENARIO_STEP_RENAMED:
            continue
        step[k] = v
    step["evt"] = cur_evt
    return step


def _spawnable(br: dict, policies_by_trg: dict[str, list[dict]]) -> bool:
    """非選択分岐を sidetrack として展開すべきか: next がある or 分岐 evt が policy を起動する。"""
    return bool(br.get("next")) or br.get("evt") in policies_by_trg


def _walk(
    start: str | None,
    flow_id: str,
    *,
    sc_idx: dict[str, dict],
    policies_by_trg: dict[str, list[dict]],
    visited_sc: set[str],
    queue: deque,
    lead_evt: str | None = None,
    via: dict | None = None,
    by_cmd: dict[str, list[str]] | None = None,
    origin: str = "",
) -> list[dict]:
    """start から next 連鎖を辿って step 列を返す（メインパス・sidetrack 共用）。

    - visited_sc は flow 単位でメインパスと全 sidetrack が共有。既出 scenario に到達したら
      {step, kind: scenario-ref} の 1 行参照で停止する（合流・ループの重複展開防止）
    - 非選択分岐は (発生元 scenario 名, br) を queue に積むだけで、ここでは辿らない
    - lead_evt は sidetrack の起点分岐 evt。冒頭でその policy 連鎖を emit する
    - via は narratives[].via（{scenario名: brs[].evt}）。分岐の選択に使う
    - POLICY の cmd を実行するシナリオ（引き継ぎ先）: next が無ければそこへ進み、
      next が別のシナリオなら sidetrack として積む
    """
    steps: list = []
    visited_pol: set[str] = set()
    current = start
    if lead_evt:
        handoffs = _emit_policy_chain(lead_evt, steps, visited_pol, policies_by_trg, by_cmd)
        current = _route(current, handoffs, origin, queue, visited_sc)
    while current:
        if current in visited_sc:
            steps.append({"step": current, "kind": "scenario-ref"})
            break
        visited_sc.add(current)
        sc = sc_idx.get(current)
        if sc is None:
            steps.append({"step": current, "kind": "unresolved"})
            break
        rej = via_rejection(sc, via)
        if rej is not None:
            # via が errs[].err を指す: この流れでは操作が断られて終わる（EVT なし）
            step = _scenario_step(current, sc, None)
            step["rejected"] = {k: rej.get(k) for k in ("err", "cond", "when") if rej.get(k)}
            steps.append(step)
            break
        active_br = _pick_active_branch(sc, flow_id, via)
        cur_evt = active_br.get("evt") if active_br else sc.get("evt")
        step = _scenario_step(current, sc, cur_evt)
        brs = [br for br in (sc.get("brs") or []) if isinstance(br, dict)]
        if brs:
            step["branches"] = [_branch_view(br, taken=(br is active_br)) for br in brs]
        terminal_here = bool(active_br and active_br.get("terminal") == flow_id)
        if terminal_here:
            step["terminal"] = flow_id
        steps.append(step)
        for br in brs:
            if br is not active_br and _spawnable(br, policies_by_trg):
                queue.append((current, br))
        handoffs: list[str] = []
        if cur_evt:
            handoffs = _emit_policy_chain(cur_evt, steps, visited_pol, policies_by_trg, by_cmd)
        if terminal_here:
            for h in handoffs:
                queue.append((current, {"next": h, "cond": "POLICY が起動"}))
            break
        # 次の scenario を決定: active_br.next を優先、無ければ sc.next（v6 構文）
        nxt = active_br.get("next") if active_br else None
        if not nxt:
            nv = sc.get("next")
            if isinstance(nv, str):
                nxt = nv
            elif isinstance(nv, dict):
                nxt = nv.get(flow_id)
                if nxt is None:
                    # このフローの継続先が無い next-dict は verbatim 提示（継続は他フローに属する）
                    step["next"] = nv
        current = _route(nxt, handoffs, current, queue, visited_sc)
    return steps


def _route(nxt: str | None, handoffs: list[str], origin: str, queue: deque, visited_sc: set[str]) -> str | None:
    """次に進むシナリオを決める。next が無ければ POLICY の引き継ぎ先へ進み、残りは sidetrack に積む。"""
    rest = [h for h in handoffs if h != nxt]
    if not nxt and rest:
        nxt, rest = rest[0], rest[1:]
    for h in rest:
        if h not in visited_sc:
            queue.append((origin, {"next": h, "cond": "POLICY が起動"}))
    return nxt


def flow_causality(model: dict, *, id: str | None = None, **_) -> Any:
    """narratives[].entry を起点にフロー連鎖を全分岐込みで抽出（v6 構文 / brs 対応版・v10 via 対応）。

    フロー因果整合性・Saga 完結性のチェック観点に渡すスリム化スライス。

    出力構造:
    - flows[]: {id, title, kind, via?, steps, sidetracks?}
      - via: narratives[].via（{scenario名: brs[].evt}。このフローがたどる分岐の指定）
    - flows[].steps[]: entry からメインパス（_pick_active_branch が選ぶ分岐。via 指定を最優先）を線形に辿った step 列
      - kind: scenario … {step, ctx, actor, agg, cmd, evt, requires?, rules?, errs?, branches?, brMode?, terminal?, next?, …}
        - scenario のキーは name（→ step）・brs（→ branches）・next 以外すべて verbatim
        - evt は選んだ分岐の evt（分岐が無ければ scenario の evt）
        - branches: brs 全件を verbatim（cond/evt/pol/next/terminal/after/requires/to/decided_by/note）で列挙し、
          メインパスが辿った分岐に taken: true
        - terminal: 選択分岐の terminal がこのフロー id のときのみ、その flow-id を出す
        - next: sc.next が dict でこのフロー id のキーを持たない場合のみ verbatim 提示
      - kind: policy … scenario/分岐の evt → policy.trg / trgs のマッチで自動挿入。
        policy のキーは name（→ step）以外すべて verbatim（trg / trgs{evts, mode} / requires / timer / rules / within …）。
        policy の cmd を実行するシナリオがあるときは `runs: [シナリオ名]` を付け、evt を `evt_at` に移す
        （EVT はそのシナリオの step に出る。続きはそのシナリオへ進む）
      - kind: scenario-ref … 既出 scenario への合流・ループ。{step} のみ
      - kind: unresolved … next / entry が解決できない参照
    - flows[].sidetracks[]: 非選択分岐（next を持つ or evt が policy を起動するもの）と、
      メインパスが進まなかった POLICY の引き継ぎ先の展開チェーン。
      {from: 分岐元 scenario 名, cond, evt, steps: [...]}。steps の形式はメインパスと同一

    `id` で narratives[].id を絞り込み可能。
    """
    narratives = model.get("narratives") or []
    if id:
        narratives = [n for n in narratives if isinstance(n, dict) and n.get("id") == id]

    sc_idx = {s.get("name"): s for s in (model.get("scenarios") or []) if isinstance(s, dict)}
    policies_by_trg = _index_policies_by_trg(model)
    by_cmd = _cmd_scenarios(sc_idx)

    result_flows = []
    for n in narratives:
        if not isinstance(n, dict):
            continue
        entry = n.get("entry")
        if not entry:
            continue
        flow_id = n.get("id") or ""
        via = n.get("via") if isinstance(n.get("via"), dict) else None
        visited_sc: set[str] = set()
        queue: deque = deque()
        common = dict(sc_idx=sc_idx, policies_by_trg=policies_by_trg, visited_sc=visited_sc,
                      queue=queue, via=via, by_cmd=by_cmd)
        steps = _walk(entry, flow_id, **common)
        sidetracks: list = []
        while queue:
            from_name, br = queue.popleft()
            st_steps = _walk(br.get("next"), flow_id, lead_evt=br.get("evt"), origin=from_name, **common)
            if not st_steps:
                continue
            st: dict = {"from": from_name}
            if br.get("cond") is not None:
                st["cond"] = br["cond"]
            st["evt"] = br.get("evt")
            st["steps"] = st_steps
            sidetracks.append(st)
        flow: dict = {
            "id": flow_id,
            "title": n.get("title") or flow_id,
            "kind": n.get("kind"),
        }
        if via:
            flow["via"] = via
        flow["steps"] = steps
        if sidetracks:
            flow["sidetracks"] = sidetracks
        result_flows.append(flow)
    return {"flows": result_flows}


_AI = ("ai-default", "ai-persona", "ai-assumed")


def ai_decided(model: dict, **_) -> Any:
    """本人未確認のもの（decided_by が ai-*）を一覧する。

    自動実行や「おまかせ」で AI が選んだ・仮置きしたものを、本人に確認してもらうときの棚卸し用。
    - `ai_decided`: decisions[]（従来どおり）
    - `ai_elements`（v10）: decided_by が ai-* の aggregates / scenarios / policies / invariants /
      contexts / scenarios[].brs[] / policies[].timer。`ai-assumed` は「仮置きの値」として、
      その値（brs の after・timer の after など）を `value` に添える"""
    rows = []
    for d in model.get("decisions") or []:
        if not isinstance(d, dict):
            continue
        by = d.get("decided_by")
        if by not in _AI:
            continue
        chosen = d.get("chosen")
        label = chosen
        for o in d.get("options") or []:
            if isinstance(o, dict) and o.get("name") == chosen and o.get("label"):
                label = f"{o['label']} ({chosen})"
        rows.append({
            "id": d.get("id"),
            "decided_by": by,
            "topic": d.get("topic"),
            "chosen": label,
            "affects": d.get("affects") or [],
            "note": d.get("note"),
        })

    elems: list[dict] = []

    def _add(kind: str, name, path: str, item: dict, value=None) -> None:
        by = item.get("decided_by")
        if by not in _AI:
            return
        row = {"kind": kind, "name": name, "path": path, "decided_by": by}
        if by == "ai-assumed":
            row["assumed"] = "仮置きの値（本人未確認）"
        if value not in (None, "", [], {}):
            row["value"] = value
        if item.get("note"):
            row["note"] = item["note"]
        elems.append(row)

    for i, c in enumerate(model.get("contexts") or []):
        if isinstance(c, dict):
            _add("context", c.get("name"), f"contexts[{i}]", c)
    for i, a in enumerate(model.get("aggregates") or []):
        if isinstance(a, dict):
            _add("aggregate", a.get("name"), f"aggregates[{i}]", a,
                 {k: a[k] for k in ("ctx", "states", "initial") if a.get(k)})
    for i, sc in enumerate(model.get("scenarios") or []):
        if not isinstance(sc, dict):
            continue
        _add("scenario", sc.get("name"), f"scenarios[{i}]", sc,
             {k: sc[k] for k in ("cmd", "evt", "requires") if sc.get(k)})
        for j, br in enumerate(sc.get("brs") or []):
            if isinstance(br, dict):
                _add("branch", f"{sc.get('name')} → {br.get('evt')}", f"scenarios[{i}].brs[{j}]", br,
                     {k: br[k] for k in ("cond", "after", "requires", "to") if br.get(k)})
    for i, p in enumerate(model.get("policies") or []):
        if not isinstance(p, dict):
            continue
        _add("policy", p.get("name"), f"policies[{i}]", p,
             {k: p[k] for k in ("trg", "trgs", "cmd", "within", "requires") if p.get(k)})
        timer = p.get("timer")
        if isinstance(timer, dict):
            _add("timer", p.get("name"), f"policies[{i}].timer", timer,
                 {k: timer[k] for k in ("after", "cancel_on", "repeat") if timer.get(k) is not None})
    for i, inv in enumerate(model.get("invariants") or []):
        if isinstance(inv, dict):
            _add("invariant", inv.get("name"), f"invariants[{i}]", inv,
                 {k: inv[k] for k in ("kind", "never", "when", "eventually") if inv.get(k)})
    out: dict[str, Any] = {"ai_decided": rows, "count": len(rows)}
    if elems:
        out["ai_elements"] = elems
        out["count_elements"] = len(elems)
    return out


def _filter_named(items: list, name: str | None, key: str = "name") -> list:
    if not name:
        return items
    return [x for x in items if isinstance(x, dict) and x.get(key) == name]


def decisions(model: dict, *, id: str | None = None, name: str | None = None, **_) -> Any:
    """意思決定ログ一覧。`--id`（または `--name`）で 1 件に絞る。"""
    return {"decisions": _filter_named(model.get("decisions") or [], id or name, "id")}


def queries(model: dict, *, name: str | None = None, **_) -> Any:
    """リードモデル候補一覧。`--name` で 1 件に絞る。"""
    return {"queries": _filter_named(model.get("queries") or [], name)}


def scenarios(model: dict, *, ctx: str | None = None, name: str | None = None, **_) -> Any:
    """scenarios[] を BC（ctx 名）・シナリオ名（`--name`。cmd 名でも可）で絞り込んで返す。"""
    scs = model.get("scenarios") or []
    if ctx:
        scs = [s for s in scs if isinstance(s, dict) and s.get("ctx") == ctx]
    if name:
        scs = [s for s in scs if isinstance(s, dict) and name in (s.get("name"), s.get("cmd"))]
    return {"scenarios": scs}


def policies(model: dict, *, ctx: str | None = None, name: str | None = None, **_) -> Any:
    """policies[] を BC・POLICY 名（`--name`。cmd 名でも可）で絞り込んで返す。"""
    pols = model.get("policies") or []
    if ctx:
        pols = [p for p in pols if isinstance(p, dict) and p.get("ctx") == ctx]
    if name:
        pols = [p for p in pols if isinstance(p, dict) and name in (p.get("name"), p.get("cmd"))]
    return {"policies": pols}


def top_level_keys(model: dict, **_) -> Any:
    """トップレベルキーと各要素数だけを返す（最小スライス・「何が入ってるか」確認用）。"""
    summary: dict[str, Any] = {}
    for key, value in model.items():
        if isinstance(value, list):
            summary[key] = f"list[{len(value)}]"
        elif isinstance(value, dict):
            summary[key] = f"dict[{len(value)} keys]"
        else:
            summary[key] = type(value).__name__
    return {"top_level_keys": summary}


def coverage(model: dict, **_) -> Any:
    """モデル充足度マトリクス。書き漏れのある要素だけを missing フィールド付きで返す。

    フェーズ 5〜6 の「書くべきものが揃っているか」を俯瞰する view。schema 必須キーの
    検証（validate）や参照整合（check）とは別レイヤーで、**任意だが揃っているべき**
    フィールドの欠落を数える。期待フィールド:

    - contexts:   description / lang / aggs（external: true の BC は description だけ）
    - aggregates: purpose / background / constraints / states / transitions / attrs /
                  events（+ 各 event の params）
    - scenarios:  rules / errs / evt-or-brs
    - policies:   trg-or-trgs / cmd-or-note（副作用専用 POLICY は cmd 無し note 説明が正当）
    - queries:    purpose / users / sources / formula
    - decisions:  affects / 各 option の why（adopted）・why_not（非 adopted）
    - narratives: kind:happy の存在 / entry
    """

    def _section(items: list, label_key: str, expected) -> dict[str, Any]:
        total = 0
        incomplete = []
        for i, it in enumerate(items or []):
            if not isinstance(it, dict):
                continue
            total += 1
            missing = expected(it)
            if missing:
                incomplete.append(
                    {"name": it.get(label_key) or f"#{i}", "missing": missing}
                )
        return {
            "total": total,
            "complete": total - len(incomplete),
            **({"incomplete": incomplete} if incomplete else {}),
        }

    def _ctx_expected(c: dict) -> list[str]:
        if c.get("external") is True:
            # 外部 BC（自社で変えられない相手）は集約・語彙を持たなくてよい
            return [] if (c.get("description") or c.get("note")) else ["description|note"]
        return [f for f in ("description", "lang", "aggs") if not c.get(f)]

    def _agg_expected(a: dict) -> list[str]:
        missing = [
            f
            for f in ("purpose", "background", "constraints", "states", "transitions", "attrs", "events")
            if not a.get(f)
        ]
        noparams = [
            ev.get("name") or "?"
            for ev in (a.get("events") or [])
            if isinstance(ev, dict) and not ev.get("params")
        ]
        if noparams:
            missing.append(f"events[].params ({', '.join(noparams)})")
        return missing

    def _scenario_expected(s: dict) -> list[str]:
        missing = [f for f in ("rules", "errs") if not s.get(f)]
        if not s.get("evt") and not s.get("brs"):
            missing.append("evt|brs")
        return missing

    def _policy_expected(p: dict) -> list[str]:
        missing = []
        if not p.get("trg") and not p.get("trgs"):
            missing.append("trg|trgs")
        if not p.get("cmd") and not p.get("note"):
            missing.append("cmd|note")  # 副作用専用なら note で説明する
        return missing

    def _query_expected(q: dict) -> list[str]:
        return [f for f in ("purpose", "users", "sources", "formula") if not q.get(f)]

    def _decision_expected(d: dict) -> list[str]:
        missing = []
        if not d.get("affects"):
            missing.append("affects")
        for o in d.get("options") or []:
            if not isinstance(o, dict):
                continue
            oname = o.get("name") or "?"
            if o.get("adopted") is True and not o.get("why"):
                missing.append(f"options[{oname}].why")
            # 不採用案の why_not は「理由が分からなければ省略してよい」（playbook §11）ので残欠に数えない。
        return missing

    def _narrative_expected(n: dict) -> list[str]:
        return ["entry"] if not n.get("entry") else []

    result: dict[str, Any] = {
        "contexts": _section(model.get("contexts") or [], "name", _ctx_expected),
        "aggregates": _section(model.get("aggregates") or [], "name", _agg_expected),
        "scenarios": _section(model.get("scenarios") or [], "name", _scenario_expected),
        "policies": _section(model.get("policies") or [], "name", _policy_expected),
        "queries": _section(model.get("queries") or [], "name", _query_expected),
        "decisions": _section(model.get("decisions") or [], "id", _decision_expected),
        "narratives": _section(model.get("narratives") or [], "id", _narrative_expected),
    }
    has_happy = any(
        isinstance(n, dict) and n.get("kind") == "happy"
        for n in (model.get("narratives") or [])
    )
    if not has_happy:
        result["narratives"]["missing_happy"] = True
    return {"coverage": result}


def full(model: dict, **_) -> Any:
    """全文をそのまま返す（安全弁・サイズ警告は呼び出し側で）。"""
    return model


# ============================================================
# レジストリ（dmlctl view --view=<name> で参照される）
# ============================================================


VIEWS: dict[str, Callable[..., Any]] = {
    "session-meta": session_meta,
    "narratives": narratives,
    "open-questions": open_questions,
    "all-questions": all_questions,
    "actions": actions,
    "bc-summary": bc_summary,
    "bc-language": bc_language,
    "agg-detail": agg_detail,
    "flow-causality": flow_causality,
    "decisions": decisions,
    "ai-decided": ai_decided,
    "queries": queries,
    "scenarios": scenarios,
    "policies": policies,
    "top-level-keys": top_level_keys,
    "coverage": coverage,
    "full": full,
}
