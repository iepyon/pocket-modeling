# decision-rationale-clarity

意思決定ログの `options[].why` / `why_not` が **判断根拠として明瞭か** を LLM で評価する観点。

> 根拠となるルール（decisions フィールドの書き方・chosen/adopted・affects 粒度・業務文脈・ストローマン回避）の
> 正典は [`../ddd-playbook.md`](../ddd-playbook.md) §11 意思決定。

## 抽出条件

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=decisions
```

`decisions[]` 全件を取得（数が少ないので全件処理が現実的）。

## LLM へのプロンプト

```
あなたは設計判断のレビュアーです。以下の各 decision を読み、採用 / 不採用理由が将来の読者
（半年後の自分・新メンバー・監査人）に判断根拠として十分伝わるかを評価してください。

評価観点:
1. **chosen の why が "業務制約" または "トレードオフ" の言語化** になっているか
   （「採用したから」「OK だったから」のような循環的説明でないか）
2. **棄却 option の why_not が、その option を選んだ場合の具体的なデメリット** を語っているか
   （「不適切」だけでなく、何が起きるか）
3. **affects[]** に影響範囲が記載されているか（AGG / BC / シナリオへの波及）。名前でも DML のパスでもよい。
   セッションの目的・範囲を決めた decision は集約名が無くてよい（下の粒度ガイドライン）
4. **chosen と options[].adopted: true** が整合しているか
5. **同じ文言（または言い回しだけ違う同じ理由）の why_not が、decisions 全体で 3 件以上** 出ていないか。
   出ていたら、該当する decision すべてに `vague` と issue「why_not の定型化（N 件で同じ理由）」を付ける。
   AI が補った理由は型にはまりやすい（例:「マスターの手が止まる」が 7 件）。各案の固有の不利点に書き換えるか、
   理由が分からないなら why_not を空にするよう suggestion する
6. **why_not が空の不採用案は指摘しない**（回答者が理由を言わなかった案は空でよい。playbook §11）。
   「理由は未確認」「回答者は選ばなかった」のような定型の埋め草は `vague` とし、空にするよう suggestion する
7. **note に、決着済みの論点への「確認中」が残っていないか**（例: 「Q3 で確認中」とあるが、Q3 は closed で
   別 decision が決着させている）。残っていれば `field: note` で指摘する
8. **`decided_by: ai-default` / `ai-persona`** の decision は、本人未確認であることを前提に読む。
   why に「本人の選択」と読める書き方があれば `vague` で指摘する
9. **観点 8 の逆向き**: `decided_by: user`（または未記入＝user）なのに、why が「（AI の判断）」「AI が仮に選んだ」と
   読める。本人の理由が note などにあるなら why をそれに置き換え、AI が補った説明は note へ移すよう提案する。
   本人の理由が無いなら、decided_by が正しいか（実は ai-default ではないか）を確かめるよう提案する
10. **併用の案**: note に「採用案と併用」とあるのに adopted が付いていない option は、採用なのか保留なのか読めない。
   スキーマは採用案を 1 つしか持てない（chosen と adopted: true は 1 件）ので、(a) 併用する内容を**別の decision**
   に分けて、そちらで採用にする、または (b) 保留なら note を「保留（Q○で確認）」と書き換える、のどちらかを提案する

入力 (YAML):
{{decisions_yaml}}

出力フォーマット:
[
  {
    "id": "<D{n}>",
    "verdict": "clear" | "vague" | "incomplete",
    "issues": [
      { "field": "why"|"why_not"|"affects"|"note"|"decided_by", "option": "<option.name>", "issue": "<指摘>", "suggestion": "<改善案>" }
    ]
  }
]
```

判定語と error / warn / info の対応、日本語の報告（重大度＋DML のパス）で返してよい場合は
[`../quality-check.md`](../quality-check.md) §判定語と重大度の対応。

## 期待される所見

- ✅ clear: `why: タイムアウト 10 日は与信有効期限内に査定確定する業務制約に基づく`
- ⚠ vague: `why_not: 適切でない` — 何が起きるか語っていない
- ❌ incomplete: `affects: []` — 採用判断の影響範囲が不明

## `affects[]` の粒度ガイドライン

スキーマは `affects[]` を自由文字列リストとしてしか定義していないが、レビュー時の参照
可能性を保つため以下の粒度を推奨：

| 必須 | AGG 名（PascalCase） | 必ず含める（集約に関わらない決定は除く。下記） |
|---|---|---|
| 推奨 | Policy 名（PascalCase） | 決定が EVENTUAL-TX 連鎖に影響する場合 |
| 任意 | Event 名（PascalCase） | 決定が特定 evt の発火条件に影響する場合 |
| 任意 | BC 名（lowercase-with-hyphen） | 決定が BC 境界・依存方向に影響する場合 |

書き方の規範:
- ❌ `affects: [Event]` のみ — Policy 連鎖が影響を受けるなら抜けがある
- ❌ `affects: [Attendance, ParticipantCheckedIn]` — Event は粒度が低すぎる（Policy / BC は本当に無関係か？）
- ✅ `affects: [Participation, PromoteOnCancelled, NotifyParticipantsOnEventCancelled]` — AGG + 影響を受ける Policy
- ✅ `affects: [Event, participation]` — AGG + 関係する BC（依存方向に影響する決定）

**書き方は 2 通りとも認める**: 上の名前（AGG / Policy / Event / BC 名）が**推奨**。`narratives.happy` /
`decisions.D4` / `session.goal` のような **DML のパス**も認める（指摘しない）。ただしパスだけで集約や
Policy への影響が読み取れないときは、名前を足すよう提案する（例: `[narratives.alt-expired]` → `[Reservation, ExpireHoldOnDeadline, narratives.alt-expired]`）。

**集約に関わらない決定は「AGG 名必須」の対象外**: セッションの目的・範囲（`session.goal` / スコープ外にする流れ）や
ワークショップの進め方を決めた decision には集約が無い。`affects` に `session.goal` などが書いてあれば足りる。

複数 decision で粒度が揃わない場合は LLM レビューで `incomplete` 判定にする（重大度は warn）。

## ストローマン論法を避ける

`why_not` で同じ文言を複数 decision に使い回している場合、選択肢の固有性を語れていない
可能性が高い（観点 5 で機械的に数える）。例: 「主催者の運営負荷を増やす（本サービスの目的に逆行）」が D2 と D4 の
別オプションで重複していたら、各オプションの **固有の不利点**（公平性論争・選定基準の
説明責任・例外対応コスト等）に書き換える。

## 連携する構造チェック

- `question_decision_link` — closed question の decision_id 参照を先に確認
- `decision_chosen_adopted` — 観点 4（chosen ⇔ adopted: true の整合）は構造チェックに降格済み
- `decision_affects_presence` — 観点 3 のうち affects[] の有無判定は構造チェックに降格済み
  （粒度の適切さ＝Policy 連鎖の漏れ等は引き続き本観点＝LLM の責務）
