# Evidence: 聞いていないことを事実に書かない

`$S` は `.claude/skills/eventstorming-facilitator/SKILL.md`。

## 1. 話の書き方が手順に入る
- 結果: 満たした
- 確かめ方: spec.md の1行を取り出し、`grep -cxF` で `$S` と丸ごと比べた。位置は `grep -n` で見た
- 出力: 一致は1件。41行目にあり、「特に間違えやすいもの」（35行目）の中で `narratives[].via` の行（42行目）の直前
## 2. ほかの部分は変わらない
- 結果: 満たした
- 確かめ方: `git diff --numstat ce2f552 HEAD`（`ce2f552` は実装を始める前のコミット）
- 出力: `intent/` の外は `1 0 $S` だけ。なお `ce2f552` 自体は bantty が `.claude/hooks/bantty-notify.sh` と `.claude/settings.json` を足したもので、main との差分にはこの2つも出る
## 3. テストが通る
- 結果: 満たした
- 確かめ方: 行を足したあとに、`python3 -m pytest -q tests`（`QUINT_BIN` と `QUINT_TLC` を設定し、ファイルごとに分けて全ファイルを実行）と `bash tests/smoke_test_dmlctl.sh`
- 出力: `pytest` は435件すべて通過（失敗0、スキップ0）。内訳は、モデル検査以外241、`test_dml_to_quint.py` 110、`forall` 18、`fuse` 20、`instances` と `slice` 46。`smoke_test_dmlctl.sh` は37件通過、失敗0
- 補足: `fuse` は、20件の通過を見たあと、別に動かしていた `instances` と `slice` の重複分を止めたので、終わりのまとめの行は出ていない
