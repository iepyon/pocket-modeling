# Evidence: モデリング規則の食い違いを直す

## 1. 同名異義の向きがそろう
- 結果: 満たした
- 確かめ方: `git diff` で spec.md の文と見比べ、逆向きの言い回し（「同名異義（同 EN」「異名同義（同ラベル」「異名同義の正当例」など）を `references/` と SKILL.md で `grep` した
- 出力: 4 行とも設計 1、2 の文と一致。逆向きの説明は 0 件

## 2. 表がSystemシナリオを勧めない
- 結果: 満たした
- 確かめ方: `git diff` で playbook §2 の表の 2 行を見比べ、`システムが未着タイムアウト` を `grep` した
- 出力: 2 行とも設計 3 の文と一致。消した例は 0 件

## 3. 参照例から2つ消える
- 結果: 満たした
- 確かめ方: `sample.dml.yaml` を読み込み、`scenarios[].cmd` を一覧にした。dmlctl で直した写しと `cmp` で比べた
- 出力: 8 件のシナリオに `ExecutePayment` と `FinalizeEnrollment` はなく、`RefundPayment` はある。写しと完全に一致

## 4. 節目が2個ある
- 結果: 満たした
- 確かめ方: `sample.dml.yaml` を読み込み、`pivotal: true` のシナリオを一覧にした
- 出力: 「主催者がイベントを公開する」と「参加者がイベントに参加申込する」の 2 個

## 5. 構造チェックが通る
- 結果: 満たした
- 確かめ方: `dmlctl validate` と `dmlctl check --all` を `sample.dml.yaml` に実行した
- 出力: schema OK、exit 0、error 0 件、warn 9 件（変更前も 9 件）

## 6. テストが通る
- 結果: 確かめていない（pytest はすべて通った。`smoke_test_dmlctl.sh` だけ動かせていない）
- 確かめ方: `tests/test_html_escaping.py` と、`scripts/tests` の pytest 全体を実行した
- 出力: `test_html_escaping.py` は 7 件すべて通過。全体は 401 件通過、34 件スキップ、失敗 0 件で、変更前と同じ
- 理由: `smoke_test_dmlctl.sh` は、この環境が一時フォルダへの書き込みを止めるため、変更前も後も最初の行で止まる。このテストは、今回変えた 4 ファイルを名前では参照していない

## 7. 監査の指摘が消える
- 結果: 確かめていない
- 理由: 作業役が使えるスキルに `/doctor` がない。利用者が `/doctor prompt-audit` を再実行して確かめる
