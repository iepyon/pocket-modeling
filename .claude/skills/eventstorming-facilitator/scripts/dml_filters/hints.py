"""DML パスの期待型ヒント（dmlctl hint）の実装。

`set/add/update` の最大の摩擦は型非対称（`queries[].users` は文字列 /
`queries[].sources` は配列 / `brs[].pol` は文字列・配列どちらも可 ...）による
書き込みリトライ。本モジュールは `references/dml.schema.yaml`（JSON Schema
Draft 2020-12）を歩いて、指定パスの **期待型・enum・pattern・必須キー** と
`--value` に渡すリテラル例を **書き込み前に** 提示する。

`--dry-run`（書いてから検証）に対する「書く前の案内」。

パス文法は dmlctl の set/add と同じドット区切り。数値インデックス
（`scenarios.3.cmd`）・セレクタ（`contexts[name=billing].lang`）・明示 `[]`
（`scenarios[].brs[].pol`）はいずれも「配列の要素へ降りる」と解釈する。
リスト名の直後にキーを書いた場合（`queries.users`）は items へ自動で降りる。
"""

from __future__ import annotations

import re
from typing import Any

# 「配列の要素へ降りる」ことを表す内部マーカー
_ITEM = object()

_SELECTOR_RE = re.compile(r"^([^\[\]]+)\[[^\[\]]*\]$")  # base[...] / base[]


def _split_path(path: str) -> list[str]:
    """ドットで割る。`[...]` の中のドット（選択値の一部）では割らない。"""
    parts, buf, depth = [], [], 0
    for ch in path:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        if ch == "." and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def parse_hint_path(path: str) -> list:
    """ドット区切りパスをセグメント列（str | _ITEM）に変換する。"""
    segments: list = []
    for seg in _split_path(path):
        if not seg:
            continue
        m = _SELECTOR_RE.match(seg)
        if m:
            segments.append(m.group(1))
            segments.append(_ITEM)
        elif seg.isdigit():
            segments.append(_ITEM)
        else:
            segments.append(seg)
    return segments


def _resolve(schema: dict, node: dict) -> tuple[dict, str | None]:
    """$ref チェーンを解決し、(実体ノード, 最後の $defs 名 or None) を返す。"""
    ref_name = None
    seen = set()
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if ref in seen:
            break  # 循環ガード
        seen.add(ref)
        if not ref.startswith("#/$defs/"):
            break
        ref_name = ref.split("/")[-1]
        node = (schema.get("$defs") or {}).get(ref_name) or {}
    return node, ref_name


def _children(schema: dict, node: dict, seg) -> list[dict]:
    """1 セグメント分降りた先の候補スキーマノードを返す（oneOf は全分岐を試す）。"""
    node, _ = _resolve(schema, node)
    if "oneOf" in node:
        out: list[dict] = []
        for alt in node["oneOf"]:
            out.extend(_children(schema, alt, seg))
        return out
    if seg is _ITEM:
        items = node.get("items")
        return [items] if isinstance(items, dict) else []
    # seg はキー名
    if isinstance(node.get("items"), dict):
        # リスト名の直後にキー → items へ自動で降りる（`queries.users` 許容）
        return _children(schema, node["items"], seg)
    props = node.get("properties") or {}
    if seg in props:
        return [props[seg]]
    ap = node.get("additionalProperties")
    if isinstance(ap, dict):
        return [ap]  # 任意キーの辞書（lang.cmds.<EnId> など）
    return []


def _valid_keys(schema: dict, nodes: list[dict]) -> list[str]:
    """候補ノード群で受け付けられるキー名の一覧（エラーメッセージ用）。"""
    keys: set[str] = set()
    for node in nodes:
        node, _ = _resolve(schema, node)
        if "oneOf" in node:
            keys.update(_valid_keys(schema, node["oneOf"]))
            continue
        if isinstance(node.get("items"), dict):
            keys.update(_valid_keys(schema, [node["items"]]))
            continue
        keys.update((node.get("properties") or {}).keys())
    return sorted(keys)


def _short(schema: dict, node: dict, depth: int = 0) -> str:
    """プロパティ一覧用の短い型ラベル。

    depth=0 の object は 1 階層だけプロパティ名を展開する
    （`object{name, type, vision}` のように）。depth>=1 では名前だけに潰して
    無限再帰を防ぐ。array の要素も depth を引き継ぐ。
    """
    node, ref = _resolve(schema, node)
    if "oneOf" in node:
        return " | ".join(_short(schema, alt, depth) for alt in node["oneOf"])
    if "enum" in node:
        return f"enum[{', '.join(map(str, node['enum']))}]"
    t = node.get("type")
    if t == "array":
        items = node.get("items")
        inner = _short(schema, items, depth) if isinstance(items, dict) else "any"
        return f"array<{inner}>"
    if t == "object" or "properties" in node:
        props = node.get("properties") or {}
        if depth < 1 and props:
            inner = ", ".join(props.keys())
            base = ref or "object"
            return f"{base}{{{inner}}}"
        return ref or "object"
    if ref:
        return f"{ref}({t or 'string'})"
    return t or "any"


def _not_keys(node) -> list[str]:
    """`not: {required: [a]}` / `not: {anyOf: [{required: [a]}, {required: [b]}]}` から禁止キーを取り出す。"""
    if not isinstance(node, dict):
        return []
    out = list(node.get("required") or [])
    for alt in node.get("anyOf") or []:
        if isinstance(alt, dict):
            out += [k for k in alt.get("required") or [] if k not in out]
    return out


def _conditional_and_exclusive(node: dict) -> tuple[list[str], list[str]]:
    """object ノードの allOf / node 直下 not から、条件付き必須と排他制約を抽出する。

    - if-then（`{if: {required:[k], properties:{k:{const:v}}}, then:{required:[r,...]}}`）
      → 「k: v のとき r 必須」（例: policy の bulk: true → qry 必須）
    - not.required（`{not: {required:[a, b]}}`。allOf 要素 or node 直下の両方）
      → 「a と b は同時指定不可」（例: policy の trg / trgs 排他）
    """
    conditional: list[str] = []
    exclusive: list[str] = []

    def _add_not(sub: dict) -> None:
        req = ((sub or {}).get("required")) or []
        if len(req) >= 2:
            exclusive.append(" と ".join(req) + " は同時指定不可")

    def _add_if_then(sub: dict) -> None:
        cond = sub.get("if") or {}
        then = sub.get("then") or {}
        cond_req = cond.get("required") or []
        then_req = then.get("required") or []
        then_not = _not_keys(then.get("not"))
        if not then_req and not then_not:
            return
        cond_props = cond.get("properties") or {}
        parts = []
        # required に無くても properties の const は条件（例: invariant の kind: safety）
        keys = list(cond_req) + [k for k in cond_props if k not in cond_req]
        for k in keys:
            const = (cond_props.get(k) or {}).get("const")
            if const is None:
                parts.append(f"{k} があるとき" if k in cond_req else k)
            elif isinstance(const, bool):
                parts.append(f"{k} が {'true' if const else 'false'}")
            else:
                parts.append(f"{k} が {const}")
        trigger = " かつ ".join(parts) if parts else "条件成立時"
        trigger = trigger.removesuffix("のとき").rstrip()
        msg = f"{trigger} のとき"
        if then_req:
            msg += f" {', '.join(then_req)} 必須"
        if then_not:
            msg += ("、" if then_req else " ") + f"{' / '.join(then_not)} は書けない"
        conditional.append(msg)

    for sub in node.get("allOf") or []:
        if not isinstance(sub, dict):
            continue
        if "not" in sub:
            _add_not(sub["not"])
        if "if" in sub and "then" in sub:
            _add_if_then(sub)
    if isinstance(node.get("not"), dict):
        _add_not(node["not"])
    return conditional, exclusive


def _describe(schema: dict, node: dict) -> dict:
    """ヒント表示用の構造化された型記述を返す。"""
    node, ref = _resolve(schema, node)
    if "oneOf" in node:
        return {"oneOf": [_describe(schema, alt) for alt in node["oneOf"]]}
    d: dict[str, Any] = {}
    if ref:
        d["ref"] = ref
    if "enum" in node:
        d["type"] = node.get("type", "string")
        d["enum"] = list(node["enum"])
        return d
    t = node.get("type")
    if t == "array":
        d["type"] = "array"
        items = node.get("items")
        if isinstance(items, dict):
            d["items"] = _describe(schema, items)
        if "minItems" in node:
            d["minItems"] = node["minItems"]
        return d
    if t == "object" or "properties" in node or isinstance(node.get("additionalProperties"), dict):
        d["type"] = "object"
        if node.get("required"):
            d["required"] = list(node["required"])
        conditional, exclusive = _conditional_and_exclusive(node)
        if conditional:
            d["conditional"] = conditional
        if exclusive:
            d["exclusive"] = exclusive
        props = node.get("properties") or {}
        if props:
            d["properties"] = {k: _short(schema, v) for k, v in props.items()}
        ap = node.get("additionalProperties")
        if isinstance(ap, dict):
            d["additionalProperties"] = _short(schema, ap)
            d.setdefault("note", "任意キーの辞書（キー名は自由、値は上記型）")
        return d
    d["type"] = t or "any"
    if "pattern" in node:
        d["pattern"] = node["pattern"]
    return d


_REF_EXAMPLES = {
    "pascalCase": "SomeName",
    "contextName": "some-context",
    "upperSnake": "SOME_STATE",
}


def _literal(schema: dict, node: dict, depth: int = 0) -> str:
    """YAML リテラル例（シェルクォート無し）を生成する。ネストは深さ 4 まで（必須キーだけ展開）。"""
    node, ref = _resolve(schema, node)
    if "oneOf" in node:
        # ネスト内の oneOf は先頭の分岐で代表させる（トップの oneOf は呼び出し側が展開）
        return _literal(schema, node["oneOf"][0], depth)
    if "enum" in node:
        v = node["enum"][0]
        return f'"{v}"' if isinstance(v, str) else str(v)
    if ref in _REF_EXAMPLES:
        return _REF_EXAMPLES[ref]
    t = node.get("type")
    if t == "string":
        # トップレベルのスカラー文字列は「クォートして渡す」を明示（session.phase 型の落とし穴対策）。
        # ネスト内（flow mapping 中）は bare word で十分。
        return '"テキスト"' if depth == 0 else "テキスト"
    if t == "boolean":
        return "true"
    if t in ("integer", "number"):
        return "1"
    if t == "array":
        items = node.get("items")
        if isinstance(items, dict) and depth < 5:
            return f"[{_literal(schema, items, depth + 1)}]"
        return "[...]"
    if t == "object" or "properties" in node:
        req = list(node.get("required") or [])
        props = node.get("properties") or {}
        fixed: dict[str, str] = {}
        # 条件付き必須（allOf の if-then）は先頭の分岐を例にとる（例: invariant は kind: safety → never 必須）
        for sub in node.get("allOf") or []:
            if not isinstance(sub, dict) or "if" not in sub or "then" not in sub:
                continue
            cprops = (sub["if"] or {}).get("properties") or {}
            consts = {k: v.get("const") for k, v in cprops.items() if isinstance(v, dict) and "const" in v}
            if not consts or any(k in fixed for k in consts):
                continue
            if any(isinstance(c, bool) for c in consts.values()):
                continue  # bool の条件（bulk: true など）は任意機能なので例に含めない
            for k, c in consts.items():
                fixed[k] = str(c)
                if k not in req:
                    req.append(k)
            for k in (sub["then"] or {}).get("required") or []:
                if k not in req:
                    req.append(k)
            break
        if req and depth < 5:
            inner = ", ".join(
                f"{k}: {fixed[k] if k in fixed else _literal(schema, props.get(k, {}), depth + 1)}" for k in req
            )
            return f"{{{inner}}}"
        return "{key: value}"
    return "..."


def _example(schema: dict, candidates: list[dict], path: str) -> str:
    """最終ノード群からコピペ可能な CLI 例を組み立てる。

    - 配列パス → `add --to=<path> --item='<要素例>'`（要素追加が典型操作）
    - それ以外 → `set --path=<path> --value='<例>'`。oneOf は全分岐を「または」で並記
    """
    resolved = [_resolve(schema, c)[0] for c in candidates]
    if len(resolved) == 1 and "oneOf" not in resolved[0] and resolved[0].get("type") == "array":
        items = resolved[0].get("items")
        item_lit = _literal(schema, items, 1) if isinstance(items, dict) else "..."
        return f"add --to={path} --item='{item_lit}'"

    lits: list[str] = []
    for cand in candidates:
        node, _ = _resolve(schema, cand)
        # oneOf でなければ元ノードを渡す（resolve 済みノードだと $ref 名が落ちて
        # pascalCase 等の例示が汎用文字列に化ける）
        alts = node["oneOf"] if "oneOf" in node else [cand]
        for alt in alts:
            lit = _literal(schema, alt)
            if lit not in lits:
                lits.append(lit)
    return " または ".join(f"set --path={path} --value='{lit}'" for lit in lits)


# 型だけでは分からない「何を書くか」と、取り違えやすい値の正しい例。
# キーは選択子を `[]` に正規化したパスの**末尾一致**（例 `transitions[].via` は
# `aggregates[].transitions[].via` にも `aggregates[name=X].transitions[].via` にも当たる）。
# 配列とその要素（`brs` と `brs[]`）は同じ注記を使うので、キーは末尾の `[]` なしで 1 つだけ書く。
_PATH_NOTES: dict[str, dict[str, str]] = {
    "transitions[].via": {
        "meaning": "この遷移を起こすコマンド名（scenarios[].cmd / policies[].cmd の値）。イベント名ではない（イベント名を書くと dangling_cmd になる）",
        "correct": "via: ConfirmOrder   # ✕ via: OrderConfirmed",
    },
    "transitions": {
        "meaning": "状態遷移の配列。各要素の via はコマンド名",
        "correct": "add --to='aggregates[name=Order].transitions' --item='{from: PLACED, to: CONFIRMED, via: ConfirmOrder}'",
    },
    "events[].params": {
        "meaning": "イベントのペイロード属性。要素は文字列ではなく {name, type, required, note} の辞書",
        "correct": "params: [{name: orderId, type: string, required: true}]   # ✕ params: [orderId]",
    },
    "events": {
        "meaning": "この集約が発行するイベントの配列。シナリオの evt から不足分を足すなら dmlctl derive-agg-events",
        "correct": "add --to='aggregates[name=Order].events' --item='{name: OrderPlaced, params: [{name: orderId, type: string}]}'",
    },
    "attrs": {
        "meaning": "集約の属性。要素は {name, type, required, note} の辞書（文字列の配列ではない）",
        "correct": "attrs: [{name: orderId, type: string, required: true}]",
    },
    "brs": {
        "meaning": "同じトランザクション内の分岐。cond が成り立てば evt が起きる。next（その分岐の続き）と terminal（その分岐でフローが終わる narratives[].id）はどちらか一方だけ",
        "correct": "{cond: 在庫あり, evt: StockReserved, next: システムが出荷を手配する}  /  {cond: 在庫なし, evt: StockShortage, terminal: alt-shortage}",
    },
    "brs[].terminal": {
        "meaning": "この分岐が起きたらフローが終わる narratives[].id（next と同時には書けない）",
        "correct": "terminal: alt-shortage",
    },
    "brs[].next": {
        "meaning": "この分岐の続きのシナリオ名（scenarios[].name・日本語）。terminal と同時には書けない",
        "correct": "next: システムが出荷を手配する",
    },
    "scenarios[].next": {
        "meaning": "次のシナリオ名（scenarios[].name・日本語）。フローで分かれるなら {<narratives[].id>: <シナリオ名>} の辞書。POLICY が自動で起動する CMD のシナリオへは next でつながない（POLICY が担う）",
        "correct": "next: 店員が注文を受け付ける   /   next: {happy: 店員が注文を受け付ける, alt-cancel: 客が注文を取り消す}",
    },
    "scenarios[].ctx": {
        "meaning": "所属 BC の名前。contexts[] に宣言されている必要がある（無いと日本語ラベルの置き場がない）。フェーズ 3 は仮の slug でよいが、同じターンに contexts[] にも作る",
        "correct": "ctx: ordering   （先に add --to=contexts --item='{name: ordering, label_ja: 注文}'）",
    },
    "policies[].cmd": {
        "meaning": "trg のイベントを受けて自動で起動するコマンド。同じ CMD を別シナリオの next から直接呼ばない",
        "correct": "{name: ReserveRoastOnLowStock, ctx: roasting, trg: StockRunLow, cmd: ScheduleRoast, agg: RoastBatch}",
    },
    "decisions[].decided_by": {
        "meaning": "誰が選んだか。user=本人／ai-default=「おまかせ」で AI／ai-persona=自動実行で AI が顧客像に沿って代わりに選んだ／ai-assumed=AI の仮置き。ai-* は本人未確認",
        "correct": "decided_by: ai-persona",
    },
    "decisions[].options[].why_not": {
        "meaning": "不採用の理由（業務の言葉で、その案固有の不利点）。理由が分からなければ省略してよい（定型文で埋めない）",
        "correct": "why_not: 焙煎のたびに全量を量り直すことになり、朝の仕込みに 30 分余計にかかる",
    },
    "invariants": {
        "meaning": "集約をまたぐ性質（モデル検査の対象）。kind: safety は never（同時に成り立ってはいけない状態の組）が必須で when / eventually は書けない。kind: liveness は when と eventually が必須で never は書けない",
        "correct": "add --to=invariants --item='{name: NoDoubleBooking, kind: safety, never: [{agg: Slot, in: [BOOKED]}, {agg: Reservation, in: [CANCELLED]}]}'   /   add --to=invariants --item='{name: ClaimEventuallyClosed, kind: liveness, when: {agg: Claim, in: [SUBMITTED]}, eventually: {agg: Claim, in: [PAID, REJECTED]}}'",
    },
    "brs[].after": {
        "meaning": "タイムアウト分岐の待ち時間（自然文）。「入金が無いまま 1 週間」のように、何も起きずに時間が過ぎたときの分岐に書く。AI が仮に置いた数字なら同じ分岐に decided_by: ai-assumed",
        "correct": "{cond: 入金が無いまま期限を過ぎた, evt: PaymentOverdue, after: 請求から 14 日, decided_by: ai-assumed}",
    },
    "policies[].within": {
        "meaning": "EVENTUAL-TX の遅れの上限（自然文・最大の遅れ）。「〜後に起動する」（最低の待ち）は within ではなく timer.after で書く",
        "correct": "within: 翌営業日まで   # ✕ within: 30日後に督促（→ timer: {after: 30日}）",
    },
    "policies[].timer": {
        "meaning": "時間で起きる POLICY。trg / trgs のイベントの後、after だけ待って起動する。cancel_on のイベントが先に起きたら起動しない。repeat: true は起動後も同じ条件で繰り返す（止める条件は cancel_on / requires）",
        "correct": "{name: RemindDocumentsOnRequested, ctx: claims, trg: DocumentsRequested, cmd: RemindDocuments, timer: {after: 14日, cancel_on: [DocumentsReceived], repeat: true}}",
    },
    "policies[].timer.after": {
        "meaning": "trg / trgs のイベントから起動までに待つ時間（自然文）。AI の仮置きなら timer.decided_by: ai-assumed",
        "correct": "after: 請求完了から 30 日",
    },
    "policies[].timer.cancel_on": {
        "meaning": "先に起きたらタイマーを取り消すイベント名（EVT・PascalCase）の配列",
        "correct": "cancel_on: [DocumentsReceived, ClaimWithdrawn]",
    },
    "policies[].rules": {
        "meaning": "POLICY のガード（いつ起動してよいか・しないか。自然文の {rule, why}）。機械検査に効かせるなら requires も書く",
        "correct": "rules: [{rule: 支払い保留中は振り込まない, why: 保留は不正の疑いがあるとき}]",
    },
    "requires": {
        "meaning": "実行の前提（他の集約の状態。読み取りのみ）。{agg, in: [状態]} の配列。モデル検査は前提を満たすときだけ配送・分岐する（scenarios / policies / brs[] に書ける）。instances が 2 以上の集約では既定が「いずれかの件が in」。every: true で「すべての件が in」、none: true で「どの件も in でない」",
        "correct": "requires: [{agg: Claim, in: [APPROVED]}, {agg: WaitlistEntry, none: true, in: [WAITING]}]",
    },
    "narratives[].via": {
        "meaning": "このフローが通る分岐の指定 {シナリオ名: その brs[].evt}。entry や途中のシナリオに分岐があるとき、どの分岐をたどるかを書く（書かないと先頭の分岐をたどり、代替の流れがハッピーパスと同じ道になる）",
        "correct": "set --path='narratives[id=alt-overdue].via' --value='{システムが期限を確かめる: PaymentOverdue}'",
    },
    "contexts[].external": {
        "meaning": "自社で変えられない外部システム・他社（3PL・会計パッケージ・取引先 EDI など）なら true。サブドメイン分類・集約・語彙の網羅チェックの対象外になり、HTML では外部として描く",
        "correct": "add --to=contexts --item='{name: accounting-package, label_ja: 会計パッケージ, external: true, type: SYSTEM}'",
    },
    "decided_by": {
        "meaning": "誰が決めたか（省略時は user）。user=本人／ai-default=「おまかせ」で AI／ai-persona=自動実行で AI が顧客像に沿って代わりに選んだ／ai-assumed=AI の仮置き（数字・期間など・本人未確認）。aggregates / scenarios / policies / invariants / contexts / brs[] / timer / decisions に書ける。ai-* は view --view=ai-decided に出る",
        "correct": "decided_by: ai-assumed",
    },
    "contexts": {
        "meaning": "BC の宣言。日本語ラベルは lang（cmds/evts/actors/aggs/pols/states …）に登録する",
        "correct": "add --to=contexts --item='{name: ordering, label_ja: 注文, lang: {cmds: {PlaceOrder: 注文する}, evts: {OrderPlaced: 注文された}}}'",
    },
}


def _path_note(segments: list) -> dict[str, str] | None:
    """`parse_hint_path` のセグメント列に当たる注記（最も長い末尾一致）を返す。"""
    norm = ""
    for seg in segments:
        norm += "[]" if seg is _ITEM else ("." if norm else "") + str(seg)
    if norm.endswith("[]"):
        norm = norm[:-2]
    # `policies.timer` と `policies[].timer` を同じに扱う（[] の有無は問わない）
    flat = norm.replace("[]", "")
    best = None
    for key, note in _PATH_NOTES.items():
        k = key.replace("[]", "")
        if (flat == k or flat.endswith("." + k)) and (best is None or len(key) > len(best[0])):
            best = (key, note)
    return best[1] if best else None


def resolve_hint(schema: dict, path: str) -> dict:
    """パスの期待型ヒントを返す。解決不能なら {"error", "valid_keys"} を返す。"""
    segments = parse_hint_path(path)
    if not segments:
        return {"error": "path が空です"}
    candidates: list[dict] = [schema]
    walked: list[str] = []
    for seg in segments:
        next_candidates: list[dict] = []
        for cand in candidates:
            next_candidates.extend(_children(schema, cand, seg))
        if not next_candidates:
            label = "[]" if seg is _ITEM else str(seg)
            return {
                "error": f"パス '{path}' の '{label}' が schema に見つかりません"
                + (f"（'{'.'.join(walked)}' まで解決）" if walked else ""),
                "valid_keys": _valid_keys(schema, candidates),
            }
        candidates = next_candidates
        walked.append("[]" if seg is _ITEM else str(seg))

    if len(candidates) == 1:
        hint = _describe(schema, candidates[0])
    else:
        hint = {"oneOf": [_describe(schema, c) for c in candidates]}
    out = {"path": path, "hint": hint, "example": _example(schema, candidates, path)}
    note = _path_note(segments)
    if note:
        out["meaning"] = note["meaning"]
        out["correct_example"] = note["correct"]
    return out
