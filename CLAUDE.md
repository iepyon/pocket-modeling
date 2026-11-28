# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## このリポジトリは何か

EventStorming／DDD ドメインモデリングのファシリテータースキル一式を抱えるナレッジリポジトリ。アプリケーションコードは持たず、生成物は次の 2 種類のみ：

- `docs/eventstorming/<session>.dml.yaml` — DML（Domain Modeling Language、YAML）で書かれたドメインモデルのソース・オブ・トゥルース
- `dist/eventstorming/<session>.html` — DML から機械生成される閲覧用 HTML（`dist/` は gitignore 済み）

中身のスキルは `.claude/skills/eventstorming-facilitator/` に集約。詳細仕様は `.claude/skills/eventstorming-facilitator/SKILL.md` と `references/*`、特に **`ddd-playbook.md`（DDD モデリングルールの正典）** と `dml.schema.yaml`（構文の真実源）を参照。

### もう一つのモデリング軸：ディメンショナル・モデリング

DDD（EventStorming）に加え、**Kimball 流のディメンショナル・モデリング（データウェアハウス／BI 設計）**のファシリテータースキルを `.claude/skills/dimensional-modeling-facilitator/` に持つ。DDD が「業務が正しく動くための運用モデル」なら、こちらは「業務を測るための分析モデル」。両者は独立した別成果物で、互いに干渉しない。

- `docs/dimensional/<session>.dimml.yaml` — DimML（Dimensional Modeling Language、YAML）で書かれた分析モデルのソース・オブ・トゥルース
- `dist/dimensional/<session>.html` — DimML から機械生成されるバスマトリクス＋スタースキーマ HTML（`dist/` は gitignore 済み）

詳細は `.claude/skills/dimensional-modeling-facilitator/SKILL.md` と `references/*`、特に **`dimensional-playbook.md`（Kimball モデリングルールの正典）** と `dimml.schema.yaml`（構文の真実源）を参照。EventStorming と違い **DimML は AI が直接 `Read`/`Write`/`Edit` してよい**（専用 CLI・ブロックフックは持たない中量パイプライン）。書き込み後に validate → build を手で回す：

```sh
# DimML 検証（構文＋参照整合。違反で exit 1）
python3 .claude/skills/dimensional-modeling-facilitator/scripts/validate_dimml.py docs/dimensional/<session>.dimml.yaml
# DimML → HTML ビルド（バスマトリクス＋スタースキーマ Mermaid ER）
python3 .claude/skills/dimensional-modeling-facilitator/scripts/dimml_build.py docs/dimensional/<session>.dimml.yaml
python3 .claude/skills/dimensional-modeling-facilitator/scripts/dimml_build.py --all   # 全件
```

## 最重要の運用原則

- **DML が唯一の真実源**。HTML は派生物なので絶対に手で編集しない。`.md` 入力サポートは v5 で廃止済み（YAML-only）
- **DML への I/O は `scripts/dmlctl.py` 経由のみ**。`docs/eventstorming/*.dml.yaml` への `Read`/`Edit`/`Write` は **PreToolUse フック（`scripts/hooks/block_direct_dml.py`）が技術的にブロック**する（exit 2、stderr で dmlctl 代替コマンドを案内）。新規作成は `dmlctl init`、参照は `dmlctl view`、編集は `dmlctl set/add/remove/update`。手動編集が必要な場合は Claude Code の外のエディタを使う。**フックが止めるのは `Read`/`Edit`/`Write` 系だけ**で、`Grep` ツールや Bash の `grep` による語の探索は止めない（方針の趣旨は「全文を読み込まない・直接編集しない」なので、散文中の語の残りを探す用途に限って `Grep` を使ってよい。識別子の探索は `dmlctl refs` を使う）。フックのパスは `$CLAUDE_PROJECT_DIR` 基準なので、作業フォルダがサブフォルダに移っても効く
- **dmlctl 経由の書き込みは build + validate を自動実行**（PreToolUse で Write/Edit がブロックされるため PostToolUse hook が走らない代わり、dmlctl 自身が後処理を回す）。テストで抑止するときは `--no-postprocess`
- **PostToolUse hook** は安全網として残置（直接 Write/Edit が万一すり抜けた場合の build + validate）。通常は dmlctl 経由なので発火しない
- **Artifact ツールがあるセッションでは HTML を Artifact として公開する**（`eventstorming_build.py <dml> --artifact` → `dist/eventstorming/<session>-artifact.html`）。ページ上部の質問パネルに 1 問ずつ出し、回答が届いたら DML 更新 → 再公開 → 次の質問。手順・db の形・守ることは SKILL.md「Artifact 上のグリル」。ディメンショナル側は未対応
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

# DML 新規作成（テンプレートから session 入り空 DML を生成。<file> と --session-id を省くと実時計 UTC から付く）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py init [<file>] --domain=<name> [--session-id=<id>] [--goal=...] [--started-at=...]

# DML 構造化編集（コメント・引用形式を維持、書き込み後 build+validate 自動実行）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py set    <file> --path=<a.b.c>   (--value=<yaml-lit> | --value-file=<path>)
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py add    <file> --to=<list-path> (--item=<yaml-lit>  | --item-file=<path>) [--before=<k=v> | --after=<k=v>]
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py update <file> --path=<list-path> --where=<key=value> (--set-key=... --value=... | --merge-yaml=...)
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py remove <file> --path=<a.b.c> [--where=<key=value>]

# パスの期待型ヒント（書き込み前の型確認。型非対称由来のリトライ防止。ファイル引数不要）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py hint --path=<a.b.c>

# セッション進行（phase 前進は enum 検証つき糖衣。--phase で任意指定、--status 同時更新可）
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py advance <file> [--phase=<v>] [--status=<text>]
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py action  <file> --id=<id> [--not-done]
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py decision <file> --id=<D#> --choose=<option名>   # 採用案の付け替え（選び直し）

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

集約をまたぐ性質のモデル検査（スパイク）: DML に `invariants[]`（`kind: safety` は `never` の状態の組が同時に成立しない／`kind: liveness` は `when` ならいずれ `eventually`）を書き、`dmlctl quint <file> --run` で Quint の非同期状態遷移系（POLICY 連鎖・メッセージ拒否・順序の揺れ）に変換して safety をランダムシミュレーションで検査する。他集約の状態への実行前提は `scenarios[].requires` / `policies[].requires`（`{agg, in:[状態]}` の配列）に書くと、配送の条件として検査に反映される（自然文の `errs` / `rules` は読めない）。ランダム検査は稀な経路を見逃すため `--max-samples` は既定 6000（違反が出ないことは保証ではない）。変換モデルと制約（各集約 1 インスタンス・EVT と遷移先の対応づけの過大近似）は `scripts/dml_to_quint.py` 冒頭。`quint` CLI（`npm i -g @informalsystems/quint`）が必要。liveness は「システム側の遷移が尽きた静止状態で `when` が成り立つなら `eventually` も成り立つ」という safety に落として `stepLive`（配送優先スケジューラ）上で検査する（Apalache の temporal 検査は規模的に実用外）。`--run` の評価器は既定 `--backend=auto`（rust で結果が出なければ typescript でやり直す。評価器を取得できない環境向け）。`--verify` は Apalache による有界の網羅検査で遅い（9 ステップ約 2 分）ため、深い状態は `--run` で見る。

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

- `eventstorming_build.py` — DML から HTML 全 9 セクション（ストーリー／フロー図／次のアクション／オープンクエスチョン／意思決定ログ／コンテキスト候補／集約候補／リードモデル候補／DML 全文ハイライト）を組み立てる 1,900 行超のレンダラ。Mermaid・自前 SVG・YAML シンタックスハイライトを内蔵。v8 で旧 §1 ハッピーパス＋§2 代替シナリオを §1 ストーリーに統合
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
- `decisions[].options[]` は `name`（英語 slug 推奨）と任意の `label`（日本語）で「日本語 (english-id)」表示。複数選択の回答は `chosen` を配列にする
- 集約の生成は `transitions[]` に `from: NONE` で書く。検査の都合で足した遷移は `for_check: true` ＋ `note`
- 代替の流れが分岐を通ってメインに戻る（差し戻しのループ）ときは、その分岐に `brs[].flows: [<narrative id>]`
- 進行役（AI）が下書きした集約・自動処理・不変条件・決まりには `drafted_by: ai-draft`（本人確認後に `user`）。本人未確認の一覧は `dmlctl view <file> --view=ai-decided`

## ファシリテーション セッションの保存先

- 進行中 / 履歴: `docs/eventstorming/eventstorming-YYYYMMDD-HHMM.dml.yaml`
- 生成 HTML: `dist/eventstorming/eventstorming-YYYYMMDD-HHMM.html`（gitignore 済み）
- スキル改善メモ: `docs/skill-improvements/`
