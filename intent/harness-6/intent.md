# Intent: 実行コマンドと HTML のパスを直す

## 問題

eventstorming-facilitator の文書に、書いてあるとおりにすると失敗する案内がある（行番号は `2fae90e` のもの）。

- `references/artifact-grill.md` のコマンドは、リポジトリのルートから実行すると失敗する。50行目と118行目は `scripts/...` というパスで、ルートにそのファイルはない（実行すると `No such file or directory`、終了コード 2）。11行目は、ファイル名だけで置き場所がない。
- `references/chat-output-format.md` の350行目は、HTML の案内を `docs/eventstorming/...` と書くよう求めている。実際の出力先は `dist/eventstorming/` で、同じ文書の70行目の例とも違う。

`/doctor prompt-audit` が、確度「高」で指摘した。

調べたところ、提案にない同じ書き方が、artifact-grill.md の40行目と123行目にもあった。

## 期待する成果

- artifact-grill.md のコマンドが、書いてあるとおりルートから動く。
- 利用者に案内する HTML のパスが、実際にあるファイルを指す。

## 影響を受ける利用者とシステム

- スキルを読む AI。失敗してからパスを探し直す手間がなくなる。
- eventstorming-facilitator を使う人。案内されたリンクから HTML を開ける。
- 影響なし: スクリプト、DML、HTML の見た目。

## 価値の確かめ方

- だれが、どう使えば、作った価値があったと言えるか: AI が、書いてあるコマンドをルートでそのまま実行して、1回で成功する
- 確かめる時期: なし

## 制約

- 変えるのは `artifact-grill.md` と `chat-output-format.md` の2つだけ。
- リポジトリの外は、検索も読み取りもしない。

## 未解決の質問

1. artifact-grill.md の40行目と123行目も、あわせて直してよいか。すすめは「直す」。123行目は回答が届くたびに実行する手順なので、残すと同じ失敗が続く。spec.md は、直す前提で書いた。
