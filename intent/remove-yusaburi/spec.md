# Spec: yusaburi スキルの写しをリポジトリから外す

## 要件

1. リポジトリから次の4ファイルを削除する。
   - `.claude/skills/yusaburi/SKILL.md`
   - `.claude/skills/yusaburi/references/cognitive-biases.md`
   - `.claude/skills/yusaburi/references/critical-thinking-frameworks.md`
   - `.claude/skills/yusaburi/references/provocative-questions.md`
2. 削除の直前に次の2つを確かめる。どちらかを満たさなければ、削除せずに報告する。
   - `~/.claude/skills/yusaburi` が実在し、`diff -r` で差がない。
   - `.claude/skills/yusaburi/` の外に `yusaburi`、「揺さぶり」、「ゆさぶり」への参照がない（この作業の `intent/remove-yusaburi/` は除く）。
3. `~/.claude/skills/` の側は、読むだけにする。

## 設計

`git rm -r .claude/skills/yusaburi` で削除し、1つのコミットにする。ほかのファイルは変えない。

```mermaid
flowchart TD
  A[直前の確認] --> B{中身が同じで参照なし}
  B -->|はい| C[写しを git rm]
  B -->|いいえ| D[消さずに報告]
  C --> E[共通側の無事を確認]
  E --> F[既存のテスト]
```

履歴の書き換えはしない。消したファイルは、git の履歴からいつでも取り戻せる。

## 完成条件

- `git ls-files .claude/skills/yusaburi` が空で、フォルダもない。
- `~/.claude/skills/yusaburi` の4ファイルの SHA-256 が、削除の前後で同じ。
- `intent/remove-yusaburi/` を除き、リポジトリに `yusaburi` への参照がない。
- main との差分が、4ファイルの削除と `intent/remove-yusaburi/` の追加だけになっている。
- 既存のテストの結果が変更前と同じで、新しい失敗がない。

## 懸念点

- 変更前から失敗しているテストが1件ある。`test_dml_to_quint.py` の `test_timeout_with_grandchild_holding_the_pipe` が、macOS にない `setsid` コマンドを使っているため失敗する。
  - 変更前の結果は、pytest が成功400件、失敗1件、スキップ34件。スモークテストが成功36件、失敗1件（中で同じテストを呼んでいるため）。
  - この作業とは関係がなく、「消すのは yusaburi だけ」という条件もあるので、ここでは直さない。
- ほかの人、別の PC、クラウドのセッションでは、このスキルを使えなくなる（利用者は了承済み）。
- リポジトリの履歴には残るので、clone したときの容量はほとんど減らない。減るのは、作業ツリーのファイルと読み込まれるスキルの数である。
