# Plan: yusaburi スキルの写しを外し、macOS で失敗するテストを直す

## 決めたことと理由

- 孫プロセスを分けるのに bash の `set -m` を使う。理由: `os.setsid()` を呼ぶ Python を挟む案は、起動が遅れると孫が分かれる前に止められ、結果が安定しない。`set -m` は次の行へ進む前にグループが分かれる。
- `stop_group` で `PermissionError` を無視する。理由: 先に親の終了を調べて信号を省く案は、親だけが終わって同じグループの子が残ったときに、その子を止められなくなる。
- テストの修正、本体の修正、写しの削除を別のコミットにする。理由: 1つのコミットにまとめる案より、直す前の失敗を確かめやすく、1つだけ取り消すこともできる。

## 変更するファイル

- 修正: `.claude/skills/eventstorming-facilitator/scripts/tests/test_dml_to_quint.py`（偽の quint の `setsid` を `set -m` に置き換える）
- 修正: `.claude/skills/eventstorming-facilitator/scripts/dml_to_quint.py`（`stop_group` の `except` を1行）
- 削除: `.claude/skills/yusaburi/` の4ファイル

## 作業の順番

1. テストを直し、`stop_group` の `PermissionError` で失敗することを確かめてコミットする。
2. `stop_group` を直し、テストが通ることを確かめてコミットする。
3. 写しと共通側の中身が同じことと、参照がないことを確かめ直す。共通側の SHA-256 を控える。
4. `git rm -r .claude/skills/yusaburi` で消してコミットする。
5. pytest とスモークテストを実行し、下の「確かめ方」を一通り行う。

## リスク

- 3で違いや参照が見つかったら、消さずに報告する。
- 失敗したテストが `sleep 30` のプロセスを残すことがある。30秒で自然に終わる。

## 確かめ方

- `git ls-files .claude/skills/yusaburi` が空で、フォルダもない。
- `~/.claude/skills/yusaburi` の SHA-256 が、3で控えたものと同じ。
- `intent/remove-yusaburi/` の外に、`yusaburi`、「揺さぶり」、「ゆさぶり」がない。
- `git diff --stat 77c4a95` に、予定したファイルだけが出る。
- pytest とスモークテストに失敗がない。
- リポジトリの外の写しで `out = rest` に戻すと、直したテストが失敗する。
