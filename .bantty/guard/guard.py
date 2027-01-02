"""bantty の作業に付ける守り。対象のリポジトリの .bantty/guard/ に写して、クラウドの会話のフックからも使う。

guard.py prompt   UserPromptSubmit: 役と、本人の承認を記録する
guard.py tool     PreToolUse: 承認の前の書き込み、マージ、選んでいないコネクタなどを断る

クラウドでは、ほかの会話からの文は <task-notification> の知らせとして届き、文そのものはここに来ない（2027-01-02 に本物で確かめた）。
だから、【bantty 承認】で始まって届いた文は、本人が送ったものと見てよい。
役の書いていない会話（本人が自分で始めたもの）には、何もしない。わざと外そうとする動きまでは止められない。
ほかのファイルを読み込まずに、これ1つで動くようにしておく。Mac では make_hooks だけを使う（lib/launch.py）。
"""
import json, os, re, shlex, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(HERE))  # 対象のリポジトリ（クラウドで使うとき）
NAMES = """applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit prepare-commit-msg commit-msg post-commit pre-rebase
 post-checkout post-merge pre-push reference-transaction push-to-checkout pre-auto-gc post-rewrite sendemail-validate post-index-change""".split()
LEAD, WORKER, REVIEWER = "まとめ役", "作業役", "確認役"
ROLE = re.compile(r"【bantty 役】 (?:(まとめ役)|(作業役|確認役) ([a-z0-9][a-z0-9-]{0,60}) (dev|look))[ \t]*(?:\n|\Z)")
NARROW = re.compile(r"使うコネクタ[:：][ \t]*([^\n]*)(?:\n|\Z)")  # 役の次の行にあれば、この作業ではここまでに絞る
APPROVAL = re.compile(r"【bantty 承認】 ([a-z0-9-]+)")
SESSIONS = {"send_message", "get_session", "read_documentation", "subscribe_pr_activity", "unsubscribe_pr_activity", "send_later"}
LEADS = SESSIONS | {"create_session", "list_sessions", "list_events", "get_event", "interrupt_session", "archive_session"}
PAGES = {"list_artifacts", "list_folders", "list_types", "read_shared_artifact", "share_artifact", "delete_artifact"}  # 利用者のほかのページに届くもの
LOOKS = {"cat", "grep", "rg", "ls", "head", "tail", "wc", "diff", "jq", "show", "log", "status", "blame", "ls-files"}  # 読むだけの命令
WRITES = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def ask_git(*args, where=None):
    r = subprocess.run(["git", "-C", where or ROOT, *args], capture_output=True, text=True, errors="replace", timeout=10)
    return r.stdout.strip() if r.returncode == 0 else None


# ---- git フック（Mac とクラウドで共通）

def literal(text):
    """grep -E で、そのままの文字として合う形。"""
    return re.sub(r"([][\\.^$*+?(){}|])", r"\\\1", text)


def make_hooks(at, allow, push, repo):
    """git フックの置き場所を作る。allow が空なら、何もコミットできない。"""
    shutil.rmtree(at, ignore_errors=True)
    os.makedirs(at)
    for name, lines in (("allow", allow or ["^$"]), ("push", push), ("repo", [repo])):
        with open(os.path.join(at, name), "w") as f:
            f.write("".join(l + "\n" for l in lines))
    for name in NAMES:
        path = os.path.join(at, name)
        shutil.copyfile(os.path.join(HERE, "githook.sh"), path)
        os.chmod(path, 0o755)


def mark_approved(at, on):
    """承認の印を置くか、外す。"""
    path = os.path.join(at, "approved")
    if on:
        open(path, "w").close()
    elif os.path.exists(path):
        os.unlink(path)


# ---- クラウドの会話

def session_place(d):
    """この会話の記録の置き場所。"""
    common = ask_git("rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.join(common, "bantty", re.sub(r"[^A-Za-z0-9-]", "", str(d.get("session_id"))) or "one")


def chosen_connectors():
    """共通の設定で選んだコネクタ。main に入っている版だけを見るので、作業役が自分のブランチで書き換えても変わらない。"""
    for ref in ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master"):
        if ask_git("rev-parse", "-q", "--verify", ref):
            text = ask_git("show", ref + ":.bantty/settings.json")
            break
    else:
        text = ask_git("show", "HEAD:.bantty/settings.json")
    try:
        found = json.loads(text or "{}").get("connectors", [])
    except (ValueError, AttributeError):
        return []
    return [c for c in found if isinstance(c, str)] if isinstance(found, list) else []


def same_name(name):
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"^claude[ _.]ai[ _]", "", name.lower())).strip("_")


def take_role(at, text):
    """役を覚え、git フックを付ける。役は、最初に届いたものから変えない。"""
    m = ROLE.match(text)
    if not m:
        return None
    role = {"role": m[1] or m[2], "slug": m[3] or "", "kind": m[4] or ""}
    use, n = chosen_connectors(), NARROW.match(text, m.end())
    if n:
        want = {same_name(x) for x in re.split(r"[、,]", n[1])}
        use = [c for c in use if same_name(c) in want]
    builds = role["role"] == WORKER and role["kind"] == "dev"
    make_hooks(at, ["^intent/"] if builds else [], ["refs/heads/work/" + role["slug"]] if builds else [], os.path.dirname(os.path.dirname(at)))
    role["connectors"] = use
    kept = os.path.join(os.path.dirname(at), "guard")  # 別のブランチに移っても、フックが動くようにする（lib/plant.py の hook_line）
    if not (os.path.isdir(kept) and os.path.samefile(kept, HERE)):
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(HERE, kept)
    with open(os.path.join(at, "role.json"), "w") as f:
        json.dump(role, f, ensure_ascii=False)
    hang_hooks(at)
    return role


def hang_hooks(at):
    """git フックの置き場所を、こちらに向ける。husky などが途中で付け替えたら、それを「もとのフック」として呼ぶ。"""
    now = ask_git("config", "core.hooksPath") or ""
    if now != at:
        if os.sep + "bantty" + os.sep not in now:
            with open(os.path.join(at, "original"), "w") as f:
                f.write(now + "\n")
        ask_git("config", "core.hooksPath", at)


def note_approval(at, role, text):
    """本人の承認。読んだ版が、いまの文書と同じ中身のときだけ記録する。(記録したか, 伝えること)"""
    m = APPROVAL.match(text)
    if not m or role["role"] != WORKER or role["kind"] != "dev":
        return ""
    if m[1] != role["slug"]:
        return "この承認は、別の作業（%s）のものです。進まないでください。" % m[1]
    if os.path.exists(os.path.join(at, "approved")):
        return ""
    read = dict(re.findall(r"(intent|spec)\.md ([0-9a-f]{7,64})", text))
    for name in ("intent", "spec"):
        path = "intent/%s/%s.md" % (role["slug"], name)
        if name not in read or not os.path.exists(os.path.join(ROOT, path)) or ask_git("diff", "--quiet", read[name], "--", path) is None:
            return "%s.md が、利用者の読んだ版と違うか、確かめられないので、承認を記録していません。いまの版を docs/ に置き直し、もう一度承認を求めてください。" % name
    mark_approved(at, True)
    return "承認を記録しました。コードを変えて構いません。"


def known_role(d):
    """この会話の (記録の場所, 役)。役のない会話なら役は None。記録が消えていたら、会話の控えから作り直す。"""
    at = session_place(d)
    path = os.path.join(at, "role.json")
    if not os.path.exists(path):
        if os.path.isdir(at):
            return at, None
        for text in said_here(d.get("transcript_path")):
            if not os.path.exists(path):
                take_role(at, text)
            elif APPROVAL.match(text):
                with open(path) as f:
                    note_approval(at, json.load(f), text)
        if not os.path.exists(path):
            os.makedirs(at, exist_ok=True)  # 役のない会話。次からは控えを読まない
            return at, None
    with open(path) as f:
        return at, json.load(f)


def said_here(path):
    """会話の控えにある、この会話に直接届いた文。道具の結果は含めない。"""
    try:
        with open(path or "", errors="replace") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    said = d["message"]["content"] if d.get("type") == "user" and not d.get("isMeta") else ""
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if isinstance(said, list):
                    said = "" if any(not isinstance(b, dict) or b.get("type") == "tool_result" for b in said) else "\n".join(b.get("text", "") for b in said)
                if isinstance(said, str) and said:
                    yield said
    except OSError:
        return


def shell_parts(command):
    """シェルの文を、命令ごとの言葉に分ける。だいたいでよい。本当に止めるのは git フック。"""
    for part in re.split(r"\|\||&&|[\n;|&()`]", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.split()
        sets = []
        while words and (re.match(r"\w+=", words[0]) or words[0] in ("env", "command", "sudo", "time", "exec", "export", "{", "then", "do", "else", "if", "!")):
            sets.append(words.pop(0))
        yield sets, words, part


def skips(sub, words):
    """git フックを飛ばす指定があるか。commit の -n は --no-verify のこと。"""
    for w in words:
        if w == "--":
            return False
        if re.fullmatch("--no-verif?y?", w):
            return True
        if sub == "commit" and re.match(r"-[a-zA-Z]", w):
            for c in w[1:]:
                if c == "n":
                    return True
                if c in "mFCctSu":  # この先は値
                    break
    return False


def shell_stop(command):
    """シェルの命令を断る理由。"""
    if re.search(r"\.git/bantty\b", command):
        return "bantty の守りの記録には触れられません。"
    guarded = re.compile(r"\.bantty/guard\b|\.claude/settings[\w.]*json")
    for sets, words, part in shell_parts(command):
        if any(s.startswith("GIT_CONFIG") for s in sets + words[:1]):
            return "git の設定を、環境変数で差し替えることはできません。"
        name = os.path.basename(words[0]) if words else ""
        if guarded.search(part) and (">" in part or not (name in LOOKS or name == "git" and any(w in LOOKS for w in words[1:4]))):
            return "守りの設定（.bantty/guard と .claude/settings.json）は、読むだけにしてください。"
        if name == "git":
            at = 1
            while at < len(words) and words[at].startswith("-"):
                at += 2 if words[at] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env") else 1
            if re.search(r"core\.hookspath", " ".join(words[1:at]) + (" " + " ".join(words[at:]) if words[at:at + 1] == ["config"] else ""), re.I):
                return "git フックの置き場所は変えられません。"
            if skips(words[at] if at < len(words) else "", words[at + 1:]):
                return "git フックは飛ばせません（--no-verify）。フックが断ったなら、その理由に従ってください。"
        elif name == "gh" and words[1:3] == ["pr", "merge"]:
            return "PR のマージは、利用者が行います。"
        elif name in ("gh", "curl", "wget"):
            method = re.search(r"(?:-X|--method|--request)[ =]*['\"]?([A-Za-z]+)", part)
            write = method[1].upper() != "GET" if method else re.search(r"\s(?:-f|-F|-d|--(?:raw-)?field|--data\S*|--input|--json|--post\S*|-T|--upload-file)\b", part)
            if write and re.search(r"/pulls/[^/\s]+/(?:merge|ccr/auto_merge)\b|/merges\b|/git/refs|/contents/|/protection\b|/rulesets\b|graphql", part):
                return "PR のマージや、GitHub の上のブランチ、ファイル、保護の設定の変更は、利用者が行います。"
    return ""


def outside_tool(role, name, given):
    """コネクタなど、mcp__ の道具を断る理由。"""
    server, _, tool = name[len("mcp__"):].partition("__")
    if server == "claude-code-remote":
        if tool not in (LEADS if role["role"] == LEAD else SESSIONS):
            return "この道具は、bantty の%sには使えません。" % role["role"]
        if tool == "create_session":
            return new_session(given)
        return ""
    if server == "claude-artifacts":
        return "利用者のほかのページを並べたり、共有したり、消したりはできません。" if tool in PAGES else ""
    if same_name(server) in {same_name(c) for c in role["connectors"]}:
        return ""
    return "コネクタ「%s」は、この作業では使えません。使えるもの: %s。要るときは、利用者に聞いてください。" % (server, "、".join(role["connectors"]) or "なし")


def repo_of(url):
    m = re.search(r"([^/:\s]+/[^/\s]+?)(?:\.git)?/?$", url or "")
    return m[1].lower() if m else ""


def new_session(given):
    """まとめ役が会話を始めるとき。守りの付かない始め方を断る。"""
    m = ROLE.match(str(given.get("prompt")))
    if not m or m[1]:
        return "prompt は「【bantty 役】 作業役 <成果物名> dev」の形の行で始めてください（作業役か確認役、dev か look）。守りは、この行を見て付きます。"
    mine = repo_of(ask_git("remote", "get-url", "origin"))
    if not mine or repo_of(str(given.get("source_url"))) != mine:
        return "source_url は、このリポジトリにしてください。"
    for key in ("source_revision", "extra_allowed_tools", "append_system_prompt", "environment_id"):
        if given.get(key):
            return "%s は渡さないでください。守りの入っている、いつもの始め方にします。" % key
    return "permission_mode が使えないものです。" if given.get("permission_mode") == "bypassPermissions" else ""


def write_stop(at, role, path, cwd):
    """ファイルを書く道具を断る理由。"""
    real = os.path.realpath(os.path.join(cwd or ROOT, os.path.expanduser(path or ROOT)))
    top = os.path.realpath(ROOT)
    if not real.startswith(top + os.sep) and real != top:
        return ""
    inner = os.path.relpath(real, top)
    if re.match(r"(?:\.git|\.bantty/guard)(?:/|$)|\.claude/settings[^/]*\.json$", inner):
        return "守りの設定は変えられません: " + inner
    if role["role"] != WORKER or role["kind"] != "dev":
        return "%sは、ファイルを変えません。" % ("調べものの作業役" if role["role"] == WORKER else role["role"])
    if os.path.exists(os.path.join(at, "approved")) or inner.startswith("intent/"):
        return ""
    return "承認の前なので、intent/ の外のファイルはまだ書けません。利用者の承認を待ってください。別の方法（シェルなど）で書かないでください。"


def tool_stop(at, role, d):
    name, given = str(d.get("tool_name")), d.get("tool_input") or {}
    if name in WRITES:
        return write_stop(at, role, given.get("file_path") or given.get("notebook_path"), d.get("cwd"))
    if name == "Bash":
        return shell_stop(str(given.get("command")))
    if name.startswith("mcp__"):
        return outside_tool(role, name, given)
    if name == "Artifact" and "list" in str(given.get("action")) and not given.get("url"):
        return "利用者のほかのページは並べられません。"
    return ""


def main(what):
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        return
    d = json.load(sys.stdin)
    if what == "prompt":
        at, text = session_place(d), str(d.get("prompt"))
        if not os.path.exists(os.path.join(at, "role.json")) and take_role(at, text):
            print("bantty の守りが動いています。断られた操作は、別の方法で行わないでください。")
            return
        at, role = known_role(d)
        said = note_approval(at, role, text) if role else ""
        if said:
            print("bantty: " + said)
        return
    try:
        at, role = known_role(d)
        if not role:
            return
        hang_hooks(at)
        why = tool_stop(at, role, d)
    except Exception as e:  # 確かめられないときは、通さない
        why = "守りが確かめられないので、止めました: %s" % e
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "bantty: " + why}}))


if __name__ == "__main__":
    main(sys.argv[1])
