# Spec: dmlctl の実行を許可に入れる
## 図
```mermaid
flowchart TD
A[Bash のコマンド] --> B[1つずつに分ける]
B --> C{＋ 許可の2行か<br/>読むだけの命令か}
C -->|全部そう| D[待たずに動く]
C -->|1つでも違う| E[これまでどおり<br/>許可を待つ]
```
## 要件
1. dmlctl と eventstorming_build の実行を許可する。理由: モデリングで何度も使う。
2. CLAUDE.md の例を、許可に一致する書き方で実行させる。理由: 関数 `d` 経由では書き出しが一致しない。
## 設計
- `.claude/settings.json`: 最上位に `permissions.allow` を足し、次の2行を入れる。
  - `Bash(python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py:*)`
  - `Bash(python3 .claude/skills/eventstorming-facilitator/scripts/eventstorming_build.py:*)`
- `CLAUDE.md`: 関数 `d()` の行を、次の行に置き換える。例の行は変えない。
  - `# 下の d は python3 .claude/skills/eventstorming-facilitator/scripts/dmlctl.py の略。関数は定義せず、このパスのまま実行する`
## 完成条件
- **許可が2行だけ入る**: settings.json が JSON として読め、`permissions` が上の2行の `allow` だけである
- **フックが残る**: settings.json の `hooks` が、変更前と同じ内容である
- **d の説明が置き換わる**: CLAUDE.md の差分が上の1行の置き換えだけで、`d() {` が0件である
- **書いたパスで動く**: 例の `d views` と `d checks` を、略さないパスでルートから実行すると、終了コード0になる
## 懸念点
- 効く: ルートから上のパスのまま実行したとき。`&&` や改行でつないでも、全部が許可か読むだけの命令なら待たない。
- 効かない: `python3 - <<'E' …`。12/29 の 20:27 に止まったとき、記録の最後にあったのはこれで、同じ所でまた止まりうる。
- 効かない見込み: `git pull`、`set -e`、関数 `d()` の定義と1つにまとめた実行。12/29 はこの形だった（公式文書に明記なし）。
- 効かない: 絶対パスや `$SKILL/dmlctl.py`（README の例）。書き出しが違う。
- クラウドでも、複数のリポジトリで始めた作業には、この設定が読まれない（公式文書）。
- 許可すると、`quint --out` などで指定した場所への書き込みも、確認なしになりうる。
- 実際に待たなくなるかは、この作業の中では確かめられない。次にこの Mac でモデリングするときに見る。
- 含めないもの: `python3 -` などの許可。広げるかは利用者が決める。
## 任意の確認
- plan: しない
- diff: する
- PR の前: する
- 理由: 中身は決まっているが、許可を広げる変更のため
