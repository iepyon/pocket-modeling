# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## このリポジトリは何か

EventStorming／DDD ドメインモデリングのファシリテータースキル一式を抱えるナレッジリポジトリ。アプリケーションコードは持たず、生成物は次の 2 種類のみ：

- `docs/eventstorming/<session>.dml.yaml` — DML（Domain Modeling Language、YAML）で書かれたドメインモデルの唯一の真実源
- `dist/eventstorming/<session>.html` — DML から機械生成される閲覧用 HTML（`dist/` は gitignore 済み）

スキルは `.claude/skills/eventstorming-facilitator/`（以下 `<skill>`）。進め方は `<skill>/SKILL.md`、**モデリングルールの正典は `references/ddd-playbook.md`**、構文の真実源は `references/dml.schema.yaml`。

## 運用原則

- **DML の読み書きは `<skill>/scripts/dmlctl.py` 経由だけ**。`docs/eventstorming/*.dml.yaml` への `Read`/`Edit`/`Write` は PreToolUse フック（`scripts/hooks/block_direct_dml.py`）が止める。読むのは `view`、書くのは `init`/`set`/`add`/`update`/`remove`、識別子の改名は `rename`。散文中の語を探す `grep` は使ってよい（識別子は `refs`）。人が手で直すときは Claude Code の外のエディタで
- dmlctl の書き込みは schema 検証と HTML の再ビルドを自動で回す（`--no-postprocess` で抑止）。HTML は手で編集しない
- チャットに DML 全文を流さない
- Artifact ツールがあるセッションでは HTML を Artifact として公開し、質問はページ上部のパネルに出す（`<skill>/references/artifact-grill.md`）
- intent.md・spec.md・plan.md（作業の目的・仕様・手順の文書）と、承認を求める説明は短く書く。1項目は1〜2文、重なる項目は1つにまとめ、理由は利用者の判断に要る分だけ添える。

## YAML キーの命名規約

- **トップレベルは略語禁止**：`contexts` / `aggregates` / `scenarios` / `policies` / `queries` / `decisions` / `questions` / `actions` / `narratives` / `domains` / `session` / `invariants`
- **ネストの短いキーは略語のまま**：`ctx` / `aggs` / `cmds` / `evts` / `pols` / `qrys` / `vos` / `trg` / `trgs` / `brs` / `brMode` / `up` / `dn` / `rel` など（意図的な設計。schema 冒頭の「命名方針」）

## 主要なコマンド

リポジトリルートから実行。依存（`pyyaml` / `jsonschema` / `ruamel.yaml`、モデル検査用の `quint` と Java 21+）は SessionStart フック `.claude/hooks/session-start.sh` が入れる。

```sh
# 下の d は python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py の略。関数は定義せず、このパスのまま実行する
d views / d checks                      # view 名・構造チェック観点の一覧
d view  <file> --view=<name>            # 観点別に読む
d init  <file> --session-id=<id> --domain=<name>
d set / add / update / remove / rename  # 書く（詳細は `d <cmd> --help`、型は `d hint --path=<p>`）
d refs  <file> --name=<id> [--expect-none]
d check <file> --all                    # 構造チェック（error で exit 1）
d quint <file> --check                  # invariants[] のモデル検査（TLC）
d build --all                           # 全 DML の HTML を作り直す
```

意味チェック（6 観点）とモデル検査の進め方・結果の読み方は `<skill>/references/quality-check.md`。モデル検査の変換の仕組みと制約は `scripts/dml_to_quint.py` 冒頭。

テスト: `cd <skill>/scripts && python3 -m pytest -q tests`（`test_dml_to_quint*` は quint が要り遅い）、`bash tests/smoke_test_dmlctl.sh`。

- 変更前から落ちるテストがあれば「変更前と同じ結果ならよい」を完成条件にしない。直すことを intent.md と spec.md の範囲に含める。直せないときは、理由を添えて承認前に利用者に尋ねる。

## アーキテクチャ

DML → HTML の片方向パイプライン。

- `eventstorming_build.py` — DML から HTML（11 セクション）を組み立てる。描画仕様は `scripts/RENDER_SPEC.md`
- `validate_dml.py` — schema による構文検証
- `dmlctl.py` + `dml_filters/`（views / checks / hints / refs） — 観点別の読み書きと構造チェック（LLM 不要）
- `dml_to_quint.py` — invariants[] を Quint に変換してモデル検査
- 意味の妥当性は LLM ベースの `references/checks/*.md`。**schema 通過は必要条件であって十分条件ではない**

## 保存先

- セッション: `docs/eventstorming/eventstorming-YYYYMMDD-HHMM.dml.yaml`
- スキル改善メモ: `docs/skill-improvements/`
