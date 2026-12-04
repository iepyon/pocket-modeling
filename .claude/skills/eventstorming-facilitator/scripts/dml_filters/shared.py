"""構造チェックと Quint 変換が共有する DML の読み方（単一の定義元）。

「生成前の擬似状態」「scenario が発行しうる EVT」「POLICY のトリガー」の解釈は
checks.py と dml_to_quint.py で一致していなければならないので、ここに集約する。
"""

from __future__ import annotations

from typing import Any

INITIAL_STATE = "NONE"  # transitions[].from に書く「生成前」の擬似状態

# session.phase の並び（schema の enum と同じ順）。schema を読めないときの既定値と、
# 中身から見たフェーズとの比較（phase_drift）が共有する。
PHASES = ["1", "2", "3", "4", "4.5", "4.6", "5", "6", "7"]


def to_list(v: Any) -> list[str]:
    """単一値 / 配列 / None を文字列リストに正規化する。"""
    if isinstance(v, list):
        return [x for x in v if x]
    return [v] if v else []


def scenario_branches(sc: dict) -> list[tuple[str, list[str]]]:
    """scenario の brs を [(evt, brs[].to のリスト)] で（出現順・evt の重複なし・先勝ち）。"""
    out: dict[str, list[str]] = {}
    for br in sc.get("brs") or []:
        if isinstance(br, dict) and br.get("evt") and br["evt"] not in out:
            out[br["evt"]] = to_list(br.get("to"))
    return list(out.items())


def scenario_evts(sc: dict) -> list[str]:
    """scenario の evt と brs[].evt（出現順・重複なし）。"""
    out = [sc["evt"]] if sc.get("evt") else []
    return out + [e for e, _ in scenario_branches(sc) if e not in out]


def policy_triggers(pol: dict) -> tuple[list[str], str]:
    """(トリガー EVT のリスト, "all" | "any")。trg は単一、trgs は mode に従う（省略時 all）。"""
    if pol.get("trg"):
        return [pol["trg"]], "all"
    trgs = pol.get("trgs") or {}
    if isinstance(trgs, dict) and trgs.get("evts"):
        mode = "any" if str(trgs.get("mode") or "all").lower() in ("any", "or") else "all"
        return [e for e in trgs["evts"] if e], mode
    return [], "all"


def from_states(tr: dict) -> list[str]:
    """transitions[].from を状態名のリストで（v10: 文字列 or 配列）。"""
    return to_list(tr.get("from")) if isinstance(tr, dict) else []


def phase_index(phase: Any) -> int | None:
    """session.phase の並び順の位置（未設定・enum 外は None）。"""
    p = str(phase) if phase is not None else None
    return PHASES.index(p) if p in PHASES else None


def external_contexts(model: dict) -> set[str]:
    """`contexts[].external: true` の BC 名の集合。"""
    return {
        c["name"] for c in model.get("contexts") or []
        if isinstance(c, dict) and c.get("external") is True and c.get("name")
    }


def policies_exclusive(p: dict, q: dict) -> bool:
    """2 つの POLICY の requires が排他か（同じ集約について、同時には成り立たない条件の組がある）。

    既定・every どうしは許す状態が 1 つも重ならないとき。none（どの件も in でない）は、相手（既定・every）の
    許す状態がすべて none の in に入るとき（相手が成り立てば、ある件が none の in にある）。"""
    def none(c: dict) -> bool:
        return c.get("none") is True

    for rp in p.get("requires") or []:
        if not isinstance(rp, dict):
            continue
        for rq in q.get("requires") or []:
            if not isinstance(rq, dict) or rq.get("agg") != rp.get("agg"):
                continue
            a = set(rp.get("in") or [])
            b = set(rq.get("in") or [])
            if not (a and b) or (none(rp) and none(rq)):
                continue
            if none(rp) or none(rq):
                excluded, allowed = (a, b) if none(rp) else (b, a)
                if allowed <= excluded:
                    return True
            elif not (a & b):
                return True
    return False
