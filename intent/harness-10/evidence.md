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
- 結果: 確かめていない（モデル検査のテストの一部を実行中）
- 確かめ方: `python3 -m pytest -q tests`（ファイルごとに分けて実行）と `bash tests/smoke_test_dmlctl.sh`
- 出力: ここまで失敗0件。終わっていないのは、壊れたモデル51通りを2回ずつ調べる長いテスト（`fuse` と `slice`、約20分ずつ）
