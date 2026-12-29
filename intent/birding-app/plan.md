# Plan: 野鳥観察アプリのモデリングを途中まで試す

## 決めたことと理由

- 質問は、報告のコミットで1問ずつ送る。理由: クラウドでは SendMessage が使えず、利用者は一覧か声で答えるため。
- 事実を聞く質問には「おすすめ」を付けない。理由: 作業役の推測に答えを寄せないため。
- DML は最初の質問の前に作り、聞いていないことを `questions[]` に open で入れておく。理由: 途中で「ここまで」となっても、未確認のことが残る。
- `session.domain` には利用者の言葉をそのまま入れ、`goal` は答えを聞くまで空にする。理由: 推測を事実として書かないため。
- Artifact には、質問パネルの付かない通常版の HTML を載せる。理由: spec でパネルに質問を出さないと決めているため。
- 仮のまとまりを1つ（野鳥観察）だけ置く。理由: 流れ図を出すのに要るが、分け方はまだ聞いていないため。

## 変更するファイル

- `docs/eventstorming/eventstorming-20261229-1922.dml.yaml`（新規。dmlctl だけで書く）
- `intent/birding-app/plan.md`、`intent/birding-app/evidence.md`

## 作業の順番

- [x] DML を作り、聞いていないことを `questions[]` に入れる
- [x] フェーズ1: 助けたい場面、使う人、目的を1問ずつ聞いて書く
- [x] フェーズ2: うまくいく流れを1本、別の流れを2〜3本聞いて書き、HTML を公開する
- [ ] フェーズ3: 出来事の候補を並べて確かめてもらい、節目を2〜4個選んでもらう
- [ ] 暫定の流れ図を含む HTML を公開し直し、URL を送る
- [ ] 完成条件を1つずつ確かめ、evidence.md を書く

## リスク

- 質問が続いて負担になる。「ここまで」と届いたら、残りを未確認として閉じる。その場合、完成条件の1つ目は「満たしていない」と正直に書く。
- 作業役が並べた候補が事実に見える。確かめてもらうまで `[?]` を付け、`questions[]` にも残す。

## 確かめ方

- `python3 .claude/skills/eventstorming-facilitator/scripts/validate_dml.py <DML>` がエラーなしで終わる。
- `dmlctl view` で `session.phase`、`narratives[]`、`scenarios[]`、`pivotal`、`questions[]` を見る。
- 公開した HTML を開き、暫定の流れ図が出ていることを見る。
- `git diff --stat origin/main...HEAD` で、変わったファイルが上の一覧だけであることを見る。
- `dmlctl check --all` の結果は、報告だけする。
