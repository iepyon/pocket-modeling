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

- **並び順は時間の順ではない**: `steps[]` / `sidetracks[]` の並びは連鎖をたどった順で、時刻の順とは限らない。
  timer 付きの POLICY（`cond: POLICY が起動`・`evt: null` の sidetrack を含む）は、起点の EVT の直後に並ぶが、
  実際には `after` だけ後に起きる。`cancel_on` の出来事がメインパスで先に起きるなら、そのタイマーは起動しない
  ＝**取り消されたタイマーは未完結（open-ended）でも抜けでもない**。sidetrack どうしの並び（A → B）も
  列挙の順であって、A の後に B が起きるという意味ではない
- **スコープ外の流れ**: session の domain に含まれるが narratives に無い流れ（延滞など）は、抜けとして数えない。
  スコープ外なら decisions[] に「範囲外にした」と記録するよう提案する（info）

補助的に、`python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=policies`
も評価対象に追加すると POL チェーンの全貌が見える。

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
5. **タイマーの仕掛け直し**: ある遷移が集約を「timer が最初に仕掛けられた状態」へ戻す（例: EXPIRED → NOTIFIED の
   「期限後の受け取りを認める」）のに、その遷移の EVT が timer POLICY の `trg` / `trgs` に無いと、新しい期限が
   付かず、集約はその状態のまま止まる（Saga が閉じない）。戻す遷移の EVT を timer の起点に加えるか、別の timer
   POLICY を足すよう提案する（compensation_gaps に書く）
6. **POLICY と人のシナリオの競合**: 同じ EVT の後で、POLICY と人のシナリオ（または人の経路の同じ CMD）が
   同じ集約に触れるなら、どちらが先かで結果が変わらないか確かめる（例: 期限切れの後、「本を棚から下ろす」POLICY と
   「期限後の受け取りを認める」職員の操作）。両者の `requires` / `rules` が排他になっていなければ policy_overlaps に書き、
   ガード（POLICY の `requires` に相手が起きていない状態を書く等）を提案する。同じ CMD を POLICY と人の経路の両方が
   出すとき、両方が起きて同じ EVT が 2 回出る（タイマーが二重に始まる等）おそれも確かめる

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

判定語と error / warn / info の対応、日本語の報告（重大度＋DML のパス）で返してよい場合は
[`../quality-check.md`](../quality-check.md) §判定語と重大度の対応。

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
止まる条件（`cancel_on` か `requires`）があるかを確認する。状態を戻す遷移でタイマーが仕掛け直されるか（観点 5）も見る。

人が担う運用（職員の見回りなど）が POLICY として書かれていると、モデル検査はそれを「必ず起きる」と読む。
現場の困りごとが「人が拾い漏らす」ことなら、人のシナリオとして書くべきかを info で指摘してよい（playbook §6）。

LLM レビューでは「`bulk:true` policy が連鎖させる evt が、他 policy の trg と一致する」ケースで
ガード（POLICY の `rules` / `requires`）の有無を必ず確認する。
