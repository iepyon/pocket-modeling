# Evidence: 実行コマンドと HTML のパスを直す

どれも、リポジトリのルート（作業ツリー）で実際に実行した。DML は `docs/eventstorming/eventstorming-20261213-1000.dml.yaml` を使った。

## 1. ビルドの記載がルートで動く
- 結果: 満たした
- 確かめ方: 直した artifact-grill.md の11、40、50、123行目からコマンドを取り出し、`<dml>` と `<session>` を上の DML に置き換えて実行した。1回ごとに、先に `dist/` を消した
- 出力: 4回とも終了コード 0。`dist/eventstorming/eventstorming-20261213-1000-artifact.html` ができた

## 2. 未反映の確認がルートで動く
- 結果: 満たした
- 確かめ方: 118行目からコマンドを取り出し、`<out_dir>` を試しに作った回答1件のフォルダに置き換えて実行した。反映の記録がある場合とない場合の2通り
- 出力: 反映済みなら終了コード 0 で出力なし。未反映なら終了コード 1 で「未反映の回答 1 件」と一覧

## 3. 置き場所のないコマンドが残らない
- 結果: 満たした
- 確かめ方: artifact-grill.md を `grep` で検索し、件数を数えた
- 出力: `python3 scripts/` は0件。`eventstorming_build.py` は4件で、4件とも正しいパスに続く

## 4. HTML の案内が実在する場所を指す
- 結果: 満たした
- 確かめ方: chat-output-format.md の HTML のパスを `grep` で検索し、上の DML を `--artifact` なしでビルドした
- 出力: パスは70行目と350行目の2件で、どちらも `dist/eventstorming/`。`dist/eventstorming/eventstorming-20261213-1000.html` ができた

## 5. ほかの行は変わらない
- 結果: 満たした
- 確かめ方: `git diff --stat` と、語の単位の `git diff -U0 --word-diff` を見た
- 出力: 2ファイル、6行の追加と6行の削除。変わったのは表の6行のパスだけ

## 既存のテスト
- `python3 -m pytest` で `scripts/tests` を実行し、240件通過、1件スキップ。
- `test_dml_to_quint*` の5ファイルは実行していない。文書だけの変更で、モデル検査には関わらないため。
