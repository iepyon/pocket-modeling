# Evidence: 野鳥観察アプリのモデリングを途中まで試す

## 1. フェーズ3まで書けている
- 結果: 満たした
- 確かめ方: `dmlctl view` の `session-meta`、`narratives`、`scenarios` を見た
- 出力: `phase` は 3。うまくいく流れ1本、別の流れ2本。出来事を起こす行為が業務の順に8件。`pivotal: true` は3件（場所が決まる、鳥が分かる、記録が残る）で、利用者が選んだ3つと同じ

## 2. DML が検証を通る
- 結果: 満たした
- 確かめ方: `python3 .claude/skills/eventstorming-facilitator/scripts/validate_dml.py docs/eventstorming/eventstorming-20261229-1922.dml.yaml`
- 出力: `schema OK`

## 3. 暫定の流れ図が見られる
- 結果: 満たした
- 確かめ方: Artifact に載せたものと同じ HTML を、クラウドのブラウザで開いて流れ図を見た。URL は報告のコミットで送った。claude.ai の画面での表示そのものは見ていない
- 出力: 「2. Event Walkthrough」に、出来事が1列に並び、利用者が選んだ3つだけに ⭐ が付く。「何の鳥か分かった」と「見分けるのをあきらめた」は続いて見えるが、実際はどちらか一方（DML の note に書いた）。https://claude.ai/artifact/ECobhChadPCyFbZuwv5GDU （見られるのは利用者本人だけ）

## 4. 未確認のことが残っている
- 結果: 満たした
- 確かめ方: `dmlctl view --view=open-questions` と、DML の中の `[?]` を見て、利用者の答えと1つずつ見比べた
- 出力: open の質問が7件（Q4、Q5、Q8〜Q11、Q14）、`[?]` が4か所。レビューで見つかった「自分ひとりで野鳥観察に出かける」は、聞いていないことだったので消し、Q14 に入れた。作業役が仮に置いたこと（中心の流れの選び方、まとまりの名前）には、仮と書いてある

## 5. ほかのファイルが変わらない
- 結果: 満たしていない
- 確かめ方: `git diff --stat origin/main...HEAD` を見た
- 出力: 作業役が変えたのは、新しい DML と `intent/birding-app/` だけ。ほかに、途中で bantty がこのブランチに足した `.claude/hooks/bantty-notify.sh` と `.claude/settings.json`（コミット aea9096）が差分に入っている。作業役は戻していない
