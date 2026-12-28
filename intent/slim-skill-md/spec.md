# Spec: SKILL.md の食い違いを直し、二重の説明を減らす

## 要件

1. 下の「残っている食い違い」を、すべて「直し方」のとおりにそろえる。
2. SKILL.md は、案2で挙がった説明を新しく削らない。すでに削られているため。
3. スクリプトの動作、DML、HTML の見た目は変えない。

## 設計

作業ブランチは、リモートの main（`77c4a95`）から作った。
手元の main は 2026-09-05 のままで、直す対象の文書が古いため。

### 案3: 残っている食い違いと直し方

| 項目 | 最新の main の状態 | 直し方 |
| --- | --- | --- |
| 質問の数 | SKILL.md と session-guide.md は「1問」で一致。ただし session-guide.md の最初の確認（3問）とサブドメインの分類（2問）は、まとめて聞くように読める | この 2 か所に「1 問ずつ聞く」と足す |
| 「迷ったら？」の案内 | SKILL.md の「毎ターン」は消えている。chat-output-format.md は、規則が「初回と完了時のみ」なのに、往復のひな形では毎回出る形で、「省略可」とも書いている | 「初回とフェーズ完了時だけ出す」に統一し、ひな形にも書く |
| `adopted: true` | `checks.py` では任意。省くと `chosen` から採用案を決める。ddd-playbook.md は「落とすと違反」、quality-check.md は「不在 / 0 件」も違反とする | 「任意。書くなら 1 件だけで、`chosen` と一致させる」に直す。違反は「`chosen` が選択肢に無い / 複数 / 不一致」とする |
| 意思決定の記録 | SKILL.md は「決まった瞬間に記録」。session-guide.md と chat-output-format.md はフェーズ 6 で新しく書く前提 | 記録はその場、フェーズ 6 は棚卸し（漏れの補完と理由の書き直し）に直す |
| 未確認の印 | session-guide.md の 3 か所が `[#question]`、ほかは `[?]` | `[?]` にそろえる。解決したものは `[CLOSED]` の印ではなく、`questions[]` を closed にすると書く |
| フロー図の番号 | 実際の HTML は §2。session-guide.md、ddd-playbook.md、dml.schema.yaml のコメントに §3 が残る | §2 に直す |
| 検証結果の帯の番号 | 実際の HTML は §11。ddd-playbook.md は §9。調査の報告にはなく、確認中に見つけた | §11 に直す |
| Markdown session report | SKILL.md の説明文（description）に残る | 自動で作られる HTML に書き換える。起動のきっかけの言葉は変えない |

記録の時期をそろえると、チャットでの見せ方も次のように変わる。

- 決定は、記録したフェーズの完了時に「追加された DML」の中で見せる。
- 「この意思決定のポイント」は、今までどおりフェーズ 6 の完了時だけ出す。対象は、棚卸しで足した決定と、理由を書き直した決定にする。

```mermaid
flowchart LR
  A[決まる] --> B[その場で記録]
  B --> C[フェーズ完了で見せる]
  C --> D[フェーズ6で棚卸し]
```

### 案2: 二重の説明

最新の main では、`f8bdb25` がすでに削っている。
SKILL.md は 296 行・18,162 字から 110 行・8,092 字になっている（10,070 字減。見込みは約 3,300 字減）。
削られた説明は、次の場所で読める。

| 削られた説明 | 今読める場所 |
| --- | --- |
| 暫定フローの内部の仕組み | `scripts/RENDER_SPEC.md` §5-0b |
| Event Flow の YAML 例 | `references/ddd-playbook.md` §12、`examples/sample.dml.yaml` |
| トップレベル構成表 | `references/template.dml.yaml` の冒頭、`references/dml.schema.yaml` |
| 参照ファイル表 | SKILL.md の末尾に、短い表（626 字）で残る |
| HTML 出力の説明 | SKILL.md の冒頭とチャット出力の節、`scripts/RENDER_SPEC.md` |

残すと決めた指示は、2 つとも SKILL.md にある。

- 「HTML はフェーズ 2・3 の完了時に開いて見せる」（チャット出力の節）
- 「`scenarios[]` を業務の流れの順に仮追加」（ワークフローの表）

参照ファイル表は、AI がどの文書をいつ読むかを決める手がかりなので、これ以上は削らない。

### 変更するファイル

SKILL.md、session-guide.md、chat-output-format.md、quality-check.md、ddd-playbook.md、dml.schema.yaml（コメントだけ）の 6 件。

## 完成条件

- 表の食い違いが、検索で 1 件も残らない。
- SKILL.md の字数を実測し、8,092 字からほぼ増えていない（±100 字以内）。
- 残すと決めた 2 つの指示が SKILL.md にある。
- dml.schema.yaml は、コメントを除いた中身が変更の前後で同じ。
- 既存のテストの結果が、変更の前後で同じ。

## 懸念点

- **変更前から落ちるテストが 1 件ある。** `test_timeout_with_grandchild_holding_the_pipe` は、macOS にない `setsid` コマンドを使うため落ちる。`smoke_test_dmlctl.sh` の失敗 1 件も同じ原因。今回の文書の変更とは関係がないので直さず、「新しく落ちるテストがない」ことを合格とする。
- **手元の main が古い。** 手元の main は 2026-09-05 のままで、未コミットの変更もある。今回は触らない。
- **ほかの案も古い調査に基づく。** 案9（DML 記述ルールを削る）は `f8bdb25` で済んでいる。案1、7、8 は確かめていない。
- **対象外の食い違いを 2 件見つけた。** 今回は直さない。
  - 「おまかせ」のとき、SKILL.md は理由を添えて記録する。chat-output-format.md は「黙って選び、記録しない」。
  - ほかの文書が SKILL.md の「①」「②」という節を指しているが、今の SKILL.md にその番号はない。
