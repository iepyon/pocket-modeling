# Plan: 計画の文書を短く書く
## 決めたことと理由
- なし
## 変更するファイル
- `CLAUDE.md`
## 作業の順番
- [ ] 「運用原則」の末尾に1行足す
- [ ] 差分とテストを確かめ、evidence.md を書く
## リスク
- harness-14（PR #44）と、あとから取り込むほうで衝突するかもしれない。
## 確かめ方
- `git diff`、`pytest`、`smoke_test_dmlctl.sh`
