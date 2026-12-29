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
- 確かめ方: `.claude/skills/eventstorming-facilitator/examples/sample.dml.yaml` を読み込み、`scenarios[].cmd` を一覧にした。dmlctl で直した写しと `cmp` で比べた
- 出力: 8 件のシナリオに `ExecutePayment` と `FinalizeEnrollment` はなく、`RefundPayment` はある。写しと完全に一致

## 4. 節目が2個ある
- 結果: 満たした
- 確かめ方: `.claude/skills/eventstorming-facilitator/examples/sample.dml.yaml` を読み込み、`pivotal: true` のシナリオを一覧にした
- 出力: 「主催者がイベントを公開する」と「参加者がイベントに参加申込する」の 2 個

## 5. 構造チェックが通る
- 結果: 満たした
- 確かめ方: `dmlctl validate` と `dmlctl check --all` を `.claude/skills/eventstorming-facilitator/examples/sample.dml.yaml` に実行した
- 出力: schema OK、exit 0、error 0 件、warn 9 件（変更前も 9 件）

## 6. テストが通る
- 結果: 満たした
- 確かめ方: `.claude/skills/eventstorming-facilitator/scripts/tests/test_html_escaping.py`、同じフォルダの pytest 全体、`.claude/skills/eventstorming-facilitator/scripts/tests/smoke_test_dmlctl.sh` を実行した。smoke テストは書き換えず、`mktemp` の作成先だけを、この環境で書き込める一時フォルダに変えた
- 出力: test_html_escaping.py は 7 件すべて通過。pytest 全体は 401 件通過、34 件スキップ、失敗 0 件で、変更前と同じ。smoke テストは PASS 37、FAIL 0（変更前の結果はない）

## 7. 監査の指摘が消える
- 結果: 確かめていない
- 理由: 作業役が使えるスキルに `/doctor` がない。利用者が `/doctor prompt-audit` を再実行して確かめる

## 8. §6の中で決まりがそろう
- 結果: 満たした
- 確かめ方: `git diff` で playbook §6 の 2 か所を spec.md の設計 5 と見比べ、「と SCENARIO を書く」「変えるならシナリオを書いて」を `references/` と SKILL.md で `grep` した
- 出力: 2 か所とも設計 5 の文と一致。前の言い回しは 0 件
