# Plan: モデリング規則の食い違いを直す

## 決めたことと理由

- 参照例は、一時フォルダの写しを dmlctl で直し、結果を Claude Code の編集ツールで写す。理由: この環境ではコマンドから `.claude/skills/` に書けない。利用者が spec.md で承認した
- 節目は「参加者がイベントに参加申込する」に付ける。理由: ここを境に、参加申込の言葉から決済の言葉に変わる。「申込を確定し監査記録する」に付けると、監査ログまで節目になる
- playbook §6 の 2 か所（「必ず `cmd` と SCENARIO を書く」「変えるならシナリオを書いて」）も直す。理由: 同じ §6 の決まりと食い違う。利用者が、シナリオは書かず POLICY に書くと決めた
- シナリオを足してよい例外を、直した文にも書く。理由: 同じ §6 の決まりにある例外で、省くと「必ず POLICY だけ」と読めて、別の食い違いになる
- 新しいテストは足さない。理由: 変えるのは文書と参照例だけで、参照例は既存の `test_html_escaping.py` と `dmlctl check` が読む
- `smoke_test_dmlctl.sh` は、`mktemp` の作成先だけを書き込める一時フォルダに変えて動かす。理由: この環境は、既定の一時フォルダへの書き込みを止める。テストは書き換えない

## 変更するファイル

`.claude/skills/eventstorming-facilitator/` の下の 4 件。

- `references/quality-check.md`
- `references/checks/bc-vocabulary-consistency.md`
- `references/ddd-playbook.md`
- `examples/sample.dml.yaml`

## 作業の順番

- [x] 変更前のテストの結果を記録する
- [x] 同名異義の向きをそろえる（quality-check.md、bc-vocabulary-consistency.md）
- [x] playbook §2 の表を直す
- [x] 参照例を直し、写しと一致することを確かめる
- [x] チェックとテストを実行し、evidence.md を書く
- [x] playbook §6 の 2 か所を直し、チェックとテストをやり直す

## リスク

- 編集ツールの許可が下りないことがある。そのときは別の方法で書かず、まとめ役に知らせる。
- 変更前から落ちるテストがある（`setsid` を使うもの）。変更前の結果と比べて判断する。

## 確かめ方

- spec.md の完成条件を、検索、`dmlctl check --all`、pytest、`smoke_test_dmlctl.sh` で 1 つずつ確かめる。
