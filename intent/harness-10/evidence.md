# Evidence: 聞いていないことを事実に書かない

どれも 2027-01-01 に、この Mac の作業ツリーで確かめた。`$S` は `.claude/skills/eventstorming-facilitator/SKILL.md`。

## 1. 話の書き方が手順に入る
- 結果: 満たした
- 確かめ方: spec.md の1行を取り出し、`grep -cxF` で `$S` と丸ごと比べた。位置は `grep -n` で見た
- 出力: 一致は1件。41行目にあり、「特に間違えやすいもの」（35行目）の中で `narratives[].via` の行（42行目）の直前
## 2. ほかの部分は変わらない
- 結果: 満たした
- 確かめ方: `git diff --numstat main HEAD`
- 出力: `intent/` の外は `$S` の追加1行、削除0行だけ。bantty が足したフックの2か所は、利用者の答えを受けて `c8c498f` で消した
## 3. テストが通る
- 結果: 満たした
- 確かめ方: `python3 -m pytest -q tests` と `bash tests/smoke_test_dmlctl.sh`
- 出力: pytest は401件通過、失敗0件、34件スキップ。smoke は37件通過、失敗0件。どちらも変更前と同じ
- 確かめていないこと: スキップされた、TLC を使うモデル検査のテスト。`test_dml_to_quint_fuse.py` と `test_dml_to_quint_slice.py` の、壊れたモデルを全部調べる長い2件を含む
- 理由: `QUINT_BIN` と `QUINT_TLC` を設定して `test_dml_to_quint_forall.py` の2件を試すと、リポジトリの外の `~/.quint/apalache-dist-0.62.4/apalache/bin/apalache-mc` が `Operation not permitted` で動かず、2件とも失敗した。長い2件も同じものを使うので、動かしていない
