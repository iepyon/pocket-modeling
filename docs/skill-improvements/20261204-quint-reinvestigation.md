# Quint の再調査: できること・できないこと（2026-12-04）

前回（`20261128-invariants-flows-and-grill-tooling.md`）の時点では `dmlctl quint` は「ランダム検査（TypeScript 評価器）＋ Apalache の有界検査」の 2 本だった。その後 Quint 本体が 0.35.0 まで進み、検査器の選択肢が増えた。手元（クラウドのセッション）で実際に回し直して、何ができて何ができないかを整理する。

「○」は、このセッションで実際に動かして確かめたこと。それ以外は CHANGELOG と公式ドキュメント（GitHub 上の `docs/`）からの情報。

## 1. 結論

- **TLC バックエンド（`quint verify --backend=tlc`）が使える。これが今回いちばん大きい。** ○ 事業計画書のモデル（`eventstorming-20261128-0900`）で、ランダム検査 6000 通りでは「違反なし」だった性質に、TLC が **10 秒で反例を 2 件**出した（1 件は本物のモデルの穴、1 件は変換の偽反例）。「ランダム検査で違反なし」はやはり当てにならない。
- **本物の liveness（公平性つき）が TLC で検査できる。** ○ 小さな例で、`weakFair(配送, vars) implies always(要求 implies eventually(確定))` が TLC で通り、公平性なしでは「ずっと足踏み」の反例が出ることを確かめた。いまの「静止状態での safety への置き換え」をやめられる見込みがある（DML 規模での検証は未実施）。
- **ただし状態爆発は避けられない。** ○ ミートアップのモデル（`eventstorming-20260905-1311`）は TLC で 7 分・約 2,000 万状態を数えても終わらなかった（32 手までは網羅済みで違反なし）。原因は `emitted` / `fired` / `inbox` の集合が状態に入っていること。
- **この環境では使えないもの**: Rust 評価器（`quint run` の既定）と Veil。どちらも GitHub / Lean の配布元からの取得がプロキシで止まる。

## 2. Quint 0.35.0 の検査器の一覧

| 検査器 | コマンド | 何をするか | 網羅性 | この環境で ○ |
|---|---|---|---|---|
| 乱択シミュレーション（Rust） | `quint run`（既定） | ランダムに経路をたどって不変条件を見る。マルチスレッド | なし（見つかったら反例、見つからなければ何も言えない） | ✗ 評価器を GitHub から取れない（`QNT516 ... Forbidden`） |
| 乱択シミュレーション（TypeScript） | `quint run --backend=typescript` | 同上。単一スレッド | なし | ✓ 1 本 30〜45 秒（6000 通り・30 手） |
| Apalache | `quint verify`（既定） | SMT による有界モデル検査 | `--max-steps` 手まで網羅 | ✓ 5 手で約 17 秒。前回の計測では 9 手で約 2 分 |
| **TLC** | `quint verify --backend=tlc` | 明示状態の幅優先探索。手数の上限なし | 状態空間が有限なら完全。打ち切っても「到達した深さまで」は網羅 | ✓ Apalache の配布物に同梱の TLC が動く |
| Veil | `quint verify --backend=veil` | Lean 上の検査器。帰納的不変条件の証明、不変条件の合成、Lean による証明の確認 | 定数のすべての値について証明できる | ✗ Lean（elan）の取得が 403 |

その他、0.25〜0.35 で入った使えそうな機能:

- `invariant` / `observation` 定義と `--observation`（0.34）: 「この状態に到達できるか」を探させる。**到達可能性の確認**（例: 条件付き承認まで本当に行けるか）に使える。検査が「違反なし」なのに、そもそもその状態に届いていない、を見分けられる
- `--invariants`（複数指定、0.25.1）: どの不変条件が破れたかを名前で出す。いまの `allInvariants` の 1 本まとめより反例が読みやすい
- `--inductive-invariant`（0.26）: 帰納的不変条件の検査（Apalache）。手数に依存しない証明になるが、補助の不変条件を人が書く必要がある
- `leadsTo`（0.32）、temporal 定義で action を使える（0.33）
- `--out-itf`: 反例を JSON（ITF）で出す。HTML への反例表示に使える

## 3. 今回の実測

対象 2 本。`dmlctl quint` が生成した `.qnt` をそのまま使った。

| モデル | 性質 | TS 乱択（6000 通り・30 手） | Apalache | TLC |
|---|---|---|---|---|
| 20261128-0900（事業計画書） | safety | 違反なし（33 秒） | 5 手まで違反なし（17 秒） | **18 手の反例**（10 秒、36 万状態） |
| 同上 | liveness（静止検査） | 違反なし（31 秒） | 未実施 | **19 手の反例**（9 秒、3,625 状態） |
| 20260905-1311（ミートアップ） | safety | 違反なし（43 秒） | 未実施 | 7 分で打ち切り。32 手まで網羅して違反なし（2,028 万状態） |
| 同上 | liveness（静止検査） | 違反なし（45 秒） | 未実施 | 未実施（打ち切り） |

### 反例 1（本物）: 古い一次判定のまま経営会議に上がる

`NoPlanChangeWhileUnderExecutiveReview`（経営会議の審議中に計画書は書き換わらない）が破れる。

1. 起案者が計画書を提出する（`SUBMITTED`）
2. 起案者が修正を出し、同時に一次判定も依頼される（どちらも配送待ち）
3. 修正が先に届いて計画書が `REVISED` に戻る
4. 判定基準が定まり、一次判定が（修正前の版について）`PASSED` になる
5. 起案者が経営会議に上げる → `ApprovalCase = ESCALATED` のまま計画書は `REVISED`

`EscalateToExecutiveMeeting` に「計画書が `SUBMITTED` であること」の `requires` が無いのが原因。一次判定と修正の順序が入れ替わる、という非同期の競合で、ランダム検査では 6000 通りでも当たらなかった。この不変条件は前回のメモ §5 で「本人の確認を経ていない」としたもの。直し方（`requires` を足す／一次判定を版に結びつける）は本人に確かめる必要があるので、DML はまだ触っていない。

### 反例 2（偽物）: EVT と遷移先の対応づけのずれ

`ConditionalApprovalIsResolved`（条件付き承認は、いずれ確認か取り消しに決着する）が破れる。最後の状態は `ApprovalCase = CONDITIONALLY_APPROVED` なのに、発生した EVT は `PlanApproved` だけで `PlanConditionallyApproved` が無い。そのため期限切れの自動処理（`PlanConditionallyApproved` が起点）が発火せず、静止してしまう。

`DecideOnPlan` の分岐と遷移先の対応づけが合っていない（変換の「EVT と遷移先の対応は過大近似」の制約が表に出た）。モデルの穴ではなく **変換器の問題**。乱択では当たらなかったので、前回はこの偽反例の存在自体に気づけていなかった。

## 4. できること（DML × Quint の組み合わせで）

- 集約をまたぐ状態の組み合わせ（safety）を、POLICY の非同期・配送順の揺れ・拒否込みで調べる
- `requires` による他集約の状態の前提を、配送の条件として反映する
- TLC なら、状態空間が小さいモデル（3,000〜40 万状態規模）は **数秒〜十数秒で全経路を網羅**できる。違反なしを「この変換モデルの範囲では保証」と言える
- 大きいモデルでも TLC の幅優先の打ち切り結果は「N 手まではすべての経路で違反なし」と言える。乱択よりはるかに強い
- 公平性つきの本物の liveness（TLC、小規模で確認）
- 到達可能性の確認（`observation`）
- 反例の機械可読な出力（ITF）

## 5. できないこと・弱いこと

### Quint／検査器そのものの限界

- **状態爆発**。TLC は状態をすべて数えるので、集約・POLICY が増えると終わらない。ミートアップ規模（集約 8 前後・POLICY 多数）で 7 分以上
- Apalache は有界。深い反例（今回 18 手）は手数を上げないと届かず、手数を上げると急に遅くなる
- Apalache の temporal 検査は「部分的サポート」。fairness を含む liveness は実用外（前回の判断は今も同じ）
- 乱択は網羅性ゼロ。「違反なし」は何も保証しない
- 整数・文字列の無限の領域は TLC では扱えない（今の変換は有限の文字列集合だけなので問題にならない）
- Veil の証明は Lean の知識と、補助の不変条件を書く手間が要る。DML から自動では出ない

### 変換（`dml_to_quint.py`）の抽象化による限界

- 各集約 1 インスタンス。「相談が複数並ぶ」「申込 N 件のうち 1 件」は表せない
- POLICY は 1 回の実行で 1 回しか発火しない（`fired` 集合）。同じ集約が 2 周目に入ると、2 周目の自動処理が起きない
- EVT と遷移先の対応づけは過大近似。**偽反例が出る**（今回の反例 2）
- 回数の上限（「5 回まで」）、属性の値、期限・時間は表せない。自然文の `rules` / `errs` は読まない
- `emitted` を集合で持つので「同じ EVT が 2 回目に起きた」が区別できない

### この環境（クラウドのセッション）の制約

- Rust 評価器と Veil は取得できない。`quint run` は `--backend=typescript` の明示が必要
- Apalache の配布物は取得できた（TLC もその中に入っている）
- 公式サイト（quint-lang.org）はネットワーク設定で許可されておらず読めない。GitHub 上の `docs/` と CHANGELOG で代用した
- `quint verify` はカレントに `_apalache-out/` を作る（`.gitignore` に追加した）

## 6. 改善の提案

前回のメモの #4・#8・#9・#10 に関係する。優先順に並べる。

| # | 何をするか | 場所 | 根拠 |
|---|---|---|---|
| 1 | `dmlctl quint` に `--tlc` を足し、**標準の検査を TLC にする**。時間の上限（例 60 秒）で打ち切ったら「N 手まで網羅、違反なし」と報告する。乱択は TLC が終わらないときの補助に下げる | `dml_to_quint.py` / SKILL.md | §3 の反例 2 件 |
| 2 | `--run` に `--backend` を通し、Rust 評価器が取れないときは typescript に自動で切り替える（前回 #4 と同じ。まだ未対応） | `dml_to_quint.py` | ○ 今回も既定のままでは失敗 |
| 3 | 変換器の EVT と遷移先の対応づけを直す。`brs[].to`（分岐ごとの遷移先）を DML に書けるようにするのが確実。少なくとも、対応づけが曖昧な分岐を変換時に警告する | `dml.schema.yaml` / `dml_to_quint.py` | 反例 2 |
| 4 | 不変条件ごとに `--invariants` で名前を出し、反例を ITF で出して、最後の状態と「どの不変条件が破れたか」を要約して表示する | `dml_to_quint.py` | 今回、反例を読むのに手作業で grep した |
| 5 | `observation` を生成し、各 `invariants[]` に出てくる状態に**到達できるか**も確かめる。届かないなら「違反なし」は空振りと報告する | `dml_to_quint.py` | 乱択では届いていなかった |
| 6 | liveness を TLC の `--temporal` ＋ `weakFair`（システム側の遷移に公平性）で書き出す版を試作し、静止検査と結果を比べる。人の操作を待つ性質は、人の操作に公平性を置かないことで「人が動かなければ止まる」を正しく表せる | `dml_to_quint.py` | ○ 小さな例で動作確認 |
| 7 | 状態を減らす。`emitted` を「POLICY の起点になる EVT」と「`next` の先行 EVT」に絞る、`inbox` の上限を設ける | `dml_to_quint.py` | ミートアップのモデルが終わらない |
| 8 | 反例 1 を本人に確かめる（`EscalateToExecutiveMeeting` に `requires: BusinessPlan in [SUBMITTED]` を足すか、一次判定を版に結びつけるか） | 20261128-0900 の DML | 反例 1 |

## 7. 参照

- Quint CHANGELOG（v0.25.0〜v0.35.0）: https://github.com/informalsystems/quint/blob/main/CHANGELOG.md
- Model checkers（Apalache / TLC の比較）: https://github.com/informalsystems/quint/blob/main/docs/content/docs/model-checkers.mdx
- 変換モデルの詳細: `.claude/skills/eventstorming-facilitator/scripts/dml_to_quint.py` 冒頭
