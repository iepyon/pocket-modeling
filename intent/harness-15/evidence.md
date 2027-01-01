# Evidence: 中継の作業でもページを先に出す
## 1. 中継の決まりが載る
- 結果: 満たした
- 確かめ方: spec.md の段落を取り出し、`grep -cxF` で `artifact-grill.md` と1行まるごと比べた
- 出力: 一致は1件で30行目。「最初のターン」の節（5〜33行目）の中にある
## 2. ほかの部分は変わらない
- 結果: 満たした
- 確かめ方: `git diff --stat 7222ccd HEAD` と、`artifact-grill.md` の差分を見た
- 出力: `artifact-grill.md` は段落と空行の2行の追加だけ。ほかの変更は `intent/harness-15/` だけ
## 3. テストが通る
- 結果: 満たした
- 確かめ方: `scripts` で `python3 -m pytest -q tests` と `bash tests/smoke_test_dmlctl.sh`
- 出力: pytest は401件通過、失敗0件、省略34件。smoke は37件通過、失敗0件
- 省略の理由: `QUINT_BIN` / `QUINT_TLC` が未設定（モデル検査）、playwright がない（画面）。どちらも今回の文書は使わない
