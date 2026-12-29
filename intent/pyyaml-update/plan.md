# Plan: PyYAML を 6.0.5 以上にする

## 決めたことと理由

- 共通環境には `pyyaml==6.0.5` と版を固定して入れる。理由: 承認前に試した版と同じものを入れるため。
- 前後の比較は一時フォルダのスクリプトで行い、リポジトリには残さない。理由: 今回だけの確認で、spec の変更範囲は README だけのため。
- HTML は作業ツリーの `dist/`（gitignore 済み）に出す。理由: 承認前の比較ではリポジトリの外に出したため、HTML は作られたものの、出力先の表示でエラーになり終了コードが 1 だった。
- 最新の main を取り込み、`requirements.txt` も直す（spec に追加、利用者の了承済み）。理由: 古い main から始めたため README が衝突し、導入手順も `requirements.txt` に移っていたため。
- rebase ではなく `origin/main` をマージする。理由: PR #34 を作ったあとなので、履歴を書き換えないため。
- README は最新の main の構成を採り、Python の版だけを直す。理由: 版の指定が `requirements.txt` にあり、README にも書くと二重になるため。
- `requirements.txt` の上限 `<7` は残す。理由: 予期しない大きな更新を防ぐもので、変える理由がないため。
- フックが版を見ないことは直さず報告する。理由: 了承された範囲を超えるため。

## 変更するファイル

- `README.md`: 「セットアップ」の 1 行。
- `.claude/skills/eventstorming-facilitator/requirements.txt`: PyYAML の下限と、その理由のコメント。
- リポジトリの外: 共通環境（pyenv 3.12.7）の PyYAML。

## 作業の順番

1. README を直してコミットする。
2. 更新前の `pip freeze`、`pip check`、比較用の結果、DML のハッシュ値を記録する。
3. PyYAML に依存するパッケージの版の条件を、もう一度確かめる。合わなければ更新せずに報告する。
4. 共通環境を更新する: `python3 -m pip install --no-deps --only-binary :all: "pyyaml==6.0.5"`
5. 更新後の結果を記録し、2 と比べる。既存のテストも実行する。
6. 差があれば 6.0.3 に戻して報告する。

ここまでは PR の作成前に終えた。続きは次のとおり。

7. `origin/main` をマージし、README の衝突を解消する。
8. `requirements.txt` の下限を直す。
9. 最新の main の DML とテストで、6.0.3 と 6.0.5 を比べる。共通環境は 6.0.5 のまま変えず、6.0.3 は一時フォルダから読み込む。

## リスク

- 更新中の数秒間、並行して動く作業が PyYAML を読み込めないことがある。その場合は再実行で直る。
- ほかのプロジェクトで問題が出たときは、次のコマンドで元に戻す: `python3 -m pip install --no-deps --only-binary :all: "pyyaml==6.0.3"`

## 確かめ方

- `python3` が読み込む版が 6.0.5 で、`pip freeze` の差が PyYAML の 1 行だけ。
- `pip check` の出力が前後で同じ。
- DML 4 件、サンプルの DML、DimML 1 件の検証、全 view、全 check、HTML に差がない。
- PR の作成前: 単体テスト 34 件とスモークテスト 31 件が通る。
- 最新の main の取り込み後: DML 11 件とサンプルの DML で同じ比較をし、全テストを 6.0.3 と 6.0.5 の両方で実行して結果が同じことを見る。
- `requirements.txt` を `pip install --dry-run -r` で実行する。6.0.3 だけがある状態で、6.0.5 が選ばれることも確かめる。
- フックの判定を、6.0.3 を読み込む状態で実行し、更新が必要と判断するかを見る。
- `test_timeout_with_grandchild_holding_the_pipe` は、macOS に `setsid` がないため以前から失敗する。このテストを呼び出すスモークテストも 1 件失敗する。別の作業で直すので触らない。
- DML のハッシュ値と、メインの作業ツリーの `git status` が前後で同じ。
