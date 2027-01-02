#!/bin/sh
# bantty が始めた作業だけに付ける git フック。Mac とクラウドで同じものを使う。
# 置き場所（core.hooksPath）に、フックの名前の数だけ同じ中身を置く（guard.py の make_hooks）。本人のコミットと push には付かない。
#   allow     承認の前でもコミットに入れてよい場所（正規表現を1行に1つ）
#   approved  承認されると置かれる印。あれば、どこでもコミットできる
#   push      push してよいブランチ（refs/heads/… を1行に1つ）
#   repo      守るリポジトリの .git。テストが作る別のリポジトリなど、ほかの場所では確かめない
#   original  もとのフックの置き場所（クラウドで、もとの設定を上書きしたとき）。守りのあとに、同じ名前のフックを動かす
at=${0%/*}
name=${0##*/}
common=$(git rev-parse --git-common-dir)
original=$(cat "$at/original" 2>/dev/null)
# Mac では環境変数で差し替えているだけなので、もとの設定がそのまま読める
[ -n "$original" ] || original=$(GIT_CONFIG_COUNT=0 git config --path core.hooksPath)
if [ -z "$original" ] || [ "$original" -ef "$at" ]; then original=$common/hooks; fi
original=$original/$name
guards() { [ "$common" -ef "$(cat "$at/repo")" ]; }

stop() { echo "bantty: $*" >&2; exit 1; }

check_commits() { # コミットをブランチに記録する直前。pre-commit と違い、--no-verify でも動く
  while read -r old new ref; do
    case $ref in refs/heads/*) ;; *) continue ;; esac
    case $new in ref:*) continue ;; *[!0]*) ;; *) continue ;; esac
    # どのブランチにもまだないコミットだけを見る。main の取り込みは止めない
    names=$(git -c core.quotePath=false log -c --no-renames --name-only --format= "$new" --not --branches --remotes --) || stop "コミットの中身を確かめられないので、止めました。"
    bad=$(printf '%s\n' "$names" | LC_ALL=C grep -av '^$' | LC_ALL=C grep -aEv -f "$at/allow" | head -n 3 | tr '\n' ' ')
    [ -z "$bad" ] || stop "承認の前なので、ここはまだコミットできません: ${bad}。承認を待ってください。別の方法で記録しないでください。"
  done
}

check_push() {
  while read -r from new ref old; do
    grep -qxF -e "$ref" "$at/push" || stop "ここへは push できません: ${ref}。push してよいのは、この作業のブランチだけです。"
    case $old in *[!0]*) ;; *) continue ;; esac
    case $new in *[!0]*) ;; *) stop "ブランチは消せません。" ;; esac
    git merge-base --is-ancestor "$old" "$new" 2>/dev/null || stop "履歴を書き換える push はできません。先に git fetch をして、GitHub にある分を取り込んでください。"
  done
}

case $name in
  reference-transaction|pre-push)
    lines=$(cat)
    if [ -n "$lines" ] && guards; then
      if [ "$name" = pre-push ]; then printf '%s\n' "$lines" | check_push || exit 1
      elif [ "$1" = prepared ] && [ ! -e "$at/approved" ]; then printf '%s\n' "$lines" | check_commits || exit 1
      fi
    fi
    [ -x "$original" ] || exit 0
    if [ -n "$lines" ]; then printf '%s\n' "$lines" | "$original" "$@"; else "$original" "$@" </dev/null; fi ;;
  *)
    [ -x "$original" ] || exit 0
    exec "$original" "$@" ;;
esac
