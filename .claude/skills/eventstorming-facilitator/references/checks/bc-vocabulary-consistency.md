# bc-vocabulary-consistency

複数の BC で **同じ業務概念に異なる名前** が当てられていないか、または **異なる概念に同じ名前** が
当てられていないかを LLM で評価する観点。

> 根拠となるルール（Ubiquitous Language・`lang` 辞書・Conformist/ACL・CRUD 命名）の正典は
> [`../ddd-playbook.md`](../ddd-playbook.md) §9 境界づけられたコンテキスト／§4 コマンド。

## 抽出条件

```bash
python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py view docs/eventstorming/<session>.dml.yaml --view=bc-language
```

全 BC の `lang` 辞書（カテゴリ別 EN→JP 対応）を `langs` に、各 BC の文脈（`label_ja` / `type` / `external` /
`description` / `note` / `up` / `dn`）を `contexts` に取得する（v10）。

読み方:

- `up` / `dn` の `rel` が ACL / Conformist / Published-Language / Separate-Ways の組、または `note` に書き分けの意図が
  書かれている BC どうしの食い違いは、**意図的な翻訳**であって表記ゆれではない（指摘しない。書かれていなければ指摘してよい）
- `external: true` の BC は自社で変えられない相手（3PL・会計パッケージ・取引先 EDI 等）の言葉。内部の BC と
  呼び方をそろえる提案はしない（ACL での翻訳を勧めるのはよい）
- BC をまたぐ同じ言葉の意味の違いは DDD では正しいことが多い。問題にするのは、同じ BC の中の食い違いと、
  BC をまたいで**同じ概念**なのに呼び方が揺れているものに絞る
- 同名異義・異名同義は**日本語の言葉の側から**呼ぶ（構造チェック `bc_vocabulary_collision` と同じ）:
  同名異義＝同じ日本語が別の概念（別の識別子）を指す／異名同義＝同じ概念（同じ識別子）に別の日本語が付く

## LLM へのプロンプト

```
あなたは Ubiquitous Language を整える DDD レビュアーです。以下の各 BC の lang 辞書を読み、
語彙の一貫性を評価してください。

評価観点:
1. **同名異義**: 同じ日本語ラベルが異なる英語識別子（別の概念）に対応していないか
   （例: `締め` が sales では `MonthEndClosed` だが accounting では `PeriodClosed`。BC をまたぐなら正しいことが多いので、
   contexts の note / rel に意図が無いときだけ、意図を書くよう提案する。同じ BC の中なら問題）
2. **異名同義**: 同じ英語識別子（同じ概念）が複数 BC で異なる日本語ラベルに対応していないか
   （Conformist や Anti-Corruption Layer が必要なら note 推奨）
3. **業務語彙の質**: 英語識別子が業務語彙として自然か（CRUD 風の Add/Update/Delete ではないか）

入力（BC 毎の lang 辞書）:
{{bc_language_yaml}}

出力フォーマット:
[
  {
    "kind": "synonym" | "homonym" | "naming",
    "identifier": "<英語識別子 or 日本語ラベル>",
    "contexts": ["<bc-1>", "<bc-2>"],
    "issue": "<日本語で何が問題か>",
    "suggestion": "<日本語で改善案>"
  }
]
```

## 期待される所見

- ✅ 異名同義の正当例: store-front `Order` / trade-in `TradeIn` — 別概念なので OK
- ❌ 異名同義の不正例: 両 BC が「注文」を扱うのに `Order` / `Purchase` で分かれている
- ⚠ 同名異義: `Quote` が store-front では「概算見積」、別 BC では「引用」になっているなど

## 連携する構造チェック

- `language_coverage` — まず未登録識別子を解決
- `bc_vocabulary_collision` — 観点 1・2 のうち **完全一致** の衝突（同 EN 別ラベル / 同ラベル別 EN）は
  構造チェックに降格済み。LLM は表記ゆれ・近縁語・意図的な Conformist / ACL の判断に集中する
- `crud_cmd_naming` — 観点 3 のうち CRUD 接頭辞（Create/Add/Update/Delete/Get/Set 等）の検出は
  構造チェックに降格済み。LLM は接頭辞に現れない CRUD 的発想（貧血な命名）を評価する
