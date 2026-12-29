# Plan: 存在しない履歴への案内を消す

## 決めたことと理由

- 完成条件は、テストを足さずに `grep` と `git` のコマンドで確かめる。理由: 文書の1行を消すだけで、文言を固定するテストは今後の書き直しの邪魔になる。
- 戻せるかは、`git revert` を実際に行わず、消すコミットの差分を逆向きに当てた結果を元の内容と比べて確かめる。理由: ブランチに余分なコミットを残さない。

## 変更するファイル

- `.claude/skills/eventstorming-facilitator/references/ddd-playbook.md`（17 行目だけ）

## 作業の順番

- [ ] 17 行目のかっこ書きを消し、その変更だけをコミットする
- [ ] 完成条件 1〜4 を確かめる
- [ ] 既存のテストを実行する
- [ ] evidence.md を書いてコミットする

## リスク

- ほかの行まで変えてしまう。差分が 1 行だけであることを確かめる。

## 確かめ方

- `grep -c` で、消した言葉が 0 件、残す行が 1 件であることを見る。
- `git show --numstat` で、1 ファイル、1 行の置き換えだけであることを見る。
- `cd .claude/skills/eventstorming-facilitator/scripts && python3 -m pytest -q tests`
