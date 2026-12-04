# pocket-modeling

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

**DML への I/O は `dmlctl.py` 経由のみ。** `docs/eventstorming/*.dml.yaml` への `Read`/`Edit`/`Write` は PreToolUse フック（`.claude/settings.json` → `scripts/hooks/block_direct_dml.py`）がブロックする。`dmlctl` の書き込み系コマンド（`init`/`set`/`add`/`update`/`remove`）は build＋validate を自動実行する。PostToolUse hook は直接書き込みがすり抜けた場合の安全網。手動編集が必要なら Claude Code の外のエディタを使う。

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
    │   ├── checks/*.md           # 意味チェック 6 観点（LLM ベース）
    │   └── ...                   # quality-check / causal-check / session-guide ほか
    ├── scripts/
    │   ├── eventstorming_build.py  # DML → HTML レンダラ（全 9 セクション）
    │   ├── validate_dml.py         # Schema 構文検証
    │   ├── dmlctl.py               # 観点別スライス I/O・構造チェック
    │   ├── dml_to_quint.py         # 【試験的】DML → Quint 変換・モデル検査
    │   └── dml_filters/            # views（17）/ checks（32）の実装
    ├── templates/event-flow.html
    └── examples/sample.dml.yaml
```

## セットアップ

1. リポジトリを clone し、ルートで [Claude Code](https://claude.com/claude-code) を起動する（`.claude/settings.json` のフックとスキルが自動で有効になる。スクリプトはリポジトリルートからの相対パスで動く。フックは `$CLAUDE_PROJECT_DIR` 基準なので、作業フォルダがサブフォルダに移っても効く）。
2. Python 3 と依存ライブラリを入れる:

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

Claude Code に話しかけるだけ。「イベントストーミングやろう」などでスキルが起動する。新規 DML は `dmlctl init` で作る。Artifact ツールが使えるセッションでは、HTML を Artifact として公開し、質問パネルに 1 問ずつ出して回答を DML に反映するグリル運用ができる（`eventstorming_build.py <dml> --artifact`、詳細は SKILL.md「Artifact 上のグリル」）。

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

> **ステータス: スパイク（試験導入）。** 仕様・DML の書き方・出力は予告なく変わりうる。結果は参考情報として扱い、違反が出なかったことを「正しい」証明とみなさない。

構文検証と LLM の意味チェックでは拾いにくい「**集約をまたぐ性質**」を、DML から [Quint](https://github.com/informalsystems/quint) の状態遷移系を機械生成して検査する。POLICY 連鎖の非同期性・メッセージ拒否・配送順の揺れを含めて、「開催完了したのに会場が仮押さえのまま」のような組み合わせが起こりうるかを探す。

**DML に書くもの**（いずれも任意）:

- `invariants[]` — 検査したい性質
  - `kind: safety` … `never` に並べた状態の組が同時に成り立ってはいけない
  - `kind: liveness` … `when` が成り立ったら、いずれ `eventually` が成り立つ
- `scenarios[].requires` / `policies[].requires` — 他集約の状態への実行前提（`{agg, in: [状態]}` の配列）。配送の条件として検査に反映される（自然文の `errs` / `rules` は読めない）
- `scenarios[].brs[].to` — その分岐で集約が移る状態。1 つの CMD に遷移先が 2 つ以上あるときに書く。書かないと分岐と遷移先を出現順で推測し（変換時に警告）、推測が外れると偽の反例が出る

```yaml
invariants:
  - name: HeldMeetupHasBookedVenue
    kind: safety
    never:
      - { agg: Meetup,       in: [HELD] }
      - { agg: VenueBooking, in: [NONE, TENTATIVE, RELEASED, CANCELLED, EXPIRED] }
    note: 開催完了したミートアップの会場は本予約のままであること
```

**実行**:

```sh
python3 $SKILL/dmlctl.py quint <file>            # .qnt を出力するだけ（既定 dist/verify/<name>.qnt）
python3 $SKILL/dmlctl.py quint <file> --check    # TLC による網羅検査（標準）
python3 $SKILL/dmlctl.py quint <file> --run      # ランダムシミュレーション（補助。保証ではない）
python3 $SKILL/dmlctl.py quint <file> --verify   # Apalache による有界の網羅検査（遅い。9 ステップで約 2 分）
```

`--check` がすること:

1. safety と liveness（静止検査）を TLC で網羅的に調べる。状態が多くて `--timeout`（既定 120 秒）で終わらなければ打ち切り、TLC が探索し終えた深さを「N 手までのすべての経路で違反なし」と報告する
2. 反例が出たら、破れた不変条件の名前と、「誰が何を出し、何が配送されて、どの集約の状態がどう変わったか」の手順に直して表示する
3. 不変条件に出てくる各状態に**到達できるか**を確かめる（`--reach-timeout` 既定 30 秒／条件、`--no-reach` で省略）。届かない条件を含む不変条件は「空振り」と警告する（違反なしでも何も確かめていない）

結果の文言は次の 4 つを区別する:

| 文言 | 意味 |
|---|---|
| 網羅して違反なし | TLC が全状態を探索し終えた。この変換モデルの範囲では保証 |
| N 手まで網羅して違反なし | 打ち切り。それより深い経路は未確認 |
| 反例あり | 違反する経路がある（変換の過大近似による偽反例はありうる） |
| ランダム検査で違反なし | `--run`。保証ではない |

`--run` は既定（`--backend=auto`）で Rust 評価器を使い、取得できない環境（GitHub に届かないクラウドのセッションなど）では TypeScript 評価器に切り替える。`--duplicates` でメッセージの重複配信を許す。`--max-steps` / `--max-samples`（既定 6000）/ `--verify-steps` で探索量を調整する。

**できないこと**:

検査するのは「どの集約がどの状態にあるか」の組み合わせと、その移り変わりの順番だけ。数や時刻は持たない。

*検査しない決まり*（`rules[]` の文章のまま残る。構造チェックも意味チェックも「効いているか」は見ない）

| 決まり | 検査しない理由 | 回避策 |
|---|---|---|
| 回数（「差し戻しは 5 回まで」） | DML に数を書く欄が無い（文章は読まない）。数を持たせると状態が掛け算で増える（0〜5 回なら約 6 倍） | 今は無し。上限つきの数を持たせる拡張は可能だが、状態の増加と引き換え |
| 金額・数量（「1 億円以上は取締役会」） | 値の範囲が無限で、全状態を数え上げる TLC では扱えない | 「通常案件／高額案件」のような**区分を状態として**モデルに書く（変換器の変更は不要） |
| 期限・時間（「期限の 3 日前に催促」「A は B より先に締め切る」） | 時刻は連続値で数え上げられない | 「期限が来た」を**いつ起きてもよい出来事**（期限切れの POLICY）として書けば検査できる（条件付き承認の期限切れはこの方式で検査済み）。期限どうしの前後関係・長さは検査できない |
| 属性・権限（「提出できるのは起案者だけ」） | 属性・アクターを状態に持たない | 権限で結果が分かれるなら、分岐（`brs`）や別のシナリオとして書く |

*抽象化による限界*

- 各集約 1 インスタンス。「申込 N 件のうち 1 件」「相談が 3 件並ぶ」のような多重度は表せない
- 自動処理（POLICY）はトリガーの EVT が起きるたびに発火する（差し戻し → 再上程のような 2 周目にも発火する）。ただし発火前に同じ EVT が重ねて起きると発火は 1 回にまとまる。複数 EVT がすべて揃うと発火する POLICY（`trgs` の mode: all）は 1 回の実行で 1 回だけ
- 分岐（`brs`）が遷移先より少なく対応づけられないときは、どの遷移先でもどの分岐 EVT も起きうる扱い（過大近似・警告）になり、偽の反例が出ることがある。`brs[].to` で明示すると防げる
- 確かめるのはモデルの中の世界だけ。モデルに書いていない業務上の事情は保証しない

*検査器による限界*

- `--check` は状態をすべて数えるので、集約・自動処理が多いモデルでは終わらない（ミートアップのモデルで 75 秒・約 430 万状態、26 手まで）。打ち切ったときは「N 手までのすべての経路で違反なし」までしか言えない
- `--run` はランダム検査なので稀な経路を見逃しうる（事業計画書のモデルでは 6000 通りで見逃した反例を、TLC が 14 秒で見つけた）
- liveness は Apalache の temporal 検査が規模的に実用外のため、「システム側の遷移が尽きた静止状態で `when` なら `eventually`」という safety に落として検査する（配送が次の利用者操作より先に起きる前提。競合は safety 側で見る）。そのため、次の一手が人の操作である性質は必ず違反になる

採用しなかった方式（Lean／Veil による証明、集約の複数インスタンス化、公平性つきの liveness）とその理由は `docs/skill-improvements/20261204-quint-reinvestigation.md`。

変換モデルの詳細は `scripts/dml_to_quint.py` 冒頭のコメントを参照。

## もっと知る

- 運用原則・命名規約・アーキテクチャ詳細 → [CLAUDE.md](./CLAUDE.md)
- ファシリテーションの進め方 → `.claude/skills/eventstorming-facilitator/SKILL.md`
- DDD モデリングルール（定義・命名・設計判断・検証観点）→ `references/ddd-playbook.md`
- DML の構文（型・enum・命名 pattern）→ `references/dml.schema.yaml`
