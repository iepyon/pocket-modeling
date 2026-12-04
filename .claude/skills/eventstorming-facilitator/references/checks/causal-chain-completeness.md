# causal-chain-completeness

ハッピーパスと代替シナリオの **因果連鎖が途切れていないか** を LLM で評価する観点。

> 根拠となるルール（フロー連鎖の参照規則・CMD→EVT→POLICY の因果・pivotal）の正典は
> [`../ddd-playbook.md`](../ddd-playbook.md) §12 フロー連鎖／§5 ドメインイベント。

## 抽出条件

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=flow-causality [--id=<flow-id>]
```

各 step の `kind`（scenario / policy / scenario-ref / unresolved）/ `ctx` / `cmd` / `evt` / `trg` を含む。
unresolved な step は構造チェック側で先に検出済みであることを前提とする。

view 出力の読み方（brs 分岐対応版）:

- `steps[]` はメインパス（各分岐点で 1 本を選んだ線形時系列）
- scenario step の `branches[]` に **brs 全分岐が verbatim**（cond / evt / pol / next / terminal / note）で
  列挙され、メインパスが辿った分岐に `taken: true` が付く
- **非選択分岐の行き先はフローの `sidetracks[]` に展開される**。`{from: 分岐元 scenario 名, cond, evt,
  steps: [...]}` で、steps の形式はメインパスと同一（policy 挿入・さらなる分岐もある）
- `kind: scenario-ref` は既出 scenario への **合流**（重複展開を避けた参照）。連鎖の途切れではない
- flow の `via`（v10）は narrative が指定した「通る分岐」（{シナリオ名: brs[].evt}）。メインパスはこれを最優先で選ぶ
- scenario step には scenario のキーがほぼそのまま出る（`actor` / `agg` / `requires` / `rules` / `errs` / `pivotal` …）。
  `requires`（他集約の状態の前提）を満たさないときは**断られる**ので、「前提が揃っていない状態から進んでいる」と
  読む前に `requires` と `errs` を確かめる。branches[] にも `requires` / `after` / `to` が出る
- policy step には policy のキーがすべて出る（`trg` / `trgs{evts, mode}` / `requires` / `timer{after, cancel_on, repeat}` /
  `rules` / `within`）。`trgs.mode: any` は「どれか 1 つで起動」、`all` は「すべて揃ったら起動」。
  `requires` が相補的な 2 本の POLICY は**排他**（同じ EVT で両方が動くわけではない。policy step の `exclusive_with: [POLICY名]` がその印で、HTML では「分岐 X」と描かれる。並んでいても「同じ EVT で競合」と指摘しない）。`timer` 付きは
  `after` だけ待って起動し、`cancel_on` のイベントが先に起きたら起動しない（時間の経過は step に現れない）
- policy step の `runs: [シナリオ名]` は「この POLICY の CMD はそのシナリオが実行する」印。EVT は `evt_at` に移り、
  **そのシナリオの step に 1 回だけ**出る（同じ EVT が 2 回並ぶのは誤り、ではなく同じ出来事）。続きはそのシナリオへ進む
- `terminal` は分岐がそのフローを終端させるときのみ現れる（値は flow-id）。**next 省略による暗黙終端は
  正当な終端であり、terminal フィールドが無いことは不備ではない**（terminal は schema 上 `brs[]` にのみ
  存在するため、「scenario に terminal を宣言せよ」という修正提案はしないこと）
- **timer の POLICY と sidetrack の読み方（並び順 ≠ 時間の順）**: timer 付きの policy step は起点の EVT の直後に
  並ぶが、実際に起きるのは `after` の後。メインパスで `cancel_on` の出来事（例: 貸出）が先に起きるなら、
  そのタイマーは起動しない。「期限切れの後に貸し出すように読める」と指摘しない。`cond: POLICY が起動`・
  `evt: null` の sidetrack は「タイマーが切れたら」の枝で、**取り消されたタイマーは gap ではない**。
  sidetrack どうしの並びも列挙の順で、起きる順ではない
- **1 インスタンスの近似**: `requires` は各集約 1 件として書かれる（モデル検査の制約）。「次の予約者の予約」のように
  複数件を前提にする箇所が近似されていても、それだけで因果の飛躍とは数えない（業務の説明が欠けていれば gap）
- **スコープ外の流れ**: session の domain に含まれるが narratives に無い流れ（例: 延滞）は missing_branches に入れない。
  範囲外にしたことを decisions[] に記録するよう提案する（info）。範囲内なのに抜けているものだけを数える

## LLM へのプロンプト

```
あなたは EventStorming のフロー因果整合性をレビューするドメイン専門家です。以下の flow を
時系列順に読み、業務的に「次に何が起きるか」が自然につながっているかを評価してください。

評価観点:
1. **アクター起点の CMD** から始まり、**POLICY による非同期遷移** で別 BC へ流れ、最終 EVT で終端しているか
2. **連続する step の間に説明されない飛躍** がないか（例: 検品完了 → いきなり配送完了。承認 / 査定確定 / 出荷指示 がスキップされている等）
3. **業務上の「分岐」が落ちていないか**（rejected/timeout/suspicious 等の代替フローが必要なポイントが抜けていないか）。
   ただし missing_branches の判定は、**必ず各 step の branches[] と flow の sidetracks[] を突合してから**
   行うこと（分岐は steps の線形列には現れず branches/sidetracks 側にモデル済みのことが多い。
   モデル済みの分岐を「無い」と報告しない）
4. **状態を戻す遷移とタイマー**: 分岐が集約を「timer が最初に仕掛けられた状態」へ戻す（例: 期限切れ → 連絡済みに戻す）
   のに、その分岐の EVT で timer が仕掛け直されないと、次の期限が来ず流れが止まる。gap として、戻す EVT を
   timer の起点に加えるよう提案する
5. **POLICY と人の操作の競合**: 同じ EVT の後に、POLICY と人のシナリオが同じ集約に触れる（例: 期限切れの後の
   「本を棚から下ろす」と「期限後の受け取りを認める」）なら、どちらが先でも業務が成り立つか、`requires` / `rules` で
   排他になっているかを確かめる。なっていなければ gap に書く

入力 (YAML):
{{flow_causality_yaml}}

出力フォーマット:
[
  {
    "flow": "<flow.id>",
    "verdict": "complete" | "gap" | "broken",
    "gaps": [
      {
        "between_steps": ["<step N>", "<step N+1>"],
        "missing": "<business event/action that should bridge>",
        "suggestion": "<改善案>"
      }
    ],
    "missing_branches": [
      "<必要な代替フローの説明>"
    ]
  }
]
```

判定語と error / warn / info の対応、日本語の報告（重大度＋DML のパス）で返してよい場合は
[`../quality-check.md`](../quality-check.md) §判定語と重大度の対応。

## 期待される所見

- ✅ complete: ハッピーパスが切れ目なくつながっており、代替フローも網羅されている
- ⚠ gap: 「検品完了 → 査定確定 → 通知」の流れで `承認` step が抜けている
- ❌ missing_branch: 偽物検出後の補償フロー（SUSPENDED 解除）が narratives[] / scenarios[].next 連鎖に無い

## 連携する構造チェック

- `flow_chain_resolution` — unresolved entry/next/terminal を先に修正
- `unknown_evt_in_policy` — POLICY のトリガー整合（trg が実在 EVT か）を先に修正。view は trg 一致で POLICY を挿入するため、step 間の trg 整合は LLM では見ない
