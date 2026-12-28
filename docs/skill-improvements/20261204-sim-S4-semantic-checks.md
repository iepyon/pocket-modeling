# S4 の意味チェック（独立したエージェントによる 6 観点）

S4 のファシリテーターとは別のエージェントが、`references/checks/*.md` の 6 観点を 1 つずつ実行した結果（2026-12-04）。
各エージェントは DML を `dmlctl view` だけで読み、ファイルは変更していない。

> 注: 依頼文で「重大度 error/warn/info と DML のパス」で報告するよう求めたため、チェック文書の JSON 形式とずれた（複数の観点がこれを摩擦として挙げた）。


## agg-purpose-quality 結果（docs/eventstorming/eventstorming-20261204-1500.dml.yaml）

前提：構造チェック `agg_purpose_minlength` は 0 件。以下は評価観点 1〜4 の質の評価。

総合判定：Reservation は needs-revision、Copy は needs-revision（どちらも critical はなし）

### 指摘

1. **warn** `aggregates[name=Reservation].constraints[2]`「1 人の予約は 10 冊まで」
   - 何が問題か：Reservation は「1 人の 1 冊への予約」を 1 件だけ持つ集約です。利用者ごとの件数上限は、この集約の中では守れません。単一責任の外にある制約です。
   - 直し方：利用者側（Patron など）の不変条件か、PlaceReservation シナリオの `rules` / `errs` に移します。「延滞中は予約できない」も他の集約の状態を前提にしているので、`scenarios[].requires` に書きます。

2. **warn** `aggregates[name=Reservation].constraints[1]`
   - 何が問題か：「期限が切れた予約は取り消す」と書いてありますが、`EXPIRED` は終わりの状態（terminalStates）に入っておらず、`EXPIRED→CANCELLED` の遷移もありません。むしろ `EXPIRED→NOTIFIED` で復活できます。制約の文と状態の定義が食い違っています。また、遅れて来た受け取りを認めるかどうか（D5）は運用の選び方で、playbook §8 ではこれを constraints に書かないことになっています。
   - 直し方：constraints には「期限切れの予約は受け取りに回さない（例外は D5 による）」程度の不変条件だけを残します。認める条件は `HandleLatePickupRequest` の `brs[].cond` に移します。あわせて、EXPIRED のあとの最終状態（CANCELLED へ移るのか、EXPIRED を終わりとするのか）を決めます。

3. **warn** `aggregates[name=Copy].constraints[1]` と `aggregates[name=Copy].purpose`
   - 何が問題か：purpose は「取り消された取り置きの本が棚に残り続けないようにする」と言っています。一方 constraints には「ネットからの取り消しは翌朝の見回りで」（D6）とあり、background が痛みとして挙げている状態をそのまま認めています。ここで食い違っています。さらに、窓口か、電話か、ネットかで処理を分けるのは運用の選び方です。
   - 直し方：constraints は「取り消し・期限切れの取り置きの本は棚から下ろす」だけにします。窓口・ネットの違いは D6 と PullHeldItem 側のシナリオの `rules` に書きます。purpose の後半は「取り置き棚の本は、生きている取り置きの予約と必ず対応する」という不変条件の言い方に改めます。

4. **info** `aggregates[name=Copy].background`
   - 何が問題か：取り置き棚の話しかしておらず、貸出中・返却済みの状態をなぜこの集約が持つのかという理由（WHY）がありません。
   - 直し方：返却から次の行き先が決まるまでの流れで困っていること（あれば）を 1 文足します。

5. **info** `aggregates[name=Reservation]`
   - purpose・background は業務の言葉で書かれていて、単一責任も明確です。「7 開館日」（D3・D4）は図書館の規則なので、constraints のままでよいと判断しました。

### スキルの摩擦
- チェックの評価観点 1〜4 には「constraints に運用の選び方を混ぜない」（playbook §8）がありません。指摘 2・3 は playbook を読まないと出せませんでした。
- 集約をまたぐ制約（利用者ごとの件数上限、他集約の状態を前提にする制約）を単一責任の違反として扱うのかが書かれていません。
- constraints と states / transitions の整合を見るのがこの観点の担当なのか、構造チェックの担当なのか、範囲がはっきりしません（指摘 2 は state 側の問題でもあります）。
- purpose に「〜しないようにする」という目的の言い方が入っている場合をよしとするのか、示された例からは判断できません。
- 出力形式が JSON（verdict / issues）で、今回求められた形式（重大度 error / warn / info と DML のパス）と対応していません。critical と error をどう対応させるかも決まっていません。


## bc-vocabulary-consistency 所見（独立レビュー）

前提: 構造チェック `bc_vocabulary_collision` / `crud_cmd_naming` / `language_coverage` はいずれも 0 件。以下は、完全一致では引っかからない表記ゆれと命名の質についての所見。

1. **warn（異名同義・同じ BC の中）** `contexts[circulation].lang`: 同じ「1 冊の本」に、集約では `Copy`、CMD/EVT では `Item`（`CheckInItem` / `HeldItemPulled` など）と 2 つの英語名が付いている。
   修正: どちらかに統一する。例: `Copy` に寄せて `CheckInCopy`・`HeldCopyPulled` にする。または集約を `Item` に改名する（`dmlctl rename`）。

2. **warn（命名の対応ずれ）** `circulation.lang.cmds.CheckInItem` と `evts.ItemReturned`: 同じ出来事なのに CMD は CheckIn、EVT は Returned で語が違う（CheckOut は `ItemCheckedOut` で対応が取れている）。
   修正: EVT を `ItemCheckedIn`（本が返却された）にする。

3. **warn（同じ BC の中のラベルのゆれ）** `reservation.lang`: `FulfillReservation`「予約を完了する」と `ReservationFulfilled`「予約が完了した」に対し、state `FULFILLED` だけが「受け取り済み」になっている。
   修正: ラベルを「完了（受け取り済み）」などにそろえるか、CMD/EVT 側を「受け取り」の語に寄せる。

4. **warn（異名同義・BC をまたぐ）** `interlibrary-loan.lang.cmds.ShelveIllItemForPickup`「受取待ちの棚」と `circulation.lang.cmds.ShelveHeldItem`「取り置き棚」: note には「同じ棚」と書いてあるが、interlibrary-loan と circulation / reservation の間に up/dn の関係が無い。そのため、この翻訳を誰がどこで担うのかが読めない。
   修正: `contexts[interlibrary-loan].dn` に circulation（必要なら reservation も）を `rel` 付きで書き、棚の呼び名の対応を note に明記する。

5. **info（命名の質）** `reservation.lang.cmds.HandleLatePickupRequest`「対応する」: Handle は結果を表さない語で、貧血な命名になっている。結果は Accepted / Declined の 2 つに分かれている。
   修正: `ReviewLatePickupRequest`（申し出を判断する）にする。または `AcceptLatePickup` / `DeclineLatePickup` に分ける。

6. **info（命名の質）** `prefectural-ill-system.lang.evts.IllArrivalNoticed`: 英語の Noticed は「気づいた」の意味で、CMD `SendArrivalNotice` と対応しない。
   修正: `ArrivalNoticeSent` にする。相手は外部 BC なので、自館の語にそろえる提案ではない。

7. **info** reservation と circulation は互いに up/dn だが、`rel` が書かれていない。語彙は現状そろっているので実害は無いが、関係（Partnership など）を明記するとよい。

## スキル側の分かりにくさ

- 「note に書き分けの意図が書かれている BC どうしは指摘しない」という基準が、note が片側にしか無く up/dn の関係も無い組（interlibrary-loan と circulation）に当てはまるのかどうか判断できなかった。
- 出力形式の JSON に severity が無く、kind にも「関係の欠落」が無い。そのため、所見 4・7 をどこに分類するかが決まらない。
- `bc-language` の view には集約や遷移の文脈が含まれない。このため「受取待ち」と「取り置き」が本当に同じ概念かどうかは note 頼みでしか判断できない。
- プロンプトの評価観点に `states` / `actors` カテゴリが書かれていない（view には出ている）。state ラベルのゆれ（所見 3）が対象に入るのか曖昧。
- 同じ BC の中の CMD/EVT の英語名の対応ずれ（所見 2）は観点 1〜3 のどれにも当てはまらず、naming として扱った。

対象ファイル: /home/user/pocket-modeling/docs/eventstorming/eventstorming-20261204-1500.dml.yaml（どのファイルも変更していない）


## decision-rationale-clarity の結果（eventstorming-20261204-1500.dml.yaml、D1〜D7）

前提として構造チェックを 2 つ流し、どちらも指摘 0 件。
- decision_chosen_adopted：chosen と adopted: true の整合（観点 4）
- decision_affects_presence：affects[] の有無（観点 3 の有無判定）

why_not が 3 件以上同じ文言になっている箇所（観点 5）も無い。

### 指摘

1. **warn｜decisions[D5].note（観点 7）**
   - 問題：note が「『連絡済み』をメールを出した時点とするか電話がつながった時点とするかは未決（Q6）」のまま。この論点は D7 で決着している。Q6 に残っているのは、電話がつながらない場合だけ。
   - 修正案：「連絡済みの基準は D7。電話がつながらない場合だけ未決（Q6）」に書き換える。

2. **warn｜decisions[*].affects（7 件すべて、incomplete）**
   - 問題：全件が `narratives.*` / `session.goal` / `decisions.D4` のような DML パスで書かれている。必須とされている集約名がどの決定にも無く、自動処理（Policy）連鎖への影響も抜けている。
   - 修正案：
     - D2：Reservation, ExpireHoldOnDeadline, PullHeldItemOnExpiry を追加
     - D3・D4：Reservation, ExpireHoldOnDeadline（timer.after を決めている）を追加
     - D5：Reservation, Copy を追加
     - D6：Copy を追加
     - D7：Reservation, SendHoldNoticeMail, ExpireHoldOnDeadline を追加

3. **warn｜decisions[D7].options[mail-sent-or-phone-reached].why（vague）**
   - 問題：why は「本人に伝わった時点を基準にするのが基本」と言っているが、採用案ではメールを「送った時点」で連絡済みにしており、この理由と食い違う。メールだけ送信時点にした理由（届いたかを確かめられない、など）が書かれていない。
   - 修正案：メールを送信時点にした業務上の理由を一文足す。

4. **info｜decisions[D2] と decisions[D4] の採用案の why**
   - 問題：decided_by: user なのに、why の末尾が「（AI の判断）」になっている。一方、note には本人の理由が引かれている。
     - D2：「200 人待ちの本ではそうしないと不公平」
     - D4：「夕方に連絡すると 1 日損」
   - 修正案：why を本人の理由に置き換え、AI が補った説明は note に移す。

5. **info｜decisions[D7].options[separate-unreachable-rule]**
   - 問題：note に「採用案と併用」とあるのに、adopted が付いていない。採用なのか保留なのか読み取れない。
   - 修正案：note を「保留（Q6 で館内相談）」と書き換えるか、別の decision に分ける。

6. **info｜decisions[D1].options[onboarding-material].why_not**
   - 問題：「主目的ではないが副次的に使う」は、この案を選ばなかったときの不利点ではなく、位置づけの説明になっている。
   - 修正案：「新任向けを主目的にすると、ばらつきの是正が後回しになる」のように、選んだ場合のデメリットを書く。

不採用案で why_not が空のもの（D2 / D3 / D4 / D5 / D7）は、観点 6 に従って指摘していない。

### スキル側の分かりにくさ（friction）

- **重大度の対応**：出力の判定は clear / vague / incomplete の 3 値だが、error / warn / info との対応が書かれていない。
- **affects の書き方**：粒度ガイドは集約名を必須としているが、このモデル（とおそらくファシリテーターの書き方）では DML パス形式（`narratives.happy`、`decisions.D4`）が使われている。両方の形式を認めるのかどうか書かれていない。
- **集約に関わらない決定**：D1 のように「セッションの目的」を決めた decision には集約が存在しないので、「集約名は必須」のルールが当てはまらない。除外の条件が無い。
- **観点 8 の逆向き**：観点 8 は ai-default なのに why が「本人の選択」と読める、という方向しか見ていない。今回の「decided_by: user なのに why が（AI の判断）」という逆の食い違いを扱う観点が無い。
- **併用の案**：「採用案と併用する選択肢」を表す方法が、スキーマにも観点にも無い。


## causal-chain-completeness の結果（eventstorming-20261204-1500）

flow-causality の判定は happy=complete、alt-expired=gap、alt-self-cancel=gap、alt-late-pickup=gap、alt-ill=broken。

### 所見

1. **warn** `scenarios[職員が取り置き棚から本を下ろす]`（alt-expired と alt-self-cancel の終端）
   - 問題：HeldItemPulled で連鎖が終わっている。表題の「次の予約者へ回す」ことがモデルにない。Copy は CHECKED_IN に戻るが、PlaceHold へつながる next も POLICY もない。
   - 修正：next に `職員が返却本を予約順の先頭の利用者の取り置きにする` を書く。または「予約が残っていれば」を条件とする brs で分ける。

2. **warn** `scenarios[利用者が予約を取り消す].next`
   - 問題：`職員が取り置き棚から本を下ろす` へ無条件に進んでいる。順番待ち（WAITING）の取り消しでも本を下ろす経路になる。PullHeldItemOnCancel の `requires: ON_HOLD_SHELF` と経路が二重になっている。
   - 修正：next を外して POLICY だけに任せる。または brs で「取り置き中／順番待ち」に分け、順番待ちはそこで終わらせる。

3. **error** alt-ill（`scenarios[職員が他館から届いた本を受取待ちの棚に置く]`）
   - 問題：IllItemShelvedForPickup で途切れている。散文にある「本人に連絡する」がなく、受け取り（貸出）と他館への返送もない。
   - 修正：本人への連絡、貸出、返送の 3 つのシナリオを next で足す。期限は Q8・Q10 に従い、未決のままにする。

4. **warn** `scenarios[県の相互貸借システムが他館からの到着を連絡する]`
   - 問題：散文にある「本が先に届き、連絡が 1〜2 日遅れる」場合の分岐がない。
   - 修正：「本が先に着いた」場合を brs か別の alt に足す。

5. **warn** `scenarios[職員が期限切れ後の受け取りの申し出に対応する].brs[LatePickupAccepted]`
   - 問題：前の利用者に渡すとき、次の予約者がすでに確保（ON_HOLD、連絡前）になっている場合の扱いがない。その予約者を WAITING に戻す処理が必要になる。
   - 修正：補償の step を足すか、question として記録する。

6. **info** `scenarios[職員が返却された本を受け付ける]`
   - 問題：返却された本に予約が付いていない場合の分岐がない（通常の棚に戻す）。
   - 修正：brs で「予約なし→終わり」を書く。

7. **info** `aggregates[Reservation].transitions`
   - 問題：D2 では「期限切れの予約は取り消す」としている。しかし EXPIRED から CANCELLED への遷移がなく、LatePickupDeclined の後も EXPIRED のまま残る。
   - 修正：遷移を足すか、EXPIRED を `terminalStates` に入れる。

8. **info** 延滞（session の domain に含まれる）
   - 問題：延滞のフローが narrative にない。出てくるのは PatronHasOverdueItems のエラーだけ。
   - 修正：スコープの外なら、その旨を decision に残す。

### スキルの使いにくさ

- happy のメインパスでは、timer 付きの ExpireHoldOnDeadline が貸出より前に並ぶ。そのため、期限切れの後に貸し出すように読めてしまう。check 文書は「時間の経過は step に現れない」と書くだけで、cancel_on で取り消されたタイマーを並び順上どう読むかの指示がない。
- `requires` を「1 インスタンスの抽象」で近似している分岐（alt-late-pickup）がある。これを因果の飛躍として指摘すべきか、判断の基準がない。
- 出力形式は JSON 例（verdict・gaps・missing_branches）だが、この依頼は severity と DML パスでの報告を求めている。両者の対応づけ（gap→warn など）が quality-check.md 側にも見当たらなかった。
- 「スコープ外のフロー」（延滞）を missing_branches に含めるかどうかの指針がない。


## scenario-rules-quality 所見（eventstorming-20261204-1500）
事前チェック: dangling_cmd 0件、err_name_quality 0件。実装エラー系の err は無く、PascalCase も適切。

**warn**
1. `scenarios[職員が取り置きの本を利用者に貸し出す].errs[0]` HoldExpiredAtPickup の判定基準が「期限が過ぎた」（時刻）。一方で requires は `Reservation in NOTIFIED`（状態）。期限切れは朝の見回りで初めて状態になるため、7開館日目の閉館後から翌朝までは requires を満たしたまま err の条件が成り立ち、どちらで判定するのかがはっきりしない。→ rule「A held item may be checked out only while the hold is NOTIFIED and within the pickup deadline」を追加し、この時間帯の扱いを Q として起票する。
2. `…貸し出す` の rules は空。err はあるのに、それが守る不変条件が書かれていない。→ 上の rule を追加する。あわせて、取り置き相手以外への貸出を防ぐ err（例 HoldBelongsToAnotherPatron）を検討する。
3. `scenarios[利用者が本を予約する].errs[1]` PatronHasOverdueItems に対応する rule が無い。延滞は別集約（貸出側）の状態なので、playbook §3 に従い rule と `requires`（または invariants）を対で書く。
4. `scenarios[職員が返却本を…取り置きにする].rules[0]` は命令形の手順文で、不変条件として読めない。→「A hold may be placed only for the earliest waiting reservation of the title」に直す。待っている予約が無い場合の err（NoWaitingReservation）か、分岐（brs）を追加する。
5. `scenarios[職員が期限切れ後の受け取りの申し出に対応する]` は意思決定 D5 の核なのに rules が空。→ rule「A late pickup is accepted only while the next patron has not been notified」を追加し、why に D5 を書く。

**info**
6. `…予約する.rules[0].why`「1人10冊までの決まり」は rule の言い換えで、情報が増えていない。→ 業務上の理由（人気本の独占防止など）を書く。「active」に取り置き中の予約を含むかも明記する。
7. `errs[].when` に「予約の受付時」「受け取りの窓口で」と発生するタイミングだけが書かれている。playbook §3 は when に業務上の理由を求めている。
8. `利用者が予約を取り消す` に err が無い。→ 貸出済みの予約は取り消せない、という err（ReservationAlreadyFulfilled）を検討する。
9. rules は英語、err.cond は日本語で、言語が混在している。

## スキルの摩擦
- 「rules/errs を持つ scenario のみ対象」としているため、rule が欠けている箇所（所見2・3・5）や、brs.cond に業務ルールを持つ scenario を拾えない。
- playbook §3 には「他集約の状態に触れる rule には requires を対で書く」とあるが、check ファイルの評価観点にこれが無い。err と requires の食い違い（所見1）は自力で見つけた。
- `when` の意味（タイミングか業務理由か）がフィールド名と playbook でずれている。
- rule の記述言語（英語か日本語か）の規定が無い。
- 評価観点3は「構造チェックに降格済み」と書かれているのに、プロンプトには残っている。
- 手順の例が `--ctx <bc>`（空白区切り）と `scripts/dmlctl.py`（スキルからの相対パス）で、CLAUDE.md の `--ctx=` とリポジトリルートからのパスの書き方と合っていない。
- 出力形式が JSON 指定で、日本語の報告を求める依頼と合わない。


saga-completeness レビュー（対象: docs/eventstorming/eventstorming-20261204-1500.dml.yaml。事前に `dmlctl check --all` を実行し、指摘は 0 件でした）

【判定】happy=complete（ReservationFulfilled で終わる）／alt-expired=open-ended／alt-self-cancel=complete（補償あり）／alt-late-pickup=broken 寄りの open-ended／alt-ill=open-ended

【所見】
1. error ― aggregates[Reservation].transitions（EXPIRED→NOTIFIED via HandleLatePickupRequest）と policies[ExpireHoldOnDeadline]
   問題: 受け取りを認めた分岐（LatePickupAccepted）で予約は NOTIFIED に戻ります。しかし期限のタイマーは HoldNotified でしか始まらないので、新しい受取期限が付きません。本人が来なければ、予約は NOTIFIED のまま、本は ON_HOLD_SHELF のまま止まります。
   修正: LatePickupAccepted を受けて期限を決め直す timer POLICY を追加します（または ExpireHoldOnDeadline の trg に加える）。延長日数は decisions に記録します。

2. error ― policies[PullHeldItemOnExpiry]
   問題: ガードがありません。HoldExpired の後で受け取りを認めても、見回り中にこの POLICY が走ると、受け取りを認めた予約の本が棚から下ろされます。逆に先に下ろされると、受け取りを認める分岐の requires（Copy ON_HOLD_SHELF）が満たせません。どちらが先かで結果が変わり、競合します。
   修正: requires に `{agg: Reservation, in:[EXPIRED]}` を加え、rules に「受け取りを認めた予約の本は下ろさない」と書きます。

3. warn ― narratives[alt-expired] と scenarios「職員が取り置き棚から本を下ろす」
   問題: タイトルは「次の予約者へ回す」ですが、次の人への受け渡しは note に書かれているだけで、HeldItemPulled（Copy は CHECKED_IN）でフローが終わっています。待っている予約が無いときに本を一般の書架へ戻す扱いもありません。
   修正: 「職員が取り置き棚から本を下ろす」に next を付けて「職員が返却本を予約順の先頭の利用者の取り置きにする」へ合流させます。待ち 0 件の分岐（brs）も追加します。

4. warn ― narratives[alt-ill]
   問題: IllItemShelvedForPickup で終わっています。利用者への連絡、受取期限、貸出、他館への返送が無く、Saga が閉じていません。
   修正: Q8・Q10 が決まるまで actions に追跡を登録します。決まったら、連絡・期限切れ・返送の補償チェーンを足します。

5. info ― policies[SendHoldNoticeMail] とシナリオ「職員が取り置きを利用者に連絡する」
   問題: どちらも NotifyHold を出します。メールと電話の両方が起きると HoldNotified が 2 回出て、タイマーが二重に始まるおそれがあります。
   修正: 人のシナリオ側に「メール未登録者のみ」の rules か brs を付けます（Q2・Q6 と合わせて決める）。

【スキルの分かりにくさ】
- 出力フォーマットが JSON 配列の verdict 形式と決まっていて、今回求められた日本語の所見形式（重大度・パス・修正案）とどう対応させるかの指示がありません。
- 時系列で見ると、sidetrack が PullHeldItemOnExpiry → HandleLatePickupRequest の順に並んでいます。この並びが実際の順序なのか、単なる列挙なのかが分かりません。POLICY と人のシナリオの競合（所見 2）をどう判定するかも書かれていません。
- 「状態を戻す遷移で timer が仕掛け直されるか」（所見 1）は、4 項目のどれに当たるのかがはっきりしません。
- happy の sidetrack に timer POLICY が `cond: POLICY が起動`・`evt: null` と出ます。これを happy の未完結として数えるべきかの指針がありません。
- check ファイルのコマンド例 `scripts/dmlctl.py` はスキルのフォルダからの相対パスで、リポジトリのルートから実行するとそのままでは動きません。
