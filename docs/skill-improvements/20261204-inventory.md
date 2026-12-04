# docs/skill-improvements 改善メモ 棚卸し（2026-12-04）

対象: `docs/skill-improvements/` の 10 ファイル（`20261204-sim-S*-log.md` は対象外）。状態は各メモの記述に基づく。メモに記述が無い・迷うものはリポジトリ（`.claude/skills/eventstorming-facilitator/` 以下と `.claude/hooks/`）を grep して確かめ、その行に「（現状確認済み）」を付けた。DML ファイル（`docs/eventstorming/*.dml.yaml`）は読んでいない。

- ID の短縮名: `0703G` = 20260703-ddd-es-coverage-gaps／`0703F` = 20260703-simulation-findings／`0703L` = 20260703-simulation-log（ターン番号）／`1128AFP` = artifact-first-publish／`1128AUTO` = auto-run-findings／`1128RSL` = grill-panel-reselect-answers／`1128INV` = invariants-flows-and-grill-tooling（§4 の #）／`1128JPL` = japanese-labels-missing／`1128SET` = session-setup-and-misc（§番号）／`1204QNT` = quint-reinvestigation（§6 の #、柱、R = レビューでの修正、K = 壊れたモデルでの確認）
- 0703L（作業ログ）の行の多くは 0703F と同じ課題の一次証拠。重複行は「重複」列に元の ID を書き、集計からは除いた。
- メモ自体は ✅ と書くが、提案のうち別立ての一部を見送ったものは「△一部」にした（理由列に『文書上は ✅』と明記）。代替案（「あるいは」）の片方を採ったものは ✅ のまま。
- 1128INV は冒頭に「すべて未対応」とあるが、後の 1204QNT の対応状況で一部が反映されているため、その旨を理由列に書いた。
- 1128INV §5（そのモデルに残る本人未確認事項）と 1204QNT §5（Quint の限界の列挙）は、提案ではなく状態の記録なので表に入れていない。

## 1. 棚卸し表

| ID | 課題の要約 | 状態 | 見送り・一部の理由／補足 | 関わる部品 | 重複 |
|---|---|---|---|---|---|
| 0703G-① | コアドメイン蒸留（Core/Supporting/Generic）の導線・subdomain_classification チェック・glossary | ✅反映済み |  | SKILL.md, checks, その他 |  |
| 0703G-② | コンテキストマップ語彙を 8 種に拡張（session-guide 表・glossary に OHS/PL/Partnership/Separate-Ways、enum に Separate-Ways） | 未対応（現状確認済み） | schema の rel enum は元から CML 語彙対応。session-guide は 4 種のまま・Separate-Ways は enum に無い・glossary 未追加。F 検証で『フェーズ 4 で rel を必ず問う手順』に縮小提案されたが未反映 | playbook, schema, その他 |  |
| 0703G-③ | Pivotal Event（scenarios[].pivotal）の一級化と HTML 強調描画 | ✅反映済み |  | schema, build-HTML, SKILL.md |  |
| 0703G-④ | 外部システムの一級表現（bcType に EXTERNAL）＋描画＋ACL 未指定の警告チェック | 未対応（現状確認済み） | bcType は FEATURE/APPLICATION/SYSTEM/MICROSERVICE のみ。F 検証で中程度の裏付けあり | schema, build-HTML, checks |  |
| 0703G-⑤ | Reverse Narrative（逆順走査）意味チェック 7 観点目 | 未対応（現状確認済み） | checks/ に該当 md 無し。F 検証で『view 修正が先』とされ、その前提（F①）は済み | checks |  |
| 0703G-⑥ | 集約サイジング 3 原則・競合質問・agg_size_smell チェック | 未対応（現状確認済み） | playbook/session-guide に記述無し・チェック無し。F 検証では裏付け弱 | playbook, checks |  |
| 0703G-⑦ | EVENTUAL-TX の遅延許容 SLA（policies[].within）＋質問＋HTML 併記 | △一部（現状確認済み） | schema・playbook には within あり（F④）。session-guide の質問と HTML 描画は無し | schema, playbook, build-HTML |  |
| 0703G-⑧ | Value Object の定義置き場（attrs[].note 運用の明文化 → 将来 vos[]） | 未対応（現状確認済み） | 明文化も無し | playbook, schema |  |
| 0703G-⑨ | ドメインサービスの表現（当面は『qry で表す』と明文化のみ・YAGNI） | 未対応（現状確認済み） | 最小提案の明文化も無し | playbook |  |
| 0703G-⑩ | Opportunity 付箋（questions[].kind: opportunity） | 未対応（記述なし）（現状確認済み） | 優先度低 | schema |  |
| 0703F-① | flow-causality view が brs 分岐を落とし意味チェックが誤検知・terminal:false を合成 | ✅反映済み |  | views, checks |  |
| 0703F-② | add/set が未存在トップレベルキーで生トレースバック | ✅反映済み |  | dmlctl-UX |  |
| 0703F-③ | hint が条件付き必須（allOf/if-then）を表示しない | ✅反映済み |  | dmlctl-UX |  |
| 0703F-④ | 時間・期限・SLA の一級表現（within・brs[].after・HTML ⏱） | △一部（現状確認済み） | 文書は ✅（最小実装）。HTML の ⏱ 描画は『将来対応』で未描画 | schema, views, build-HTML, playbook |  |
| 0703F-⑤ | policy の複数トリガー OR を表現できない（trgs.mode: any/or） | ✅反映済み | Route A（trg 配列化）は不採用 | schema |  |
| 0703F-⑥ | decision_chosen_adopted が chosen と adopted の二重記載を強制 | ✅反映済み |  | checks |  |
| 0703F-⑦ | bc_vocabulary_collision の解消ガイダンスが実行不能 | ✅反映済み | メッセージ改善で対応。lang の {label,note} schema 化は見送り | checks |  |
| 0703F-⑧ | HTML の <title> 未置換・廃止ワークフローのコメント混入 | ✅反映済み |  | build-HTML |  |
| 0703F-⑨ | dmlctl の成功出力が非対称（add/set が無言） | ✅反映済み |  | dmlctl-UX |  |
| 0703F-⑩ | フェーズ 3 の ctx 仮置きの明文化 | ✅反映済み |  | SKILL.md |  |
| 0703F-⑪ | フェーズ 5 の rules/errs 選定基準 | ✅反映済み |  | SKILL.md, playbook |  |
| 0703F-⑫ | Read dist/*.html の limit 許容を明記 | ✅反映済み |  | SKILL.md |  |
| 0703F-⑬ | language_coverage の二重管理（AGG/POL 追加時に lang 登録） | ✅反映済み | 当時は文書リマインダのみで自動登録は見送り。後に 1128JPL-B で後処理のラベル未登録警告が入った | SKILL.md, dmlctl-UX |  |
| 0703F-⑭ | hint のネスト非展開 | ✅反映済み |  | dmlctl-UX |  |
| 0703F-⑮ | check --all の人間向け出力（--format=summary） | ✅反映済み |  | checks, dmlctl-UX |  |
| 0703F-⑯ | narrative_entry_consistency の過剰要求（下流分岐を許容） | ✅反映済み |  | checks |  |
| 0703L-準備 | init 時の --goal の扱い（後で set してよい）が SKILL.md に無い | ✅反映済み（現状確認済み） | 文書に対応記述は無いが、現 SKILL.md フェーズ表で『goal は回答に応じて set』と明記 | SKILL.md |  |
| 0703L-T2 | add --to=未存在キーで KeyError | ✅反映済み |  | dmlctl-UX | 0703F-② |
| 0703L-フェーズ2a | HTML <title> 未置換 | ✅反映済み |  | build-HTML | 0703F-⑧ |
| 0703L-フェーズ2b | HTML 冒頭に廃止ワークフローのコメント | ✅反映済み |  | build-HTML | 0703F-⑧ |
| 0703L-フェーズ2c | Read dist/*.html の limit 許容 | ✅反映済み |  | SKILL.md | 0703F-⑫ |
| 0703L-T6a | set --no-postprocess が無言 | ✅反映済み |  | dmlctl-UX | 0703F-⑨ |
| 0703L-T6b | フェーズ 3 の ctx 仮置き | ✅反映済み |  | SKILL.md | 0703F-⑩ |
| 0703L-T7 | update と add/set の出力の非対称 | ✅反映済み |  | dmlctl-UX | 0703F-⑨ |
| 0703L-T9a | hint が条件付き必須を予見できない | ✅反映済み |  | dmlctl-UX | 0703F-③ |
| 0703L-T9b | narrative_entry_consistency が entry に同値 dict を要求 | ✅反映済み |  | checks | 0703F-⑯ |
| 0703L-T9c | 時間・期限・SLA の表現が無い | △一部 | HTML ⏱ 未描画 | schema, build-HTML | 0703F-④ |
| 0703L-T10 | hint のネスト展開 | ✅反映済み |  | dmlctl-UX | 0703F-⑭ |
| 0703L-T12 | フェーズ 5 の rules/errs 選定基準 | ✅反映済み |  | SKILL.md | 0703F-⑪ |
| 0703L-T14 | merge-yaml がリーフ（配列）を置換するので 1 件追記にも全再送・ネストリストへの add | △一部（現状確認済み） | セレクタ付きパス（xx[k=v].yy）への add は現状動く。merge-yaml でリストを渡したときの警告は無く 1128INV-17 で再燃 | dmlctl-UX |  |
| 0703L-T15a | language_coverage の二重管理 | ✅反映済み |  | SKILL.md, dmlctl-UX | 0703F-⑬ |
| 0703L-T15b | decision_chosen_adopted の二重記載 | ✅反映済み |  | checks | 0703F-⑥ |
| 0703L-T15c | bc_vocabulary_collision の解消手段が実行不能 | ✅反映済み |  | checks | 0703F-⑦ |
| 0703L-T15d | check の JSON 出力が人に読みにくい | ✅反映済み |  | checks, dmlctl-UX | 0703F-⑮ |
| 0703L-T16a | flow-causality view の brs 欠落による系統的誤検知 | ✅反映済み |  | views, checks | 0703F-① |
| 0703L-T16b | policy の複数トリガー OR | ✅反映済み |  | schema | 0703F-⑤ |
| 0703L-T16c | view が terminal:false を合成し causal チェッカーが実行不能な提案 | ✅反映済み |  | views, checks | 0703F-① |
| 0703L-基盤 | SendMessage で同一質問に 2 回回答が走る（シミュレーション基盤） | 未対応（記述なし） | スキル外の注記。対応不要とも書かれていない | persona-sim |  |
| 1128AFP-A | 最初のターンで init → --artifact 公開 → フェーズ 1 の質問をパネルへ | ✅反映済み |  | SKILL.md, artifact-db |  |
| 1128AFP-B | 質問は Artifact だけに出す（チャットに再掲しない） | ✅反映済み |  | SKILL.md |  |
| 1128AFP-C | SKILL.md 構成の入れ替え（最初のターン節・フェーズ表 1 行目・Bash open の読み替え） | ✅反映済み |  | SKILL.md |  |
| 1128AFP-D | フェーズ 1 の初回質問例の追記・空 DML の空状態表示（選び直しは別メモへ） | ✅反映済み |  | SKILL.md, build-HTML |  |
| 1128AUTO-A-1 | AI が本人の代わりに選ぶモードの扱い（decided_by・ai-decided view・HTML 印・手順） | ✅反映済み |  | schema, views, build-HTML, SKILL.md |  |
| 1128AUTO-A-2 | why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） | △一部 | 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる） | playbook, SKILL.md, views, checks, artifact-db |  |
| 1128AUTO-A-3 | 決着後も古い note（確認中）が残る（質問を閉じるとき参照決定を一覧） | △一部 | 文書上は ✅。意味チェックで指摘する形で代替、一覧する専用コマンドは見送り | checks, dmlctl-UX |  |
| 1128AUTO-B-1 | alt narrative に entry が無いのを構造チェックが見逃す（alt_narrative_entry） | ✅反映済み |  | checks |  |
| 1128AUTO-B-2 | どの entry からも辿れないシナリオ（unreachable_scenario） | ✅反映済み |  | checks |  |
| 1128AUTO-B-3 | POLICY 起動のはずが next で直結（next_bypasses_policy） | ✅反映済み |  | checks, playbook |  |
| 1128AUTO-B-4 | 同じ CMD をポリシーとシナリオの両方で宣言（policy_scenario_overlap） | ✅反映済み |  | checks, playbook |  |
| 1128AUTO-B-5 | 集約の不変条件と運用モードを分ける（playbook） | ✅反映済み |  | playbook |  |
| 1128AUTO-B-6 | サブエージェントが非同期起動するので完了通知を待つ手順 | ✅反映済み |  | その他 |  |
| 1128AUTO-C-1 | --value の YAML パース失敗でスタックトレース → --value-file 案内 | ✅反映済み |  | dmlctl-UX, SKILL.md |  |
| 1128AUTO-C-2 | dry-run 失敗が本書き込みを止めない（&& の書き方・dmlctl batch） | △一部 | 文書上は ✅。SKILL.md に && の例は追加、dmlctl batch は見送り | SKILL.md, dmlctl-UX |  |
| 1128AUTO-C-3 | hint の説明不足（via は CMD 名・params の形・next/terminal 排他エラー文言） | ✅反映済み |  | dmlctl-UX |  |
| 1128AUTO-C-4 | 集約 events を手で数える必要（derive-agg-events） | ✅反映済み |  | dmlctl-UX |  |
| 1128AUTO-C-5 | 状態名が BC をまたいで重なる（集約追加時に lang.states 同時登録） | ✅反映済み |  | SKILL.md |  |
| 1128AUTO-D-1 | 環境の Stop フックと git 方針の衝突（1 回だけ聞く・報告は 1 回・README） | ✅反映済み |  | SKILL.md, その他 |  |
| 1128AUTO-D-2 | grill/current と grill/progress の version_mismatch（batch で 1 回書き） | ✅反映済み |  | SKILL.md, artifact-db |  |
| 1128AUTO-D-3 | AI が書いた質問文の誤字（同じ読みの別字の点検） | △一部 | lang ラベルと見比べる手順のみ。機械点検は見送り（精度が出ない） | SKILL.md |  |
| 1128AUTO-D-4 | session.phase が更新されない（phase_drift） | ✅反映済み |  | checks |  |
| 1128RSL-A | パネルの『これまでの回答』から選び直し（rev/prev・最新の選択肢・帯に前→後） | ✅反映済み |  | artifact-db |  |
| 1128RSL-B | Claude 側の選び直し反映手順（未反映判定の拡張・decision を消さず付け替え） | ✅反映済み |  | SKILL.md, artifact-db |  |
| 1128RSL-C | 回答に元の決定 ID・選び直し回数を表示 | ✅反映済み |  | artifact-db |  |
| 1128RSL-検討1 | 複数回答者のとき誰の選び直しを採るか | ✅反映済み（現状確認済み） | SKILL.md に『同じ回答者は最新、別回答者は食い違い扱い』 | SKILL.md |  |
| 1128RSL-検討2 | 回答ドキュメント数の上限（prev を畳み込む） | ✅反映済み（現状確認済み） | prev を 1 つ畳み込む形で実装 | artifact-db |  |
| 1128RSL-検討3 | 選び直し反映の取り消し（summary に差分を残す） | ✅反映済み（現状確認済み） |  | SKILL.md |  |
| 1128INV-1 | フェーズ 5 に決まりの振り分け（invariants[]/requires・transitions・rules） | ✅反映済み（現状確認済み） | 文書冒頭は『すべて未対応』だが 1204 柱 5 で反映 | SKILL.md, playbook |  |
| 1128INV-2 | フェーズ 7 の標準フローに Quint 検査・『緑≠正しい』の報告文言 | ✅反映済み（現状確認済み） | 1204 柱 1・5 で反映 | SKILL.md, quint, その他 |  |
| 1128INV-3 | 構造チェック alt_flow_takes_default_branch / rules_without_invariants | 未対応（現状確認済み） | どちらも checks.py に無い | checks |  |
| 1128INV-4 | dml_to_quint に --backend を通し自動切替・SessionStart で quint を入れる | △一部（現状確認済み） | --backend=auto は 1204 柱 1 で済。SessionStart フックは Python 依存のみで quint は入れない | quint, その他 |  |
| 1128INV-5 | grill_queue.py / grill_reflect.py（実時計で時刻記録）・grill_pending の未来時刻警告 | 未対応（現状確認済み） | scripts/ に grill_pending.py のみ。未来時刻の検出も無し | artifact-db |  |
| 1128INV-6 | 『回答が届いたとき』を未反映一括 → 補充 → まとめて更新 → 1 回公開に | ✅反映済み（現状確認済み） | 現 SKILL.md の手順 1〜4 がこの形 | SKILL.md |  |
| 1128INV-7 | 代替の流れの書き方を例つきで（entry は分岐の先に置く等） | 未対応（現状確認済み） | SKILL.md「Event Flow」に該当の規則・例無し | SKILL.md |  |
| 1128INV-8 | 検査の都合（1 インスタンス近似の遷移・from: NONE）をモデル本体から分ける | △一部（現状確認済み） | playbook と Quint の食い違いは from: NONE 例外で解消（1204 柱 5）。検査用の遷移を別キーに分ける仕組みは無し | schema, quint, playbook |  |
| 1128INV-9 | 回数上限・複数回起きる集約（複数インスタンス）を Quint 変換で扱う | 見送り | 1204 で『複数件の集約はやらない』と決定（状態が件数倍・requires の設計判断が要る）。回数上限も未 | quint |  |
| 1128INV-10 | liveness の使いどころ・requires の in に NONE の例 | △一部（現状確認済み） | playbook §3・quality-check・SKILL.md に記述あり。hint には未追加 | SKILL.md, playbook, dmlctl-UX |  |
| 1128INV-11 | 集約・決まり・自動処理・不変条件にも decided_by 相当と ai-decided view | 未対応（現状確認済み） | decided_by は decisions[] のみ | schema, views |  |
| 1128INV-12 | 複数選択の回答を決定ログにそのまま記録（chosen 配列 or 指針） | 未対応（現状確認済み） | chosen は string のまま・指針も無し | schema, SKILL.md |  |
| 1128INV-13 | 採用理由の扱い（『理由は未聴取』に留める or ask_reason） | 未対応（現状確認済み） | SKILL.md・パネルに該当無し | SKILL.md, artifact-db |  |
| 1128INV-14 | 選択肢の文言の規律（結果と手段を混ぜない・自由記述を挟む） | 未対応（現状確認済み） |  | SKILL.md |  |
| 1128INV-15 | 意味チェックを早い段階（フェーズ 3/4/4.6 後）に分ける | 未対応（現状確認済み） | quality-check.md に段階分けの記述無し | SKILL.md, checks |  |
| 1128INV-16 | Artifact セッションのフェーズ完了出力の決め直し・description/actions 書き漏れ警告 | 未対応（現状確認済み） | フェーズ完了テンプレはチャット前提のまま。phase_drift は description/actions を見ない | SKILL.md, checks |  |
| 1128INV-17 | dmlctl 改善（merge-yaml のリスト警告・add --before/--after・init の実時計・decision サブコマンド・rename が affects も置換） | 未対応（現状確認済み） | いずれも無し。rename は affects 内の言及を ⚠ 報告するだけ | dmlctl-UX |  |
| 1128INV-18 | コミット可否をパネルの最初の質問に・Stop フックが同じ依頼を繰り返さない | △一部（現状確認済み） | SKILL.md に『冒頭 1 回聞く・報告 1 回』はある（AUTO D-1）。パネルで聞くこと・Stop フック側は未 | SKILL.md, artifact-db, その他 |  |
| 1128INV-19 | ヒント要望が別論点で続いたら『おまかせ』を選択肢に足す | 未対応（現状確認済み） |  | SKILL.md |  |
| 1128INV-20 | 意味チェックのサブエージェントのコスト（軽いモデルを試す） | 未対応（記述なし） |  | その他 |  |
| 1128JPL-A | フェーズ 3 で仮 BC を作り cmd/evt/actor を lang に同時登録 | ✅反映済み |  | SKILL.md |  |
| 1128JPL-B | ctx 未宣言の警告・後処理でラベル未登録警告（--label-cmd 等） | ✅反映済み | --label-cmd の 1 コマンド化は見送り（代替案の位置づけ） | dmlctl-UX, checks |  |
| 1128JPL-C | HTML に『訳未登録』の印と件数表示 | ✅反映済み |  | build-HTML |  |
| 1128SET-1 | 最初の dmlctl init が依存不足で失敗（requirements.txt・SessionStart フック） | ✅反映済み |  | その他 |  |
| 1128SET-2 | Artifact の通知コメントがスレッドにたまる | ✅反映済み |  | SKILL.md, artifact-db |  |
| 1128SET-3 | 処理済みの回答に通知が届く（未反映 0 件なら黙って終える・grill_pending.py） | ✅反映済み |  | SKILL.md, artifact-db |  |
| 1128SET-4 | DML 直接参照ブロックが Grep/Bash に効かない実態の明文化・フックのパス不具合 | ✅反映済み | CLAUDE.md 明文化で対応。dmlctl grep（散文の探索）は作っていない | その他 |  |
| 1128SET-5 | 最初の発言がドメイン名だけのときのスキル選択確認 | ✅反映済み |  | SKILL.md |  |
| 1128SET-6 | DB を使うページにギャラリーのサムネイルが付かない | △一部（現状確認済み） | 既知の制約として SKILL.md に書くのみ。サムネイル生成は未 | artifact-db, build-HTML |  |
| 1128SET-7 | 『反映中』が回り続ける（経過時間表示・ターン終了前の未反映確認） | ✅反映済み |  | artifact-db, SKILL.md |  |
| 1204QNT-1 | dmlctl quint を TLC 標準に（--check・打ち切りは N 手まで網羅と報告） | ✅反映済み |  | quint, SKILL.md |  |
| 1204QNT-2 | --run に --backend を通し Rust → TypeScript 自動切替 | ✅反映済み |  | quint |  |
| 1204QNT-3 | EVT と遷移先の対応づけ（brs[].to を schema に・曖昧な分岐を警告） | ✅反映済み |  | schema, quint |  |
| 1204QNT-4 | 破れた不変条件の名前と反例の要約表示（--invariants・ITF） | ✅反映済み | TLC は ITF を出さないため Python 側で出力を解析して要約 | quint |  |
| 1204QNT-5 | observation 相当で各不変条件の状態への到達確認（空振りの報告） | ✅反映済み |  | quint |  |
| 1204QNT-6 | 公平性つきの本物の liveness（TLC --temporal + weakFair） | 見送り | 静止検査で足り、検査が約 2 分に伸びる。人の操作を待つ性質は書き方の決まりで避ける | quint |  |
| 1204QNT-7 | 状態削減（emitted を絞る・inbox 上限） | 見送り | 打ち切りの深さが浅くて困ったときに考える（保留） | quint |  |
| 1204QNT-8 | 反例 1（EscalateToExecutiveMeeting の requires 不足）を本人に確認 | 未対応 | Q13 として DML に記録・本人の判断待ち（スキル改善ではなくモデル側） | その他 |  |
| 1204QNT-柱4 | POLICY の 2 周目の発火（pend・trgs all は EVT ごとの札） | ✅反映済み |  | quint |  |
| 1204QNT-R1 | --duplicates で liveness が必ず通る → 未検査と報告 | ✅反映済み |  | quint |  |
| 1204QNT-R2 | 打ち切り時の『N 手まで網羅』が多すぎた → N−3 | ✅反映済み |  | quint |  |
| 1204QNT-R3 | requires を (集約,CMD) でまとめ前提を他の出し手に誤適用 → 共通前提のみ＋警告 | ✅反映済み |  | quint |  |
| 1204QNT-R4 | 遷移先 1 つで分岐 2 つ以上を黙って出現順対応 → 警告 | ✅反映済み |  | quint |  |
| 1204QNT-R5 | 打ち切り・到達未確認でも終了コード 0 → 3 | ✅反映済み |  | quint |  |
| 1204QNT-R6 | 同じ CMD の 2 通目が inbox でまとまる制約の未記載 → 冒頭と README に追記 | ✅反映済み | 挙動は変えていない | quint, その他 |  |
| 1204QNT-K1 | POLICY に agg が無いと別メッセージ化し偽反例（構造チェックも黙る）→ 補完＋警告 | ✅反映済み |  | quint |  |
| 1204QNT-K2 | POLICY の輪で静止せず liveness 違反が隠れる → 輪の検査（exit 3） | ✅反映済み |  | quint |  |
| 1204QNT-K3 | from/to/via の綴り違い・agg 誤り・起点 EVT 不在・条件の状態名誤りを黙って通す → ⚠ 変換 | ✅反映済み |  | quint |  |
| 1204QNT-K4 | 同名 POLICY・空 DML で TLC 実行失敗 → 名前分け／代入補完 | ✅反映済み |  | quint |  |
| 1204QNT-K5 | 空振りで exit 0・条件の集約無しで exit 1 → 3 と 2 | ✅反映済み |  | quint |  |
| 1204QNT-K6 | 並列実行で Apalache のポート 8822 競合 → 空きポート | ✅反映済み |  | quint |  |
| 1204QNT-K7 | liveness 反例の手順が読めない → 前後状態の差から誰が出した・配送・拒否・発火に | ✅反映済み |  | quint |  |
| 1204QNT-Lean | Lean（Veil）による件数によらない証明の採用 | 見送り | 補助不変条件の手間・反例の読みにくさ・ツールの重さに見合わない（2026-12-04 決定） | quint |  |

総行数 129（うち重複 19）。集計対象 110 件。

## 2. 集計

### 状態別（重複除く）

| 状態 | 件数 |
|---|---|
| ✅反映済み | 73 |
| △一部 | 12 |
| 見送り | 4 |
| 未対応 | 18 |
| 未対応（記述なし） | 3 |
| 計 | 110 |

### 部品別（重複除く。1 件が複数の部品に関わるときは各部品に数える）

| 部品 | 計 | ✅ | △ | 見送り | 未対応 | 未対応（記述なし） |
|---|---|---|---|---|---|---|
| SKILL.md | 40 | 28 | 5 | 0 | 7 | 0 |
| playbook | 14 | 5 | 5 | 0 | 4 | 0 |
| schema | 13 | 4 | 3 | 0 | 5 | 1 |
| dmlctl-UX | 15 | 10 | 4 | 0 | 1 | 0 |
| views | 5 | 2 | 2 | 0 | 1 | 0 |
| checks | 20 | 12 | 2 | 0 | 6 | 0 |
| build-HTML | 9 | 5 | 3 | 0 | 1 | 0 |
| quint | 26 | 20 | 2 | 4 | 0 | 0 |
| artifact-db | 14 | 9 | 3 | 0 | 2 | 0 |
| persona-sim | 1 | 0 | 0 | 0 | 0 | 1 |
| その他 | 12 | 7 | 2 | 0 | 2 | 1 |

## 3. 未対応・△・見送りの部品別一覧

1 件が複数の部品に関わるときは、各部品の節に再掲する。

### SKILL.md（12 件）

- **1128AUTO-A-2** [△一部] why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） — 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる）
- **1128AUTO-C-2** [△一部] dry-run 失敗が本書き込みを止めない（&& の書き方・dmlctl batch） — 文書上は ✅。SKILL.md に && の例は追加、dmlctl batch は見送り
- **1128AUTO-D-3** [△一部] AI が書いた質問文の誤字（同じ読みの別字の点検） — lang ラベルと見比べる手順のみ。機械点検は見送り（精度が出ない）
- **1128INV-7** [未対応（現状確認済み）] 代替の流れの書き方を例つきで（entry は分岐の先に置く等） — SKILL.md「Event Flow」に該当の規則・例無し
- **1128INV-10** [△一部（現状確認済み）] liveness の使いどころ・requires の in に NONE の例 — playbook §3・quality-check・SKILL.md に記述あり。hint には未追加
- **1128INV-12** [未対応（現状確認済み）] 複数選択の回答を決定ログにそのまま記録（chosen 配列 or 指針） — chosen は string のまま・指針も無し
- **1128INV-13** [未対応（現状確認済み）] 採用理由の扱い（『理由は未聴取』に留める or ask_reason） — SKILL.md・パネルに該当無し
- **1128INV-14** [未対応（現状確認済み）] 選択肢の文言の規律（結果と手段を混ぜない・自由記述を挟む）
- **1128INV-15** [未対応（現状確認済み）] 意味チェックを早い段階（フェーズ 3/4/4.6 後）に分ける — quality-check.md に段階分けの記述無し
- **1128INV-16** [未対応（現状確認済み）] Artifact セッションのフェーズ完了出力の決め直し・description/actions 書き漏れ警告 — フェーズ完了テンプレはチャット前提のまま。phase_drift は description/actions を見ない
- **1128INV-18** [△一部（現状確認済み）] コミット可否をパネルの最初の質問に・Stop フックが同じ依頼を繰り返さない — SKILL.md に『冒頭 1 回聞く・報告 1 回』はある（AUTO D-1）。パネルで聞くこと・Stop フック側は未
- **1128INV-19** [未対応（現状確認済み）] ヒント要望が別論点で続いたら『おまかせ』を選択肢に足す

### playbook（9 件）

- **0703G-②** [未対応（現状確認済み）] コンテキストマップ語彙を 8 種に拡張（session-guide 表・glossary に OHS/PL/Partnership/Separate-Ways、enum に Separate-Ways） — schema の rel enum は元から CML 語彙対応。session-guide は 4 種のまま・Separate-Ways は enum に無い・glossary 未追加。F 検証で『フェーズ 4 で rel を必ず問う手順』に縮小提案されたが未反映
- **0703G-⑥** [未対応（現状確認済み）] 集約サイジング 3 原則・競合質問・agg_size_smell チェック — playbook/session-guide に記述無し・チェック無し。F 検証では裏付け弱
- **0703G-⑦** [△一部（現状確認済み）] EVENTUAL-TX の遅延許容 SLA（policies[].within）＋質問＋HTML 併記 — schema・playbook には within あり（F④）。session-guide の質問と HTML 描画は無し
- **0703G-⑧** [未対応（現状確認済み）] Value Object の定義置き場（attrs[].note 運用の明文化 → 将来 vos[]） — 明文化も無し
- **0703G-⑨** [未対応（現状確認済み）] ドメインサービスの表現（当面は『qry で表す』と明文化のみ・YAGNI） — 最小提案の明文化も無し
- **0703F-④** [△一部（現状確認済み）] 時間・期限・SLA の一級表現（within・brs[].after・HTML ⏱） — 文書は ✅（最小実装）。HTML の ⏱ 描画は『将来対応』で未描画
- **1128AUTO-A-2** [△一部] why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） — 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる）
- **1128INV-8** [△一部（現状確認済み）] 検査の都合（1 インスタンス近似の遷移・from: NONE）をモデル本体から分ける — playbook と Quint の食い違いは from: NONE 例外で解消（1204 柱 5）。検査用の遷移を別キーに分ける仕組みは無し
- **1128INV-10** [△一部（現状確認済み）] liveness の使いどころ・requires の in に NONE の例 — playbook §3・quality-check・SKILL.md に記述あり。hint には未追加

### schema（9 件）

- **0703G-②** [未対応（現状確認済み）] コンテキストマップ語彙を 8 種に拡張（session-guide 表・glossary に OHS/PL/Partnership/Separate-Ways、enum に Separate-Ways） — schema の rel enum は元から CML 語彙対応。session-guide は 4 種のまま・Separate-Ways は enum に無い・glossary 未追加。F 検証で『フェーズ 4 で rel を必ず問う手順』に縮小提案されたが未反映
- **0703G-④** [未対応（現状確認済み）] 外部システムの一級表現（bcType に EXTERNAL）＋描画＋ACL 未指定の警告チェック — bcType は FEATURE/APPLICATION/SYSTEM/MICROSERVICE のみ。F 検証で中程度の裏付けあり
- **0703G-⑦** [△一部（現状確認済み）] EVENTUAL-TX の遅延許容 SLA（policies[].within）＋質問＋HTML 併記 — schema・playbook には within あり（F④）。session-guide の質問と HTML 描画は無し
- **0703G-⑧** [未対応（現状確認済み）] Value Object の定義置き場（attrs[].note 運用の明文化 → 将来 vos[]） — 明文化も無し
- **0703G-⑩** [未対応（記述なし）（現状確認済み）] Opportunity 付箋（questions[].kind: opportunity） — 優先度低
- **0703F-④** [△一部（現状確認済み）] 時間・期限・SLA の一級表現（within・brs[].after・HTML ⏱） — 文書は ✅（最小実装）。HTML の ⏱ 描画は『将来対応』で未描画
- **1128INV-8** [△一部（現状確認済み）] 検査の都合（1 インスタンス近似の遷移・from: NONE）をモデル本体から分ける — playbook と Quint の食い違いは from: NONE 例外で解消（1204 柱 5）。検査用の遷移を別キーに分ける仕組みは無し
- **1128INV-11** [未対応（現状確認済み）] 集約・決まり・自動処理・不変条件にも decided_by 相当と ai-decided view — decided_by は decisions[] のみ
- **1128INV-12** [未対応（現状確認済み）] 複数選択の回答を決定ログにそのまま記録（chosen 配列 or 指針） — chosen は string のまま・指針も無し

### dmlctl-UX（5 件）

- **0703L-T14** [△一部（現状確認済み）] merge-yaml がリーフ（配列）を置換するので 1 件追記にも全再送・ネストリストへの add — セレクタ付きパス（xx[k=v].yy）への add は現状動く。merge-yaml でリストを渡したときの警告は無く 1128INV-17 で再燃
- **1128AUTO-A-3** [△一部] 決着後も古い note（確認中）が残る（質問を閉じるとき参照決定を一覧） — 文書上は ✅。意味チェックで指摘する形で代替、一覧する専用コマンドは見送り
- **1128AUTO-C-2** [△一部] dry-run 失敗が本書き込みを止めない（&& の書き方・dmlctl batch） — 文書上は ✅。SKILL.md に && の例は追加、dmlctl batch は見送り
- **1128INV-10** [△一部（現状確認済み）] liveness の使いどころ・requires の in に NONE の例 — playbook §3・quality-check・SKILL.md に記述あり。hint には未追加
- **1128INV-17** [未対応（現状確認済み）] dmlctl 改善（merge-yaml のリスト警告・add --before/--after・init の実時計・decision サブコマンド・rename が affects も置換） — いずれも無し。rename は affects 内の言及を ⚠ 報告するだけ

### views（3 件）

- **0703F-④** [△一部（現状確認済み）] 時間・期限・SLA の一級表現（within・brs[].after・HTML ⏱） — 文書は ✅（最小実装）。HTML の ⏱ 描画は『将来対応』で未描画
- **1128AUTO-A-2** [△一部] why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） — 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる）
- **1128INV-11** [未対応（現状確認済み）] 集約・決まり・自動処理・不変条件にも decided_by 相当と ai-decided view — decided_by は decisions[] のみ

### checks（8 件）

- **0703G-④** [未対応（現状確認済み）] 外部システムの一級表現（bcType に EXTERNAL）＋描画＋ACL 未指定の警告チェック — bcType は FEATURE/APPLICATION/SYSTEM/MICROSERVICE のみ。F 検証で中程度の裏付けあり
- **0703G-⑤** [未対応（現状確認済み）] Reverse Narrative（逆順走査）意味チェック 7 観点目 — checks/ に該当 md 無し。F 検証で『view 修正が先』とされ、その前提（F①）は済み
- **0703G-⑥** [未対応（現状確認済み）] 集約サイジング 3 原則・競合質問・agg_size_smell チェック — playbook/session-guide に記述無し・チェック無し。F 検証では裏付け弱
- **1128AUTO-A-2** [△一部] why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） — 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる）
- **1128AUTO-A-3** [△一部] 決着後も古い note（確認中）が残る（質問を閉じるとき参照決定を一覧） — 文書上は ✅。意味チェックで指摘する形で代替、一覧する専用コマンドは見送り
- **1128INV-3** [未対応（現状確認済み）] 構造チェック alt_flow_takes_default_branch / rules_without_invariants — どちらも checks.py に無い
- **1128INV-15** [未対応（現状確認済み）] 意味チェックを早い段階（フェーズ 3/4/4.6 後）に分ける — quality-check.md に段階分けの記述無し
- **1128INV-16** [未対応（現状確認済み）] Artifact セッションのフェーズ完了出力の決め直し・description/actions 書き漏れ警告 — フェーズ完了テンプレはチャット前提のまま。phase_drift は description/actions を見ない

### build-HTML（4 件）

- **0703G-④** [未対応（現状確認済み）] 外部システムの一級表現（bcType に EXTERNAL）＋描画＋ACL 未指定の警告チェック — bcType は FEATURE/APPLICATION/SYSTEM/MICROSERVICE のみ。F 検証で中程度の裏付けあり
- **0703G-⑦** [△一部（現状確認済み）] EVENTUAL-TX の遅延許容 SLA（policies[].within）＋質問＋HTML 併記 — schema・playbook には within あり（F④）。session-guide の質問と HTML 描画は無し
- **0703F-④** [△一部（現状確認済み）] 時間・期限・SLA の一級表現（within・brs[].after・HTML ⏱） — 文書は ✅（最小実装）。HTML の ⏱ 描画は『将来対応』で未描画
- **1128SET-6** [△一部（現状確認済み）] DB を使うページにギャラリーのサムネイルが付かない — 既知の制約として SKILL.md に書くのみ。サムネイル生成は未

### quint（6 件）

- **1128INV-4** [△一部（現状確認済み）] dml_to_quint に --backend を通し自動切替・SessionStart で quint を入れる — --backend=auto は 1204 柱 1 で済。SessionStart フックは Python 依存のみで quint は入れない
- **1128INV-8** [△一部（現状確認済み）] 検査の都合（1 インスタンス近似の遷移・from: NONE）をモデル本体から分ける — playbook と Quint の食い違いは from: NONE 例外で解消（1204 柱 5）。検査用の遷移を別キーに分ける仕組みは無し
- **1128INV-9** [見送り] 回数上限・複数回起きる集約（複数インスタンス）を Quint 変換で扱う — 1204 で『複数件の集約はやらない』と決定（状態が件数倍・requires の設計判断が要る）。回数上限も未
- **1204QNT-6** [見送り] 公平性つきの本物の liveness（TLC --temporal + weakFair） — 静止検査で足り、検査が約 2 分に伸びる。人の操作を待つ性質は書き方の決まりで避ける
- **1204QNT-7** [見送り] 状態削減（emitted を絞る・inbox 上限） — 打ち切りの深さが浅くて困ったときに考える（保留）
- **1204QNT-Lean** [見送り] Lean（Veil）による件数によらない証明の採用 — 補助不変条件の手間・反例の読みにくさ・ツールの重さに見合わない（2026-12-04 決定）

### artifact-db（5 件）

- **1128AUTO-A-2** [△一部] why が AI の仮置き・why_not が定型文化（省略可・パネル欄・同文言検出） — 文書上は ✅。why_not 省略可と意味チェックは対応、パネルの『選ばなかった理由』欄は見送り（質問が重くなる）
- **1128INV-5** [未対応（現状確認済み）] grill_queue.py / grill_reflect.py（実時計で時刻記録）・grill_pending の未来時刻警告 — scripts/ に grill_pending.py のみ。未来時刻の検出も無し
- **1128INV-13** [未対応（現状確認済み）] 採用理由の扱い（『理由は未聴取』に留める or ask_reason） — SKILL.md・パネルに該当無し
- **1128INV-18** [△一部（現状確認済み）] コミット可否をパネルの最初の質問に・Stop フックが同じ依頼を繰り返さない — SKILL.md に『冒頭 1 回聞く・報告 1 回』はある（AUTO D-1）。パネルで聞くこと・Stop フック側は未
- **1128SET-6** [△一部（現状確認済み）] DB を使うページにギャラリーのサムネイルが付かない — 既知の制約として SKILL.md に書くのみ。サムネイル生成は未

### persona-sim（1 件）

- **0703L-基盤** [未対応（記述なし）] SendMessage で同一質問に 2 回回答が走る（シミュレーション基盤） — スキル外の注記。対応不要とも書かれていない

### その他（5 件）

- **0703G-②** [未対応（現状確認済み）] コンテキストマップ語彙を 8 種に拡張（session-guide 表・glossary に OHS/PL/Partnership/Separate-Ways、enum に Separate-Ways） — schema の rel enum は元から CML 語彙対応。session-guide は 4 種のまま・Separate-Ways は enum に無い・glossary 未追加。F 検証で『フェーズ 4 で rel を必ず問う手順』に縮小提案されたが未反映
- **1128INV-4** [△一部（現状確認済み）] dml_to_quint に --backend を通し自動切替・SessionStart で quint を入れる — --backend=auto は 1204 柱 1 で済。SessionStart フックは Python 依存のみで quint は入れない
- **1128INV-18** [△一部（現状確認済み）] コミット可否をパネルの最初の質問に・Stop フックが同じ依頼を繰り返さない — SKILL.md に『冒頭 1 回聞く・報告 1 回』はある（AUTO D-1）。パネルで聞くこと・Stop フック側は未
- **1128INV-20** [未対応（記述なし）] 意味チェックのサブエージェントのコスト（軽いモデルを試す）
- **1204QNT-8** [未対応] 反例 1（EscalateToExecutiveMeeting の requires 不足）を本人に確認 — Q13 として DML に記録・本人の判断待ち（スキル改善ではなくモデル側）
