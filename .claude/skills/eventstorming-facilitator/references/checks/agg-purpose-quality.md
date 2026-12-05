# agg-purpose-quality

AGG の `purpose` が **単一責任で 30 字以上の業務言語** で書かれているかを LLM で評価する観点。

> 根拠となるルール（AGG フィールドの役割・purpose の書き方・単一責任・所有 BC 1 つ）の正典は
> [`../ddd-playbook.md`](../ddd-playbook.md) §8 集約。

## 抽出条件

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=agg-detail [--name=<AggName>]
```

`--name` 省略時は全 AGG を返す。1 件ずつ評価する。

## LLM へのプロンプト

```
あなたは DDD の戦術的設計レビュアーです。以下の AGG の purpose / background / constraints を
（states / transitions / terminalStates と突き合わせながら）読み、単一責任の明確化として十分な記述か評価してください。

評価観点:
1. **単一責任の言語化** になっているか（複数の責務が混在していないか）
2. **業務語彙** で書かれているか（実装詳細・データモデル詳細ではないか）
3. **background が WHY** を答えているか（「なぜ今この AGG を切り出すか」が伝わるか）
4. **constraints が業務 / 法令 / プラットフォームの制約** であり、技術スタック制約に偏っていないか
5. **constraints に運用の選び方（運用モード）が混ざっていないか**（playbook §8「不変条件と運用モードを分ける」）。
   「窓口の取り消しはその場で、ネットからの取り消しは翌朝の見回りで」「当面は全件を試飲する」のように、
   変わりうる方針は decisions[] に記録し、振る舞いが分かれるならシナリオの rules / brs[].cond に書く。
   constraints には「どの運用でも破れない決まり」だけを残すよう提案する
6. **集約をまたぐ制約が constraints に入っていないか**。「1 人の予約は 10 冊まで」（利用者ごとの件数上限）や
   「延滞中は予約できない」（他の集約の状態が前提）は、この集約 1 件の中では守れない。単一責任の違反として、
   シナリオの rules / errs と requires、または invariants[]（状態の組の決まり）へ移すよう提案する（playbook §3 決まりの書き分け）
7. **constraints・purpose が states / transitions / terminalStates と食い違っていないか**。例:「期限が切れた予約は
   取り消す」とあるのに EXPIRED が terminalStates に無く、CANCELLED への遷移も無い（むしろ別の状態へ戻れる）。
   purpose が「〜が残り続けないようにする」と言うのに、constraints がそれを認める運用を書いている、も同じ。
   どちらを直すか（文か、状態・遷移か）を suggestion に書く。状態名の実在・行き止まり・到達できない状態は
   構造チェック（`transition_state_integrity` / `state_dead_end` / `state_reachability`）が見るので、ここでは
   **文と状態の意味の食い違い**だけを見る
   なお purpose に「〜しないようにする」という目的の言い方が入るのはよい。ただし「何のソース・オブ・トゥルースか」
   が別に読み取れること

入力 (YAML):
{{agg_detail_yaml}}

出力フォーマット:
[
  {
    "agg": "<AggName>",
    "verdict": "ok" | "needs-revision" | "critical",
    "issues": [
      { "field": "purpose"|"background"|"constraints"|"states", "index": N, "issue": "<指摘>", "suggestion": "<改善案>" }
    ]
  }
]
```

判定語と error / warn / info の対応、日本語の報告（重大度＋DML のパス）で返してよい場合は
[`../quality-check.md`](../quality-check.md) §判定語と重大度の対応。

## 期待される所見

- ✅ 合格: `purpose: 旧機種の引き受けから売買成立まで状態を所有し、各遷移の根拠を法令準拠で明示する`
- ❌ 不合格例:
  - `purpose: 下取を扱う`（短すぎる・単一責任が見えない）
  - `purpose: テーブル trade_in を CRUD する`（実装詳細）
  - `background:` 空 — WHY が不明
  - `constraints: PostgreSQL を使う`（業務制約ではない）
  - `constraints: ネットからの取り消しは翌朝の見回りで棚から下ろす`（運用の選び方。decisions と rules へ）
  - Reservation（1 人の 1 冊への予約）の `constraints: 1 人の予約は 10 冊まで`（集約をまたぐ。シナリオの rules / errs へ）

## 連携する構造チェック

- `agg_purpose_minlength` — purpose の 30 字以上は構造チェックに降格済み（LLM では見ない）。先に走らせて
  欠落・字数不足を解消しておき、LLM は単一責任・業務語彙・WHY の質的評価（観点 1〜7）に集中する
- `transition_state_integrity` / `state_dead_end` / `state_reachability` — 状態・遷移の形の不備は構造チェック。
  観点 7 はそれを 0 件にしてから、文（purpose / constraints）と状態の意味のずれだけを見る
