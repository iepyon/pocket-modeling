# Event Flow HTML レンダリング仕様（ビルドスクリプト改修者向け）

`eventstorming_build.py` / `templates/event-flow.html` を改修するときに読む実装仕様。
**AI ファシリテーターが通常セッションで読む必要はない**（セッション中に必要な DML→HTML の
対応は「DML フィールドが §N を駆動する」レベルで SKILL.md に要約済み）。

**重要：AI は HTML を直接編集しない。** Python ビルダー（`eventstorming_build.py`）が
**`.dml.yaml` 1 ファイル** を解析して HTML を自動生成する。編集対象のソース・オブ・トゥルースは
常に `.dml.yaml`。

Claude Code の CLI/PC/スマホアプリではチャット本文の生 `<svg>` も Mermaid フェンスも描画されないため、別ファイル（HTML）として書き出してブラウザに任せる方針。

---

## 1. ファイル構成

| ファイル | 役割 |
|---|---|
| `docs/eventstorming/<session>.dml.yaml` | **DML（モデル本体＋散文系）の唯一の真実源**。AI と人間がここを編集 |
| `dist/eventstorming/<session>.html` | ビルダーが `.dml.yaml` 単独から自動生成する派生ファイル。誰も直接編集しない |
| `scripts/eventstorming_build.py` | DML → HTML 変換スクリプト（Python 3 標準ライブラリ + PyYAML） |
| `templates/event-flow.html` | テンプレート HTML（CSS とプレースホルダー入り） |

---

## 2. 自動再生成のフロー

dmlctl 経由の書き込みは dmlctl 自身が build + validate を実行する。直接 Write/Edit が
すり抜けた場合の安全網として PostToolUse hook（`.claude/settings.json`）が同じ build + validate を
起動する。hook 設定の実体は `.claude/settings.json` が真実源（ここには再掲しない）。

---

## 3. ビルダーの CLI

```bash
# 個別ビルド
python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py docs/eventstorming/<session>.dml.yaml

# 全件ビルド (docs/eventstorming/*.dml.yaml すべて → dist/eventstorming/*.html)
python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py --all

# 監視モード（ファイル変更を検知して自動再ビルド）
python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py --watch

# 出力ディレクトリ変更
python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py <yaml> --out custom/dir/

# Artifact 用（外枠・Mermaid CDN を除去し、上部にグリル質問パネル templates/grill-panel.html を差し込む。
# Artifact ツールで公開する。手順は SKILL.md「Artifact 上のグリル」）
python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py <yaml> --artifact
```

CLI は `--artifact` の有無で **どちらか片方** を書く（`<session>.html` か `<session>-artifact.html`）。
Python から両方を 1 回の描画で書くときは `build_variants(yaml_path, out_dir, page=True, artifact=True)`
（書いたパスを通常版 → Artifact 版の順で返す）。`build(yaml_path, out_dir, artifact=...)` は従来どおり片方だけ。

---

## 4. HTML が含むセクション

§0 進捗バー（ヘッダ）＋ §1〜§11 の **11 セクション** で構成される（v10 で §8・§9 を追加し、リードモデル・DML を §10・§11 に繰り下げ）。

| # | セクション | 駆動データ | HTML 表現 |
|---|---|---|---|
| 0 | 進捗バー（ヘッダ） | DML `session.phase` / `session.status` | `フェーズN完了` を自動パースして `done`/`current` クラスを設定 |
| 1 | ストーリー | DML `narratives[]` | `kind:happy` を先頭に `.story` 黄背景、`kind:alt` を後続に `.scenario-card` カードで描画 |
| 2 | Event Walkthrough | **DML** `narratives[].entry` + `scenarios[]`（next/brs.terminal） + `policies[]` | `.flow > .grid` Big Picture 形式（§5 参照）＋「イベントのみ」ビュー切替トグル（§5-3 参照） |
| 3 | 次のアクション | DML `actions[]` | `.next-actions` 緑カード。**読者の次の動きを最上部近くに置く** |
| 4 | オープンクエスチョン / ホットスポット | DML `questions[]` | `.question`（青）`.hotspot`（赤）、`[CLOSED]` は緑背景 |
| 5 | 意思決定ログ | **DML** `decisions[]` | `.decision-card`：採用（緑 `.opt.adopted`）／不採用（灰・取り消し線 `.opt.rejected`）の比較カード。`decisions[]` が空なら **見出しごと非表示** |
| 6 | コンテキスト候補 | **DML** `contexts[]`（description / LANGUAGE / 依存方向 / type / external / sub / note / decided_by）＋ `domains[].subs[]` | **コンテキストマップ SVG**（§5-4）＋ 関係一覧表 `.cm-rel-table` ＋ `.bc-card`（§5-5） |
| 7 | 集約候補 | **DML** `aggregates[]` + 該当 `scenarios[].rules/errs` | `.bc-card` ＋ **属性表 `.attr-table` / イベントペイロード表 `.payload-table` / 不変条件 `.inv-section`（緑）/ エラーケース `.err-section`（赤）/ 状態遷移（`initial`・`from` の配列を含む）**。`decided_by: ai-*` は見出しに `.ai-mark` |
| 8 | 自動処理（POLICY）とシナリオ | **DML** `policies[]` / `scenarios[]` | POLICY カード `.policy-card`（きっかけ・すること・⏱ `within`/`timer`・前提 `requires`・ガード `rules`・注記・AI の印）＋ シナリオカード `.scenario-detail-card`（だれが・命令・前提・分岐ごとの ⏱ `after`/前提/遷移先/次/terminal・AI の印）。§5-6 |
| 9 | 集約をまたぐ決まり（不変条件）とモデル検査 | **DML** `invariants[]` ＋ `dist/verify/<session>.check.json` | 検査結果の帯 `.check-banner` ＋ 不変条件カード `.invariant-card`（safety=「同時に成り立ってはならない」／liveness=「〜なら、いずれ〜」）。§5-7 |
| 10 | リードモデル候補 | DML `queries[]` | `.bc-card`（緑左ボーダー） |
| 11 | DML（YAML） | `.dml.yaml` 生 | `pre.code` ダークテーマ + 役割ベース意味色ハイライト |

未完成セクションは DML 側で対応するトップレベルフィールドを未記述にすると、HTML 側で `.todo-placeholder`（または見出しごと非表示、`decisions[]` 等）として縮退表示される。

進捗バーの直後には、状況に応じて 2 つの帯が出る（`build_body_html`）:

| 帯 | 条件 | 関数・クラス |
|---|---|---|
| 空のモデルの案内 | `narratives` / `scenarios` / `contexts` / `aggregates` / `policies` / `decisions` がすべて空（`dmlctl init` 直後） | `render_empty_model()` → `.empty-model`（「質問に答えると、ここにモデルが育ちます」） |
| 日本語ラベル未登録 | 構造チェック `language_coverage` の指摘（ACTOR の warn を含む）が 1 件以上 | `render_label_gaps()` → `.label-gaps`（件数と先頭 8 件の識別子） |

ラベルの無い識別子は、フロー図の付箋（`_note()` が立てる `Note.untranslated`）に `.untr`「訳未登録」の印が付く。レーン見出しは、BC に `label_ja` があれば「日本語名＋`.lane-id` の英語 BC 名」で出す（`render_flows(..., bc_labels=)`。BC カードの `label_ja` から作る）。

---

## 5. Event Flow グリッド（Big Picture 形式）

### 5-0. DML から HTML を組み立てる流れ（概要）

実装の真実源は `build_flows_from_dml()`（`eventstorming_build.py`）。概要のみ：

1. `entry` を持つ `narratives[]` エントリごとに 1 グリッド図。開始は `entry` の scenario、
   継続は `scenarios[].next`（string=共通 / dict=フロー別）、終端は `next` 無し or
   `brs[].terminal` 一致
2. `brs[]` があるフローでは「アクティブな brs」を 1 つ選ぶ（`_choose_branch()`）：
   `narratives[].via[<scenario名>]` の evt と一致する分岐（v10）> `terminal == flow_id` 一致 > `terminal` 無し > 先頭
   （`flow_walk.pick_active_branch(sc, flow_id, via)` を view と共用）。
   via に書いた evt が分岐に無ければ先頭側にフォールバックし、図に注意を出す
3. policy は `scenarios[].evt → policies[].trg` マッチで自動挿入（policy.evt から再帰追加）。
   policy ステップは常に EVENTUAL-TX 境界として前 Lane 末尾を `is_async=True` にマーク
4. 同一 `ctx` の連続 sync ステップは 1 レーンに併合、`ctx` 変化・policy 遷移で新規 Lane ＋非同期矢印 `⚡`
   （同じ BC の中の非同期境界は全付箋ビューでも横向きの `.arrow-h.async`）
5. 特殊描画：`trgs` join → `.sync-bar`（`mode: all` / `concurrent` は Σ N、`any` / `or`（と旧 `exclusive` / `inclusive`）は
   `.sync-bar.or-merge`「OR どれか」）／`bulk: true` → `.note.fanout`（× N）／
   `pivotal: true` の EVT → `.note.pivotal`（⭐ 節目バッジ）
6. 同じ BC が複数回出現しても同じ grid-row に統合。横幅超過は `overflow-x: auto`
7. v10 の描き分け（`build_flows_from_dml()`）:
   - **排他な POLICY（分岐 X）**: 同じきっかけの POLICY どうしで `requires` が排他（同じ集約について許す状態が重ならない）なら
     `group_exclusive_policies()` が 1 グループにまとめ、`.note.gateway`（「分岐 X / 前提で分かれる」と各 POLICY の前提）を置いて
     **1 本だけ**たどる。たどる POLICY は via のキーが POLICY 名、または via の値がその POLICY の evt のもの、無ければ先頭。
     選ばなかった POLICY の CMD を持つシナリオへは `next` でも進まない（引き継ぎ先があればそちらへ）
   - **POLICY の引き継ぎ（二重描画の解消）**: flow-causality view と同じ規則。POLICY の cmd を実行するシナリオ
     （同じ cmd）があれば、POLICY の付箋には evt を描かず、そのシナリオを引き継ぎ先にする。今のシナリオに `next` が
     無ければ引き継ぎ先へ進む（POLICY → 命令 → EVT が 1 回だけ並ぶ）。`next` があればそちらを優先（view は引き継ぎ先を
     sidetrack に出すが、図には描かない）。`next` が分岐 X で選ばなかった側のシナリオなら引き継ぎ先へ進む（S2-#5・S3-#15）
   - **繰り返し**: 自分の後段から同じ POLICY に戻る輪・evt を持たない POLICY の CMD がこの図で既に描いたシナリオの CMD・
     `next` が既出のシナリオに戻る、のどれかは、たどらずに直前の付箋へ `↩ 「…」に戻る（繰り返し）` の印（`nb-loop`）
   - **図の上の注意 `.flow-warning`**（`Flow.warnings`）:
     - alt の `entry` に分岐が 2 つ以上あり、via も terminal も無く、ハッピーパスと同じ分岐をたどるとき「via 未指定」
     - happy の本線が `terminal: <happy の id>` の分岐で終わり、そのシナリオに続きの `next`（兄弟分岐か scenario 自身）があるとき
       「ハッピーパスの本線が … で終わっています」（S3-T20 の誤用。チェック側は別に構造チェックを持つ）
     - via の指定に一致する分岐が無いとき

### 5-0a. 付箋の小さな印（v10・`Note.badges`）

付箋の下に `.note-badges > .nb.nb-<種類>` で並べる。§8 のカードも同じ印を使う。

| 種類 | 出どころ | 表示 |
|---|---|---|
| `timer` | `brs[].after` / `policies[].within` / `policies[].timer.after` | `⏱ 案内から30日` / `⏱ 遅くとも 翌営業日` / `⏱ 30日 待って起動` |
| `timer assumed` | 上の値の `decided_by: ai-assumed`（brs は `brs[].decided_by`、within は `policies[].decided_by`、timer は `timer.decided_by`） | 末尾に `・仮置き（要確認）`、黄色の破線 |
| `cancel` | `policies[].timer.cancel_on[]` | `✕ 書類が届いた が起きたら取り消し` |
| `repeat` | `policies[].timer.repeat: true` | `🔁 繰り返す` |
| `req` | `scenarios[].requires`（コマンドの付箋）/ `policies[].requires`（POLICY の付箋）/ `brs[].requires`（EVT の付箋） | `前提: 請求が 書類待ち／差し戻し中 ほか 3 のとき`（状態が多いと縮め、全文は title） |
| `loop` | 繰り返し（上の 7.） | `↩ 「…」に戻る（繰り返し）` |
| `gw` | EVT のみビューで、落とした分岐 X の付箋の代わり | `X 前提で分岐` |

「イベントのみ」ビューでは POLICY・コマンドの付箋が落ちるため、それらの `timer` / `cancel` / `repeat` / `loop` / `req` / `gw` の印を
**次の EVT の付箋**へ引き継ぐ（後ろに EVT が無ければ直前の EVT に付ける。`_events_only_steps()`）。

### 5-0b. 暫定フロー（entry 未設定時のフォールバック）

`select_flows()` は確定フローが 1 本も無いとき `build_provisional_flow()` に切り替える。
フェーズ 3（イベント発見）では `entry`/`next` がまだ無いため、これが無いと §2 が
「フロー未定義」のままになり、拾ったイベントを図で確認できないため。

- 起点は `narratives[]` ではなく **`scenarios[]` の DML 記載順**。1 本のフローに全 scenario を並べる
- レーン併合は確定フローと同じ（連続する同一 `ctx` を 1 レーンに）
- **持たない性質**（連鎖が未定義で判定できないため）: 分岐追跡（`brs[]` は全 evt を並記）・
  policy 自動挿入・`is_async` の非同期境界マーク
- 図の上に `.provisional-flow-badge`（⚠ 警告バッジ）を出し、確定フローと区別する
- `render_flows(flows, provisional=True)` がバッジ描画を担当。flows が空のときの
  `.todo-placeholder` 文言はフェーズ 3 での暫定描画を案内する

### 5-1. レイアウト原則

- **時系列 = 横軸（列）**、**BC = 縦軸（行）**
- 矢印は **CSS 描画**（`<div>` の塗り + 三角形）で付箋同士を視覚的に繋ぐ
- ラベル日本語化方針: ビルダーは DML の英語識別子を glossary_index で日本語ラベルに変換して表示する。glossary_index は **DML `contexts[].lang` を全 BC 走査して機械的に生成**する。識別子は英語のまま DML/HTML に保持される

### 5-2. 付箋ラベル

種別は `<span class="kind">` のラベル（Actor / Command / Event / Policy / Read Model）と背景色で識別。テキストは **DML の英語識別子 → `contexts[].lang` 起源の glossary_index で日本語化**。

| DML フィールド | HTML 種別 | 種別ラベル |
|---|---|---|
| `scenarios[].actor` | `.note.actor` | Actor |
| `scenarios[].cmd`, `policies[].cmd` | `.note.command` | Command |
| `scenarios[].evt`, `policies[].evt`, `scenarios[].brs[].evt` | `.note.event` | Event |
| `policies[].name` | `.note.policy` | Policy |
| `scenarios[].qry`, `policies[].qry` | `.note.readmodel` | Read Model |

### 5-3. 「イベントのみ」ビュー切替トグル

§2 の凡例右端（`.flow-toolbar > .view-toggle`）にトグルスイッチを置き、付箋を **EVT だけ**に
絞った時系列ビューへ切り替えられる。Actor / Command / Policy / Read Model のノイズを落として
「業務で何が起きたか」の連鎖だけを俯瞰するための表示モード。

**実装方針: 2 ビューを両方サーバサイドでレンダリングし、CSS で片方だけ見せる。**

- `render_flow()` は 1 つの Flow から `.flow-body` を 2 つ出力する
  - `.flow-view-full` … 従来どおり全付箋（既存 HTML と 1 バイト単位で同一）
  - `.flow-view-events` … `_render_flow_body_events()` が組み立てる EVT のみ
- 切替は JS が `body` に `events-only` class を付け外しするだけ（`display` の切替は CSS）。
  トグル UI は checkbox 1 個 + `e` キーのショートカット（目次モーダルが開いている間は無効）
- **既定は ON（イベントのみ表示）**。checkbox は `checked` 付きで出力し、JS 初期化時に `body.events-only` を付ける。
  JS 無効環境では class が付かないため full ビューが表示される
- グリッド再配置を JS でやらないので、印刷・Artifact 化・JS 無効環境でも full ビューは壊れない

EVT のみビューのレイアウト規則（`_events_only_steps()` / `_render_flow_body_events()`）:

| 規則 | 挙動 |
|---|---|
| 付箋 | `kind == "event"` のみ残す。`fanout`（×N）・`pivotal`（⭐ 節目）の修飾はそのまま維持 |
| レーン | EVT が 1 枚も乗らない BC はレーンごと消える（grid-row を詰め直す） |
| 繋ぎ（レーン跨ぎ） | `.arrow-v`（⚡ async）。間に Join 境界を挟むなら `.sync-bar`（Σ N） |
| 繋ぎ（同レーン・非同期境界あり） | `.arrow-h.async`（紫の横矢印 + ⚡ ラベル） |
| 繋ぎ（同レーン・同期） | `.arrow-h`（fanout 入口は `.arrow-h.fork`） |
| EVT ゼロのフロー | `.flow-view-events.flow-view-empty` のプレースホルダ 1 行 |

間に落ちた Actor / Command / Policy / Read Model の情報は捨てるが、**TX 境界（非同期 / Join）は
必ず矢印に残す**。EVT だけを繋いだ図が「全部 SAME-TX の同期連鎖」に見えてしまうのを防ぐため。

### 5-4. コンテキストマップ（§6 冒頭・`render_context_map()`）

- **辺**: `context_map_edges()` が `contexts[].dn`（自分＝上流）と `up`（自分＝下流）を「上流 → 下流」の 1 本に畳む。
  A.dn に B・B.up に A の両方があれば 1 本（`sides` で片側だけの宣言を区別し、関係一覧表に「上流側だけに記入」と出す）。
  `rel` が両側で違えば両方を並べる（例 `PL 公表された言語 + ACL 腐敗防止層`）。contexts[] に無い相手は捨てる
- **配置**: 上流 → 下流の最長距離で層（行）を作り、同じ層の BC は横に並べる。上流を持たない BC（外部の供給元など）は
  いちばん近い下流の 1 つ上の層まで下げる。2 層以上またぐ辺は途中の層に通り道（幅 36px）を確保して箱を横切らない。
  並びは重心法（上下 4 往復）。輪は DFS の戻り辺を無視して切る
- **描き方**: 矢印は上流の箱の下辺 → 下流の箱の上辺（縦向きのベジェ）。中央に rel の略称＋日本語（`ACL 腐敗防止層` など、
  `REL_SHORT` / `REL_JA`）、両端に roles（上流側）・prRoles（下流側）。`Separate-Ways` は矢印なしの灰色の点線。
  `contexts[].external: true` は白地・破線の箱と右上の「外部」札。箱は `label_ja`（あれば）＋ slug の 2 行
- 図の下に凡例 `.cm-legend` と関係一覧表 `.cm-rel-table`（上流・下流・rel の日本語・両側の役割・注記）

### 5-5. BC カード（§6）

見出し（`label_ja — slug`、`decided_by: ai-*` なら `.ai-mark`）→ `.bc-chips`（`外部システム` / `種類: SYSTEM（システム）` /
`サブドメイン: <sub>（中核|支援|汎用）`。種別は `domains[].subs[].type`）→ ビジョン → description（`- ` は箇条、
**段落内の改行は `<br>` で残す**）→ 注記 `.bc-note`（`contexts[].note`）→ 上流・下流（相手の日本語名・`rel` の日本語・
自分と相手の役割・注記）→ 目的/背景/制約 → 用語集。`external: true` のカードは `.bc-card.is-external`（破線枠）。

### 5-6. POLICY・シナリオのカード（§8）

- POLICY: きっかけ（`trg`、`trgs` は mode で「Σ 全部そろったら起動」「OR どれか 1 つで起動」）→ すること（cmd → evt・集約、
  cmd 無しは「副作用のみ」）→ 参照 qry → 一括 → ⏱ の印（§5-0a）→ `timer.note` → 前提（`requires`）→ ガード（`rules[]`）→ 注記
- シナリオ: だれが・命令・集約 → 前提（「満たさないときは断る」）→ 起きること（evt）→ 分岐（brMode の日本語、各分岐の cond → evt/err、
  ⏱・前提の印、`to` の状態、`next`、`terminal` を「この分岐で『…』の流れが終わる」、`decided_by`）→ 次 → 決まり・エラーの件数 → 注記
- `decided_by` の印（`decided_by_badge()`、§6〜§9 共通）: `ai-persona` / `ai-default` は「AI が決めた（要確認）」（`.ai-mark`）、
  `ai-assumed` は「仮置き（要確認）」（`.ai-mark.is-assumed`）。§5 の決定カードは従来の `.ai-badge`（`ai-assumed` も「仮置き（要確認）」）

### 5-7. 不変条件とモデル検査の結果（§9）

- `invariants[]`: safety は `「A が X」 かつ 「B が Y」 — この組み合わせが同時に成り立ってはならない`、
  liveness は `「A が X」なら、いずれ「B が Y」になる`。状態名は §5-8 の規則で日本語にする。`note`・`decided_by` も出す
- **モデル検査の結果ファイル**（読み取りのみ。書くのは `dmlctl quint` 側）: `dist/verify/<session>.check.json`。
  探す順は `<出力先>/../verify/`（既定の出力先 `dist/eventstorming/` なら `dist/verify/`）→ リポジトリの `dist/verify/`。
  無ければ「モデル検査: 未検査」、JSON として読めなければ「結果を読めません」と理由を出す（ビルドは止めない）。想定する形:

```json
{
  "checked_at": "2026-12-04T18:20:00+09:00",
  "overall": "verified | bounded | counterexample | incomplete | error",
  "summary": "人が読む 1〜数行の要約",
  "invariants": [
    {"name": "<invariants[].name>", "kind": "safety | liveness", "result": "<文字列>", "detail": "<文字列>"}
  ]
}
```

  `overall` の表示: verified=網羅して違反なし／bounded=決めた手数まで網羅（打ち切り・保証ではない）／counterexample=反例あり／
  incomplete=確かめきれていない／error=検査の実行に失敗。`invariants[].result` は `name` で `invariants[]` と突き合わせ、
  上の 5 語なら日本語を併記（それ以外の語もそのまま出す。ok/pass/verified は緑、counterexample/violated/fail は赤、他は黄）

### 5-8. 状態名の日本語ラベル

`state_label(agg, state)`: `contexts[].lang.states` のキー `Agg.STATE`（例 `Slot.OPEN: 空き`）を優先し、無ければ `STATE`。
同じ BC の 2 集約が同名の状態を持つときの書き分け用（S3-#13）。§7 の状態・状態遷移図・§8 の遷移先・§9 の条件・前提の文で使う。
`transitions[].from` の配列は from ごとに 1 本ずつ描く。`aggregates[].initial` は状態遷移図に `[*] --> 初期状態`、カードに「初期状態」。

---

## 6. 色とフォント

### 6-1. 付箋色

| 種別 | クラス | fill | border | text |
|---|---|---|---|---|
| Actor | `.note.actor` | `#FFF59D` | `#F9A825` | `#4E342E` |
| Command | `.note.command` | `#90CAF9` | `#1565C0` | `#0D47A1` |
| Event | `.note.event` | `#FFAB40` | `#E65100` | `#7f2700` |
| Policy | `.note.policy` | `#CE93D8` | `#7B1FA2` | `#4A148C` |
| Read Model | `.note.readmodel` | `#A5D6A7` | `#2E7D32` | `#1B5E20` |

### 6-2. レーン色

```
.lane-name.bc-default-1 → #37474F
.lane-name.bc-default-2 → #455A64
.lane-name.bc-default-3 → #546E7A
.lane-name.bc-default-4 → #607D8B
.lane-name.bc-default-5 → #78909C
```

BC ごとに異なるグレートーン。最大 5 BC まで標準パレット、それを超える場合はループ。

### 6-3. 矢印色

| 種類 | 色 | 形状 |
|---|---|---|
| 同期 `→`（同レーン） | `#546E7A` | 横線 + 右向き三角 |
| 非同期 `⚡↓ / ⚡↑`（レーン跨ぎ） | `#7B1FA2` | 縦線 + 三角、`async-label` 表示 |
| BULK Fanout（`bulk: true`） | `#7B1FA2` | 単線 → 3 本に分岐（`.arrow-h.fork`） |
| Join シンクバー（`trgs` join・mode all） | `#263238` | 黒太線 + Σ N ラベル（BPMN sync bar） |
| OR 合流（`trgs` mode any / or） | `#6D4C41` | 茶の破線バー + 「OR どれか」ラベル（`.sync-bar.or-merge`） |
| 非同期 `⚡→`（EVT のみビュー・同レーン） | `#7B1FA2` | 横線 + 三角、⚡ ラベル（`.arrow-h.async`） |

### 6-3.2. Fanout (`.note.fanout`) 視覚仕様

BULK POLICY 由来の Note に付くクラス。

| 要素 | 表現 |
|---|---|
| 本体 | 通常 Note と同じ色（`.note.command` 等）。`box-shadow` で背後 2 枚のカードを `#FFF` 抜き + 種別 border 色で重ねる |
| オフセット | 右下 +4px, +8px（2 段スタック） |
| バッジ | 右上 `× N`（`#F3E5F5` 背景 / `#7B1FA2` 文字、`::after` で生成） |
| マージン | `margin-right: 14px; margin-bottom: 14px;` でスタック分の余白確保 |

### 6-3.3. Sync Bar (`.sync-bar`) 視覚仕様

`trgs` join 後段に挿入される BPMN 風 Join バー。

| 要素 | 表現 |
|---|---|
| バー本体 | 縦 6px 幅 × 高さ可変の `#263238` 黒太線 |
| 矢印 | `down` または `up` で 10px の三角（バーの先端） |
| ラベル | バー中央に `Σ N` 文字（`#ECEFF1` 背景 / `#263238` 文字） |
| 配置 | `align-self: stretch` で行をまたぎ、上下バー両端は `top/bottom: 8px` で内側に少し収める |

### 6-3.1. 集約カードのサブセクション色（対比表示）

集約 §7 のサブセクションは意味別に色分けする。**§6-1 の付箋色と同じ Material シェードを再利用** することで、目的=Event 橙系・背景=Command 青系・制約=Policy 紫系・不変条件=ReadModel 緑系・エラーケース=赤系という対応を視覚化する：

| サブセクション | クラス | 背景 | 左ボーダー | ラベル色 | 絵文字 |
|---|---|---|---|---|---|
| **目的** | `.purpose-section` | `#FFF3E0` | `#E65100` | `#E65100` | — |
| **背景** | `.background-section` | `#E3F2FD` | `#1565C0` | `#1565C0` | — |
| **制約** | `.constraints-section` | `#F3E5F5` | `#7B1FA2` | `#7B1FA2` | — |
| **不変条件** | `.inv-section` | `#E8F5E9` | `#2E7D32` | `#2E7D32` | `✓` |
| **エラーケース** | `.err-section` | `#FFEBEE` | `#C62828` | `#C62828` | `⚠` |
| その他（状態遷移・派生イベント・備考） | inline style | — | — | `#37474F` | なし |

**読み順:** AGG カード内では `目的 → 背景 → 制約 → 属性 → イベントペイロード → 不変条件 → エラーケース → 状態遷移 → 備考` の順に並ぶ。

エラーケース内のバックティック識別子は **`.err-code`** で更にハイライト：
- background `#FFCDD2` / text `#B71C1C` / 等幅フォント

### 6-4. フォントサイズ（基準）

| 要素 | サイズ |
|---|---|
| h1 タイトル | 26px |
| h2 セクション見出し | 18px |
| 付箋本体 | 14px |
| 種別ラベル (kind) | 10px |
| レーン名 | 13px |
| 凡例の小付箋 | 12px |
| 非同期ラベル | 11px |
| ストーリー / カード本文 | 14-15px |
| ホットスポット / 質問カード | 15px |
| DML コードブロック | 14px |

---

## 6-5. 集約 属性・イベントペイロード表

`render_agg_cards_from_dml()` は `aggregates[].attrs[]` / `aggregates[].events[].params[]` を以下の構造で描画する。

### 属性表 `table.attr-table`

`aggregates[].attrs[]` を **属性名 / 型 / 必須 / 備考** の 4 列テーブルで描画：

| クラス | 用途 |
|---|---|
| `table.attr-table` | 属性表本体（薄い影付き角丸） |
| `table.attr-table th` | ヘッダ行（淡い背景、左寄せ） |
| `table.attr-table td.code-cell` | 識別子セル（等幅フォント、薄い背景） |

`attrs[].required: true` は **`必須`** 文字、`false` または省略は空セル。

### イベントペイロード表 `table.attr-table.payload-table`

`aggregates[].events[]` を集約 emit する EVT の宣言として描画。EVT ごとに名前見出し（橙系 `.agg-events > strong`）＋`params[]` を `table.attr-table.payload-table` クラスで属性表と同じ構造のテーブルとして描画する。

| クラス | 違い |
|---|---|
| `.payload-table th` | ヘッダ背景が `#FFF3E0`（橙系）/ 文字 `#E65100` |
| `.agg-events` | EVT 群の囲い |
| `.agg-events > strong` | EVT 名見出し（`#E65100`） |

`params[]` が無い EVT は名前のみ表示（パラメータなしの宣言として扱う）。

---

## 6-6. 意思決定ログ `.decision-card`

`render_decisions(model, glossary_index)` が `.dml.yaml` の `decisions[]` を描画。`decisions[]` が空なら見出しごと出力されない。

### カード構造

```
.decision-card
  h3              ← "<id>. <topic>"。decided_by が ai-persona なら .ai-badge「AI が選択（要確認）」、ai-default なら .ai-badge.is-default「AI が選択（おまかせ）」を後ろに付ける
  .dep            ← "採用: <chosen>"、任意で "影響: <affects[]>"（`contexts[].lang` 由来の glossary_index で日本語化）
  .decision-options
    .opt.adopted    ← 採用された option（緑系・✓ マーカー）
    .opt.rejected   ← 不採用 option（灰背景・取り消し線）
  .decision-note  ← decisions[].note（あれば、斜体）
```

### CSS 主要部

| クラス | スタイル意味 |
|---|---|
| `.decision-card` | Policy と同じ紫系の縁取りカード（border-left / h3 とも `#7B1FA2`） |
| `.decision-options` | flex column / gap 6px |
| `.opt` | 共通：薄い背景 + 左ボーダー |
| `.opt.adopted` | 背景 `#E8F5E9` / 左ボーダー `#2E7D32` / `.opt-name` 文字緑・太字 |
| `.opt.rejected` | 背景 `#FAFAFA` / 左ボーダー `#B0BEC5` / `.opt-name` 取り消し線（採用者と視覚的に差別化） |
| `.opt-why` | 採用理由（緑系本文） |
| `.opt-why-not` | 不採用理由（灰系本文） |
| `.decision-note` | カード末尾の補足（イタリック・グレー） |

各 option の `adopted` 判定は `decisionOption.adopted` を優先し、未指定なら `name == chosen` を `true` 扱いにする。`why` / `why_not` は採用/不採用に応じて自動切替（採用は `why`、不採用は `why_not` をフォールバックに `why` を）。

---

## 7. ブラウザ表示と更新

- **初回オープン**: フェーズ2完了時のみ、AI が `Bash open dist/eventstorming/<session>.html` で外部ブラウザを起動する
- **自動リロードは無い**: 生成 HTML に meta-refresh は含まれず、ビルダーもブラウザ操作をしない。外部ブラウザは必要に応じて手動リロード
- **Claude Code preview panel**: JavaScript を実行しないスナップショット表示。AI が `Read dist/eventstorming/<session>.html` を呼んだ瞬間に最新版が表示される → **フェーズ完了テンプレの末尾で必ず `Read` を呼ぶ**（`references/chat-output-format.md` §6 参照）
- **スマホ環境**: Files / Safari で `dist/eventstorming/*.html` を開く。`Bash open` が効かないので AI は「HTML ファイルを開いてください」と案内する

---

## 8. ビルダーの内部構造

**コードが真実源**。関数一覧・シグネチャは `eventstorming_build.py` 本体を読むこと
（ここに写しを持つとドリフトするため再掲しない）。単一ファイル、Python 3 標準ライブラリ + PyYAML。

---

## 9. フォールバック

書き込み権限がない、Python 3 や PyYAML が無い等の環境では、ビルダーが動かない（または DML 解析が失敗する）。

- PyYAML 不在 / DML 解析失敗時は、§2・§5・§7 は `.todo-placeholder` で縮退表示し、**例外で停止せず HTML 生成は最後まで継続**
- 手動再実行: `python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py <yaml>`
- 解決不可ならチャット本文に **構造化テーブル** で代替表示（`references/chat-output-format.md` §9 参照）

---

## 10. DML → HTML 主要マッピング（要約）

| DML 要素 | HTML 出力 |
|---|---|
| `narratives[].title` | `<div class="flow-title">{title}</div>`（`entry` 指定時のみフロー図描画） |
| scenarios[]（next 連鎖で訪問されたもの） | `scenarios[].actor` / `qry` / `cmd` / `evt`（または brs[active].evt）を順に Note 描画。Lane は `scenarios[].ctx` |
| policies[]（scenarios[].evt → policies[].trg マッチで自動挿入） | `policies[].trg` → `cmd` → `evt` を Note 描画。Lane は `policies[].ctx`。前 Lane 末尾 Note に `is_async=True` |
| `scenarios[].brs[].terminal` | 当該 `narratives[].id` と一致するフローはこの brs 発火後に終端 |
| `policies[].trgs.evts` | 前 Lane の `joins_into_next=True`（`join_mode` = all / any）。`.sync-bar` + Σ N、any / or は `.sync-bar.or-merge` + OR |
| `narratives[].via` | 分岐のあるシナリオ（と排他な POLICY）でたどる側を選ぶ（§5-0 の 2・7） |
| `brs[].after` / `policies[].within` / `policies[].timer` | ⏱ などの印（§5-0a）。§8 のカードにも |
| `requires`（scenarios / policies / brs） | 「前提: …のとき」の印・カードの行 |
| `invariants[]` | §9 の不変条件カード |
| `contexts[].external` / `type` / `sub` / `note` / `decided_by` | §6 のマップ・カード（§5-4・§5-5） |
| `policies[].bulk: true` | 該当 Note に `.note.fanout` + 右上 `× N` バッジ |
| `scenarios[].pivotal: true` | 発火 EVT の Note に `.note.pivotal` + 左上 `⭐ 節目` バッジ（同名 EVT を policy が emit する場合も強調） |
| `contexts[].name` | `<div class="lane-name bc-default-N">{name}</div>` |
| `aggregates[].purpose` / `background` / `constraints` | `.purpose-section` / `.background-section` / `.constraints-section` |
| `aggregates[].attrs[]` | `table.attr-table` |
| `aggregates[].events[].params[]` | `table.attr-table.payload-table` (EVT 名見出し付き) |
| `scenarios[].rules[]`（同一 agg） | `.inv-section`（緑・✓） |
| `scenarios[].errs[]`（同一 agg） | `.err-section`（赤・⚠）、識別子はバックティックで `.err-code` |
| `aggregates[].transitions[]` | 状態遷移リスト（`from` の配列は from ごとに展開） |
| `aggregates[].initial` / `decided_by` | 状態遷移図の `[*] -->`・「初期状態」／見出しの AI の印 |
| `decisions[]` | `.decision-card` 群（`.opt.adopted` 緑 / `.opt.rejected` 灰） |

時系列ステップ（grid-column）は付箋・矢印のたびに +1。同じ BC が複数回登場する場合も同じ grid-row に配置する。
