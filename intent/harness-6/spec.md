# Spec: 実行コマンドと HTML のパスを直す

## 要件

1. artifact-grill.md のスクリプトの実行コマンドを、ルートから動く形にそろえる。
2. chat-output-format.md の HTML のパスの案内を、実際の出力先にそろえる。
3. 文書のほかの内容と、スクリプトの動作は変えない。

## 設計

ほかの文書（quality-check.md、RENDER_SPEC.md など）と同じ、`python3 .claude/skills/eventstorming-facilitator/scripts/<名前>.py` の形にする。
下の `<S>` は `.claude/skills/eventstorming-facilitator/scripts` の略で、文書には略さずに書く。行番号は `2fae90e` のもの。

| 場所 | いま | 直したあと | 提案 |
| --- | --- | --- | --- |
| artifact-grill.md:11 | `eventstorming_build.py <dml> --artifact` | `python3 <S>/eventstorming_build.py <dml> --artifact` | あり |
| artifact-grill.md:40 | 11行目と同じ | 11行目と同じ | なし |
| artifact-grill.md:50 | `python3 scripts/eventstorming_build.py …` | `python3 <S>/eventstorming_build.py …` | あり |
| artifact-grill.md:118 | `python3 scripts/grill_pending.py <out_dir>` | `python3 <S>/grill_pending.py <out_dir>` | あり |
| artifact-grill.md:123 | 11行目と同じ | 11行目と同じ | なし |
| chat-output-format.md:350 | `docs/eventstorming/...` | `dist/eventstorming/...` | あり |

次のものは変えない。

- artifact-grill.md:126 の `grill_pending.py`。「1 の」とあり、118行目のコマンドを指す名前のため。
- artifact-grill.md の `dmlctl …`。SKILL.md と共通の略した呼び方で、提案にも入っていないため。
- `grill_pending.py` の冒頭の説明にある `python3 scripts/grill_pending.py <dir>`。提案の対象の2ファイルではないため。

## 完成条件

- **ビルドの記載がルートで動く**: artifact-grill.md の11、40、50、123行目のコマンドの `<dml>` などを実在の DML に置き換えてルートで実行すると、終了コード 0 で `dist/eventstorming/<session>-artifact.html` ができる
- **未反映の確認がルートで動く**: 118行目のコマンドをルートで実行すると、未反映の回答がなければ終了コード 0、あれば 1 で一覧が出る
- **置き場所のないコマンドが残らない**: artifact-grill.md に `python3 scripts/` が0件で、`eventstorming_build.py` はすべて `python3 .claude/skills/eventstorming-facilitator/scripts/` に続く
- **HTML の案内が実在する場所を指す**: chat-output-format.md の HTML のパスがすべて `dist/eventstorming/` で始まり、DML をビルドすると、その場所に `<session>.html` がある
- **ほかの行は変わらない**: 2つの文書の diff が、上の表の6行だけである

## 懸念点

- `dist/` は git の管理外なので、HTML はビルドしたあとにだけ存在する。確かめるときは、ビルドしてから見る。
- 文書のコマンドを自動で確かめるテストは、いまはない。6行の修正なので新しく作らず、実行した結果を evidence.md に残す。

## 任意の確認
- plan: しない
- diff: しない
- PR の前: しない
- 理由: 文書6行だけの修正で、すぐ戻せるため
