# Intent: モデリング規則の食い違いを直す

## 問題

eventstorming-facilitator の規則と例が、2 か所で食い違っている。
`/doctor prompt-audit`（日付の記録なし）が、どちらも確度「高」で指摘した。
AI がどちらを読むかで、出来上がるモデルや指摘の内容が変わる。

1. **「同名異義」と「異名同義」が逆。** 構造チェックの実装と `bc-vocabulary-consistency.md` の定義は「同名異義＝同じ日本語が別の識別子を指す」。ところが `quality-check.md` の表と、`bc-vocabulary-consistency.md` の末尾の例は逆に書いている。
2. **禁止した書き方を、表と参照例が勧めている。** playbook §6 と SKILL.md は「POLICY の CMD に、人でない actor のシナリオを置かない」と決めている。ところが playbook §2 の表は System のシナリオを書くよう案内し、`examples/sample.dml.yaml` には実際に 2 つある。

## 期待する成果

- 「同名異義」「異名同義」の意味が、定義、例、構造チェックでそろう。
- playbook §2 の表と参照例が、§6 の決まりのとおりになる。

## 影響を受ける利用者とシステム

- eventstorming-facilitator を使う人と、スキルを読む AI。
- 影響なし: スクリプトの動作、`docs/eventstorming/` の作成済みのモデル。

## 価値の確かめ方

- だれが、どう使えば、作った価値があったと言えるか: 利用者が `/doctor prompt-audit` を再実行し、この 2 件の指摘が出ない。
- 確かめる時期: なし（取り込んだあと、すぐに確かめられる）

## 制約

- 変えるのは、依頼にある 4 ファイルだけ。
- playbook の 17 行目には触れない（harness-8 が変える予定）。
- `RefundPayment` のシナリオは残す。
- 参照例の編集は、dmlctl か、Claude Code の外のエディタで行うと依頼にある。

## 未解決の質問

1. 参照例をどう書き換えるか。この作業の環境では、コマンドから `.claude/skills/` に書けない設定になっていて、dmlctl では保存できない見込み。すすめは、一時フォルダの写しを dmlctl で直し、その結果を Claude Code の編集ツールで写すこと（spec.md の設計 4）。→ 利用者の答え: すすめのとおり。
2. playbook §6 の「副作用専用 POLICY の `cmd` 省略基準」にも、同じ食い違いが残る。「AGG を更新する処理が含まれるなら必ず `cmd` と SCENARIO を書く」とあり、「人でない actor のシナリオを置かない」と合わない。レビューで、同じ §6 の「変えるならシナリオを書いて POLICY は `cmd` でそれを指す」も見つかった。→ 利用者の答え: 2 か所とも直す。シナリオは書かず、POLICY に書く。
