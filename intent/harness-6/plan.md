# Plan: 実行コマンドと HTML のパスを直す

## 決めたことと理由
- artifact-grill.md の40行目と123行目も直す。理由: 同じ書き方で同じ失敗が起き、spec.md で承認されたため。
- 文書のコマンドを確かめる自動テストは作らず、実行した結果を evidence.md に残す。理由: 6行の修正で、spec.md で承認されたため。

## 変更するファイル
- `.claude/skills/eventstorming-facilitator/references/artifact-grill.md`: 11、40、50、118、123行目
- `.claude/skills/eventstorming-facilitator/references/chat-output-format.md`: 350行目

## 作業の順番
- [x] artifact-grill.md の5行を直す
- [x] chat-output-format.md の1行を直す
- [x] 文書から取り出したコマンドをルートで実行し、既存のテストも実行する
- [x] evidence.md を書く

## リスク
- 長い行の一部だけを直すので、ほかの文まで変えるおそれがある。diff を語の単位で見て防ぐ。

## 確かめ方
- 直した文書からコマンドを取り出し、`<dml>` などを実在のものに置き換えて、ルートで実行する。
- `python3 scripts/` と、置き場所のない `eventstorming_build.py` を検索し、0件であることを見る。
- 既存のテスト（quint が要るものを除く）を実行する。
