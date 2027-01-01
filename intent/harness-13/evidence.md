# Evidence: 計画の文書を短く書く
## 1. 短く書く決まりが入る
- 結果: 満たした
- 確かめ方: spec.md の1行と全文が一致する行を `grep -cxF` で数え、`git diff` で位置を見た
- 出力: 1件。「運用原則」の最後の項目
## 2. ほかの部分は変わらない
- 結果: 満たした
- 確かめ方: `git diff --numstat 7222ccd HEAD`（7222ccd は harness-14 を含まない分岐点）
- 出力: `CLAUDE.md` は追加1行、削除0行。ほかは `intent/harness-13/` だけ
## 3. テストが通る
- 結果: 満たした
- 確かめ方: `python3 -m pytest -q tests` と `bash tests/smoke_test_dmlctl.sh`
- 出力: pytest は401件通過、失敗0、省略34（`QUINT_BIN` / `QUINT_TLC` が未設定）。smoke は37件通過、失敗0
