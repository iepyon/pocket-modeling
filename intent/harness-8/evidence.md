# Evidence: 存在しない履歴への案内を消す

消すコミットは `b422b9a`。以下の `$F` は `.claude/skills/eventstorming-facilitator/references/ddd-playbook.md`。

## 1. 履歴への案内が消えている
- 結果: 満たした
- 確かめ方: `grep -c '履歴注記' $F` と `grep -c '履歴はルート' $F`
- 出力: どちらも 0

## 2. 現行仕様のみの文が残る
- 結果: 満たした
- 確かめ方: `` grep -cxF -- '- 本書は**現行仕様のみ**を記述する。' $F ``
- 出力: 1

## 3. ほかの行は変わらない
- 結果: 満たした
- 確かめ方: `git show --numstat --format= b422b9a`
- 出力: `1 1 $F` だけ（1 ファイル、1 行の置き換え）

## 4. 1回の操作で戻せる
- 結果: 満たした
- 確かめ方: `git revert` そのものは行わず、`b422b9a` の差分を写しに逆向きに当て（`git apply -R`）、`git hash-object` の値を `git rev-parse b422b9a^:$F` と比べた
- 出力: どちらも `1ee32f9175b6747208f33b6a95c519c1e3c2520c` で一致

## 参考: 既存のテスト

- `python3 -m pytest -q tests`: 401 件通過、34 件スキップ、失敗なし。スキップは、33 件が `QUINT_BIN` / `QUINT_TLC` の未設定、1 件が playwright なしによる。
- `bash tests/smoke_test_dmlctl.sh`: 確かめていない。サンドボックスが一時フォルダの作成（`mktemp`）を止めたため、最初で終わった。
- スクリプトとテストは `ddd-playbook.md` を参照していない（`grep -rl ddd-playbook` で確認）。
