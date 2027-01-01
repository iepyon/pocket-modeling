# Plan: 聞いていないことを事実に書かない
## 決めたことと理由
- テストは足さず、`grep` と `git diff` で確かめる。理由: 文言を固定するテストは書き直しの邪魔になる。
## 変更するファイル
- `.claude/skills/eventstorming-facilitator/SKILL.md`
## 作業の順番
- [ ] 1行を足してコミットする
- [ ] テストを全部動かし、evidence.md を書く
## リスク
- なし
## 確かめ方
- 差分が1行の追加だけか見て、`pytest` と `smoke_test_dmlctl.sh` を動かす。
