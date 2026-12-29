# Intent: PyYAML を 6.0.5 以上にする

## 問題

- この Mac の共通の Python 環境（pyenv 3.12.7）の PyYAML は 6.0.3 で、CVE-2026-142207 に該当する。コロン区切りの長い数値を読ませると、桁数の 2 乗で処理時間が伸びる。
- リポジトリのスクリプトは DML と DimML を `yaml.safe_load` で読むため、この処理を通る。
- 6.0.3 には、入れ子のマージキー（`<<`）で処理時間が急増する問題もある。6.0.4 で修正され、その修正で入った不具合が 6.0.5 で直った。
- README の `pip install pyyaml jsonschema ruamel.yaml` には版の指定がない。すでに古い版が入っている環境では、この手順を実行しても古い版のまま残る。

出典:

- https://github.com/advisories/GHSA-q489-h3j7-j39m （「6.0.4 まで」が該当。修正版の欄は未記入）
- https://github.com/yaml/pyyaml/releases/tag/6.0.5 （この CVE への対応を記載）
- https://github.com/yaml/pyyaml/releases/tag/6.0.4

## 期待する成果

- 共通環境の `python3` が読み込む PyYAML が 6.0.5 以上になる。
- README のとおりに導入した人の環境も 6.0.5 以上になる。
- 既存の DML と DimML の検証、表示、HTML のビルドの結果は変わらない。

## 影響を受ける利用者とシステム

- この Mac の利用者。共通環境を使うほかのプロジェクトも、同じ PyYAML を読み込む。
- 共通環境で PyYAML を必須としているパッケージ: chromadb、huggingface-hub、it2、kubernetes、mistralai、pydantic-evals、transformers。
- README を見て導入する人。

## 制約

- 更新してよいのは PyYAML だけ。Python 本体、ほかのライブラリ、Mermaid は変えない。
- 6.0.5 と合わないパッケージがあれば、更新せずに報告する。
- 元の版に戻すコマンドを記録に残す。
- `docs/eventstorming/*.dml.yaml` を直接読み書きしない。既存の DML と DimML の中身を変えない。
- メインの作業ツリーにある未コミットの変更に触らない。
- スキルの文書への変更は最小限にする。
- 共通環境の更新は、この文書と spec.md の承認のあとに行う。

## 未解決の質問

なし。
