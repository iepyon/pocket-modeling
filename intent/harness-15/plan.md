# Plan: 中継の作業でもページを先に出す
## 決めたことと理由
- `capabilities` の1文も足す。理由: 利用者の答え。
## 変更するファイル
- `artifact-grill.md`
## 作業の順番
- [x] 段落を足してコミットする
- [x] テストと差分を確かめ、evidence.md を書く
## リスク
- なし
## 確かめ方
- `grep`、`git diff`、`pytest`、`smoke_test_dmlctl.sh`
