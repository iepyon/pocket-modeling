#!/bin/bash
# SessionStart hook — スキルの Python 依存（pyyaml / jsonschema / ruamel.yaml）と、モデル検査の quint CLI を入れる。
# クラウドの新しいセッションには入っていないため、最初の dmlctl init が exit 3 で落ちるのを防ぐ。
# すでに入っていれば何もしない（冪等）。失敗してもセッションは止めない（どの手順も exit 0 で抜ける）。
set -u
# quint は版を固定して入れる（毎セッション最新版を root で global に入れると、公開版の差し替え・乗っ取りがそのまま入る）。
# 上げるときはこの値を変えて `d quint <file> --check` とテストを通す
QUINT_VERSION="0.35.0"
cd "${CLAUDE_PROJECT_DIR:-$(pwd)}" || exit 0

install_python_deps() {
  # import せずに在否だけ見る（毎回のセッション開始を遅くしない）
  if python3 -c 'import sys; from importlib.util import find_spec as f; sys.exit(0 if all(f(m) for m in ("yaml", "jsonschema", "ruamel.yaml")) else 1)' >/dev/null 2>&1; then
    return 0
  fi
  local REQ=".claude/skills/eventstorming-facilitator/requirements.txt"
  # オフラインでもセッション開始を長く止めない
  local PIP_OPTS="--disable-pip-version-check --retries 1 --timeout 10"
  python3 -m pip install -q $PIP_OPTS --root-user-action=ignore -r "$REQ" >/dev/null 2>&1 \
    || python3 -m pip install -q $PIP_OPTS --user -r "$REQ" >/dev/null 2>&1 \
    || echo "[session-start] 依存のインストールに失敗しました。手動で: pip install -r $REQ" >&2
}

install_quint() {
  # dmlctl quint（モデル検査）用。無くてもスキルの他の機能は動くので、入らなくても止めない
  command -v quint >/dev/null 2>&1 && return 0
  if ! command -v npm >/dev/null 2>&1; then
    echo "[session-start] npm が無いため quint を入れていません（モデル検査 dmlctl quint を使うなら: npm i -g @informalsystems/quint@$QUINT_VERSION）" >&2
    return 0
  fi
  # 取得が止まってもセッション開始を長く止めない
  if command -v timeout >/dev/null 2>&1; then
    timeout 180 npm install -g --no-audit --no-fund --loglevel=error "@informalsystems/quint@$QUINT_VERSION" >/dev/null 2>&1
  else
    npm install -g --no-audit --no-fund --loglevel=error "@informalsystems/quint@$QUINT_VERSION" >/dev/null 2>&1
  fi
  command -v quint >/dev/null 2>&1 \
    || echo "[session-start] quint のインストールに失敗しました。モデル検査を使うなら手動で: npm i -g @informalsystems/quint@$QUINT_VERSION" >&2
  # TLC / Apalache は Java 21 以上が要る（初回の quint verify で Apalache を取得する）
  command -v java >/dev/null 2>&1 \
    || echo "[session-start] java が無いため、quint の TLC 検査（dmlctl quint --check）は動きません（Java 21 以上が必要）" >&2
}

install_python_deps
install_quint
exit 0
