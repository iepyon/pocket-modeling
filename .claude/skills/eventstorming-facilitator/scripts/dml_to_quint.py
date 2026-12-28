#!/usr/bin/env python3
"""DML → Quint（モデル検査用の状態遷移系）変換。スパイク版。

集約・集約間連携（POLICY 連鎖）を非同期メッセージの状態遷移系に落とし、
`invariants[]`（safety / liveness）を Quint の性質として書き出す。

使い方:
    python3 scripts/dml_to_quint.py <file.dml.yaml> [--out <file.qnt>] [--duplicates]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --check [--timeout S] [--reach-timeout S] [--no-reach]
                                                           [--first] [--no-slice] [--no-fuse | --fuse-human]
                                                           [--json <file>]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --run [--backend auto|rust|typescript] [--max-steps N] [--max-samples N]
    python3 scripts/dml_to_quint.py <file.dml.yaml> --verify [--verify-steps N]

--check  （標準）`quint verify --backend=tlc`（TLC・明示状態の幅優先探索）で、safety（`step` 上）と
        liveness（`stepLive` 上の静止検査。--instant-first なら `stepInstant` 上）を網羅的に検査し、続けて止まらない自動処理（輪）が無いかと、
        invariants[] に出てくる各状態に到達できるかを確かめる（到達できない条件を含む不変条件は空振り）。
        反例が出たら、破れた不変条件を除いて残りを検査し直し、**不変条件ごとの合否一覧**を最後に出す
        （--first で最初の反例で止める）。
        状態が多くて --timeout 秒で終わらないときは打ち切り、TLC が探索し終えた深さを
        「N 手までのすべての経路で違反なし」として報告し、状態を膨らませている要因と減らす手がかりを出す。
        反例は手順と状態の変化に要約し、拒否の手には満たされなかった前提（どの集約がどの状態でなかったか）を添える。
        不変条件ごとに、影響しうる部分だけを残した写しで検査する（下の「不変条件ごとの切り出し」。--no-slice で切る）。
        結果の要約を <出力先>/<session>.check.json（既定 dist/verify/、--json で変更）に書く:
          {"checked_at", "overall": verified|bounded|counterexample|incomplete|error, "summary",
           "invariants": [{"name", "kind": safety|liveness, "result": ok|violated|bounded|unreached|unchecked, "detail",
                           "slice": {"text", "aggregates", "dropped_aggregates", "scenarios", "policies", "counts"}}],
           "slicing": true|false, "human_delivery": fused|fused-assumed|separate, "assumptions": [...]（前提つきのときだけ）}
--run   は `quint run`（ランダムシミュレーション）。網羅しないので「違反なし」は保証ではない。
        --backend=auto（既定）は Rust 評価器を使い、取得できないとき（GitHub に届かない環境）は
        TypeScript 評価器に切り替える。
--verify は `quint verify`（Apalache による有界モデル検査）。--verify-steps 手まで網羅するが、
        手数を上げると急に遅くなる（60 アクション規模で 9 ステップ約 2 分）。

報告の文言は次の 4 つを書き分ける（混同しない）:
    網羅して違反なし            … TLC が全状態を探索し終えた（この変換モデルの範囲での保証）
    N 手まで網羅して違反なし    … TLC を打ち切った。それより深い経路は未確認
    反例あり                    … 違反する経路が実在する（ただし変換の過大近似による偽反例はありうる）
    ランダム検査で違反なし      … --run。保証ではない

終了コード: 0 = 違反なし（網羅）/ 1 = 反例あり / 2 = 実行の失敗（条件の集約が無い・Quint が通らない）/
3 = 違反は見つからないが確かめきれていない（--check の打ち切り・到達確認の未確認・空振り・止まらない自動処理）。
1 と 3 が重なれば 1。

壊れていそうなモデルは、検査を続けつつ `⚠ 変換:` で知らせる（結果の読み違いを防ぐ）:
    遷移の from / to が states に無い・from / to が無い          … その遷移は起きない
    遷移の via を出す scenario / policy が無い（綴り違い）        … その遷移は起きない
    scenario / policy の agg が aggregates[] に無い               … どの集約の状態も動かさない
    scenario / policy に agg が無い                               … 同じ CMD の遷移の持ち主（1 つに決まれば）で補う
    POLICY が送る CMD が scenarios[] にも遷移にも無く、evt も無い … 何も起こさない（CMD の綴り違い）
    safety が同じ集約に重ならない状態を同時に求める               … 決して破れない
    POLICY の起点の EVT を誰も出さない                            … 発火しない
    requires / invariants の状態名が states に無い                … その条件は成り立たない
    同名の集約・同名の POLICY、検査の条件に出る集約に生成（from: NONE）も initial も無い
    POLICY と同じ CMD の、人でない actor のシナリオ               … POLICY の配送でだけ起きる扱い（下の「誰が起こすか」）
    分岐の前提（brs[].requires）がすべての場合を覆わない           … どれも満たさないときは拒否
    requires が他の集約の「途中状態」を除いている                 … 1 インスタンス抽象のため強すぎる前提かもしれない
    instances が 2 以上の集約がある                               … 状態数が急増する（打ち切りの診断にも件数の寄与を出す）
    safety が多重の集約の条件を instances より多く並べている       … 決して破れない
集約を持たない CMD（通知など）と、遷移を持たない CMD（属性変更）は正当な書き方なので警告しない。後者が
実は遷移の書き漏れだったときは、届かなくなった状態を到達確認が「空振り」として知らせる。

## 変換モデル（過大近似・各集約 1 インスタンス。aggregates[].instances で複数件にできる。下の「多重の集約」）

- 状態: 集約ごとに変数 `st_<Agg>`。初期値は aggregates[].initial があればそれ（範囲外で生まれる集約）、
  なければ `NONE` から出る遷移があれば `NONE`、どちらも無ければ states[0]（検査の条件に出る集約なら警告）
- 遷移: transitions[].from は文字列か配列（配列は「どの状態からでも同じ CMD で移る」で、要素ごとの遷移に展開）
- 履歴: `emitted`（発生済み EVT。ただし `next` / `brs[].next` の発行条件に使う EVT だけを覚える。
  ほかの EVT は誰も読まないので、覚えると状態数が増えるだけ）, `inbox`（配送待ちのメッセージ）,
  `pend`（起点の EVT が起きてまだ発火していない POLICY・タイマーの札）, `autoRan`（liveness 用。下記）
- メッセージ: (集約, CMD) ごと。ただし同じ CMD を複数の出し手（人の操作のシナリオ・POLICY）が出していて
  requires が違うときは、出し手の前提ごとに別のメッセージ（`Agg.Cmd`, `Agg.Cmd#2`, …）に分け、
  それぞれの前提で配送する（反例の手順にも、どの出し手のメッセージかが出る）。EVT と遷移先は CMD のもの
  （出し手によらない）
- 配送: メッセージが現在状態から遷移できれば遷移（`to` が複数なら非決定）して EVT を発行、
  できなければ拒否（状態不変・EVT なし）。遷移を持たない CMD（属性変更など）は状態不変で EVT を発行
- POLICY: トリガー EVT が起きるたびに `pend` に入り、いずれ発火して cmd のメッセージを inbox に追加
  （非同期・遅延は任意）。同じ集約が 2 周目に入って同じ EVT がまた起きれば、2 周目にも発火する
  （差し戻し → 再上程のようなループで、2 周目の自動処理が消えない）。発火前に同じ EVT が重ねて起きても
  発火は 1 回にまとまる（集合のため）。`trgs`（mode: all）の POLICY は EVT ごとの札（`名前@EVT`）を
  pend に入れ、札がすべて揃うと発火して札を取り除く（前回の発火より後に全 EVT がまた起きれば再発火）。
  cmd が無く evt だけを持つ POLICY は、発火で evt を発行する
- タイマー（policies[].timer）: 時間は抽象化する。trg / trgs の後に札を積み（保留タイマー）、
  cancel_on のどれかの EVT が先に起きたら札を取り除く（取り消し。取り消しより後には満了しない）。
  満了（発火）は「起点の後」かつ「そのメッセージが受け付けられる（集約の状態が遷移元にあり、POLICY の
  requires を満たす）とき」にだけ起きる。受け付けられない間は保留のまま待つ（早すぎて拒否されて消える
  ことはない。after の時間は前提が整うまでには経つ、と見なす）。満了と配送のあいだに状態が変われば拒否
  されうる（本当の競合）。repeat: true は満了のあと札 `名前~again` を残し、配送で状態が変わりうるあいだ
  何度でも満了する（requires を満たさなくなるか cancel_on で止まる）。after の長さ・タイマー同士の
  順序は表さない（「30 日後」と「3 年後」のどちらが先かは非決定）。満了は人の操作と順不同（liveness でも
  優先しない）なので、「期限より前に人が取り消す・受け取る」経路も探索する
- 誰が起こすか（シナリオの actor）:
  * 人（既定）: 環境の一手。narrative の entry、`next` / `brs[].next` の先行 EVT 発生後、またはどの POLICY も
    発行しない自発的な操作（外部起因）のとき、いつでも出せる。liveness では「人が動かなければ止まる」
  * 人でない（actor が System / Scheduler / Timer / Clock / Batch / Cron / Robot / Agent / Bot、または
    これらで終わる名前。構造チェック next_bypasses_policy と同じ判定 dml_filters.checks._is_automated_actor）:
    - POLICY と同じ CMD なら、環境の一手にしない（POLICY の配送でだけ起きる）。そのシナリオの requires は
      その POLICY の配送の前提に加え、evt / brs は CMD の結果として使う（POLICY のガードの置き場所）。
      自然文の policies[].rules / scenarios[].rules は読まない
    - それ以外（時刻駆動の定時バッチなど）は、safety では人の操作と同じく発行条件のあといつでも起きうる。
      liveness（stepLive）では「必ずいずれ起きる」扱いにする: システム側の遷移として扱い、受け付けられる
      とき（状態が遷移元にあり requires を満たす）に、人の操作のあいだに各シナリオ 1 回まで起きる
      （`autoRan` で数える。人の操作で数え直す）。受け付けられるようになったら、配送まで含めて人の次の操作より
      先に起きる。
      「定時バッチが走らない経路」は liveness の反例にならない
  * 外部の BC（contexts[].external: true の ctx のシナリオ）: 自社で変えられない相手なので、actor に
    よらず非決定（いつ応答するか・応答するかどうか分からない）の環境の一手。liveness で必ず起きる扱いに
    しない（外部の応答を待つ性質は、when を外部の応答の後から始めて書く）。ただし POLICY と同じ CMD で
    actor が人でなければ、上と同じく POLICY の配送でだけ起きる。外部の集約の遷移は書かれたとおりに使う
- EVT と遷移先の対応（scenario に brs があるとき）:
  1. brs[].to があれば、それで対応づける（確実）。to の無い分岐は「状態不変で EVT だけ発生」
  2. なければ、遷移先（transitions[].to の出現順・重複なし）と brs を出現順に 1 対 1 で対応づける。
     余る brs は「状態不変で EVT だけ発生」（例: 最少催行人数に届かず確定しない）。
     遷移先が 2 つ以上なら推測なので警告する
  3. brs が遷移先より少ないときは、どの遷移先でもどの分岐 EVT も起きうる扱い（過大近似・警告）
  brs[].requires は分岐の選択条件: 前提を満たす分岐だけが選ばれる。どの分岐も選べなければ拒否
- requires: scenarios / policies の `requires`（他集約の状態への実行前提）は配送の条件になる。
  満たされないときのメッセージは拒否される（状態不変・EVT なし）。自然文の `errs` / `rules` は読めない
- liveness の検査（quiescence 検査）: Apalache は fairness 演算子に未対応で temporal 検査も
  この規模では終わらないため、別の遷移 `stepLive` の上で「システム側の遷移が尽きた（静止）状態で
  when が成り立つなら eventually も成り立つ」を safety として検査する（`quiet_<Name>` / `allQuiescent`）。
  静止 = 配送・POLICY 発火・タイマー満了・人でない actor の自発操作のどれも起こせない状態（`sysEnabled` が偽）。
  人がそこで手を止めればシステムはそれ以上進まないので、結果が出ていなければ本当の行き詰まりとして反例になる。
  静止の判定にはタイマーも入る（保留のタイマーが満了できるあいだは静止でない = いずれ満了する）。
  `stepLive` の順序（既定）: 人でない actor の自発操作（出してから配送されるまで）が可能ならそれを先に行い、なければ
  配送・POLICY 発火・タイマー満了・人の操作のどれでも（順不同）、どれもできなければ停止（stutter）。
  つまり「メッセージは次の人の操作より前に配送される」「タイマーは人の操作より先に満了する」とは仮定しない。
  非同期の配送中に人の操作が割り込む競合（例: 取り置きの直後・棚に置く前の取り消し、繰り上げの配送中の
  休診で枠を閉じる）や、期限内の取り消しも liveness の反例になる。停止を stutter にしているのは、
  デッドロックで性質が満たされないケースを違反として検出するため。
  この順序で探索した静止状態は、どれも実際に起こりうる順序でたどり着ける（人が手を止めればシステムは
  静止へ進む）ので、静止状態の集合を削らずに検査できる。代わりに状態数は safety（`step`）並みに増える。
  人でない actor の自発操作（定時バッチ）だけは「受け付けられるようになったら、配送まで含めて人の次の操作・
  ほかの配送より先に起きる」と仮定する（S3-#10: 月を開く定時バッチの配送が注文 1 件の処理の後ろに回る経路を
  反例にしない）。同じメッセージを人・POLICY も出すときは、その配送も先に行う（その分の競合は見ない）。
  `--instant-first`（`stepInstant`）: 即時の配送・POLICY 発火も人の操作より先に済ませる旧来の順序
  （タイマーの満了は人の操作と順不同のまま）。状態は大幅に減るが、配送中に人の操作が割り込む競合は
  見ない。liveness が打ち切りになるときの補助。check.json の `liveness_order` に
  `interleaved`（既定）/ `instant-first` を残す
  止まらない自動処理: POLICY が輪になって配送・発火だけで同じ状態を回り続けられると、その経路は
  静止しないので静止検査は何も確かめない（輪の先にある liveness 違反が隠れる）。そこで写しのモジュール
  `DmlLoop` に「最後の利用者操作のあと、システム側の遷移だけで通ってきた状態」の集合 `trail` を持たせ、
  `stepLoop` 上で「いまの状態が trail に無い」（`noSysLoop`）を検査する。破れたら輪がある。
  `stepLoop` はシステム側の遷移（タイマーを含む）を人の操作より先に行う優先スケジューラのまま
  （輪はシステム側の遷移だけで回る。配送中に人が割り込む順序でしか入れない輪は見ない）
  `--duplicates` ではメッセージが inbox に残り続け、配送がいつまでも可能なので静止状態が無い。
  静止検査は必ず通ってしまうため、liveness は検査せず「未検査」と報告する
- 制約: 既定（instances 未指定 = 1）では各集約 1 インスタンスなので、「申込 N 件のうち 1 件」のような
  多重度は表せない。requires は「その 1 件が」の意味になるので、業務では「この枠の繰り上げ中なら」のように
  特定の 1 件に限る前提を書くと、検査では「どれか 1 件が処理中なら」と同じ強い前提として効く（検査を通す
  ための作り物が真実源に入る）。変換は「requires が他の集約の途中状態（自動処理だけが出入りする状態）を
  除いている」ときに ⚠ で知らせる。代わりの書き方: requires を足さずに、取り合いを見たい集約に
  instances: 2 を書いて検査する（下）。または反例を既知の競合として questions[] に残す

## 不変条件ごとの切り出し（cone of influence。--check の既定。--no-slice で切る）

不変条件ごとに、その条件が読む集約の状態から「影響しうるもの」を閉包でたどり、残りを外した写し
（`<出力先>/<session>.slice<k>.qnt`）で TLC にかける。同じ範囲になった不変条件は 1 回の TLC にまとめる。
範囲は「切り出し: 集約 3/5・シナリオ 9/15・POLICY 6/14（うちタイマー 2/7）」と出し、check.json の
invariants[].slice に残す。全体が関係するときは元の .qnt をそのまま使う。
- 閉包は生成したアクションの上でとる（DML の上で推測しない）。原子 = 集約の状態変数（件ごと）・配送待ちの
  メッセージ・発火待ちの札・覚える EVT・autoRan の札。関係する原子を書くアクションは関係し、そのガードが
  読む原子も関係する。したがって requires / brs[].requires / every / none の集約、next の発行条件の EVT を
  出す配送、POLICY の起点の EVT（trg / trgs）を出す配送、タイマーを取り消す cancel_on の EVT を出す配送、
  メッセージを送る POLICY・人の操作、拒否（メッセージを取り除く）がすべて入る。代入は定数だけなので、
  ガード以外から値が流れ込むことはない。人でない actor の吸収されたシナリオは POLICY のメッセージの前提として入る
- 外すと、残したアクションの代入からも外した原子（誰も読まない EVT・外した POLICY の札）を除く。
  状態変数の宣言・性質の val は全部残す（外した集約は初期値のまま）。アクション名は切り出す前と同じで、
  反例には残したアクションだけが出る
- safety・到達確認（step）: step は優先順位の無い選択なので、関係する原子の上の振る舞いは切り出す前と同じ
  （標準的な cone of influence。判定は変わらない）
- liveness（stepLive / stepInstant）: 優先スケジューラと静止の判定はシステム側のアクションすべてに依る。
  外した部分は関係する原子を変えず、関係するアクションを有効・無効にもしないので、外した部分が有限回で
  尽きるなら、同じ関係する手順をたどれ、静止状態で見る関係する原子の値も同じ（外した人でない actor の
  自発操作・即時の配送が優先されても、先に済ませれば同じ）。そこで「外すシステム側のアクションだけで
  回り続けうる輪」（引き金のメッセージ・札を戻し合う関係の輪。静的な過大見積もり、repeat のタイマーは
  輪と見なす）があれば、その輪と輪に影響する部分も残す（cyclic_actions）。人でない actor の自発操作が
  関係するときは、それを数え直す人の操作（autoRan）をすべて残す（保守的）
- 止まらない自動処理の検査（stepLoop）は、liveness の不変条件すべての切り出しの和（閉じている）で行う。
  外した部分には輪が無い（上の規則）ので、輪の有無は切り出す前と同じ
- 壊れたモデルのパターン（tests/broken_models.py）すべてで、切り出しの有無で判定が同じことを TLC で確かめている
  （test_dml_to_quint_slice.py）
- 制約: 依存は集約の状態単位なので、関係する集約の操作・タイマーはすべて残る。next の発行条件で別の集約の
  EVT を待つシナリオがあると、その集約も丸ごと入る（S2 では 5 集約すべてが残り、外せたのは通知だけの
  POLICY など 4 個）

## 人の操作の発行と配送をまとめる（既定。--no-fuse で切る・--fuse-human で前提として広げる）

人の操作（環境の一手）は、出す手（配送待ちに置く）と配送の手を別々にすると、配送待ちのあいだに自動処理・タイマー・
ほかの人の操作が割り込む組み合わせで状態が大きく増える（S2 の safety が打ち切りになっていた主因）。そこで、
まとめても判定が変わらないときは「出してすぐ配送」（`issue_<i>__deliver_…`）の 1 手にする（人だけが出す
メッセージの単独の配送・拒否の手は書き出さない。POLICY・タイマー・自発操作も出すメッセージは、その分の配送を残す）。
- まとめるのは、--duplicates でなく、人でない actor の自発操作（定時バッチ。POLICY に吸収されたものは除く）が
  無いとき（`Model.fuse_mode == "exact"`）。このとき判定は変わらない:
  * 出す手が書くのは「配送待ちへの追加」と autoRan の数え直しだけ。出す手のガード（next の先行 EVT が起きた・
    同じメッセージが配送待ちでない）は、emitted が増える一方なので、後ろへずらしても成り立つ。配送待ちの人の
    メッセージを読むのは、その配送・拒否と、同じメッセージを送る POLICY・再満了だけ。したがって、出してから配送
    までのあいだの手は、出す手を配送の直前までずらしても同じく起きる（同じメッセージを POLICY が重ねて送って
    1 通にまとまった場合は、人の出す手を落として POLICY の分の配送とみなす）。到達できる集約の状態・EVT・札の
    組は、まとめる前と同じ。まとめた手は「出してすぐ配送」という元の経路なので、反例は元のモデルでも起きる
  * step（safety・到達確認）は優先順位が無いので上のとおり。stepLive は自発操作が無ければ「静止なら停止」以外に
    優先が無く、静止状態では配送待ちが空なので、静止状態の集合も同じ。stepInstant・stepLoop（システム側が先）では、
    人が出した直後に有効になるシステム側の手はその配送・拒否だけなので、もともと出す手のすぐ後に配送が来る
  * autoRan は自発操作が無ければ常に空なので、出してすぐ拒否される手は何も変えず、書き出さない
- 自発操作があると、人の出す手が autoRan を数え直す位置（出したとき）と配送の位置がずれ、liveness で
  「自発操作を人の操作より先に」の優先がかかる範囲が変わるので、既定ではまとめない（ℹ 変換で知らせる）。
  --fuse-human はそれでもまとめる（`fuse_mode == "assumed"`）。結果は「人の操作は出した直後に配送される前提」で、
  「網羅して違反なし」「打ち切り」の行・総合・check.json の summary / invariants[].detail / assumptions に前提を添える
  （HTML §9 の見出しも「前提つき」）。拒否の手も autoRan を数え直すので残す
- 壊れたモデルのパターン（tests/broken_models.py）すべてで、まとめの有無で判定が同じことを TLC で確かめている
  （test_dml_to_quint_fuse.py）
- 反例: まとめた手は「X が「…」を出す → すぐ配送 → 集約: A → B」と 1 行で出る

## 多重の集約（aggregates[].instances: N、N = 1〜3）

同じ種類の集約を N 件同時に扱う（「同じ枠を 2 人が取り合う」「誰かの繰り上げ中に別の人が取り消す」）。
N = 1（既定）は上のとおりで、生成される .qnt も従来と同じ。
- 状態: N 個の状態の配列を、件ごとの変数 `st_<Agg>_<i>`（ID i = 0..N-1）として持つ。初期値は全件同じ
- 人の操作（環境の一手）: その集約に向くシナリオは件ごとに別の一手（どの件に出すかは非決定）。
  メッセージは件の番号付き `Agg.Cmd/i`。`next` の発行条件は、同じ集約の EVT なら同じ件の EVT
  （`emitted` に `Evt/i` として覚える）、別の集約の EVT なら「ある件で起きた」
- POLICY: 起点の EVT がすべて送り先と同じ多重の集約から出るなら、件を引き継ぐ（相関。札 `名前/i` →
  同じ件へのメッセージ `Agg.Cmd/i`）。タイマーの cancel_on も、同じ集約の EVT なら同じ件の札だけを取り消す
  （別の集約の EVT なら全件の札）。送り先が 1 件の集約なら件の番号は付けない。起点が別の集約（Slot など）
  から来る POLICY は件を引き継げないので、メッセージ `Agg.Cmd`（番号なし）を送り、配送のときに受け付けられる
  件（遷移元にあり前提を満たす件）から非決定に 1 件を選ぶ。どの件も受け付けなければ拒否
- requires の {agg: X, in: [...]}: X が多重なら「ある X が in のどれか」（∃）。ただし X が命令の対象自身の
  集約なら、対象の件の状態。brs[].requires も同じ
- 量化（stateCondition の every / none。requires・brs[].requires・never・when・eventually のどこでも）:
  every: true は「すべての X が in のどれか」（∀。件ごとの条件の and）、none: true は「どの X も in のどれでもない」
  （¬∃。取りうる値（初期値・states・遷移先）の補集合を in とした every に読み替える）。命令の対象と同じ集約でも
  対象の件を含めたすべての件。1 件の集約では every は既定と同じ、none は「in でない」。
  none を別に設けたのは、補集合を列挙する書き方（every で NONE / CANCELLED / … を並べる）は状態を足すと黙って
  壊れ、生成前の NONE を落としやすいため。∃ の条件を補集合で書いて「誰もいない」の代わりにすると、
  「ある件が待っていない」にしかならず 2 件目で破れる（S1: キャンセル待ちが 2 件で枠を戻してしまう）。
  never では every / none の条件は件を選ばず（同じ集約を 2 回書いても件を消費しない）、liveness の when が
  every / none なら件ごとに分けない。拒否の理由には満たさない件（「WaitlistEntry#1 が WAITING にある」）を、
  到達確認には「（2 件すべて）」「（2 件のどれも）… でない」を出す
- invariants の safety never: 条件に多重の集約が出るときは、各条件に件を 1 つずつ選んだどの組み合わせでも
  全条件が同時に成り立ってはならない。同じ多重の集約の条件を 2 つ書くと別々の件を選ぶ（例:
  never [{agg: Booking, in: [CONFIRMED]}, {agg: Booking, in: [CONFIRMED]}] は「2 件が同時に CONFIRMED」）。
  1 件の集約を 2 回書いたときは従来どおり同じ 1 件
- liveness when / eventually: when が多重の集約なら件ごとに「when ならいずれ eventually」。eventually が
  同じ集約なら同じ件、別の多重の集約なら「ある件が」
- 到達確認は「ある件が」その状態に届くか。反例・拒否の理由には件の番号（Booking#1 など。ID と同じ 0 起点）を出す
- check.json: invariants[].detail に「件数: Booking 2・Slot 1」、トップレベルに "instances": {集約: N}
- 制約: 件どうしは対称だが対称性の削減はしない（状態数は件数の累乗で増える）。件どうしの結び付き
  （どの枠をどの申込が持つか）は持たないので、1 件の集約を経由すると件を引き継げない
- 制約: inbox は集合なので、同じメッセージは同時に 1 通しか配送待ちにならない。配送前に
  同じ CMD がもう 1 度送られても 1 通にまとまり（利用者操作は配送待ちのあいだ出せない）、「2 通目が
  状態の変わったあとに届く」競合は検査されない。重ねて届く場合は `--duplicates` の safety で見る
- 制約: repeat のタイマーが状態を変えない CMD（属性変更・通知）を送るときは、2 回目以降の満了を
  表さない（状態も覚える EVT も同じなので結果が変わらない）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import chain, permutations, product
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dml_filters.checks import _is_automated_actor  # noqa: E402  構造チェック next_bypasses_policy と同じ判定
from dml_filters.shared import (  # noqa: E402
    INITIAL_STATE, external_contexts, from_states, policy_triggers, scenario_evts, to_list,
)

MODULE = "DmlModel"
LOOP_MODULE = "DmlLoop"  # 止まらない自動処理（輪）を探すための写し。来た道 trail を持つ
DEFAULT_MAX_STEPS = 30
DEFAULT_MAX_SAMPLES = 6000  # 稀な経路（受付開始後の中止など）を見逃しにくい件数
DEFAULT_VERIFY_STEPS = 12
DEFAULT_TIMEOUT = 120  # --check の safety / liveness 各 1 回の TLC の上限（秒）
DEFAULT_REACH_TIMEOUT = 30  # 到達確認 1 条件あたりの上限（秒）
EXIT_INCOMPLETE = 3  # 違反は見つからないが網羅できていない（打ち切り・到達の未確認）
BACKENDS = ("auto", "rust", "typescript")  # --run の評価器
MAX_INSTANCES = 3  # aggregates[].instances の上限（schema と同じ）

Key = tuple[Any, str]  # (agg 名 or None, cmd 名)
Cond = tuple[str, tuple[str, ...], str]  # 正規化した requires の条件 (agg, in, 量化)
Alts = list[tuple[str, list[str]]]  # 状態変数の条件 (変数, 状態) のどれかが成り立つ（多重の集約の「ある件が」）
Cnf = list[Alts]  # Alts をすべて満たす（「ある件が」は 1 項、every / none は件ごとに 1 項）

def ident(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def qstr(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def qset(items) -> str:
    items = sorted(set(items))
    return "Set(" + ", ".join(qstr(i) for i in items) + ")" if items else "Set()"


def qand(guards: list[str]) -> str:
    return "and { " + ", ".join(guards) + " }" if guards else "true"


def qor(exprs: list[str]) -> str:
    if "true" in exprs:
        return "true"
    return "or { " + ", ".join(exprs) + " }" if exprs else "false"


def stvar(agg: str) -> str:
    """集約の状態変数名（Quint 側と反例の読み取り側で共有）。"""
    return f"st_{ident(agg)}"


def actor_is_human(actor: Any) -> bool:
    """actor が人か（人でない = POLICY と同じ自動の主体）。判定は構造チェック next_bypasses_policy と共有する
    （System / Scheduler / Timer / Clock / Batch / Cron / Robot / Agent / Bot、およびそれらで終わる名前）。
    actor が無いときは人と見なす（環境の一手として残すほうが過大近似で安全）。"""
    if not isinstance(actor, str) or not actor:
        return True
    return not _is_automated_actor(actor)


def conds_of(src: dict) -> list[dict]:
    return [c for c in src.get("requires") or [] if isinstance(c, dict)]


def quant(c: dict) -> str | None:
    """stateCondition の量化: None（既定。多重の集約なら「ある件が in」）/ "every"（すべての件が in）/
    "none"（どの件も in でない）。1 件の集約では every は既定と同じ、none は「in でない」。"""
    if c.get("none") is True:
        return "none"
    if c.get("every") is True:
        return "every"
    return None


def cond_phrase(c: dict, n: int, label: str | None = None) -> str:
    """条件の読み下し（n は件数）。例: 「いずれかの Booking が CONFIRMED」「どの WaitlistEntry も WAITING でない」。"""
    agg = label or str(c.get("agg"))
    states = " / ".join(c.get("in") or [])
    q = quant(c)
    if q == "none":
        return f"どの {agg} も {states} でない" if n > 1 else f"{agg} が {states} でない"
    if n > 1:
        return f"{'すべての' if q == 'every' else 'いずれかの'} {agg} が {states}"
    return f"{agg} が {states}"


def norm(c: dict) -> Cond:
    return (c.get("agg"), tuple(c.get("in") or []), quant(c) or "")


def branch_list(sc: dict) -> list[tuple[str, list[str], list[dict]]]:
    """scenario の brs を [(evt, brs[].to, brs[].requires)] で（出現順・evt の重複なし・先勝ち）。"""
    out: dict[str, tuple[list[str], list[dict]]] = {}
    for br in sc.get("brs") or []:
        if isinstance(br, dict) and br.get("evt") and br["evt"] not in out:
            out[br["evt"]] = (to_list(br.get("to")), conds_of(br))
    return [(e, tos, reqs) for e, (tos, reqs) in out.items()]


def sp(label: str) -> str:
    """日本語の助詞を続けるときの区切り（英数字で終わるときだけ空白を挟む）。"""
    return label + (" " if label and label[-1].isascii() else "")


def uniq(xs) -> list:
    return list(dict.fromkeys(xs))


@dataclass
class Msg:
    """配送されるメッセージ 1 種類（(集約, CMD) と、出し手の前提 requires の組）。"""
    key: Key
    name: str  # inbox の要素（Quint の文字列）
    label: str  # 表示（出し手で分けたときは出し手を添える）
    base: str  # 表示（出し手を添えない）
    reqs: list[dict]
    senders: list[str]
    index: int = 0  # 同じ (集約, CMD) の何番目の分け方か


class Model:
    """DML dict から変換に必要な情報を取り出す（索引は初期化時に 1 回だけ作る）。"""

    def __init__(self, dml: dict, duplicates: bool = False, fuse: bool | None = None):
        """fuse: 人の操作の発行と配送を 1 手にまとめるか。None = 判定が変わらないときだけ（既定）、
        True = 人でない actor の自発操作があっても前提としてまとめる（--fuse-human）、False = まとめない（--no-fuse）。"""
        self.dml = dml
        self.duplicates = duplicates
        self.warnings: list[str] = []  # 変換時の注意（分岐の対応づけの推測・壊れていそうな箇所）
        self.notes: list[str] = []  # 変換の扱いの説明（壊れてはいない）
        self.external = external_contexts(dml)
        self.aggs: dict[str, dict] = {}
        for a in dml.get("aggregates") or []:
            if isinstance(a, dict) and a.get("name"):
                if a["name"] in self.aggs:
                    self.warn(f"集約 {a['name']} が 2 回定義されています（後の定義だけを使う）")
                self.aggs[a["name"]] = a
        # scenario / policy は写しを持つ（agg の補完を DML 本体に書き戻さない）
        self.scenarios = [dict(s) for s in (dml.get("scenarios") or []) if isinstance(s, dict)]
        self.policies = [dict(p) for p in (dml.get("policies") or []) if isinstance(p, dict)]
        self.invariants = [i for i in (dml.get("invariants") or []) if isinstance(i, dict)]
        self.stateful = {n: a for n, a in self.aggs.items() if a.get("states")}
        # 同時に扱う件数（aggregates[].instances。既定 1）。2 以上の集約は状態を件数ぶんの変数で持つ
        self.inst: dict[str, int] = {}
        for n, a in self.stateful.items():
            k = a.get("instances", 1)
            if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= MAX_INSTANCES:
                self.warn(f"{n}: instances: {k!r} は 1〜{MAX_INSTANCES} の整数で書いてください（1 件として扱う）")
                k = 1
            self.inst[n] = k
        self.multi = {n for n, k in self.inst.items() if k > 1}
        self.pol_names = self._policy_names()
        self._fill_missing_aggs()

        # (agg, cmd) → [(from, [to...])]。from の配列は要素ごとに展開する
        self._trs: dict[Key, list[tuple[str, list[str]]]] = defaultdict(list)
        for name, agg in self.aggs.items():
            for t in agg.get("transitions") or []:
                if isinstance(t, dict) and t.get("via"):
                    for frm in from_states(t) or [""]:
                        self._trs[(name, t["via"])].append((frm, to_list(t.get("to"))))

        # POLICY の発火待ちの札。EVT → pend に入れる札、policy の index → 発火に要る札（すべて揃うと発火）。
        # 単一 EVT・mode: any は名前 1 枚、mode: all は EVT ごとに `名前@EVT`。repeat のタイマーは `名前~again`
        self.timers: dict[int, dict] = {i: p["timer"] for i, p in enumerate(self.policies)
                                        if isinstance(p.get("timer"), dict)}
        self.pend_triggers: dict[str, list[str]] = defaultdict(list)
        self.pend_cancels: dict[str, list[str]] = defaultdict(list)
        self.pend_tokens: list[list[str]] = []
        self.again_token: dict[int, str] = {}
        for i, p in enumerate(self.policies):
            events, mode = policy_triggers(p)
            name = self.pol_names[i]
            toks = {e: f"{name}@{e}" if mode == "all" and len(events) > 1 else name for e in events}
            for e, t in toks.items():
                self.pend_triggers[e].append(t)
            self.pend_tokens.append(sorted(set(toks.values())))
            timer = self.timers.get(i)
            if timer is not None:
                if timer.get("repeat"):
                    self.again_token[i] = f"{name}~again"
                for e in timer.get("cancel_on") or []:
                    self.pend_cancels[e] += self.pend_tokens[-1] + ([self.again_token[i]] if i in self.again_token else [])

        # (agg, cmd) → scenario / policy（人でない actor の吸収されたシナリオも、結果（evt / brs）のために含む）
        self._sc: dict[Key, list[dict]] = defaultdict(list)
        self._pol: dict[Key, list[dict]] = defaultdict(list)
        for sc in self.scenarios:
            if sc.get("cmd"):
                self._sc[self.key(sc)].append(sc)
        for p in self.policies:
            if p.get("cmd"):
                self._pol[self.key(p)].append(p)
        self.sc_kind = [self._kind(sc) for sc in self.scenarios]
        # POLICY と同じ CMD の人でない actor のシナリオ → 環境の一手にせず POLICY に吸収する
        self.absorbed = {i for i, sc in enumerate(self.scenarios)
                         if sc.get("cmd") and self.key(sc) in self._pol and not actor_is_human(sc.get("actor"))}
        self._build_msgs()
        self.issue_cond = self._issue_conditions()
        self.tracked_evts = self._tracked_events()
        self._correlate()
        self._lint()
        self._lint_instances()
        self.fuse_mode = self._fuse_mode(fuse)

    def _fuse_mode(self, want: bool | None) -> str:
        """人の操作の発行と配送をまとめるか: off / exact（判定は変わらない）/ assumed（前提として）。

        まとめて判定が変わらないのは、--duplicates でなく、人でない actor の自発操作が無いとき（モジュール冒頭の
        「人の操作の発行と配送をまとめる」）。自発操作があると、人の操作の発行で autoRan を数え直す位置が変わり、
        liveness の優先順序（自発操作を人の操作より先に）がずれるので、既定ではまとめない。
        """
        if want is False:
            return "off"
        if self.duplicates:
            if want:
                self.note("--duplicates では人の操作の発行と配送をまとめない（配送待ちに残り続けるメッセージを表すため）")
            return "off"
        autos = [self.scenarios[i].get("name") for i in self.issue_cond if self.sc_kind[i] == "auto"]
        if not autos:
            return "exact"
        if want:
            return "assumed"
        self.note("人でない actor の自発操作（" + "、".join(autos[:4]) + (" …" if len(autos) > 4 else "")
                  + "）があるので、人の操作の発行と配送は別の手のまま（まとめると liveness の順序が変わる。"
                  "--fuse-human で「人の操作は出した直後に配送される」前提としてまとめられる）")
        return "off"

    # ---- 索引
    def _kind(self, sc: dict) -> str:
        """human（人・環境の一手）/ auto（人でない・自発的）/ external（外部 BC・非決定）。"""
        if sc.get("ctx") in self.external:
            return "external"
        return "human" if actor_is_human(sc.get("actor")) else "auto"

    def _build_msgs(self) -> None:
        """出し手ごとの前提 requires でメッセージを分ける。"""
        senders: dict[Key, list[tuple[str, str, int, list[dict]]]] = defaultdict(list)
        absorbed_reqs: dict[Key, list[dict]] = defaultdict(list)
        for i in sorted(self.absorbed):
            sc = self.scenarios[i]
            for c in conds_of(sc):
                if c not in absorbed_reqs[self.key(sc)]:
                    absorbed_reqs[self.key(sc)].append(c)
        for i, sc in enumerate(self.scenarios):
            if sc.get("cmd") and i not in self.absorbed:
                senders[self.key(sc)].append((f"「{sc.get('name')}」", "sc", i, conds_of(sc)))
        for i, p in enumerate(self.policies):
            if p.get("cmd"):
                reqs = conds_of(p) + [c for c in absorbed_reqs[self.key(p)] if c not in conds_of(p)]
                senders[self.key(p)].append((f"POLICY {self.pol_names[i]}", "pol", i, reqs))
        self.msgs: list[Msg] = []
        self.sc_msg: dict[int, Msg] = {}
        self.pol_msg: dict[int, Msg] = {}
        self.pol_reqs: dict[int, list[dict]] = {}
        for key, ss in senders.items():
            groups: dict[tuple, list] = {}
            for s in ss:
                groups.setdefault(tuple(sorted(set(map(norm, s[3])))), []).append(s)
            base = self.msg(key)
            for gi, grp in enumerate(groups.values()):
                names = uniq(s[0] for s in grp)
                split = len(groups) > 1
                msg = Msg(key=key, name=base if gi == 0 else f"{base}#{gi + 1}",
                          label=f"{base}（{sp('・'.join(names))}から）" if split else base, base=base,
                          reqs=grp[0][3], senders=names, index=gi)
                self.msgs.append(msg)
                for _, kind, i, reqs in grp:
                    (self.sc_msg if kind == "sc" else self.pol_msg)[i] = msg
                    if kind == "pol":
                        self.pol_reqs[i] = reqs
            if len(groups) > 1:
                self.notes.append(
                    f"{base}: 出し手によって requires が違うので、出し手の前提ごとに別のメッセージとして配送します"
                    f"（{' / '.join('・'.join(uniq(s[0] for s in g)) for g in groups.values())}）")

    def _issue_conditions(self) -> dict[int, str]:
        """発行可能な scenario の index → 発行条件の Quint 式（"true"=常時）。POLICY 駆動・吸収は含まない。"""
        entries = {n.get("entry") for n in (self.dml.get("narratives") or []) if isinstance(n, dict)}
        names = {s.get("name") for s in self.scenarios}
        incoming: dict[str, set[str]] = defaultdict(set)
        groups: dict[str, dict[str, list[str]]] = defaultdict(dict)  # 行き先 → 条件の文字列 → EVT の組
        self._cond_evts: set[str] = set()

        def add(target: Any, evts: list[str]) -> None:
            if isinstance(target, str) and target in names and evts:
                text = "(" + " or ".join(f"emitted.contains({qstr(e)})" for e in evts) + ")"
                incoming[target].add(text)
                groups[target].setdefault(text, list(evts))
                self._cond_evts.update(evts)

        for sc in self.scenarios:
            evs = scenario_evts(sc)
            nxt = sc.get("next")
            targets = [nxt] if isinstance(nxt, str) else list(nxt.values()) if isinstance(nxt, dict) else []
            for target in targets:
                add(target, evs)
            for br in sc.get("brs") or []:
                if isinstance(br, dict) and br.get("next") and br.get("evt"):
                    add(br["next"], [br["evt"]])
        result: dict[int, str] = {}
        # 発行条件の EVT の組（多重の集約が出す EVT は件ごとに覚えるので、Gen が件を選んで式にし直す）。None = 常時
        self.issue_groups: dict[int, list[list[str]] | None] = {}
        # 吸収したシナリオのうち、吸収しなければ人の操作になっていたもの（entry / next の行き先）
        self.absorbed_env = {i for i in self.absorbed
                             if self.scenarios[i].get("name") in entries or self.scenarios[i].get("name") in incoming}
        for i, sc in enumerate(self.scenarios):
            if not sc.get("cmd") or i in self.absorbed:
                continue
            if sc.get("name") in entries:
                result[i] = "true"
                self.issue_groups[i] = None
            elif sc.get("name") in incoming:
                conds = sorted(incoming[sc["name"]])
                result[i] = conds[0] if len(conds) == 1 else "(" + " or ".join(conds) + ")"
                self.issue_groups[i] = list(groups[sc["name"]].values())
            elif self.key(sc) not in self._pol:
                result[i] = "true"  # 時刻駆動・外部起因の自発的な操作
                self.issue_groups[i] = None
        return result

    def _correlate(self) -> None:
        """多重の集約（instances ≥ 2）まわりの索引: EVT の出し手の集約、POLICY の札がどの件を引き継ぐか。

        POLICY の起点の EVT がすべて送り先と同じ多重の集約から出るなら、札と送るメッセージに件の番号を
        付けて引き継ぐ（相関）。そうでなければ番号を付けず、配送のときに受け付けられる件を選ぶ。
        """
        self.evt_src: dict[str, set] = defaultdict(set)  # EVT → それを出す集約（集約の無い出し手は None）
        for key in uniq(list(self._sc) + list(self._pol)):
            single, brs = self.branches(key)
            for e in single + [b[0] for b in brs]:
                self.evt_src[e].add(key[0] if key[0] in self.stateful else None)
        for p in self.policies:
            if not p.get("cmd") and p.get("evt"):
                self.evt_src[p["evt"]].add(None)
        self.pol_corr: dict[int, str | None] = {}
        self.tok_corr: dict[str, str] = {}  # 札 → 件の番号を付けて持つ集約
        for i, p in enumerate(self.policies):
            msg = self.pol_msg.get(i)
            tgt = msg.key[0] if msg else None
            evs = policy_triggers(p)[0]
            corr = tgt if tgt in self.multi and evs and all(self.evt_src.get(e) == {tgt} for e in evs) else None
            self.pol_corr[i] = corr
            if corr:
                for t in self.pend_tokens[i] + ([self.again_token[i]] if i in self.again_token else []):
                    self.tok_corr[t] = corr
            elif tgt in self.multi:
                self.notes.append(f"POLICY {self.pol_names[i]}: 起点の EVT（{', '.join(evs) or '—'}）が {tgt} だけから出るもの"
                                  f"ではないので、{tgt} のどの件に向くかを引き継げません。配送のときに受け付けられる件を"
                                  "非決定に選びます（どれも受け付けなければ拒否）")

    def svar(self, agg: str, i: int | None = None) -> str:
        """集約の状態変数名。多重の集約は件ごとに st_<Agg>_<i>（i = 0..N-1）。"""
        return stvar(agg) if self.inst.get(agg, 1) == 1 or i is None else f"{stvar(agg)}_{i}"

    def svars(self, agg: str) -> list[str]:
        k = self.inst.get(agg, 1)
        return [stvar(agg)] if k == 1 else [f"{stvar(agg)}_{i}" for i in range(k)]

    def var_label(self, var: str) -> str:
        """状態変数の表示（多重の集約は Booking#1 のように件の番号を付ける）。"""
        for agg in self.multi:
            for i, v in enumerate(self.svars(agg)):
                if v == var:
                    return f"{agg}#{i}"
        return var[3:] if var.startswith("st_") else var

    def _lint_instances(self) -> None:
        """多重の集約の注意（状態数の増加・同じ集約を件数より多く求める safety）。"""
        for name in sorted(self.multi):
            k = self.inst[name]
            n = len(set(self.stateful[name]["states"]) | {self.initial(self.stateful[name])})
            self.warn(f"{name}: instances: {k} なので、検査で同時に {k} 件を扱います（この集約の状態の組み合わせが "
                      f"{n} → {n ** k:,} 通りになり、向くメッセージ・自動処理の札も件数ぶん増えるので、状態数が急増します）")
        for inv in self.invariants:
            counts: dict[str, int] = defaultdict(int)
            for c in inv.get("never") or []:
                if isinstance(c, dict) and c.get("agg") in self.multi and not quant(c):  # every / none は件を選ばない
                    counts[c["agg"]] += 1
            for agg, cnt in counts.items():
                if cnt > self.inst[agg]:
                    self.warn(f"不変条件 {inv.get('name')}: {agg} の条件が {cnt} 個ありますが instances は "
                              f"{self.inst[agg]} です。同じ集約の条件は別々の件に当てるので、決して破れません")

    def _tracked_events(self) -> set[str]:
        """emitted に覚える EVT（発行条件に出てくるもの。吸収で消えた条件の EVT は覚えなくてよい）。"""
        return {e for cond in self.issue_cond.values() for e in re.findall(r'emitted\.contains\("([^"]*)"\)', cond)}

    def _policy_names(self) -> list[str]:
        """POLICY の名前（札・アクション名に使う）。無名は P<i>、同名は 2 つ目以降に #<i> を付けて分ける。"""
        names: list[str] = []
        for i, p in enumerate(self.policies):
            name = p.get("name") or f"P{i}"
            if name in names:
                self.warn(f"POLICY {name} が 2 つあります（別々の自動処理として扱う）。名前を分けてください")
                name = f"{name}#{i}"
            names.append(name)
        return names

    def _fill_missing_aggs(self) -> None:
        """agg の無い scenario / policy を、同じ CMD の遷移（via）か他の出し手から補う。

        補わないと集約の無い別のメッセージになり、POLICY が出す CMD が「利用者がいつでも出せる操作」に
        化けて偽の反例が出る（集約の状態も動かない）。候補が 1 つに決まらなければ補わない。
        """
        by_cmd: dict[str, set[str]] = defaultdict(set)
        for name, agg in self.aggs.items():
            for t in agg.get("transitions") or []:
                if isinstance(t, dict) and t.get("via"):
                    by_cmd[t["via"]].add(name)
        named: dict[str, set[str]] = defaultdict(set)
        for src in chain(self.scenarios, self.policies):
            if src.get("cmd") and src.get("agg"):
                named[src["cmd"]].add(src["agg"])
        for kind, src in chain((("シナリオ", s) for s in self.scenarios), (("POLICY", p) for p in self.policies)):
            if not src.get("cmd") or src.get("agg"):
                continue
            cands = by_cmd.get(src["cmd"]) or named.get(src["cmd"]) or set()
            label = f"{kind}「{src.get('name') or src['cmd']}」"
            if len(cands) == 1:
                src["agg"] = next(iter(cands))
                self.warn(f"{label} に agg が無いので、CMD {src['cmd']} の持ち主 {src['agg']} と見なしました。agg を書いてください")
            elif cands:
                self.warn(f"{label} に agg が無く、CMD {src['cmd']} の持ち主が {' / '.join(sorted(cands))} のどれか"
                          "決められません（どの集約の状態も動かさない扱い）。agg を書いてください")

    def _lint(self) -> None:
        """壊れていそうな箇所の警告。検査は続けるが、結果（違反なし・反例）の読み違いを防ぐ。

        集約を持たない CMD（通知など）や、状態を変えない CMD（属性変更）は正当なので警告しない。
        """
        conds = [c for inv in self.invariants for c in [*(inv.get("never") or []), inv.get("when"), inv.get("eventually")]]
        conds += [c for src in chain(self.scenarios, self.policies) for c in conds_of(src)]
        watched = {c.get("agg") for c in conds if isinstance(c, dict)}
        for name, agg in self.stateful.items():
            states = set(agg.get("states") or [])
            trs = [t for t in agg.get("transitions") or [] if isinstance(t, dict)]
            for t in trs:
                via = t.get("via") or "?"
                froms = from_states(t)
                if not froms:
                    self.warn(f"{name}: 遷移（via: {via}）に from がありません（この遷移は起きない）")
                for frm in froms:
                    if frm != INITIAL_STATE and frm not in states:
                        self.warn(f"{name}: 遷移（via: {via}）の from: {frm} が states にありません（この遷移は起きない）")
                tos = to_list(t.get("to"))
                if not tos:
                    self.warn(f"{name}: 遷移（via: {via}）に to がありません（この遷移は起きない）")
                for to in tos:
                    if to not in states:
                        self.warn(f"{name}: 遷移（via: {via}）の to: {to} が states にありません")
            creates = any(INITIAL_STATE in from_states(t) for t in trs)
            init = agg.get("initial")
            if init:
                if init != INITIAL_STATE and init not in states:
                    self.warn(f"{name}: initial: {init} が states にありません")
                if creates and init != INITIAL_STATE:
                    self.warn(f"{name}: initial: {init} があるので、生成の遷移（from: {INITIAL_STATE}）は起きません")
            # 生成の書き方は古いモデルでは省かれているので、検査の条件に出てくる集約だけ知らせる
            elif name in watched and trs and not creates:
                self.warn(f"{name}: 生成の遷移（from: {INITIAL_STATE}）も initial も無いので、初期状態を states の先頭 "
                          f"{self.initial(agg)} と見なしました（範囲外で生まれる集約なら initial を書く）")
        for key in uniq(m.key for m in self.msgs):
            agg, cmd = key
            if agg is not None and agg not in self.aggs:
                self.warn(f"{self.msg(key)}: 集約 {agg} が aggregates[] にありません（どの集約の状態も動かさない扱い）")
        keys = {m.key for m in self.msgs}
        # 遷移の via を出す CMD が無い（綴り違いの典型）。同じ集約の「遷移を持たない CMD」が相手の候補
        for (agg, via) in self._trs:
            if (agg, via) in keys:
                continue
            loose = [c for a, c in uniq(m.key for m in self.msgs) if a == agg and (a, c) not in self._trs]
            hint = f"。{agg} の CMD {' / '.join(loose)} は遷移が無く、状態を変えずに EVT だけ発生する扱い" if loose else ""
            self.warn(f"{agg}: 遷移の via: {via} を出す scenario / policy がありません（この遷移は起きない{hint}）")
        # POLICY が出す CMD が、scenario にも遷移にも無い（CMD の綴り違いの典型）。本来の CMD のシナリオは
        # 「どの POLICY も出さない操作」になり、利用者がいつでも出せる扱いに変わる
        for key in self._pol:
            agg, cmd = key
            # POLICY 自身が evt を持つ（シナリオを省いた自動処理）なら EVT は起きるので、正当な書き方
            silent = not any(p.get("evt") for p in self._pol[key])
            if agg in self.stateful and key not in self._sc and not self._trs.get(key) and silent:
                names = ", ".join(self.pol_names[i] for i, p in enumerate(self.policies) if p.get("cmd") and self.key(p) == key)
                self.warn(f"POLICY {names}: 送る CMD {self.msg(key)} が scenarios[] にも {agg} の transitions にもありません"
                          "（何も起こさない。CMD の綴り違いなら、本来の CMD は利用者がいつでも出せる扱いになる）")
        # 同じ集約に、重ならない状態を同時に求める safety は決して破れない
        for inv in self.invariants:
            seen: dict[str, set[str]] = {}
            for c in inv.get("never") or []:
                if not isinstance(c, dict) or c.get("agg") in self.multi:  # 多重の集約は条件ごとに別の件
                    continue
                states = set(self.eff_states(c))
                if c.get("agg") in seen and not (seen[c["agg"]] & states):
                    self.warn(f"不変条件 {inv.get('name')}: 集約 {c['agg']} に重ならない状態を同時に求めているので、"
                              "決して破れません（1 つの集約は同時に 1 つの状態。別の集約の条件と組にする）")
                seen[c.get("agg")] = seen.get(c.get("agg"), states) & states
        emitted = {e for sc in self.scenarios for e in scenario_evts(sc)} | {p["evt"] for p in self.policies if p.get("evt")}
        for i, p in enumerate(self.policies):
            for e in policy_triggers(p)[0]:
                if e not in emitted:
                    self.warn(f"POLICY {self.pol_names[i]}: 起点の EVT {e} を出す scenario / policy がありません（発火しない）")
            timer = self.timers.get(i)
            if timer is not None:
                for e in timer.get("cancel_on") or []:
                    if e not in emitted:
                        self.warn(f"タイマー {self.pol_names[i]}: cancel_on の EVT {e} を出す scenario / policy がありません"
                                  "（取り消されない）")
                if not policy_triggers(p)[0]:
                    self.warn(f"タイマー {self.pol_names[i]}: 起点（trg / trgs）が無いので、始まりません")
        # 人でない actor のシナリオを POLICY に吸収した（T1）
        for i in sorted(self.absorbed_env):
            sc = self.scenarios[i]
            pols = [self.pol_names[j] for j, p in enumerate(self.policies) if p.get("cmd") and self.key(p) == self.key(sc)]
            self.warn(f"シナリオ「{sc.get('name')}」（actor: {sc.get('actor')}）は POLICY {', '.join(pols)} と同じ CMD "
                      f"{self.msg(self.key(sc))} なので、人がいつでも出せる操作にはせず、POLICY の配送でだけ起きる扱いに"
                      "しました（このシナリオの requires は配送の前提に、evt / brs は結果に使う）")
        autos = [self.scenarios[i].get("name") for i in self.issue_cond if self.sc_kind[i] == "auto"]
        if autos:
            self.notes.append("人でない actor の自発的な操作（" + "、".join(f"「{n}」" for n in autos) + "）は、safety では"
                              "いつでも起きうる、liveness では人の操作のあいだに必ず 1 回は起きる扱いです")
        exts = [self.scenarios[i].get("name") for i in self.issue_cond if self.sc_kind[i] == "external"]
        if exts:
            self.notes.append("外部の BC の操作（" + "、".join(f"「{n}」" for n in exts) + "）は、いつ起きるか・起きるかどうか"
                              "分からない環境の操作です（liveness で必ず起きる扱いにしない）")
        self._lint_transient_requires()

    def _lint_transient_requires(self) -> None:
        """requires が他の集約の「途中状態」（自動処理だけが出入りする状態）を除いていたら知らせる（S1-#10）。

        1 インスタンス抽象では「どれか 1 件が処理中なら待つ」という業務より強い前提として効く。
        """
        env_keys = {self.key(self.scenarios[i]) for i in self.issue_cond}
        transient: dict[str, set[str]] = {}
        for name, agg in self.stateful.items():
            ins: dict[str, set[Key]] = defaultdict(set)
            outs: dict[str, set[Key]] = defaultdict(set)
            for (a, via), trs in self._trs.items():
                if a != name:
                    continue
                for frm, tos in trs:
                    outs[frm].add((a, via))
                    for to in tos:
                        ins[to].add((a, via))
            auto = {s for s in agg["states"] if ins[s] and outs[s]
                    and all(k in self._pol and k not in env_keys for k in ins[s] | outs[s])}
            if auto:
                transient[name] = auto
        # 人の操作のシナリオだけを見る（POLICY どうしの相補的な requires は正当な排他の書き方）
        for i in self.issue_cond:
            src = self.scenarios[i]
            label = f"シナリオ「{src.get('name')}」"
            for c in conds_of(src):
                agg = c.get("agg")
                if agg == src.get("agg") or agg not in transient or agg in self.multi:
                    continue
                allowed = set(self.eff_states(c))
                left = sorted(transient[agg] - allowed)
                if left and allowed & (set(self.stateful[agg]["states"]) | {INITIAL_STATE}):
                    self.warn(f"{label}の requires は {agg} の途中状態 {', '.join(left)}（自動処理だけが出入りする）を除いて"
                              "います。各集約 1 インスタンスの検査では「どれか 1 件が処理中なら待つ」という強い前提として"
                              "効きます。業務では特定の 1 件に限る前提なら、検査を通すための作り物かもしれません"
                              f"（requires を外して {agg} に instances: 2 を書き、別々の件として検査する書き方もある）")

    def check_states(self, where: str, c: dict) -> None:
        """条件 {agg, in} の状態名が、その集約の states にあるか（無ければ決して成り立たない）。"""
        agg = self.stateful.get(c.get("agg"))
        if not agg:
            return
        for st in c.get("in") or []:
            if st != INITIAL_STATE and st not in agg["states"]:
                self.warn(f"{where}: 状態 {st} が {c['agg']} の states にありません（この条件は成り立たない）")

    def values(self, agg: str) -> list[str]:
        """集約の状態変数が取りうる値（初期値・states・遷移先）。"""
        a = self.stateful[agg]
        vals = [self.initial(a), *a["states"]]
        for (name, _), trs in self._trs.items():
            if name == agg:
                vals += [to for _, tos in trs for to in tos]
        return uniq(vals)

    def eff_states(self, c: dict) -> list[str]:
        """1 件ぶんの状態の条件として読んだ in（none は取りうる値の補集合）。"""
        states = list(c.get("in") or [])
        if quant(c) == "none" and c.get("agg") in self.stateful:
            return [s for s in self.values(c["agg"]) if s not in states]
        return states

    @staticmethod
    def key(src: dict) -> Key:
        return (src.get("agg") or None, src["cmd"])

    @staticmethod
    def msg(key: Key) -> str:
        """メッセージの表示名。集約の無い CMD（通知・外部連携など）は CMD 名だけ。"""
        return f"{key[0]}.{key[1]}" if key[0] else key[1]

    @staticmethod
    def initial(agg: dict) -> str:
        if agg.get("initial"):
            return agg["initial"]
        if any(INITIAL_STATE in from_states(t) for t in agg.get("transitions") or []):
            return INITIAL_STATE
        return (agg.get("states") or [INITIAL_STATE])[0]

    def transitions(self, key: Key) -> list[tuple[str, list[str]]]:
        return self._trs.get(key, [])

    def branches(self, key: Key) -> tuple[list[str], list[tuple[str, list[str], list[dict]]]]:
        """(single_evts, [(分岐 EVT, brs[].to, brs[].requires)])。single は成功時に常に発行（重複なし）。"""
        single: list[str] = []
        brs: dict[str, tuple[list[str], list[dict]]] = {}
        for sc in self._sc.get(key, []):
            if sc.get("evt"):
                single.append(sc["evt"])
            for e, tos, reqs in branch_list(sc):
                brs.setdefault(e, (tos, reqs))
        single += [p["evt"] for p in self._pol.get(key, []) if p.get("evt")]
        return uniq(single), [(e, tos, reqs) for e, (tos, reqs) in brs.items()]

    def evt_plan(self, key: Key):
        """遷移 (k 番目の transition, ti 番目の to) → [(発行しうる EVT の組, 分岐の前提)] の候補と、
        状態不変で起きる [(EVT の組, 分岐の前提)] の候補。

        候補が複数あるときは配送時に（分岐の前提を満たすものから）非決定に 1 つ選ぶ。規則は冒頭「EVT と遷移先の対応」。
        """
        trs = self.transitions(key)
        single, brs = self.branches(key)
        slots = [(k, ti, to) for k, (_, tos) in enumerate(trs) for ti, to in enumerate(tos)]
        label = self.msg(key)

        def evs(e: str | None) -> list[str]:
            return uniq(single + ([e] if e else []))

        if not brs:
            return {(k, ti): [(evs(None), [])] for k, ti, _ in slots}, []
        self._lint_branch_requires(key, brs)
        targets = uniq(to for *_, to in slots)
        if any(tos for _, tos, _ in brs):  # 1. brs[].to で明示
            outs = {}
            for k, ti, to in slots:
                hits = [(evs(e), r) for e, tos, r in brs if to in tos]
                outs[(k, ti)] = hits or [(evs(None), [])]
            for e, tos, _ in brs:
                for t in tos:
                    if t not in targets:
                        self.warn(f"{label}: 分岐 {e} の to: {t} が transitions（via: {key[1]}）の遷移先にありません")
            lone = [to for to in targets if not any(to in tos for _, tos, _ in brs)]
            if lone:
                self.warn(f"{label}: 遷移先 {', '.join(lone)} に対応する分岐（brs[].to）がありません")
            return outs, [(evs(e), r) for e, tos, r in brs if not tos]
        if len(brs) >= len(targets):  # 2. 出現順で 1 対 1
            pairs = dict(zip(targets, brs))
            if len(brs) > 1 and targets:  # 分岐が 1 つだけなら推測の余地がない
                shown = "、".join(f"{t}→{b[0]}" for t, b in pairs.items())
                rest = [b[0] for b in brs[len(targets):]]
                noop = f"、状態不変: {', '.join(rest)}" if rest else ""
                self.warn(f"{label}: 分岐と遷移先を出現順で対応づけました（{shown}{noop}）。違うなら brs[].to で明示")
            return ({(k, ti): [(evs(pairs[to][0]), pairs[to][2])] for k, ti, to in slots},
                    [(evs(e), r) for e, _, r in brs[len(targets):]])
        # 3. 対応づけられない → 過大近似
        self.warn(
            f"{label}: 分岐 {len(brs)} 個を遷移先 {len(targets)} 個に対応づけられないため、"
            "どの遷移先でもどの分岐 EVT も起きうる扱いにしました（偽の反例の原因）。brs[].to で明示してください"
        )
        return {(k, ti): [(evs(e), r) for e, _, r in brs] for k, ti, _ in slots}, []

    def _lint_branch_requires(self, key: Key, brs) -> None:
        reqs = [r for _, _, r in brs]
        for r in reqs:
            for c in r:
                self.check_states(f"{self.msg(key)} の分岐の requires", c)
        if not reqs or not all(reqs):
            return  # 前提の無い分岐はいつでも選べる
        aggs = {c.get("agg") for r in reqs for c in r}
        if len(aggs) == 1 and all(len(r) == 1 for r in reqs):
            agg = next(iter(aggs))
            known = set((self.stateful.get(agg) or {}).get("states") or []) | {self.initial(self.stateful[agg])} \
                if agg in self.stateful else set()
            cs = [r[0] for r in reqs]
            if agg not in self.multi:
                covered = {s for c in cs for s in self.eff_states(c)}
                if known and known <= covered:
                    return
            elif known:
                # 多重の集約: 「ある件が S」の和が全状態を覆う、または「どの件も N でない」（N ⊆ 和）・
                # 「すべての件が E」（E の補集合 ⊆ 和）と組になって、どちらかが必ず成り立つ
                some = {s for c in cs if not quant(c) for s in c.get("in") or []}
                if known <= some or any(
                        set(c.get("in") or []) <= some if quant(c) == "none" else (known - set(c.get("in") or [])) <= some
                        for c in cs if quant(c)):
                    return
        self.warn(f"{self.msg(key)}: どの分岐の前提（brs[].requires）も満たさない場合があり、そのときは配送を拒否する扱いです"
                  "（前提の無い分岐を 1 つ残すと「それ以外」を表せる）")

    def warn(self, msg: str) -> None:
        if msg not in self.warnings:
            self.warnings.append(msg)

    def note(self, msg: str) -> None:
        if msg not in self.notes:
            self.notes.append(msg)


_LIT = r'"((?:[^"\\]|\\.)*)"'  # Quint の文字列リテラル（qstr の逆）


def _unq(x: str) -> str:
    return re.sub(r"\\(.)", r"\1", x)


def guard_atoms(guards: list[str]) -> set[tuple[str, str]]:
    """ガードが読む原子: ("st", 状態変数) と (集合変数, 要素)。生成するガードの形（`st_X == "S"`・
    `inbox.contains("m")` など）だけを読む（自前の生成物なので網羅できる）。"""
    out: set[tuple[str, str]] = set()
    for g in guards:
        out |= {("st", v) for v in re.findall(r'\b(st_\w+) == "', g)}
        out |= {(k, _unq(x)) for k, x in re.findall(r'\b(emitted|inbox|pend|autoRan)\.contains\(' + _LIT + r"\)", g)}
    return out


def write_atoms(assigns: dict[str, str], guards: list[str]) -> set[tuple[str, str]]:
    """代入が書く原子。状態変数はガードで同じ値と決まっている（自己遷移）なら書かない扱い。
    集合変数は union / exclude の要素ごと。`Set()`（autoRan の数え直し）は (変数, "*") = すべての要素。"""
    out: set[tuple[str, str]] = set()
    for v, e in assigns.items():
        if v.startswith("st_"):
            if f"{v} == {e}" not in guards:
                out.add(("st", v))
        elif e == "Set()":
            out.add((v, "*"))
        else:
            out |= {(v, _unq(x)) for x in re.findall(_LIT, e)}
    return out


def rearm_atoms(guards: list[str], assigns: dict[str, str]) -> tuple[set, set, set, set]:
    """集合変数の原子の向き: (肯定で読む, 否定で読む（not(X.contains)）, 足す, 取り除く)。
    止まらない自動処理の有無を静的に見積もる（Slicer の liveness 用）のに使う。"""
    neg: set[tuple[str, str]] = set()
    pos: set[tuple[str, str]] = set()
    for g in guards:
        n = {(k, _unq(x)) for k, x in re.findall(r'\bnot\((emitted|inbox|pend|autoRan)\.contains\(' + _LIT + r"\)\)", g)}
        a = {(k, _unq(x)) for k, x in re.findall(r'\b(emitted|inbox|pend|autoRan)\.contains\(' + _LIT + r"\)", g)}
        neg |= n
        pos |= a - n
    adds: set[tuple[str, str]] = set()
    removes: set[tuple[str, str]] = set()
    for v, e in assigns.items():
        if v.startswith("st_"):
            continue
        if e == "Set()":
            removes.add((v, "*"))
        for op, body in re.findall(r'\.(union|exclude)\(Set\(((?:"(?:[^"\\]|\\.)*"|[\s,])*)\)\)', e):
            (adds if op == "union" else removes).update((v, _unq(x)) for x in re.findall(_LIT, body))
    return pos, neg, adds, removes


class Gen:
    def __init__(self, model: Model, keep: set[str] | None = None, atoms: set[tuple[str, str]] | None = None):
        """keep / atoms: 不変条件ごとの切り出し（cone of influence）。keep に無いアクションは書き出さず、
        残すアクションの代入からも atoms に無い原子（誰も読まない EVT・札）を除く。None は切り出さない。"""
        self.m = model
        self.keep = keep
        self.atoms = atoms
        self._names: set[str] = set()  # 書き出さないアクションも含めた名前（切り出しても名前が変わらない）
        self.rw: dict[str, tuple[set, set]] = {}  # アクション名 → (読む原子, 書く原子)
        self.rearm: dict[str, tuple[set, set, set, set]] = {}  # アクション名 → rearm_atoms
        self.slice_info: dict | None = None  # 切り出したときの範囲（slice_summary）
        self.svars = [v for n in model.stateful for v in model.svars(n)]  # 多重の集約は件ごとの変数
        self.vars = self.svars + ["emitted", "inbox", "pend", "autoRan"]
        # sys: 配送・発火・タイマー / env: 人・外部の操作 / auto_step: 人でない自発操作（safety 用）/
        # auto_live: 同じ操作の liveness 用（1 回まで・受け付けられるときだけ）
        self.groups: dict[str, list[str]] = {"sys": [], "env": [], "auto_step": [], "auto_live": []}
        # sys のうちタイマーの満了（再満了を含む）。liveness では人の操作と順不同（優先しない）
        self.timer_acts: set[str] = set()
        self.enabled: dict[str, str] = {}
        self.desc: dict[str, str] = {}  # アクション名 → 反例の要約に出す説明
        self.meta: dict[str, dict] = {}  # アクション名 → 反例を読むための情報
        self.issue_desc: dict[str, str] = {}  # メッセージ → それを出す操作の説明（状態の差から手順を起こす用）
        self.accept: dict[str, str] = {}  # メッセージ → 受け付けられる条件（タイマー・自発操作のガード）
        self.progress: dict[str, str] = {}  # メッセージ → 受け付けると状態が変わる条件（repeat のタイマー）
        self.by_name: dict[str, Msg] = {m.name: m for m in model.msgs}
        # 人の操作の発行と配送をまとめる（Model.fuse_mode）。dspecs: メッセージ → 配送・拒否の (名前, ガード, 代入,
        # 説明, meta)。fused_only: 人の操作だけが出すメッセージ（単独の配送・拒否のアクションは書き出さない）
        self.fuse = model.fuse_mode != "off"
        self.dspecs: dict[str, list[tuple[str, list[str], dict[str, str], str, dict]]] = defaultdict(list)
        self.fused_only: set[str] = self._fused_only() if self.fuse else set()
        # inbox 上の名前 → (メッセージ, 件 / "any" / None) と表示（多重の集約は件ごとに名前が分かれる）
        self.inbox_info: dict[str, tuple[Msg, int | str | None]] = {}
        self.inbox_label: dict[str, str] = {}
        # 多重の集約に向くメッセージの送り方: each（件を決めて送る）/ any（受け付けられる件へ）
        self.modes: dict[str, set[str]] = defaultdict(set)
        for i in model.issue_cond:
            self.modes[model.sc_msg[i].name].add("each")
        for i, msg in model.pol_msg.items():
            self.modes[msg.name].add("each" if model.pol_corr.get(i) else "any")
        self.lines: list[str] = []
        # 反例の要約用に、性質を Python 側でも持つ。条件は (変数, 状態の集合)、Alts はそのどれか（∃）
        # safety: (名前, [同時に成り立ってはならない条件の組…]（多重の集約は件の選び方ごとの組）)
        self.safety: list[tuple[str, list[list[tuple[str, list[str]]]]]] = []
        # liveness: (名前, [(when の Cnf, eventually の Cnf)…]（多重の集約の既定の条件は件ごと）)
        self.liveness: list[tuple[str, list[tuple[Cnf, Cnf]]]] = []
        self.inv_val: dict[str, str] = {}  # 不変条件名 → Quint の val 名
        self.inv_aggs: dict[str, list[str]] = {}  # 不変条件名 → 条件に出てくる集約（check.json の件数の表示）
        # 到達確認: (val 名, 表示, 使っている不変条件, 条件の Cnf)
        self.reach: list[tuple[str, str, list[str], Cnf]] = []

    def _fused_only(self) -> set[str]:
        """人の操作（環境の一手）だけが出すメッセージの inbox 上の名前。POLICY・タイマー・人でない actor の
        自発操作も出すメッセージは、それらが送った分の単独の配送が要るので除く。"""
        m = self.m

        def names(msg: Msg, per: bool) -> list[str]:
            agg = msg.key[0]
            if agg in m.multi and per:
                return [self.tag(msg.name, k) for k in range(m.inst[agg])]
            return [msg.name]

        env: set[str] = set()
        other: set[str] = set()
        for i in m.issue_cond:
            (other if m.sc_kind[i] == "auto" else env).update(names(m.sc_msg[i], True))
        for i, msg in m.pol_msg.items():
            other.update(names(msg, bool(m.pol_corr.get(i))))
        return env - other

    @property
    def sys_actions(self) -> list[str]:
        return self.groups["sys"]

    @property
    def env_actions(self) -> list[str]:
        return self.groups["env"]

    @staticmethod
    def items(xs: list[str], indent: str = "    ") -> list[str]:
        """Quint の all / any の要素列（最後だけカンマ無し）。"""
        return [indent + x + ("," if i < len(xs) - 1 else "") for i, x in enumerate(xs)]

    def action(self, name: str, guards: list[str], assigns: dict[str, str], env: bool = False, desc: str = "",
               group: str | None = None, meta: dict | None = None) -> str:
        base, n = name, 1
        while name in self._names:  # 記号違いだけの名前が同じ識別子になったとき
            n += 1
            name = f"{base}_{n}"
        self._names.add(name)
        mt = meta or {}
        if mt.get("kind") in ("deliver", "reject") and not mt.get("fused") and self.fuse:
            self.dspecs[mt["msg"]].append((name, list(guards), dict(assigns), desc, mt))
            if mt["msg"] in self.fused_only:
                return name  # 人の操作の発行とまとめた手（_issue）だけを書き出す
        self.rw[name] = (guard_atoms(guards), write_atoms(assigns, guards))
        self.rearm[name] = rearm_atoms(guards, assigns)
        if self.keep is not None and name not in self.keep:
            return name  # 切り出しで落とした（不変条件に影響しない）
        self.groups[group or ("env" if env else "sys")].append(name)
        self.desc[name] = desc
        self.meta[name] = meta or {}
        self.enabled[name] = qand(guards)
        body = list(guards) + [f"{v}' = {assigns.get(v, v)}" for v in self.vars]
        self.lines += [f"  action {name} = all {{", *self.items(body), "  }", ""]
        return name

    def alts(self, c: dict, tgt: tuple[str, int | None] | None = None) -> list[tuple[str, list[str]]]:
        """条件 {agg, in} → [(状態変数, 状態のリスト)]（どれか 1 つが成り立てばよい）。

        多重の集約: 命令の対象 tgt = (集約, 件) と同じ集約なら対象の件、そうでなければ「ある件が」（∃）。
        agg は states を持つ集約でなければならない。
        """
        agg = c.get("agg")
        if agg not in self.m.stateful:
            print(f"❌ 条件の agg '{agg}' が states を持つ aggregates[] に存在しません", file=sys.stderr)
            raise SystemExit(2)
        states = list(c.get("in") or [])
        if agg in self.m.multi and tgt is not None and tgt[0] == agg and tgt[1] is not None:
            return [(self.m.svar(agg, tgt[1]), states)]
        return [(v, states) for v in self.m.svars(agg)]

    def pred(self, c: dict, tgt: tuple[str, int | None] | None = None) -> Cnf:
        """条件 {agg, in, every?, none?} → Cnf（項をすべて満たす。各項は Alts のどれか）。

        既定は「ある件が」（1 項・命令の対象と同じ集約なら対象の件）。every / none は対象の件も含めた
        すべての件について 1 項ずつ（none は取りうる値の補集合を in と読む）。1 件の集約では 1 項。
        """
        if not quant(c):
            return [self.alts(c, tgt)]
        self.alts(c)  # 集約の存在確認（無ければ exit 2）
        states = self.m.eff_states(c)
        return [[(v, states)] for v in self.m.svars(c["agg"])]

    @staticmethod
    def one(var: str, states: list[str]) -> str:
        return "(" + " or ".join(f"{var} == {qstr(s)}" for s in states) + ")" if states else "false"

    def anyof(self, alts: list[tuple[str, list[str]]]) -> str:
        parts = [self.one(v, s) for v, s in alts]
        return parts[0] if len(parts) == 1 else "(" + " or ".join(parts) + ")"

    def allof(self, cnf: Cnf) -> str:
        parts = [self.anyof(a) for a in cnf]
        return parts[0] if len(parts) == 1 else "(" + " and ".join(parts) + ")"

    def cond(self, c: dict, tgt: tuple[str, int | None] | None = None) -> str:
        return self.allof(self.pred(c, tgt))

    def live_atom(self, var: str, x: str) -> bool:
        """切り出しで残す原子か（切り出さないときは常に真）。"""
        return self.atoms is None or (var, x) in self.atoms

    def tag(self, x: str, i: int | None) -> str:
        """件の番号を付けた名前（メッセージ・札・覚える EVT）。"""
        return x if i is None else f"{x}/{i}"

    def emit(self, evts: list[str], pend_base: str = "pend", src: tuple[str, int] | None = None) -> dict[str, str]:
        """EVT の発行: 覚える EVT を emitted に足し、取り消すタイマーの札を除き、起点にする POLICY の札を入れる。

        src = (多重の集約, 件) のとき、覚える EVT と、その集約に向く POLICY の札に件の番号を付ける。
        """
        m = self.m
        out: dict[str, str] = {}
        evts = uniq(evts)
        k = src[1] if src else None
        tracked = [t for t in (self.tag(e, k) for e in evts if e in m.tracked_evts) if self.live_atom("emitted", t)]
        if tracked:
            out["emitted"] = f"emitted.union({qset(tracked)})"
        cancel: set[str] = set()
        for e in evts:
            for t in m.pend_cancels.get(e, []):
                corr = m.tok_corr.get(t)
                if corr and src and corr == src[0]:
                    cancel.add(self.tag(t, k))  # 同じ件の札だけを取り消す
                elif corr:
                    cancel.update(self.tag(t, j) for j in range(m.inst[corr]))  # 別の集約から: すべての件
                else:
                    cancel.add(t)
        arm = {self.tag(t, k) if src and m.tok_corr.get(t) == src[0] else t
               for e in evts for t in m.pend_triggers.get(e, [])}
        cancel = {t for t in cancel if self.live_atom("pend", t)}
        arm = {t for t in arm if self.live_atom("pend", t)}
        pend = pend_base
        if cancel:
            pend = f"{pend}.exclude({qset(cancel)})"
        if arm:
            pend = f"{pend}.union({qset(arm)})"
        if pend != "pend":
            out["pend"] = pend
        return out

    def variants(self, msg: Msg) -> list[tuple[str, int | str | None, str]]:
        """メッセージの inbox 上の名前: [(名前, 件 / "any" / None, 表示)]。

        1 件の集約は (名前, None)。多重の集約は、件を決めて送る出し手（人の操作・相関する POLICY）があれば
        件ごとの `名前/i`、件を引き継げない POLICY があれば「受け付けられる件へ」の `名前`（"any"）。
        """
        agg = msg.key[0]
        if agg not in self.m.multi:
            return [(msg.name, None, msg.label)]
        modes = self.modes.get(msg.name) or {"each"}
        rest = msg.label[len(agg) + 1:] if msg.label.startswith(f"{agg}.") else msg.label
        out: list[tuple[str, int | str | None, str]] = []
        if "each" in modes:
            out += [(f"{msg.name}/{i}", i, f"{agg}#{i}.{rest}") for i in range(self.m.inst[agg])]
        if "any" in modes:
            out.append((msg.name, "any", f"{msg.label}（{agg} のうち受け付けられる件へ）"))
        return out

    def delivery(self, msg: Msg) -> None:
        m = self.m
        agg_name, cmd = msg.key
        base = f"{ident(agg_name or '_')}_{ident(cmd)}" + (f"_v{msg.index + 1}" if msg.index else "")
        for c in msg.reqs:
            m.check_states(f"{msg.base} の requires", c)
        multi = agg_name in m.multi
        for inbox, which, lab in self.variants(msg):
            self.inbox_info[inbox] = (msg, which)
            self.inbox_label[inbox] = lab
            consume = {} if m.duplicates else {"inbox": f"inbox.exclude({qset([inbox])})"}
            guard_in = f"inbox.contains({qstr(inbox)})"
            targets = list(range(m.inst[agg_name])) if which == "any" else [which]
            vbase = base if not multi else f"{base}_a" if which == "any" else f"{base}_n{which}"
            accepts: list[list[str]] = []
            moves: list[list[str]] = []
            for i in targets:
                a, mv = self._deliver(msg, i, inbox, consume, lab, vbase if which != "any" else f"{vbase}{i}")
                accepts += a
                moves += mv
            acc = qor([qand(g) for g in accepts])
            self.accept[inbox] = acc
            self.progress[inbox] = qor([qand(g) for g in moves])
            if acc != "true":
                # 現在状態から遷移できない、前提を満たさない、どの分岐の前提も満たさない → 拒否
                self.action(f"reject_{vbase}", [guard_in, f"not({acc})"], consume,
                            desc=f"{sp(lab)}を拒否", meta={"kind": "reject", "msg": inbox})

    def _deliver(self, msg: Msg, i: int | None, inbox: str, consume: dict[str, str], lab: str,
                 base: str) -> tuple[list[list[str]], list[list[str]]]:
        """件 i（1 件の集約は None）への配送のアクション。(受け付ける条件の組, 状態が変わる条件の組)。"""
        m = self.m
        guard_in = f"inbox.contains({qstr(inbox)})"
        agg_name, _ = msg.key
        trs = m.transitions(msg.key)
        tgt = (agg_name, i)
        req = [self.cond(c, tgt) for c in msg.reqs]
        stv = m.svar(agg_name, i) if agg_name in m.stateful else None
        shown = m.var_label(stv) if stv else agg_name
        src = (agg_name, i) if agg_name in m.multi else None
        accepts: list[list[str]] = []
        moves: list[list[str]] = []
        if trs and stv:
            outs, noops = m.evt_plan(msg.key)
            for k, (frm, tos) in enumerate(trs):
                for ti, to in enumerate(tos):
                    alts = outs[(k, ti)]
                    for ai, (evts, breq) in enumerate(alts):
                        g = [f"{stv} == {qstr(frm)}"] + req + [self.cond(c, tgt) for c in breq]
                        accepts.append(g)
                        if to != frm:
                            moves.append(g)
                        self.action(
                            f"deliver_{base}_{k}_{ti}" + (f"_{ai}" if len(alts) > 1 else ""),
                            [guard_in] + g,
                            {**consume, stv: qstr(to), **self.emit(evts, src=src)},
                            desc=f"{sp(lab)}を配送 → {shown}: {frm} → {to}" + (f"（{', '.join(evts)}）" if evts else ""),
                            meta={"kind": "deliver", "msg": inbox, "var": stv, "from": frm, "to": to,
                                  "evts": evts},
                        )
            froms = uniq(f for f, _ in trs)
            in_froms = "(" + " or ".join(f"{stv} == {qstr(f)}" for f in froms) + ")"
            # 状態不変で EVT だけ発生する分岐（例: 条件未達で確定しない）
            for ei, (evts, breq) in enumerate(noops):
                g = [in_froms] + req + [self.cond(c, tgt) for c in breq]
                accepts.append(g)
                self.action(
                    f"deliver_{base}_noop_{ei}", [guard_in] + g, {**consume, **self.emit(evts, src=src)},
                    desc=f"{sp(lab)}を配送 → {shown} は状態そのまま（{', '.join(evts)}）",
                    meta={"kind": "deliver", "msg": inbox, "var": stv, "evts": evts},
                )
        else:
            # 遷移を持たない CMD（属性変更・副作用）: 状態不変で EVT を発行
            single, brs = m.branches(msg.key)
            if brs:
                m._lint_branch_requires(msg.key, brs)
            choices = [(uniq(single + [e]), r) for e, _, r in brs] or [(single, [])]
            for ci, (evts, breq) in enumerate(choices):
                g = req + [self.cond(c, tgt) for c in breq]
                accepts.append(g)
                self.action(f"deliver_{base}_{ci}", [guard_in] + g, {**consume, **self.emit(evts, src=src)},
                            desc=f"{sp(lab)}を配送" + (f"（{', '.join(evts)}）" if evts else ""),
                            meta={"kind": "deliver", "msg": inbox, "evts": evts})
        return accepts, moves

    def policy_fire(self, i: int, p: dict) -> None:
        """発火に要る札が pend にすべて揃えば発火し、札を取り除く（2 周目にも発火する）。

        タイマーは、送るメッセージが受け付けられるときだけ満了する（それまで保留）。
        件を引き継ぐ POLICY（多重の集約の EVT → 同じ集約の CMD）は件ごとに札を持ち、同じ件へ送る。
        """
        m = self.m
        name, toks = m.pol_names[i], m.pend_tokens[i]
        if not toks:
            return
        corr = m.pol_corr.get(i)
        for k in (range(m.inst[corr]) if corr else [None]):
            self._fire(i, p, name, toks, k)

    def _fire(self, i: int, p: dict, name: str, toks: list[str], k: int | None) -> None:
        m = self.m
        timer = m.timers.get(i)
        msg = m.pol_msg.get(i)
        toks = [self.tag(t, k) for t in toks]
        suffix = "" if k is None else f"_n{k}"
        inbox = self.tag(msg.name, k) if msg else None
        guards = [f"pend.contains({qstr(t)})" for t in toks]
        pend = f"pend.exclude({qset(toks)})"
        again = m.again_token.get(i)
        again = self.tag(again, k) if again else None
        if again and msg:
            pend = f"{pend}.union({qset([again])})"
        assigns = {"pend": pend}
        sends = ""
        if msg:
            if timer is not None and self.accept[inbox] != "true":
                guards.append(self.accept[inbox])
            assigns["inbox"] = f"inbox.union({qset([inbox])})"
            sends = f" → {sp(self.inbox_label.get(inbox, msg.label))}を送る"
        elif p.get("evt"):  # cmd の無い自動処理が evt だけを持つ
            assigns.update(self.emit([p["evt"]], pend_base=pend))
            sends = f"（{p['evt']}）"
        who = name if k is None else f"{name}（{m.pol_corr[i]}#{k}）"
        what = f"タイマー {who}（{timer.get('after') or '時間'}）が満了" if timer is not None else f"自動処理 {sp(who)}が発火"
        fired = self.action(f"fire_{ident(name)}{suffix}", guards, assigns, desc=what + sends,
                            meta={"kind": "fire", "policy": name, "msg": inbox})
        if timer is not None:
            self.timer_acts.add(fired)
        if again and msg:
            self.timer_acts.add(f"again_{ident(name)}{suffix}")
            self.action(f"again_{ident(name)}{suffix}",
                        [f"pend.contains({qstr(again)})", f"not(inbox.contains({qstr(inbox)}))", self.progress[inbox]],
                        {"inbox": f"inbox.union({qset([inbox])})"},
                        desc=f"タイマー {who} が再び満了（repeat）{sends}",
                        meta={"kind": "again", "policy": name, "msg": inbox})

    def issue_guard(self, i: int, k: int | None) -> str:
        """シナリオ i を件 k（1 件の集約へは None）に出せる条件（発行条件の EVT）。"""
        m = self.m
        groups = m.issue_groups.get(i)
        if groups is None:
            return "true"
        tgt = m.key(m.scenarios[i])[0]

        def seen(e: str) -> list[str]:
            srcs = m.evt_src.get(e) or {None}
            parts = [f"emitted.contains({qstr(e)})"] if any(s not in m.multi for s in srcs) else []
            for s in sorted(x for x in srcs if x in m.multi):
                ks = [k] if s == tgt and k is not None else range(m.inst[s])
                parts += [f"emitted.contains({qstr(self.tag(e, j))})" for j in ks]
            return parts

        conds = sorted({"(" + " or ".join(x for e in g for x in seen(e)) + ")" for g in groups})
        return conds[0] if len(conds) == 1 else "(" + " or ".join(conds) + ")"

    def issues(self) -> None:
        m = self.m
        for i in m.issue_cond:
            sc = m.scenarios[i]
            msg = m.sc_msg[i]
            agg = msg.key[0]
            for k in (range(m.inst[agg]) if agg in m.multi else [None]):
                self._issue(i, sc, msg, k)

    def _issue(self, i: int, sc: dict, msg: Msg, k: int | None) -> None:
        m = self.m
        kind = m.sc_kind[i]
        cond = self.issue_guard(i, k)
        inbox = self.tag(msg.name, k)
        suffix = "" if k is None else f"_n{k}"
        shown = msg.base if k is None else self.inbox_label.get(inbox, msg.base)
        guards = ([] if cond == "true" else [cond]) + [f"not(inbox.contains({qstr(inbox)}))"]
        desc = f"{sc.get('actor') or '利用者'} が「{sc.get('name')}」（{shown}）を出す"
        send = {"inbox": f"inbox.union({qset([inbox])})"}
        meta = {"kind": "issue", "msg": inbox, "scenario": sc.get("name")}
        if kind == "auto":
            names = [self.action(f"issue_{i}_{ident(sc['cmd'])}{suffix}", guards, send, desc=desc, group="auto_step",
                                 meta=meta)]
            tag = self.tag(f"S{i}", k)
            live = guards + [f"not(autoRan.contains({qstr(tag)}))"]
            if self.accept[inbox] != "true":
                live.append(self.accept[inbox])
            names.append(self.action(f"auto_{i}_{ident(sc['cmd'])}{suffix}", live,
                                     {**send, "autoRan": f"autoRan.union({qset([tag])})"},
                                     desc=desc + "（人でない actor・いずれ必ず起きる扱い）", group="auto_live",
                                     meta={**meta, "kind": "auto"}))
        elif self.fuse:
            # 人の操作の発行と配送を 1 手にまとめる（配送待ちに置かない）。配送・拒否の手ごとに 1 つ
            names = []
            guard_in = f"inbox.contains({qstr(inbox)})"
            lab = sp(self.inbox_label.get(inbox, msg.label))
            for dname, dg, da, ddesc, dmeta in self.dspecs.get(inbox, []):
                if m.fuse_mode == "exact" and dmeta.get("kind") == "reject":
                    continue  # 出してすぐ拒否される手は何も変えない（autoRan は自発操作が無いので常に空）
                g = guards + [x for x in dg if x != guard_in]
                a = {k: v for k, v in da.items() if k != "inbox"}
                a["autoRan"] = "Set()"
                rest = ddesc[len(lab) + 1:] if ddesc.startswith(lab + "を") else ddesc
                names.append(self.action(f"issue_{i}{suffix}__{dname}", g, a, env=True,
                                         desc=f"{desc} → すぐ{rest}",
                                         meta={**dmeta, "fused": True, "scenario": sc.get("name")}))
        else:
            # 人の操作は liveness の「人の操作のあいだ」を区切る（autoRan を数え直す）
            names = [self.action(f"issue_{i}_{ident(sc['cmd'])}{suffix}", guards, {**send, "autoRan": "Set()"},
                                 env=True, desc=desc, meta=meta)]
        if any(n in self.desc for n in names):  # 切り出しで落としたシナリオは数えない
            self.issue_desc.setdefault(inbox, desc)

    def never_combos(self, conds: list[dict]) -> list[list[tuple[str, list[str]]]]:
        """safety の never → 同時に成り立ってはならない条件の組の一覧（どれか 1 組でも成り立てば違反）。

        1 件の集約の条件はその 1 件に。多重の集約の条件は件を 1 つずつ選び、同じ集約の条件が 2 つあれば
        別々の件を選ぶ（例: Booking を 2 回書くと「2 件が同時に」）。件数より多ければ組は無い（決して破れない）。
        """
        m = self.m
        for c in conds:
            self.alts(c)  # 集約の存在確認（無ければ exit 2）
        slots: dict[str, list[int]] = defaultdict(list)  # 多重の集約 → 条件の位置
        for j, c in enumerate(conds):
            if c.get("agg") in m.multi and not quant(c):  # every / none は件を選ばず、すべての件の条件
                slots[c["agg"]].append(j)
        choices = [[dict(zip(idx, perm)) for perm in permutations(range(m.inst[agg]), len(idx))]
                   for agg, idx in slots.items()]
        out: list[list[tuple[str, list[str]]]] = []
        seen: set = set()
        for pick in product(*choices):
            chosen = {j: i for part in pick for j, i in part.items()}
            combo = [atom for j, c in enumerate(conds)
                     for atom in ([cl[0] for cl in self.pred(c)] if quant(c)
                                  else [(m.svar(c["agg"], chosen.get(j)), list(c.get("in") or []))])]
            sig = tuple(sorted((v, tuple(st)) for v, st in combo))
            if sig not in seen:  # 件を入れ替えただけの同じ組は 1 つに
                seen.add(sig)
                out.append(combo)
        return out

    def live_pairs(self, when: dict, ev: dict) -> list[tuple[Cnf, Cnf]]:
        """liveness → [(when の Cnf, eventually の Cnf)]。when が多重の集約（既定の「ある件が」）なら件ごとに、
        eventually は同じ集約なら同じ件、別の多重の集約なら「ある件が」。every / none はすべての件の条件。"""
        m = self.m
        wagg = when.get("agg")
        self.alts(ev)  # 集約の存在確認
        if wagg in m.multi and not quant(when):
            return [([self.alts(when, (wagg, i))], self.pred(ev, (wagg, i))) for i in range(m.inst[wagg])]
        return [(self.pred(when), self.pred(ev))]

    def build(self, loop: bool = True) -> str:
        """loop: 止まらない自動処理の検査用の写し（DmlLoop）も書き出すか。"""
        m = self.m
        for msg in m.msgs:
            self.delivery(msg)
        for i, p in enumerate(m.policies):
            self.policy_fire(i, p)
        self.issues()

        g = self.groups
        step_acts = g["sys"] + g["env"] + g["auto_step"]
        live_sys = g["sys"] + g["auto_live"]
        # liveness の順序（既定 stepLive）: 人でない actor の自発操作だけを先に行い、配送・POLICY の発火・
        # タイマーの満了・人の操作は順不同（配送の前に人が割り込む競合・期限より先に人が動く経路も探索する）。
        # --instant-first（stepInstant）: 即時の配送・発火も人の操作より先に済ませる（状態は減るが競合は見ない）
        inst = [n for n in live_sys if n not in self.timer_acts]
        later = [n for n in g["sys"] if n in self.timer_acts]
        # 人でない actor の自発操作は、出してから配送されるまでを人の操作より先に済ませる（S3-#10: 月を開く
        # 定時バッチの配送が、注文 1 件の処理の後ろに回る経路を反例にしない）
        auto_msgs = {self.meta[n].get("msg") for n in g["auto_live"]}
        first = g["auto_live"] + [n for n in g["sys"] if self.meta[n].get("kind") in ("deliver", "reject")
                                  and self.meta[n].get("msg") in auto_msgs]
        rest_live = [n for n in g["sys"] if n not in first] + g["env"]
        unchanged = ", ".join(f"{v}' = {v}" for v in self.vars)

        def head(module: str, extra_vars: list[str], extra_init: list[str]) -> list[str]:
            """モジュールの前半（変数・init・アクション・優先スケジューラの部品）。"""
            h = [f"module {module} {{"]
            h += [f"  var {v}: str" for v in self.svars]
            h += ["  var emitted: Set[str]", "  var inbox: Set[str]", "  var pend: Set[str]", "  var autoRan: Set[str]",
                  *extra_vars, ""]
            init = [f"{v}' = {qstr(m.initial(a))}" for n, a in m.stateful.items() for v in m.svars(n)]
            init += ["emitted' = Set()", "inbox' = Set()", "pend' = Set()", "autoRan' = Set()", *extra_init]
            h += ["  action init = all {", *self.items(init), "  }", ""]
            h += self.lines
            h += [f"  val en_{n} = {self.enabled[n]}" for n in step_acts + g["auto_live"]]
            sys_en = qor([f"en_{n}" for n in live_sys])
            inst_en = qor([f"en_{n}" for n in inst])
            env_en = qor([f"en_{n}" for n in g["env"]])
            auto_en = qor([f"en_{n}" for n in first])
            return h + [f"  val sysEnabled = {sys_en}", f"  val instEnabled = {inst_en}", f"  val autoEnabled = {auto_en}",
                        f"  val envEnabled = {env_en}"]

        def scheduler(name: str, sys_extra: str = "", other_extra: str = "") -> list[str]:
            """優先スケジューラ（システム遷移 → 利用者操作 → 停止）。extra は各枝に足す代入。"""
            # アクションが無い側も、すべての変数に代入する形にする（Quint は枝ごとに代入の過不足を調べる）
            none = f"all {{ false, {unchanged} }}"
            sys_step = "any { " + ", ".join(live_sys) + " }" if live_sys else none
            env_step = "any { " + ", ".join(g["env"]) + " }" if g["env"] else none
            return [
                f"  action {name} = any {{",
                f"    all {{ sysEnabled, {sys_step}{sys_extra} }},",
                f"    all {{ not(sysEnabled), envEnabled, {env_step}{other_extra} }},",
                f"    all {{ not(sysEnabled), not(envEnabled), {unchanged}{other_extra} }}",
                "  }",
                "",
            ]

        out = ["// 自動生成: scripts/dml_to_quint.py（手で編集しない）"]
        if self.slice_info:
            out.append(f"// {self.slice_info['text']}（不変条件に影響しないアクションを除いた写し）")
        out += head(MODULE, [], [])
        # アクションが 1 つも無いモデルでも変数を代入する（Quint は代入の無い遷移を受け付けない）
        out += ["  action step = any {", *self.items(step_acts or [f"all {{ {unchanged} }}"]), "  }", ""]
        none = f"all {{ false, {unchanged} }}"
        stutter = f"all {{ not(sysEnabled), not(envEnabled), {unchanged} }}"

        def anyof(acts: list[str]) -> str:
            return "any { " + ", ".join(acts) + " }" if acts else none

        # liveness 用（既定）: 人でない actor の自発操作とその配送 → なければ配送・発火・タイマー・人の操作を順不同で →
        # どれもなければ停止
        out += [
            "  action stepLive = any {",
            f"    all {{ autoEnabled, {anyof(first)} }},",
            f"    all {{ not(autoEnabled), {anyof(rest_live)} }},",
            f"    {stutter}",
            "  }",
            "",
        ]
        # liveness 用（--instant-first）: 即時の自動処理と人でない actor の自発操作 → なければ人の操作と
        # タイマー満了を順不同で → どれもなければ停止
        out += [
            "  action stepInstant = any {",
            f"    all {{ instEnabled, {anyof(inst)} }},",
            f"    all {{ not(instEnabled), {anyof(later + g['env'])} }},",
            f"    {stutter}",
            "  }",
            "",
        ]

        safeties, quiets = [], []
        reach: dict[Cond, list[str]] = {}
        for inv in m.invariants:
            raw = inv.get("name") or "Unnamed"
            nm = ident(raw)
            for c in [*(inv.get("never") or []), inv.get("when"), inv.get("eventually")]:
                if isinstance(c, dict):
                    m.check_states(f"不変条件 {raw}", c)
            if inv.get("kind") == "safety":
                conds = [c for c in inv.get("never") or [] if isinstance(c, dict)]
                combos = self.never_combos(conds)
                if len(combos) == 1:
                    body = ", ".join(self.one(v, st) for v, st in combos[0])
                    out.append(f"  val inv_{nm} = not(and {{ {body} }})")
                else:  # 多重の集約: 件の選び方のどれでも、全条件が同時に成り立ってはならない
                    body = qor(["and { " + ", ".join(self.one(v, st) for v, st in cb) + " }" for cb in combos])
                    out.append(f"  val inv_{nm} = not({body})")
                safeties.append(f"inv_{nm}")
                self.inv_val[raw] = f"inv_{nm}"
                self.safety.append((raw, combos))
            elif inv.get("kind") == "liveness":
                pairs = self.live_pairs(inv["when"], inv["eventually"])
                parts = [f"(not({self.allof(w)}) or {self.allof(e)})" for w, e in pairs]
                out.append(f"  val quiet_{nm} = not(sysEnabled) implies "
                           + (parts[0] if len(parts) == 1 else "and { " + ", ".join(parts) + " }"))
                quiets.append(f"quiet_{nm}")
                self.inv_val[raw] = f"quiet_{nm}"
                self.liveness.append((raw, pairs))
                conds = [inv["when"]]  # eventually に届かないことは liveness 自体が反例で示す
            else:
                continue
            self.inv_aggs[raw] = uniq(c.get("agg") for c in
                                      [*(inv.get("never") or []), inv.get("when"), inv.get("eventually")]
                                      if isinstance(c, dict))
            for c in conds:
                reach.setdefault(norm(c), []).append(raw)
        # 到達確認: 不変条件に出てくる各条件に届くか（届かない条件を含む不変条件は空振り）
        for ri, ((agg, states, q), users) in enumerate(reach.items()):
            c = {"agg": agg, "in": list(states), **({q: True} if q else {})}
            out.append(f"  val unreach_{ri} = not({self.cond(c)})")
            n = self.m.inst[agg]
            if n > 1 and q == "every":
                shown = f"{agg}（{n} 件すべて）が {' / '.join(states)}"
            elif n > 1 and q == "none":
                shown = f"{agg}（{n} 件のどれも）が {' / '.join(states)} でない"
            elif n > 1:
                shown = f"{agg}（{n} 件のどれか）が {' / '.join(states)}"
            else:
                shown = cond_phrase(c, 1)
            self.reach.append((f"unreach_{ri}", shown, users, self.pred(c)))
        out.append("  val allInvariants = " + ("and { " + ", ".join(safeties) + " }" if safeties else "true"))
        out.append("  val allQuiescent = " + ("and { " + ", ".join(quiets) + " }" if quiets else "true"))
        out += ["}", ""]
        if not loop:
            return "\n".join(out)

        # 止まらない自動処理（輪）の検査用の写し。trail は「最後の利用者操作のあと、システム側の遷移だけで
        # 通ってきた状態」。そこへ戻ってきたら、配送・発火だけで同じ状態を回り続けられる（静止しない）
        cur = "(" + ", ".join(self.vars) + ")"
        ttype = "(" + ", ".join(["str"] * len(self.svars) + ["Set[str]"] * 4) + ")"
        out += head(LOOP_MODULE, [f"  var trail: Set[{ttype}]"], ["trail' = Set()"])
        out += scheduler("stepLoop", f", trail' = trail.union(Set({cur}))", ", trail' = Set()")
        out += [f"  val noSysLoop = not(trail.contains({cur}))", "}", ""]
        return "\n".join(out)


def build(dml: dict, duplicates: bool = False, fuse: bool | None = None) -> tuple[str, Gen]:
    gen = Gen(Model(dml, duplicates, fuse))
    return gen.build(), gen


def generate(dml: dict, duplicates: bool = False, fuse: bool | None = None) -> str:
    return build(dml, duplicates, fuse)[0]


def find_quint() -> list[str] | None:
    env = os.environ.get("QUINT_BIN")
    if env:
        # TLC / Apalache は cwd を dist/verify/ に移して起動するので、相対パスは呼び出し時点で絶対化する
        return [os.path.abspath(shutil.which(env) or env)]
    exe = shutil.which("quint")
    return [exe] if exe else None


def load_dml(path: Path) -> dict:
    """空ファイル・非 dict は {}、YAML 構文エラーは dmlctl と同様に exit 2。"""
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        print(f"❌ YAML 解析失敗: {e}", file=sys.stderr)
        raise SystemExit(2)
    return loaded if isinstance(loaded, dict) else {}


# ---------------------------------------------------------------------------
# TLC（quint verify --backend=tlc）の実行と出力の解析
# ---------------------------------------------------------------------------

@dataclass
class TlcResult:
    status: str  # ok（網羅して違反なし）/ violation / timeout / error
    elapsed: float
    depth: int | None = None  # TLC の幅優先探索の深さ（Progress(N)）
    distinct: int | None = None  # 見つけた状態の数
    trace: list[tuple[str | None, dict[str, str]]] = field(default_factory=list)  # (アクション名, 変数→値)
    loop_to: int | None = None  # liveness の反例でループが戻る先（trace の index）
    log: str = ""

    @property
    def explored_steps(self) -> int | None:
        """打ち切りまでに探索し終えたと言える手数（控えめに見積もる）。

        Progress(N) の N は「いま生成している最も深い段」で、その段は生成の途中（-1）。段は初期状態を
        1 と数える（-1）。さらに複数ワーカーでは 1 つ手前の段の展開が終わっていないことがある（-1）。
        """
        return self.depth - 3 if self.depth and self.depth > 3 else None

    @property
    def trace_steps(self) -> int | None:
        """反例の手数（0 は初期状態で違反）。trace を読み取れなければ None。"""
        return len(self.trace) - 1 if self.trace else None

    @property
    def final(self) -> dict[str, str]:
        return self.trace[-1][1] if self.trace else {}


def parse_tlc(out: str, timed_out: bool, elapsed: float) -> TlcResult:
    depths = re.findall(r"Progress\((\d+)\)", out)
    distincts = re.findall(r"([\d,]+) distinct states? found", out)
    res = TlcResult(
        status="error", elapsed=elapsed, log=out,
        depth=int(depths[-1]) if depths else None,
        distinct=int(distincts[-1].replace(",", "")) if distincts else None,
    )
    if re.search(r"(Invariant|Temporal property) \S+ (is|was) violated", out):
        res.status = "violation"
        cur: dict[str, str] | None = None
        var = None
        lines = out.splitlines()
        init_at = next((i for i, ln in enumerate(lines) if "violated by the initial state" in ln), None)
        if init_at is not None:  # 初期状態で違反（State 行が無く、変数が "x = v" で並ぶ）
            cur = {}
            res.trace.append((None, cur))
            for ln in lines[init_at + 1:]:
                m = re.match(r"(?:/\\ )?(\w+) = (.*)$", ln)
                if not m:
                    break
                cur[m.group(1)] = m.group(2)
            lines = []
        for line in lines:
            m = re.match(r"State (\d+): (<(\S+)|Stuttering)", line)
            if m:
                if m.group(2) == "Stuttering":
                    res.loop_to = max(len(res.trace) - 1, 0)
                    break
                act = m.group(3)
                cur = {}
                res.trace.append((None if act == "Initial" else act, cur))
                var = None
                continue
            m = re.match(r"Back to state (\d+)", line)
            if m:
                res.loop_to = int(m.group(1)) - 1
                break
            m = re.match(r"/\\ (\w+) = (.*)$", line)
            if m and cur is not None:
                var = m.group(1)
                cur[var] = m.group(2)
            elif cur is not None and var and line.startswith(" "):
                cur[var] += " " + line.strip()
            elif not line.strip():
                var = None
    elif "Model checking completed. No error has been found." in out:
        res.status = "ok"
    elif timed_out:
        res.status = "timeout"
    return res


def _text(v: str | bytes | None) -> str:
    """TimeoutExpired.stdout は text=True でも bytes のことがある。"""
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v or ""


def stop_group(proc: subprocess.Popen, grace: float = 10) -> str | None:
    """プロセスグループ（quint・Apalache・TLC の JVM）を SIGTERM → SIGKILL で止め、残りの出力を返す。

    グループの外に逃げた孫がパイプを握り続けると出力を読み切れないので、そのときは None。
    """
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):  # macOS は回収待ちだけのグループに EPERM を返す
            pass
        try:
            out, _ = proc.communicate(timeout=grace)
            return out
        except subprocess.TimeoutExpired:
            continue
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def verify_cmd(quint: list[str], qnt: Path, invariant: str, step: str, *extra: str,
               main: str = MODULE) -> tuple[list[str], Path]:
    """`quint verify` のコマンドと cwd。cwd を出力先にして、Apalache の作業フォルダ _apalache-out/ を
    dist/ の下に閉じ込める（そのため .qnt は絶対パスで渡す）。

    Apalache のサーバーは空いているポートで起動させる。既定の 8822 のままだと、検査を 2 つ同時に走らせた
    とき（別のモデル・別の端末）に後から来たほうが「Address already in use」で失敗する。
    """
    path = qnt.resolve()
    cmd = quint + ["verify", str(path), f"--main={main}", f"--invariant={invariant}", f"--step={step}",
                   f"--server-endpoint=localhost:{free_port()}", *extra]
    return cmd, path.parent


def run_tlc(quint: list[str], qnt: Path, invariant: str, step: str, timeout: int,
            grace: float = 10, main: str = MODULE) -> TlcResult:
    """TLC を 1 回走らせる。timeout 秒で打ち切る（子の Apalache / TLC の JVM ごと止める）。

    子は別セッションで起動するので端末の Ctrl-C が届かない。中断・例外のときも finally でグループごと止める。
    """
    cmd, cwd = verify_cmd(quint, qnt, invariant, step, "--backend=tlc", main=main)
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, start_new_session=True)
    timed_out = False
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        timed_out = True
        partial = _text(e.stdout)
        rest = stop_group(proc, grace)
        out = rest if rest is not None else partial
    finally:
        if proc.poll() is None:  # Ctrl-C などで抜けるとき、JVM を残さない
            stop_group(proc, grace)
        if proc.stdout and not proc.stdout.closed:  # 孫がパイプを握ったまま読み切れなかったとき
            proc.stdout.close()
    return parse_tlc(out, timed_out, time.monotonic() - t0)




def strval(v: str | None) -> str:
    return (v or "").strip().strip('"')


def holds(state: dict[str, str], cond: tuple[str, list[str]]) -> bool:
    var, states = cond
    return strval(state.get(var)) in states


def holds_any(state: dict[str, str], alts: Alts) -> bool:
    return any(holds(state, c) for c in alts)


def holds_all(state: dict[str, str], cnf: Cnf) -> bool:
    return all(holds_any(state, a) for a in cnf)


def members(v: str | None) -> list[str]:
    """TLC の集合の表記 `{"a", "b"}` から要素を取り出す。"""
    return re.findall(r'"([^"]*)"', v or "")


def reject_reasons(msg: Msg | None, state: dict[str, str], gen: Gen, which: int | str | None = None) -> list[str]:
    """メッセージが拒否された理由（満たされなかった遷移元・前提）を、拒否の直前の状態から言葉にする。

    which: 多重の集約に向くメッセージの件（"any" は受け付けられる件へ。どの件も受け付けなかった）。
    """
    if msg is None:
        return []
    m = gen.m
    agg, _ = msg.key
    tgt = (agg, which if isinstance(which, int) else None)

    def now(alts: Alts) -> str:
        if len(alts) == 1:
            return strval(state.get(alts[0][0]))
        return "・".join(f"{m.var_label(v)} {strval(state.get(v))}" for v, _ in alts)

    out: list[str] = []
    trs = m.transitions(msg.key)
    if trs and agg in m.stateful:
        froms = uniq(f for f, _ in trs)
        alts = [(m.svar(agg, tgt[1]), froms)] if tgt[1] is not None else [(v, froms) for v in m.svars(agg)]
        if not holds_any(state, alts):
            who = f"{agg} が" if agg not in m.multi else f"{m.var_label(alts[0][0])} が" if len(alts) == 1 else f"どの {agg} も"
            out.append(f"{who} {' / '.join(froms)} でない（いま {now(alts)}）")
    for c in msg.reqs:
        cnf = gen.pred(c, tgt)
        if holds_all(state, cnf):
            continue
        q = quant(c)
        if q and c["agg"] in m.multi:  # すべての件の条件: 満たさない件と、全件のいまの状態を出す
            allv = [a for cl in cnf for a in cl]
            bad = "・".join(m.var_label(v) for v, st in allv if not holds(state, (v, st)))
            shown = " / ".join(c.get("in") or [])
            what = f"{bad} が {shown} にある" if q == "none" else f"{bad} が {shown} でない"
            out.append(f"前提 requires「{cond_phrase(c, m.inst[c['agg']])}」: {what}（いま {now(allv)}）")
        elif q == "none":
            out.append(f"前提 requires: {c['agg']} が {' / '.join(c.get('in') or [])} にある（いま {now(cnf[0])}）")
        else:
            alts = cnf[0]
            who = f"{c['agg']} が" if c["agg"] not in m.multi else \
                f"{m.var_label(alts[0][0])} が" if len(alts) == 1 else f"どの {c['agg']} も"
            out.append(f"前提 requires: {who} {' / '.join(alts[0][1])} でない（いま {now(alts)}）")
    if not out:
        _, brs = m.branches(msg.key)
        if brs and all(r for *_, r in brs) and \
                not any(all(holds_all(state, gen.pred(c, tgt)) for c in r) for *_, r in brs):
            out.append("どの分岐の前提（brs[].requires）も満たさない")
    return out


def inbox_reasons(name: str | None, state: dict[str, str], gen: Gen) -> list[str]:
    """inbox 上の名前のメッセージが拒否された理由。"""
    msg, which = gen.inbox_info.get(name or "", (gen.by_name.get(name or ""), None))
    return reject_reasons(msg, state, gen, which)


def _tokens_of(evts: list[str], gen: Gen) -> set[str]:
    return {t for e in evts for t in gen.m.pend_triggers.get(e, []) if gen.live_atom("pend", t)}


def explain(prev: dict[str, str], st: dict[str, str], gen: Gen) -> tuple[str, bool]:
    """アクション名が出ない遷移（優先スケジューラ上）を、前後の状態の差から言葉にする。

    (説明, 説明に状態の変化を含めたか)。
    """
    def diff(var: str) -> tuple[list[str], list[str]]:
        a, b = members(prev.get(var)), members(st.get(var))
        return [x for x in b if x not in a], [x for x in a if x not in b]

    sent, gone = diff("inbox")
    armed, removed = diff("pend")
    ran, _ = diff("autoRan")
    changes = {v: (strval(prev.get(v)), strval(val)) for v, val in st.items()
               if v.startswith("st_") and strval(prev.get(v)) != strval(val)}
    if gone:
        name = gone[0]
        label = gen.inbox_label.get(name, name)
        cands = [(n, mt) for n, mt in gen.meta.items() if mt.get("kind") == "deliver" and mt.get("msg") == name
                 and not mt.get("fused")]
        if changes:
            hits = [(n, mt) for n, mt in cands if mt.get("var") in changes
                    and (mt.get("from"), mt.get("to")) == changes[mt["var"]]]
        else:
            if inbox_reasons(name, prev, gen):
                return f"{sp(label)}を拒否 — " + "、".join(inbox_reasons(name, prev, gen)), False
            hits = [(n, mt) for n, mt in cands if "to" not in mt]
        have = {re.sub(r"/\d+$", "", t) for t in set(armed) | set(members(prev.get("pend")))}  # 件の番号は外して比べる
        narrowed = [(n, mt) for n, mt in hits if _tokens_of(mt.get("evts") or [], gen) <= have]
        hits = narrowed or hits
        if hits:
            return gen.desc[hits[0][0]], bool(changes)
        return f"{sp(label)}を配送", False
    if not sent:  # 人の操作の発行と配送をまとめた手（配送待ちを通らない）
        fused = [(n, mt) for n, mt in gen.meta.items() if mt.get("fused") and mt.get("kind") == "deliver"]
        added, _ = diff("emitted")
        if changes:
            hits = [n for n, mt in fused if mt.get("var") in changes
                    and (mt.get("from"), mt.get("to")) == changes[mt["var"]]]
        elif added or armed:
            hits = [n for n, mt in fused if "to" not in mt and mt.get("evts")
                    and {re.sub(r"/\d+$", "", e) for e in added} <= set(mt["evts"])
                    and {re.sub(r"/\d+$", "", t) for t in armed} <= _tokens_of(mt["evts"], gen)]
        else:
            hits = []
        if hits:
            return gen.desc[hits[0]], bool(changes)
    pols = uniq(re.split(r"[@~/]", t)[0] for t in removed)
    if pols:
        fires = [n for n, mt in gen.meta.items() if mt.get("kind") == "fire" and mt.get("policy") in pols]
        # 件ごとの発火（多重の集約）は、送ったメッセージで絞る
        fires = [n for n in fires if gen.meta[n].get("msg") in sent] or fires
        if fires:
            return "、".join(gen.desc[n] for n in fires), False
        return f"自動処理 {', '.join(pols)} が発火" + (f" → {', '.join(sent)} を送る" if sent else ""), False
    if sent:
        name = sent[0]
        if ran:
            autos = [n for n, mt in gen.meta.items() if mt.get("kind") == "auto" and mt.get("msg") == name]
            if autos:
                return gen.desc[autos[0]], False
        if name in gen.issue_desc:
            return "、".join(gen.issue_desc.get(s, f"{s} が出される") for s in sent), False
        agains = [n for n, mt in gen.meta.items() if mt.get("kind") == "again" and mt.get("msg") == name]
        if agains:
            return gen.desc[agains[0]], False
        return f"{name} が出される", False
    return "（変化なし）", False


def describe_trace(res: TlcResult, gen: Gen) -> list[str]:
    """反例を「何が起きて、どの集約の状態がどう変わったか」の手順に直す。"""
    lines: list[str] = []
    for i, ((_, prev), (act, st)) in enumerate(zip(res.trace, res.trace[1:]), start=1):
        changes = [f"{gen.m.var_label(v)}: {strval(prev.get(v))} → {strval(val)}"
                   for v, val in st.items() if v.startswith("st_") and strval(prev.get(v)) != strval(val)]
        meta = gen.meta.get(act or "")
        if act in gen.desc:
            what = gen.desc[act]
            shown = (meta or {}).get("kind") == "deliver" and len(changes) <= 1
            if (meta or {}).get("kind") == "reject":
                reasons = inbox_reasons(meta.get("msg"), prev, gen)
                if reasons:
                    what += " — " + "、".join(reasons)
        else:  # 優先スケジューラ上（stepLive / stepLoop）では個々のアクション名が出ない
            what, shown = explain(prev, st, gen)
            shown = shown and len(changes) <= 1
        loop = "  ← ここからループ" if res.loop_to is not None and i == res.loop_to else ""
        lines.append(f"  {i:>2}. {what}{loop}")
        if not shown:  # 配送の説明に状態の変化は書いてある
            lines += [f"        {c}" for c in changes]
    if res.trace:
        pending = members(res.final.get("inbox"))
        if pending:
            lines.append(f"      配送待ち: {', '.join(gen.inbox_label.get(p, p) for p in pending)}")
        if res.loop_to is not None:
            lines.append(f"      （{res.loop_to} 番目の状態に戻って、以降は同じことを繰り返す）")
    return lines


def broken_safety(res: TlcResult, gen: Gen, only: list[str] | None = None) -> list[str]:
    final = res.final
    return [name for name, combos in gen.safety
            if any(conds and all(holds(final, c) for c in conds) for conds in combos) and (only is None or name in only)]


def broken_liveness(res: TlcResult, gen: Gen, only: list[str] | None = None) -> list[str]:
    final = res.final
    return [name for name, pairs in gen.liveness
            if any(holds_all(final, w) and not holds_all(final, e) for w, e in pairs) and (only is None or name in only)]


def report_safety(res: TlcResult, gen: Gen, only: list[str] | None = None) -> list[str]:
    broken = broken_safety(res, gen, only)
    return [f"  破れた不変条件: {', '.join(broken) or '（特定できず）'}"] + describe_trace(res, gen)


def report_quiet(res: TlcResult, gen: Gen, only: list[str] | None = None) -> list[str]:
    broken = broken_liveness(res, gen, only)
    return [
        f"  破れた性質: {', '.join(broken) or '（特定できず）'}",
        "  システム側の配送・自動処理が尽きたのに、結果に届いていない（次の一手が人の操作なら、それを待っているだけの可能性もある）",
    ] + describe_trace(res, gen)


def depth_text(res: TlcResult) -> str:
    if res.explored_steps:
        return f"{res.explored_steps} 手までのすべての経路で違反なし（それより深い経路は未確認）"
    return "探索の深さを確認できず（判定なし）"


FUSE_ASSUMPTION = "人の操作は出した直後に配送される前提（--fuse-human）"


def qualifier(gen: Gen | None) -> str:
    """結果の文言に添える前提（--fuse-human で、まとめると判定が変わりうるのにまとめたとき）。"""
    return f"（{FUSE_ASSUMPTION}）" if gen is not None and gen.m.fuse_mode == "assumed" else ""


def fuse_note(gen: Gen) -> str | None:
    """人の操作の発行と配送をまとめたかを 1 行で（何を見ていないかを読み違えないため）。"""
    mode = gen.m.fuse_mode
    if mode == "exact":
        return ("ℹ 人の操作: 出す手と配送を 1 手にまとめて探索（人でない actor の自発操作が無く --duplicates でもないので、"
                "まとめない場合と判定は同じ。人のメッセージが配送待ちのあいだの割り込みは、割り込みが先に起きて"
                "から人が出す順序と同じ結果になる。--no-fuse で切る）")
    if mode == "assumed":
        return ("⚠ 前提: 人の操作は出した直後に配送される（--fuse-human）。人でない actor の自発操作があるので、"
                "まとめない場合と判定が変わりうる（人の操作が配送待ちのあいだに定時バッチが先に走る順序を見ない）。"
                "「網羅して違反なし」はこの前提つき")
    return None


def verdict(label: str, res: TlcResult, gen: Gen | None = None) -> str:
    n = f"、{res.distinct:,} 状態" if res.distinct else ""
    t = f"{res.elapsed:.0f} 秒"
    q = qualifier(gen)
    if res.status == "ok":
        return f"✅ {label}: 網羅して違反なし{q}（{t}{n}）"
    if res.status == "violation":
        steps = f"{res.trace_steps} 手" if res.trace_steps is not None else "手数は読み取れず"
        return f"❌ {label}: 反例あり（{steps}、{t}）"
    if res.status == "timeout":
        return f"⏱ {label}: 打ち切り — {depth_text(res)}{q}（{t}{n}）"
    return f"⚠ {label}: TLC の実行に失敗"


def diagnose(gen: Gen) -> list[str]:
    """打ち切りのとき、状態を膨らませている要因と減らす手がかり（目安）。"""
    m = gen.m
    env = [(i, m.scenarios[i]) for i in m.issue_cond if m.sc_kind[i] != "auto"]
    always = [sc.get("name") for i, sc in env if m.issue_cond[i] == "true"]
    autos = [m.scenarios[i].get("name") for i in m.issue_cond if m.sc_kind[i] == "auto"]
    combos = 1
    dims = []
    multi = []
    for name, agg in m.stateful.items():
        n = len(set(agg["states"]) | {m.initial(agg)})
        k = m.inst[name]
        combos *= n ** k
        dims.append(f"{name} {n}" + (f"^{k}" if k > 1 else ""))
        if k > 1:
            multi.append((name, n, k))
    split = [msg.label for msg in m.msgs if msg.index]
    lines = [
        "  状態を膨らませている要因（目安）:",
        f"    人・外部の操作（環境の一手。割り込みの組み合わせが増える）: {len(env)} 個"
        + (f"。うち条件なしでいつでも出せる {len(always)} 個（{'、'.join(always[:6])}{' …' if len(always) > 6 else ''}）" if always else ""),
        f"    人でない actor の自発操作: {len(autos)} 個" + (f"（{'、'.join(autos[:6])}）" if autos else ""),
        f"    自動処理 POLICY: {len(m.policies)} 個（うちタイマー {len(m.timers)} 個）、配送されるメッセージ: {len(m.msgs)} 種"
        + (f"（出し手の前提で分けたもの {len(split)} 種）" if split else ""),
        f"    集約の状態の組み合わせ: {' × '.join(dims) or '—'} = {combos:,} 通り",
        *[f"    同時に扱う件数（instances）: {name} {k} 件 — 状態の組み合わせが {n} → {n ** k:,} 通り（{n ** k // n:,} 倍）、"
          f"{name} に向くメッセージ・件を引き継ぐ自動処理の札も {k} 倍" for name, n, k in multi],
        f"    覚える EVT（next の発行条件）: {len(m.tracked_evts)} 個（最大 {2 ** len(m.tracked_evts):,} 通り）",
        "    これに配送待ち（inbox）・発火待ち（pend）の組み合わせが掛かる",
        "  減らす手がかり:",
        "    - 業務上同時には起きない人の操作に、next（先行 EVT）や requires（前提）を書く。いつでも出せる操作が多いほど割り込みが増える",
        "    - 不変条件に関係しない集約・自動処理・操作を外した写し（scratchpad）で検査する",
        "    - 機械的な処理をする人でない actor のシナリオは、POLICY に寄せる（POLICY と同じ CMD なら自動で寄せる）",
        "    - --timeout を延ばす（深さ 1 手ごとに状態数は数倍に増えるので、延ばしても数手しか深くならないことが多い）",
        "    - liveness だけが打ち切りなら --instant-first（即時の配送を人の操作より先に済ませて状態を減らす。"
        "配送中に人の操作が割り込む競合は見なくなる）",
    ]
    if multi:
        lines.append("    - instances を 1 に戻す、または件数を要らない集約から外す（取り合いを見たい集約だけ 2 件にする）")
    if gen.slice_info:  # 切り出した写しの打ち切り: 上の数はモデル全体のもの。残した範囲を出す
        info = gen.slice_info
        timers = [n for n in info["policies"] if n in {m.pol_names[i] for i in m.timers}]
        lines[1:1] = [f"    {info['text']}",
                      f"    残した集約: {'・'.join(info['aggregates']) or '—'}"
                      + (f"（外した集約: {'・'.join(info['dropped_aggregates'])}）" if info["dropped_aggregates"] else ""),
                      f"    残したタイマー: {'・'.join(timers) or 'なし'}"]
    return lines


def liveness_checkable(gen: Gen) -> bool:
    """liveness（静止検査）を回せるか。--duplicates では静止状態が無く必ず通るので、回さずに断る。"""
    if not gen.liveness:
        return False
    if gen.m.duplicates:
        print("⚠ liveness: 未検査（--duplicates ではメッセージが残り続けて静止状態が無く、静止検査は必ず通るため。"
              "liveness は --duplicates なしで検査してください）")
        return False
    return True


def live_step(instant_first: bool) -> str:
    return "stepInstant" if instant_first else "stepLive"


def live_schedule_note(gen: Gen, instant_first: bool) -> str:
    """liveness（静止検査）が探索する順序の前提を 1 行で（何を見ていないかを読み違えないため）。"""
    if not instant_first:
        note = ("ℹ liveness の順序: 配送・自動処理の発火・タイマーの満了・人の操作は順不同（配送の前に人の操作が"
                "割り込む競合も、期限より先に人が動く経路も探索する）")
        if gen.groups["auto_live"]:
            note += "。人でない actor の自発操作は、受け付けられるようになったら配送まで含めて人の操作より先に起きる前提"
        return note
    head = "ℹ liveness の順序（--instant-first）: 即時の自動処理（POLICY の発火・配送）"
    if gen.groups["auto_live"]:
        head += "と人でない actor の自発操作"
    head += "は次の人の操作より先に済む前提"
    if gen.m.timers:
        head += "。タイマーの満了は人の操作と順不同"
    return head + ("。即時の配送が済む前に人の操作が割り込む競合（例: 自動処理が状態を進める前の取り消し）は"
                   "この検査では見ていない — 見るには --instant-first を外す")


def check_loop(quint: list[str], qnt: Path, gen: Gen, timeout: int) -> int:
    """止まらない自動処理（配送・発火だけで同じ状態を回り続ける輪）を探す。

    静止検査は「システム側の遷移が尽きた状態」しか見ないので、輪に入る経路では何も確かめていない
    （輪の先にある liveness 違反が隠れる）。見つけたら輪の手順を示し、網羅できていない扱いにする。
    """
    label = "止まらない自動処理"
    print(f"▶ TLC: {label} …", flush=True)
    res = run_tlc(quint, qnt, "noSysLoop", "stepLoop", timeout, main=LOOP_MODULE)
    if res.status == "ok":
        print(f"✅ {label}: なし（自動処理は必ず止まる。{res.elapsed:.0f} 秒）")
        return 0
    if res.status == "violation":
        print(f"⚠ {label}: あり — 人の操作なしで配送・自動処理が回り続ける経路がある（{res.trace_steps} 手）。"
              "liveness（静止検査）はこの経路を確かめていないので、上の「違反なし」はこの経路を除いた結果")
        print("\n".join(describe_trace(res, gen)))
        print("      最後の状態は、この手順の途中ですでに通った状態（ここから同じことを繰り返せる）。"
              "意図した再試行なら、回数の上限や打ち切りの分岐をモデルに書く")
        return EXIT_INCOMPLETE
    if res.status == "timeout":
        print(f"⏱ {label}: 打ち切り — 未確認（{res.elapsed:.0f} 秒）")
        return EXIT_INCOMPLETE
    print(f"⚠ {label}: TLC の実行に失敗", flush=True)
    print("\n".join(res.log.strip().splitlines()[-15:]), file=sys.stderr)
    return 2


# ---------------------------------------------------------------------------
# 不変条件ごとの切り出し（cone of influence）
# ---------------------------------------------------------------------------

def cone(gen: Gen, universe: list[str], prop: set[tuple[str, str]]) -> tuple[set[str], set[tuple[str, str]]]:
    """性質が読む原子 prop から、それに影響しうるアクションと原子を閉包で求める。

    原子は状態変数 ("st", st_X) と集合変数の要素 ("inbox", メッセージ) / ("pend", 札) / ("emitted", EVT) /
    ("autoRan", 札)。関係する原子を書くアクションは関係し、そのガードが読む原子も関係する（不動点まで）。
    代入は定数（状態名・集合への要素の出し入れ）だけなので、ガード以外から値が流れ込むことはない。
    ("autoRan", "*")（人の操作による数え直し）は autoRan のどの要素にも当たる。
    """
    rel = set(prop)
    kept: set[str] = set()
    changed = True
    while changed:
        changed = False
        kinds = {v for v, _ in rel}
        for a in universe:
            if a in kept:
                continue
            reads, writes = gen.rw[a]
            if any(w in rel or (w[1] == "*" and w[0] in kinds) for w in writes):
                kept.add(a)
                rel |= reads
                changed = True
    return kept, rel


def cyclic_actions(gen: Gen, acts: list[str]) -> set[str]:
    """システム側のアクション acts のうち、acts だけで何度でも起き続けうるもの（静的な見積もり・過大）。

    システム側のアクションは起きると自分の「引き金」を消費する（配送・拒否はメッセージを、発火は札を
    取り除き、再満了 again は配送待ちにメッセージを入れ、自発操作は autoRan に札を入れる）。もう一度起きるには
    引き金が戻る（メッセージ・札が足される / 取り除かれる）必要がある。「a が b の引き金を戻しうる」を辺に
    した有向グラフで輪に乗るアクションを返す（引き金の無いアクションは自己ループと見なす）。輪が無ければ、
    acts だけの経路はいずれ尽きる。
    """
    trig: dict[str, tuple[set, set]] = {}
    for a in acts:
        pos, neg, adds, removes = gen.rearm[a]
        trig[a] = (pos & removes, neg & adds)
    succ: dict[str, list[str]] = {a: [] for a in acts}
    for a in acts:
        _, _, adds, removes = gen.rearm[a]
        for b in acts:
            tp, tn = trig[b]
            if (not tp and not tn) or adds & tp or removes & tn:
                succ[a].append(b)
    # 輪に乗る = 自分から自分へ戻れる
    out: set[str] = set()
    for a in acts:
        stack, seen = list(succ[a]), set()
        while stack:
            x = stack.pop()
            if x == a:
                out.add(a)
                break
            if x not in seen:
                seen.add(x)
                stack += succ[x]
    return out


def slice_summary(gen: Gen, kept: set[str], rel: set[tuple[str, str]], universe: list[str]) -> dict:
    """切り出した範囲（残した集約・シナリオ・POLICY）の数と 1 行の表示。gen は切り出す前のもの。"""
    m = gen.m
    stv = {v for k, v in rel if k == "st"}
    aggs = [a for a in m.stateful if any(v in stv for v in m.svars(a))]
    keys = set()
    pols = set()
    for a in kept:
        mt = gen.meta.get(a) or {}
        if mt.get("kind") in ("deliver", "reject") and mt.get("msg") in gen.inbox_info:
            keys.add(gen.inbox_info[mt["msg"]][0].key)
        if mt.get("kind") in ("fire", "again"):
            pols.add(mt.get("policy"))
    cmds = [sc for sc in m.scenarios if sc.get("cmd")]
    scs = [sc.get("name") for sc in cmds if m.key(sc) in keys]
    kept_pols = [n for n in m.pol_names if n in pols]
    timers = [m.pol_names[i] for i in m.timers]
    counts = {"aggregates": [len(aggs), len(m.stateful)], "scenarios": [len(scs), len(cmds)],
              "policies": [len(kept_pols), len(m.policies)], "timers": [len([t for t in timers if t in pols]), len(timers)],
              "actions": [len(kept), len(universe)]}
    text = (f"切り出し: 集約 {len(aggs)}/{len(m.stateful)}・シナリオ {len(scs)}/{len(cmds)}・"
            f"POLICY {len(kept_pols)}/{len(m.policies)}")
    if timers:
        text += f"（うちタイマー {counts['timers'][0]}/{len(timers)}）"
    if len(kept) == len(universe):
        text += " — 全体が関係する（切り出しなし）"
    return {"text": text, "aggregates": aggs, "dropped_aggregates": [a for a in m.stateful if a not in aggs],
            "scenarios": scs, "policies": kept_pols, "counts": counts}


class Slicer:
    """不変条件（・到達確認の条件・輪の検査）ごとに、影響しうる部分だけを残した .qnt を作る。

    健全性（切り出しても判定が変わらない理由）:
    - safety と到達確認（step）: step はアクションの単純な選択（優先順位なし）。落としたアクションは関係する
      原子を書かないので、関係する原子の上の振る舞い（到達できる値の組）は切り出す前と同じ（標準的な
      cone of influence）。落としたアクションが関係するアクションを有効・無効にすることもない（ガードは
      関係する原子しか読まない）。拒否・タイマーの取り消し（cancel_on）・配送待ち・覚える EVT も原子として扱う
    - liveness（stepLive / stepInstant）: 優先スケジューラなので、落とした部分（人でない actor の自発操作・
      即時の配送）が有効なあいだは関係する部分が待たされうるが、落とした部分は関係する原子を変えないので、
      それを先に済ませれば同じ関係する手順をたどれる。静止（sysEnabled が偽）は切り出し後は「関係する
      システム側の遷移が尽きた」になる。落とした部分のシステム側の遷移は、関係する原子を変えずにいずれ
      尽きる（人が手を止めれば静止まで進める）ので、静止状態で見る関係する原子の値の組は同じ。
      落とした部分だけで回り続ける輪があると切り出す前は静止しない（性質を確かめない）経路になるが、
      切り出し後はその経路の関係する部分を確かめる（より厳しい側。輪の検査は関係する部分の輪を探す）
    - 人の操作は autoRan を数え直す（"*" を書く）ので、関係する人でない actor の自発操作があれば人の操作は
      すべて残す（保守的）
    """

    def __init__(self, gen: Gen, qnt: Path, enabled: bool = True):
        self.full = gen
        self.qnt = qnt
        self.enabled = enabled
        g = gen.groups
        self.universe = {"step": g["sys"] + g["env"] + g["auto_step"], "live": g["sys"] + g["auto_live"] + g["env"]}
        self.sys_live = g["sys"] + g["auto_live"]
        self.cache: dict[tuple, tuple[Gen, Path]] = {}
        self.props: dict[str, set[tuple[str, str]]] = {}
        for name, combos in gen.safety:
            self.props[name] = {("st", v) for cb in combos for v, _ in cb}
        for name, pairs in gen.liveness:
            self.props[name] = {("st", v) for w, e in pairs for cnf in (w, e) for alts in cnf for v, _ in alts}
        if enabled:
            for old in qnt.parent.glob(f"{qnt.stem}.slice*.qnt"):  # 前回の切り出しの残り
                old.unlink(missing_ok=True)

    def cone(self, rel: str, prop: set[tuple[str, str]]) -> tuple[set[str], set[tuple[str, str]]]:
        """切り出しの範囲。liveness（rel = "live"）では、落とすシステム側のアクションが自分たちだけで回り続け
        うる（cyclic_actions）なら、その輪と輪に影響する部分も残す（静止の判定を切り出す前と同じにする）。"""
        universe = self.universe[rel]
        if rel != "live":
            return cone(self.full, universe, prop)
        prop = set(prop)
        forced: set[str] = set()
        while True:
            kept, atoms = cone(self.full, universe, prop)
            kept |= forced
            dropped = [a for a in self.sys_live if a not in kept]
            cyc = cyclic_actions(self.full, dropped)
            if not cyc:
                return kept, atoms
            forced |= cyc
            for a in cyc:
                prop |= self.full.rw[a][0]

    def model(self, rel: str, prop: set[tuple[str, str]], loop: bool = False) -> tuple[Gen, Path, dict | None]:
        """性質の原子 prop に対する (Gen, .qnt, 切り出しの範囲)。切り出さないとき・全体が関係するときは元のもの。"""
        if not self.enabled:
            return self.full, self.qnt, None
        universe = self.universe[rel]
        kept, atoms = self.cone(rel, prop)
        info = slice_summary(self.full, kept, atoms, universe)
        if len(kept) == len(universe):
            return self.full, self.qnt, info
        key = (frozenset(kept), frozenset(atoms), loop)
        if key not in self.cache:
            sg = Gen(self.full.m, keep=kept, atoms=atoms)
            sg.slice_info = info
            path = self.qnt.parent / f"{self.qnt.stem}.slice{len(self.cache) + 1}.qnt"
            path.write_text(sg.build(loop=loop), encoding="utf-8")
            self.cache[key] = (sg, path)
        sg, path = self.cache[key]
        return sg, path, info

    def groups(self, rel: str, names: list[str]) -> list[tuple[list[str], Gen, Path, dict | None]]:
        """不変条件を切り出しの範囲ごとにまとめる（同じ範囲は 1 回の TLC で検査する）。"""
        if not self.enabled:
            return [(list(names), self.full, self.qnt, None)]
        out: dict[tuple, list] = {}
        for n in names:
            kept, atoms = self.cone(rel, self.props[n])
            key = (frozenset(kept), frozenset(atoms))
            if key not in out:
                out[key] = [[], *self.model(rel, self.props[n])]
            out[key][0].append(n)
        return [tuple(v) for v in out.values()]


def projected(state: dict[str, str], gen: Gen) -> dict[str, str]:
    """反例の状態のうち、切り出しの中で意味のある状態変数だけ（到達確認の使い回し用）。"""
    if gen.atoms is None:
        return state
    return {v: x for v, x in state.items() if ("st", v) in gen.atoms}


RESULT_MARK = {"ok": "✅", "violated": "❌", "bounded": "⏱", "unreached": "∅", "unchecked": "？"}
RESULT_TEXT = {"ok": "網羅して違反なし", "violated": "反例あり", "bounded": "打ち切り（途中まで違反なし）",
               "unreached": "空振り（条件に届かない）", "unchecked": "未検査"}


def check(quint: list[str], qnt: Path, gen: Gen, timeout: int, reach_timeout: int, do_reach: bool,
          first: bool = False, instant_first: bool = False, slicing: bool = True) -> int:
    """TLC で網羅検査し、不変条件ごとの合否を gen.check_summary に残す（main が JSON に書く）。

    slicing: 不変条件ごとに影響しうる部分だけを残した写し（Slicer）で検査する（--no-slice で切る）。"""
    results: dict[str, dict] = {}
    for name, _ in gen.safety:
        results[name] = {"name": name, "kind": "safety", "result": "unchecked", "detail": ""}
    for name, *_ in gen.liveness:
        results[name] = {"name": name, "kind": "liveness", "result": "unchecked", "detail": ""}
    state = {"rc": 0, "error": False, "incomplete": [], "timeouts": 0}
    gen.live_order = "instant-first" if instant_first else "interleaved"
    gen.slicing = slicing
    slicer = Slicer(gen, qnt, slicing)
    note = fuse_note(gen)
    if note:
        print(note, flush=True)
    seen: list[dict[str, str]] = []  # 反例に出てきた状態（到達確認を TLC なしで済ませるのに使う）

    def mark(names, result: str, detail: str) -> None:
        for n in names:
            results[n].update(result=result, detail=detail)

    def run_kind(label: str, names: list[str], step: str, whole: str, reporter, finder) -> bool:
        """同じ種類の不変条件を、切り出しの範囲ごとに検査する。False = 実行の失敗。"""
        groups = slicer.groups("step" if step == "step" else "live", names)
        for gnames, sgen, sqnt, info in groups:
            lab = label if len(groups) == 1 else f"{label}［{'・'.join(gnames)}］"
            if info:
                print(f"  {info['text']}", flush=True)
                for n in gnames:
                    results[n]["slice"] = {k: v for k, v in info.items()}
            if not run_group(lab, gnames, step, whole if gnames == names else "", reporter, finder, sgen, sqnt):
                return False
        return True

    def run_group(label: str, names: list[str], step: str, whole: str, reporter, finder,
                  sgen: Gen, sqnt: Path) -> bool:
        """不変条件の組を検査し、反例が出たら破れたものを除いて残りを検査し直す。False = 実行の失敗。"""
        remaining = list(names)
        while remaining:
            inv = whole if whole and remaining == names else ",".join(gen.inv_val[n] for n in remaining)
            lab = label if remaining == names else f"{label}（残り {len(remaining)} 件）"
            print(f"▶ TLC: {lab} …", flush=True)
            res = run_tlc(quint, sqnt, inv, step, timeout)
            print(verdict(lab, res, gen))
            if res.status == "ok":
                mark(remaining, "ok", f"{res.distinct:,} 状態・{res.elapsed:.0f} 秒" if res.distinct else "")
                return True
            if res.status == "timeout":
                state["timeouts"] += 1
                state["rc"] = state["rc"] or EXIT_INCOMPLETE
                mark(remaining, "bounded", depth_text(res))
                print("\n".join(diagnose(sgen)))
                return True
            if res.status == "error":
                # Java・Apalache の取得・型検査の失敗は、続く検査でも同じく失敗するのでここで止める
                print("\n".join(res.log.strip().splitlines()[-15:]), file=sys.stderr)
                mark(remaining, "unchecked", "TLC の実行に失敗")
                state["error"] = True
                return False
            state["rc"] = 1
            seen.extend(projected(st, sgen) for _, st in res.trace)
            print("\n".join(reporter(res, sgen, remaining)))
            broken = finder(res, sgen, remaining)
            if not broken:
                mark(remaining, "unchecked", "反例が出たが、どの不変条件が破れたか特定できなかった")
                return True
            steps = f"{res.trace_steps} 手" if res.trace_steps is not None else "手数は読み取れず"
            mark(broken, "violated", f"反例あり（{steps}）")
            remaining = [n for n in remaining if n not in broken]
            if first and remaining:
                mark(remaining, "unchecked", "最初の反例で止めた（--first）")
                return True
        return True

    if not run_kind("safety", [n for n, _ in gen.safety], "step", "allInvariants", report_safety, broken_safety) \
            and state["error"]:
        return _finish(gen, results, state, 2)
    if gen.liveness:
        if liveness_checkable(gen):
            print(live_schedule_note(gen, instant_first), flush=True)
            if not run_kind("liveness（静止検査）", [n for n, *_ in gen.liveness], live_step(instant_first), "allQuiescent",
                            report_quiet, broken_liveness):
                return _finish(gen, results, state, 2)
            # 輪の検査は、liveness の切り出しの和（それ自体も閉じている）の中の輪を探す
            lgen, lqnt, linfo = slicer.model("live", set().union(*(slicer.props[n] for n, *_ in gen.liveness)), loop=True)
            if linfo and lgen is not gen:
                print(f"  {linfo['text']}（liveness の不変条件すべての和）", flush=True)
            code = check_loop(quint, lqnt, lgen, timeout)
            if code == 2:
                state["error"] = True
                return _finish(gen, results, state, 2)
            if code:
                state["rc"] = state["rc"] or code
                state["incomplete"].append("止まらない自動処理がある、または未確認")
                for r in results.values():
                    if r["kind"] == "liveness" and r["result"] == "ok":
                        r["detail"] = "。".join(x for x in (r["detail"], "ただし止まらない自動処理の経路は確かめていない") if x)
        else:
            mark([n for n, *_ in gen.liveness], "unchecked", "--duplicates では liveness を検査しない")
            state["incomplete"].append("liveness 未検査")
    if do_reach and gen.reach:
        print(f"▶ TLC: 到達確認（{len(gen.reach)} 条件・各 {reach_timeout} 秒まで）…", flush=True)
        idle: list[str] = []
        for val, shown, users, cond in gen.reach:
            if any(holds_all(st, cond) for st in seen):
                print(f"  ✓ {shown}: 到達できる（上の反例の中で成り立つ）")
                continue
            _, rqnt, _ = slicer.model("step", {("st", v) for alts in cond for v, _ in alts})
            res = run_tlc(quint, rqnt, val, "step", reach_timeout)
            if res.status == "violation":
                steps = res.trace_steps
                how = "手数は読み取れず" if steps is None else f"最短 {steps} 手" if steps else "初期状態"
                print(f"  ✓ {shown}: 到達できる（{how}）")
            elif res.status == "ok":
                print(f"  ✗ {shown}: 到達できない（網羅）→ 空振り: {', '.join(users)}")
                idle += users
                for u in users:
                    if results[u]["result"] in ("ok", "bounded"):
                        results[u].update(result="unreached", detail=f"条件「{shown}」に届かないので、何も確かめていない")
            elif res.status == "timeout":
                within = f"{res.explored_steps} 手までには届かない" if res.explored_steps else "判定なし"
                print(f"  ? {shown}: 未確認（打ち切り。{within}）")
                state["rc"] = state["rc"] or EXIT_INCOMPLETE
                state["incomplete"].append(f"到達の未確認: {shown}")
                for u in users:
                    results[u]["detail"] = "。".join(x for x in (results[u]["detail"], f"条件「{shown}」への到達は未確認") if x)
            else:
                print(f"  ⚠ {shown}: TLC の実行に失敗")
                state["error"] = True
        if idle:
            print("⚠ 空振りの不変条件があります。条件に届かないので、違反なしでも何も確かめていません:"
                  f" {', '.join(dict.fromkeys(idle))}")
            state["rc"] = state["rc"] or EXIT_INCOMPLETE
    rc = state["rc"]
    if state["error"]:
        rc = 2 if rc in (0, EXIT_INCOMPLETE) else rc
    return _finish(gen, results, state, rc)


def _finish(gen: Gen, results: dict[str, dict], state: dict, rc: int) -> int:
    """不変条件ごとの合否一覧を出し、要約を gen.check_summary に残す。"""
    rows = list(results.values())
    assumed = gen.m.fuse_mode == "assumed"
    if assumed:  # 前提つきの結果（網羅して違反なし・打ち切り）には前提を残す
        for r in rows:
            if r["result"] in ("ok", "bounded"):
                r["detail"] = "。".join(x for x in (r["detail"], FUSE_ASSUMPTION) if x)
    if gen.m.multi:  # 多重の集約があるときは、各不変条件が何件で検査されたかを detail に残す
        for r in rows:
            scope = "件数: " + "・".join(f"{a} {gen.m.inst.get(a, 1)}" for a in gen.inv_aggs.get(r["name"], []))
            r["detail"] = "。".join(x for x in (r["detail"], scope) if x)
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[r["result"]] += 1
    if state["error"] or rc == 2:
        overall = "error"
    elif counts["violated"]:
        overall = "counterexample"
    elif not rows or counts["unreached"] or counts["unchecked"] or state["incomplete"]:
        overall = "incomplete"
    elif counts["bounded"]:
        overall = "bounded"
    else:
        overall = "verified"
    head = {"verified": "網羅して違反なし", "bounded": "途中まで網羅して違反なし（打ち切り）",
            "counterexample": "反例あり", "incomplete": "確かめきれていない", "error": "検査の実行に失敗"}[overall]
    if assumed and overall in ("verified", "bounded", "incomplete"):
        head += qualifier(gen)
    parts = [f"{RESULT_TEXT[k]} {counts[k]}" for k in RESULT_TEXT if counts[k]]
    summary = f"{head} — 不変条件 {len(rows)} 件: " + "・".join(parts) if rows else \
        f"{head} — 不変条件（invariants[]）が無いので、何も確かめていない"
    extra = [x for x in state["incomplete"] if x]
    if extra:
        summary += "（" + "、".join(uniq(extra)) + "）"
    if rows:
        print("\n不変条件ごとの結果:")
        for r in rows:
            print(f"  {RESULT_MARK[r['result']]} {r['name']}（{r['kind']}）: {RESULT_TEXT[r['result']]}"
                  + (f" — {r['detail']}" if r["detail"] else ""))
    print(f"総合: {summary}")
    gen.check_summary = {
        "checked_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "overall": overall, "summary": summary, "invariants": rows,
    }
    gen.check_summary["slicing"] = getattr(gen, "slicing", False)
    # 人の操作の配送: fused（出す手とまとめた。判定は同じ）/ fused-assumed（前提としてまとめた）/ separate
    gen.check_summary["human_delivery"] = {"exact": "fused", "assumed": "fused-assumed"}.get(gen.m.fuse_mode, "separate")
    if assumed:
        gen.check_summary["assumptions"] = [FUSE_ASSUMPTION]
    if gen.liveness:  # liveness が探索した順序（interleaved: 配送と人の操作は順不同 / instant-first: 配送が先）
        gen.check_summary["liveness_order"] = getattr(gen, "live_order", "interleaved")
    if gen.m.multi:
        gen.check_summary["instances"] = {a: gen.m.inst[a] for a in sorted(gen.m.multi)}
    return rc


def write_summary(path: Path, summary: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"📝 検査結果の要約: {path}")


def run_sim(quint: list[str], qnt: Path, inv: str, step: str, opts: list[str], backend: str) -> tuple[int, str]:
    """quint run。auto は Rust 評価器を試し、取得できなければ TypeScript 評価器でやり直す。

    (終了コード, 使った評価器) を返す。次の検査には使った評価器を渡して、取得の失敗を繰り返さない。"""
    tries = ["rust", "typescript"] if backend == "auto" else [backend]
    rc, b = 2, tries[0]
    for b in tries:
        cmd = quint + ["run", str(qnt), f"--main={MODULE}", f"--invariant={inv}", f"--step={step}", *opts, f"--backend={b}"]
        # 出力は流しながら表示する（長いシミュレーションでも進み具合が見え、中断しても途中までが残る）。
        # 子は同じプロセスグループなので、端末の Ctrl-C は子にも届く
        fetch_failed = False
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                print(line, end="", flush=True)
                fetch_failed = fetch_failed or bool(re.search(r"QNT516|Failed to fetch", line))
            rc = proc.wait()
        if b == "rust" and len(tries) > 1 and rc and fetch_failed:
            print("ℹ Rust 評価器を取得できないため TypeScript 評価器で実行します（遅い）")
            continue
        break
    if rc == 0:
        print("ℹ ランダム検査で違反なし（網羅していないので保証ではない。--check で TLC による網羅検査を推奨）")
    return rc, b




def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DML → Quint 変換（モデル検査用）")
    ap.add_argument("file")
    ap.add_argument("--out", help="出力 .qnt（省略時 dist/verify/<name>.qnt）")
    ap.add_argument("--duplicates", action="store_true", help="メッセージの重複配信（at-least-once）を許す")
    ap.add_argument("--check", action="store_true", help="TLC で safety / liveness を網羅検査し、到達確認も行う（標準）")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="--check の TLC 1 回の上限（秒）")
    ap.add_argument("--reach-timeout", type=int, default=DEFAULT_REACH_TIMEOUT, help="到達確認 1 条件の上限（秒）")
    ap.add_argument("--no-reach", action="store_true", help="--check で到達確認を省く")
    ap.add_argument("--first", action="store_true",
                    help="--check で最初の反例で止める（既定は、破れた不変条件を除いて残りも検査し、合否一覧を出す）")
    ap.add_argument("--instant-first", action="store_true",
                    help="liveness で、即時の配送・自動処理を人の操作より先に済ませる（状態は減るが、配送と人の操作の競合を見ない）")
    ap.add_argument("--no-slice", action="store_true",
                    help="--check で不変条件ごとの切り出し（影響しない集約・自動処理・操作を外す）をしない")
    ap.add_argument("--fuse-human", action="store_true",
                    help="人でない actor の自発操作があっても、人の操作は出した直後に配送される前提で出す手と配送を "
                         "1 手にまとめる（状態は減るが判定が変わりうる。結果には前提を添える）")
    ap.add_argument("--no-fuse", action="store_true",
                    help="人の操作の出す手と配送を別の手のまま探索する（既定は、判定が変わらないときだけまとめる）")
    ap.add_argument("--json", help="--check の結果の要約の書き出し先（省略時 <.qnt と同じフォルダ>/<name>.check.json）")
    ap.add_argument("--run", action="store_true", help="quint run（ランダム検査）で safety / liveness を検査する")
    ap.add_argument("--backend", choices=BACKENDS, default="auto", help="--run の評価器")
    ap.add_argument("--verify", action="store_true", help="quint verify（Apalache）で safety / liveness を検査する")
    ap.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    ap.add_argument("--max-samples", type=int, default=DEFAULT_MAX_SAMPLES)
    ap.add_argument("--verify-steps", type=int, default=DEFAULT_VERIFY_STEPS, help="--verify の探索ステップ数上限")
    args = ap.parse_args(argv)

    src = Path(args.file)
    dml = load_dml(src)
    stem = src.name.split(".")[0]
    out = Path(args.out) if args.out else Path("dist/verify") / (stem + ".qnt")
    out.parent.mkdir(parents=True, exist_ok=True)
    json_path = Path(args.json) if args.json else out.parent / f"{stem}.check.json"
    try:
        if args.fuse_human and args.no_fuse:
            ap.error("--fuse-human と --no-fuse は同時に指定できません")
        text, gen = build(dml, args.duplicates, False if args.no_fuse else True if args.fuse_human else None)
    except SystemExit:
        if args.check:
            write_summary(json_path, {
                "checked_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "overall": "error", "summary": "変換に失敗（不変条件・requires の集約が aggregates[] に無い）",
                "invariants": []})
        raise
    out.write_text(text, encoding="utf-8")
    print(f"✅ 生成: {out}（invariants {len(dml.get('invariants') or [])} 件）")
    for w in gen.m.warnings:
        print(f"⚠ 変換: {w}")
    for n in gen.m.notes:
        print(f"ℹ 変換: {n}")
    if not (args.check or args.run or args.verify):
        return 0
    quint = find_quint()
    if not quint:
        print("❌ quint が見つかりません（`npm i -g @informalsystems/quint` または QUINT_BIN を指定）", file=sys.stderr)
        if args.check:
            write_summary(json_path, {
                "checked_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "overall": "error", "summary": "quint CLI が見つからず検査していない", "invariants": []})
        return 2

    rc = 0
    if (args.run or args.verify) and fuse_note(gen):
        print(fuse_note(gen))
    if args.check:
        rc = check(quint, out, gen, args.timeout, args.reach_timeout, not args.no_reach, first=args.first,
                   instant_first=args.instant_first, slicing=not args.no_slice)
        write_summary(json_path, gen.check_summary)
    jobs = [("safety（step 上の allInvariants）", "allInvariants", "step")]
    if (args.run or args.verify) and liveness_checkable(gen):
        step = live_step(args.instant_first)
        jobs.append((f"liveness（{step} 上の allQuiescent）", "allQuiescent", step))
    backend = args.backend
    for label, inv_name, step in jobs:
        if args.run:
            print(f"▶ quint run {label}")
            sim_rc, backend = run_sim(quint, out, inv_name, step,
                                      [f"--max-steps={args.max_steps}", f"--max-samples={args.max_samples}"], backend)
            rc = sim_rc or rc
        if args.verify:
            print(f"▶ quint verify {label}")
            cmd, cwd = verify_cmd(quint, out, inv_name, step, f"--max-steps={args.verify_steps}")
            rc = subprocess.run(cmd, cwd=cwd, check=False).returncode or rc
    return rc


if __name__ == "__main__":
    sys.exit(main())
