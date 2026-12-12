#!/usr/bin/env python3
"""dmlctl — DML（YAML）に対する観点別 I/O CLI。

AI ファシリテーターが `.dml.yaml` 全文を Read/Edit する代わりに、本 CLI 経由で
**観点別スライス**だけを読み書きするための薄い API。LLM コンテキストの圧迫を抑えつつ、
構造化された編集を可能にする。

PreToolUse hook（block_direct_dml.py）と組み合わせると、AI からは本 CLI が
DML ファイルへの **唯一の I/O 経路** になる。

## サブコマンド

    dmlctl view  <file> --view=<name> [--out yaml|json] [--name <id>]
        観点別 YAML スライスを stdout に出力する（Read 代替）。
        `--view=full` は全文を返す（安全弁）。`--view=top-level-keys` は構造概要のみ。

    dmlctl init  <file> --session-id=<id> --domain=<name> [--goal=...] [--started-at=...]
        テンプレートから新規 DML ファイルを作成する（Write 代替）。
        既存ファイルがあれば拒否する（上書き事故防止）。

    dmlctl set   <file> --path=<a.b.c> (--value=<lit> | --value-file=<path>)
        単一フィールドを更新する。長文は --value-file で渡す（シェル引数上限回避）。

    dmlctl add   <file> --to=<list-path> (--item=<lit> | --item-file=<path>)
        リストに要素を 1 件追加する。--item-file の中身が YAML のリストなら各要素を追加する。

    dmlctl update <file> --path=<list-path> --where=<key=value> \
                  (--set-key=<k> --value=<v> | --merge-yaml=<dict-lit> | --unset-key=<k>)
        リスト内の特定要素を find & update する。--unset-key はキーを消す（null を書かない）。
        --merge-yaml はリストを丸ごと置き換える（置き換えたら警告する）。

    dmlctl remove <file> --path=<a.b.c> [--where=<key=value> ...]
        フィールド/要素を削除する。--where 指定時はリスト内検索で削除（複数指定可・どれかに当たる要素）。
        --where なしの --path=a.b.c は dict のキー削除（例: scenarios.3.next）。

    dmlctl purge <file> --name=<identifier> [--ctx=<bc> | --agg=<Agg>] [--apply] [--dry-run]
        識別子 1 つ（概念 1 つ）を refs が拾う参照ごと消す。既定は計画の表示だけ。--apply で実行。
        lang のキー・名簿のリスト要素・その名前の要素（scenarios[name=…]・transitions[via=…]・
        brs[evt=…]・events[name=…]）・next/entry/terminal の参照を消し、cmd/evt/trg などは「手で直す」と報告。

    dmlctl refs   <file> --name=<identifier> [--ctx=<bc> | --agg=<Agg>]
        識別子の全出現箇所（完全一致）と散文中の言及（部分一致）を JSON で列挙する。
        rename の事前調査・影響範囲の確認に使う。終了コードは常に 0。
        --expect-none を付けると、識別子として 1 件でも残っていれば exit 1（改名・削除の確かめ用。散文中の言及は数えない）。

    dmlctl rename <file> --from=<old> --to=<new> [--ctx=<bc> | --agg=<Agg>] [--dry-run]
        識別子を全出現箇所で一括リネームする（完全一致のみ。`Event` は `EventId` に触れない）。
        原則「refs が拾う参照は rename がすべて置き換える」（lang のキー・lang.states の `Agg.STATE`・
        invariants / requires / brs[].requires・transitions の from（配列）/ to・brs[].to・
        narratives の entry / via・timer.cancel_on を含む）。散文中の言及は置換せず ⚠ で報告する。
        --ctx で BC 内に限定、--agg で集約 1 つに限定（同じ BC の 2 集約が同じ状態名を持つとき）。

    dmlctl hint --path=<a.b.c>
        パスの期待型（型/enum/pattern/必須キー）と --value リテラル例を schema から提示する。
        set/add/update の **書き込み前** に型非対称（users=文字列 / sources=配列 /
        brs[].pol=両可 など）を確認する用途。ファイル引数は不要（schema のみ参照）。

    dmlctl advance <file> [--phase=<v>] [--status=<text>]
        session.phase を次のフェーズへ進める（--phase で任意指定・enum 検証つき）。
        `set --path=session.phase --value='"3"'` のクォート落とし穴を回避する糖衣。

    dmlctl action <file> --id=<id> [--not-done]
        actions[].done を id 指定でトグルする糖衣（既定は done: true）。

    dmlctl derive-agg-events <file> [--agg=<Name>] [--dry-run]
        scenarios[].agg / policies[].agg が指す集約の events[] に、シナリオ・ポリシーの
        evt（brs[].evt を含む）のうち未宣言のものを {name} だけで足す（params は後で埋める）。

    dmlctl check <file> (--check=<name> | --all)
        構造チェック観点を実行し、違反を JSON で stdout に出力する。

    dmlctl validate <file>
        JSON Schema 全体検証を実行する（validate_dml.py のラッパー）。

    dmlctl build <file> [--all]
        HTML を再生成する（eventstorming_build.py のラッパー）。

    dmlctl quint <file> [--out F] [--duplicates] [--check] [--run] [--verify]
        集約・POLICY 連鎖を Quint の状態遷移系に変換し、invariants[] を検査する
        （dml_to_quint.py のラッパー。--check / --run / --verify は quint CLI が必要）。
        --check（標準）は TLC で網羅検査し、反例を手順に要約、各条件の到達も確かめる。
        不変条件ごとに影響しうる部分だけを切り出して検査する（--no-slice で全体）。

## view / check 一覧

    dmlctl views      # 利用可能な view 名を列挙
    dmlctl checks     # 利用可能な check 名を列挙

## ruamel.yaml について

set/add/remove/update/init は `pip install ruamel.yaml` が必要。未導入時は明示的にエラー終了する。

## 書き込み後の自動処理

set/add/remove/update/init は成功後に build + validate を自動実行する
（DML への直接の Read/Edit/Write は PreToolUse フックで止まるため、後処理は dmlctl が受け持つ。
Bash の `sed -i` などはフックを通らず、検証も再ビルドもされない）。
`--no-postprocess` で build を抑止可能（主にテスト用途）。その場合も schema 検証だけは行い、
違反があれば表示して終了コード 1 を返す（書き込みは行う）。
`dist/eventstorming/<session>-artifact.html` が既にあれば `--artifact` のビルドも行い、再公開を促す。

## 未知の引数

`dmlctl quint` は、dmlctl が知らない引数を dml_to_quint.py にそのまま渡す。
"""

from __future__ import annotations

import argparse
import functools
import io
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml  # PyYAML
except ImportError:  # pragma: no cover
    print("❌ PyYAML が必要です（`pip install pyyaml`）", file=sys.stderr)
    sys.exit(1)

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from dml_filters.views import VIEWS  # noqa: E402
from dml_filters.checks import CHECKS, finding_to_dict, run_check  # noqa: E402
from dml_filters.shared import PHASES  # noqa: E402
from dml_filters.refs import apply_purge, apply_rename, collect_refs, plan_purge  # noqa: E402
from dml_filters.hints import resolve_hint  # noqa: E402


TEMPLATE_PATH = SCRIPT_DIR.parent / "references" / "template.dml.yaml"
BUILD_SCRIPT = SCRIPT_DIR / "eventstorming_build.py"
VALIDATE_SCRIPT = SCRIPT_DIR / "validate_dml.py"
QUINT_SCRIPT = SCRIPT_DIR / "dml_to_quint.py"
SCHEMA_PATH = SCRIPT_DIR.parent / "references" / "dml.schema.yaml"
# eventstorming_build.py の DEFAULT_OUTPUT_DIR と同じ（scripts/ → skill → skills → .claude → ルート）
ARTIFACT_DIR = SCRIPT_DIR.parents[3] / "dist" / "eventstorming"


@functools.lru_cache(maxsize=1)
def _load_schema() -> dict:
    """dml.schema.yaml を読んで dict を返す（プロセス内キャッシュ）。

    例外はあえて握りつぶさない — fallback の要否は呼び出し側の関心
    （_toplevel_keys / _phase_enum はハードコード fallback へ、cmd_hint は事前の
    exists() ガードで明示エラーにする）。
    """
    with SCHEMA_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)

DML_HEADER = (
    "# ⚠ This file is managed by dmlctl (.claude/skills/eventstorming-facilitator/scripts/dmlctl.py).\n"
    "# AI agents must use `dmlctl view/init/set/add/remove/update` and MUST NOT edit this file directly\n"
    "# (PreToolUse hook blocks direct Read/Edit/Write). Humans may edit outside Claude Code.\n"
    "\n"
)


# ============================================================
# 共通: YAML 読み込み（read-only / PyYAML）
# ============================================================


def load_model(yaml_path: Path) -> dict:
    text = yaml_path.read_text(encoding="utf-8")
    if not text.strip():
        return {}
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as e:
        print(f"❌ YAML 解析失敗: {e}", file=sys.stderr)
        sys.exit(2)
    return loaded if isinstance(loaded, dict) else {}


# ============================================================
# 共通: 編集用 ruamel.yaml round-trip
# ============================================================


def _require_ruamel():
    """ruamel.yaml をロードし、未導入時は friendly error で終了。"""
    try:
        from ruamel.yaml import YAML  # type: ignore
    except ImportError:
        print(
            "❌ set/add/remove/update/init/rename には ruamel.yaml が必要です（`pip install ruamel.yaml`）。\n"
            "   コメント・引用形式・キー順を保ったまま編集するためです。",
            file=sys.stderr,
        )
        sys.exit(3)
    yml = YAML(typ="rt")
    yml.preserve_quotes = True
    yml.indent(mapping=2, sequence=4, offset=2)
    yml.width = 4096
    return yml


class _Selector:
    """リスト要素をキー値で選択するパスセグメント。

    `contexts[name=billing]`（1 条件）と `transitions[from=A,to=B]`（すべてを満たす要素）。"""

    __slots__ = ("conds",)

    def __init__(self, conds: list[tuple[str, object]]):
        self.conds = conds

    def matches(self, elem) -> bool:
        return isinstance(elem, dict) and all(elem.get(k) == v for k, v in self.conds)

    def __repr__(self):
        return "[" + ",".join(f"{k}={v!r}" for k, v in self.conds) + "]"


# `base[...]` 形式（base はネスト不可）
_BRACKET_RE = re.compile(r"^([^\[\]]+)\[([^\[\]]*)\]$")
# 条件の区切り: `,` の直後に `key=` が続く位置だけ（値の中のカンマでは割らない）
_COND_SPLIT_RE = re.compile(r",\s*(?=[A-Za-z_][\w-]*\s*=)")


def _split_path(path: str) -> list[str]:
    """ドットでセグメントに割る。ただし `[...]` の中のドットでは割らない。"""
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


def _parse_conds(text: str) -> list[tuple[str, object]]:
    """`k1=v1,k2=v2` を [(k1, v1), (k2, v2)] にする（値は YAML として評価）。"""
    conds = []
    for part in _COND_SPLIT_RE.split(text):
        if "=" not in part:
            raise _PathError(f"[{text}] の '{part}' が key=value の形ではありません")
        k, _, v = part.partition("=")
        conds.append((k.strip(), _parse_value(v.strip())))
    return conds


def _parse_path(path: str) -> list:
    """ドット区切りパスをセグメント列に変換する。

    - 数値インデックス: `users.0.name` / `users[0].name`
    - リスト要素のキー選択: `contexts[name=billing].lang.states`
    - 複数条件（すべてを満たす要素）: `aggregates[name=Order].transitions[from=NEW,to=PAID]`
    - 選択値の中のドットはそのまま使える: `scenarios[name=v1.2 を公開する]`
    """
    segments = []
    for seg in _split_path(path):
        m = _BRACKET_RE.match(seg)
        if m:
            base, inner = m.group(1), m.group(2).strip()
            segments.append(int(base) if base.isdigit() else base)
            if inner.isdigit():
                segments.append(int(inner))
            else:
                segments.append(_Selector(_parse_conds(inner)))
        elif seg.isdigit():
            segments.append(int(seg))
        else:
            segments.append(seg)
    return segments


class _PathError(ValueError):
    """--path / --to が DML の中で解決できない（キーが無い・範囲外・型が合わない）。

    `main()` がまとめて受け、スタックトレースではなく 1 行の案内と exit 2 にする。"""


def _missing(cursor, seg) -> "_PathError":
    """cursor の下に seg が無いときのエラー（いま有るキー／件数を添える）。"""
    if isinstance(cursor, dict):
        keys = ", ".join(str(k) for k in cursor) or "（なし）"
        return _PathError(f"'{seg}' がありません（いま有るキー: {keys}）")
    if isinstance(cursor, list):
        return _PathError(f"'{seg}' はリスト（{len(cursor)} 件）の要素として解決できません")
    return _PathError(f"'{seg}' の手前が辞書でもリストでもありません（{type(cursor).__name__}）")


def _step(cursor, seg):
    """1 セグメント分だけ降りる。str/int はそのまま添字、_Selector は
    リストから該当要素を線形検索して返す。解決できなければ _PathError。"""
    if isinstance(seg, _Selector):
        if not isinstance(cursor, list):
            raise _PathError(f"{seg} はリストにのみ適用できます")
        hits = [e for e in cursor if seg.matches(e)]
        if not hits:
            raise _PathError(f"{seg} の要素が見つかりません")
        if len(hits) > 1:
            raise _PathError(
                f"{seg} に当たる要素が {len(hits)} 件あります。条件を足して 1 件に絞ってください"
                "（例: `[from=A,to=B]`、または `[N]` の添字）"
            )
        return hits[0]
    try:
        return cursor[seg]
    except (KeyError, IndexError, TypeError):
        raise _missing(cursor, seg) from None


def _resolve_parent(data, segments: list):
    """セグメント列の親要素と最終セグメントを返す。"""
    if not segments:
        raise _PathError("path は空にできません")
    cursor = data
    for seg in segments[:-1]:
        cursor = _step(cursor, seg)
    return cursor, segments[-1]


def _resolve_list(data, path: str) -> list:
    """path 先のオブジェクトがリストであることを保証して返す。"""
    segments = _parse_path(path)
    target = data
    for seg in segments:
        target = _step(target, seg)
    if not isinstance(target, list):
        raise _PathError(f"{path} はリストではありません")
    return target


def _parse_value(text: str, prose_hint: bool = False):
    """YAML リテラル（--value / --item / --where の値など）を Python 値に変換する。

    YAML として読めないときは、スタックトレースではなく位置と原因を示して終了する。
    `prose_hint=True`（散文を受けうる `--value`）のときは、`--value-file`（生テキスト扱い）も案内する。"""
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as e:
        head = text.strip().splitlines()[0][:40] if text.strip() else ""
        mark = getattr(e, "problem_mark", None)
        where = f"（{mark.line + 1} 行 {mark.column + 1} 文字目）" if mark else ""
        problem = getattr(e, "problem", None) or str(e).splitlines()[0]
        msg = f"❌ 値を YAML として読めません{where}: {problem}\n   値の先頭: {head!r}"
        first = text.lstrip()[:1]
        if first in ("[", "{"):
            msg += (
                f"\n   先頭が `{first}` なので YAML の{'リスト' if first == '[' else '辞書'}として読まれました。"
                "\n   → 文字列（例: 「[外部] 会計パッケージ」）なら全体をクォートで囲むか、"
                "`--value-file=<path>`（生テキスト扱い）を使ってください。"
                f"\n   → {'リスト' if first == '[' else '辞書'}のつもりなら括弧の対応・`: ` の後の空白・カンマを確認してください"
                "（長いものは `--item-file` / `set --value-file` ではなく YAML ファイルを `add --item-file` で）。"
            )
        if prose_hint:
            msg += (
                "\n   散文（先頭が `**` `- ` `*` `&` `!` `|` `>` `[` `{` の文、` : ` や `#` を含む長文）は YAML として誤読されます。"
                "\n   → `--value-file=<path>` を使ってください（中身を生テキストとして扱います）。"
                "\n   → 短い値なら全体をクォートで囲んでください（例: --value='\"**境界の理由**: …\"'）。"
            )
        raise SystemExit(msg) from None


def _warn_flow_split(text: str, parsed) -> None:
    """インラインの `{...}` で、値の中のカンマで項目が割れたらしいときに知らせる。

    例: `{rule: Ship within 3 days, unless held}` → `unless held` が値の無いキーになる。"""
    if not text.lstrip().startswith(("{", "[")):
        return
    suspects: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if v is None and isinstance(k, str) and " " in k.strip():
                    suspects.append(k)
                walk(v)
        elif isinstance(node, list):
            for x in node:
                walk(x)

    walk(parsed)
    if suspects:
        print(
            "⚠ 値の無いキー " + ", ".join(repr(k) for k in suspects[:3])
            + " があります。インラインの `{...}` の値の中のカンマで割れた可能性があります"
            "（値をクォートで囲むか、YAML ファイルを `--item-file` で渡してください）",
            file=sys.stderr,
        )


def _deep_merge(dst, patch: dict) -> list[str]:
    """patch（素の dict）を dst（ruamel map）へ **再帰的に** マージする。

    - `patch[k]` が dict かつ `dst[k]` も dict → 中へ降りて再帰マージ
      （例: `{lang: {states: {...}}}` を渡すと `lang.actors` 等を壊さず
       `lang.states` だけ追加・更新できる）
    - それ以外（スカラー・リスト・新規キー）→ `dst[k] = patch[k]` で置換

    ネストした dict は残し、リーフ（スカラー/リスト）は丸ごと差し替える
    という直感的な merge セマンティクス。dict 全体を置き換えたい場合は
    merge ではなく `update --set-key` を使う。

    戻り値: 既存のリストを丸ごと置き換えたキーのパス（呼び出し側が警告する）。"""
    replaced_lists: list[str] = []
    _deep_merge_into(dst, patch, "", replaced_lists)
    return replaced_lists


def _deep_merge_into(dst, patch: dict, prefix: str, replaced_lists: list[str]) -> None:
    for k, v in patch.items():
        kp = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_merge_into(dst[k], v, kp, replaced_lists)
        else:
            old = dst.get(k)
            if isinstance(old, list) and old != v:
                replaced_lists.append(f"{kp}（{len(old)} 件 → {len(v) if isinstance(v, list) else 1} 件）")
            dst[k] = v


def _expected_type(schema_path: str | None) -> str | None:
    """schema 上、そのパスの値の型（string / object / array など）。1 つに決まらなければ None。"""
    if not schema_path:
        return None
    try:
        hint = resolve_hint(_load_schema(), schema_path).get("hint")
    except Exception:
        return None
    t = hint.get("type") if isinstance(hint, dict) else None
    return t if isinstance(t, str) else None


def _expects_string(schema_path: str | None) -> bool:
    """schema 上、そのパスの値が文字列だけを取るか（oneOf などは False）。"""
    return _expected_type(schema_path) == "string"


def _read_value_or_file(args, value_attr: str, file_attr: str, schema_path: str | None = None):
    """`--value` と `--value-file` の排他処理。値を Python 値で返す。

    long-prose の安全な書き込みのため、--value-file は **生テキスト** として
    読み込み、文字列値として埋め込む（YAML literal 評価しない）。
    schema 上の型が文字列だけのパス（note・prose・phase など）では、`--value` も
    YAML として読めないか文字列以外になるときは生テキストとして扱う
    （`: ` を含む散文や `3` のような数字を、クォートなしで渡せる）。
    """
    value = getattr(args, value_attr, None)
    file_path = getattr(args, file_attr, None)
    if value is None and file_path is None:
        raise SystemExit(
            f"❌ --{value_attr.replace('_', '-')} か --{file_attr.replace('_', '-')} のいずれかが必須"
        )
    if value is not None and file_path is not None:
        raise SystemExit(
            f"❌ --{value_attr.replace('_', '-')} と --{file_attr.replace('_', '-')} は排他"
        )
    if file_path is not None:
        text = Path(file_path).read_text(encoding="utf-8")
        if _expected_type(schema_path) in ("object", "array"):
            # 辞書・リストを取る項目（lang・rules など）では、ファイルを YAML として読む
            return _parse_value(text)
        return text
    if _expects_string(schema_path) and value.strip() not in ("null", "~", ""):
        # 全体をクォートで囲んだ値だけ YAML として読む（`'...'` / `"..."`）。それ以外は生テキスト
        # （YAML として読むと ` #` 以降がコメントとして消え、改行が空白に畳まれるため）
        v = value.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            try:
                parsed = yaml.safe_load(v)
                if isinstance(parsed, str):
                    return parsed
            except yaml.YAMLError:
                pass
        return value
    parsed = _parse_value(value, prose_hint=True)
    if parsed is None:
        print(
            f"⚠ --{value_attr.replace('_', '-')}={value!r} は YAML の null です。キーに null を書きます"
            "（キーを消したいなら `remove --path=<a.b.c>`、または `update ... --unset-key=<k>`）",
            file=sys.stderr,
        )
    return parsed


def _load_doc(file: str):
    """編集系コマンド共通のロード: ruamel を用意し args.file を round-trip 読み込み。

    戻り値は `(yml, path, data)`。`data` が None（空ファイル）のときの初期化・エラー
    ハンドリングはコマンドごとに異なるため、呼び出し側で `if data is None:` を続ける。
    """
    yml = _require_ruamel()
    path = Path(file)
    with path.open("r", encoding="utf-8") as f:
        data = yml.load(f)
    return yml, path, data


def _save(path: Path, yml, data, args) -> int:
    """編集系コマンド共通の保存: args の no_postprocess / dry_run を橋渡しする薄い wrapper。"""
    return _save_and_postprocess(path, yml, data, no_postprocess=args.no_postprocess, dry_run=args.dry_run)  # noqa: E501


def _ok(args, msg: str) -> None:
    """編集の結果を 1 行で知らせる。--dry-run のときは「（dry-run）〜します」と予定の形で出す
    （完了形のままだと、本書き込みと並べたときにどちらが本物か紛らわしい）。"""
    if getattr(args, "dry_run", False):
        print(f"🔍 （dry-run）{msg.replace('しました', 'します')}", file=sys.stderr)
    else:
        # 書き込みが schema 違反で止まったときに「更新しました」と出さないよう、保存の成功後に出す
        _PENDING_OK.append(f"✅ {msg}")


_PENDING_OK: list[str] = []


def _flush_ok() -> None:
    for m in _PENDING_OK:
        print(m, file=sys.stderr)
    _PENDING_OK.clear()


def _save_and_postprocess(
    path: Path, yml, data, *, no_postprocess: bool = False, dry_run: bool = False
) -> int:
    """ruamel YAML を保存し、必要なら build + validate を実行する。

    dry_run=True のときは **本体ファイルへ書かず**、編集後の内容を一時ファイルへ
    dump して schema 検証だけ行い、その exit code を返す（書き込み前に違反を検出）。
    no_postprocess=True のときも build は省くが、schema 検証だけは走らせる
    （違反は表示し、終了コード 1 を返す。書き込みはそのまま行う。S2-#11）。
    通常時は 0 を返す。"""
    if dry_run:
        return _dry_run_validate(yml, data, path)
    # 書く前に検証し、もともと schema OK だったファイルを違反の状態にする編集は止める（S4-F4:
    # `--set-key=note --value='T4: …'` が dict として読まれ、違反のまま書き込まれた）
    rc, report = _validate_data(yml, data, path)
    if rc != 0 and _file_is_valid(path):
        sys.stderr.write(report)
        msg = f"❌ この編集で {path.name} が schema 違反になるため、書き込みを止めました（ファイルは未変更）。原因は上の行"
        if "is not of type 'string'" in report or "is not valid under any of the given schemas" in report:
            msg += (
                "\n   値が `キー: 値` の形の文字列なら YAML の辞書として読まれます。全体をクォートで囲むか、"
                "`--value-file=<path>`（生テキスト扱い）を使ってください"
            )
        print(msg, file=sys.stderr)
        _PENDING_OK.clear()
        return 1
    with path.open("w", encoding="utf-8") as f:
        yml.dump(data, f)
    _flush_ok()
    if no_postprocess:
        return _validate_only(path)
    _run_postprocess(path, data)
    return 0


def _validate_only(path: Path) -> int:
    """--no-postprocess の書き込み後に schema 検証だけ行う（違反があれば表示して 1）。"""
    try:
        result = subprocess.run(
            ["python3", str(VALIDATE_SCRIPT), str(path)], check=False, capture_output=True, text=True
        )
    except FileNotFoundError:
        return 0
    if result.returncode != 0:
        if result.stderr:
            sys.stderr.write(result.stderr)
        print(
            f"⚠ --no-postprocess: {path.name} に schema 違反があります（書き込みは行いました）。上の違反を直してください",
            file=sys.stderr,
        )
        return 1
    return 0


def _validate_data(yml, data, path: Path) -> tuple[int, str]:
    """編集後の data を一時ファイルへ dump して schema 検証する。(終了コード, 出力) を返す。
    出力中の一時ファイルのパスは本体のファイル名に置き換える（S4-F1）。"""
    import tempfile

    with tempfile.NamedTemporaryFile(
        "w", suffix=".dml.yaml", delete=False, encoding="utf-8"
    ) as tf:
        yml.dump(data, tf)
        tmp = Path(tf.name)
    try:
        try:
            result = subprocess.run(
                ["python3", str(VALIDATE_SCRIPT), str(tmp)], check=False, capture_output=True, text=True
            )
        except FileNotFoundError:
            return 0, ""
        out = (result.stdout or "") + (result.stderr or "")
        return result.returncode, out.replace(str(tmp), path.name)
    finally:
        tmp.unlink(missing_ok=True)


def _file_is_valid(path: Path) -> bool:
    """書き込み前のファイルが schema OK か（存在しない・空も OK 扱い）。"""
    if not path.exists() or not VALIDATE_SCRIPT.exists():
        return True
    result = subprocess.run(
        ["python3", str(VALIDATE_SCRIPT), str(path)], check=False, capture_output=True, text=True
    )
    return result.returncode == 0


def _dry_run_validate(yml, data, path: Path) -> int:
    """編集後の data を一時ファイルへ dump し、schema 検証だけ実行する。"""
    rc, out = _validate_data(yml, data, path)
    sys.stderr.write(out)
    if rc == 0:
        print(f"✅ [dry-run] {path.name}: 編集後も schema OK（ファイルは未変更）", file=sys.stderr)
    else:
        print(f"⚠ [dry-run] {path.name}: 上記の schema 違反あり（ファイルは未変更）", file=sys.stderr)
    return rc


def _run_postprocess(path: Path, data=None) -> None:
    """build + validate を順に実行し、書き込み後の警告チェックを出す。

    失敗は stderr に出すが exit code は引き継がない。`data` は書き込んだ内容（メモリ上の
    モデル）。警告チェックはこれを使い、ファイルを読み直さない。

    `dist/eventstorming/<session>-artifact.html` が既にあれば（Artifact で公開中のセッション）、
    `eventstorming_build.py <dml> --artifact` も実行し、再公開を促す（S2-#3）。"""
    try:
        subprocess.run(["python3", str(BUILD_SCRIPT), str(path)], check=False)
    except FileNotFoundError:
        print(f"⚠ build スクリプトが見つかりません: {BUILD_SCRIPT}", file=sys.stderr)
    artifact = _artifact_html_path(path)
    if artifact is not None and artifact.exists():
        try:
            r = subprocess.run(["python3", str(BUILD_SCRIPT), str(path), "--artifact"], check=False)
            if r.returncode == 0:
                print(
                    f"📣 {artifact} も作り直しました。Artifact を再公開してください"
                    f"（Artifact ツールで同じ file_path を publish）",
                    file=sys.stderr,
                )
            else:
                print(f"⚠ Artifact 用 HTML の再ビルドに失敗しました（exit {r.returncode}）", file=sys.stderr)
        except FileNotFoundError:
            pass
    try:
        result = subprocess.run(
            ["python3", str(VALIDATE_SCRIPT), str(path)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.stderr:
            sys.stderr.write(result.stderr)
        if result.returncode != 0:
            print(
                f"⚠ validate_dml.py が違反を報告しました（exit {result.returncode}）",
                file=sys.stderr,
            )
    except FileNotFoundError:
        print(f"⚠ validate スクリプトが見つかりません: {VALIDATE_SCRIPT}", file=sys.stderr)
    if isinstance(data, dict):
        _warn_after_write(data)


def _artifact_html_path(dml_path: Path) -> Path | None:
    """DML に対応する Artifact 用 HTML（dist/eventstorming/<stem>-artifact.html）のパス。

    eventstorming_build.py の既定の出力先（<プロジェクトルート>/dist/eventstorming/）と同じ場所を見る。"""
    name = dml_path.name
    if not name.endswith(".dml.yaml"):
        return None
    stem = name[: -len(".dml.yaml")]
    return ARTIFACT_DIR / f"{stem}-artifact.html"


# 書き込みのたびに件数だけ知らせる構造チェック（終了コードには影響しない）。
# schema 検証だけでは `check --all` まで表に出ず、HTML が英語の識別子のまま出る原因になるもの。
_POST_WRITE_CHECKS = {
    "undeclared_ctx": "contexts[] に宣言されていない ctx",
    "language_coverage": "日本語ラベル未登録（contexts[].lang）— HTML では英語の識別子のまま表示されます",
}


def _warn_after_write(model: dict, limit: int = 5) -> None:
    for name, title in _POST_WRITE_CHECKS.items():
        findings = run_check(name, model)
        if not findings:
            continue
        print(f"⚠ {title}: {len(findings)} 件", file=sys.stderr)
        for f in findings[:limit]:
            print(f"   - {f.message}", file=sys.stderr)
        if len(findings) > limit:
            print(f"   …ほか {len(findings) - limit} 件（dmlctl check <file> --check={name}）", file=sys.stderr)


# ============================================================
# サブコマンド: view
# ============================================================


def cmd_view(args) -> int:
    if args.view not in VIEWS:
        print(f"❌ 未知の view: {args.view}\n   利用可能: {', '.join(VIEWS)}", file=sys.stderr)
        return 1
    model = load_model(Path(args.file))
    kwargs = {}
    if args.name is not None:
        kwargs["name"] = args.name
    if args.id is not None:
        kwargs["id"] = args.id
    if args.ctx is not None:
        kwargs["ctx"] = args.ctx
    import inspect

    accepted = {
        p.name for p in inspect.signature(VIEWS[args.view]).parameters.values()
        if p.kind == inspect.Parameter.KEYWORD_ONLY
    }
    ignored = [k for k in kwargs if k not in accepted]
    if ignored:
        print(
            f"⚠ view '{args.view}' は {', '.join('--' + k for k in ignored)} で絞り込めません（全件を出します）。"
            f"使える絞り込み: {', '.join('--' + k for k in sorted(accepted)) or 'なし'}",
            file=sys.stderr,
        )
    result = VIEWS[args.view](model, **kwargs)

    if args.view == "full":
        try:
            line_count = Path(args.file).read_text(encoding="utf-8").count("\n")
            if line_count > 500:
                print(
                    f"⚠ full view: {line_count} 行と大きい DML です。観点別 view（dmlctl views）の利用を推奨します。",
                    file=sys.stderr,
                )
        except OSError:
            pass

    if args.out == "json":
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
        sys.stdout.write("\n")
    else:
        yaml.safe_dump(
            result,
            sys.stdout,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
    return 0


# ============================================================
# サブコマンド: init（新規ファイル作成）
# ============================================================


def cmd_init(args) -> int:
    yml = _require_ruamel()
    path = Path(args.file)
    if path.exists():
        print(
            f"❌ {path} はすでに存在します。上書き事故防止のため init は拒否されました。\n"
            f"   既存ファイルを編集するには dmlctl set/add/update を使ってください。",
            file=sys.stderr,
        )
        return 2

    if not TEMPLATE_PATH.exists():
        print(f"❌ テンプレートが見つかりません: {TEMPLATE_PATH}", file=sys.stderr)
        return 2

    with TEMPLATE_PATH.open("r", encoding="utf-8") as f:
        data = yml.load(f)
    if data is None or not isinstance(data, dict):
        data = {}

    # session.phase は「直近に完了したフェーズ」なので init 直後は書かない（フェーズ 1 の完了で advance）
    session = {
        "id": args.session_id,
        "domain": args.domain,
        "status": "Phase 1 (スコープ確認中)",
    }
    if args.goal:
        session["goal"] = args.goal
    if args.started_at:
        session["started_at"] = args.started_at
    # HTML は DML のファイル名から作られる（eventstorming_build.py）ので、session-id ではなく
    # 実ファイル名から組み立てる（session-id とファイル名が違うとリンク切れになる。S2/S3）
    stem = path.name[: -len(".dml.yaml")] if path.name.endswith(".dml.yaml") else path.stem
    session["html_link"] = f"../../dist/eventstorming/{stem}.html"

    data["session"] = session

    path.parent.mkdir(parents=True, exist_ok=True)

    buf = io.StringIO()
    yml.dump(data, buf)
    body = buf.getvalue()
    path.write_text(DML_HEADER + body, encoding="utf-8")

    print(f"✅ {path} を作成しました（session id={args.session_id}）")
    if not args.no_postprocess:
        _run_postprocess(path, data)
    return 0


# ============================================================
# サブコマンド: set / add / remove / update（ruamel.yaml で round-trip）
# ============================================================


def cmd_set(args) -> int:
    yml, path, data = _load_doc(args.file)
    if data is None:
        data = {}
    segments = _parse_path(args.path)
    value = _read_value_or_file(args, "value", "value_file", schema_path=args.path)
    parent, last = _resolve_parent(data, segments)
    if isinstance(last, _Selector):
        print(
            "❌ set の最終セグメントはキー名にしてください"
            "（リスト要素の置換は update --where か末尾にキーを足す）",
            file=sys.stderr,
        )
        return 2
    try:
        parent[last] = value
    except (IndexError, TypeError):
        raise _missing(parent, last) from None
    n = len(value) if isinstance(value, (list, dict)) else None
    suffix = f"（{n} 件）" if n is not None else ""
    _ok(args, f"{args.path} を設定しました{suffix}")
    return _save(path, yml, data, args)


def _toplevel_keys() -> list[str]:
    """DML のトップレベルで受理されるキー一覧（typo 検知用。schema を真実源に）。"""
    fallback = [
        "domains", "contexts", "aggregates", "scenarios", "policies",
        "decisions", "session", "narratives", "questions", "actions", "queries",
    ]
    try:
        keys = list((_load_schema().get("properties") or {}).keys())
        return keys or fallback
    except Exception:
        return fallback


def cmd_add(args) -> int:
    yml, path, data = _load_doc(args.file)
    if data is None:
        data = {}
    segments = _parse_path(args.to)
    try:
        parent, last = _resolve_parent(data, segments)
    except (KeyError, ValueError) as e:
        print(
            f"❌ --to={args.to} のパスが解決できません: {e}\n"
            "   途中の親要素が存在しません。親を先に `set` で作るか、--to のパスを確認してください。",
            file=sys.stderr,
        )
        return 2
    if isinstance(last, _Selector):
        print(
            "❌ add の --to はリストのキー名で終える必要があります"
            "（リスト要素の選択は update --where を使う）",
            file=sys.stderr,
        )
        return 2
    # 末端リストキーが未存在なら空リストを自動生成する。
    # ただしトップレベルの未知キー（typo）は build/validate まで待たず即座に弾く。
    if isinstance(last, str) and isinstance(parent, dict) and last not in parent:
        toplevel_keys = _toplevel_keys()
        if len(segments) == 1 and last not in toplevel_keys:
            print(
                f"❌ '{last}' は DML のトップレベルキーではありません（typo?）。\n"
                f"   有効なキー: {', '.join(toplevel_keys)}",
                file=sys.stderr,
            )
            return 2
        from ruamel.yaml.comments import CommentedSeq  # type: ignore

        parent[last] = CommentedSeq()
    try:
        target = _step(parent, last)
    except (KeyError, ValueError) as e:
        print(f"❌ --to={args.to} が解決できません: {e}", file=sys.stderr)
        return 2
    if not isinstance(target, list):
        print(f"❌ {args.to} はリストではありません", file=sys.stderr)
        return 2

    if args.item is None and args.item_file is None:
        print("❌ --item か --item-file のいずれかが必須", file=sys.stderr)
        return 2
    if args.item is not None and args.item_file is not None:
        print("❌ --item と --item-file は排他", file=sys.stderr)
        return 2
    if args.item_file is not None:
        text = Path(args.item_file).read_text(encoding="utf-8")
        item = _parse_value(text)
    else:
        item = _parse_value(args.item)
        _warn_flow_split(args.item, item)
    if args.item_file is not None and isinstance(item, list):
        # ファイルが YAML のリストなら各要素を追加する（複数件の初回投入。S3-#12）
        for it in item:
            target.append(it)
        _ok(args, f"{args.to} に {len(item)} 件追加しました（--item-file のリストの各要素・計 {len(target)} 件）")
    else:
        if isinstance(item, list) and item and all(isinstance(x, dict) for x in item):
            print(
                "⚠ --item にリストを渡したので、リスト 1 つを 1 要素として追加します。"
                "各要素を追加したいなら YAML リストのファイルを --item-file で渡してください",
                file=sys.stderr,
            )
        target.append(item)
        _ok(args, f"{args.to} に 1 件追加しました（計 {len(target)} 件）")
    return _save(path, yml, data, args)


def cmd_remove(args) -> int:
    yml, path, data = _load_doc(args.file)
    if data is None:
        print(f"⚠ {args.file} は空です", file=sys.stderr)
        return 0

    if args.where:
        # --where は複数指定できる（どれかに当たる要素を消す。1 回の書き込みで複数件）
        target_list = _resolve_list(data, args.path)
        # --where 1 つの中の `k1=v1,k2=v2` はすべてを満たす要素、--where どうしはどれか
        sels = [_Selector(_parse_conds(w)) for w in args.where]
        missing = [str(sel) for sel in sels if not any(sel.matches(e) for e in target_list)]
        if missing:
            print(f"❌ {args.path} に {', '.join(missing)} の要素が見つかりません（何も消していません）", file=sys.stderr)
            return 2
        matched_indices = [
            i
            for i, elem in enumerate(target_list)
            if any(sel.matches(elem) for sel in sels)
        ]
        for idx in reversed(matched_indices):
            del target_list[idx]
        label = " / ".join(str(sel)[1:-1] for sel in sels)
        _ok(args, f"{args.path}[{label}] を {len(matched_indices)} 件削除しました")
    else:
        segments = _parse_path(args.path)
        parent, last = _resolve_parent(data, segments)
        if isinstance(last, _Selector):
            if not isinstance(parent, list):
                print(f"❌ {last} はリストにのみ適用できます", file=sys.stderr)
                return 2
            before = len(parent)
            parent[:] = [e for e in parent if not last.matches(e)]
            if len(parent) == before:
                print(f"❌ {last} の要素が見つかりません", file=sys.stderr)
                return 2
            _ok(args, f"{args.path} から {last} の要素を {before - len(parent)} 件削除しました")
        else:
            try:
                del parent[last]
            except (KeyError, IndexError, TypeError):
                raise _missing(parent, last) from None
            _ok(args, f"{args.path} を削除しました")
    return _save(path, yml, data, args)


def cmd_update(args) -> int:
    yml, path, data = _load_doc(args.file)
    if data is None:
        print(f"❌ {args.file} は空です", file=sys.stderr)
        return 2

    target_list = _resolve_list(data, args.path)
    sel = _Selector(_parse_conds(args.where))
    matched_indices = [i for i, e in enumerate(target_list) if sel.matches(e)]
    _lbl = ",".join(f"{k}={v!r}" for k, v in sel.conds)
    if not matched_indices:
        print(f"❌ {args.path} に {_lbl} の要素が見つかりません", file=sys.stderr)
        return 2
    if len(matched_indices) > 1 and not args.allow_multiple:
        print(
            f"❌ {args.path} に {_lbl} の要素が {len(matched_indices)} 件見つかりました。\n"
            f"   複数件への適用を許可するには --allow-multiple を指定してください。",
            file=sys.stderr,
        )
        return 2

    if args.unset_key is not None:
        if args.set_key is not None or args.merge_yaml is not None:
            print("❌ --unset-key は --set-key / --merge-yaml と同時に使えません", file=sys.stderr)
            return 2
        removed = 0
        for idx in matched_indices:
            elem = target_list[idx]
            if args.unset_key in elem:
                del elem[args.unset_key]
                removed += 1
        if not removed:
            keys = sorted({str(k) for i in matched_indices for k in target_list[i]})
            print(
                f"❌ {args.path}[{_lbl}] にキー '{args.unset_key}' はありません（何も変えていません。綴りを確認: "
                f"{', '.join(keys)}）",
                file=sys.stderr,
            )
            return 2
        _ok(args, f"{args.path}[{_lbl}] からキー '{args.unset_key}' を {removed} 件削除しました")
        return _save(path, yml, data, args)
    if args.set_key is not None:
        value = _read_value_or_file(
            args, "value", "value_file", schema_path=f"{args.path}[].{args.set_key}"
        )
        patch = {args.set_key: value}
    elif args.merge_yaml is not None:
        patch = _parse_value(args.merge_yaml)
        _warn_flow_split(args.merge_yaml, patch)
        if not isinstance(patch, dict):
            print(f"❌ --merge-yaml は dict を期待: 受信={patch!r}", file=sys.stderr)
            return 2
    else:
        print("❌ --set-key + --value(-file)、--merge-yaml、--unset-key のいずれかが必須", file=sys.stderr)
        return 2

    replaced_lists: list[str] = []
    for idx in matched_indices:
        elem = target_list[idx]
        if args.set_key is not None:
            old = elem.get(args.set_key)
            if isinstance(old, list) and old != patch[args.set_key]:
                replaced_lists.append(args.set_key)
            elem[args.set_key] = patch[args.set_key]
        else:
            replaced_lists += _deep_merge(elem, patch)
    if args.merge_yaml is not None and replaced_lists:
        print(
            "⚠ --merge-yaml はリストを要素ごとにマージせず丸ごと置き換えます。置き換えたリスト: "
            + ", ".join(dict.fromkeys(replaced_lists))
            + "（1 件足すだけなら `add --to='<path>[<key>=<value>].<list>'` を使う）",
            file=sys.stderr,
        )
    _ok(args, f"{args.path}[{_lbl}] を {len(matched_indices)} 件更新しました")
    return _save(path, yml, data, args)


# ============================================================
# サブコマンド: check
# ============================================================


def cmd_refs(args) -> int:
    model = load_model(Path(args.file))
    result = collect_refs(model, args.name, ctx=args.ctx, agg=getattr(args, "agg", None))
    if args.ctx and not result["occurrences"] and not result["mentions"]:
        # ctx 指定が typo の可能性を案内（BC 名の実在確認）
        known = [c.get("name") for c in (model.get("contexts") or []) if isinstance(c, dict)]
        if args.ctx not in known:
            print(f"⚠ ctx '{args.ctx}' は contexts[].name に存在しません（既知: {', '.join(filter(None, known))}）", file=sys.stderr)
    payload = {
        "name": args.name,
        "count": len(result["occurrences"]),
        "occurrences": result["occurrences"],
        "mentions": result["mentions"],
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.stdout.write("\n")
    if getattr(args, "expect_none", False):
        # 改名・削除の後の確かめ用: 識別子として残っていれば 1（散文中の言及は数えない）
        return 1 if result["occurrences"] else 0
    return 0


def cmd_rename(args) -> int:
    if args.from_ == args.to:
        print("❌ --from と --to が同じです", file=sys.stderr)
        return 2
    yml, path, data = _load_doc(args.file)
    if data is None:
        print("⚠ 空ファイルのためリネーム対象がありません", file=sys.stderr)
        return 2

    # リネーム先が既に識別子として存在する場合は警告（A7 のような用語統合では意図的なので中断しない）
    if args.ctx and args.agg:
        print("❌ --ctx と --agg は同時に使えません（--agg は集約 1 つに絞る）", file=sys.stderr)
        return 2
    if args.agg and not any(
        isinstance(a, dict) and a.get("name") == args.agg for a in (data.get("aggregates") or [])
    ):
        print(f"❌ aggregates[] に '{args.agg}' がありません", file=sys.stderr)
        return 2
    pre = collect_refs(data, args.to, ctx=args.ctx, agg=args.agg)
    if pre["occurrences"]:
        print(
            f"⚠ '{args.to}' は既に {len(pre['occurrences'])} 箇所で使われています"
            f"（用語統合なら想定どおり。別概念なら中断して --to を見直してください）",
            file=sys.stderr,
        )

    labels = _lang_labels_of(data, args.from_)
    replaced, mentions, conflicts = apply_rename(data, args.from_, args.to, ctx=args.ctx, agg=args.agg)
    if conflicts:
        print(
            f"❌ リネームすると同一 mapping 内でキー '{args.to}' が重複します（置換は未実行）:",
            file=sys.stderr,
        )
        for p in conflicts:
            print(f"   - {p}", file=sys.stderr)
        print("   先に既存キーを整理するか、rename でなく手動マージしてください", file=sys.stderr)
        return 2
    if not replaced:
        scope = f"（--ctx={args.ctx} 内）" if args.ctx else (f"（--agg={args.agg} 内）" if args.agg else "")
        print(f"❌ 識別子 '{args.from_}' の完全一致箇所が見つかりません{scope}", file=sys.stderr)
        return 2

    rc = _save(path, yml, data, args)
    _ok(args, f"'{args.from_}' → '{args.to}': {len(replaced)} 箇所を置換しました")
    for p in replaced:
        print(f"   - {p}", file=sys.stderr)
    carried = [(p, lab) for p, lab in labels if any(r.startswith(p) for r in replaced)]
    if carried:
        print("ℹ 日本語ラベルはそのまま引き継ぎました。意味が変わったならラベルも直してください:", file=sys.stderr)
        for p, lab in carried:
            print(f"   - {p}: {lab}", file=sys.stderr)
    if mentions:
        print(
            f"⚠ 散文・note 等の {len(mentions)} 箇所に '{args.from_}' への言及が残っています（rename は触りません）:",
            file=sys.stderr,
        )
        for p in mentions:
            print(f"   - {p}", file=sys.stderr)
    return rc


def _lang_labels_of(data, name: str) -> list[tuple[str, str]]:
    """contexts[].lang.<cat> で name（または `Agg.name`）をキーに持つラベルを (path, label) で。"""
    out = []
    for i, c in enumerate(data.get("contexts") or [] if isinstance(data, dict) else []):
        lang = c.get("lang") if isinstance(c, dict) else None
        if not isinstance(lang, dict):
            continue
        for cat, d in lang.items():
            if not isinstance(d, dict):
                continue
            for k, v in d.items():
                if isinstance(k, str) and (k == name or k.endswith("." + name)) and isinstance(v, str):
                    out.append((f"contexts[{i}].lang.{cat}.{k}", v))
    return out


def cmd_purge(args) -> int:
    """識別子 1 つ（概念 1 つ）を、refs が拾う参照ごと一括で消す。既定は計画の表示だけ（--apply で実行）。"""
    yml, path, data = _load_doc(args.file)
    if not isinstance(data, dict):
        print("❌ DML が空です", file=sys.stderr)
        return 2
    ops = plan_purge(data, args.name, ctx=args.ctx, agg=args.agg)
    if not ops:
        print(f"❌ 識別子 '{args.name}' の完全一致箇所が見つかりません", file=sys.stderr)
        return 2
    labels = {
        "delete-element": "要素ごと削除", "delete-key": "キーを削除", "remove-item": "リストから外す",
        "drop-ref": "参照を外す", "manual": "手で直す（自動では消しません）",
    }
    auto = [o for o in ops if o["op"] != "manual"]
    manual = [o for o in ops if o["op"] == "manual"]
    head = "（実行）" if args.apply else "（計画のみ。--apply で実行）"
    print(f"🧹 purge '{args.name}' {head}: 自動 {len(auto)} 件・手動 {len(manual)} 件", file=sys.stderr)
    for o in ops:
        note = f"（{o['note']}）" if o.get("note") else ""
        print(f"   - [{labels[o['op']]}] {o['path']}{note}", file=sys.stderr)
    mentions = collect_refs(data, args.name, ctx=args.ctx, agg=args.agg)["mentions"]
    if mentions:
        print(f"⚠ 散文・note 等の {len(mentions)} 箇所に '{args.name}' への言及があります（purge は触りません）:", file=sys.stderr)
        for m in mentions:
            print(f"   - {m['path']}: {m['excerpt']}", file=sys.stderr)
    if not args.apply:
        return 0
    if not auto:
        print("ℹ 自動で消せるものはありません（手動の箇所を直してください）", file=sys.stderr)
        return 1 if manual else 0
    apply_purge(auto)
    rc = _save(path, yml, data, args)
    _ok(args, f"'{args.name}' の参照 {len(auto)} 件を削除しました")
    if manual:
        print(f"⚠ 手で直す箇所が {len(manual)} 件残っています（上の一覧）", file=sys.stderr)
    return rc


# schema が読めない場合のフォールバック（真実源は dml.schema.yaml の session.phase enum）
def _phase_enum() -> list[str]:
    try:
        enum = _load_schema()["$defs"]["session"]["properties"]["phase"]["enum"]
        return [str(v) for v in enum]
    except Exception:
        return list(PHASES)


def cmd_advance(args) -> int:
    """session.phase を安全に前進させる（enum 検証つき・クォート落とし穴の回避）。"""
    phases = _phase_enum()
    yml, path, data = _load_doc(args.file)
    if data is None:
        data = {}
    session = data.get("session")
    if session is None:
        print("❌ session が無い DML です（dmlctl init で作成したファイルを対象にしてください）", file=sys.stderr)
        return 2
    current = str(session.get("phase")) if session.get("phase") is not None else None

    if args.phase:
        target = args.phase
        if target not in phases:
            print(f"❌ 不正な phase '{target}'\n   有効値: {', '.join(phases)}", file=sys.stderr)
            return 2
    else:
        if current is None:
            target = phases[0]
        elif current not in phases:
            print(f"❌ 現在の phase '{current}' が enum 外です。--phase で明示してください（有効値: {', '.join(phases)}）", file=sys.stderr)
            return 2
        elif current == phases[-1]:
            print(f"⚠ 既に最終フェーズ '{current}' です（変更なし）", file=sys.stderr)
            return 0
        else:
            target = phases[phases.index(current) + 1]

    session["phase"] = target
    if args.status:
        session["status"] = args.status
    rc = _save(path, yml, data, args)
    _ok(args, f"session.phase: {current or '(未設定)'} → {target}")
    return rc


def cmd_derive_agg_events(args) -> int:
    """集約に紐づくシナリオ／ポリシーの evt から、aggregates[].events[] の不足分を足す。

    対象は `scenarios[].agg == <name>` のシナリオの evt と brs[].evt、および
    `policies[].agg == <name>` のポリシーの evt（出現順・重複なし）。既存の events[] は
    触らず、無いものだけ `{name: <Evt>}` で末尾に足す（params はフェーズ 5 で埋める）。"""
    from dml_filters.shared import scenario_evts

    yml, path, data = _load_doc(args.file)
    if not isinstance(data, dict):
        print("❌ DML が空です", file=sys.stderr)
        return 2
    targets = [
        a for a in (data.get("aggregates") or [])
        if isinstance(a, dict) and (args.agg is None or a.get("name") == args.agg)
    ]
    if args.agg and not targets:
        print(f"❌ aggregates[] に '{args.agg}' がありません", file=sys.stderr)
        return 2
    total = 0
    for agg in targets:
        name = agg.get("name")
        wanted: list[str] = []
        for sc in data.get("scenarios") or []:
            if isinstance(sc, dict) and sc.get("agg") == name:
                for ev in scenario_evts(sc):
                    if ev not in wanted:
                        wanted.append(ev)
        for pol in data.get("policies") or []:
            if isinstance(pol, dict) and pol.get("agg") == name and pol.get("evt"):
                if pol["evt"] not in wanted:
                    wanted.append(pol["evt"])
        existing = {
            e.get("name") for e in (agg.get("events") or []) if isinstance(e, dict)
        }
        missing = [ev for ev in wanted if ev not in existing]
        if not missing:
            continue
        if agg.get("events") is None:
            agg["events"] = []
        agg["events"].extend({"name": ev} for ev in missing)
        total += len(missing)
        _ok(args, f"{name}.events に {len(missing)} 件追加: {', '.join(missing)}")
    if total == 0:
        print("✅ 不足する events[] はありません（変更なし）", file=sys.stderr)
        return 0
    return _save(path, yml, data, args)


def cmd_action(args) -> int:
    """actions[].done を id 指定でトグルする糖衣。"""
    yml, path, data = _load_doc(args.file)
    if data is None:
        data = {}
    actions_list = data.get("actions") or []
    target = None
    for a in actions_list:
        if isinstance(a, dict) and a.get("id") == args.id:
            target = a
            break
    if target is None:
        known = [a.get("id") for a in actions_list if isinstance(a, dict)]
        print(
            f"❌ action '{args.id}' が見つかりません"
            + (f"（既知: {', '.join(filter(None, known))}）" if known else "（actions[] が空）"),
            file=sys.stderr,
        )
        return 2
    done = not args.not_done
    target["done"] = done
    rc = _save(path, yml, data, args)
    state = "done" if done else "not done"
    _ok(args, f"action '{args.id}' を {state} にしました: {target.get('text', '')[:60]}")
    return rc


def cmd_hint(args) -> int:
    if not SCHEMA_PATH.exists():
        print(f"❌ schema が見つかりません: {SCHEMA_PATH}", file=sys.stderr)
        return 2
    schema = _load_schema()
    result = resolve_hint(schema, args.path)
    if "error" in result:
        print(f"❌ {result['error']}", file=sys.stderr)
        keys = result.get("valid_keys")
        if keys:
            print(f"   有効なキー: {', '.join(keys)}", file=sys.stderr)
        return 2
    example = result.pop("example", None)
    sys.stdout.write(
        yaml.safe_dump(result, allow_unicode=True, sort_keys=False, default_flow_style=False)
    )
    if example:
        # YAML dump のエスケープを避けて生の行で出す（コピペ可能な CLI 例）
        sys.stdout.write(f"example: {example}\n")
    return 0


def _count_errors(findings) -> int:
    """終了コードを決める件数。severity=warn は数えない。"""
    return sum(1 for f in findings if f.severity == "error")


def cmd_check(args) -> int:
    if args.all and args.check:
        print("❌ --all と --check は同時指定できません（片方だけ指定）", file=sys.stderr)
        return 2
    if not args.all and not args.check:
        print("❌ check には --check=<name> または --all が必要", file=sys.stderr)
        return 2
    model = load_model(Path(args.file))

    if args.all:
        clean: list[str] = []
        results = []
        total = 0
        errors = 0
        for name in CHECKS:
            findings = run_check(name, model)
            if findings:
                total += len(findings)
                errors += _count_errors(findings)
                results.append({
                    "check": name,
                    "count": len(findings),
                    "findings": [finding_to_dict(f) for f in findings],
                })
            else:
                clean.append(name)
        warnings = total - errors
        payload = {
            "mode": "all",
            "checks_run": len(CHECKS),
            "checks_with_findings": len(results),
            "total_findings": total,
            "total_errors": errors,
            "total_warnings": warnings,
            "clean": clean,
            "results": results,
        }
        if getattr(args, "format", "json") == "summary":
            if total == 0:
                sys.stdout.write(f"✅ clean — {len(CHECKS)} 観点すべて違反なし\n")
            else:
                sys.stdout.write(
                    f"⚠ {len(results)}/{len(CHECKS)} 観点で計 {total} 件"
                    f"（違反 {errors} 件・警告 {warnings} 件）\n"
                )
                for r in results:
                    sys.stdout.write(f"\n■ {r['check']}（{r['count']} 件）\n")
                    for f in r["findings"]:
                        tag = "[warn] " if f.get("severity") == "warn" else ""
                        sys.stdout.write(f"  - {tag}{f.get('message', '')}\n")
                sys.stdout.write(f"\nclean: {len(clean)} 観点\n")
        else:
            sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
            sys.stdout.write("\n")
        return 0 if errors == 0 else 1

    if args.check not in CHECKS:
        print(f"❌ 未知の check: {args.check}\n   利用可能: {', '.join(CHECKS)}", file=sys.stderr)
        return 1
    findings = run_check(args.check, model)
    payload = {
        "check": args.check,
        "count": len(findings),
        "findings": [finding_to_dict(f) for f in findings],
    }
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.stdout.write("\n")
    return 1 if _count_errors(findings) else 0


# ============================================================
# サブコマンド: validate / build（既存スクリプトのラッパー）
# ============================================================


def cmd_validate(args) -> int:
    result = subprocess.run(["python3", str(VALIDATE_SCRIPT), args.file], check=False)
    return result.returncode


def cmd_quint(args) -> int:
    cmd = ["python3", str(QUINT_SCRIPT), args.file]
    if args.out:
        cmd += ["--out", args.out]
    cmd += list(getattr(args, "extra", None) or [])  # dmlctl が知らない引数はそのまま渡す
    if args.duplicates:
        cmd.append("--duplicates")
    for flag in ("check", "run", "verify", "no_reach"):
        if getattr(args, flag):
            cmd.append("--" + flag.replace("_", "-"))
    # 既定値は dml_to_quint.py だけが持つ。指定されたフラグだけ転送する
    for flag, value in (("--max-steps", args.max_steps), ("--max-samples", args.max_samples),
                        ("--verify-steps", args.verify_steps), ("--timeout", args.timeout),
                        ("--reach-timeout", args.reach_timeout), ("--backend", args.backend)):
        if value is not None:
            cmd.append(f"{flag}={value}")
    return subprocess.run(cmd, check=False).returncode


def cmd_build(args) -> int:
    cmd = ["python3", str(BUILD_SCRIPT)]
    if args.all:
        cmd.append("--all")
    elif args.file:
        cmd.append(args.file)
    else:
        print("❌ build には <file> または --all が必要", file=sys.stderr)
        return 2
    if args.watch:
        cmd.append("--watch")
    result = subprocess.run(cmd, check=False)
    return result.returncode


# ============================================================
# サブコマンド: views / checks（一覧表示）
# ============================================================


def cmd_list_views(_args) -> int:
    for name in VIEWS:
        print(name)
    return 0


def cmd_list_checks(_args) -> int:
    for name in CHECKS:
        print(name)
    return 0


# ============================================================
# CLI 配線
# ============================================================


def _add_write_flags(p) -> None:
    """編集系サブコマンド共通の末尾フラグ（--no-postprocess / --dry-run）を付与する。

    引数順を保つため各パーサの最後（set_defaults の直前）で呼ぶこと。dry-run の説明が
    独自な rename と、--dry-run を持たない init はこのヘルパーの対象外。
    """
    p.add_argument("--no-postprocess", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="書かずに編集後 schema を検証")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dmlctl", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_view = sub.add_parser("view", help="観点別 YAML スライスを表示する")
    p_view.add_argument("file")
    p_view.add_argument("--view", required=True, help="view 名（dmlctl views で一覧）")
    p_view.add_argument("--out", choices=["yaml", "json"], default="yaml")
    p_view.add_argument("--name", help="agg-detail / bc-language / scenarios / policies / queries / decisions で対象を絞る name（scenarios / policies は cmd 名でも可）")
    p_view.add_argument("--id", help="flow-causality / narratives / decisions で対象を絞る id")
    p_view.add_argument("--ctx", help="scenarios / policies で対象を絞る ctx 名")
    p_view.set_defaults(func=cmd_view)

    p_init = sub.add_parser("init", help="新規 DML ファイルをテンプレートから作成する")
    p_init.add_argument("file")
    p_init.add_argument("--session-id", required=True, help="session.id（例: eventstorming-20260530-1430）")
    p_init.add_argument("--domain", required=True, help="session.domain（例: trivago-hotel-search）")
    p_init.add_argument("--goal", help="session.goal（任意）")
    p_init.add_argument("--started-at", help="session.started_at（ISO8601）")
    p_init.add_argument("--no-postprocess", action="store_true", help="build + validate を抑止（テスト用）")
    p_init.set_defaults(func=cmd_init)

    p_set = sub.add_parser("set", help="単一フィールドを更新する（ruamel.yaml）")
    p_set.add_argument("file")
    p_set.add_argument("--path", required=True, help="例: session.status")
    p_set.add_argument("--value", help="YAML リテラル")
    p_set.add_argument("--value-file", help="値のファイル（文字列の項目なら生テキスト、辞書・リストの項目なら YAML として読む）")
    _add_write_flags(p_set)
    p_set.set_defaults(func=cmd_set)

    p_add = sub.add_parser("add", help="リストに要素を追加する（ruamel.yaml）")
    p_add.add_argument("file")
    p_add.add_argument("--to", required=True, help="例: questions")
    p_add.add_argument("--item", help="YAML リテラル")
    p_add.add_argument("--item-file", help="大型 YAML 要素を含むファイル")
    _add_write_flags(p_add)
    p_add.set_defaults(func=cmd_add)

    p_update = sub.add_parser("update", help="リスト内の特定要素を find & update する（ruamel.yaml）")
    p_update.add_argument("file")
    p_update.add_argument("--path", required=True, help="リストへのパス（例: scenarios）")
    p_update.add_argument("--where", required=True, help="key=value の絞り込み式（`from=A,to=B` ですべてを満たす要素）")
    p_update.add_argument("--set-key", help="単一キー更新時のキー名")
    p_update.add_argument("--value", help="--set-key と組で使う YAML リテラル")
    p_update.add_argument("--value-file", help="--set-key と組で使う長文ファイル")
    p_update.add_argument("--merge-yaml", help="dict を YAML リテラルで指定し対象要素に再帰マージする（nested dict は保持、リーフは置換）")
    p_update.add_argument("--unset-key", help="対象要素からこのキーを削除する（null を書くのではなく消す）")
    p_update.add_argument("--allow-multiple", action="store_true", help="複数マッチを許容して全件更新")
    _add_write_flags(p_update)
    p_update.set_defaults(func=cmd_update)

    p_remove = sub.add_parser("remove", help="フィールド/要素を削除する（ruamel.yaml）")
    p_remove.add_argument("file")
    p_remove.add_argument("--path", required=True)
    p_remove.add_argument("--where", action="append",
                          help="リスト内検索 key=value（複数指定可: どれかに当たる要素を消す）。"
                               "--where なしの --path=a.b.c は dict のキー削除にも使える")
    _add_write_flags(p_remove)
    p_remove.set_defaults(func=cmd_remove)

    p_refs = sub.add_parser("refs", help="識別子の全出現箇所を列挙する（rename の事前調査）")
    p_refs.add_argument("file")
    p_refs.add_argument("--name", required=True, help="検索する識別子（完全一致 + 散文中の言及）")
    p_refs.add_argument("--ctx", help="BC 名で走査範囲を限定（contexts[name=ctx] とその ctx 配下要素）")
    p_refs.add_argument("--agg", help="集約名で走査範囲を限定（その集約・agg がそれを指すシナリオ/POLICY・状態条件・lang.states）")
    p_refs.add_argument("--expect-none", action="store_true", help="識別子として 1 件でも残っていれば exit 1（改名・削除の確かめ用。散文中の言及は数えない）")
    p_refs.set_defaults(func=cmd_refs)

    p_rename = sub.add_parser("rename", help="識別子を全出現箇所で一括リネームする（ruamel.yaml）")
    p_rename.add_argument("file")
    p_rename.add_argument("--from", dest="from_", required=True, help="現在の識別子")
    p_rename.add_argument("--to", required=True, help="変更後の識別子")
    p_rename.add_argument("--ctx", help="BC 名でリネーム範囲を限定（その BC の要素・集約を指す invariants/requires・narratives を含む）")
    p_rename.add_argument("--agg", help="集約名でリネーム範囲を限定（同じ BC の 2 集約が同じ状態名を持つとき、片方だけ変える）")
    p_rename.add_argument("--no-postprocess", action="store_true")
    p_rename.add_argument("--dry-run", action="store_true", help="書かずに置換箇所の一覧と編集後 schema を検証")
    p_rename.set_defaults(func=cmd_rename)

    p_purge = sub.add_parser("purge", help="識別子 1 つを参照ごと一括削除する（既定は計画の表示だけ）")
    p_purge.add_argument("file")
    p_purge.add_argument("--name", required=True, help="消す識別子（refs と同じ完全一致）")
    p_purge.add_argument("--ctx", help="BC 名で範囲を限定")
    p_purge.add_argument("--agg", help="集約名で範囲を限定")
    p_purge.add_argument("--apply", action="store_true", help="計画を実行して書き込む（無ければ表示だけ）")
    p_purge.add_argument("--no-postprocess", action="store_true")
    p_purge.add_argument("--dry-run", action="store_true", help="--apply の結果を書かずに schema 検証する")
    p_purge.set_defaults(func=cmd_purge)

    p_advance = sub.add_parser("advance", help="session.phase を次のフェーズへ進める（enum 検証つき）")
    p_advance.add_argument("file")
    p_advance.add_argument("--phase", help="任意の phase を明示指定（省略時は次へ進める）")
    p_advance.add_argument("--status", help="session.status も同時に更新する（任意）")
    _add_write_flags(p_advance)
    p_advance.set_defaults(func=cmd_advance)

    p_action = sub.add_parser("action", help="actions[].done を id 指定でトグルする")
    p_action.add_argument("file")
    p_action.add_argument("--id", required=True, help="対象 action の id（例: A1）")
    p_action.add_argument("--not-done", action="store_true", help="done: false に戻す")
    _add_write_flags(p_action)
    p_action.set_defaults(func=cmd_action)

    p_derive = sub.add_parser(
        "derive-agg-events",
        help="シナリオ／ポリシーの evt から aggregates[].events[] の不足分を足す",
    )
    p_derive.add_argument("file")
    p_derive.add_argument("--agg", help="対象の AGG 名（省略時は全集約）")
    _add_write_flags(p_derive)
    p_derive.set_defaults(func=cmd_derive_agg_events)

    p_hint = sub.add_parser("hint", help="パスの期待型を schema から提示する（書き込み前の型確認）")
    p_hint.add_argument("--path", required=True, help="例: queries.users / scenarios[].brs[].pol / session.phase")
    p_hint.set_defaults(func=cmd_hint)

    p_check = sub.add_parser("check", help="構造チェック観点を実行する")
    p_check.add_argument("file")
    p_check.add_argument("--check", help="check 名（dmlctl checks で一覧）")
    p_check.add_argument("--all", action="store_true", help="全構造 check を一括実行しサマリを返す")
    p_check.add_argument(
        "--format",
        choices=["json", "summary"],
        default="json",
        help="--all の出力形式（json=機械可読 / summary=人間可読の観点別サマリ）",
    )
    p_check.set_defaults(func=cmd_check)

    p_validate = sub.add_parser("validate", help="JSON Schema 検証を実行する（validate_dml.py のラッパー）")
    p_validate.add_argument("file")
    p_validate.set_defaults(func=cmd_validate)

    p_build = sub.add_parser("build", help="HTML を再生成する（eventstorming_build.py のラッパー）")
    p_build.add_argument("file", nargs="?", help="対象 DML（--all 指定時は省略可）")
    p_build.add_argument("--all", action="store_true", help="全 DML を一括ビルド")
    p_build.add_argument("--watch", action="store_true", help="監視モード")
    p_build.set_defaults(func=cmd_build)

    p_quint = sub.add_parser("quint", help="DML を Quint に変換し invariants[] をモデル検査する（dml_to_quint.py のラッパー）")
    p_quint.add_argument("file")
    p_quint.add_argument("--out", help="出力 .qnt（省略時 dist/verify/<name>.qnt）")
    p_quint.add_argument("--duplicates", action="store_true", help="メッセージの重複配信を許す")
    p_quint.add_argument("--check", action="store_true",
                         help="TLC で safety / liveness を網羅検査し、到達確認もする（標準。打ち切り時は網羅できた手数を報告）")
    p_quint.add_argument("--timeout", type=int, help="--check の TLC 1 回の上限秒（既定は dml_to_quint.py）")
    p_quint.add_argument("--reach-timeout", type=int, help="--check の到達確認 1 条件の上限秒（既定は dml_to_quint.py）")
    p_quint.add_argument("--no-reach", action="store_true", help="--check で到達確認を省く")
    p_quint.add_argument("--run", action="store_true", help="quint run（ランダム検査・保証ではない）で safety / liveness を検査する")
    p_quint.add_argument("--backend", help="--run の評価器 auto|rust|typescript（値の検証と既定は dml_to_quint.py）")
    p_quint.add_argument("--verify", action="store_true", help="quint verify（Apalache）で検査する（遅い）")
    p_quint.add_argument("--max-steps", type=int)
    p_quint.add_argument("--max-samples", type=int)
    p_quint.add_argument("--verify-steps", type=int)
    p_quint.set_defaults(func=cmd_quint)

    p_views = sub.add_parser("views", help="利用可能な view 名を列挙する")
    p_views.set_defaults(func=cmd_list_views)

    p_checks = sub.add_parser("checks", help="利用可能な check 名を列挙する")
    p_checks.set_defaults(func=cmd_list_checks)

    return parser


def main() -> int:
    parser = build_parser()
    args, extra = parser.parse_known_args()
    if extra:
        if args.command != "quint":
            parser.error(f"unrecognized arguments: {' '.join(extra)}")
        args.extra = extra  # dml_to_quint.py の新しい引数（未知の引数はそのまま転送）
    try:
        try:
            return args.func(args)
        finally:
            _flush_ok()
    except _PathError as e:
        target = getattr(args, "path", None) or getattr(args, "to", None) or ""
        print(f"❌ パス '{target}' を解決できません: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # 下流（`| head` / `| grep -q` 等）が早期に閉じた場合。SIGPIPE を
        # トレースバックにせず正常終了する。stdout を devnull に差し替えて
        # インタープリタ終了時の flush で再発するのを防ぐ。
        import os

        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        sys.exit(0)
