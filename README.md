# pocket-modeling

業務の流れとルールを、AI と話しながらドメインモデルに整理する Claude Code 用のスキル集。

<p align="center">
  <img src="docs/assets/pocket-modeling-promo.svg" alt="pocket-modeling 紹介動画: 話しかけるだけでドメインモデルが育ち、検証済みの YAML と閲覧用 HTML になる" width="880">
</p>


EventStorming／DDD のドメインモデリングを **対話で進めるためのファシリテータースキル一式** を抱えるナレッジリポジトリ。アプリケーションコードは持たず、AI（Claude Code）と人間がモデルを育てるための仕組みと、その生成物だけを管理する。

## 何ができるか

「このドメインを整理したい」と話しかけると、Claude Code が EventStorming の流儀でドメインイベント・コマンド・集約・ポリシー・リードモデル・境界づけられたコンテキストを会話から発見し、**DML（Domain Modeling Language、YAML）** に情報圧縮していく。DML から閲覧用の HTML が自動生成され、ストーリー・フロー図・意思決定ログなどが一望できる。

呼び出しの合図（例）:

- 「ドメインモデリングしたい」「イベントストーミングやろう」
- 「DDD で整理したい」「DML を育てたい」
- 既存 DML のリファイン、新機能のドメインモデル起こし

## 生成物

| 種類 | パス | 役割 |
| --- | --- | --- |
| DML（真実源） | `docs/eventstorming/<session>.dml.yaml` | AI が `dmlctl` 経由で育てる唯一のソース |
| HTML（派生物） | `dist/eventstorming/<session>.html` | DML から機械生成。`dist/` は gitignore 済み、**手編集しない** |

セッションは `eventstorming-YYYYMMDD-HHMM` 形式で保存する。

## パイプライン

DML → HTML の **片方向** パイプライン。AI も人間も DML 側だけを触る。

```
docs/eventstorming/*.dml.yaml ──┬──→ eventstorming_build.py ──→ dist/eventstorming/*.html
                                ├──→ validate_dml.py   (JSON Schema 構文検証)
                                └──→ dmlctl.py         (views / checks / set / add / remove)
```

**DML への I/O は `dmlctl.py` 経由のみ。** `docs/eventstorming/*.dml.yaml` への `Read`/`Edit`/`Write` は PreToolUse フック（`.claude/settings.json` → `scripts/hooks/block_direct_dml.py`）がブロックする。`dmlctl` の書き込み系コマンド（`init`/`set`/`add`/`update`/`remove`）は build＋validate を自動実行する。手動編集が必要なら Claude Code の外のエディタを使う。

## ディレクトリ構成

```
.
├── CLAUDE.md                     # Claude Code 向けの運用ガイド（開発者も必読）
├── docs/
│   ├── eventstorming/            # DML セッションファイル（真実源）
│   └── skill-improvements/       # スキル改善メモ
├── dist/eventstorming/           # 生成 HTML（gitignore）
└── .claude/skills/eventstorming-facilitator/
    ├── SKILL.md                  # ファシリテーション ワークフロー（9 フェーズ）
    ├── references/
    │   ├── ddd-playbook.md       # DDD モデリングルールの正典（概念軸で横断集約）
    │   ├── dml.schema.yaml       # DML の JSON Schema（Draft 2020-12）
    │   ├── artifact-grill.md     # Artifact 上のグリルの進め方（Artifact ツールがあるとき）
    │   ├── checks/*.md           # 意味チェック 6 観点（LLM ベース）
    │   └── ...                   # quality-check / causal-check / session-guide ほか
    ├── scripts/
    │   ├── eventstorming_build.py  # DML → HTML レンダラ（全 11 セクション）
    │   ├── validate_dml.py         # Schema 構文検証
    │   ├── dmlctl.py               # 観点別スライス I/O・構造チェック
    │   ├── dml_to_quint.py         # 【試験的】DML → Quint 変換・モデル検査
    │   └── dml_filters/            # views（17）/ checks（32）の実装
    ├── templates/event-flow.html
    └── examples/sample.dml.yaml
```

## セットアップ

1. リポジトリを clone し、ルートで [Claude Code](https://claude.com/claude-code) を起動する（`.claude/settings.json` のフックとスキルが自動で有効になる。スクリプトはリポジトリルートからの相対パスで動く。フックは `$CLAUDE_PROJECT_DIR` 基準なので、作業フォルダがサブフォルダに移っても効く）。
2. Python 3.10 以上と依存ライブラリを入れる:

```sh
pip install -r .claude/skills/eventstorming-facilitator/requirements.txt
```

Claude Code のセッション開始時には SessionStart フック（`.claude/hooks/session-start.sh`）が同じものを入れる（入っていれば何もしない）。クラウドの新しいセッションでも、最初の `dmlctl init` が依存不足で落ちない。

- `pyyaml` / `jsonschema` — 検証・ビルド用
- `ruamel.yaml` — `dmlctl` の構造化編集（set/add/remove、コメント・引用形式を維持）用

3. （任意・試験的）集約をまたぐ不変条件のモデル検査（`dmlctl quint`、[後述](#試験的-quint-による集約またぎのモデル検査)）を使う場合のみ Node.js と Quint CLI:

```sh
npm i -g @informalsystems/quint
```

標準の検査（`--check`）は TLC を使う。TLC は Quint が初回に取得する Apalache の配布物に入っているので、別に入れるものは無い（Java 21 以上が要る）。

4. 動作確認:

```sh
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py build --all
open dist/eventstorming/*.html   # または任意のブラウザで開く
```

5. （任意・クラウドのセッション向け）セッションの成果を自動でコミットさせる。クラウドのコンテナは破棄されると未コミットのファイルが消える。スキルは既定ではユーザーの指示なしに git を操作しないが、セッション冒頭に「区切りごとにコミットしてよいか」を 1 回だけ聞く。権限の確認で毎回止まらないようにするには、`.claude/settings.local.json`（自分だけ）か `.claude/settings.json`（チーム全体）に、対象を絞った許可を書く:

```json
{
  "permissions": {
    "allow": [
      "Bash(git add docs/eventstorming/*)",
      "Bash(git add docs/skill-improvements/*)",
      "Bash(git commit -m *)",
      "Bash(git push -u origin *)"
    ]
  }
}
```

`git add -A` や `git push --force` は含めない（セッションの DML と改善メモ以外を巻き込まないため）。

### 使い始める

Claude Code に話しかけるだけ。「イベントストーミングやろう」などでスキルが起動する。新規 DML は `dmlctl init` で作る。Artifact ツールが使えるセッションでは、HTML を Artifact として公開し、質問パネルに 1 問ずつ出して回答を DML に反映するグリル運用ができる（`eventstorming_build.py <dml> --artifact`、詳細は `references/artifact-grill.md`）。

## よく使うコマンド

```sh
SKILL=.claude/skills/eventstorming-facilitator/scripts

# 観点別スライス取得（コンテキスト節約。大きい DML は全文 Read しない）
python3 $SKILL/dmlctl.py views                                   # view 名一覧
python3 $SKILL/dmlctl.py view <file> --view=<name> [--ctx=... --name=...]

# 構造化編集
python3 $SKILL/dmlctl.py set    <file> --path=<a.b.c>   --value=<yaml-literal>
python3 $SKILL/dmlctl.py add    <file> --to=<list-path> --item=<yaml-literal>
python3 $SKILL/dmlctl.py remove <file> --path=<a.b.c>

# パスの期待型ヒント（書き込み前の型確認。ファイル引数不要）
python3 $SKILL/dmlctl.py hint --path=<a.b.c>          # 例: queries.users / scenarios[].brs[].pol

# セッション進行（phase 前進・action 完了トグル）
python3 $SKILL/dmlctl.py advance <file> [--phase=<v>] [--status=<text>]
python3 $SKILL/dmlctl.py action  <file> --id=<id> [--not-done]

# 識別子の横断検索 / 一括リネーム（用語統一・state 改名。--ctx で BC 内に限定可）
python3 $SKILL/dmlctl.py refs   <file> --name=<identifier>
python3 $SKILL/dmlctl.py rename <file> --from=<old> --to=<new> [--ctx=<bc>] [--dry-run]

# 構造チェック（LLM 不要）
python3 $SKILL/dmlctl.py checks                                  # check 名一覧
python3 $SKILL/dmlctl.py check <file> --all                      # 全観点を一括実行（clean/results サマリ）
python3 $SKILL/dmlctl.py check <file> --check=<name>             # 個別観点

# 新規 DML 作成（テンプレートから session 入りの空 DML を生成）
python3 $SKILL/dmlctl.py init <file> --session-id=<id> --domain=<name> [--goal=...]

# 【試験的】集約またぎの不変条件検査（DML の invariants[] を Quint に変換し TLC で網羅検査。quint CLI 必須）
python3 $SKILL/dmlctl.py quint <file> --check

# 検証 / ビルド（dmlctl の書き込み系は自動実行。手動は補助用途）
python3 $SKILL/validate_dml.py <file>.dml.yaml
python3 $SKILL/eventstorming_build.py <file>.dml.yaml
python3 $SKILL/eventstorming_build.py --all                      # 全件
python3 $SKILL/eventstorming_build.py --watch                    # 監視モード
```

## 2 段の検証

- **構文 validity** — `validate_dml.py` が JSON Schema で機械検証。Schema 通過は必要条件であって十分条件ではない
- **意味 validity** — 参照の実在・因果整合・モデル品質は `references/checks/*.md` の 6 観点を LLM（Agent tool）で 1 つずつチェックする。詳細は `references/quality-check.md`
- （`invariants[]` があるとき）**集約をまたぐ決まり** — 上の 2 段は「決まりが実際に効いているか」を見ないので、`dmlctl quint <file> --check` でモデル検査する（[後述](#試験的-quint-による集約またぎのモデル検査)）

## 試験的: Quint による集約またぎのモデル検査

> **ステータス: 試験導入。** DML の書き方・出力は変わりうる。「違反なし」の意味は[結果の読み方](#結果の読み方)のとおりで、モデルの外の現実まで正しいとは言わない。

### 何が見つかるか

業務の決まりが、**複数の担当・自動処理が同時に動いても本当に守られるか**を、起こりうるすべての順番を機械に試させて確かめる。破れる順番があれば「誰が何をして、何が届いて、どう壊れるか」の手順で示す。

構文検証と LLM の意味チェックは「書き方が正しいか」「筋が通っているか」を見るが、「決まりが実際に効いているか」は見ない。人が頭で流れを追うときは「提出 → 判定 → 上程」の順にしか考えないが、実際の業務では連絡は順番どおりに届くとは限らない。その入れ替わりで初めて起きる穴を、この検査が拾う。

### 実例: 古い版の判定のまま経営会議へ

事業計画書のモデル（`eventstorming-20261128-0900`）には「経営会議で審議している間は、計画書は書き換わらない」という決まりがある。構造チェックはエラー 0 件、ランダム検査を 6000 通り回しても「問題なし」だった。`--check` は 14 秒でこう返した:

```text
❌ safety: 反例あり（18 手、14 秒）
  破れた不変条件: NoPlanChangeWhileUnderExecutiveReview
   …
  10. Proposer が「起案者が中身を確かめて提出する」（BusinessPlan.SubmitPlan）を出す
  11. BusinessPlan.SubmitPlan を配送 → BusinessPlan: REVISED → SUBMITTED（PlanSubmitted）
  12. BusinessPlan.RevisePlan を配送 → BusinessPlan: SUBMITTED → REVISED（PlanRevised）
  13. ReviewAgent が「AIエージェントが一次判定する」（PreliminaryJudgment.JudgePlanPreliminarily）を出す
   …
  16. PreliminaryJudgment.JudgePlanPreliminarily を配送 → PreliminaryJudgment: NONE → PASSED（PreliminaryJudgmentPassed）
  17. Proposer が「起案者が判定結果を見て経営会議に上げる」（ApprovalCase.EscalateToExecutiveMeeting）を出す
  18. ApprovalCase.EscalateToExecutiveMeeting を配送 → ApprovalCase: NONE → ESCALATED（PlanEscalated）
✅ liveness（静止検査）: 網羅して違反なし（10 秒、31,300 状態）
```

提出の直後に AI エージェントの「直し」が先に届いて計画書が修正中に戻り、その間に**直す前の版**への一次判定が通って、起案者が経営会議に上げてしまう。直し方（上程の前提に「計画書が提出済み」を足す／判定を版にひもづける）は業務の判断なので、AI は直さず未確認事項 Q13 として DML に残している。

### 仕組み

DML を、機械が全手を読めるボードゲーム（[Quint](https://github.com/informalsystems/quint) の状態遷移系）に翻訳して、TLC（明示状態のモデル検査器）で全手を読む。

| 業務の言葉（DML） | ゲームでの役割 |
|---|---|
| 集約（計画書・判定・承認案件） | **駒**。「下書き」「提出済み」「審議中」などの状態（`states` / `transitions`）を持つ |
| 人や AI の操作（シナリオの CMD） | **依頼の手紙を出す** |
| 依頼の処理 | **手紙が届く**。いつ届くかは決まっておらず、出した順に届くとも限らない |
| 自動処理（POLICY） | 「〜が起きたら手紙を出す」**係**。きっかけの出来事が起きるたびに動く |
| 受け付けられない依頼 | 届いても**突き返される**（状態が合わない、前提 `requires` を満たさない） |
| 決まり（`invariants[]`） | 「この駒の組み合わせは絶対ダメ」「こうなったら、いずれこうなる」 |

TLC は将棋の全手読みと同じく、1 手先をすべて → 2 手先をすべて …と広げる。そのため見つかる反例は最短の手順で、途中で打ち切っても「N 手までは全部読んだ」と言える。ランダム検査（`--run`）はサイコロで何千局か指すだけなので、稀な順番を見逃す。

### DML に書くもの

どれも任意。どの決まりをどこに書くかは `references/ddd-playbook.md` §3「決まりの書き分け」が正典。

| キー | 書くもの |
|---|---|
| `invariants[]`（`kind: safety`） | 同時に成り立ってはいけない状態の組（`never`） |
| `invariants[]`（`kind: liveness`） | `when` が成り立ったら、いずれ `eventually` が成り立つ。**自動処理が最後まで運ぶ性質にだけ**書く（人の操作を待つ性質は必ず違反になる） |
| `scenarios[].requires` / `policies[].requires` | その操作を受け付ける**他の集約の状態**（`{agg, in: [状態]}`）。満たさない依頼は突き返される |
| `scenarios[].brs[].to` | 分岐ごとの行き先の状態。1 つの操作に行き先が 2 つ以上あるとき（承認／条件付き承認／差し戻し／却下など）に書く。書かないと並び順で推測し（警告が出る）、外れると偽の反例が出る |
| `transitions[]` の `from: NONE` | 集約の生成。検査に出てくる集約は生成を書く（書かないと「まだ無い」を区別できず、偽の反例が出る） |

```yaml
# 抜粋（scenarios の ctx / actor などは省略）
invariants:
  - name: HeldMeetupHasBookedVenue
    kind: safety
    never:
      - { agg: Meetup,       in: [HELD] }
      - { agg: VenueBooking, in: [NONE, TENTATIVE, RELEASED, CANCELLED, EXPIRED] }
    note: 開催完了したミートアップの会場は本予約のままであること

scenarios:
  - name: 起案者が判定結果を見て経営会議に上げる
    cmd: EscalateToExecutiveMeeting
    requires:
      - { agg: BusinessPlan, in: [SUBMITTED] }   # 提出済みの計画書だけ上げられる
  - name: 経営会議が最終判断する
    cmd: DecideOnPlan
    brs:
      - { cond: 議長が、進めてよいと決めた, evt: PlanApproved, to: APPROVED }
      - { cond: 議長が、条件を満たせば進めてよいと決めた, evt: PlanConditionallyApproved, to: CONDITIONALLY_APPROVED }
```

（`requires` の例は Q13 の直し方 (a) を書いた場合。いまのモデルには入っていない）

### 使い方

`quint` CLI が要る（[セットアップ](#セットアップ) 3）。

```sh
python3 $SKILL/dmlctl.py quint <file> --check    # 標準。TLC で網羅検査 → 反例の要約 → 到達確認
python3 $SKILL/dmlctl.py quint <file>            # .qnt を出力するだけ（既定 dist/verify/<name>.qnt）
python3 $SKILL/dmlctl.py quint <file> --run      # ランダム検査（補助。保証ではない）
python3 $SKILL/dmlctl.py quint <file> --verify   # Apalache による有界の網羅検査（遅い。9 ステップで約 2 分）
```

`--check` がすること:

1. **safety と liveness を TLC で網羅検査する**。状態が多くて `--timeout`（既定 120 秒）で終わらなければ打ち切り、探索し終えた深さを報告する
2. **反例を手順に直す**。破れた不変条件の名前と、「誰が何を出し、何が配送されて、どの集約の状態がどう変わったか」
3. **止まらない自動処理の検査**（liveness があるとき）。自動処理が輪になって回り続ける経路を探す
4. **到達確認**。不変条件に出てくる各状態にそもそも届くかを確かめる（`--reach-timeout` 既定 30 秒／条件、`--no-reach` で省略）。届かなければ「空振り」と警告する

どの検査も、不変条件（到達確認は条件）ごとに**影響しうる部分だけを切り出した写し**で行う（「切り出し: 集約 3/5・シナリオ 9/15・POLICY 6/14」と出る。check.json の `invariants[].slice`）。外すのは、その条件が読む集約の状態を変えうる操作・自動処理・前提に関係しないものだけなので、判定は切り出さない場合と同じ（`--no-slice` で全体を検査）

人の操作は、出す手と配送を **1 手にまとめて**探索する（反例では「X が「…」を出す → すぐ配送 → 集約: A → B」と 1 行で出る）。人のメッセージが配送待ちのあいだの割り込みは、割り込みが先に起きてから人が出す順序と同じ結果になるので、人でない actor の自発操作（定時バッチ）が無く `--duplicates` でもないモデルでは判定は変わらない。自発操作があるモデルではまとめない（liveness で自発操作を先に起こす範囲が変わるため）。`--fuse-human` でそれでもまとめられるが、結果は「人の操作は出した直後に配送される前提」つきになる（出力・check.json の `assumptions`・HTML §9 に出る）。`--no-fuse` でまとめない

ファシリテーションでは、フェーズ 7 の品質チェックの 3 段目として回す（`references/quality-check.md` §標準フロー 3）。

そのほかのオプション: `--run` の評価器は `--backend=auto`（既定。Rust 評価器を取得できない環境では TypeScript 評価器に切り替える）。`--duplicates` でメッセージの重複配信を許す（safety だけを検査する。メッセージが残り続けて静止状態が無く、liveness の静止検査は必ず通ってしまうので「未検査」と報告する）。`--max-steps` / `--max-samples`（既定 6000）/ `--verify-steps` で探索量を調整する。

### 結果の読み方

| 文言 | 意味 |
|---|---|
| 網羅して違反なし | すべての状態を調べ終えた。**このモデルの範囲では**保証 |
| N 手まで網羅して違反なし | 打ち切り。N 手までのすべての順番では破れないが、それより長い順番は未確認。N は控えめに数える（TLC が報告する深さから、生成途中の段・初期状態・並列処理のずれの分として 3 を引く） |
| 反例あり | 破れる順番がある（下の「偽の反例」に注意） |
| ランダム検査で違反なし | `--run` の結果。**何も保証しない** |
| 到達できない（網羅）→ 空振り | その決まりは一度も試されていない。状態名の誤りか、遷移（生成の `from: NONE` を含む）の書き漏れを疑う |

終了コード: 0 = 網羅して違反なし／1 = 反例あり／2 = 実行の失敗／3 = 違反は見つからないが確かめきれていない（打ち切り・到達確認の未確認・空振り・止まらない自動処理）。0 だけを「違反なし」と扱う。

**壊れたモデルの扱い**: 検査は止めずに `⚠ 変換:` で知らせる。遷移の `from` / `to` が `states` に無い、遷移の `via` を出す操作が無い（綴り違い）、`agg` が `aggregates[]` に無い、自動処理の起点の EVT を誰も出さない、`requires` / `invariants[]` の状態名が `states` に無い、など。`agg` を書き忘れた scenario / policy は、同じ CMD の遷移を持つ集約が 1 つに決まればそれで補う（補わないと、自動処理の出す操作が「いつでも出せる利用者操作」になって偽の反例が出る）。壊れ方 42 パターンと期待する結果は `scripts/tests/broken_models.py` と `test_dml_to_quint.py` にある。

**止まらない自動処理**: liveness があるときは、自動処理（POLICY）が輪になって人の操作なしで回り続ける経路が無いかも調べる。あると、その経路は静止しないので liveness の検査が素通りする（輪の先の違反が隠れる）。見つけたら輪の手順を示し、終了コード 3 にする。意図した再試行なら、回数の上限や打ち切りの分岐をモデルに書く。

**反例が出たら**: まず `⚠ 変換:` の警告を見る。分岐の行き先を推測した箇所が反例に絡むなら `brs[].to` を書いて再検査する（偽の反例の典型）。残った反例は業務上ありうるかを確かめ、直し方が決まるまでは `questions[]` に残す。

### できないこと

検査するのは「どの集約がどの状態にあるか」の組み合わせと、その移り変わりの順番だけ。数や時刻は持たない。

*検査しない決まり*（`rules[]` の文章のまま残る。構造チェックも意味チェックも「効いているか」は見ない）

| 決まり | 検査しない理由 | 回避策 |
|---|---|---|
| 回数（「差し戻しは 5 回まで」） | DML に数を書く欄が無い（文章は読まない）。数を持たせると状態が掛け算で増える（0〜5 回なら約 6 倍） | 今は無し。上限つきの数を持たせる拡張は可能だが、状態の増加と引き換え |
| 金額・数量（「1 億円以上は取締役会」） | 値の範囲が無限で、全状態を数え上げる TLC では扱えない | 「通常案件／高額案件」のような**区分を状態として**モデルに書く（変換器の変更は不要） |
| 期限・時間（「期限の 3 日前に催促」「A は B より先に締め切る」） | 時刻は連続値で数え上げられない | 「期限が来た」を**いつ起きてもよい出来事**（期限切れの POLICY）として書けば検査できる（条件付き承認の期限切れはこの方式で検査済み）。期限どうしの前後関係・長さは検査できない |
| 属性・権限（「提出できるのは起案者だけ」） | 属性・アクターを状態に持たない | 権限で結果が分かれるなら、分岐（`brs`）や別のシナリオとして書く |

*抽象化による限界*

- 既定は各集約 1 インスタンス。`aggregates[].instances: N`（1〜3）で同じ種類の集約を N 件同時に扱える（「同じ枠を 2 人が取り合う」「誰かの繰り上げ中に別の人が取り消す」）。`requires` が多重の集約を指すと既定は「ある件が」の意味（∃）。状態の条件（`requires` / `brs[].requires` / `never` / `when` / `eventually`）に `every: true` を書くと「すべての件が」（∀）、`none: true` で「どの件も…でない」（例: 「キャンセル待ちが誰もいなければ枠を戻す」は `{agg: WaitlistEntry, none: true, in: [WAITING]}`）。1 件の集約では `every` は既定と同じ、`none` は「…でない」、safety の `never` に同じ多重の集約を 2 回書くと「別々の 2 件が同時に」、liveness は件ごと。件どうしの結び付き（どの枠をどの申込が持つか）は持たない。状態数は件数の累乗で増える
- 自動処理（POLICY）はトリガーの EVT が起きるたびに発火する（差し戻し → 再上程のような 2 周目にも発火する）。ただし発火前に同じ EVT が重ねて起きると発火は 1 回にまとまる。複数 EVT がすべて揃うと発火する POLICY（`trgs` の mode: all）は、前回の発火より後に全 EVT がまた揃えば再び発火する
- 分岐（`brs`）が遷移先より少なく対応づけられないときは、どの遷移先でもどの分岐 EVT も起きうる扱い（過大近似・警告）になり、偽の反例が出ることがある。`brs[].to` で明示すると防げる
- 分岐が 2 つ以上あって `brs[].to` が無いときは、遷移先が 1 つでも「先頭の分岐が遷移、残りは状態不変」と出現順で推測する（警告）。失敗の分岐を先に書いていると外れる
- 同じ CMD のメッセージは同時に 1 通しか配送待ちにならない。配送前に同じ CMD がもう一度送られても 1 通にまとまるので、「2 通目が状態の変わったあとに届く」競合は検査されない（重ねて届く場合は `--duplicates` の safety で見る）
- `requires` は出し手（シナリオ・POLICY）ごとに別のメッセージとして扱う（反例には「Slot.CancelBooking（POLICY X から）」のように出し手が出る）。遷移（`from`）ごとに前提を変えることはできない。分岐ごとの前提は `brs[].requires`（前提を満たす分岐だけが選ばれる）
- POLICY と同じ CMD を持つ、人でない actor（`System` / `Scheduler` / `Timer` / `Batch`、名前が `Robot` / `Agent` / `Bot` で終わるもの）のシナリオは、人がいつでも出せる操作にせず、POLICY の配送でだけ起きる扱い（`⚠ 変換:` で知らせる）。人でない actor の自発的な操作（定時バッチなど）は、liveness では「受け付けられるとき、人の操作のあいだに各 1 回は必ず起きる」と近似する（自発操作どうしの輪は見ない）
- タイマー（`policies[].timer`）は、起点の EVT の後に保留され、`cancel_on` が先に起きたら消え、受け付けられるようになったら満了する。満了は人の操作と順不同（liveness でも人より先とはしないので、期限内の取り消し・受け取りも探索する）。待つ時間の長さとタイマー同士の順序は表さない
- 外部の BC（`contexts[].external`）の操作は、いつ起きてもよい・起きなくてもよい扱い（liveness で必ず起きるとはしない）
- 1 インスタンス抽象（instances 未指定）のため、人の操作に業務より強い `requires`（他の集約の途中状態を除く前提）を書きがち。変換はこれを「強すぎる前提かもしれない」と警告する。代わりに、前提を足さずに取り合いを見たい集約に `instances: 2` を書いて検査するか、反例を既知の競合として `questions[]` に残す書き方がある（`dml_to_quint.py` 冒頭に例）
- 確かめるのはモデルの中の世界だけ。モデルに書いていない業務上の事情は保証しない

*検査器による限界*

- `--check` は状態をすべて数えるので、集約・自動処理が多いモデルでは終わらない（ミートアップのモデルで 75 秒・約 430 万状態、24 手まで）。不変条件ごとの切り出しは集約の状態単位なので、条件の集約に前提・next・自動処理でつながる集約は丸ごと残る（保険金請求のモデルでは 5 集約すべてが残り、外せたのは通知だけの POLICY など 4 個。safety は 600 秒で 34 手まで）。打ち切ったときは「N 手までのすべての経路で違反なし」までしか言えない。打ち切ったときは、状態を膨らませている要因（条件なしで出せる操作の数・自動処理とタイマーの数・集約の状態の積など）と減らす手がかりを出す
- 反例が出たら、破れた不変条件を除いて残りを検査し直し、最後に不変条件ごとの合否一覧を出す（`--first` で最初の反例で止める）。結果は `dist/verify/<session>.check.json` にも書き（`--json` で変更可）、HTML の §9 に表示される
- `--run` はランダム検査なので稀な経路を見逃しうる（事業計画書のモデルでは 6000 通りで見逃した反例を、TLC が 14 秒で見つけた）
- liveness は Apalache の temporal 検査が規模的に実用外のため、「システム側の遷移が尽きた静止状態で `when` なら `eventually`」という safety に落として検査する。配送・自動処理の発火・タイマー満了・人の操作は順不同に探索するので、配送中に人の操作が割り込む競合も liveness の反例になる（状態数は safety 並み）。人でない actor の自発操作だけは受け付けられるようになったら配送まで含めて人より先に起きる前提。liveness が打ち切られるときは `--instant-first`（即時の配送を人の操作より先に済ませる。状態は大きく減るが競合は見ない。check.json の `liveness_order` に残る）。次の一手が人の操作である性質は必ず違反になる

### 参考

- 採用しなかった方式（Lean／Veil による証明、公平性つきの liveness。集約の複数インスタンス化は後に `instances` として採用）とその理由、検査器の比較 → `docs/skill-improvements/20261204-quint-reinvestigation.md`
- 変換モデルの詳細（駒・手紙・係の正確な定義、分岐と行き先の対応づけの規則） → `scripts/dml_to_quint.py` 冒頭のコメント

## もっと知る

- 運用原則・アーキテクチャ詳細 → [CLAUDE.md](./CLAUDE.md)
- ファシリテーションの進め方 → `.claude/skills/eventstorming-facilitator/SKILL.md`
- DDD モデリングルール（定義・命名・設計判断・検証観点）→ `references/ddd-playbook.md`
- DML の構文（型・enum・命名 pattern）→ `references/dml.schema.yaml`
