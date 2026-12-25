"""Consent and credits: no commit, push or pull request without the user's yes, and no text that credits an AI.

  AskUserQuestion, answered  keep what the user chose, with the branch and the commit it was about
  Bash, hook "confirm"       allow  the user chose the first option of a question that showed exactly this
                             ask    nobody has seen it yet, so the question of the hook shows it. Also when the check
                                    fails or git takes too long
                             deny   two of commit, push and pull request in one call, or a run that must not commit
  Bash, hook "attribution"   deny   a message, title, description or author that credits an AI
  AskUserQuestion, asked     deny   the same in a dialog about a commit, tag or pull request, so that nobody approves a
                                    text that is refused afterwards

The answers are in approvals/<session>.json of the data directory. reviews.py reads them too, with `answers_of` and
`yes`.

It reads what the command and its files say. An editor, a script, an alias and a pull request opened with `gh api` get
past the question, and so do the commits that merge, revert and cherry-pick make. A yes to a commit ends when one of its
files changes, which their times tell. What a command in the same call writes before the commit is not seen.

Needs Python 3.9 and only the standard library.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import time
from contextlib import suppress
from datetime import datetime

import common
import shell
from git_guard import Repo, listed
from shell import UNKNOWN, CannotParse, Options

PROGRAM = re.compile(r"\b(?:git|gh|glab)\b|\bGIT_(?:AUTHOR|COMMITTER)_")
IN_REPOSITORY = r"(?:\s+(?:-R|--repo)[\s=]*[^\s;&|]+)*\s+"  # gh and glab take it in front of every name
SEEMS = re.compile(
    r"\bgit\b(?:[^;&|\n]|\\\n)*\b(?:commit|push)\b"
    rf"|\bgh{IN_REPOSITORY}pr{IN_REPOSITORY}(?:create|new|edit|merge|ready|review\s[^;&|\n]*?(?:-a|--approve))\b"
    rf"|\bglab{IN_REPOSITORY}mr{IN_REPOSITORY}(?:create|new|for|update|merge|accept|approve)\b"
)


def directory_of(event):
    directory = event.get("cwd")
    return os.path.abspath(directory) if directory and isinstance(directory, str) else os.getcwd()


# --- What the user answered ---

KEPT = 60  # answers of one session
FORGOTTEN = 30  # days after which the answers of a session are deleted
# What every kept answer has, see `place` for the first five. Another version of this file may have written less.
FORM = {"time": (int, float), "first": bool}
FORM.update(dict.fromkeys(("root", "branch", "head", "shared", "cwd"), str))
FORM.update(dict.fromkeys(("header", "question", "label", "description"), str))
REFUSAL = re.compile(
    r"\W*(?:no|not|nie|don['’]t|do not|skip|pomiń|stop|wait|cancel|anuluj|edit|change|zmień|popraw|talk|leave|zostaw"
    r"|rozmawiajmy|porozmawiajmy|later|później|abort|przerwij|reject|decline|odrzuć|wstrzymaj)\b",
    re.IGNORECASE,
)
# The first option is the recommended one, and that is not always to go on: "Fix the test first", "Keep it local",
# "Stage only, no commit", "Commit after the review". The subject of a commit, "fix: a bug", is none of these.
GOES_ON = (
    r"\W*(?:yes|ok|okay|sure|good|fine|looks|lgtm|agreed|approved?|accept|take|commit|amend|push|create|open|update"
    r"|merge|mark|delete|submit|ship|send|publish|do|go|proceed|continue|use|tak|dobrze|zgoda|akceptuj|zaakceptuj"
    r"|przyjmij|zatwierdź|commituj|zacommituj|wypchnij|utwórz|otwórz|zaktualizuj|scal|zrób)\b"
)
INSTEAD = re.compile(
    r"(?!\W*[\w-]+(?:\([^)]*\))?!?: )(?:"
    r"\W*(?:fix|repair|correct(?=\s\w)|keep|hold|first|nothing|none|run|review|test|check|show|split|stage|reword"
    r"|rewrite|shorten|discard|undo|revert|postpone|defer|napraw|najpierw|zachowaj|nic|uruchom|sprawdź|pokaż|podziel"
    r"|cofnij|odłóż|(?:only|tylko)(?!\s+(?:commit|push|create)))\b"
    rf"|(?!{GOES_ON}).*?\b(?:no|not|without|nothing|first|until|before|nie|bez|najpierw)\b"
    rf"|{GOES_ON}(?:\s+(?:it|this|them|that|commit|push))?[\s,]+(?:only\s+)?"
    r"(?:later|nothing|after|once|until|when|później|potem|nic|dopiero|po)\b"
    r"|.*?\b(?:but|ale)\b)",
    re.IGNORECASE | re.DOTALL,
)

# A typed text is a yes when it has nothing but these words. Any other word can be a wish: "yes, but shorter".
YES = frozenset(
    "y yes yeah yep ok okay sure good great fine perfect lgtm go do commit push create merge tak jasne zgoda dobrze"
    " commituj zacommituj wypchnij utwórz scal zrób".split()
)
WITH_YES = frozenset("ahead and for i it looks me now on open please proszę thanks that this to".split())
WITH_DRAFT = frozenset(
    "yes ok create open make it this the a as pull merge request pr mr instead recommended tak utwórz jako".split()
)


def says(text, needed, others):
    """Whether a text has one of the needed words, and besides them only the others."""
    words = set(WORD.findall(text.lower()))
    return "?" not in text and words <= needed | others and not words.isdisjoint(needed)


def react(event):
    """Keep the answers of a dialog. Other modules need them too, so switching off "confirm" does not stop this."""
    session, folder = common.session_of(event), common.data_folder("approvals")
    if common.is_off("all") or not session or not folder:
        return None
    call, response = event.get("tool_input"), event.get("tool_response")
    questions = call.get("questions") if isinstance(call, dict) else None
    if not isinstance(questions, list) or not isinstance(response, dict):
        return None
    here, now = place_of_answer(Repo(directory_of(event))), time.time()
    with common.locked(folder):
        path = os.path.join(folder, f"{session}.json")
        if not os.path.exists(path):
            common.remove_old(folder, ".json", FORGOTTEN)
        answers = kept(path)
        for question in questions:
            if not isinstance(question, dict) or not isinstance(question.get("question"), str):
                continue
            options = [option for option in question.get("options") or [] if isinstance(option, dict)]
            options = [option for option in options if isinstance(option.get("label"), str)]
            # Whoever asks the same again has no yes any more, whatever comes back this time. Without a choice the
            # label stays empty: that is no answer to anything, but it takes back a yes about the same thing.
            answers = [old for old in answers if old["question"] != question["question"]]
            picked = choice(question, response, options)
            files = {}
            if picked and begins(question.get("header") or "", Commit.headers):
                for old in answers:
                    old.pop("files", None)  # only the last one can still be about the next commit
                files = {"files": changed_files(here["root"])}
            answers.append(
                {
                    "time": now,
                    **here,
                    "header": question.get("header") or "",
                    "question": question["question"],
                    "label": ", ".join(option["label"] for option in picked),
                    "description": "\n".join(option.get("description") or "" for option in picked),
                    "first": bool(picked) and picked == options[:1],
                    **files,
                }
            )
        common.save(path, answers[-KEPT:])
    return None


def kept(path):
    """Return the answers in a file, without entries that this version cannot read."""
    return [
        answer
        for answer in common.load(path, [])
        if isinstance(answer, dict) and all(isinstance(answer.get(key), kind) for key, kind in FORM.items())
    ]


def choice(question, response, options):
    """Return the options that the user chose: none for a dialog that closed by itself, and none for typed text.

    A typed "yes" is the first option, because that is the one the question recommends.
    """
    answers = response.get("answers")
    answer = answers.get(question["question"]) if isinstance(answers, dict) else None
    if response.get("afkTimeoutMs") is not None or not isinstance(answer, str):
        return []
    if not question.get("multiSelect"):
        found = [option for option in options if option["label"] == answer][:1]
        return found or (options[:1] if says(answer, YES, WITH_YES) else [])
    picked = []
    while answer:
        fitting = [option for option in options if f"{answer}, ".startswith(f"{option['label']}, ")]
        if not fitting:
            return []
        picked.append(max(fitting, key=lambda option: len(option["label"])))
        answer = answer[len(picked[-1]["label"]) + 2 :]
    return picked


def place(repo):
    """What an answer is about: it says nothing about another branch or a later commit.

    `shared` is the directory that all worktrees of the repository have in common, `folder` the one of this worktree.
    """
    asked = ("--absolute-git-dir", "--git-common-dir", "--show-toplevel", "HEAD", "--symbolic-full-name", "HEAD")
    found = (repo.git("rev-parse", *asked) or "").splitlines()
    if len(found) == 5:
        folder, shared, root, head, branch = found
        repo.known_root = root
    else:  # a bare repository, or one without a commit
        folder, shared = repo.line("rev-parse", "--absolute-git-dir"), repo.line("rev-parse", "--git-common-dir")
        root = repo.root or folder
        head = repo.line("rev-parse", "--verify", "--quiet", "HEAD")
        branch = repo.line("symbolic-ref", "--quiet", "HEAD")
    if not root:
        return dict.fromkeys(("root", "branch", "head", "shared", "folder"), "")
    shared = os.path.realpath(os.path.join(repo.directory, shared))
    branch = branch[len("refs/heads/") :]  # empty for the `HEAD` of a detached one
    return {"root": os.path.realpath(root), "branch": branch, "head": head, "shared": shared, "folder": folder}


def place_of_answer(repo):
    """Like `place`, and the directory. If git does not answer, the choice counts for reviews.py and for no command."""
    try:
        found = place(repo)
    except (OSError, subprocess.SubprocessError):
        return {"root": "unknown", **dict.fromkeys(("branch", "head", "shared", "cwd"), "")}
    del found["folder"]
    return {**found, "cwd": os.path.realpath(repo.directory)}


def changed_files(root):
    """Return the changed files with a stamp of their content, or None if git does not tell."""
    import reviews

    found = reviews.look(root) if os.path.isdir(root) else None
    return found and found["files"]


def complete(event, answer, **more):
    """Write down with a kept answer what became of it."""
    folder = common.data_folder("approvals")
    path = os.path.join(folder, f"{common.session_of(event)}.json")
    with common.locked(folder):
        answers = kept(path)
        for old in answers:
            if (old["time"], old["question"]) == (answer["time"], answer["question"]):
                old.update(more)
        common.save(path, answers)


def answers_of(event_or_session):
    """Return all answers of a session, the oldest first. Those without a choice have an empty label."""
    named = isinstance(event_or_session, str)
    session = common.session_of({"session_id": event_or_session} if named else event_or_session)
    folder = common.data_folder("approvals")
    return kept(os.path.join(folder, f"{session}.json")) if folder and session else []


def shown(answer):
    """Return everything the user could read in the dialog about what they chose."""
    return squeezed(f"{answer['question']}\n{answer['label']}\n{answer['description']}")


def squeezed(text):
    return " ".join(text.split())


def stands(needle, text):
    """Whether these words stand in the text. Line breaks do not matter, because a dialog wraps what it shows."""
    needle = squeezed(needle)
    return bool(needle and needle in text and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", text))


def begins(header, words):
    return bool(re.match(rf"[\W\d]*(?:{'|'.join(map(re.escape, words))})s?\b", header, re.IGNORECASE))


def agrees(answer):
    """Whether the user chose the first option, and it means to go on and not to do something else first."""
    return answer["first"] and not REFUSAL.match(answer["label"]) and not INSTEAD.match(answer["label"])


def yes(event_or_session, headers, needles, since=0, label=None):
    """Whether the user chose the first option of a question of this session, and it was no refusal.

    Its header begins with one of `headers`, and all `needles` stand in the question or in the option. The answer has to
    be later than `since`, and the pattern `label` has to fit the option.
    """
    headers = (headers,) if isinstance(headers, str) else headers
    return any(
        answer["time"] > since and agrees(answer) and begins(answer["header"], headers) and holds(answer, needles)
        for answer in answers_of(event_or_session)
        if label is None or label.match(answer["label"])
    )


def chosen(event_or_session, needles):
    """Whether the user chose any option in this session whose text, with its question, contains all `needles`."""
    return any(answer["label"] and holds(answer, needles) for answer in answers_of(event_or_session))


def holds(answer, needles):
    return all(stands(needle, shown(answer)) for needle in needles)


# --- What a command is going to publish ---

LARGEST = 1_000_000  # bytes of a message file
# Commands that do not change the text of a file they name
READERS = set(
    "cat head tail less wc ls stat file test [ grep rg diff cmp shasum echo printf git gh glab cd mkdir export open"
    " chmod chown chgrp touch".split()
)


class Unreadable(Exception):
    """Why a text cannot be read, as the end of a sentence, and the part of it that could be."""

    def __init__(self, problem, text=""):
        super().__init__(problem)
        self.text = text


class Text:
    """A message, title or description. `file` is where it stands, if that file is on the disk already."""

    def __init__(self, text="", file=None, problem=""):
        self.text, self.file, self.problem = text.strip(), file, problem

    @classmethod
    def read(cls, reader, *args):
        try:
            found = reader(*args)
        except Unreadable as problem:
            return cls(problem.text, problem=str(problem))
        return found if isinstance(found, cls) else cls(found)

    def __str__(self):
        return self.text

    def seen(self, answer):
        """Whether the user saw this text: in the dialog, or printed in the conversation before they answered.

        That Claude wrote it to a file is not enough, because nobody looks there. Only if the conversation cannot be
        read does a file count that has not changed since. A text that was refused only for its credit is still the one
        they saw once the credit is gone.
        """
        if self.problem:
            return False
        if stands(self.text, shown(answer)):
            return True
        said = conversation.said(answer["time"])
        if self.file and changed(self.file) <= answer["time"] if said is None else stands(self.text, said):
            return True
        return self.without_credits() in answer.get("corrected", ())

    def without_credits(self):
        """Return a mark of what the text says apart from its credits. Empty lines do not matter."""
        rest = "\n".join(line for line in self.text.split("\n") if not credits(line))
        return hashlib.sha256(squeezed(rest).encode("utf-8", "replace")).hexdigest()

    def cut(self, limit):
        if len(self.text) <= limit:
            return self.text
        where = f", the whole text is in {self.file}" if self.file else ""
        return f"{self.text[:limit]}\n[{len(self.text) - limit} more characters{where}]"


class Conversation:
    """What Claude has printed. The transcript is behind by one message, but the user answered before that one."""

    READ = 4_000_000  # bytes at the end of the transcript

    def __init__(self, path):
        self.path = path
        self.texts = None

    def said(self, moment):
        """Return everything that was printed before this moment, or None if the transcript does not tell."""
        if self.texts is None:
            self.texts = self.read() if isinstance(self.path, str) and os.path.isfile(self.path) else []
        return squeezed("\n".join(text for when, text in self.texts if when <= moment)) if self.texts else None

    def read(self):
        """Return the time and the text of every message of Claude. One that only calls a tool has an empty text."""
        found = []
        with open(self.path, "rb") as file:
            file.seek(max(0, os.path.getsize(self.path) - self.READ))
            for line in file:
                if b'"assistant"' not in line:
                    continue
                with suppress(ValueError, KeyError, TypeError, AttributeError):  # the first line may be cut in two
                    row = json.loads(line)
                    if row["type"] == "assistant" and not row.get("isSidechain"):
                        when = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
                        texts = [block["text"] for block in row["message"]["content"] if block["type"] == "text"]
                        found.append((when, "\n".join(texts)))
        return found


conversation = Conversation(None)


def changed(path):
    """When the file last changed. A file that was moved here keeps its old time of change, but not the other one."""
    info = os.stat(path)
    return max(info.st_mtime, info.st_ctime)


def from_disk(path):
    if not os.path.isfile(path):
        raise Unreadable(f"there is no file {path} yet")
    if os.path.getsize(path) > LARGEST:
        raise Unreadable(f"the file {path} is too large")
    with open(path, encoding="utf-8", errors="replace") as file:
        return file.read()


def from_file(path, words, earlier, directory=None):
    """Return the text of the file with this name on the command line. `-` is the standard input."""
    if path in shell.STDIN:
        return from_input(words)
    if path == UNKNOWN and len(words.inner) == 1:
        return printed(words.inner[0])  # -F <(cat <<EOF ...)
    full = shell.resolve(path, directory or words.directory)
    if full is None:
        raise Unreadable(f"the name of its file, {path}, is not known")
    fresh = written(full, path, earlier)
    if fresh is not None:
        return fresh
    if words.guessed and not os.path.isabs(shell.resolve(path, "") or ""):
        raise Unreadable(f"the command does not name the directory of its file {path}")
    return Text(from_disk(full), full)


def written(full, path, earlier):
    """Return what earlier commands of the same call write to this file, or None if they leave it alone."""
    text = None
    for words in earlier:
        named = any(shell.resolve(word, words.directory) == full for word in words[1:])
        copies = named and words.program == "tee"
        if copies or any(shell.resolve(target, words.directory) == full for target in words.targets):
            try:
                text = (text or "") + (from_input(words) if copies else printed(words))
            except Unreadable:
                raise Unreadable(f"the same command writes the file {path}") from None
        elif words.program not in READERS and (named or path in (words.stdin or "")):
            raise Unreadable(f"the same command changes the file {path}")
    return text


def from_input(words):
    """Return what a command reads from its standard input."""
    if words.stdin is not None:
        return words.stdin
    if words.source:
        full = shell.resolve(words.source, words.directory)
        return from_disk(full) if full else unknown()
    return printed(words.pipe[-1]) if words.pipe else unknown()


def printed(words, earlier=()):
    """Return what a command prints, if its words or the file it names say so."""
    text = shell.output(words)
    if text is None and prints_file(words):
        return f"{from_file(words[-1], words, earlier)}\n"
    return unknown() if text is None else text


def prints_file(words):
    """Whether this is `cat file` or `cat -- file`."""
    one_file = len(words) > 1 and words[1:-1] in ([], ["--"])
    return words.program == "cat" and one_file and shell.output(words) is None


def unknown():
    raise Unreadable("the command does not show what it will be")


def argument(value, words, earlier=()):
    """Return the value of an option. One `$(cat file)` in it is read, and alone it is as good as the file itself."""
    if shell.NAME.fullmatch(value.strip()):
        raise Unreadable(f"it stands in the variable {value.strip()}", value)
    if UNKNOWN not in value:
        return value
    if value.count(UNKNOWN) == 1 and len(words.inner) == 1:
        inner = words.inner[0]
        if value == UNKNOWN and prints_file(inner):
            return from_file(inner[-1], inner, earlier)
        return value.replace(UNKNOWN, printed(inner, earlier).rstrip("\n"))
    raise Unreadable("a part of it comes from another command", value)


def message(options, words, repo, earlier, amend=False):
    """Return the message that git gets from its options, with the rules of `git commit`."""
    given, file = options.every("m", "message"), options.value("F", "file")
    old = options.value("C", "c", "reuse-message", "reedit-message") or ("HEAD" if amend else None)
    kind = next((name for name in ("fixup", "squash") if options.value(name)), None)
    trailers = [str(argument(trailer, words, earlier)) for trailer in options.every("trailer")]
    trailers = [re.sub(r"^([\w-]+)\s*=\s*", r"\1: ", trailer) for trailer in trailers]  # git accepts both
    if file is not None:
        text = from_file(file, words, earlier, repo.directory)
    elif kind:
        commit = options.value(kind).rpartition(":")[2]
        subject = of_commit(repo, commit, words).partition("\n")[0]
        text = "\n\n".join([f"{kind}! {subject}", *(str(argument(part, words, earlier)) for part in given)])
    elif len(given) == 1:
        text = argument(given[0], words, earlier)
    elif given:
        text = "\n\n".join(str(argument(part, words, earlier)) for part in given)
    elif old:
        text = of_commit(repo, old, words)
    else:
        text = prepared(repo)
    if trailers:
        text = "\n\n".join([str(text).rstrip(), "\n".join(trailers)])
    return text


def of_commit(repo, name, words):
    found = None if words.guessed or name.startswith("-") else repo.git("log", "-1", "--format=%B", name, "--")
    if found is None:
        raise Unreadable(f"it is the message of {name}, which was not found")
    return found


def prepared(repo):
    """Return the message that git keeps for a merge which is waiting for its commit."""
    path = repo.line("rev-parse", "--git-path", "MERGE_MSG")
    path = os.path.join(repo.directory, path) if path else ""
    if not os.path.isfile(path):
        raise Unreadable("it would be written in an editor")
    return "\n".join(line for line in from_disk(path).split("\n") if not line.startswith("#"))


# --- Credits ---

NAMES = r"(?<![^\W_])(?:claude|anthropic|copilot|chatgpt|openai|gemini|cursor)(?:code|agent|bot)?(?![^\W\d_])"
AI = re.compile(NAMES, re.IGNORECASE)
# The addresses that the tools use themselves. People work at these companies too.
TOOL_ADDRESS = re.compile(
    r"(?<![\w.-])(?:no-?reply|claude(?:-?code)?|codex|chatgpt|cursor(?:agent)?|agent|bot)"
    r"@(?:[\w-]+\.)*(?:anthropic|openai|cursor)\.(?:com|ai|sh)\b"
    r"|(?<![\w.-])(?:claude|copilot|copilot-swe-agent|cursoragent|chatgpt|gemini-code-assist)(?:\[bot\])?"
    r"@users\.noreply\.github\.com\b",
    re.IGNORECASE,
)
ROBOT = "\U0001f916"
HINT = re.compile(rf"{NAMES}|{ROBOT}", re.IGNORECASE)
WORD = re.compile(r"[^\W_]+")
LINK = re.compile(r"https?://\S+", re.IGNORECASE)
SESSION = re.compile(r"\bclaude-session:\s*(?:https?://|(?=\S*\d)\S{5,}\s*$)", re.IGNORECASE)
SESSION_LINK = re.compile(r"https?://claude\.ai/(?:code/session|chat/|share/)\S*", re.IGNORECASE)
# `Co-Authored-By: name`. Other lines have this form too, such as `Blocked-by: copilot-service#12`.
TRAILER = re.compile(r"[\s>#-]*((?:[a-z]+-)+by|author)\s*:(.*)", re.IGNORECASE)
ROLE = re.compile(
    r"\b(?:author|(?:authored|assisted|written|generated|created|developed|signed-off|reviewed|tested|suggested"
    r"|helped)-by)$",
    re.IGNORECASE,
)
# The same behind other text, but not where a sentence quotes it
WITH_ADDRESS = re.compile(r"(?<![\"'`“‘«])\bco-?authored-by\s*:([^<]{0,80}<[^>@]*@[^>]*>)[\s.)}]*$", re.IGNORECASE)
CREDIT = re.compile(
    r"\b(?:co-?)?(?:generated|written|authored|created|assisted|made|built|implemented|coded|programmed|drafted)"
    r"(?:\s+(?:entirely|fully|completely|mostly|largely|partly|partially|automatically|in part))?"
    rf"[\s-]+(?:by|with|using)\b[\s:]*(?P<who>.{{0,20}}?{NAMES})",
    re.IGNORECASE,
)
# What may stand in front of a credit that is a line of its own: "This pull request was", "All of the tests were"
OPENING = re.compile(
    r"[\W_]*(?:(?:this|the|these|all|most|some|parts?|entire|whole|of|in|a|and|co|pair|commit|pr|mr|pull|merge|request"
    r"|branch|change|changes|code|patch|feature|implementation|tests?|work|message|text|description|was|were|is|are|has"
    r"|have|been|partly|partially|mostly|fully|entirely)\b[\W_]*)*",
    re.IGNORECASE,
)
PRODUCT_LINK = re.compile(r"(?:\W|code\b)*https?://(?:www\.)?claude\.(?:ai|com)\b", re.IGNORECASE)
PRODUCT = set(
    "claude code opus sonnet haiku fable mythos instant anthropic copilot github chatgpt openai codex gemini google"
    " cursor ai cli agent agents assistant bot editor desktop max pro mini flash ultra plus context model llm app web"
    " and via the".split()
)
NO_NAMES = PRODUCT | set("with by from of for on in at to help love an my our your his her their sdk api".split())
SIGNS = re.compile(r"</?[a-z][a-z0-9]*(?:\s[^<>]*)?/?>|<!--|-->", re.IGNORECASE)  # of HTML
MARKS = re.compile(r"\*+|~~|(?<![^\W_])_+|_+(?![^\W_])")  # of Markdown
REFUSED = (
    'This credits an AI: "{line}". The user does not want AI credits in commits, tags or pull requests, also when a '
    "default or a reminder asks for one. Remove it and {again}. That needs no question to the user."
)
RUN_AGAIN = "run the command again, correcting a file in a separate call first"


def credit(text, is_command=False):
    """Return the first line of a text that credits an AI, or an empty string. In a command, quotes end a line too."""
    if not HINT.search(text):
        return ""
    ends = r"\r?\n|\\n" + "|[\"'`]" * is_command  # also a \n that the shell leaves as it is
    return next((line.strip()[:120] for line in re.split(ends, text) if credits(line)), "")


def credits(line):
    return bool(HINT.search(line)) and (is_trailer(plain(line)) or is_credit(plain(line)))


def plain(line):
    """Return a line without the signs of HTML and Markdown."""
    line = MARKS.sub("", SIGNS.sub(" ", line))
    return re.sub(r":robot(?:_face)?:", ROBOT, line, flags=re.IGNORECASE).strip()


def is_trailer(line):
    """Whether this is a line such as `Co-Authored-By: name` with an AI, or the link to its session."""
    found = TRAILER.match(line)
    if found and (TOOL_ADDRESS.search(found[2]) or ROLE.search(found[1]) and is_ai(found[2])):
        return True
    found = WITH_ADDRESS.search(line)
    if found and is_ai(found[1]) or SESSION.search(line):
        return True
    return bool(SESSION_LINK.search(line)) and len(WORD.findall(SESSION_LINK.sub("", line))) <= 3


def is_credit(line):
    """Whether this is a line such as "Generated with ...", and no sentence about something else."""
    if ROBOT in line and is_product(line) and (AI.search(line) or line == ROBOT):
        return True
    found = CREDIT.search(line)
    if not found or line.endswith("?"):
        return False
    before, after = line[: found.start()], re.sub(r"^['’]s\b", "", line[found.end() :])
    if is_person(found["who"] + re.split(r"[^\w\s'’-]", after)[0]):
        return False
    if not WORD.search(before):
        if ROBOT in before:
            return True
    elif re.search(r"[\"'`“‘«]\W*$", before):
        return False  # a sentence quotes it
    if PRODUCT_LINK.match(after):
        return True
    if OPENING.match(line).end() < found.start():
        return False
    return bool(LINK.search(line)) or is_product(re.sub(r"<[^>]*@[^>]*>|\bon\s+\d[\d./-]*", "", after))


def is_product(text):
    """Whether there is nothing but the name and version of a tool."""
    return all(word.lower() in PRODUCT or re.match(r"v?\d", word, re.IGNORECASE) for word in WORD.findall(text))


def is_ai(who):
    """Whether this `name <address>` is a tool."""
    name = re.sub(r"\S+@\S+", "", who.partition("<")[0][:200])
    return bool(TOOL_ADDRESS.search(who) or AI.search(name) and not is_person(name))


def is_person(name):
    """Whether someone is called Claude: Claude Dupont, Marie-Claude Tremblay, or Dupont, Claude."""
    words = [word.lower() for word in WORD.findall(name)]
    others = {word for word in words if word != "claude"}
    if "claude" not in words or others & NO_NAMES or re.search(r"\d", name):
        return False
    return any(len(word) > 1 for word in others)


AUTHOR = re.compile(r"(?:GIT_(?:AUTHOR|COMMITTER)_|(?:author|committer|user)\.)(NAME|EMAIL)", re.IGNORECASE)


def identity(assignments):
    """Return the first of these `key=value` that names an AI as the author of a commit."""
    for assignment in assignments:
        key, _, value = assignment.partition("=")
        field = AUTHOR.fullmatch(key)
        if field and (TOOL_ADDRESS.search(value) or field[1].lower() == "name" and is_ai(value)):
            return assignment
    return ""


# --- One command that publishes something ---

SOMEWHERE = "in a directory that the command does not name"


class Step:
    """A command whose texts are searched for credits. With a `kind` it also needs a yes of the user."""

    kind, headers = None, ()

    def __init__(self, words, repo, names=(), texts=()):
        self.words, self.repo, self.texts = words, repo, list(texts)
        self.names = list(names)  # key=value of what sets the author
        self.earlier = []  # the commands before it in the same call
        self.moved = False  # one of them changes the branch or its commits
        self.plain = True  # no option that runs another program or replaces a setting
        self.also = None  # (kind, option) when an option makes it one more of commit, push and pull request
        self.session = self.found = None

    @property
    def place(self):
        if self.found is None:
            self.found = place(self.repo)
        return self.found

    def credit(self):
        return identity(self.names) or next(filter(None, (credit(text.text) for text in self.texts)), "")

    def approval(self, answers):
        """Return the last answer about this very thing if it was a yes to exactly what the command does, or None."""
        if self.moved or self.words.guessed or not self.place["root"] and self.kind != "pull request":
            return None
        last = next((answer for answer in reversed(answers) if self.concerns(answer)), None)
        return last if last and (agrees(last) or self.offered(last)) and self.covered(last) else None

    def offered(self, answer):
        """Whether the first option is the text itself. "Fix the counter" is then no request to fix something first."""
        text = squeezed(self.name())
        return answer["first"] and bool(text) and squeezed(answer["label"]).lstrip("`'\"“„").startswith(text)

    def name(self):
        """The subject or title that the command publishes."""
        return ""

    def concerns(self, answer):
        if not begins(answer["header"], self.headers):
            return False
        same = all(answer[key] == self.place[key] for key in self.same)
        return (same or self.is_near(answer)) and self.named(shown(answer))

    def is_near(self, answer):
        """Whether the dialog was shown in a directory above this repository or in another worktree of it.

        git notes every commit and every change of the branch in the log of HEAD, so nothing has moved since the answer
        if that log is older. `judge_command` binds the answer to the first repository that uses it.
        """
        here, log = self.place, os.path.join(self.place["folder"], "logs", "HEAD")
        if not answer["cwd"] or not here["root"] or not os.path.isfile(log):
            return False
        near = here["shared"] == answer["shared"] or common.within(here["root"], answer["cwd"])
        return near and os.path.getmtime(log) <= answer["time"]

    def reason(self):
        text = self.question()
        if self.moved:
            text += "\n\nAn earlier part of the same command changes the branch or its commits first."
        return text


class Commit(Step):
    kind, headers, same = "commit", ("commit",), ("root", "branch", "head")

    def __init__(self, words, repo, names, text, options):
        super().__init__(words, repo, names, [text])
        self.text, self.options, self.amend = text, options, options.has("amend")
        self.later = []  # its files that changed after the yes

    def name(self):
        return self.text.text.partition("\n")[0]

    def named(self, seen):
        return stands(self.name(), seen) and (not self.amend or bool(re.search(r"amend", seen, re.IGNORECASE)))

    def covered(self, answer):
        if self.text.problem or "\n" in self.text.text and not self.text.seen(answer):
            return False
        self.later = [name for name in self.files() if self.is_later(name, answer)]
        return not self.later

    def files(self):
        """Return the files that go into this commit, by their paths in the repository."""
        takes = taken(self.repo, self.options, ("a", "all"))
        only = takes[0][1] if takes and not self.options.has("i", "include") else []
        for words in self.earlier:
            takes += added(words, self.earlier)
        names, new = ("diff", "--name-only", "--no-renames", "-z"), ("ls-files", "-z", "--full-name", "--others")
        found = self.repo.items(*names, "--cached", "--", *only)
        for repo, paths, takes_new in takes:
            found += repo.items(*names, "--", *paths)
            found += repo.items(*new, "--exclude-standard", "--", *(paths or [":/"])) if takes_new else []
        return sorted(set(found))

    def is_later(self, name, answer):
        """Whether a file is not as it was when the user answered. Without a record of it its time has to tell."""
        import reviews

        path, key = os.path.join(self.place["root"], name), os.fsencode(name).decode("latin-1")
        if isinstance(answer.get("files"), dict) and not reviews.is_left_out(key):
            return answer["files"].get(key) != reviews.stamp(os.fsencode(path))
        return os.path.isfile(path) and changed(path) > answer["time"]

    def question(self):
        where = f"on {self.place['branch'] or 'a detached HEAD'}" if self.place["root"] else "in a new repository"
        where = SOMEWHERE if self.words.guessed else where
        what = "Amend the last commit" if self.amend else "Commit"
        text = self.text.cut(4000)
        end = f"\n\nChanged since your yes: {listed(self.later)}" if self.later else ""
        end += self.review()
        if self.text.problem:
            text = f"The message could not be read: {self.text.problem}." + (f"\n\n{text}" if text else "")
            return f"{what} {where}? {text}{end}"
        return f"{what} {where} with this message?\n\n{text or '(empty)'}{end}"

    def review(self):
        if common.is_off("review") or self.words.guessed or not self.place["root"]:
            return ""
        try:
            import reviews

            verdict = reviews.work_verdict(self.session, self.place["root"]) if self.session else None
            common.time_left(1)  # otherwise git may not have answered, and nobody knows
        except Exception:  # the question matters more than this line
            return ""
        state = {"approve": "approved for this state", "revise": "asked for changes in this state"}
        return f"\n\nIndependent review: {state.get(verdict, 'none for this state')}"


def taken(repo, options, everything, new=False):
    """Return [(repository, paths, whether new files too)] for a command that takes files from the working tree.

    `everything` are its options for all files. Without a path it is all of them, also when the text does not show one.
    """
    paths = options.args + (options.paths or [])
    if not paths and not options.has(*everything):
        return []
    return [(repo, [] if any("$" in path for path in paths) else paths, new)]


def added(words, earlier):
    """Return the same for a `git add`, and nothing for any other command."""
    if words.program != "git":
        return []
    name, args, repo, _, _ = read_git(words, earlier)
    options = Options(args, names=("all", "update"), values=("chmod", "pathspec-from-file"))
    known = name in ("add", "stage")
    return taken(repo, options, ("A", "all", "u", "update"), not options.has("u", "update")) if known else []


class Push(Step):
    kind, headers, same = "push", ("push",), ("root", "head")
    LISTED = 10
    COUNTED = 1000
    DELETES = r"\bdelet|\bremov|\busu|\bprun"
    TAGS = r"(?<![\w./-])(?:tag(?:s|i|ami|ów)|every tag)(?![\w/-])"
    FORCE = r"(?<![\w./-])(?:(?:--)?force(?:d|-?push\w*|-with-lease)?|lease|overw\w+|nadpis\w*)(?![\w/-])"
    MORE = {  # what goes along with the branch: the words that a question needs for it, and what the hook says
        "force-with-lease": (
            FORCE,
            "It overwrites what is on the remote, unless someone has pushed there since the last fetch.",
        ),
        "tags": (TAGS, "It also pushes every tag."),
        "follow-tags": (TAGS, "It also pushes the tags of these commits."),
        "prune": (DELETES, "It also deletes branches there that do not exist here."),
    }

    def __init__(self, words, repo, options):
        super().__init__(words, repo)
        self.plain = not options.has("receive-pack", "exec")
        self.deletes = options.has("d", "delete")
        refs = options.args + (options.paths or [])
        self.remote = options.value("repo") or (refs.pop(0) if refs else "")
        self.targets, self.source, self.all = [], "HEAD", ""
        self.more = [self.MORE[name] for name in self.MORE if options.has(name) and (refs or name != "tags")]
        for option in options.every("o", "push-option"):
            name, _, value = option.partition("=")
            if name.startswith("merge_request."):  # GitLab opens or changes one with the push
                self.also = self.also or ("pull request", f"`-o {name}`")
            if name.rpartition(".")[2] in ("title", "description"):
                self.texts.append(Text.read(argument, value, words))
        for before, ref in zip([None, *refs], refs):
            if ref == "tag" or before == "tag":
                self.targets += [ref] if before == "tag" else []
                continue
            source, colon, target = shell.refspec(ref)
            self.deletes |= bool(colon and target and not source)
            self.source = source or "HEAD"
            self.targets.append(re.sub(r"^refs/(?:heads|tags)/", "", target if colon else source))
        if options.has("all", "branches", "mirror") or ":" in refs:
            self.all = "every branch"
        elif not refs and options.has("tags"):
            self.all = "every tag"
        if words.guessed:
            return  # what follows would be about the repository of the project
        current = self.place["branch"]
        if not refs and not self.all:
            upstream = repo.line("rev-parse", "--abbrev-ref", "@{push}")
            remote, _, target = upstream.partition("/")
            self.targets = [target if target and self.remote in ("", remote) else current]
            self.remote = self.remote or remote
        self.remote = self.remote or self.usual_remote()
        self.targets = [current if target in ("HEAD", "@") else target for target in self.targets]

    def usual_remote(self):
        """The remote that git takes when nobody names one."""
        found = self.repo.git("config", "--get-regexp", r"^(branch\..*\.(pushremote|remote)|remote\.pushdefault)$")
        settings = dict(line.partition(" ")[::2] for line in (found or "").splitlines())
        branch = f"branch.{self.place['branch']}"
        names = (f"{branch}.pushremote", "remote.pushdefault", f"{branch}.remote")
        return next(filter(None, map(settings.get, names)), "origin")

    def named(self, seen):
        words = [pattern for pattern, _ in self.more] + [self.DELETES] * self.deletes
        words += [self.TAGS] if self.all == "every tag" else []
        said = self.without_subjects(seen) if words else ""
        if not all(re.search(word, said, re.IGNORECASE) for word in words) or not self.goes_to(seen):
            return False
        if self.all:
            return self.all == "every tag"
        prefix = f"refs/heads/|HEAD:|{re.escape(self.remote)}/"
        patterns = [rf"(?<![\w./-])(?:{prefix})?{re.escape(target)}(?![\w/-]|\.\w)" for target in self.targets]
        return all(self.targets) and all(re.search(pattern, seen) for pattern in patterns)

    def without_subjects(self, seen):
        """Return the question without its commits and denials: neither "fix: force HTTPS" nor "without force" asks."""
        log = () if self.source.startswith("-") else ("log", "--max-count=100", "--format=%s", self.source, "--")
        for subject in sorted((self.repo.git(*log) or "" if log else "").splitlines(), key=len, reverse=True):
            seen = seen.replace(squeezed(subject), " ")
        return re.sub(r"\b(?:no|not|never|without|nie|bez)\b[^.?!]*", " ", seen, flags=re.IGNORECASE)

    def goes_to(self, seen):
        """Whether the question names this remote, or no remote at all and this is the usual one."""
        if stands(self.remote, seen):
            return True
        if ADDRESS.search(seen) or any(stands(name, seen) for name in self.repo.line("remote").splitlines()):
            return False
        return self.remote == self.usual_remote()

    def covered(self, answer):
        return True

    def question(self):
        first, *commits = self.what_goes_out()
        return "\n".join([" ".join([first, *(sentence for _, sentence in self.more)]), *commits])

    def what_goes_out(self):
        """Return the lines of the question: the first says what goes where, the others list the commits."""
        remote = re.sub(r"//[^/@]*@", "//", self.remote)  # without a password in the address
        what = self.all or ", ".join(target for target in self.targets if target != "HEAD") or "the current branch"
        if self.words.guessed:
            to = f"{'on' if self.deletes else 'to'} {remote} " if remote else ""
            return [f"{'Delete' if self.deletes else 'Push'} {what} {to}{SOMEWHERE}?"]
        if self.all or self.deletes or len(self.targets) != 1:
            return [f"{f'Delete {what} on' if self.deletes else f'Push {what} to'} {remote}?"]
        target = f"{remote}{' ' if '/' in remote else '/'}{self.targets[0]}"
        known = f"refs/remotes/{self.remote}/{self.targets[0]}"
        is_new = not self.repo.line("rev-parse", "--verify", "--quiet", known)
        is_tag = any(words.program == "git" and {"tag", self.targets[0]} <= set(words) for words in self.earlier)
        if is_new and (is_tag or self.repo.line("rev-parse", "--verify", "--quiet", f"refs/tags/{self.targets[0]}")):
            return [f"Push the tag {self.targets[0]} to {remote}?"]
        without = [f"--remotes={self.remote}" if remote.count("/") == 0 else "--remotes"] if is_new else [known]
        log = ("log", f"--max-count={self.COUNTED}", "--format=%s", self.source, "--not", *without, "--")
        found = None if self.source.startswith("-") else self.repo.git(*log)
        if found is None:
            return [f"Push to {target}? The commits could not be listed."]
        subjects = found.splitlines()
        count = f"{len(subjects)}{' or more' if len(subjects) == self.COUNTED else ''}"
        what = f"Push {count} commit{'' if len(subjects) == 1 else 's'} to {target}?"
        what += " This creates the branch there." if is_new else ""
        listed = [f"- {subject}" for subject in subjects[: self.LISTED]]
        if len(subjects) > self.LISTED:
            listed.append(f"- and {len(subjects) - self.LISTED} more")
        return [what, *([""] if listed else []), *listed]


class Request(Step):
    kind, same = "pull request", ("root", "head")
    headers = ("pull request", "pr", "mr", "merge request", "create", "update")
    WORDS = {  # what the question has to say, because a yes to a new text is no yes to a merge
        "merge": r"\bz?merg(?!e requests?\b)|\bscal",
        "ready": r"\bready|\bgotow",
        "approve": r"\bapprov|\bzatwierd|\bzaakcept",
    }
    BYPASS = r"\badmin|\bbypass|\bobej|\bobch"
    INTO = re.compile(  # the branch, and whether the question ends behind it
        r"\b(?:into|against|onto)\s+(?:the\s+)?(?:branch\s+)?[`'\"*]*(?:origin/)?([\w./-]*\w)([`'\"*]*\?)?",
        re.IGNORECASE,
    )

    def __init__(self, words, repo, verb, options, title, body, where=""):
        super().__init__(words, repo, texts=[text for text in (title, body) if text])
        self.verb, self.options, self.title, self.body = verb, options, title, body
        self.noun, self.sign = ("merge request", "!") if words.program == "glab" else ("pull request", "#")
        self.number = options.args[0].lstrip("#!") if options.args and verb != "create" else ""
        link = re.match(r"(https?://.+?)/(?:-/)?(?:pull|merge_requests)/\d", self.number)
        self.where = link[1] if link else options.value("R", "repo") or where  # the repository, if it is named
        base = options.value("base", "B") if self.sign == "#" else options.value("target-branch", "b")
        self.base = base or (self.default_base() if verb == "create" else "")
        self.draft = verb == "create" and options.has("d" if self.sign == "#" else "wip", "draft")
        self.fills = verb == "create" and options.has("f", "fill", "fill-first", "fill-verbose")
        if self.sign == "!" and verb == "create" and options.has("push", "f", "fill"):
            self.also = ("push", "`--push`" if options.has("push") else "`--fill`")
        if verb in self.WORDS:
            self.headers += (verb,)

    def name(self):
        return self.title.text if self.title else ""

    def offered(self, answer):
        """Also whether the user chose a draft, which is often the second option."""
        return super().offered(answer) or self.draft and says(answer["label"], {"draft"}, WITH_DRAFT)

    def named(self, seen):
        if self.verb in self.WORDS:
            return bool(re.search(self.WORDS[self.verb], seen, re.IGNORECASE)) and self.numbered(seen)
        if self.title:
            return not self.title.problem and stands(self.title.text, seen)
        return self.verb != "create" and self.numbered(seen)

    def numbered(self, seen):
        """Whether the number stands there as one of a pull request, or the address or branch that the command uses."""
        number = re.sub(r".*/(?:pull|merge_requests)/(\d+).*", r"\1", self.number)
        if not number.isdigit():
            return stands(self.number, seen)
        return bool(re.search(rf"(?:[#!/]|\b(?:pr|mr|request)\s+){number}(?!\w|\.\d)", seen, re.IGNORECASE))

    def covered(self, answer):
        if self.fills or not (self.body is None or self.body.seen(answer)):
            return False
        if self.options.has("admin") and not re.search(self.BYPASS, shown(answer), re.IGNORECASE):
            return False
        return self.is_here(shown(answer)) and self.goes_into(squeezed(answer["question"]))

    def is_here(self, seen):
        """Whether this is the repository of `origin`, or the question names the other one."""
        if not self.where:
            return True
        where, origin = address(self.where), address(self.repo.line("config", "--get", "remote.origin.url"))
        host, _, path = where.partition("/")
        if where in (origin, origin.partition("/")[2]):
            return True
        return stands(where, seen.lower()) or "." in host and stands(path, seen.lower())

    def goes_into(self, question):
        """Whether the question names this base, or none. "Split into modules" in a text names no branch."""
        if not self.base:
            return True
        found = self.INTO.findall(question.replace(squeezed(self.name()) or "\n", " "))
        known = ("rev-parse", "--verify", "--quiet")
        return self.base in dict(found) or not any(
            asked or self.repo.line(*known, f"refs/remotes/origin/{branch}") for branch, asked in found
        )

    def question(self):
        which = f"{self.sign}{self.number}" if self.number.isdigit() else self.number or "of this branch"
        others = [] if self.title or self.body else [w for w in self.words[3:] if w not in self.options.args]
        others = f" with `{shlex.join(others)}`" if others else ""
        first = {
            "create": f"Open a {'draft ' * self.draft}{self.noun} into {self.base or 'the default branch'}?",
            "update": f"Update {self.noun} {which}{others}?",
            "merge": f"Merge {self.noun} {which}?",
            "ready": f"Mark {self.noun} {which} as ready for review?",
            "approve": f"Approve {self.noun} {which}?",
        }[self.verb]
        if self.options.has("undo"):
            first = f"Turn {self.noun} {which} back into a draft?"
        if self.where and self.where not in self.number:
            first += f" The repository is {self.where}."
        elif self.words.guessed:
            first += " The command does not name the directory it runs in."
        if self.options.has("admin"):
            first += " `--admin` bypasses the rules for this branch."
        parts = [first]
        if self.fills:
            parts.append("Its title and text come from the commits.")
        for name, text, limit in (("title", self.title, 300), ("text", self.body, 1500)):
            if text and text.problem:
                parts.append(f"The {name} could not be read: {text.problem}.")
            if text and text.text:
                parts.append(f"Title: {text.cut(limit)}" if name == "title" else text.cut(limit))
        return "\n\n".join(parts)

    def default_base(self):
        """The default branch of `origin`, or an empty string when the pull request goes somewhere else."""
        if self.where or self.words.guessed:
            return ""
        return self.repo.line("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").partition("/")[2]


def address(text):
    """Return host/owner/name of a repository, or owner/name, from any of the ways to write its address."""
    text = re.sub(r"^(?:[a-z][\w+.-]*://)?(?:[^/@]*@)?", "", text.strip().lower())
    return re.sub(r"(?:\.git)?/*$", "", re.sub(r":(?:\d+/)?", "/", text, count=1))


# --- Reading one command ---

TAG = ("m", "F", "u", "message", "file", "local-user", "cleanup", "trailer")
HARMLESS = {"-C", "--literal-pathspecs", "--no-pager", "-P", "--no-optional-locks"}
MOVES = {"commit", "switch", "checkout", "reset", "rebase", "merge", "pull", "cherry-pick", "revert", "am"}
AUTHORS = {"commit", "tag", "merge", "notes", "rebase", "pull", "cherry-pick", "revert", "am", "commit-tree"}
PLACES = {"GIT_DIR": "--git-dir", "GIT_WORK_TREE": "--work-tree"}

# The commands of gh and glab that publish a text, with their short options that take a value
CLOSING = ("c", "comment", "r", "reason")  # elsewhere `--comment` takes no value
HOSTS = {
    "gh": {
        "pr create": "tbFBHTalmpr",
        "pr edit": "tbFBm",
        "pr merge": "tbFA",
        "pr ready": "",
        "pr comment": "bF",
        "pr review": "bF",
        "pr revert": "tbF",
        "pr close": CLOSING,
        "pr reopen": CLOSING,
        "issue create": "tbFTalmp",
        "issue edit": "tbFm",
        "issue comment": "bF",
        "issue close": CLOSING,
        "issue reopen": CLOSING,
        "discussion create": "tbFcl",
        "discussion edit": "tbFc",
        "discussion comment": "bF",
        "release create": "tnF",
        "release edit": "tnF",
    },
    "glab": {
        "mr create": "tdaHlmisb",
        "mr update": "tdalmu",
        "mr merge": "m",
        "mr approve": "s",
        "mr note": "m",
        "issue create": "tdalmesw",
        "issue update": "tdalmu",
        "issue note": "m",
        "release create": "amnNFrDT",
    },
}
ALIASES = {"new": "create", "for": "create", "accept": "merge"}
REPOSITORY = {"gh": "GH_REPO", "glab": "GITLAB_REPO"}  # variables that stand for `-R`
LONG = (
    "title body body-file subject notes notes-file description description-file message squash-message name tag-message"
    " base head repo template recover attach assignee label milestone project reviewer author-email match-head-commit"
    " target target-branch source-branch related-issue sha ref unlabel add-assignee add-label add-project add-reviewer"
    " remove-assignee remove-label remove-project remove-reviewer discussion-category notes-start-tag assets-links"
    " package-name released-at due-date epic link-type linked-issues linked-mr time-estimate time-spent weight type"
    " category tag parent file line old-line reply"
).split()
API = ("f", "F", "field", "raw-field", "H", "header", "X", "method", "q", "jq", "t", "template", "p", "preview")
API += ("input", "hostname", "cache", "R", "repo")


def step_of(words, earlier):
    """Return the `Step` of a command, or None if it publishes nothing."""
    if words.program == "git":
        return git_step(words, earlier)
    if words.program in HOSTS:
        return host_step(words, earlier)
    if words.program == "export":
        return Step(words, None, names=words[1:])
    return None


def environment(words, earlier):
    """Return the variables that the text sets for this command: in front of it, or with `export` before it."""
    given = [word for before in earlier if before.program == "export" for word in before[1:]] + words.prefix
    return dict(word.split("=", 1) for word in given if shell.ASSIGNMENT.fullmatch(word))


def read_git(words, earlier):
    """Return what a git command does and where: (name, arguments, repository, settings, whether that is all).

    The settings are those of `-c`. If the command does not show its repository, `words.guessed` is set.
    """
    git, directory, known = shell.Git(words), words.directory, environment(words, earlier)
    for folder in git.folders:
        there = shell.resolve(folder, directory)
        words.guessed |= there is None or not os.path.isdir(there) and not is_created(there, earlier)
        directory = there or directory
    options = []
    for option, value in {**{PLACES[name]: known[name] for name in PLACES if known.get(name)}, **git.places}.items():
        path = shell.resolve(value, directory)
        words.guessed |= path is None
        options += [f"{option}={path}"] if path else []
    in_front = words[1 : len(words) - len(git.args) - 1]
    harmless = all(word in HARMLESS for word in in_front if word.startswith("-"))
    return git.name, git.args, Repo(directory, options), git.settings, harmless


def git_step(words, earlier):
    name, args, repo, config, harmless = read_git(words, earlier)
    if not name or "--help" in args or args == ["-h"]:
        return None
    names = [*words.prefix, *config] if name in AUTHORS else []
    if name == "push":
        options = Options(args, **shell.PUSH)
        step = None if options.has("n", "dry-run") else Push(words, repo, options)
    elif name == "commit":
        options = Options(args, **shell.COMMIT)
        if options.has("dry-run"):
            return None
        names += [f"author.name={author}" for author in options.every("author")]
        text = Text.read(message, options, words, repo, earlier, options.has("amend"))
        step = Commit(words, repo, names, text, options)
    elif name in ("tag", "merge") or name == "notes" and args[:1] in (["add"], ["append"], ["edit"]):
        options = Options(args, values=("s", "X", *TAG) if name == "merge" else (*TAG, "C", "c", "ref"))
        given = options.has("m", "message", "F", "file", "C", "c")
        step = Step(words, repo, names, [Text.read(message, options, words, repo, earlier)] if given else [])
    elif name == "config" and not re.search(r"^(?:get|list|unset)\b|(?:^| )--(?:get|list|unset)", " ".join(args)):
        step = Step(words, repo, names=map("=".join, zip(args, args[1:])))  # the name and what follows it
    else:
        step = Step(words, repo, names)
    if step:
        step.plain &= harmless
    return step


def next_name(args, skipped):
    """Take the next word that is no option: gh and glab accept `-R owner/name` in front of each of their names."""
    while args and args[0].startswith("-"):
        skipped.append(args.pop(0))
        if skipped[-1] in ("-R", "--repo") and args:
            skipped.append(args.pop(0))
    return args.pop(0) if args else ""


def host_step(words, earlier):
    tool, args, skipped = words.program, words[1:], []
    if "--help" in args or "-h" in args:
        return None
    group = next_name(args, skipped)
    if group == "api":
        options = Options(args, values=API)
        texts = [value.partition("=")[2] for value in options.every("f", "F", "field", "raw-field")]
        texts = [Text.read(argument, text, words, earlier) for text in texts]
        if options.value("input"):
            texts.append(Text.read(from_file, options.value("input"), words, earlier))
        return Step(words, None, texts=texts)
    verb = next_name(args, skipped)
    verb = ALIASES.get(verb, verb)
    valued = HOSTS[tool].get(f"{group} {verb}")
    if valued is None:
        return None
    valued = {*valued, "R", *LONG}
    args = [word for word in skipped + args if not is_switched_off(word, valued)]
    # Unlike git, these two accept no abbreviations: `--squash` is not `--squash-message`.
    names = [word[2:].partition("=")[0] for word in args if word.startswith("--")]
    options = Options(args, names=names, values=valued)
    titles, bodies = ("t", "title", "subject"), ("b", "body", "n", "notes")
    if valued.issuperset(CLOSING):
        bodies = ("c", "comment")
    if tool == "glab":
        titles, bodies = ("t", "title", "n", "name"), ("d", "description")
        if verb not in ("create", "update") or group == "release":
            bodies = ("m", "message", "squash-message", "N", "notes", "T", "tag-message")
    title, body = options.value(*titles), options.every(*bodies)
    title = None if title is None else Text.read(argument, title, words, earlier)
    file = options.value("F", "body-file", "notes-file", "description-file")
    if file is not None:
        body = Text.read(from_file, file, words, earlier)
    else:
        body = Text.read(argument, "\n\n".join(body), words, earlier) if body else None
    if verb == "review" and options.has("a", "approve"):
        verb = "approve"  # like `glab mr approve`
    if group in ("pr", "mr") and verb in ("create", "edit", "update", "merge", "ready", "approve"):
        if options.has("dry-run"):
            return None
        verb = "update" if verb == "edit" else verb
        where = environment(words, earlier).get(REPOSITORY[tool], "")
        return Request(words, Repo(words.directory), verb, options, title, body, where)
    return Step(words, None, texts=[text for text in (title, body) if text])


def is_switched_off(word, valued):
    """Whether this is an option such as `--draft=false`."""
    name, _, value = word.partition("=")
    return word.startswith("--") and name[2:] not in valued and value.lower() in ("false", "f", "0")


# --- Repositories that a test creates ---

ADDRESS = re.compile(r"\b(?!file:)\w+://|\w@[\w.-]+:")


def is_fixture(step, event, command):
    """Whether a commit or push stays in a repository that somebody made to try something.

    It lies outside of the project and has no remote, or only one in a temporary directory. One that does not exist yet
    counts when the command names no address that it could be cloned from.
    """
    if step.kind not in ("commit", "push") or step.words.guessed or ADDRESS.search(command):
        return False
    project = os.path.realpath(common.project(event))
    root = step.place["root"] or os.path.realpath(step.repo.directory)
    if common.within(root, project) or common.within(project, root):
        return False
    if not step.place["root"]:
        return True
    temporary = [os.path.realpath(folder) for folder in ("/tmp", "/var/tmp", os.environ.get("TMPDIR")) if folder]
    for line in (step.repo.git("config", "--get-regexp", r"^remote\..*url$") or "").splitlines():
        remote = line.partition(" ")[2].replace("file://", "")
        path = os.path.realpath(os.path.join(root, remote))
        if ":" in remote or not any(common.within(path, folder) for folder in temporary):
            return False
    shared, of_project = step.place["shared"], place(Repo(project))["shared"]
    return not (of_project and os.path.samefile(shared, of_project))  # macOS does not care for upper and lower case


# --- Judging ---

UNATTENDED = "Nothing is committed or pushed during this run. Report that the work is ready."
SEPARATE = "Commit, push and pull request each need their own yes of the user. Run them as separate commands."
NOT_READ = "A part of this command could not be read, and it seems to commit, push or change a pull request. Run it?"
# `$(<file)` does the same as `$(cat file)`, but the parser drops a command that has no name. A message that only talks
# about it is changed too, and leads to one question more.
SHORT_CAT = re.compile(r"""\$\(\s*<\s*("[^"`]*"|'[^']*'|[^\s"'`;&|<>()]+)\s*\)""")
# The headers of dialogs that show a text for approval. Others may talk about a credit, such as one about the settings.
SHOWS_TEXT = (*Commit.headers, "tag", "release", *Request.headers, *Request.WORDS)


def judge(event):
    call, tool = event.get("tool_input"), event.get("tool_name")
    if common.is_off("attribution") and (common.is_off("confirm") or tool == "AskUserQuestion"):
        return None
    if not isinstance(call, dict):
        return None
    if tool == "AskUserQuestion":
        return judge_dialog(call.get("questions"))
    command = call.get("command")
    if not isinstance(command, str) or not PROGRAM.search(command):
        return None
    global conversation
    conversation = Conversation(event.get("transcript_path"))
    try:
        return judge_command(command, event, call)
    except Exception as error:  # an error alone would let the command run
        return judge_unchecked(command, event, error)


def judge_unchecked(command, event, error):
    line = "" if common.is_off("attribution") else credit(command, is_command=True)
    if line:
        return [("deny", REFUSED.format(line=line, again=RUN_AGAIN))]
    if common.is_off("confirm") or not SEEMS.search(command):
        raise error
    if is_unattended(event):
        return [("deny", f"{UNATTENDED} {common.STOP}")]
    late = isinstance(error, subprocess.TimeoutExpired)
    why = "git did not answer in time" if late else f"of an error: {type(error).__name__}"
    return [("ask", f"This could not be checked, because {why}. Run it?")]


def judge_dialog(questions):
    asked = [question for question in questions if isinstance(question, dict)] if isinstance(questions, list) else []
    asked = [question for question in asked if begins(str(question.get("header") or ""), SHOWS_TEXT)]
    line = next(filter(None, map(credit, strings(asked))), "")
    return [("deny", REFUSED.format(line=line, again="ask again, also with a corrected file"))] if line else None


def strings(value):
    """Yield every text in the questions and their options."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from strings(item)


def judge_command(command, event, call):
    steps, earlier, unread, start = [], [], False, directory_of(event)
    command = SHORT_CAT.sub(r"$(cat \1)", command)
    try:
        for words in shell.walk(command, start):
            if not os.path.isdir(words.directory) and not is_created(words.directory, earlier):
                words.directory, words.guessed = start, True
            step = step_of(words, earlier)
            if step:
                step.earlier = earlier[:]
                step.moved = bool(step.kind) and any(moves(before, earlier) for before in earlier)
                step.session = common.session_of(event)
                steps.append(step)
            earlier.append(words)
    except CannotParse:
        unread = bool(SEEMS.search(command))
    if not common.is_off("attribution"):
        line = next(filter(None, (step.credit() for step in steps)), "")
        if not line and (unread or any(text.problem for step in steps for text in step.texts)):
            line = credit(command, is_command=True)
        if line:
            expect_correction(steps, event)
            return [("deny", REFUSED.format(line=line, again=RUN_AGAIN))]
    if common.is_off("confirm"):
        return None
    steps = [step for step in steps if step.kind and not is_fixture(step, event, command)]
    if not steps and not unread:
        return None
    if is_unattended(event):
        return [("deny", f"{UNATTENDED} {common.STOP}")]
    also = dict(step.also for step in steps if step.also)
    if len({step.kind for step in steps} | set(also)) > 1:
        both = "".join(f" {option} does two of them at once, so leave it out." for option in also.values())
        return [("deny", SEPARATE + both)]
    answers, decisions = answers_of(event), []
    for step in steps:
        answer = step.approval(answers)
        if not answer:
            decisions.append(("ask", step.reason()))
        elif answer["cwd"]:  # from now on it is about this repository and no other
            complete(event, answer, cwd="", **{key: step.place[key] for key in ("root", "branch", "head", "shared")})
    if unread:
        decisions.append(("ask", NOT_READ))
    if decisions:
        return decisions
    alone = len(steps) == 1 and is_alone(steps[0], earlier, command) and not call.get("dangerouslyDisableSandbox")
    return [("allow", "")] if alone and event.get("tool_name") == "Bash" else None


def expect_correction(steps, event):
    """Keep what a refused text says without its credit, next to the answer that covers it: that needs no second yes."""
    if common.is_off("confirm"):
        return
    with suppress(OSError, subprocess.SubprocessError):  # the refusal does not depend on it
        answers = answers_of(event)
        for step in steps:
            answer = step.approval(answers) if step.kind else None
            if answer:
                complete(event, answer, corrected=[text.without_credits() for text in step.texts if text.seen(answer)])


def is_created(directory, earlier):
    """Whether an earlier part of the same call makes this directory. Otherwise the `cd` to it is going to fail."""
    while not os.path.isdir(os.path.dirname(directory)):
        directory = os.path.dirname(directory)
    name = os.path.basename(directory)
    if name.endswith("XXXXXX"):
        return True  # `mktemp`
    return any(name in word for words in earlier if words.program not in ("cd", "pushd", "for") for word in words)


def moves(words, earlier):
    """Whether a command can change the branch or its last commit. `checkout` and `reset` can also be about files."""
    if words.program != "git":
        return False
    name, args, repo, _, _ = read_git(words, earlier)
    if name not in ("checkout", "reset"):
        return name in MOVES
    options = Options(args, names=("detach", "track"), values=("b", "B", "orphan", "conflict"))
    if options.has("b", "B", "orphan", "d", "detach", "t", "track"):
        return True
    if options.paths or len(options.args) != 1:
        return False
    target = options.args[0]
    is_path = os.path.lexists(os.path.join(repo.directory, target)) or repo.line("ls-files", "--", target)
    return not (is_path and options.paths is None or name == "reset" and target in ("HEAD", "@"))


def is_unattended(event):
    if str(event.get("agent_type") or "").startswith("toolkit:"):
        return True
    try:
        import loop

        return loop.running(common.session_of(event))
    except Exception:  # hook.py asks that module too and reports what is wrong with it
        return False


def is_alone(step, commands, text):
    """Whether the call is this one command and nothing else, apart from a `$(cat <<EOF ...)` with its message.

    Only then does the yes also answer the permission question of Claude Code. The text has to begin with the program:
    `PATH=x; git commit` has no other command either, and `/tmp/git commit` may be anything.
    """
    words = step.words
    others = [other for other in commands if other is not words]
    begins_with_it = re.sub(r"^(?:[\s(]|#.*\n)+", "", text).startswith(f"{words.program} ")
    if not begins_with_it or not step.plain or words.targets:
        return False
    return all(
        any(other is inner for inner in words.inner) and shell.output(other) is not None and not other.targets
        for other in others
    )
