# Evidence: CLAUDE.md の命名規約の節を消す
確かめたコミット: 32b5515
## 1. 節だけが消える
- 結果: 満たした
- 確かめ方: `git diff --numstat origin/main -- CLAUDE.md` と、差分の目視
- 出力: 追加0行、削除5行（見出し、箇条書き2行、空行2行）
## 2. 拠り所が残る
- 結果: 満たした
- 確かめ方: CLAUDE.md の12行目と、schema の「命名方針」から「型の方針」までを grep
- 出力: 12行目の案内と見出しが1件ずつ、`invariants`、`pols`、`qrys`、`vos` も1件ずつある
## 3. テストが通る
- 結果: 満たした
- 確かめ方: `<skill>/scripts` で `python3 -m pytest -q`（quint 関係とそれ以外に分けて全部）、`bash tests/smoke_test_dmlctl.sh`
- 出力: pytest は401件通過、失敗0件、省略34件。スモークテストは37件通過、失敗0件
- 補足: 省略の33件は `QUINT_BIN` / `QUINT_TLC` が未設定のため。変更前も同じ34件が省略
## 4. 消すキーが schema にある
- 結果: 満たした
- 確かめ方: 消す前の2行からキーを取り出し、schema の `properties` と突き合わせ
- 出力: 最上位12個、ネスト14個とも、定義のないもの0個
## 5. 誤ったキーは書けない
- 結果: 満たした
- 確かめ方: 一時ファイルに `dmlctl set --path=aggs` と、`context` を入れた `dmlctl add --to=aggregates` を実行し、前後を `cmp`
- 出力: 2つとも `Additional properties are not allowed` で終了コード1、ファイルは変わらない
## 6. 1回で元に戻せる
- 結果: 満たした
- 確かめ方: 一時フォルダの複製で `git revert 32b5515` を実行し、origin/main の CLAUDE.md と `cmp`
- 出力: 衝突なし、内容が一致
## 7. 古い案内が残らない
- 結果: 満たした
- 確かめ方: `git grep -n '命名規約' -- . ':!intent'`
- 出力: 1件だけで、CLAUDE.md への案内ではない（`scenario-rules-quality.md` 90行、PascalCase の検証の説明）
