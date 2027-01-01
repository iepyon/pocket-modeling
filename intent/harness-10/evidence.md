# Evidence: 聞いていないことを事実に書かない

どれも 2027-01-01 に確かめた。「クラウド」と書いたもののほかは、この Mac の作業ツリーでの結果。`$S` は `.claude/skills/eventstorming-facilitator/SKILL.md`。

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
- 確かめ方: この Mac で、フックを消したあとに、`python3 -m pytest -q tests` と `bash tests/smoke_test_dmlctl.sh`
- 出力: この Mac では、pytest は401件通過、失敗0件、34件スキップ。smoke は37件通過、失敗0件。スキップは TLC などを使うモデル検査のテストで、リポジトリの外の `~/.quint` にある `apalache-mc` が `Operation not permitted` になり、動かせない
- クラウドの確かめ方: クラウドの作業役の記録（`17aed1a`）による。フックを消す前に、`QUINT_BIN` と `QUINT_TLC` を設定し、ファイルごとに分けて全ファイルを実行
- クラウドの出力: pytest は435件通過、失敗0件、スキップ0件。内訳は、モデル検査以外241、`test_dml_to_quint.py` 110、`forall` 18、`fuse` 20、`instances` と `slice` 46。smoke は37件通過、失敗0件
- クラウドの補足: `fuse` は、20件の通過を見たあと、別に動かしていた `instances` と `slice` の重複分を止めたので、終わりのまとめの行は出ていない
