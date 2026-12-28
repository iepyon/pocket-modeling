# DML 品質チェック（観点別フィルタ → LLM 方式）

各チェックが根拠にする**モデリングルールの正典は [`ddd-playbook.md`](./ddd-playbook.md)**（DDD 概念軸）。
本書は「どの観点を構造/意味のどちらで検証するか」のカタログで、ルールそのものは playbook §各概念「検証観点」を参照。

DML 品質チェックは **2 段階**で行い、`invariants[]` があるときは 3 段目にモデル検査を足す：

1. **構造チェック（Python のみ）** — `dmlctl check <file> --all` で全観点を一括判定（参照整合性・
   命名・到達可能性）。個別に見るときは `--check=<name>`。LLM は使わない。
2. **意味チェック（観点別フィルタ + LLM）** — `dmlctl view <file> --view=<name>` で必要な
   スライスだけを切り出し、それを `references/checks/<name>.md` のプロンプトで Agent に渡す。
3. **モデル検査（`invariants[]` があるとき）** — `dmlctl quint <file> --check` で、集約をまたぐ決まりが
   POLICY の非同期・配送順の揺れを含めて守られるかを TLC で網羅検査する。前の 2 段は「決まりが実際に
   効いているか」を見ない（§標準フロー 3）。

**DML 全文を LLM に渡さない**：成熟期の `.dml.yaml` は 40 KB 超になりコンテキストを圧迫するうえ、
入力が大きいほど判定の再現性が落ちる。構造は Python で再現性高く・低コストに検出し、
意味は観点別の最小スライスに絞ることで LLM のフォーカスと精度を保つ。

---

## 構造チェック観点（dmlctl check）

| `--check=<name>` | 何を検出するか | 修正先 |
|---|---|---|
| `orphan_agg` | どの scenario からも参照されない AGG | scenarios[].agg を追記 / 不要なら AGG 削除 |
| `dangling_cmd` | `aggregates[].transitions[].via` が scenarios[].cmd に未宣言 | scenarios を追加するか transitions を修正 |
| `unknown_evt_in_policy` | `policies[].trg` / `policies[].trgs.evts` が aggregates[].events[].name に未宣言 | EVT 宣言を補強 |
| `language_coverage` | AGG/CMD/EVT/POL が contexts[].lang に未登録（フロー図の付箋に出る ACTOR・brs[].evt・qry・policies[].evt の未登録は warn）。HTML の「訳未登録」の印・上部の件数と同じ定義 | contexts[].lang に英→日辞書を追加。dmlctl の書き込みの後処理でも件数を警告する |
| `state_reachability` | aggregates[].states に到達可能な transitions が無い状態（初期状態除く） | transitions を補強 |
| `orphan_event` | EVT 宣言済みだが scenarios/policies のいずれからも参照されない | 削除 or 参照追加（意図的な終端 EVT は `events[].terminal: true` で除外） |
| `flow_chain_resolution` | `narratives[].entry` / `scenarios[].next` / `brs[].terminal` の参照が解決できない | typo 修正・narratives[].id の存在確認 |
| `narrative_entry_consistency` | 複数 narrative が同一 entry を共有するのに next が dict 分岐していない | scenarios[].next を narrative.id キーの dict に |
| `narrative_happy_unique` | `kind: happy` の narrative が 2 件以上 | happy は 1 本に統合 |
| `dangling_lang_entry` | lang に登録された名前の実体が本体モデルに無い（typo / リネーム漏れ） | lang か本体を修正 |
| `cross_bc_state_name_collision` | 複数 AGG で同名 state が lang.states のラベルで差別化されていない | lang.states を BC ごとに書き分け |
| `question_decision_link` | closed question の `decision_id` が decisions[].id に存在しない | リンク修正 |
| `agg_purpose_minlength` | aggregates[].purpose が欠落 or 30 字未満 | 「何を保証する集約か」を 30 字以上で言語化 |
| `decision_chosen_adopted` | `chosen` が `options[].name` に無い／`adopted: true` が複数、または `chosen` と不一致（`adopted` は任意。省略は違反ではない） | `chosen` を選択肢の name に合わせる。`adopted` は 1 件にするか省く |
| `decision_affects_presence` | decisions[].affects が欠落 / 空 | 影響を受ける AGG / Policy / BC を記載 |
| `err_name_quality` | errs[].err が数字入りコード風 or 1 語のみの汎用語 | 業務語彙の複合語エラー名に |
| `bc_vocabulary_collision` | lang 辞書の同名異義（同 EN 別ラベル）/ 異名同義（同ラベル別 EN） | 識別子統一 or note で Conformist/ACL 明示 |
| `crud_cmd_naming` | CMD が CRUD 風接頭辞（Create/Add/Update/Delete/Get/Set 等） | 業務行為の動詞に言い換え |
| `subdomain_classification` | コアドメイン蒸留の未実施（domains[].subs 未定義・contexts[].sub 未設定/参照切れ・CORE 0 件・全件 CORE） | domains[].subs に CORE/SUPPORTING/GENERIC を定義し contexts[].sub で割り当て |
| `transition_state_integrity` | transitions[].from/to・terminalStates が states に無い（`from: NONE` は許容）／同じ (from, via) が曖昧（to 重複 or when 欠落） | states か遷移を修正。分岐は `when` 付きで to を分ける |
| `scenario_agg_consistency` | scenarios[].agg が aggregates[] に無い（error）／scenario の evt・brs[].evt が agg.events に未宣言（warn） | agg 名を修正、または agg.events に EVT を追加 |
| `evt_ownership` | 同じ EVT を複数 AGG が events に宣言（emit 元が曖昧） | 所有 AGG を 1 つに決める |
| `policy_agg_consistency` | policies[].agg が aggregates[] に無い（error）／policies[].evt が agg.events に未宣言（warn）。agg 無しの副作用専用 POL は対象外 | agg 名を修正、または agg.events に EVT を追加 |
| `policy_cycle` | EVT→POLICY→CMD→EVT の連鎖が閉路（warn） | 意図した再試行でなければ停止条件を設ける |
| `invariant_refs` | invariants[] の agg が aggregates[] に無い／in の状態が agg.states に無い | 参照を修正 |
| `state_dead_end` | 出る遷移が無く terminalStates にも無い状態（warn） | 終端なら `aggregates[].terminalStates` に宣言、でなければ遷移を追加 |
| `undeclared_ctx` | scenarios / policies / aggregates / queries の `ctx` が contexts[] に宣言されていない（warn）。dmlctl の書き込みの後処理でも警告する | `dmlctl add <file> --to=contexts --item='{name: <ctx>, label_ja: <日本語名>}'` |
| `alt_narrative_entry` | `kind: alt` の narrative に `entry` が無い（フロー連鎖を書き始めた DML のみ・warn） | 代替の流れの起点シナリオを `entry` に書く |
| `unreachable_scenario` | どの narrative の entry からも `next` / `brs[].next` / policy で辿れないシナリオ（warn） | 連鎖でつなぐか、独立した操作なら、それを entry にした `kind: alt` の narrative を足す |
| `next_bypasses_policy` | POLICY が起動する CMD のシナリオへ、その POLICY の trg を発行しないシナリオから `next` で直結（warn） | trg を発行するシナリオを間に挟む。人が起動する経路なら actor の違うシナリオに分ける（playbook §6） |
| `policy_scenario_overlap` | POLICY とシナリオで同じ CMD の evt / agg が食い違う／副作用専用 POLICY の evt をシナリオも発行（warn） | 中身を揃えるか、どちらか一方に寄せる（playbook §6） |
| `phase_drift` | `session.phase` が中身から見た進み具合より遅れている（warn） | `dmlctl advance <file> --phase=<v>` |

**severity**: 各 finding は `severity`（`error` / `warn`）を持つ。`warn` は報告のみで終了コードに影響しない（意図的な書き方と区別できない可能性があるため）。
`cmd` が `transitions[].via` に無いことは検査しない（playbook の「AGG 生成・同一状態内の属性変更は transitions に書かない」規約で正当に起こるため）。集約間の状態前提・非同期挙動は構造チェックの対象外（モデル検査の領分）。

実行例：

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py check docs/eventstorming/<session>.dml.yaml --all         # 全観点を一括
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py check docs/eventstorming/<session>.dml.yaml --check=orphan_agg  # 個別観点
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py checks  # 観点名の一覧
```

個別チェックは JSON で `{ "check": ..., "count": N, "findings": [...] }` を stdout に出す。
`--all` は `{ "mode": "all", "checks_run", "checks_with_findings", "total_findings", "total_errors", "total_warnings", "clean": [...], "results": [...] }`
（違反ゼロの観点は `clean` に名前だけ、違反ありは `results` に詳細）。
exit code は `severity: error` が 0 件＝0、1 件以上＝1（`warn` のみなら 0）。

---

## 意味チェック観点（観点別フィルタ → LLM）

`references/checks/<name>.md` を 1 観点 1 ファイルで持つ。各 .md は
抽出条件（呼ぶべき view）・LLM へのプロンプト・期待される所見（合格/不合格の具体例）を含む。

| 観点ファイル | 評価対象 | 取得すべき view |
|---|---|---|
| `checks/scenario-rules-quality.md` | rules/errs の業務語彙適切性 | `--view=scenarios [--ctx=<bc>]` |
| `checks/saga-completeness.md` | POLICY 連鎖と Saga 完結性 | `--view=flow-causality` + `--view=policies` |
| `checks/bc-vocabulary-consistency.md` | BC 間の同義語/異義語 | `--view=bc-language` |
| `checks/agg-purpose-quality.md` | AGG の purpose 30 字以上・単一責任 | `--view=agg-detail [--name=<AggName>]` |
| `checks/causal-chain-completeness.md` | フローの因果連鎖の途切れ | `--view=flow-causality [--id=<flow-id>]` |
| `checks/decision-rationale-clarity.md` | 意思決定の why/why_not の明瞭さ | `--view=decisions` |

コマンドはすべて**リポジトリのルートから** `python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py ...` で、
オプションは `--ctx=<bc>` のように `=` でつなぐ形で書く（各 .md の例もこの形）。

### 判定語と重大度（error / warn / info）の対応

各 .md の出力は観点ごとに判定語が違う。集計・報告ではこの表で重大度にそろえる。判定はフロー／集約／決定の単位、
重大度は指摘 1 件ごとの単位なので、1 件ずつの重さは判定語より細かく付けてよい（体裁や補強の提案だけなら `info`）。

| 観点 | 問題なし | warn | error |
|---|---|---|---|
| scenario-rules-quality / agg-purpose-quality | `ok` | `needs-revision` | `critical` |
| saga-completeness | `complete` | `open-ended` | `broken` |
| causal-chain-completeness | `complete` | `gap` | `broken` |
| decision-rationale-clarity | `clear` | `vague` | `incomplete`（判断の跡がたどれない。affects の粒度不足だけなら warn） |
| bc-vocabulary-consistency | — | 同じ BC の中のゆれ・BC をまたぐ同じ概念の呼び分け（意図の記載なし）・`relation` | — （完全一致の衝突は構造チェック `bc_vocabulary_collision` が error で拾う）。`naming` は info〜warn |

**出力の形**: 既定は各 .md の JSON。人（ユーザー・ファシリテーター）が日本語の報告を求めたときは、
「重大度（error / warn / info）＋ DML のパス（例 `aggregates[name=Copy].constraints[1]`）＋ 何が問題か ＋ 直し方」
を 1 件ずつ並べた日本語の報告でよい（JSON と併記しても、JSON の代わりでもよい）。どちらでも、判定語は上の表で重大度に読み替える。

---

## 標準フロー（書き出し後に必ず実行）

1. **構造チェック** — `dmlctl check <file> --all`。違反があれば `dmlctl set/add/remove` で修正して
   再走（意味チェックの誤判定ノイズを防ぐため、0 件にしてから次へ）
2. **意味チェック** — 観点ごとに Agent を 1 件ずつ起動。入力は **view スライス + 当該 .md の指示**：

```
Agent(
  description: "EventStorming意味チェック (scenario-rules-quality)",
  prompt: """
以下の手順で評価してください。

1. `python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view \
   <session>.dml.yaml --view=scenarios` を Bash で実行し、scenarios[] スライスを得る
2. `.claude/skills/eventstorming-facilitator/references/checks/scenario-rules-quality.md` を Read
3. 同 .md の「LLM へのプロンプト」と「出力フォーマット」に従って、上記 1 のスライスを評価
4. 出力フォーマットに沿った JSON で所見を返す（日本語の報告を求められたら、重大度＋DML のパスの形でもよい。
   §判定語と重大度の対応）
"""
)
```

観点 .md と view を差し替えれば他観点にも同じパターンで適用できる（上の早見表を参照）。

**Agent は完了の通知を待ってから次に進む**: 環境によっては `run_in_background: false` を指定しても
サブエージェントが非同期で起動し、呼び出しは起動の受付だけを返す。結果（JSON の所見）が返っていない
うちに「所見への対応」へ進まない。6 観点は互いに独立なので 1 メッセージでまとめて起動してよいが、
**6 件すべての完了通知を受け取ってから**所見を集計する。通知が来ないまま次のユーザー入力に
答えるときは「意味チェックは実行中」とだけ伝え、所見を推測で書かない。

**Agent ツールが無い環境（サブエージェントの中など）では**: 6 観点を自分で順に当ててよいが、
モデルを書いた本人の評価になる。(1) 観点ごとに view を取り直し、.md の「LLM へのプロンプト」を
そのまま自分への指示として読む (2) 所見の JSON に `"self_review": true` を付ける (3) ユーザーへの報告で
「独立したレビューではない」と明記する (4) 「誤検知」と判定した所見は、理由（どの view に何が
欠けていたか）を必ず書く。ユーザーに独立した確認が要る段階（フェーズ 7 のゲート）なら、Agent の使える
環境での再実行を `actions[]` に足す。

3. **モデル検査**（`invariants[]` が 1 件以上あるとき。`quint` CLI が要る）— `dmlctl quint <file> --check`。
   TLC で集約をまたぐ性質を網羅検査し、反例・到達確認・打ち切りの深さを返す。構造チェックと意味チェックは
   「決まりが実際に効いているか」を見ないので、`invariants[]` があるならここを省かない。
   - **報告の文言を混同しない**: 「網羅して違反なし」（この変換モデルの範囲で保証）／「N 手まで網羅して違反なし」
     （打ち切り。それより深い経路は未確認）／「反例あり」／「ランダム検査で違反なし（保証ではない）」。
     構造チェックが 0 件でも「モデルが正しい」とは書かない。終了コード 3 は「違反は見つからないが確かめきれて
     いない」（打ち切り・到達の未確認・空振り・止まらない自動処理）、`liveness: 未検査` は検査していない、の意味で、どちらも「違反なし」と書かない
   - **反例が出たら**: まず変換時の警告（`⚠ 変換:`）を見る。分岐と遷移先の対応づけを推測した箇所が反例に
     絡むなら、`scenarios[].brs[].to` で遷移先を明示して再検査する（偽の反例の典型）。残った反例は
     業務上ありうるかをユーザーに 1 問 1 答で確かめる。直し方（`requires` を足す・遷移を変える・不変条件を
     外す）が決まらないうちは `questions[]` に反例の手順と候補を書いて残し、AI が先回りして直さない
   - **空振り**（`到達できない（網羅）→ 空振り`）: その不変条件は何も確かめていない。条件の状態名の誤りか、
     遷移（`from: NONE` の生成を含む）の書き漏れを疑う
   - **反例の手順の読み方**: 拒否の手には満たされなかった前提（「前提 requires: Period が OPEN でない（いま NONE）」）
     が、メッセージには出し手（「（POLICY X から）」）が出る。反例が出ても残りの不変条件は検査し直されるので、
     最後の**合否一覧**で全体を把握してから 1 件ずつ質問にする（`--first` は最初の反例で止める）
   - **切り出し**（`切り出し: 集約 3/5・シナリオ 9/15・POLICY 6/14`）: 不変条件ごとに、条件の集約に影響しうる部分だけで
     検査している（判定は全体と同じ。`--no-slice` で全体）。反例の手順にも残した操作だけが出る。外した集約の状態は
     初期値のまま表示されるので、反例の読み取りに使わない。全体が関係するときは「全体が関係する」と出る
   - **人の操作のまとめ**（`ℹ 人の操作: 出す手と配送を 1 手にまとめて探索`）: 既定。判定は変わらない。
     `⚠ 前提: 人の操作は出した直後に配送される（--fuse-human）` と出たら、「網羅して違反なし」は前提つきとして
     報告する（定時バッチが人の操作の配送待ちのあいだに走る順序は見ていない）
   - **打ち切られたら**: 出力の「状態を膨らませている要因」を読む（切り出したときは、残した集約・タイマーも出る）。POLICY と同じ CMD の System シナリオ、
     条件なしで出せる人の操作、`repeat` のタイマーが多いと膨らむ。`--timeout` を延ばしても数手しか深くならない
   - **「強すぎる前提かもしれない」警告**: 1 インスタンス抽象に合わせて、業務より強い `requires` を書いていないか
     確かめる。業務に無い前提なら外し、取り合いを見たい集約に `aggregates[].instances: 2`（1〜3）を書いて検査するか、
     反例は既知の競合として `questions[]` に残す。多重の集約では `requires` は既定で「ある件が」（「すべての件が」は `every: true`、
     「どの件も…でない」は `none: true`）、`never` に同じ集約を
     2 回書くと「別々の 2 件が同時に」、反例には件の番号（`Booking#1`）が出る。状態数は件数の累乗で増える
   - 結果は `dist/verify/<session>.check.json` に書かれ、HTML §9 に表示される（再ビルドで反映）
   - **liveness の反例**は静止検査（システム側の配送・自動処理が尽きた状態での判定）なので、次の一手が人の
     操作である性質は必ず違反になる。liveness は自動処理が最後まで運ぶ性質にだけ書く
   - **liveness の順序**（出力の `ℹ liveness の順序`・check.json の `liveness_order`）: 既定は配送・タイマー満了・
     人の操作が順不同なので、「配送中に人が割り込む」「期限より前に人が取り消す」反例が出る。これは非同期の
     本当の競合として読む（守りの遷移・前提を足すか、`questions[]` に残す）。`--instant-first` の結果は
     その競合を見ていないので「網羅して違反なし」でも競合の不在は言えない

4. **所見への対応**：
   - `verdict: ok` / `complete` / `clear` — 何もしない
   - `needs-revision` / `gap` / `open-ended` / `vague`（= warn） — 該当 DML 要素を `dmlctl set/add/remove` で修正。
     業務の事実や選び方が要るものは修正せず `questions[]` へ
   - `critical` / `broken` / `incomplete`（= error） — チャットにホットスポット候補として列挙し、ユーザーに 1 問 1 答で確認

ホットスポットの提示フォーマット例：

```
### 意味チェック所見
[scenario-rules-quality]
- [?] scenarios「会員が下取をキャンセルする」 — rule に why 不足。
      推奨: why: "...（業務文脈で言語化）"
```

---

## 因果チェック（フロー整合性のサブセット起動）

ユーザーが「フロー整合性チェック」「因果チェーンチェック」「causal check」を求めたら、
因果連鎖に関わる観点だけを抜き出して実行する：

1. **構造** — `--check=` で `flow_chain_resolution` / `unknown_evt_in_policy` / `dangling_cmd` /
   `state_reachability` / `orphan_event` の 5 観点（`--all` で代替可）。0 件にしてから次へ
2. **意味** — `checks/causal-chain-completeness.md` と `checks/saga-completeness.md` の 2 観点を
   1 Agent でまとめて起動してよい（view は `flow-causality` + `policies`）。所見は
   **ビジネス言語**（CMD / POLICY / TRIGGER 等の技術用語を使わない）で列挙させる
3. **questions[] への昇格** — 業務判断が必要な所見は `questions[]` に open で追加する：

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py add <session>.dml.yaml --to=questions \
  --item='{id: Q13, topic: "<業務的に未解決な事項>", why: "<決まると何が変わるか>", status: open}'
```

4. **結果報告** — ファシリテーター本体への返答は 1 行。
   問題なし:「因果チェック完了：問題なし」／問題あり: 追加した Q 番号と要約
