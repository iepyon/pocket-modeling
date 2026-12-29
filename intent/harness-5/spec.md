# Spec: モデリング規則の食い違いを直す

## 要件

1. 「同名異義」「異名同義」の説明を、構造チェック `bc_vocabulary_collision` の実装と同じ向きにそろえる。
2. playbook §2 の「内部 CMD」の表を、§6 の決まりに合わせる。
3. 参照例から、POLICY と同じ CMD を出す System のシナリオを消す。
4. playbook §6 の中で、シナリオも書くよう求める 2 か所を、同じ §6 の「POLICY の CMD に、人でない actor のシナリオを置かない」に合わせる。

要件 4 は、実装後のレビューを受けて範囲に足した。
利用者が「2 か所とも、シナリオは書かず、POLICY に書く」と承認した（2026-12-29、まとめ役から受け取った）。

## 設計

場所は行番号ではなく中身で探す。
`references/` と `examples/` は `.claude/skills/eventstorming-facilitator/` の下にある。

### 1. references/quality-check.md

`bc_vocabulary_collision` の行を「lang 辞書の同名異義（同ラベル別 EN）/ 異名同義（同 EN 別ラベル）」にする。

### 2. references/checks/bc-vocabulary-consistency.md

「期待される所見」の 3 行を次にする。

- ✅ 指摘しない例: store-front `Order`「注文」/ trade-in `TradeIn`「下取」— 別の概念に別の言葉
- ❌ 同名異義の不正例: 両 BC が「注文」を扱うのに `Order` / `Purchase` で分かれている
- ⚠ 異名同義: `Quote` が store-front では「概算見積」、別 BC では「引用」になっているなど

### 3. references/ddd-playbook.md §2 の表

- 時刻駆動の行の書き方: 「BULK policy（`qry`・`cmd` 必須）。`actor: System` の scenario は置かない（§6）」。例は policy 名だけにする。
- 内部副作用の行の書き方: 「policy が起こすなら `policies[].cmd` だけで書く（§6）。前 scenario の `brs[].next` で続くなら別 scenario（actor: System）」。例は変えない。

### 4. examples/sample.dml.yaml

- 「システムが決済を実行する」（`ExecutePayment`）と「システムが申込を確定する」（`FinalizeEnrollment`）を消す。同じ動きは POLICY の `RequestPayment` と `FinalizeOnPaymentAndApproval` に書いてあるので、CMD と EVT は失われない。
- 「参加者がイベントに参加申込する」に `pivotal: true` を付け、節目を 2 個に保つ。ここを境に、参加申込の言葉から決済の言葉に変わるため。`brs` があるので、「申込された」と「繰上待ちに登録された」の両方が節目として描かれる。
- 編集は、一時フォルダの写しを dmlctl で直し、その結果を Claude Code の編集ツールで写す。最後に、写しと 1 文字も違わないことを確かめる。

一時フォルダの写しで試した結果は次のとおり。

- schema の検証は通った。
- `check --all` は変更の前後とも error 0 件、warn 9 件。違いは、消したぶんだけ番号がずれた 1 か所だけ。
- `test_html_escaping.py` は、写しを読ませても 7 件すべて通った。

### 5. references/ddd-playbook.md §6 の 2 か所

- 「副作用専用 POLICY の `cmd` 省略基準」の最後の文: 「AGG を更新する処理が含まれるなら必ず `cmd` を書く」にする。
- 「POLICY とシナリオで同じ動きを書くときは中身を揃える」の「内部の集約を変えないなら〜それを指す」の文: 「POLICY が起こす動きは、内部の集約を変えるときも POLICY だけに書く（`cmd` / `evt` / `agg` を書く）。同じ `cmd` のシナリオを足すのは、CMD の失敗（`errs`）を書きたいときと、人が手で同じ CMD を出す経路も本当にあるときだけで、その `actor` は人にする」にする。構造チェックが警告するのは中身の食い違いなので、この文は「構造チェック `policy_scenario_overlap` が警告する。」の後ろに置く。

## 完成条件

- **同名異義の向きがそろう**: `quality-check.md` の `bc_vocabulary_collision` の行と `bc-vocabulary-consistency.md` の例が、設計 1、2 の文と一致し、逆向きの説明が references に残っていない
- **表がSystemシナリオを勧めない**: playbook §2 の表の 2 行が設計 3 の文と一致し、`システムが未着タイムアウトを検出する` が playbook に残っていない
- **参照例から2つ消える**: `sample.dml.yaml` のシナリオに `ExecutePayment` と `FinalizeEnrollment` を出すものがなく、`RefundPayment` を出すものは残っている
- **節目が2個ある**: `sample.dml.yaml` の `pivotal: true` がちょうど 2 個で、片方が「参加者がイベントに参加申込する」に付いている
- **構造チェックが通る**: `dmlctl check examples/sample.dml.yaml --all` が exit 0 で、warn が変更前の 9 件から増えない
- **テストが通る**: `test_html_escaping.py` がすべて通り、ほかのテストに新しい失敗がない
- **監査の指摘が消える**: `/doctor prompt-audit` を再実行し、この 2 件が出ない
- **§6の中で決まりがそろう**: playbook §6 の 2 か所が設計 5 の文と一致し、`必ず `cmd` と SCENARIO を書く` と `変えるならシナリオを書いて` が playbook に残っていない

## 懸念点

- **監査は作業役が実行できない見込み。** 使えるスキルの一覧に `/doctor` がない。その場合、最後の条件は「確かめていない」と書き、利用者の確認として残す。
- **参照例の図が変わる。** 決済と申込確定は、シナリオの付箋ではなく、POLICY の付箋として描かれる。
- **harness-8 も playbook を変える。** 離れた行なので、衝突はしない見込み。

## 任意の確認

- plan: しない
- diff: しない
- PR の前: しない
- 理由: 文書と参照例だけの小さな変更で、すぐ戻せるため
