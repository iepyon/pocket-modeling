# saga-completeness

EVENTUAL-TX（POLICY 連鎖）の **Saga が業務的に完結しているか** を LLM で評価する観点。

## 抽出条件

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=flow-causality
```

すべての `narratives[]`（entry 付き）から派生する各フローと、各ステップに紐づく scenarios/policies の cmd/evt/trg/ctx を抽出したスライスを取得。

view 出力の読み方（brs 分岐対応版）:

- `steps[]` はメインパス。scenario step の `branches[]` に brs 全分岐が verbatim で列挙され、
  メインパスが辿った分岐に `taken: true` が付く
- **代替分岐の終端・補償チェーンはフローの `sidetracks[]` 側に現れる**（{from, cond, evt, steps}）。
  補償 policy（タイムアウト取消・手動フォロー等）は sidetrack 先頭に挿入される
- `kind: scenario-ref` は既出 scenario への合流参照であり、**正当な合流・終端として扱う**
  （sidetrack 末尾の業務 EVT / scenario-ref 到達は open-ended ではない）
- `terminal` は分岐がそのフローを終端させるときのみ現れる（値は flow-id）。next 省略による
  暗黙終端も正当（scenario への terminal 宣言追加は schema 上不可能なので提案しない）

補助的に、`dmlctl view --view=policies` も評価対象に追加すると POL チェーンの全貌が見える。

機械的に判定できる部分（`policy_cycle`・`policy_agg_consistency`・`transition_state_integrity` など）は、先に `dmlctl check --all` で潰してからこの観点を回す。

## LLM へのプロンプト

```
あなたは Saga パターンに精通した DDD レビュアーです。以下のフロー（時系列の steps）と
policies を読み、各フローの **Saga が完結しているか** を評価してください。

「Saga が完結している」とは:
1. ハッピーパスの flow は **最終的な業務イベント** で終端する（例: 注文完了 / 配送完了）
2. 代替シナリオの flow は **業務的にも処理が止まっていい状態**（中断 / 補償完了）で終端する。
   代替分岐の終端は steps ではなく sidetracks[] 側に現れることがある — 突合してから判定する
3. POLICY 連鎖の途中で **オーバーラップ・抜け** がない（同じ EVT で複数 POLICY が起動する場合、
   業務的に独立しているか・併発で問題ないかを検証）
4. **補償 transactions** が定義されているか（例: タイムアウト時の与信解放）

入力 (YAML):
{{flow_causality_yaml}}
{{policies_yaml}}

出力フォーマット:
[
  {
    "flow": "<flow.id>",
    "verdict": "complete" | "open-ended" | "broken",
    "terminus": "<最後の業務イベント or 業務的に未完結な理由>",
    "compensation_gaps": ["<不足している補償フローの説明>"],
    "policy_overlaps": ["<競合しうる POLICY 起動の説明>"]
  }
]
```

## 期待される所見

- ✅ complete: happy フロー終端が `配送業者が新品を届ける` 等の業務終端 EVT
- ⚠ open-ended: 代替フローが POLICY 起動で終わっているが、最終的な業務状態（cancelled / refunded）の宣言が無い
- ❌ broken: 中間の POLICY 連鎖でトリガー EVT が宣言されていない（先に `unknown_evt_in_policy` 検出済みのケース）

## 連携する構造チェック

- `flow_chain_resolution` — 解決できない next / terminal を排除してから本観点を実行
- `unknown_evt_in_policy` — 未宣言トリガーが残っているとここで誤判定するので先に修正

## POLICY のガード条件はどこに書くか（正典は playbook §6）

POLICY のガード（起動してよい／起動しない業務条件）は **POLICY 自身の `rules[]`**（自然文）に書き、
機械検査に効かせる条件は同じ POLICY の `requires` にも書く（v10）。`bulk:true` 暴発リスクの典型例
（`NotifyParticipantsOnEventCancelled` → `PromoteOnCancelled` 連鎖）・YAML の書き方は
**[`../ddd-playbook.md`](../ddd-playbook.md) §6 ポリシー**が正典。旧来の書き方（起動される SCENARIO の
`rules[]` にガード）が残っていても指摘しないが、その SCENARIO の actor が System など人でないなら
「POLICY の `rules[]` へ移す」を提案する。

時間で起きる POLICY（`timer`）は、`cancel_on`（止める出来事）が業務上漏れていないか、`repeat: true` に
止まる条件（`cancel_on` か `requires`）があるかを確認する。

LLM レビューでは「`bulk:true` policy が連鎖させる evt が、他 policy の trg と一致する」ケースで
ガード（POLICY の `rules` / `requires`）の有無を必ず確認する。
