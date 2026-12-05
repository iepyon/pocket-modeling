"""DML 識別子の横断検索（refs）と一括リネーム（rename）の実装。

識別子（AGG / CMD / EVT / POL / QRY / VO / state / actor / ctx 名 / scenario 名 /
narrative id / decision id ...）は lang 辞書・scenarios・policies・aggregates・
transitions.via・next 連鎖など十数箇所に散在するため、手作業リネームは漏れが必発。
本モジュールは YAML ツリーを走査して:

- **occurrences**: 識別子と **完全一致** する dict キー / 文字列値（rename の置換対象）
- **mentions**: 散文・formula 等の文字列に識別子が **部分一致** で現れる箇所
  （rename では触らず報告のみ。英数字境界で判定するので `Event` は `EventId` にマッチしない）

を収集する。walker は PyYAML の素の dict/list と ruamel.yaml の
CommentedMap/CommentedSeq の両方で動く（rename は ruamel 側で呼びコメントを保持）。
"""

from __future__ import annotations

import re
from typing import Any, Callable

# 値が enum / 関係コードであり識別子参照ではないキー。この配下の「値」は
# 完全一致しても置換・検出の対象にしない（例: narrative id 'happy' のリネームで
# `kind: happy` を壊さない。up/dn の rel/roles/prRoles も DDD 関係コード）。
# キー自体のリネームは通常発生しないため、subtree ごとスキップする。
EXCLUDED_VALUE_KEYS = {"kind", "status", "brMode", "phase", "rel", "roles", "prRoles"}

# mentions の excerpt 最大長（散文全文を JSON に流さない）
_EXCERPT_LEN = 60


def _boundary_re(name: str) -> re.Pattern:
    """英数字境界つきの部分一致パターン。`Event` が `EventId` / `PublishEvent` に
    マッチしないよう、前後が [A-Za-z0-9] でないことを要求する（日本語識別子は
    前後が非英数字なのでそのまま部分一致になる）。"""
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])")


def _walk(node, path: str, visit: Callable[[str, Any, Any, str], None]) -> None:
    """ツリーを走査し、dict キーと文字列リーフごとに visit を呼ぶ。

    visit(kind, container, key_or_index, path):
      - kind="key":   dict のキー（container[key] が対応値）
      - kind="value": dict 値の文字列
      - kind="item":  list 要素の文字列
    """
    if isinstance(node, dict):
        for k in list(node.keys()):
            v = node[k]
            kp = f"{path}.{k}" if path else str(k)
            visit("key", node, k, kp)
            if isinstance(k, str) and k in EXCLUDED_VALUE_KEYS:
                continue  # enum / 関係コードの値は対象外
            if isinstance(v, str):
                visit("value", node, k, kp)
            else:
                _walk(v, kp, visit)
    elif isinstance(node, list):
        for i in range(len(node)):
            v = node[i]
            ip = f"{path}[{i}]"
            if isinstance(v, str):
                visit("item", node, i, ip)
            else:
                _walk(v, ip, visit)


def _state_conditions(model: dict):
    """stateCondition（{agg, in}）を (dict, path) で列挙する。
    invariants[].never[] / when / eventually、scenarios / policies の requires、brs[].requires。"""
    for i, inv in enumerate(model.get("invariants") or []):
        if not isinstance(inv, dict):
            continue
        for k, c in enumerate(inv.get("never") or []):
            if isinstance(c, dict):
                yield c, f"invariants[{i}].never[{k}]"
        for key in ("when", "eventually"):
            if isinstance(inv.get(key), dict):
                yield inv[key], f"invariants[{i}].{key}"
    for sec in ("scenarios", "policies"):
        for i, it in enumerate(model.get(sec) or []):
            if not isinstance(it, dict):
                continue
            for k, c in enumerate(it.get("requires") or []):
                if isinstance(c, dict):
                    yield c, f"{sec}[{i}].requires[{k}]"
            for j, br in enumerate(it.get("brs") or [] if sec == "scenarios" else []):
                if not isinstance(br, dict):
                    continue
                for k, c in enumerate(br.get("requires") or []):
                    if isinstance(c, dict):
                        yield c, f"{sec}[{i}].brs[{j}].requires[{k}]"


def _scoped_roots(model: dict, ctx: str | None, agg: str | None = None) -> list[tuple[Any, str]]:
    """--ctx / --agg 指定時の走査ルート。

    --ctx: contexts[name=ctx] 本体、ctx 属性がその BC を指す aggregates/scenarios/policies/queries 要素、
           その BC の集約を指す状態条件（invariants / requires / brs[].requires）、
           entry か via がその BC のシナリオを指す narratives（v10）。
    --agg: aggregates[name=agg] 本体、agg 属性がその集約を指す scenarios / policies（brs[].to を含む）、
           その集約を指す状態条件。lang.states は呼び出し側（_lang_state_keys）が別に扱う。
    同じノードを 2 度走査しない（入れ子のルートは id で重複除去）。"""
    roots: list[tuple[Any, str]] = []
    seen: set[int] = set()

    def add(node, path: str) -> None:
        if id(node) not in seen:
            seen.add(id(node))
            roots.append((node, path))

    if agg:
        for i, a in enumerate(model.get("aggregates") or []):
            if isinstance(a, dict) and a.get("name") == agg:
                add(a, f"aggregates[{i}]")
        for sec in ("scenarios", "policies"):
            for i, item in enumerate(model.get(sec) or []):
                if isinstance(item, dict) and item.get("agg") == agg:
                    add(item, f"{sec}[{i}]")
        for c, path in _state_conditions(model):
            if c.get("agg") == agg:
                add(c, path)
        return roots

    for i, c in enumerate(model.get("contexts") or []):
        if isinstance(c, dict) and c.get("name") == ctx:
            add(c, f"contexts[{i}]")
    for sec in ("aggregates", "scenarios", "policies", "queries"):
        for i, item in enumerate(model.get(sec) or []):
            if isinstance(item, dict) and item.get("ctx") == ctx:
                add(item, f"{sec}[{i}]")
    ctx_aggs = {
        a.get("name") for a in model.get("aggregates") or []
        if isinstance(a, dict) and a.get("ctx") == ctx
    }
    for c, path in _state_conditions(model):
        if c.get("agg") in ctx_aggs:
            add(c, path)
    ctx_scenarios = {
        s.get("name") for s in model.get("scenarios") or []
        if isinstance(s, dict) and s.get("ctx") == ctx
    }
    for i, n in enumerate(model.get("narratives") or []):
        if not isinstance(n, dict):
            continue
        via = n.get("via") if isinstance(n.get("via"), dict) else {}
        if n.get("entry") in ctx_scenarios or any(k in ctx_scenarios for k in via):
            add(n, f"narratives[{i}]")
    return roots


def _iter_roots(model: dict, ctx: str | None, agg: str | None = None) -> list[tuple[Any, str]]:
    if ctx or agg:
        return _scoped_roots(model, ctx, agg)
    return [(model, "")]


def _lang_state_keys(model: dict, name: str, *, ctx: str | None = None, agg: str | None = None):
    """lang.states の `Agg.STATE` 形式のキー（v10）と、--agg 指定時の素の `STATE` キーを列挙する。

    yield (states_dict, key, path, new_key_factory)。
    - `Agg.<name>` のキー → `Agg.<new>`（--agg 指定時は Agg が一致するものだけ）
    - --agg 指定時の素のキー `<name>`: 同じ BC の別の集約も同じ状態名を持つなら共有なので触らず、
      `<agg>.<new>` を足す（"add"）。共有でなければ素のキーを改名（"rename"）"""
    aggs = [a for a in model.get("aggregates") or [] if isinstance(a, dict)]
    agg_ctx = next((a.get("ctx") for a in aggs if a.get("name") == agg), None) if agg else None
    for i, c in enumerate(model.get("contexts") or []):
        if not isinstance(c, dict):
            continue
        cname = c.get("name")
        if ctx and cname != ctx:
            continue
        if agg and cname != agg_ctx:
            continue
        lang = c.get("lang")
        states = lang.get("states") if isinstance(lang, dict) else None
        if not isinstance(states, dict):
            continue
        base = f"contexts[{i}].lang.states"
        for key in list(states.keys()):
            if not isinstance(key, str):
                continue
            if "." in key:
                prefix, _, st = key.partition(".")
                if st == name and (not agg or prefix == agg):
                    yield states, key, f"{base}.{key}", "qualified", prefix
            elif agg and key == name:
                own = next((a for a in aggs if a.get("name") == agg), {})
                if name not in (own.get("states") or []):
                    continue  # この集約はもうその状態を持たない（素のキーは別の集約のもの）
                shared = any(
                    a.get("ctx") == cname and a.get("name") != agg and name in (a.get("states") or [])
                    for a in aggs
                )
                yield states, key, f"{base}.{key}", ("add" if shared else "rename"), agg


def collect_refs(model: dict, name: str, *, ctx: str | None = None, agg: str | None = None) -> dict:
    """識別子 name の出現箇所を収集する（読み取り専用）。

    Returns: {"occurrences": [{"path", "kind"}], "mentions": [{"path", "excerpt"}]}
    """
    pattern = _boundary_re(name)
    occurrences: list[dict] = []
    mentions: list[dict] = []
    seen_paths: set[str] = set()

    def visit(kind: str, container, key, path: str) -> None:
        if kind == "key":
            if key == name and path not in seen_paths:
                seen_paths.add(path)
                occurrences.append({"path": path, "kind": "key"})
            return
        val = container[key]
        if val == name:
            if path not in seen_paths:
                seen_paths.add(path)
                occurrences.append({"path": path, "kind": kind})
        elif isinstance(val, str) and pattern.search(val):
            excerpt = val if len(val) <= _EXCERPT_LEN else val[:_EXCERPT_LEN] + "…"
            mentions.append({"path": path, "excerpt": excerpt.replace("\n", " ")})

    for node, prefix in _iter_roots(model, ctx, agg):
        _walk(node, prefix, visit)
    for _d, _key, path, _mode, _p in _lang_state_keys(model, name, ctx=ctx, agg=agg):
        if path not in seen_paths:
            seen_paths.add(path)
            occurrences.append({"path": path, "kind": "key"})
    return {"occurrences": occurrences, "mentions": mentions}


def _rename_key(mapping, old: str, new: str) -> None:
    """dict / CommentedMap のキーを位置・コメントを保ってリネームする。"""
    if hasattr(mapping, "insert"):  # ruamel CommentedMap
        pos = list(mapping.keys()).index(old)
        value = mapping.pop(old)
        mapping.insert(pos, new, value)
        ca = getattr(mapping, "ca", None)
        if ca is not None and old in ca.items:
            ca.items[new] = ca.items.pop(old)
    else:  # 素の dict（挿入順維持で再構築）
        items = [(new if k == old else k, v) for k, v in mapping.items()]
        mapping.clear()
        mapping.update(items)


def apply_rename(
    data, old: str, new: str, *, ctx: str | None = None, agg: str | None = None
) -> tuple[list[str], list[str], list[str]]:
    """data（ruamel round-trip オブジェクト推奨）内の識別子 old を new に置換する。

    完全一致の dict キー / 文字列値のみ置換。散文中の部分一致は触らず mentions で返す。

    Returns: (replaced_paths, mention_paths, conflict_paths)
      - conflict_paths: キーリネーム先 new が同じ mapping に既存で、リネームすると
        キー重複になる箇所。**衝突があると置換は一切行わない**（呼び出し側で中断する）。
    """
    pattern = _boundary_re(old)
    key_renames: list[tuple[Any, str]] = []   # (mapping, path)
    value_sets: list[tuple[Any, Any, str]] = []  # (container, key_or_index, path)
    mentions: list[str] = []
    conflicts: list[str] = []

    def visit(kind: str, container, key, path: str) -> None:
        if kind == "key":
            if key == old:
                if new in container:
                    conflicts.append(path)
                else:
                    key_renames.append((container, path))
            return
        val = container[key]
        if val == old:
            value_sets.append((container, key, path))
        elif isinstance(val, str) and pattern.search(val):
            mentions.append(path)

    seen_ids: set[tuple[int, Any]] = set()

    def visit_once(kind: str, container, key, path: str) -> None:
        sig = (id(container), key, kind)
        if sig in seen_ids:
            return
        seen_ids.add(sig)
        visit(kind, container, key, path)

    # lang.states の `Agg.STATE` キーと --agg 時の素のキー（走査より先に列挙する。--agg では
    # lang.states 自体は走査ルートに入らない）
    state_keys = list(_lang_state_keys(data, old, ctx=ctx, agg=agg))
    for node, prefix in _iter_roots(data, ctx, agg):
        _walk(node, prefix, visit_once)
    key_paths = {p for _m, p in key_renames}
    state_ops = []
    for states, key, path, mode, prefix in state_keys:
        if path in key_paths:
            continue  # 素のキーとして既に改名対象
        new_key = new if mode == "rename" else f"{prefix}.{new}"
        if new_key in states:
            conflicts.append(path)
        else:
            state_ops.append((states, key, new_key, path, mode))

    if conflicts:
        return [], mentions, conflicts

    replaced: list[str] = []
    for mapping, path in key_renames:
        _rename_key(mapping, old, new)
        replaced.append(path)
    for container, key, path in value_sets:
        container[key] = new
        replaced.append(path)
    for states, key, new_key, path, mode in state_ops:
        if mode == "add":
            states[new_key] = states[key]  # 共有の素のキーは残し、この集約用に書き分ける
            replaced.append(f"{path} → {new_key}（共有の '{key}' は残して書き分け）")
        else:
            _rename_key(states, key, new_key)
            replaced.append(path)
    return replaced, mentions, []


# ============================================================
# purge（概念 1 つの削除: refs が拾う参照を一括で消す）
# ============================================================

# 値が name と一致したとき「その要素ごと消す」キー（要素の識別子そのもの）
_ELEMENT_ID_KEYS = {"name", "id"}
# 値が name と一致したとき、その要素ごと消すリスト要素（要素の主語がその識別子）
#   transitions[].via … その CMD で起きる遷移
#   brs[].evt        … その EVT の分岐
_ELEMENT_BY_KEY = {("transitions", "via"), ("brs", "evt"), ("events", "name"), ("params", "name")}
# 値が name と一致したとき、そのキーだけ消す（参照の取り外し。要素は残す）
_DROP_KEY = {"next", "entry", "terminal", "qry", "pol"}


def _walk_with_parents(node, path: str, parents: list, visit) -> None:
    """_walk と同じ走査に、祖先の [(container, key_or_index, path)] を添える。"""
    if isinstance(node, dict):
        for k in list(node.keys()):
            v = node[k]
            kp = f"{path}.{k}" if path else str(k)
            visit("key", node, k, kp, parents)
            if isinstance(k, str) and k in EXCLUDED_VALUE_KEYS:
                continue
            if isinstance(v, str):
                visit("value", node, k, kp, parents)
            else:
                _walk_with_parents(v, kp, parents + [(node, k, kp)], visit)
    elif isinstance(node, list):
        for i in range(len(node)):
            v = node[i]
            ip = f"{path}[{i}]"
            if isinstance(v, str):
                visit("item", node, i, ip, parents)
            else:
                _walk_with_parents(v, ip, parents + [(node, i, ip)], visit)


def plan_purge(data, name: str, *, ctx: str | None = None, agg: str | None = None) -> list[dict]:
    """識別子 name を消すための操作の一覧を作る（data は変更しない）。

    各操作: {"op", "path", "container", "key", "note"}
      - delete-key     … dict のキー（lang.cmds.<name> など）を消す
      - remove-item    … 文字列リストの要素（aggs / states / trgs.evts / cancel_on / transitions.from[] …）を消す
      - delete-element … name を識別子に持つ要素（scenarios[name=…] / aggregates[name=…] / policies[name=…] /
                         transitions[via=…] / brs[evt=…] / events[name=…]）をリストから消す
      - drop-ref       … 参照だけを外す（next / entry / terminal / qry / pol のキーを消す）
      - manual         … 自動では消せない参照（scenario の cmd / evt、policy の trg / cmd など）。手で直す
    """
    ops: list[dict] = []

    def elem_of(parents: list, container) -> tuple | None:
        """container（dict）を要素として持つ親リストと index を返す。"""
        if len(parents) >= 1:
            plist, idx, ppath = parents[-1]
            if isinstance(plist, list) and plist[idx] is container:
                return plist, idx, ppath
        return None

    def list_name(parents: list) -> str | None:
        """要素を持つリストのキー名（scenarios / transitions / brs …）。"""
        if len(parents) >= 2:
            _c, k, _p = parents[-2]
            return k if isinstance(k, str) else None
        return None

    def visit(kind: str, container, key, path: str, parents: list) -> None:
        if kind == "key":
            if key == name:
                ops.append({"op": "delete-key", "path": path, "container": container, "key": key})
            return
        if container[key] != name:
            return
        if kind == "item":
            ops.append({"op": "remove-item", "path": path, "container": container, "key": key})
            return
        el = elem_of(parents, container)
        lname = list_name(parents)
        if el and (key in _ELEMENT_ID_KEYS and lname not in (None,) or (lname, key) in _ELEMENT_BY_KEY):
            plist, idx, ppath = el
            ops.append({"op": "delete-element", "path": ppath, "container": plist, "key": idx,
                        "note": f"{key}: {name}"})
        elif key in _DROP_KEY:
            ops.append({"op": "drop-ref", "path": path, "container": container, "key": key})
        else:
            ops.append({"op": "manual", "path": path, "container": container, "key": key})

    for node, prefix in _iter_roots(data, ctx, agg):
        _walk_with_parents(node, prefix, [], visit)
    # 消える要素の中の操作は不要（親ごと消える）
    deleted = [o["path"] for o in ops if o["op"] == "delete-element"]

    def inside(p: str) -> bool:
        return any(p != d and (p.startswith(d + ".") or p.startswith(d + "[")) for d in deleted)

    out, seen = [], set()
    for o in ops:
        if inside(o["path"]) or o["path"] in seen:
            continue
        seen.add(o["path"])
        out.append(o)
    return out


def apply_purge(ops: list[dict]) -> None:
    """plan_purge の操作を適用する（manual は触らない）。リストは後ろの index から消す。"""
    removals: dict[int, tuple[list, set[int]]] = {}
    for o in ops:
        if o["op"] in ("delete-key", "drop-ref"):
            if o["key"] in o["container"]:
                del o["container"][o["key"]]
        elif o["op"] in ("remove-item", "delete-element"):
            lst = o["container"]
            removals.setdefault(id(lst), (lst, set()))[1].add(o["key"])
    for lst, idxs in removals.values():
        for i in sorted(idxs, reverse=True):
            del lst[i]
