"""フロー走査の共有規約（views.py と eventstorming_build.py の単一真実源）。

`narratives[].entry` → `scenarios[].next` / `brs[]` のフロー連鎖を辿るとき、
「どの分岐がメインパスか」「どの EVT がどの POLICY を起動するか」の解釈は
view スライス（flow-causality）と HTML レーン描画で完全に一致していなければならない。
この 2 関数がその規約の唯一の実装。
"""

from __future__ import annotations


def pick_active_branch(sc: dict, flow_id: str, via: dict | None = None) -> dict | None:
    """指定フロー上で「いまアクティブな」brs[] エントリを 1 つ選ぶ。

    優先順位:
      0. `via`（narratives[].via: {scenario名: brs[].evt}）がこの scenario を指定していれば、
         その evt の brs（v10。見つからなければ以下にフォールバック）
      1. `terminal == flow_id` の brs（このフローはここで終わる宣言）
      2. `terminal` を持たない brs（happy 系・デフォルト分岐）
      3. fallback: 最初の brs
    brs が無ければ None を返す。
    """
    brs = sc.get("brs") or []
    if not brs:
        return None
    if isinstance(via, dict) and sc.get("name") in via:
        want = via[sc["name"]]
        for br in brs:
            if isinstance(br, dict) and br.get("evt") == want:
                return br
    for br in brs:
        if isinstance(br, dict) and br.get("terminal") == flow_id:
            return br
    for br in brs:
        if isinstance(br, dict) and not br.get("terminal"):
            return br
    return brs[0] if isinstance(brs[0], dict) else None


def via_rejection(sc: dict, via: dict | None) -> dict | None:
    """`narratives[].via` がこのシナリオに errs[].err（断られる理由）を指定していれば、その err を返す。

    「この流れでは、この操作は断られる」を描くための書き方（S1 T37: 受付済みの患者の取消は断る）。
    フローはその操作で終わる（EVT を出さない）。"""
    if not isinstance(via, dict) or sc.get("name") not in via:
        return None
    want = via[sc["name"]]
    for e in sc.get("errs") or []:
        if isinstance(e, dict) and e.get("err") == want:
            return e
    return None


def index_policies_by_trg(model: dict) -> dict[str, list[dict]]:
    """evt 名 → その evt をトリガー（trg / trgs.evts）とする policy のリスト。"""
    idx: dict[str, list[dict]] = {}
    for p in model.get("policies") or []:
        if not isinstance(p, dict):
            continue
        trg = p.get("trg")
        if trg:
            idx.setdefault(trg, []).append(p)
        trgs = p.get("trgs") or {}
        if isinstance(trgs, dict):
            for ev in trgs.get("evts") or []:
                idx.setdefault(ev, []).append(p)
    return idx


def narrative_via(model: dict, flow_id: str) -> dict:
    """narratives[id=flow_id].via（無ければ空 dict）。"""
    for n in model.get("narratives") or []:
        if isinstance(n, dict) and n.get("id") == flow_id and isinstance(n.get("via"), dict):
            return n["via"]
    return {}
