# scenario-rules-quality

シナリオの `rules[]` / `errs[]` が **業務語彙で正しく書かれているか** を LLM で評価する観点。

## 抽出条件

事前に DML から該当スライスを取得する（リポジトリのルートで実行）：

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=scenarios [--ctx=<bc>] [--name=<シナリオ名 or CMD 名>]
```

返り値の `scenarios[]` の各要素を 1 件ずつ評価対象とする。LLM へは次のどれかに当たる scenario を渡す
（どれにも当たらない、rules / errs / brs.cond / requires がすべて空の単純な導線・通知のシナリオは対象外。playbook §3
「全 scenario 義務ではない」）:

- `rules[]` か `errs[]` を持つ（**errs だけあって rules が空**のものも含める。err が守っている不変条件が書かれていない印）
- `brs[].cond` に業務ルール（「〜なら受け付ける」「〜の間だけ」）を持つ
- `requires` を持つ

## LLM へのプロンプト

```
あなたは DDD と EventStorming のレビュアーです。以下の scenario の rules[] / errs[] / brs[].cond / requires を読み、
業務語彙として適切かを評価してください。

評価観点:
1. rule は **不変条件**（CMD 実行可能性の事前条件・状態遷移後の事後条件）になっているか。
   実装詳細（SQL / API / DB 制約）ではなく、業務ルールとして読めるか。手順の命令文（「〜を確認して〜する」）は
   不変条件として読めないので、「〜のときだけ〜できる」の形に直す提案をする。
2. err.cond は **業務的に意味のある違反条件** になっているか。`null check failed` のような
   実装エラーではなく、`Quote already consumed`（業務状態の違反）になっているか。
3. （構造チェックが見る。ここでは見ない — err.err の命名は schema と `err_name_quality` の担当）
4. rule.why と err.when が省略されている、または中身が薄い場合、補強の余地があるか提案する。
   - rule.why は rule の言い換えでなく、業務・利用者への影響を書く
   - **err.when は「どの業務の場面で、なぜそれが違反になるか」**（playbook §3。errs[] に why が無いので業務の理由は
     when に書く）。「予約の受付時」のように場面（タイミング）だけで理由が無いものは info で補強を提案する
5. **errs があるのに rules が空**のシナリオ: err が守っている不変条件を rule として書くよう提案する。
   逆に、業務価値の高いシナリオ（goal の中心・決定 decisions が効いている箇所）で rules も errs も空なら指摘してよい。
6. **brs[].cond に業務ルールが書かれている**とき: 分岐の条件そのものは brs でよいが、それが常に守る決まりなら
   rules にも不変条件として書く（cond は「どちらへ進むか」、rule は「破ってはいけないこと」）。
7. **他の集約の状態に触れる rule / err は `requires` と対で書く**（playbook §3）。「延滞中は予約できない」
   「取り置きが連絡済みのときだけ貸し出せる」のように別の集約の状態が出てくるのに `requires` が無ければ指摘する
   （自然文だけでは何も検査されない）。
8. **err の条件と requires が食い違っていないか**。例: err は「期限が過ぎた」（時刻で判定）なのに、requires は
   「予約が NOTIFIED」（状態で判定）で、期限切れが状態になるまでの間はどちらで判定するのか決まらない。
   時刻と状態のずれる時間帯があるなら、rule で判定の基準を 1 つに決めるか questions[] に残すよう提案する。
9. **記述言語のそろい**: rule は英語でも日本語でもよいが、1 つのモデルの中ではそろえる
   （rules は英語・errs.cond は日本語のような混在は info で指摘）。

入力 scenario (YAML):
{{scenario_yaml}}

出力フォーマット:
[
  {
    "scenario": "<scenario.name>",
    "verdict": "ok" | "needs-revision" | "critical",
    "findings": [
      { "kind": "rule"|"err"|"brs"|"requires", "index": N, "issue": "<日本語の指摘>", "suggestion": "<日本語の改善案>" }
    ]
  }
]
```

判定語と error / warn / info の対応、日本語の報告（重大度＋DML のパス）で返してよい場合は
[`../quality-check.md`](../quality-check.md) §判定語と重大度の対応。

## 期待される所見

- ✅ 合格: `rule: Quote must be in CALCULATED state when consumed`、`err.cond: Quote already consumed`
- ❌ 不合格例:
  - `rule: SELECT * FROM quotes WHERE id = ?`（実装詳細）
  - `err.cond: pointer is null`（実装エラー）
  - `errs: [{cond: 延滞中, err: PatronHasOverdueItems}]` だけで rules も requires も無い（他集約の状態の前提が検査されない）
- 補強推奨: `why` 不在の rule、`when` 不在または場面だけの err

## 根拠となるルール（正典は playbook §3）

rule=不変条件か・err=業務エラーか（実装エラー除外）・`errs[]` に `why` は無く `when` に書く・
他の集約の状態に触れる決まりは `requires` か `invariants[]` と対で書く、の各ルールの
**正典は [`../ddd-playbook.md`](../ddd-playbook.md) §3 不変条件・エラー**。
業務エラー vs 実装エラーの判別表（スケジューラ誤発火・null pointer・API タイムアウト・並行制御の衝突を
除外する基準）と NG/OK の書き換え例も playbook §3 にある。本観点の LLM は、その基準に照らして
実際の rules/errs が業務語彙になっているかを評価する。

## 連携する構造チェック

- 先に `dmlctl check <file> --check=dangling_cmd` で参照整合性を確認すること
- 命名規約（PascalCase）違反は JSON Schema 検証が拾うため、ここでは扱わない
- `err_name_quality` — 観点 3（err.err の命名）は構造チェックに降格済み（数字入りコード風 / 1 語のみの汎用語）。
  LLM は観点 1・2・4〜9 に集中する
- `invariant_refs` — `requires` の集約・状態の実在は構造チェックが見る。ここでは「requires が要るのに無い」
  「err と食い違う」の意味だけを見る
