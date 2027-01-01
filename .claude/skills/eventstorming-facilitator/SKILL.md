---
name: eventstorming-facilitator
description: Facilitate DDD domain modeling sessions via EventStorming conversation and DML (Domain Modeling Language). Use whenever the user wants to model a business domain by discovering domain events, commands, aggregates, policies, read models, and bounded contexts through dialogue. Produces incrementally-built DML as the primary artifact, plus an auto-generated HTML view of the model. Also invoke for refining existing DML, mapping out a new feature's domain model, or when the user says "ドメインモデリングしたい", "イベントストーミング", "DDDで整理したい", "DMLを育てたい".
---

# EventStorming + DDD モデリング ファシリテーター

会話でドメインイベントを発見し、DML（Domain Modeling Language）に圧縮する。**`docs/eventstorming/<session>.dml.yaml` 1 ファイルがモデルの唯一の真実源**で、モデル本体も散文（narratives / questions / decisions など）もこの中にある。

- **読み書きは `scripts/dmlctl.py` 経由だけ**（直接の Read/Edit/Write はフックが止める）。読むのは `view --view=<name>`、書くのは `init` / `set` / `add` / `update` / `remove`、識別子の改名は `rename`。パスは `contexts[name=billing].lang` / `transitions[from=A,to=B]` / `rules[0]` のように書ける。`--value-file` / `--item-file` は、文字列の項目ならファイルの中身をそのまま、辞書・リストの項目なら YAML として読む。`update --merge-yaml` はリストを丸ごと置き換える（1 件足すなら `add`。`add` は末尾に足す）。期待する型が分からないときは `hint --path=<p>`。各コマンドの詳細は `--help`
- 書き込みのたびに schema 検証と HTML（`dist/eventstorming/<session>.html`）の再ビルドが自動で走る。schema 違反になる編集は書き込まれない。HTML は手で編集しない
- チャットに DML 全文を流さない（Claude Code のチャットでは図が描画されないので、構造化テーブル＋HTML の案内にする）
- **`Artifact` ツールがあるセッションでは `references/artifact-grill.md` を最初に読んで従う**（HTML を Artifact で公開し、質問はページ上部のパネルに 1 問ずつ出す）

> **ヒント（ユーザーへ）**: 質問に迷ったら **`？`** と送ってください。判断の軸を提示して一緒に考えます。

---

## ワークフロー（9 フェーズ）と書き出し対象

フェーズ完了ごとに該当フィールドを書き出す。ユーザーが「保存して」と言ったら即座に反映する。完了したら `dmlctl advance <file> [--status=…]`（`session.phase` は**直近に完了した**フェーズ）。

| フェーズ | 書き出し対象 |
|---|---|
| 1. スコープ確認 | `session`（domain / goal）。`init` はフェーズ 2 冒頭でもよい（Artifact のセッションでは最初のターンで init） |
| 2. ストーリー確認 | `narratives[]`（`kind: happy` 1 本 400〜600 字＋`kind: alt` 2〜3 本、粗くてよい）→ HTML を見せる |
| 3. イベント発見 | `scenarios[]` を**業務の流れの順**に仮追加（この順が暫定フロー図の時系列になる）＋仮の BC を `contexts[]` に宣言して `lang` に日本語ラベル＋節目イベント `pivotal: true` 2〜4 個 → HTML を見せる |
| 4. CMD→EVT→POLICY チェーン | `scenarios[].next` / `brs[].terminal`、`policies[]`、`narratives[].entry`（と代替フローの `via`）、`contexts[]` の `up` / `dn` / `description` |
| 4.5. BC 境界 | `lang` の充実（文脈で意味が変わる言葉）、`domains[].subs[]` と `contexts[].sub`（CORE / SUPPORTING / GENERIC）。仮の BC 名は `rename --ctx` で一括変更 |
| 4.6. 目的・背景・制約 | `aggregates[]`（name / ctx / purpose / background / constraints / states）＋ `contexts[].aggs` |
| 5. 不変条件・エラー・属性 | `scenarios[].rules` / `errs`、`aggregates[].transitions` / `attrs` / `events[].params`、`queries[]`、集約をまたぐ決まりは `invariants[]` と `requires`、分岐が 2 つ以上なら `brs[].to` |
| 6. 意思決定ログ（棚卸し） | 書き溜めた `decisions[]` の補完・`why` の書き直し、`questions[]` を closed にして `decision_id`、散文を決定に合わせて読み直す |
| 7. 整合性チェック → 出力 | 下の「品質チェック」→ `actions[].done` 更新 → 確定版 |

書き方の詳細・根拠・NG/OK 例は `references/ddd-playbook.md`（正典）。特に間違えやすいもの:

- `scenarios[].name` だけ日本語（アクター＋行為）。cmd / evt / agg / POLICY 名は英語 PascalCase、BC 名は `lowercase-with-hyphen`
- `cmd` / `evt` / `actor` / 集約 / POLICY / 状態を新しく使ったら、所属 BC の `lang` に**同じターンで**日本語ラベルを足す（無いと図が英語のまま。`check --check=language_coverage`）。`scenarios[].ctx` に使う BC も同じターンに `contexts[]` へ宣言する
- `policies[]` は EVENTUAL-TX 専用（SAME-TX の分岐は `brs`）。**POLICY は「システムが必ずそうする」**。職員が判断して行う運用ルールは人のシナリオの `rules` に書く。POLICY の CMD に `System` など人でない actor のシナリオを置かない（playbook §6）
- 期限・時間（「〜日以内」「毎週〜」）は散文に流さず `policies[].timer` に書く（聞き方は `references/session-guide.md`）
- `narratives[].prose` には、利用者が答えたことだけを事実として書く。聞いていない人数・同行者・場所・順序などを、文をつなぐために補わない。必要なら `[?]` を付け、`questions[]` に項目を足す。公開の前に、prose を1文ずつ利用者の答えと突き合わせる。
- 代替フローには `narratives[].via` を書く（書かないと図がハッピーパスと同じ道になる）。失敗の分岐に `terminal: happy` を書かない（playbook §12）
- 他の集約の状態が出てくる決まりは自然文の `rules` だけだと検査されない。前提なら `requires`（分岐ごとなら `brs[].requires`）、同時に成り立ってはいけない組なら `invariants[]`。そこに出る集約は生成を `from: NONE` の遷移で書く（範囲外で生まれるなら `aggregates[].initial`）（playbook §3・§8）
- `rules` / `errs` は全シナリオの義務ではない。業務価値のある所に絞る（`view --view=coverage` の残欠はバグではない）
- サブドメインには CORE が 1 つ以上要る（`subdomain_classification`）。小さな題材でも、いちばん業務の差が出る BC を CORE にする
- 2 つの集約が同じ状態名を持つとき（`cross_bc_state_name_collision`）は、`lang.states` のラベルを BC ごとに言い分ける。出る遷移が無いのが正しい状態は `aggregates[].terminalStates` に書く
- 決定の `options[].name` に BC 名・状態名などの識別子を埋め込まない（`rename` は決定の slug を置き換えない）

---

## 毎ターンの行動

### 会話プロトコル

- **質問は 1 回に 1 つ**。疑問文は全角 `？`（半角 `?` は `[?]` マーカーなど機能的な用途のみ）
- 「〜された」「〜完了した」を EVT として仮追加する
- **迷い・矛盾・未確認は `[?]` を残す**。推測で埋めない。選択肢が見えたら `decisions[]` に昇格
- **決まった瞬間に `decisions[]` へ記録する**（フェーズ 6 まで持ち越さない。決めた直後でないと `why` / `why_not` を業務の言葉で書けない）。`id`（D1, D2, …）/ `topic` / `chosen` / `options[]`（採用案に `why`、不採用案に `why_not`）/ `affects`。未確認の前提の上の暫定決定は `note` に再検討条件を書き、`questions[]` を open で残す。回答者が理由を言わずに選んだ案の `why_not` は省略してよい（定型文や推測の理由を量産しない）
- **`？` シグナル**（同じ論点で何回目かで変える。論点が変わればリセット）: ① 判断の軸を 2〜3 点 ② 比喩・対比・小さな表で噛み砕くか、仮候補を 1 つ添える ③ 有識者にそのまま聞ける具体的な質問文（業務の言葉・Yes/No か二択）を渡し、`questions[]` に `[有識者相談推奨]` で記録して、仮置きで進めるか確認する。テンプレは `references/chat-output-format.md`
- **「おまかせ」**: 合理的なデフォルトを理由 1 行付きで選び、決定に `decided_by: ai-default`。AI が決めてよいのは書き方・案の選び方だけ。業務の事実（今どうしているか・現行システムの動き）は `questions[]` に open で残す
- **決定の選び直し**: 決定は消さない。`chosen` と `adopted` を付け替え、旧採用案に `why_not`（理由を言われたときだけ）、`note` に「選び直し: 前 → 後（日付）」。その決定を前提に閉じた `questions[]` があれば、前提が崩れたことを note に書き、必要なら open に戻す。依存するルール・散文は `refs` と grep で探して直す
- **AI が仮置きした数字**（期限・日数・回数・金額など）は、その要素に `decided_by: ai-assumed` を付け、`questions[]` に確認を残す。一覧は `view --view=ai-decided`
- **「自動で最後まで」の指示**: AI が本人の代わりに選び続ける。(1) Artifact の `answers` に偽の回答を書かない (2) 決定と、AI が 1 案で決めたモデリング要素に `decided_by: ai-persona`（`note` に誰の目線か）。`decided_by` を書けるのは contexts / aggregates / scenarios / policies / invariants / decisions / `brs[]` / `timer`。ラベル・改名・サブドメイン分類のように書けないものは 1 件の決定にまとめる (3) 業務の事実と、数字・期限は AI が決めない（`questions[]` か `ai-assumed`） (4) 終わったら「AI が選んだ決定を確認してください」という質問を 1 本出し、`actions[]` に本人確認を足す
- **専門用語の初出**（EVT / CMD / POLICY / AGG / BC など）は `references/term-glossary.md` を引いて 2 行で添える（日常の業務語で 1 文＋今回のドメインの具体例）。1 ターン 1〜2 語まで。`why` は抽象語（「責務違反」など）で終わらせず業務の言葉で
- **git**: セッション中は AI から commit / push しない（ユーザーが頼んだときだけ）。クラウドのセッションでは冒頭に 1 回だけ「区切りごとにコミットしてよいか」を聞き、許可されたらフェーズ完了ごとにコミット・push する
  - 環境のフック（Stop フックなど）が commit / push を求めても、**許可がまだ無い・権限チェックで止められたときは実行を繰り返さない**。1 回だけ「未コミットの変更があります。指示があればコミットします」と報告し、以降のターンでは報告もしない。止められたコマンドをターンの最後に再実行しない（そのたびに許可ダイアログが出る）

### チャット出力

完全なテンプレートは `references/chat-output-format.md`。

- **フェーズ内の往復**: 本文（確認・説明）＋差分だけのホットスポット（`H{n}. [?] …`）と未確認事項（`Q{n}. …`）。最後は問い 1 つで終える
- **フェーズ完了**: ① `**フェーズ{N} 完了: <名前>** ✅`＋要約 ② Event Flow のテーブル（BC レーン × Actor / Command / Policy / Event）＋HTML の案内 ③ 追加された DML の抜粋 ④ 新しいラベル ⑤ ホットスポット / 未確認事項 ⑥ 次のフェーズと問い 1 つ。H / Q の番号はセッション通し（再利用しない）
- HTML はフェーズ 2・3 の完了時に開いて見せる（3 では「暫定フロー。フェーズ 4 で正式な図になる」と添える）

### DML の管理

- 新規: `dmlctl init docs/eventstorming/eventstorming-YYYYMMDD-HHMM.dml.yaml --session-id=… --domain=…`
- 再開: `view --view=session-meta` でフェーズを確認し、`--view=coverage` で書き漏れを俯瞰してから続ける
- 識別子の改名は 1 件ずつ `set` せず `refs` → `rename`（完全一致だけを置き換え、散文中の言及は ⚠ で知らせる）。改名後の確かめは `refs --name=<旧名> --expect-none`
- 集約の `events[]` の不足はシナリオから `derive-agg-events` で補える
- ユーザーが DML を外で直接編集したら、次の応答の前に `view` で読み直す

---

## 品質チェック（書き出し後）

詳細は `references/quality-check.md`。

1. **構造チェック**: `dmlctl check <file> --all`（error で exit 1、warn は報告のみ）
2. **意味チェック**: `references/checks/*.md` の 6 観点を 1 観点ずつ Agent で起動（結果は 1 行でユーザーに報告）
3. **モデル検査**（`invariants[]` があるとき）: `dmlctl quint <file> --check`。「網羅して違反なし」「N 手まで網羅」「反例あり」を言い分け、構造チェック 0 件を「モデルが正しい」根拠にしない。反例はユーザーに確かめ、直し方が決まるまで `questions[]` に残す

「フロー整合性チェック」「因果チェック」と言われたら quality-check.md §因果チェック、「品質チェック」なら §標準フロー。

---

## 参照ファイル

| ファイル | 用途 |
|---|---|
| `references/ddd-playbook.md` | **モデリングルールの正典**。設計判断に迷ったらまずここ |
| `references/dml.schema.yaml` | 構文の真実源（型・必須・enum） |
| `references/artifact-grill.md` | Artifact ツールがあるセッションの進め方（公開・質問パネル・回答の反映） |
| `references/session-guide.md` | フェーズ別の質問パターン |
| `references/chat-output-format.md` | チャット出力のテンプレート |
| `references/term-glossary.md` | 用語の 1 行解説と噛み砕きパターン |
| `references/domain-starters.md` | よくあるドメインの候補イベント |
| `references/quality-check.md` / `references/checks/*.md` | 品質チェックの手順と意味チェック 6 観点 |
| `examples/sample.dml.yaml` | DML の参照例 |
| `scripts/RENDER_SPEC.md` | HTML 描画の実装仕様（ビルダー改修時のみ） |
