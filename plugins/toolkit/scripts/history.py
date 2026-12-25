"""Keeps a short digest of every session, so that finished work can be found and an interrupted one can go on.

The digest is <data directory>/history/<session>.md and is written again at the end of every turn. It holds what was
asked and which files, commands, agents and skills that took: no content of a file and no output of a tool. Secrets of
known forms are masked. A recap that Claude wrote to <session>.recap.md in the same folder stands on top of it, and
after a /clear the next conversation is told where that recap is.

Needs Python 3.9 and only the standard library.
"""

import collections
import contextlib
import json
import os
import re
import shlex
import subprocess
import time
from datetime import datetime

import common

WIDTH = 200  # characters of a prompt or command
DAYS = 90
RECENT = 24 * 3600  # seconds in which a recap counts as the work before a /clear
HIDDEN = "[hidden]"

# Secrets that git_guard does not look for, because a file may name them: the value behind a name such as `password`.
# `pass`, `pwd` and `auth` count only as a whole part of a name, so not in `compass` or `author`.
SECRET_NAME = re.compile(
    r"token|secret|passw(?:or)?d|passphrase|credential|has[łl]o|(?:api|access|private)[_-]?key"
    r"|(?<![a-z])(?:pass|pwd|auth)(?![a-z])|(?-i:(?<=[a-z])(?:Pass|Pwd|Auth)(?![a-z]))",
    re.IGNORECASE,
)
PASSWORD = re.compile(r"(?:passw(?:or)?d|passphrase|pass|pwd|has[łl]o)[_-]?\d*$", re.IGNORECASE)
TYPE = r"(?:optional\[)?(?:string|str|text|varchar|char|bytes|int|integer|bigint|number|bool|boolean|object|any)[][?!]*"
# Between name and value: `=`, `:`, `=>`, `:=`, `==` or `: str =`, after a quote, a bracket or marks of Markdown
JOINT = rf"\\*[\"'`*]{{0,3}}\]?[ \t]*(?:!?={{1,3}}>?|:=|:[ \t]*{TYPE}[ \t]*=|:)\*{{0,2}}[ \t]*"
NAMED = re.compile(rf"(?<![\w.-])([\w.-]+)({JOINT}|[ \t]+)", re.IGNORECASE)
VALUE = re.compile(r"""(?:\\+["'](?:(?!\\+["']).)*|"(?:\\.|[^"\\\n])*"?|'[^'\n]*'?|[^\s"'&;|,]+)""")
MORE_TEXT = re.compile(r"['’]\w|[ \t]+\w")
NUMBER = re.compile(r"\d[\d_.,]*k?")
NO_SECRET = re.compile(
    rf"(?:null|nil|none|true|false|undefined|empty|required|optional|{TYPE}|(?-i:\$\{{?[A-Z_][A-Z0-9_]*\}}?))[.,!?)]*",
    re.IGNORECASE,
)
# In these the first group stays
SENSITIVE = (
    re.compile(r"""(authorization["']?\s*[:=]\s*["']?(?:(?:basic|bearer|token)\s+)?)[^\s"']+""", re.IGNORECASE),
    re.compile(r"(\bbearer\s+)[\w.~+/=-]{12,}", re.IGNORECASE),
    re.compile(r"""(\bhttps?://)[^\s/?#"'<>]+(?=@)"""),  # a token can be the user as well as the password
    re.compile(r"(://[^\s:/@]*:)[^\s/]+(?=@)"),
    re.compile(r"""((?<!\S)(?:-u|--user)[ =]?["']?[^\s:"']+:)[^\s"']+"""),
    re.compile(rf"(\b(?:mysql|mariadb)\w*[ \t](?:[^|;\n]{{0,200}}?[ \t])?-p){VALUE.pattern}"),
    re.compile(r"(-----BEGIN [\w ]{0,40}PRIVATE KEY(?: BLOCK)?-----).*?(?:(?=-----END )|\Z)", re.DOTALL),
)

KINDS = ("user", "assistant", "attachment")
# Rows that Claude Code writes in the name of the user
NOT_TYPED = ("<local-command", "<system-reminder", "<task-notification", "<bash-", "[Request interrupted")
COMMAND = re.compile(r"<command-name>/?([^<]+)</command-name>(?:.*?<command-args>(.*?)</command-args>)?", re.DOTALL)

TOOLS = ("git", "gh", "glab")
FIELDS = {"-c", "-f", "-F", "--field", "--raw-field"}  # the next word is a name and a value
SET = re.compile(rf"(?:^|[\s;&|(])(\w+)=({VALUE.pattern})")
RANDOM = re.compile(r"(?=.*\d)(?=.*[A-Za-z])\S{12,}")  # what can be a secret also in a variable with a plain name
# Commands that only read, and small steps of which a session has hundreds
SMALL = {"status", "diff", "log", "show", "blame", "grep", "describe", "rev-parse", "rev-list", "merge-base", "reflog"}
SMALL |= {"ls-files", "ls-tree", "ls-remote", "cat-file", "for-each-ref", "symbolic-ref", "check-ignore"}
SMALL |= {"fetch", "add", "auth", "search"}
LISTING = {"branch", "remote", "tag", "worktree", "config", "stash"}  # small with nothing after them or one of these:
LISTS = {"-v", "-vv", "-a", "-r", "-l", "--list", "--all", "--show-current", "--get", "--get-all"}
LISTS |= {"list", "show", "get-url"}


def react(event):
    session, folder = common.session_of(event), common.data_folder("history")
    if common.is_off("history") or event.get("agent_id") or not session or not folder:
        return None
    name, file = event.get("hook_event_name"), os.path.join(folder, f"{session}.md")
    if name == "SessionStart":
        return point_at_recap(event, folder, session) if event.get("source") == "clear" else None
    if name == "Stop" and os.path.isfile(event.get("transcript_path") or ""):
        is_new = not os.path.exists(file)
        common.save(file, digest(event, session, common.read(folder, f"{session}.recap.md")))
        if is_new:
            given = os.environ.get("TOOLKIT_HISTORY_DAYS", "").strip()
            days = int(given) if re.fullmatch("[0-9]{1,5}", given) else DAYS
            if days:  # 0 keeps all of them
                common.remove_old(folder, ".md", days)
    elif name == "SessionEnd" and os.path.isfile(file):  # there is no time to read the transcript
        with open(file, "a", encoding="utf-8") as ended:
            ended.write(f"\nEnded: {time.strftime('%Y-%m-%d %H:%M')}\n")
    return None


# --- The recap of an earlier session ---


def place(event):
    """The repository of the session, or its directory when that is in none."""
    from git_guard import Repo

    project = common.project(event)
    try:
        project = Repo(project).root or project
    except (OSError, subprocess.SubprocessError):  # no git, or too slow
        pass
    return os.path.realpath(project)


def point_at_recap(event, folder, session):
    """Name the newest recap of this repository, unless a conversation without a recap ended after it."""
    if not os.path.isdir(folder):
        return None
    changed = {entry.name: entry.stat().st_mtime for entry in os.scandir(folder) if entry.name.endswith(".md")}
    recaps = {name[: -len(".recap.md")]: when for name, when in changed.items() if name.endswith(".recap.md")}
    digests = {name[: -len(".md")]: when for name, when in changed.items() if not name.endswith(".recap.md")}
    since = time.time() - RECENT
    if not any(when > since for when in recaps.values()):
        return None
    here = f"- Project: {place(event)}"
    active = {name: max(when, recaps.get(name, 0)) for name, when in digests.items() if name != session}
    for name in sorted(active, key=active.get, reverse=True):
        if active[name] < since:
            return None
        text = common.read(folder, f"{name}.md")
        if here not in text.partition("\n## ")[0].split("\n"):
            continue
        if recaps.get(name, 0) > since:
            written = time.strftime("%Y-%m-%d %H:%M", time.localtime(recaps[name]))
            return {
                "context": f"There is a recap of work in this repository, written {written}. If the user wants to "
                f"continue that work, read {os.path.join(folder, name)}.recap.md and go on from its open points."
            }
        if name not in recaps and text.rstrip().rpartition("\n")[2].startswith("Ended: "):
            return None  # one without this line can still be at work next to this one
    return None


# --- The transcript ---


def rows(path):
    """Yield the rows of the main conversation that can matter. Parsing all of a long transcript would take too long."""
    with open(path, "rb") as file:
        for line in file:
            typed = b'"type":"user"' in line and b'"toolUseResult":' not in line or b'"type":"queued_command"' in line
            if not typed and b'"type":"tool_use"' not in line and b'"is_error":true' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:  # the last line can be half written
                continue
            if isinstance(row, dict) and row.get("type") in KINDS and not row.get("isSidechain"):
                yield row


def parts(row):
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [part for part in content or () if isinstance(part, dict)]


def collect(path):
    """Return when the conversation started, its last branch, the prompts, the skills in them, and the tool calls."""
    started, branch, prompts, skills, calls, failed = None, "", [], [], [], {}
    for row in rows(path):
        started, branch = started or row.get("timestamp"), row.get("gitBranch") or branch
        found = parts(row)
        calls += [part for part in found if part.get("type") == "tool_use" and row["type"] == "assistant"]
        for part in found:
            if part.get("type") == "tool_result" and part.get("is_error"):
                failed[part.get("tool_use_id")] = "refused" if row.get("toolDenialKind") else "failed"
        prompt, skill = typed_by_user(row)
        prompts += [prompt] if prompt else []
        skills += [skill] if skill else []
    done = []
    for call in calls:
        result, name = failed.get(call.get("id")), call.get("name")
        if not result or result == "failed" and name == "Bash":  # a command that failed did run
            done.append((name, call["input"] if isinstance(call.get("input"), dict) else {}))
    return started, branch, prompts, skills, done


def typed_by_user(row):
    """Return the first line of a prompt and the skill it calls, both empty for what Claude Code wrote itself."""
    if row["type"] == "attachment":  # typed while Claude was working
        row = row.get("attachment") or {}
        text = row.get("prompt") if row.get("type") == "queued_command" and row.get("commandMode") == "prompt" else ""
        text = text if isinstance(text, str) else ""
    elif row["type"] == "user":
        text = " ".join(str(part.get("text") or "") for part in parts(row) if part.get("type") == "text")
    else:
        return "", ""
    text, origin = text.strip(), row.get("origin")
    if row.get("isMeta") or row.get("isCompactSummary") or row.get("rowSource") == "local":
        return "", ""
    if isinstance(origin, dict) and origin.get("kind") != "human" or text.startswith(NOT_TYPED):
        return "", ""
    called = COMMAND.search(text) if text.startswith("<command-") else None
    if called:
        return shorten(f"/{called[1]} {(called[2] or '').strip()}"), called[1]
    return shorten(text), ""


def shorten(text):
    """Return the first line without secrets. It is masked before it is cut, because half a token fits no pattern."""
    return cut(mask(text.strip().partition("\n")[0][: 20 * WIDTH]).strip())


def cut(line):
    return line if len(line) <= WIDTH else line[:WIDTH] + "..."


# --- Secrets ---


def mask(text):
    from git_guard import SECRET

    text = "".join(without_values(text))
    for pattern in SENSITIVE:
        text = pattern.sub(rf"\g<1>{HIDDEN}", text)
    return SECRET.sub(HIDDEN, text)


def without_values(text):
    """Yield the text in parts, with a mark for each value that belongs to a name such as `password`."""
    at = 0
    while True:
        found = NAMED.search(text, at)
        if not found:
            yield text[at:]
            return
        yield text[at : found.end()]
        at, (name, joint) = found.end(), found.groups()
        if not SECRET_NAME.search(name) or joint.isspace() and not name.startswith("-"):  # --token VALUE
            continue
        value = VALUE.match(text, at)
        if value and is_secret(name, value.group()) and not is_prose(name, joint, value):
            yield HIDDEN
            at = value.end()


def is_secret(name, value):
    bare = value.strip("\\\"'`")
    if not SECRET_NAME.search(name) or NO_SECRET.fullmatch(bare):
        return False
    return not NUMBER.fullmatch(bare) or bool(PASSWORD.search(name))  # max_tokens=4096


def is_prose(name, joint, value):
    """True for `Fix the token: it expires too early`: a short word behind a colon, for a password with more text."""
    if not re.fullmatch(r"[^=]*:[^=]*[ \t]", joint) or len(value.group()) >= 8:
        return False
    goes_on = MORE_TEXT.match(value.string, value.end())
    return value.group().strip(".!?()*").isalpha() and bool(goes_on or not PASSWORD.search(name))


# --- Commands ---


def git_commands(command):
    """Yield the git, gh and glab commands of a Bash call that are worth a line in the digest."""
    from shell import CannotParse, Words, commands

    if not re.search(r"\b(?:git|gh|glab)\b", command):
        return
    # The parser puts the value of a variable in its place, and there no name tells any more that it is a secret.
    values = {}
    for name, value in SET.findall(command):
        bare = value.strip("\"'")
        if len(bare) > 3 and (is_secret(name, value) or RANDOM.fullmatch(bare)):
            values[bare] = f"${name}"
    with contextlib.suppress(CannotParse):  # comes after everything that could be read
        for words in commands(command):
            if isinstance(words, Words) and words.program in TOOLS:
                line = shown(words, values)
                if line:
                    yield line


def shown(words, values):
    """Return the command in one line without secrets, or an empty string if it is not worth one."""
    from shell import GIT, after_options

    valued = GIT | {"R", "repo"}  # options in front of what the tool shall do
    tool, given, rest = words.program, words[1:], after_options(words[1:], valued)
    if is_small(tool, *rest):
        return ""
    kind = rest[0]
    if tool != "git" and kind in ("secret", "variable"):  # only the name: gh secret set NAME --body VALUE
        given = [kind, *after_options(rest[1:], valued)][:3]
        given = given[:2] if given[-1].startswith("-") else given
    line, hide, field = [tool], False, False
    for word in given:
        line.append(HIDDEN if hide else quote(first_line(word, values, field or word.startswith("-"))))
        hide = (word.startswith("-") or kind == "config") and "=" not in word and SECRET_NAME.search(word)
        field = word in FIELDS
    if words.stdin and kind in (("commit", "tag") if tool == "git" else ("pr", "mr")):
        line += ["<<<", quote(first_line(words.stdin, values))]
    return cut(" ".join(line))


def first_line(text, values, field=False):
    """Return the first line of a word without secrets. A `field` is all name and value: password=two words."""
    from shell import UNKNOWN

    for value, name in values.items():
        text = text.replace(value, name)
    line, _, more = text.strip().partition("\n")
    line = line[: 20 * WIDTH]
    name, equals, value = line.partition("=")
    # The API takes a variable of a project as `-f key=DB_PASSWORD -f value=...`
    if field and equals and (is_secret(name, value) or name.endswith("value")):
        return f"{name}={HIDDEN}"
    return mask(line).replace(UNKNOWN, "$(...)") + ("..." if more.strip() else "")


def quote(text):
    if re.fullmatch(r"[^\s'\"\\;&|<>]+", text):
        return text
    return f'"{text}"' if "'" in text and '"' not in text else shlex.quote(text)


def is_small(tool, *words):
    first, second = (*words, "", "")[:2]
    if tool != "git" and second in ("view", "list", "get", "status", "diff", "checks", "watch"):  # gh pr view
        return True
    if first in LISTING and (first, second) != ("tag", "-a"):  # `tag -a` writes one, `branch -a` lists them
        return second in LISTS or not second and first != "stash"
    return not first or first in SMALL or "--help" in words


# --- The digest ---


def digest(event, session, recap):
    started, branch, prompts, skills, calls = collect(event["transcript_path"])
    project, files, commands, agents = place(event), [], [], []
    for name, given in calls:
        path = given.get("file_path") or given.get("notebook_path")
        if name in ("Edit", "Write", "NotebookEdit") and path:
            path = os.path.realpath(str(path).encode("utf-8", "replace").decode())
            files.append(os.path.relpath(path, project) if path.startswith(project + os.sep) else path)
        elif name == "Bash":
            commands += git_commands(str(given.get("command") or ""))
        elif name in ("Agent", "Task"):
            agents.append(str(given.get("subagent_type") or "general-purpose"))
        elif name == "Workflow":
            agents.append(f"workflow {given.get('name') or 'without a name'}")
        elif name == "Skill":
            skills.append(str(given.get("skill") or ""))
    lines = [
        f"# Session {session}",
        "",
        f"- Project: {project}",
        f"- Branch: {branch or 'none'}",
        f"- Started: {moment(started)}",
        f"- Last activity: {time.strftime('%Y-%m-%d %H:%M')}",
        f"- To go on with it: `claude --resume {session}`",
    ]
    if recap.strip():
        below = re.sub(r"(?m)^(?=#{1,4} )", "##", mask(recap.strip()))  # its headings go under this one
        lines += ["", "## Recap", "", below]
    lines += section("Prompts", prompts)
    lines += section("Files changed, without those of agents", list(dict.fromkeys(files)))
    lines += section("git and gh commands, without reading, fetch and add", [f"`{command}`" for command in commands])
    lines += section("Agents", counted(agents))
    lines += section("Skills", counted(filter(None, skills)))
    return "\n".join(lines) + "\n"


def section(title, items):
    return ["", f"## {title}", "", *(f"- {item}" for item in items)] if items else []


def counted(names):
    return [f"{name} ({count})" if count > 1 else name for name, count in collections.Counter(names).items()]


def moment(timestamp):
    """Show a time of the transcript, which is in UTC, as local time."""
    try:
        return datetime.fromisoformat(str(timestamp).replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return "unknown"
