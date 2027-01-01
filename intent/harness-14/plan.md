# Plan: CLAUDE.md の命名規約の節を消す
## 決めたことと理由
- schema、README、CLAUDE.md の順に直す。理由: どのコミットでも例と案内が欠けない。
- 新しいテストは足さない。理由: 変えるのは文とコメントだけで、動きは変わらない。
- `git revert` は一時フォルダの複製で試す。理由: 作業ブランチに余分なコミットを残さない。
## 変更するファイル
- `dml.schema.yaml`、`README.md`、`CLAUDE.md`
## 作業の順番
- [x] schema に例を足す
- [x] README の案内を直す
- [x] CLAUDE.md の節を消す
- [x] 確かめて evidence.md を書く
## リスク
- 提案13も CLAUDE.md を変えるため、衝突しうる。
## 確かめ方
- 完成条件を1つずつ、コマンドで確かめる。
