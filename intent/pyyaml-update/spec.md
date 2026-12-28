# Spec: PyYAML を 6.0.5 以上にする

## 要件

1. 共通環境（pyenv 3.12.7）の PyYAML を 6.0.3 から 6.0.5 に更新する。ほかのパッケージの版は変えない。
2. README の導入手順で、PyYAML を 6.0.5 以上に指定する。
3. README の「Python 3」を「Python 3.10 以上」にする。PyYAML 6.0.5 は Python 3.10 以上でしか導入できないため。
4. 既存の DML と DimML の扱いは、更新の前後で同じ結果になる。

### PR 作成後に追加した要件

この作業は 129 コミット古い main（ebda62e）から始めたため、最新の main（77c4a95）と README が衝突した。最新の main では導入手順が `requirements.txt` に移っていて、README だけを直しても古い版の導入を防げない。そのため、利用者の了承を得て次の 2 つを加える。

5. 最新の main を取り込み、README の衝突を解消する。
6. `.claude/skills/eventstorming-facilitator/requirements.txt` の PyYAML の指定を 6.0.5 以上にする。

## 設計

### README

最新の main の構成を残し、「セットアップ」の 1 か所だけを変える。版の指定は `requirements.txt` にあるため、README には書かない。

```diff
-2. Python 3 と依存ライブラリを入れる:
+2. Python 3.10 以上と依存ライブラリを入れる:
```

最初の設計では、README の `pip install` に `"pyyaml>=6.0.5"` と書いていた。この行は最新の main で `pip install -r` に置き換わったため、取りやめる。

### requirements.txt

下限だけを上げる。上限の `<7` は、予期しない大きな更新を防ぐためのもので、変える理由がないので残す。

```diff
+# pyyaml の下限は CVE-2026-142207 の修正版（Python 3.10 以上が必要）
-pyyaml>=6.0,<7
+pyyaml>=6.0.5,<7
```

### ほかの場所はそろえない

| 場所 | 内容 | 変えない理由 |
| --- | --- | --- |
| `dmlctl.py:121` | エラーメッセージの `pip install pyyaml` | PyYAML が入っていないときにだけ出る。その状態で実行すると、使える最新版が入る |
| `references/artifact-grill.md:9` | `pip install -r` の案内 | `requirements.txt` を参照しているので、そのまま新しい指定が効く |
| `CLAUDE.md:28`、`RENDER_SPEC.md`、テストのコメント | 必要なライブラリの名前だけ | 導入手順ではない |
| `docs/skill-improvements/` | 過去の作業の記録 | 記録なので書き換えない |

### 共通環境の更新

更新: `python3 -m pip install --no-deps --only-binary :all: "pyyaml==6.0.5"`

元に戻す: `python3 -m pip install --no-deps --only-binary :all: "pyyaml==6.0.3"`

`--no-deps` で、ほかのパッケージに触らないようにする。版は、試し済みの 6.0.5 に固定する（2026-12-29 時点の最新版）。

```mermaid
flowchart TD
  A[更新前を記録] --> B{版の条件は合う?}
  B -- いいえ --> X[更新せず報告]
  B -- はい --> C[6.0.5 に更新]
  C --> D{前後で同じ結果?}
  D -- はい --> E[完了を報告]
  D -- いいえ --> F[6.0.3 に戻す]
  F --> X
```

### 承認前に調べた結果

共通環境は変えず、6.0.5 を一時フォルダに取り出して試した。

- 導入済みのパッケージの条件は、すべて 6.0.5 で満たされる。最も厳しいものは it2 の `>=6.0.3` と mistralai の `>=6.0.2,<7.0.0`。
- DML 4 件とサンプルの DML、DimML 1 件で、検証、全 view、全 check、HTML のビルドの結果を比べた。6.0.3 と 6.0.5 で差はなかった。
- 既存のテストは、どちらの版でもすべて通った（単体 34 件、スモーク 31 件）。
- コロン区切り 40,000 個の数値は、6.0.3 では読むのに 0.71 秒かかった。6.0.5 では 0.03 秒でエラーになった。
- `pip check` は更新前から 6 件の不一致を出す（httpx、sentence-transformers、anyio、starlette）。PyYAML に関するものはない。

## 完成条件

- `python3 -c "import yaml; print(yaml.__version__)"` が 6.0.5 以上を出す。
- `pip freeze` の前後の差が PyYAML の 1 行だけ。
- `pip check` の出力が前後で同じ。
- 上の比較を共通環境の更新の前後でやり直し、差がない。
- 既存のテストが通る。最新の main で以前から失敗する `test_timeout_with_grandchild_holding_the_pipe` は除く。別の作業で直す。
- DML ファイルのハッシュ値と、メインの作業ツリーの `git status` が前後で同じ。
- README の手順で使う `requirements.txt` が、6.0.5 以上を指定している。
- 最新の main と衝突しない。
- 最新の main の DML とテストで、6.0.3 と 6.0.5 の結果に差がない。DimML は最新の main で削除された（#24）ので対象にしない。

## 懸念点

- SessionStart フック（`.claude/hooks/session-start.sh`）は、3 つのライブラリがあるかどうかだけを見て、版は見ない。古い PyYAML が入った環境では何もしないので、6.0.5 には更新されない。今回は直さず報告する。
- Python 3.9 以下では `requirements.txt` の導入が失敗する。フックは失敗してもセッションを止めず、手動での導入を案内する。
- 1,000 個を超えるコロン区切りの数値は、6.0.5 では読めずにエラーになる。今の DML と DimML に該当するものはない。
- 共通環境を使うほかのプロジェクトの動作は確かめない。確かめるのは版の条件と `pip check` まで。
- 起動中のプログラムは、再起動するまで古い版を使い続ける。
- この Mac にはほかの Python もあり、どれも今回は変えない。miniforge の 3.10 は PyYAML 6.0.2、Xcode の 3.9 は 6.0.3 で、どちらも脆弱性に該当する。Xcode の 3.9 には 6.0.5 を導入できない。
