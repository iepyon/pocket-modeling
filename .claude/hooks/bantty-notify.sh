#!/bin/sh
# bantty が置いたもの。クラウドで動く作業役が、許可や計画への同意を待って止まるときに、Mac の bantty へ知らせる。
# 中身のない目印のブランチ bantty-wait/<セッション>-<時刻> を push する。bantty は受け取ると消す。
# 送るのは、道具の名前とセッションの番号だけ。Mac で動く Claude Code や、bantty が始めていないクラウドの作業では、何もしない。
[ "${CLAUDE_CODE_REMOTE:-}" = true ] && [ -n "${CLAUDE_CODE_REMOTE_SESSION_ID:-}" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
case "$(git rev-parse --abbrev-ref HEAD 2>/dev/null)" in work/* | review/*) ;; *) exit 0 ;; esac
tool=$(tr -d '\n' | sed -n 's/.*"tool_name" *: *"\([A-Za-z0-9_.:-]*\)".*/\1/p')
export GIT_AUTHOR_NAME=bantty GIT_AUTHOR_EMAIL=bantty@localhost GIT_COMMITTER_NAME=bantty GIT_COMMITTER_EMAIL=bantty@localhost
mark=$(printf '確認待ち: %s\n\nBantty: waiting\n' "${tool:-?}" | git commit-tree "$(git mktree </dev/null)") || exit 0
git push -q origin "$mark:refs/heads/bantty-wait/${CLAUDE_CODE_REMOTE_SESSION_ID#*_}-$(date +%s)" >/dev/null 2>&1
exit 0
