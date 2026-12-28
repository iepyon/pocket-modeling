# Spec: yusaburi スキルの写しを外し、macOS で失敗するテストを直す

## 要件

### A. 写しの削除

1. リポジトリから次の4ファイルを削除する。
   - `.claude/skills/yusaburi/SKILL.md`
   - `.claude/skills/yusaburi/references/cognitive-biases.md`
   - `.claude/skills/yusaburi/references/critical-thinking-frameworks.md`
   - `.claude/skills/yusaburi/references/provocative-questions.md`
2. 削除の直前に次の2つを確かめる。どちらかを満たさなければ、削除せずに報告する。
   - `~/.claude/skills/yusaburi` が実在し、`diff -r` で差がない。
   - `.claude/skills/yusaburi/` の外に `yusaburi`、「揺さぶり」、「ゆさぶり」への参照がない（この作業の `intent/remove-yusaburi/` は除く）。
3. `~/.claude/skills/` の側は、読むだけにする。

### B. テストの修正

4. `test_timeout_with_grandchild_holding_the_pipe` が、`setsid` コマンドのない macOS でも通る。
5. このテストが確かめる内容（孫がプロセスグループの外で出力のパイプを握っていても、途中までの出力から深さを読んで「時間切れ」を返す）は変えない。
6. `stop_group` が、macOS でも例外を出さずに、残りの出力か `None` を返す。

## 設計

### A. 写しの削除

`git rm -r .claude/skills/yusaburi` で削除し、1つのコミットにする。

```mermaid
flowchart TD
  A[直前の確認] --> B{中身が同じで参照なし}
  B -->|はい| C[写しを git rm]
  B -->|いいえ| D[消さずに報告]
  C --> E[共通側の無事を確認]
  E --> F[既存のテスト]
```

履歴の書き換えはしない。消したファイルは、git の履歴からいつでも取り戻せる。

### B. テストの修正

変えるのは、`.claude/skills/eventstorming-facilitator/scripts/` の2ファイルで、それぞれ1か所だけにする。

- `tests/test_dml_to_quint.py`: 偽の quint の中の `setsid sleep 30 &` を、`set -m` と `sleep 30 &` に置き換える。`set -m` は bash の機能で、裏で動かすコマンドを別のプロセスグループに分ける。macOS と Linux のどちらの bash にもあり、新しい道具は要らない。
- `dml_to_quint.py` の `stop_group`: `os.killpg` の `ProcessLookupError` に加えて、`PermissionError` も無視して先へ進む。

`stop_group` が落ちる流れは次のとおり。Linux では2回目の信号がエラーにならないので、これまで表に出なかった。

```mermaid
sequenceDiagram
  participant S as stop_group
  participant Q as quint（親）
  participant G as 孫（別グループ）
  S->>Q: 1回目の信号（SIGTERM）
  Q-->>S: 終了（回収待ち）
  G-->>S: パイプを握り続ける
  S->>Q: 2回目の信号（SIGKILL）
  Q-->>S: macOS では PermissionError
```

## 完成条件

- `git ls-files .claude/skills/yusaburi` が空で、フォルダもない。
- `~/.claude/skills/yusaburi` の4ファイルの SHA-256 が、削除の前後で同じ。
- `intent/remove-yusaburi/` を除き、リポジトリに `yusaburi` への参照がない。
- 元の分岐点（origin/main の 77c4a95）との差分が、4ファイルの削除、Bの2ファイルの修正、`intent/remove-yusaburi/` の追加だけになっている。
- macOS で、pytest とスモークテストに失敗がない。変更前は、pytest が成功400件・失敗1件・スキップ34件、スモークテストが成功36件・失敗1件だった。
- 以前の不具合（`stop_group` が `None` を返したときに途中までの出力を使わない）をわざと戻すと、直したテストが失敗する。

## 懸念点

- Bでは、テストだけでなく本体の `dml_to_quint.py` も1行変える。テストの `setsid` だけを直しても、本体が例外で落ちるので通らないことを、リポジトリの外の写しで確かめた。両方を直すと、写しでは pytest が成功401件・失敗0件・スキップ34件になった。
- `PermissionError` を無視すると、本当に権限がなくて止められないときも、そのまま先へ進む。止める相手は自分で起動したプロセスなので、実際に起きる見込みは小さい。
- 確かめるのは macOS だけになる。Linux では実行して確かめていない。
- 近くの `test_ctrl_c_stops_the_process_group` は、macOS では残ったプロセスを見つけられない。プロセスの生死を見る `alive` が Linux の `/proc` を使っていて、macOS では常に「止まっている」と答えるためである。いま失敗しているテストではないので、この作業では直さない。
- ほかの人、別の PC、クラウドのセッションでは、このスキルを使えなくなる（利用者は了承済み）。
- リポジトリの履歴には残るので、clone したときの容量はほとんど減らない。減るのは、作業ツリーのファイルと読み込まれるスキルの数である。
