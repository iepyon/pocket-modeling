# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## このリポジトリは何か

EventStorming／DDD ドメインモデリングのファシリテータースキル一式を抱えるナレッジリポジトリ。アプリケーションコードは持たず、生成物は次の 2 種類のみ：

- `docs/eventstorming/<session>.dml.yaml` — DML（Domain Modeling Language、YAML）で書かれたドメインモデルのソース・オブ・トゥルース
- `dist/eventstorming/<session>.html` — DML から機械生成される閲覧用 HTML（`dist/` は gitignore 済み）

中身のスキルは `.claude/skills/eventstorming-facilitator/` に集約。詳細仕様は `.claude/skills/eventstorming-facilitator/SKILL.md` と `references/*`、特に **`ddd-playbook.md`（DDD モデリングルールの正典）** と `dml.schema.yaml`（構文の真実源）を参照。

## 最重要の運用原則

- **DML が唯一の真実源**。HTML は派生物なので絶対に手で編集しない。`.md` 入力サポートは v5 で廃止済み（YAML-only）
- **DML への I/O は `scripts/dmlctl.py` 経由のみ**。`docs/eventstorming/*.dml.yaml` への `Read`/`Edit`/`Write` は **PreToolUse フック（`scripts/hooks/block_direct_dml.py`）が技術的にブロック**する（exit 2、stderr で dmlctl 代替コマンドを案内）。新規作成は `dmlctl init`、参照は `dmlctl view`、編集は `dmlctl set/add/remove/update`。手動編集が必要な場合は Claude Code の外のエディタを使う。**フックが止めるのは `Read`/`Edit`/`Write` 系だけ**で、`Grep` ツールや Bash の `grep` による語の探索は止めない（方針の趣旨は「全文を読み込まない・直接編集しない」なので、散文中の語の残りを探す用途に限って `Grep` を使ってよい。識別子の探索は `dmlctl refs` を使う）。フックのパスは `$CLAUDE_PROJECT_DIR` 基準なので、作業フォルダがサブフォルダに移っても効く
- **dmlctl 経由の書き込みは build + validate を自動実行**（PreToolUse で Write/Edit がブロックされるため PostToolUse hook が走らない代わり、dmlctl 自身が後処理を回す）。テストで抑止するときは `--no-postprocess`
- **PostToolUse hook** は安全網として残置（直接 Write/Edit が万一すり抜けた場合の build + validate）。通常は dmlctl 経由なので発火しない
- **Artifact ツールがあるセッションでは HTML を Artifact として公開する**（`eventstorming_build.py <dml> --artifact` → `dist/eventstorming/<session>-artifact.html`）。ページ上部の質問パネルに 1 問ずつ出し、回答が届いたら DML 更新 → 再公開 → 次の質問。手順・db の形・守ることは SKILL.md「Artifact 上のグリル」
- AI は HTML を直接編集しない。チャットに DML 全文を流さない（フェーズ完了テンプレで抜粋のみ）

## YAML キーの命名規約

**トップレベルは略語禁止**：`contexts` / `aggregates` / `scenarios` / `policies` / `queries` / `decisions` / `questions` / `actions` / `narratives` / `domains` / `session`。

**ネストの短いキーは略語維持**：`ctx` / `aggs`（`contexts[].aggs` の AGG 名簿）／`cmds` / `evts` / `pols` / `qrys` / `vos`（`contexts[].lang` 内のカテゴリ別辞書）／`trg` / `trgs` / `brs` / `brMode` / `up` / `dn` / `rel` など。これは履歴経緯ではなく現行の意図的な設計（読みやすさと識別子の短さのトレードオフ）。schema 冒頭コメントの「命名方針」に明記。

新規 DML を書く / 既存 DML を編集するときはこの規約に必ず合わせる。

## 主要なコマンド

すべてリポジトリルートから実行。Python 3 と `pyyaml` / `jsonschema` / `ruamel.yaml`（dmlctl の set/add/remove 用）が必要（`pip install -r .claude/skills/eventstorming-facilitator/requirements.txt`。Claude Code では SessionStart フック `.claude/hooks/session-start.sh` が自動で入れる）。

```sh
# DML 観点別スライス取得（コンテキスト節約）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py views          # view 名一覧
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view <file> --view=<name> [--name=... --id=... --ctx=...]

# DML 新規作成（テンプレートから session 入り空 DML を生成）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py init <file> --session-id=<id> --domain=<name> [--goal=...] [--started-at=...]

# DML 構造化編集（コメント・引用形式を維持、書き込み後 build+validate 自動実行）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py set    <file> --path=<a.b.c>   (--value=<yaml-lit> | --value-file=<path>)
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py add    <file> --to=<list-path> (--item=<yaml-lit>  | --item-file=<path>)
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py update <file> --path=<list-path> --where=<key=value> (--set-key=... --value=... | --merge-yaml=...)
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py remove <file> --path=<a.b.c> [--where=<key=value>]

# パスの期待型ヒント（書き込み前の型確認。型非対称由来のリトライ防止。ファイル引数不要）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py hint --path=<a.b.c>

# セッション進行（phase 前進は enum 検証つき糖衣。--phase で任意指定、--status 同時更新可）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py advance <file> [--phase=<v>] [--status=<text>]
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py action  <file> --id=<id> [--not-done]

# 識別子の横断検索 / 一括リネーム（用語統一・state 改名など。完全一致のみ置換、散文中の言及は ⚠ 報告）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py refs   <file> --name=<identifier> [--ctx=<bc>]
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py rename <file> --from=<old> --to=<new> [--ctx=<bc>] [--dry-run]

# 構造チェック（LLM 不要・全観点は `dmlctl checks` で一覧）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py check <file> --all           # 全観点を一括（clean/results サマリ, 違反で exit 1）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py check <file> --check=<name>  # 個別観点

# 単体検証 / HTML ビルド（dmlctl 経由なら自動で走るので手動は補助）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py validate <file>
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py build <file>
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py build --all          # 全件
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py build <file> --watch  # 監視モード
```

集約をまたぐ性質のモデル検査（スパイク）: DML に `invariants[]`（`kind: safety` は `never` の状態の組が同時に成立しない／`kind: liveness` は `when` ならいずれ `eventually`）を書き、`dmlctl quint <file> --check` で Quint の非同期状態遷移系（POLICY 連鎖・メッセージ拒否・順序の揺れ）に変換して **TLC で網羅検査**する（標準）。`--check` は safety と liveness を調べ、反例を「破れた不変条件の名前＋操作・配送・状態変化の手順」に要約し、不変条件に出てくる各状態に到達できるか（届かなければ空振り）も確かめる。状態が多くて `--timeout`（既定 120 秒）で終わらないときは「N 手までのすべての経路で違反なし」と報告する（N は控えめに数える）。終了コードは 0 = 網羅して違反なし／1 = 反例あり／2 = 実行の失敗／3 = 確かめきれていない（打ち切り・到達の未確認・空振り・止まらない自動処理）。壊れていそうな箇所（遷移の `from`/`to`/`via` の綴り違い、`agg` の欠落・誤り、誰も出さない起点 EVT など）は `⚠ 変換:` で知らせる。liveness があるときは、自動処理が輪になって止まらない経路（静止検査が素通りする）も探す。`--duplicates`（重複配信）では liveness を検査しない（静止状態が無く必ず通るため「未検査」と出る）。報告では「網羅して違反なし」「N 手まで網羅」「反例あり」「ランダム検査で違反なし（保証ではない）」を混同しない。他集約の状態への実行前提は `scenarios[].requires` / `policies[].requires`（`{agg, in:[状態]}` の配列）に書くと、配送の条件として検査に反映される（自然文の `errs` / `rules` は読めない。前提は出し手ごとに別のメッセージとして扱う）。分岐ごとの前提は `brs[].requires`、時間で起きる自動処理は `policies[].timer`、範囲外で生まれる集約の初期状態は `aggregates[].initial`。POLICY と同じ CMD を持つ人でない actor（System など）のシナリオは POLICY の配送でだけ起きる扱いになる。反例が出たら不変条件ごとの合否一覧を出し（`--first` で最初の反例で止める）、結果を `dist/verify/<session>.check.json` に書く（HTML §9 に表示）。1 つの CMD に分岐が 2 つ以上あるときは `scenarios[].brs[].to` で分岐ごとの遷移先を書く（書かないと出現順で推測して警告し、外れると偽の反例が出る）。`--run` はランダムシミュレーション（補助。Rust 評価器を取得できなければ TypeScript に自動で切り替える）、`--verify` は Apalache による有界の網羅検査で遅い。同じ種類の集約を 1〜3 件同時に扱うときは `aggregates[].instances: N`（既定 1。取り合い・誰かの処理中の割り込みを見る）: `requires` / 不変条件の条件が多重の集約を指すと既定は「ある件が」（∃）。`every: true` で「すべての件が `in`」（∀）、`none: true` で「どの件も `in` でない」（¬∃。補集合を並べなくてよい）、safety の `never` に同じ多重の集約を 2 回書くと「別々の 2 件が同時に」、liveness は件ごと。状態数は件数の累乗で増える。変換モデルと制約（多重の集約・分岐と遷移先の対応づけの規則）は `scripts/dml_to_quint.py` 冒頭。`quint` CLI（`npm i -g @informalsystems/quint`。TLC は初回に取得される Apalache の配布物に同梱・Java 21 以上）が必要。liveness は「システム側の遷移が尽きた静止状態で `when` が成り立つなら `eventually` も成り立つ」という safety に落として `stepLive` 上で検査する。`stepLive` は配送・POLICY 発火・**タイマー満了**・人の操作を順不同に探索する（「配送が次の人の操作より先」「タイマーが人より先に満了」とは仮定しない。配送中に人の操作が割り込む競合や、期限内の取り消しも反例になる）。人でない actor の自発操作（定時バッチ）だけは受け付けられるようになったら配送まで含めて人より先に起きる前提。liveness が打ち切りになるときは `--instant-first`（即時の配送を人の操作より先に済ませる旧来の順序。状態は減るが競合は見ない）。`--check` は既定で**不変条件ごとに切り出す**（cone of influence: 条件が読む集約の状態に影響しうる操作・POLICY・タイマー・前提の集約・起点や cancel_on の EVT の出し手だけを残した写し `dist/verify/<session>.slice<k>.qnt` で検査。判定は切り出さない場合と同じ。liveness では外す自動処理に輪があれば残す）。範囲を「切り出し: 集約 3/5・シナリオ 9/15・POLICY 6/14」と出し check.json の `invariants[].slice` に残す。`--no-slice` で全体を検査。依存は集約単位なので、next で別の集約の EVT を待つと集約ごと残る。人の操作は既定で**出す手と配送を 1 手にまとめる**（`issue_<i>__deliver_…`。配送待ちの人のメッセージが状態を膨らませるのを防ぐ。人でない actor の自発操作が無く `--duplicates` でもないときだけで、判定はまとめない場合と同じ。S2 は 5 集約とも残るがこれで網羅できる）。自発操作があるモデルは既定でまとめず、`--fuse-human` で「人の操作は出した直後に配送される」前提としてまとめる（結果・check.json の `assumptions`・HTML に前提を添え、無条件の「網羅して違反なし」とは言わない）。`--no-fuse` でまとめない。check.json の `human_delivery` に fused / fused-assumed / separate を残す。

意味チェック（観点別 LLM 起動）は Agent tool で `.claude/skills/eventstorming-facilitator/references/checks/*.md` の 6 観点を 1 つずつ呼ぶ。詳細は `references/quality-check.md`。

## アーキテクチャの押さえどころ

DML → HTML の片方向パイプラインで、AI／人間は DML 側のみを触る。

```
docs/eventstorming/*.dml.yaml  ──┐
                                  ├──→ eventstorming_build.py ──→ dist/eventstorming/*.html
.claude/.../templates/event-flow.html  ┘
                                  │
                                  ├──→ validate_dml.py (JSON Schema)
                                  └──→ dmlctl.py (views / checks / set / add / remove)
```

- `eventstorming_build.py` — DML から HTML 全 11 セクション（ストーリー／フロー図／次のアクション／オープンクエスチョン／意思決定ログ／コンテキスト候補（コンテキストマップ）／集約候補／自動処理とシナリオ／不変条件とモデル検査／リードモデル候補／DML 全文ハイライト）を組み立てるレンダラ。Mermaid・自前 SVG・YAML シンタックスハイライトを内蔵。v8 で旧 §1 ハッピーパス＋§2 代替シナリオを §1 ストーリーに統合、v10 で §8・§9 を追加
- `validate_dml.py` — `references/dml.schema.yaml`（JSON Schema Draft 2020-12）で **構文** validity を機械検証。空 YAML や非 dict は「未記述」として違反扱いしない（進行中セッション許容）
- `dmlctl.py` + `dml_filters/views.py` + `dml_filters/checks.py` — AI コンテキスト圧迫を避けるため、観点別スライスの I/O と純構造チェック（LLM 不要）を提供。view・check は `dmlctl views` / `dmlctl checks` で一覧（`severity: warn` の指摘は終了コードに影響しない）
- 意味 validity（参照の実在・因果整合・モデル品質）は LLM ベースの `references/checks/*.md` が担う。**スキーマ通過は必要条件であって十分条件ではない**

## DML の構造（要点）

構文の真実源は `.claude/skills/eventstorming-facilitator/references/dml.schema.yaml`、**設計判断・モデリングルールの正典は `references/ddd-playbook.md`**（DDD 概念軸）。以下は repo オリエンテーション用の構造早見（ルールの詳細・根拠は playbook 各 § が持つ）：

- トップレベルは object、必須キー無し（空 `{}` も valid）
- モデル本体: `contexts[]` / `aggregates[]` / `scenarios[]` / `policies[]` / `decisions[]`（v6 で `flows[]` 廃止）
- 散文系: `session` / `narratives[]` / `actions[]` / `questions[]` / `queries[]` / 任意 `domains[]`（v8 で `story` 廃止して `narratives[]` に統合）
- `narratives[]` は `kind: happy` / `kind: alt` で散文を区別（kind 必須）。`kind: happy` は 0 or 1 件（`narrative_happy_unique` で検出）
- フロー連鎖は `narratives[].entry` を起点に `scenarios[].next` / `brs[].terminal` で表現（旧 `flows[]` の役割を分散保持）
- `aggregates[]` は v3 でトップレベル化、`contexts[].aggs` は名前リストだけの軽量名簿（双方向参照）
- `scenarios[].name` のみ日本語（アクター＋行為）。それ以外の識別子は英語 PascalCase または `lowercase-with-hyphen`
- `policies[]` は EVENTUAL-TX 専用。SAME-TX 分岐は発行元 scenario の `brs` で書く
- `decisions[].options[]` は `name`（英語 slug 推奨）と任意の `label`（日本語）で「日本語 (english-id)」表示

## ファシリテーション セッションの保存先

- 進行中 / 履歴: `docs/eventstorming/eventstorming-YYYYMMDD-HHMM.dml.yaml`
- 生成 HTML: `dist/eventstorming/eventstorming-YYYYMMDD-HHMM.html`（gitignore 済み）
- スキル改善メモ: `docs/skill-improvements/`
