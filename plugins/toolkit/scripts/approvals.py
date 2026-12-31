"""Consent and credits: no commit, push, pull request or other public change on GitHub and GitLab without the user's
yes, and no text that credits an AI.

  AskUserQuestion, answered  keep what the user chose, with the branch and the commit it was about
  Bash, hook "confirm"       allow  the user chose the first option of a question that showed exactly this
                             ask    nobody has seen it yet, so the question of the hook shows it. Also when the check
                                    fails or git takes too long
                             deny   two of commit, push and pull request in one call or in one command of a stack, or a
                                    run that must not commit
  Bash, hook "attribution"   deny   a message, title, description or author that credits an AI
  AskUserQuestion, asked     deny   the same in a dialog about a commit, tag or pull request, so that nobody approves a
                                    text that is refused afterwards
                             deny   a question about a commit that says nothing or something wrong about the review. This
                                    belongs to the hooks "confirm" and "review"

dialogs.py tells what a dialog is about, because its header can be in any language. The answers are in
approvals/<session>.json of the data directory. reviews.py reads them too, with `answers_of` and `yes`.

It reads what the command and its files say. An editor, a script and an alias get past the question, and so do the
commits that merge, revert and cherry-pick make. Of the commands of gh and glab it knows those in HOSTS, RUNS, `api` and
`stack`, see stacks.py: labels, settings and secrets of a repository are not among them. Of a stack it asks itself about
a push, `glab stack reorder`, the alias and a verb that it does not know. A dialog can hold the yes to `gh stack merge`,
`unstack` and `link` with numbers only. A yes to a commit ends when one of its files changes, which their times tell,
and when the review no longer says what the question said. What a command in the same call writes before the commit is
not seen.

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
import dialogs
import shell
import stacks
from git_guard import Repo, listed
from shell import UNKNOWN, CannotParse, Options
from stacks import is_switched_off, next_name

PROGRAM = re.compile(r"\b(?:git|gh|glab)\b|\bGIT_(?:AUTHOR|COMMITTER)_")
IN_REPOSITORY = r"(?:\s+(?:-R|--repo)[\s=]*[^\s;&|]+)*\s+"  # gh and glab take it in front of every name
SEEMS = re.compile(
    r"\bgit\b(?:[^;&|\n]|\\\n)*\b(?:commit|push)\b"
    rf"|\bgh{IN_REPOSITORY}pr{IN_REPOSITORY}(?:create|new|edit|merge|ready|review|comment|close|reopen|revert)\b"
    rf"|\bglab{IN_REPOSITORY}mr{IN_REPOSITORY}(?:create|new|for|update|merge|accept|approve|note|comment|close|reopen"
    r"|open)\b"
    rf"|\b(?:gh|glab){IN_REPOSITORY}(?:issue|incident|discussion|release){IN_REPOSITORY}(?:create|new|edit|update|close"
    r"|reopen|open|comment|note|upload)\b"
    rf"|\bgh{IN_REPOSITORY}(?:workflow{IN_REPOSITORY}run|run{IN_REPOSITORY}rerun)\b"
    rf"|\bglab{IN_REPOSITORY}(?:ci|pipe|pipeline|schedule){IN_REPOSITORY}(?:run|create|run-trig|trigger|retry)\b"
    # Every command of a stack, because one that is not known may change anything
    rf"|\bgh{IN_REPOSITORY}(?:(?:extensions?|ext){IN_REPOSITORY}exec{IN_REPOSITORY})?stack{IN_REPOSITORY}[a-z]"
    rf"|\bglab{IN_REPOSITORY}stacks?{IN_REPOSITORY}[a-z]"
    r"|\b(?:gh|glab)\s+api\b[^;&|\n]{0,2000}?\s(?:-[XfF]|--(?:method|field|raw-field|input|form)\b)"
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
    r"|rozmawiajmy|porozmawiajmy|later|później|abort|przerwij|reject|decline|odrzuć|wstrzymaj|omów(?:my)?|zatrzymaj"
    r"|zakończ|nein|nicht|abbrechen|ändern|später|stopp|non|ne|annuler|modifier|plus tard|cancelar|cambiar|parar|más tarde"
    r"|annulla|modifica|più tardi|não|alterar|mais tarde|nee|niet|annuleren|wijzigen|zrušit|změnit|později|ні|не"
    r"|скасувати|змінити|пізніше)\b",
    re.IGNORECASE,
)
# The first option is the recommended one, and that is not always to go on: "Fix the test first", "Keep it local",
# "Stage only, no commit", "Commit after the review". The subject of a commit, "fix: a bug", is none of these.
GOES_ON = (
    r"\W*(?:yes|ok|okay|sure|good|fine|looks|lgtm|agreed|approved?|accept|take|commit|amend|push|create|open|update"
    r"|merge|mark|delete|submit|ship|send|publish|post|comment|close|reopen|do|go|proceed|continue|use|tak|dobrze"
    r"|zgoda|akceptuj|zaakceptuj|przyjmij|zatwierdź|commituj|zacommituj|wypchnij|utwórz|otwórz|zaktualizuj|scal|zrób"
    r"|opublikuj|wyślij|skomentuj|zamknij)\b"
)
# "First", "not" and "without" in the other languages of dialogs.py. A label with one of them leads to the question of the
# hook, because only that is safe.
EARLIER = "nicht|kein\\w*|ohne|pas|sans|sin|senza|sem|não|niet|geen|zonder|ne|не|без|erst|zuerst|vorher|d['’]abord|avant|primero|antes|prima|primeiro|eerst|nejdřív|nejprve|спочатку|спершу"
INSTEAD = re.compile(
    r"(?!\W*[\w-]+(?:\([^)]*\))?!?: )(?:"
    r"\W*(?:fix|repair|correct(?=\s\w)|keep|hold|first|nothing|none|run|review|test|check|show|split|stage|reword"
    r"|rewrite|shorten|discard|undo|revert|postpone|defer|napraw|najpierw|zachowaj|nic|uruchom|sprawdź|pokaż|podziel"
    r"|cofnij|odłóż|(?:only|tylko)(?!\s+(?:commit|push|create)))\b"
    rf"|.*?\b(?:{EARLIER})\b"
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
RECOMMENDED = frozenset(
    "recommended zalecane zalecana zalecany polecane empfohlen recommandé recomendado recomendada consigliato aanbevolen"
    " doporučeno рекомендовано".split()
)
WITH_DRAFT = RECOMMENDED | frozenset(
    "yes ok create open make it this the a as pull merge request pr mr instead tak utwórz jako".split()
)


def says(text, needed, others):
    """Whether a text has one of the needed words, and besides them only the others."""
    words = set(WORD.findall(text.lower()))
    return "?" not in text and words <= needed | others and not words.isdisjoint(needed)


def react(event):
    """Keep the answers of a dialog. Other modules need them too, so switching off "confirm" does not stop this."""
    if event.get("hook_event_name") == "PostToolUseFailure":
        return give_back(event)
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
        for header, question in zip(dialogs.headers(call), questions):
            if not isinstance(question, dict) or not isinstance(question.get("question"), str):
                continue
            options = [option for option in question.get("options") or [] if isinstance(option, dict)]
            options = [option for option in options if isinstance(option.get("label"), str)]
            # Whoever asks the same again has no yes any more, whatever comes back this time. Without a choice the
            # label stays empty: that is no answer to anything, but it takes back a yes about the same thing.
            answers = [old for old in answers if old["question"] != question["question"]]
            picked = choice(question, response, options)
            files = {}
            if picked and begins(header, Commit.headers):
                for old in answers:
                    old.pop("files", None)  # only the last one can still be about the next commit
                files = {"files": changed_files(here["root"])}
            answers.append(
                {
                    "time": now,
                    **here,
                    "header": header,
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


def use(event, answer, added, call):
    """Use up a yes to something that would be there twice if it ran twice. Return whether it was still unused.

    `call` is the id of the tool call if the yes comes back when that call fails, see `give_back`.
    """
    folder = common.data_folder("approvals")
    path = os.path.join(folder, f"{common.session_of(event)}.json")
    key = hashlib.sha256(json.dumps(added).encode()).hexdigest()
    with common.locked(folder):  # two calls can come at the same time
        answers = kept(path)
        for old in answers:
            if (old["time"], old["question"]) == (answer["time"], answer["question"]):
                if key in old.get("used", {}):
                    return False
                old["used"] = {**old.get("used", {}), key: call}
        common.save(path, answers)
    return True


# Exit codes of a command that was stopped from outside. What it had sent by then is not known.
STOPPED = ("124", "130", "137", "143")


def give_back(event):
    """A command that failed has published nothing, so the same yes is good for another try."""
    call, error = event.get("tool_use_id"), event.get("error")
    session, folder = common.session_of(event), common.data_folder("approvals")
    if not call or not isinstance(error, str) or event.get("is_interrupt") or not session or not folder:
        return None
    code = re.match(r"Exit code (\d+)\s*(?:\n|$)", error)
    path = os.path.join(folder, f"{session}.json")
    if not code or code[1] in STOPPED or "timed out" in error or not os.path.exists(path):
        return None
    with common.locked(folder):
        answers = kept(path)
        if any(call in answer.get("used", {}).values() for answer in answers):
            for answer in answers:
                answer["used"] = {key: by for key, by in answer.get("used", {}).items() if by != call}
            common.save(path, answers)
    return None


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


NOT = r"(?:without|not|no|\w+n['’]t|keep|never|instead of|rather than|bez|nie|zostaw|zachowaj|zamiast)\b"
LEFT_OUT = re.compile(  # "without deleting the branch", "deleting the branch is left to you"
    rf"\b{NOT}(?:(?!\.\s)[^;,?])*"
    r"|(?:^|(?<=[;,?.]))[^;,?.]*\b(?:(?:is|are) left|left to|stays?|zostaje|zostają)\b[^;,?.]*",
    re.IGNORECASE,
)
QUOTED = re.compile(r"[\"“„]([^\"“”„]{0,300})[\"”“]")
# What ends a denial besides the signs in LEFT_OUT: "No conflicts - merge #12?". A line can also break within one.
APART = re.compile(rf"\n(?<!\bnot\n)(?<!\bnie\n)(?<!\bbez\n)(?<!\bwithout\n)|\s[-–—]\s")


def agreed_to(answer, texts=()):
    """Return what the dialog says without its denials: "Comment on #5 and do not close it?" is no yes to closing.

    `texts` go out with the command and say nothing about it. A title in quotes, "Do not crash", denies nothing either.
    The description of the option is left out, because it tells about later too: "You can close it then".
    """
    said = []
    for part in (answer["question"], answer["label"]):
        lines = [line for line in map(squeezed, part.split("\n")) if line]
        whole = " ".join(lines)
        for text in filter(None, (squeezed(text.text) for text in texts)):
            whole = whole.replace(text, " " * len(text))  # every line still begins where it did
        at, kept_lines = 0, []
        for line in lines:
            kept_lines.append(whole[at : at + len(line)].rstrip())
            at += len(line) + 1
        whole = QUOTED.sub(lambda found: " " if " " in found[1] else found[1], "\n".join(kept_lines))
        said += [LEFT_OUT.sub(" ", one) for one in APART.split(whole)]
    return " ; ".join(said)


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
SIGNS = re.compile(r"</?[a-z][a-z0-9]*(?:\s[^<>]*)?/?>|<!--|--!?>", re.IGNORECASE)  # of HTML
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


# --- What a question about a commit says about the review ---

# The word behind `toolkit: commit` in the metadata of the dialog, with what the question has to say in its own language,
# and the line of the hook's own question, which a dialog without metadata uses as it stands
REVIEW = {
    "approved": ("an independent review approved this state", "Independent review: approved for this state"),
    "changes": (
        "an independent review asked for changes in this state",
        "Independent review: asked for changes in this state",
    ),
    "none": ("no independent review has judged this state", "Independent review: none for this state"),
}
# On a line of its own, because the message of the commit can quote it
OWN_LINE = {
    word: re.compile(rf"^\W*{re.escape(line)}\W*$".replace(r"\ ", r"\s+"), re.MULTILINE)
    for word, (_, line) in REVIEW.items()
}
WORDS = {"approve": "approved", "revise": "changes", None: "none"}  # by the verdict
UNTRUE = (
    "The question about the commit has to tell the user the truth about the review: {meaning}. Say that in one line of "
    "the question, in the language of the conversation, take out what contradicts it, and set `metadata.source` of the "
    "call to `toolkit: {source}`. If this tool takes no metadata, use the line \"{line}\", on a line of its own, instead. Then ask again."
)


def review_word(session, root):
    """Return the word of REVIEW that is true now, or an empty string if nobody can tell or the hook is off."""
    if common.is_off("review") or not session or not root:
        return ""
    try:
        import reviews

        verdict = reviews.work_verdict(session, root, anywhere=True)
        common.time_left(1)  # otherwise git may not have answered, and nobody knows
    except Exception:  # the question matters more than this
        return ""
    return WORDS[verdict]


def words_in(header, question):
    """Return what a question about a commit says about the review: by its kind, and by the lines of the hook."""
    said = [word for word, pattern in OWN_LINE.items() if pattern.search(question)]
    return {*said, *(word for word in header.lower().split()[1:2] if word in REVIEW)}


def untrue_review(event, kinds, questions):
    """Return what to correct in the questions about a commit, or an empty string.

    `kinds` has one entry for every question of the call, because the metadata has to name all of them.
    """
    about = [ONLY_COMMIT.fullmatch(kind) for kind in kinds]
    if not any(about):
        return ""
    try:
        import reviews

        session, here = common.session_of(event), reviews.toplevel(directory_of(event))
        word = review_word(session, here)
        # With `git -C` the commit can go to another worktree, where the session has had its work judged.
        others = reviews.roots(reviews.stored(session)) - {here, None} if word else ()
        true = {word, *(review_word(session, root) for root in others if os.path.isdir(root))}
    except Exception:  # an error must neither stop the dialog nor hide a credit that was found in it
        return ""
    said = [words_in(kind, text) for kind, text, asked in zip(kinds, questions, about) if asked]
    if not word or all(len(words) == 1 and words <= true for words in said):
        return ""
    names = [f"commit {word}" if asked else kind_name(kind) for kind, asked in zip(kinds, about)]
    meaning, line = REVIEW[word]
    return UNTRUE.format(meaning=meaning, source=", ".join(names), line=line)


# Without a name in the metadata only a header that is nothing but `Commit`: "Commit style" approves no commit.
ONLY_COMMIT = re.compile(r"[\W\d]*commit(?: (?:approved|changes|none))?[\W\d]*", re.IGNORECASE)


def kind_name(kind):
    found = dialogs.KINDS.match(kind)
    return found[1].lower() if found and found[1].lower() != "commit" else "other"


# --- One command that publishes something ---

SOMEWHERE = "in a directory that the command does not name"
NEEDS_REPOSITORY = ("commit", "push")


class Step:
    """A command whose texts are searched for credits. With a `kind` it also needs a yes of the user."""

    kind, headers = None, ()
    refused = ""  # why it is not to run, also with a yes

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
        if self.moved or self.words.guessed or not self.place["root"] and self.kind in NEEDS_REPOSITORY:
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
    on = "on"  # where the question says the commit goes, in front of the branch

    def __init__(self, words, repo, names, text, options):
        super().__init__(words, repo, names, [text])
        self.text, self.options, self.amend = text, options, options.has("amend")
        self.later = []  # its files that changed after the yes
        self.word = None  # what is true about the review, once somebody has asked

    def name(self):
        return self.text.text.partition("\n")[0]

    def named(self, seen):
        return stands(self.name(), seen) and (not self.amend or bool(re.search(r"amend", seen, re.IGNORECASE)))

    def covered(self, answer):
        if self.text.problem or "\n" in self.text.text and not self.text.seen(answer):
            return False
        self.later = [name for name in self.files() if self.is_later(name, answer)]
        return not self.later and self.is_reviewed_as_said(answer)

    def is_reviewed_as_said(self, answer):
        """Whether the user knew what the review says now. A verdict can come or go between the yes and the commit.

        A question that says nothing was asked outside of the repository or under an older version of this file.
        """
        word, said = self.review(), words_in(answer["header"], answer["question"])
        if not word:
            return True
        return said == {word} if said else word != "changes"

    def files(self):
        """Return the files that go into this commit, by their paths in the repository."""
        takes, only = self.taking()
        for words in self.earlier:
            takes += added(words, self.earlier)
        names, new = ("diff", "--name-only", "--no-renames", "-z"), ("ls-files", "-z", "--full-name", "--others")
        found = self.repo.items(*names, "--cached", "--", *only)
        for repo, paths, takes_new in takes:
            found += repo.items(*names, "--", *paths)
            found += repo.items(*new, "--exclude-standard", "--", *(paths or [":/"])) if takes_new else []
        return sorted(set(found))

    def taking(self):
        """Return what the command takes from the working tree, as `taken` does, and the paths that alone go in."""
        takes = taken(self.repo, self.options, ("a", "all"))
        return takes, takes[0][1] if takes and not self.options.has("i", "include") else []

    def is_later(self, name, answer):
        """Whether a file is not as it was when the user answered. Without a record of it its time has to tell."""
        import reviews

        path, key = os.path.join(self.place["root"], name), os.fsencode(name).decode("latin-1")
        if isinstance(answer.get("files"), dict) and not reviews.is_left_out(key):
            return answer["files"].get(key) != reviews.stamp(os.fsencode(path))
        return os.path.isfile(path) and changed(path) > answer["time"]

    def question(self):
        branch = self.place["branch"] or "a detached HEAD"
        where = f"{self.on} {branch}" if self.place["root"] else "in a new repository"
        where = SOMEWHERE if self.words.guessed else where
        what = "Amend the last commit" if self.amend else "Commit"
        text = self.text.cut(4000)
        end = f"\n\nChanged since your yes: {listed(self.later)}" if self.later else ""
        end += f"\n\n{REVIEW[self.review()][1]}" if self.review() else ""
        if self.text.problem:
            text = f"The message could not be read: {self.text.problem}." + (f"\n\n{text}" if text else "")
            return f"{what} {where}? {text}{end}"
        return f"{what} {where} with this message?\n\n{text or '(empty)'}{end}"

    def review(self):
        if self.word is None:
            self.word = "" if self.words.guessed else review_word(self.session, self.place["root"])
        return self.word


class StackCommit(Commit):
    """The commit of `gh stack add`, `glab stack save` or `glab stack amend`. Other files go into it than with git."""

    def __init__(self, words, repo, stack, text):
        super().__init__(words, repo, words.prefix, text, stack.options)
        self.amend, self.takes, self.paths = stack.amend, stack.takes, list(stack.paths)
        self.on = "on" if self.amend else "on top of"

    def files(self):
        return [] if self.takes == "nothing" else super().files()

    def taking(self):
        if self.takes == "staged":
            return [], []
        paths = [] if any("$" in path for path in self.paths) else self.paths
        return [(self.repo, paths, self.takes != "tracked")], []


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
        self.remote = self.remote or repo.usual_remote(current)
        self.targets = [current if target in ("HEAD", "@") else target for target in self.targets]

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
        return self.remote == self.repo.usual_remote(self.place["branch"])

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
        if self.verb in self.WORDS:
            # The subject of a merge is often the sentence that asks for it: "Merge pull request #12 from a/b"
            agreed = agreed_to(answer, self.texts if self.verb == "approve" else ())
            if not re.search(self.WORDS[self.verb], agreed, re.IGNORECASE):
                return False
        if self.options.has("admin") and not re.search(self.BYPASS, shown(answer), re.IGNORECASE):
            return False
        return is_here(self.where, self.repo, shown(answer)) and self.goes_into(squeezed(answer["question"]))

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


def is_here(where, repo, seen):
    """Whether this repository is the one of `origin`, or the question names the other one."""
    if not where:
        return True
    where, origin = address(where), address(repo.line("config", "--get", "remote.origin.url"))
    host, _, path = where.partition("/")
    if where in (origin, origin.partition("/")[2]):
        return True
    return stands(where, seen.lower()) or "." in host and stands(path, seen.lower())


# --- Everything else that others can see on GitHub and GitLab ---


class Public(Step):
    """A comment, a review, an issue, a release, a run of a workflow, or a request to the API that writes something.

    `verb` is what it does, `thing` what it does it to, and `target` the number or name of that thing. `texts` are pairs
    of a name and a `Text`, and `more` is what else the question shows, as pairs of an option and its value: a flag has
    the value None, and a word without an option the name "".
    """

    kind, same = "public change", ("root", "head")
    COMMENT = ("comment", "review", "reply", "post", "komentarz")
    # What the question begins with, the headers of the dialogs that can hold a yes to it, and what they have to say. A
    # comment needs no word, because the whole text is in the dialog.
    VERBS = {
        "comment": ("Comment on", COMMENT, ""),
        "request changes": ("Request changes on", COMMENT, r"\brequest\w* (?:\w+ )?changes|\bchanges request|\bzmian"),
        "approve": ("Approve", ("approve", *COMMENT), Request.WORDS["approve"]),
        "create": ("Create", ("create", "publish"), ""),
        "update": (
            "Update", ("update", "edit"), r"\bupdat|\bedit|\bchang|\badd|\bremov|\bset\b|\baktuali|\bzmie[nń]|\bdoda"
            r"|\bpublish|\bopublik",
        ),
        "close": ("Close", ("close",), r"\bclos|\bzam(?:kn|yk)"),
        "reopen": ("Reopen", ("reopen",), r"\bre-?open|\botw[oó]rz\w* ponownie|\bponownie otw"),
        "delete": ("Delete your last comment on", COMMENT, Push.DELETES),
        "run": (
            "Run", ("run", "rerun", "retry", "workflow", "pipeline", "ci", "job", "schedule"),
            r"\bre-?run|\brun|\bstart|\btrigger|\bretry|\buruch|\bpon[oó]w",
        ),
        "send": ("Send", ("send", "api", "request"), ""),
    }
    # By the first word of `thing`. A dialog about an issue has the header "Issue".
    HEADERS = {
        "pull": ("pull request", "pr"),
        "merge": ("merge request", "mr"),
        "issue": ("issue", "zgłoszenie"),
        "incident": ("incident", "issue"),
        "discussion": ("discussion",),
        "release": ("release", "wydanie"),
    }
    REQUESTS, ISSUES = r"prs?|mrs?|requests?", r"issues?|incidents?|zgłoszeni[ea]"
    STARTS = frozenset("run rerun start trigger retry uruchom".split())
    WITH_START = RECOMMENDED | frozenset("yes ok it this the a workflow pipeline job now tak to".split())
    LINES = re.compile(r"\blines?\b|\blini|\bwiersz", re.IGNORECASE)
    # How a dialog says what an option does. The name of any other flag has to stand there itself.
    FLAGS = {
        "delete": r"\bdelet|\busu", "branch": r"\bbranch|\bgałę|\bgałą", "draft": r"\bdraft|\bszkic",
        "edit": r"\bedit|\breplac|\bchang|\bzast|\bzmie", "last": r"\blast|\bostatni", "prerelease": r"\bpre-?release",
    }
    SHORT = {("pull", "d"): "delete-branch", ("release", "d"): "draft", ("release", "p"): "prerelease"}
    MOST_PARTS = 200  # texts and fields that are compared with a dialog
    UNSEEN = {"generate-notes", "notes-from-tag", "json"}  # a text that nobody has seen yet
    WAY = re.compile(r"(?P<add>\b(?:add|set|assign|doda|ustaw|przypis))|\b(?:remov|delet|unassign|unlabel|usu)", re.I)
    # Other words for the field of a text, and what the options are about
    ALSO = {
        "title": "title|tytuł|name|nazw", **dict.fromkeys(
            ("text", "body", "description", "message"), "body|text|description|message|notes|treś|opis|tekst"
        ),
    }
    NOUNS = {
        "label": r"\b(?:un)?label|\betykiet", "assignee": r"\b(?:un)?assign|\bprzypis", "milestone": r"\bmilestone",
        "reviewer": r"\breviewer|\brecenzent", "project": r"\bproject|\bprojek",
    }
    ON = r"\b(?:on|from|at|na|z|ze|dla|branch|ref|target|gałęzi|gałąź)\W+(?:(?:the|branch|ref|gałęzi|gałąź)\W+){0,2}"
    DRY = re.compile(r"\bdry[\s_-]?run|\bna próbę|\bpróbn")

    def __init__(self, words, repo, verb, thing, target="", texts=(), more=(), where="", draft=False, on_lines=False,
                 project=""):
        super().__init__(words, repo, texts=[text for _, text in texts])
        self.verb, self.thing, self.target, self.parts, self.more = verb, thing, target, list(texts), list(more)
        self.draft, self.on_lines, self.project = draft, on_lines, project
        link = re.match(r"(https?://.+?)/(?:-/)?(?:pull|merge_requests|issues|discussions)/\d", target)
        self.where = link[1] if link else where
        first, headers, self.word = self.VERBS[verb]
        self.first = first
        # Not for a comment: nobody who approves the text of a pull request means a comment with it
        self.headers = headers if verb in ("comment", "send") else headers + self.HEADERS.get(thing.split()[0], ())

    def numbers(self):
        """The numbers of issues or pull requests among the targets."""
        link = r".*/(?:pull|merge_requests|issues|discussions)/(\d+).*"
        targets = [re.sub(link, r"\1", one) for one in self.target.split()]
        return {one.lstrip("#!") for one in targets if re.fullmatch(r"[#!]?\d+", one)}

    def without_texts(self, seen, least=1):
        """What the dialog says besides the texts that go out, or only besides those of at least so many words."""
        for text in sorted((squeezed(text.text) for _, text in self.parts), key=len, reverse=True):
            seen = seen.replace(text, " ") if len(text.split()) >= least else seen
        return seen

    def named(self, seen):
        if len(self.parts) > self.MOST_PARTS:
            return False
        rest = self.without_texts(seen)
        if self.word and not re.search(self.word, rest, re.IGNORECASE):
            return False
        if self.verb == "send":
            return all(stands(part, seen) for part in self.target.split())
        if self.verb == "run":  # "Rerun run 5?"
            return all(re.search(rf"(?<![\w.]){re.escape(one)}(?!\w|\.\d)", seen) for one in self.target.split())
        numbers = self.numbers()
        if not numbers:
            return not self.target or all(stands(one, seen) for one in self.target.split())
        # The dialog about a comment can leave out where it goes, but it must not name another place
        return numbers <= self.mentioned(rest) or self.verb == "comment" and not self.mentioned(rest)

    def mentioned(self, seen, header=None):
        """Return the numbers in a text that belong to an issue or a pull request.

        With the header of the dialog only those that can be about this kind of thing. On GitHub both share their
        numbers. On GitLab #5 is an issue and !5 a merge request, but people write "MR #5" as well.
        """
        sign, nouns, links = "[#!]", f"{self.REQUESTS}|{self.ISSUES}|discussion", "pull|merge_requests|issues|discussions"
        if header is not None and self.words.program == "glab":
            of_request, of_issue = (
                begins(header, self.HEADERS[kind]) or bool(re.search(rf"\b(?:{nouns})\b", seen, re.IGNORECASE))
                for kind, nouns in (("merge", self.REQUESTS), ("issue", self.ISSUES))
            )
            if self.thing.startswith("merge"):
                sign, nouns, links = "[#!]" if of_request and not of_issue else "!", self.REQUESTS, "merge_requests"
            else:
                sign = r"(?<!\bmr )(?<!\brequest )#" if of_issue or not of_request else "(?!)"
                nouns, links = self.ISSUES, "issues"
        found = re.findall(rf"(?:{sign}|\b(?:{nouns})\s+[#!]?)(\d+)(?!\w|\.\d)", seen, re.IGNORECASE)
        return {*found, *re.findall(rf"/(?:{links})/(\d+)", seen)}

    def offered(self, answer):
        """Also "Run it", which is a detour in other dialogs, and the option to comment on lines, often the second."""
        if self.on_lines:
            label = answer["label"]
            return bool(self.LINES.search(label)) and not REFUSAL.match(label) and not INSTEAD.match(label)
        return self.verb == "run" and answer["first"] and says(answer["label"], self.STARTS, self.WITH_START)

    def covered(self, answer):
        if not all(text.seen(answer) for _, text in self.parts) or not self.shows_all(answer):
            return False
        if self.on_lines and not self.LINES.search(LEFT_OUT.sub(" ", answer["label"])):
            return False  # the texts in the question talk about lines too, so only the option tells
        if not self.is_meant(agreed_to(answer, self.texts), answer):
            return False
        if self.verb == "comment" and answer.get("went_to", self.goes_to) != self.goes_to:
            return False  # the dialog may not say where the comment goes, so the first place is the only one
        if self.thing == "release" and self.verb == "create" and not self.draft and re.search(r"\bdraft|\bszkic", shown(answer), re.I):
            return False
        return is_here(self.where, self.repo, shown(answer))

    def is_meant(self, agreed, answer):
        """Whether the dialog, without what it denies, still says what the command does, and to which thing."""
        if self.word and not re.search(self.word, agreed, re.IGNORECASE):
            return False
        if self.verb == "close" and re.search(self.VERBS["reopen"][2], agreed, re.IGNORECASE):
            return False  # "Reopen #5, which was closed by mistake?"
        if self.verb in ("send", "run"):
            return True
        nowhere = self.verb == "comment" and not self.mentioned(agreed)
        return nowhere or self.numbers() <= self.mentioned(agreed, answer["header"])

    def shows_all(self, answer):
        """Whether the dialog named every option, input and field with its value, and none that is missing now."""
        least = 3 if self.verb in ("send", "update") else 1
        seen = QUOTING.sub("", self.without_texts(shown(answer), least)).lower()
        agreed = LEFT_OUT.sub(" ", seen)
        if self.verb in ("update", "send") and not all(self.is_named(*part, answer, agreed) for part in self.parts):
            return False
        if not all(self.shows(name, value, seen, agreed) for name, value in self.more):
            return False
        return self.verb not in ("run", "send") or not self.lacks(agreed)

    def is_named(self, name, text, answer, seen):
        """Whether a short value stands next to the name of its field: "closed" can be the state and not the text."""
        value = squeezed(text.text)
        if len(value.split()) > 2 or not name:
            return True
        words = self.ALSO.get(name.lower())
        if not words:
            return is_pair(name, value, seen)
        alone = value in map(squeezed, answer["question"].split("\n"))  # on a line of its own
        value = re.escape(QUOTING.sub("", value).lower())
        return alone or bool(re.search(rf"\b(?:{words})\w*\b[^?;,]{{0,40}}?(?<!\w){value}(?!\w)", seen))

    def lacks(self, seen):
        """Whether the dialog named an input, a dry run or a branch that the command does not have."""
        fields = (f"{name}={text.text}" for name, text in self.parts)
        given = QUOTING.sub("", " ".join([*self.words, *fields])).lower()
        for name, value in PAIR.findall(seen):
            if not is_pair(name, value, given) and (value in ("true", "false") or not stands(value, given)):
                return True
        if self.DRY.search(seen) and not self.DRY.search(given):
            return True
        if self.thing not in ("the workflow", "a pipeline") or any(self.sort(name) == "ref" for name, _ in self.more):
            return False
        usual = self.repo.line("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").partition("/")[2]
        usual = usual if self.words.program == "gh" else self.place["branch"]
        named = set(re.findall(rf"{self.ON}([\w./-]*\w)", seen)) - {usual.lower()}
        places = [f"{place}/{branch}" for branch in sorted(named)[:200] for place in ("refs/heads", "refs/remotes/*")]
        return bool(places and self.repo.line("for-each-ref", "--count=1", "--format=%(refname)", *places))

    def sort(self, name):
        """What an option is about, or an empty string: "label" for `--add-label`, `--unlabel` and `-l`."""
        name = re.sub(r"^(?:add-|remove-|un(?=label))", "", name)
        if name in ("ref", "branch", "target") or self.verb == "run" and name in ("b", "r"):
            return "ref"
        if self.thing in ("issue", "incident"):
            name = {"l": "label", "u": "label", "a": "assignee", "m": "milestone"}.get(name, name)
        return name if name in self.NOUNS else ""

    def shows(self, name, value, seen, agreed):
        if value is None:
            name = self.SHORT.get((self.thing.split()[0], name), name)
            if name in ("y", "yes", "verify-tag"):
                return True
            if re.fullmatch(r"draft=(?:false|f|0)", name, re.IGNORECASE):
                return bool(re.search(r"\bpublish|\bopublik|\bdraft=false", agreed))
            if name in self.UNSEEN or "=" in name or len(name) == 1:
                return name not in self.UNSEEN and stands(f"{'-' if len(name) == 1 else '--'}{name}", agreed)
            stems = (self.FLAGS.get(part, rf"\b{re.escape(part[:5])}") for part in name.lower().split("-"))
            return all(re.search(stem, agreed) for stem in stems)
        key, sign, rest = value.partition("=") if "=" in value else value.partition(":")
        if sign and re.fullmatch(r"[\w.\[\]-]+", key) and "//" not in rest:
            return is_pair(key, rest, agreed)
        if not name:  # a file of a release, also with its label
            value = value.partition("#")[0] or value
            return any(self.stands_for(name, one, agreed) for one in (value, os.path.basename(value)))
        where = seen if re.match(NOT, value, re.IGNORECASE) else agreed
        return all(self.stands_for(name, one, where) for one in value.split(","))

    def stands_for(self, name, value, seen):
        """Whether this value stands in the text, as what the option means: "remove the label bug" adds no label."""
        sort, value = self.sort(name), squeezed(QUOTING.sub("", value)).lower()
        value = r"(?:@?me|you|mnie|ciebie)" if value == "@me" else re.escape(value.lstrip("@"))
        for found in re.finditer(rf"(?<![\w/-]){value}(?![\w/-]|\.\w)", seen) if value else ():
            before = re.split(r"[?!;]|\.\s", seen[: found.start()])[-1]
            if sort == "ref" and not re.search(rf"{self.ON}$", before):
                continue
            if sort and sort != "ref" and not re.match(rf"\W{{0,3}}{self.NOUNS[sort]}", seen[found.end() :]):
                nouns = [(at.start(), kind) for kind, noun in self.NOUNS.items() for at in re.finditer(noun, before)]
                if not nouns or max(nouns)[1] != sort:
                    continue
            ways = [way["add"] for way in self.WAY.finditer(before)] if self.verb == "update" else []
            removes = bool(ways) and not ways[-1]
            if removes == (self.verb == "update" and (name.startswith(("remove-", "un")) or name == "u")):
                return True
        return False

    @property
    def goes_to(self):
        return " ".join([self.verb, self.where or self.project, self.thing, self.target])

    @property
    def adds(self):
        """What stays the same when it is done again, if that would do it twice, or None.

        The options do not count: a second run of a workflow with another one is a second run too, and so is one by its
        name instead of its file. A second comment at the same place is one too many, also with a part of the text.
        """
        if self.verb in ("close", "reopen", "update"):
            return None
        if self.verb == "run":
            return self.verb, self.thing, " ".join(sorted(self.numbers()))
        place = "" if is_here(self.where, self.repo, "") else address(self.where) or self.project
        parts = {"create": self.parts[:1], "send": self.parts}.get(self.verb, ())
        texts = sorted((name, squeezed(text.text)) for name, text in parts)
        return self.verb, place, self.thing, self.target, *texts

    def question(self):
        first = " ".join(filter(None, (self.first, self.thing, self.which())))
        more = shlex.join(as_words(self.more))
        parts = [f"{first}{f' with `{more}`' if more else ''}?"]
        if self.where and self.where not in self.target:
            parts[0] += f" The repository is {self.where}."
        if self.project:
            parts[0] += f" The project has the id {self.project}."
        for name, text in self.parts:
            if text.problem:
                parts.append(f"The {name} could not be read: {text.problem}.")
            if text.text:
                parts.append(text.cut(1500) if name == "text" else f"{name.capitalize()}: {text.cut(1500)}")
        return "\n\n".join(parts)

    def which(self):
        if self.verb == "send":
            return self.target
        if not self.target:
            return "" if self.verb in ("create", "run") or self.thing.startswith("a ") else "of this branch"
        sign = "!" if self.thing.startswith("merge") else "#"
        return ", ".join(f"{sign}{one}" if one.isdigit() and self.verb != "run" else one for one in self.target.split())


QUOTING = re.compile(r"[`*\"„”“]|(?<!\w)'|'(?!\w)")  # of Markdown and around a value
# "dry_run=true", and with a colon only what looks like a value: "locked: true?", not "Note: the tests pass"
PAIR = re.compile(
    r"(?<![\w?&/.-])-{0,2}([a-z][\w.-]*)"
    r"(?:=(?=\w)|\s?[:=]\s(?=[\w./-]+(?:[,;?)]|\.?\s*$|\.\s|\s(?:and|i|oraz)\b)))([\w./-]*\w)"
)


def is_pair(name, value, seen):
    """Whether a field stands in the text next to its value: "bump=minor", "enforce_admins: true", "state to closed"."""
    seen, parts = QUOTING.sub("", seen), re.findall(r"[\w-]+", name.lower())
    is_list = name.endswith("[]") or bool(parts) and parts[-1].isdigit()
    parts = [part for part in parts if not part.isdigit()]
    if not parts:
        return stands(value.lower(), seen)
    names = [r"[\s_-]?".join(map(re.escape, re.split(r"[_-]+", part))) for part in parts]
    if not all(re.search(rf"(?<!\w){one}(?!\w)", seen) for one in names[:-1]):
        return False
    value = re.escape(squeezed(QUOTING.sub("", value)).lower())
    between = r"\W{0,4}(?:(?:is|to|as|of|na|set\W+to|set|ustawion\w+\W+na)\W{1,3})?"
    if is_list:  # "labels: bug, ui and docs"
        between += r"(?:[\w-]+(?:\s*,\s*|\s+(?:and|i|oraz)\s+)){0,9}"
    return bool(re.search(rf"(?<!\w){names[-1]}(?!\w){between}(?<![\w-]){value}(?![\w/-]|\.\w)", seen))


def as_words(more):
    """Return pairs of an option and its value as the words of a command."""
    dashed = ((f"{'--' if len(name) > 1 else '-'}{name}" if name else None, value) for name, value in more)
    return [word for pair in dashed for word in pair if word is not None]


# --- The other commands of a stack ---

# What a dialog has to say about what is done, and it has to say "stack" as well: "Merge pull request #42" is no yes to
# `gh stack merge 42`, which also merges those below. The verbs that are not here are always asked by the hook.
STACK_WORDS = {
    "merge": Request.WORDS["merge"],
    "unstack": r"\bunstack|\b(?:dissolv\w*|delet\w*|remov\w*|rozwiąż\w*|rozwiąz\w*|usu\w*)(?:\s+the)?\s+stack",
    "link": r"\blink|\bpołącz|\bpowiąż|\bdołącz",
}
METHODS = {"yes", "y", "merge", "squash", "rebase", "merge-method"}  # options that a dialog does not have to name
SPLIT = " in one step, and each needs its own yes of the user. "
GH_WAY = (
    "Run them as separate commands: `gh stack push`, then `gh pr create --base <branch below> --head <branch>` for each"
    " branch, then `gh stack link <numbers>`."
)
GLAB_WAY = (
    "Run them as separate commands: `git push -u origin <branch>` and `glab mr create --source-branch <branch>"
    " --target-branch <branch below>` for each new branch, then `glab stack sync --skip-mr-creation`. glab does not"
    " track a merge request made with `glab mr create`, so later syncs need `--skip-mr-creation` too."
)
LEASED = "It overwrites all branches of the stack on the remote, unless someone has pushed there since the last fetch."


class StackStep(Step):
    """A command of `gh stack` or `glab stack` that is no commit and does not only read or change what is here."""

    same = ("root", "head")
    adds = None  # for `Public.kind`: no yes is used up

    def __init__(self, words, repo, stack, where=""):
        super().__init__(words, repo)
        self.stack, self.command = stack, f"`{stack.tool} stack {stack.verb}`"
        self.kind = {"push": "push", "unknown": Public.kind, "alias": Public.kind}.get(stack.effect, "pull request")
        self.headers = (*Request.headers, stack.verb, "stack")
        self.where = stack.options.value("R", "repo") or where
        self.args = stack.options.args + (stack.options.paths or [])
        branches = [arg for arg in self.args if self.is_branch(arg)] if stack.effect == "link" else []
        if branches:
            self.refused = (
                f"{self.command} with a branch pushes it and opens its pull request{SPLIT}"
                f"{listed(f'`{name}`' for name in branches)} counts as a branch here. Write the numbers of pull"
                f" requests out as numbers. For branches: {GH_WAY}"
            )
        elif stack.effect == "both":
            noun, way = ("merge", GLAB_WAY) if stack.tool == "glab" else ("pull", GH_WAY)
            self.refused = f"{self.command} pushes the branches and opens their {noun} requests{SPLIT}{way}"

    def is_branch(self, arg):
        """Whether `gh stack link` takes this for a branch, which it pushes, and not for a pull request."""
        if re.match(r"https?://", arg):
            return False
        return not arg.isdigit() or bool(self.repo.line("rev-parse", "--verify", "--quiet", f"refs/heads/{arg}"))

    def approval(self, answers):
        """A dialog cannot be matched to the branches, so only one that names every number can hold a yes."""
        numbers_only = self.args and all(arg.isdigit() for arg in self.args)
        others = {name for name in self.stack.options.flags if "=" not in name} - METHODS
        if self.stack.verb not in STACK_WORDS or not numbers_only or others or self.where:
            return None
        return super().approval(answers)

    def named(self, seen):
        words = [r"\b(?:un)?stack", STACK_WORDS[self.stack.verb]]
        words += [rf"(?:#|\b(?:prs?|request|stack)\s+#?){number}(?!\w|\.\d)" for number in self.args]
        return all(re.search(word, seen, re.IGNORECASE) for word in words)

    def covered(self, answer):
        return self.named(agreed_to(answer))

    def question(self):
        text = self.asks()
        remote = self.stack.options.value("remote")
        text += f" The remote is {remote}." if remote else ""
        if self.where:
            text += f" The repository is {self.where}."
        elif self.words.guessed:
            text += " The command does not name the directory it runs in."
        return text

    def asks(self):
        """Return the question without where the command goes."""
        stack = self.stack
        which = ", ".join(f"#{arg}" if arg.isdigit() else arg for arg in self.args)
        if stack.effect == "push" and stack.tool == "glab":
            return (
                "Sync the stack? It rebases its branches first, pushes them and can change the target branches of the"
                f" merge requests. {LEASED} It also deletes the local branches of merged merge requests."
            )
        if stack.verb == "push":
            return f"Push all branches of the stack? {LEASED}"
        if stack.verb == "sync":
            prune = " `--prune` also deletes the local branches of merged pull requests."
            return (
                "Sync the stack? It rebases its branches first, pushes them and updates the stack on GitHub."
                f" {LEASED}{prune if stack.options.has('prune') else ''}"
            )
        if stack.verb == "merge":
            if not which:
                return "Merge the whole stack of this branch?"
            lead = "The command does not show which of the two a number is" if which.startswith("#") else "What goes in"
            return (
                f"Merge stack or pull request {which}? {lead}: a stack is merged whole, a pull request together with"
                " all below it."
            )
        if stack.verb == "unstack":
            name = f"stack {which}" if which else "the stack of this branch"
            return f"Delete {name} on GitHub? The pull requests stay."
        if stack.verb == "link":
            ready = " `--open` marks them as ready for review."
            return (
                f"Link {which or 'these'} into a stack? A number can be that of a stack or of a pull request, and the"
                " command does not show which: when the first one is a stack, the others are added to it. It changes"
                f" the base branches of pull requests that do not fit.{ready if stack.options.has('open') else ''}"
            )
        if stack.verb == "reorder":
            return (
                "Reorder the stack? It changes the order of its branches and the target branches of its merge requests."
            )
        if stack.effect == "alias":
            return (
                f"Create the short name `{self.args[0] if self.args else 'gs'}` for `gh stack`? Commands run through it"
                " get past the questions of this hook."
            )
        return (
            f"{self.command} is not a command that this hook knows, so what it changes cannot be told. It may push or"
            " change pull requests. Run it?"
        )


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
        "release upload": "",
    },
    "glab": {
        "mr create": "tdaHlmisb",
        "mr update": "tdalmu",
        "mr merge": "m",
        "mr approve": "s",
        "mr note": "m",
        "mr close": "",
        "mr reopen": "",
        "issue create": "tdalmesw",
        "issue update": "tdalmuw",
        "issue note": "m",
        "issue close": "",
        "issue reopen": "",
        "incident note": "m",
        "incident close": "",
        "incident reopen": "",
        "release create": "amnNFrDT",
        "release upload": "a",
    },
}
# What starts a workflow or a pipeline, with the same kind of options
RUNS = {
    "gh": {"workflow run": "rfF", "run rerun": "j"},
    "glab": {
        **dict.fromkeys((f"{group} {verb}" for group in ("ci", "pipe", "pipeline") for verb in ("run", "create")), "bif"),
        **dict.fromkeys((f"{group} run-trig" for group in ("ci", "pipe", "pipeline")), "bit"),
        **dict.fromkeys((f"{group} {verb}" for group in ("ci", "pipe", "pipeline") for verb in ("trigger", "retry")), "bp"),
        "schedule run": "",
    },
}
ALIASES = {"new": "create", "for": "create", "accept": "merge", "open": "reopen"}
THINGS = {"pr": "pull request", "mr": "merge request"}
# Of `glab mr note <verb>`. The rest changes notes that are there already.
NOTES = ("create", "update", "delete", "publish", "resolve", "reopen", "list")
HIDDEN = ("t", "token")  # of `glab ci run-trig`, not to be shown
REPOSITORY = {"gh": "GH_REPO", "glab": "GITLAB_REPO"}  # variables that stand for `-R`
LONG = (
    "title body body-file subject notes notes-file description description-file message squash-message name tag-message"
    " base head repo template recover attach assignee label milestone project reviewer author-email match-head-commit"
    " target target-branch source-branch related-issue sha ref unlabel add-assignee add-label add-project add-reviewer"
    " remove-assignee remove-label remove-project remove-reviewer discussion-category notes-start-tag assets-links"
    " package-name released-at due-date epic link-type linked-issues linked-mr time-estimate time-spent weight type"
    " category tag parent file line old-line reply comment-id duplicate-of blocked-by blocking add-blocked-by"
    " add-blocking add-sub-issue remove-blocked-by remove-blocking remove-sub-issue job branch input variables"
    " variables-env variables-file variables-from field raw-field pipeline-id token resolve unresolve"
).split()
API = ("f", "F", "field", "raw-field", "H", "header", "X", "method", "q", "jq", "t", "template", "p", "preview")
API += ("input", "hostname", "cache", "R", "repo", "form", "output")
READS_ONLY = ("GET", "HEAD", "OPTIONS")
# These only turn a text into HTML or check a file, although it is sent with POST
CHECKS_ONLY = re.compile(r"/?(?:api/v\d/)?(?:markdown(?:/raw)?|(?:projects/[^/]+/)?ci/lint)/?")
# A new comment or review, with the repository and the number
COMMENTS = re.compile(
    r"/?(?:repos/(?P<repo>[^/]+/[^/]+)/(?P<group>pulls|issues)/(?P<number>\d+)/(?:reviews|comments(?:/\d+/replies)?)"
    r"|(?:api/v4/)?projects/(?P<project>[^/]+)/(?P<of>merge_requests|issues)/(?P<iid>\d+)"
    r"/(?:notes|discussions(?:/\w+/notes)?))/?"
)
EVENTS = {"APPROVE": "approve", "REQUEST_CHANGES": "request changes"}  # of a review
MUTATION = re.compile(r"(?:^|[\s}])mutation\b\s*\w*\s*[({@]")
NOT_CODE = re.compile(r'"""(?:.*?)"""|"(?:[^"\\\n]|\\.)*"|#[^\n]*', re.DOTALL)  # strings and comments of GraphQL


def step_of(words, earlier):
    """Return the `Step` of a command, or None if it publishes nothing."""
    if words.program == "git":
        return git_step(words, earlier)
    stack = stacks.read(words)
    if stack:
        return stack_step(words, stack, earlier)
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


def stack_step(words, stack, earlier):
    """Return the `Step` of a command of `gh stack` or `glab stack`, or None if it publishes nothing."""
    if stack.effect == "local":
        return None
    if stack.effect != "commit":
        where = environment(words, earlier).get(REPOSITORY[stack.tool], "")
        return StackStep(words, Repo(words.directory), stack, where)
    text = Text(problem="it would be written in an editor")
    if stack.message:
        text = Text.read(argument, stack.message, words, earlier)
    return StackCommit(words, Repo(words.directory), stack, text)


def host_step(words, earlier):
    tool, args, skipped = words.program, words[1:], []
    if "--help" in args or "-h" in args:
        return None
    group = next_name(args, skipped)
    if group == "api":
        return api_step(words, args, earlier)
    verb = next_name(args, skipped)
    verb = ALIASES.get(verb, verb)
    if f"{group} {verb}" in RUNS[tool]:
        return run_step(words, skipped + args, f"{group} {verb}", environment(words, earlier).get(REPOSITORY[tool], ""))
    if f"{group} {verb}" in ("mr comment", "issue comment") and tool == "glab":
        verb = "note"
    valued = HOSTS[tool].get(f"{group} {verb}")
    if valued is None:
        return None
    valued = {*valued, "R", *LONG}
    switched_off = [word for word in skipped + args if is_switched_off(word, valued)]
    args = [word for word in skipped + args if word not in switched_off]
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
    texts = [(name, text) for name, text in (("title", title), ("text", body)) if text]
    if options.has("web") or tool == "gh" and options.has("w"):
        return Step(words, None, texts=[text for _, text in texts])  # the user sends it in the browser
    args, notes = options.args + (options.paths or []), ""
    if f"{group} {verb}" == "mr note" and args[:1] and args[0] in NOTES:
        notes, *args = args
        if notes == "list":
            return None
        verb = {"create": "comment", "delete": "delete"}.get(notes, "update")
    thing = THINGS.get(group, group)
    shown_already = (*titles, *bodies, "F", "body-file", "notes-file", "description-file")
    if verb in ("comment", "note"):
        verb = "delete" if options.has("delete-last") else "comment"
    elif verb == "review":
        verb = "request changes" if options.has("r", "request-changes") else "comment"
        shown_already += ("c", "comment", "r", "request-changes")
    elif verb == "revert":
        verb, thing = "create", "pull request that reverts"
    elif verb in ("edit", "upload"):
        verb = "update"
    more = [] if notes not in ("", "create") else rest(options, shown_already)
    if group == "release":
        args, more = args[:1], [*(("", word) for word in args[1:]), *more]
        if verb == "update":  # `--draft=false` publishes it
            more += [(word[2:], None) for word in switched_off]
    elif notes not in ("", "create"):
        thing, args, more = "a comment on a merge request", [], [("", word) for word in (notes, *args)]
    where = options.value("R", "repo") or environment(words, earlier).get(REPOSITORY[tool], "")
    draft = options.has("d", "draft") and tool == "gh"
    return Public(words, Repo(words.directory), verb, thing, " ".join(args), texts, more, where, draft)


def rest(options, known):
    """Return the options that the question does not show in another way, as pairs of a name and a value or None."""
    known = {*known, "R", "repo"}
    given = [(name, value) for name, value in options.given if name not in known]
    valued = {name for name, _ in options.given}
    flags = (name for name in sorted(options.flags) if "=" not in name and name not in valued | known)
    return given + [(name, None) for name in flags]


def run_step(words, args, name, where):
    """Return the step of a command that starts a workflow or a pipeline."""
    options = Options(args, values=(*RUNS[words.program][name], "R", *LONG))
    group, _, verb = name.partition(" ")
    thing = {"workflow": "the workflow", "run": "the run", "schedule": "the schedule"}.get(group, "a pipeline")
    thing = "the job" if verb in ("trigger", "retry") else thing
    more = rest(options, HIDDEN if verb == "run-trig" else ())
    where = options.value("R", "repo") or where
    step = Public(words, Repo(words.directory), "run", thing, " ".join(options.args), more=more, where=where)
    step.first = "Rerun" if verb in ("rerun", "retry") else step.first
    return step


def fields_of(options, words, earlier):
    """Return [(name, Text)] for what a request to the API sends, also from the strings in a JSON file."""
    found = []
    for name, value in options.given:
        if name in ("f", "F", "field", "raw-field", "form"):
            key, _, text = value.partition("=")
            if text.startswith("@") and name not in ("f", "raw-field"):
                found.append((key, Text.read(from_file, text[1:], words, earlier)))
            else:
                found.append((key, Text.read(argument, text, words, earlier)))
    if options.value("input") is not None:
        body = Text.read(from_file, options.value("input"), words, earlier)
        try:
            content = None if body.problem else json.loads(body.text)
        except (ValueError, RecursionError):
            content = None
        if isinstance(content, dict):
            found += [(name, Text(text)) for name, text in leaves(content)]
        else:
            found.append(("text", body))
    return found


def leaves(value, name=""):
    """Yield (path, text) for every value in a JSON document: ("comments.0.body", "...")."""
    if isinstance(value, (dict, list)):
        for key, item in value.items() if isinstance(value, dict) else enumerate(value):
            yield from leaves(item, f"{name}.{key}" if name else str(key))
    elif value is not None:
        yield name, value if isinstance(value, str) else json.dumps(value)


def api_step(words, args, earlier):
    """Return the step of `gh api` or `glab api`. One that only reads is searched for nothing but credits."""
    options = Options(args, values=API)
    fields = fields_of(options, words, earlier)
    method = (options.value("X", "method") or ("POST" if fields else "GET")).upper()
    endpoint = options.args[0] if options.args else ""
    path = re.sub(r"^https?://[^/]+/|\?.*", "", endpoint)
    texts = [text for _, text in fields]
    if method in READS_ONLY or method == "POST" and CHECKS_ONLY.fullmatch(path) or is_query(path, fields):
        return Step(words, None, texts=texts)
    repo = Repo(words.directory)
    where = environment(words, earlier).get(REPOSITORY[words.program], "")
    found = COMMENTS.fullmatch(path) if method == "POST" else None
    if found:
        is_request = (found["group"] or found["of"]) != "issues"
        thing = "issue" if not is_request else "pull request" if found["group"] else "merge request"
        named = (found["repo"] or found["project"]).replace("%2F", "/").replace("%2f", "/")
        # `{owner}/{repo}` and `:fullpath` are the repository here. Which one a number means is not known, so the yes
        # is bound to that number.
        project = named if named.isdigit() else ""
        where = where if re.search(r"[{:]", named) or named.isdigit() else named
        event = next((text.text for name, text in fields if name == "event"), "")
        bodies = [("text", text) for name, text in fields if name == "body" or not name]
        on_lines = [("on a line", text) for name, text in fields if re.fullmatch(r"comments\W.*\bbody\W*", name)]
        if all(text.problem == "" for text in texts) and (bodies or on_lines):
            more = [("", f"{name}={text}") for name, text in fields if name not in ("body", "event", "commit_id")]
            more = [] if on_lines else more
            return Public(
                words, repo, EVENTS.get(event, "comment"), thing, found["number"] or found["iid"], bodies + on_lines,
                more, where, on_lines=bool(on_lines), project=project,
            )
    site = "GitHub" if words.program == "gh" else "GitLab"
    return Public(words, repo, "send", f"to {site}:", f"{method} {endpoint}".strip(), fields, where=where)


def is_query(path, fields):
    """Whether this only asks GraphQL for something. What cannot be read may change something."""
    if path.strip("/") not in ("graphql", "api/graphql"):
        return False
    query = next((text for name, text in fields if name == "query"), None)
    return bool(query and query.text and not query.problem and not MUTATION.search(NOT_CODE.sub(" ", query.text)))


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

UNATTENDED = "Nothing is committed, pushed or published during this run. Report that the work is ready."
SEPARATE = "Commit, push and pull request each need their own yes of the user. Run them as separate commands."
NOT_READ = "A part of this command could not be read, and it seems to commit, push or change something on GitHub or"
NOT_READ += " GitLab. Run it?"
MOST = 5  # public changes that one question shows
# `$(<file)` does the same as `$(cat file)`, but the parser drops a command that has no name. A message that only talks
# about it is changed too, and leads to one question more.
SHORT_CAT = re.compile(r"""\$\(\s*<\s*("[^"`]*"|'[^']*'|[^\s"'`;&|<>()]+)\s*\)""")
# The headers of dialogs that show a text for approval. Others may talk about a credit, such as one about the settings.
SHOWS_TEXT = (*Commit.headers, "tag", "release", "issue", *Public.COMMENT, *Request.headers, *Request.WORDS)


def judge(event):
    call, tool = event.get("tool_input"), event.get("tool_name")
    if common.is_off("attribution") and common.is_off("confirm"):
        return None
    if not isinstance(call, dict):
        return None
    if tool == "AskUserQuestion":
        return judge_dialog(event, call)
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


def judge_dialog(event, call):
    questions = call.get("questions") if isinstance(call.get("questions"), list) else []
    asked = [(kind, one) for kind, one in zip(dialogs.headers(call), questions) if isinstance(one, dict)]
    found = []
    if not common.is_off("attribution"):
        texts = [question for kind, question in asked if begins(kind, SHOWS_TEXT)]
        line = next(filter(None, map(credit, strings(texts))), "")
        found += [REFUSED.format(line=line, again="ask again, also with a corrected file")] if line else []
    if not common.is_off("confirm"):
        texts = [str(question.get("question") or "") for _, question in asked]
        found += filter(None, [untrue_review(event, [kind for kind, _ in asked], texts)])
    return [("deny", reason) for reason in found] or None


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
                step.moved = step.kind not in (None, Public.kind) and any(moves(before, earlier) for before in earlier)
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
    refused = [("deny", step.refused) for step in steps if step.refused]
    if refused:  # they name the way that is open, so no `common.STOP`
        return refused
    also = dict(step.also for step in steps if step.also)
    if len({step.kind for step in steps} - {Public.kind} | set(also)) > 1:
        both = "".join(f" {option} does two of them at once, so leave it out." for option in also.values())
        return [("deny", SEPARATE + both)]
    answers, decisions, more, added = answers_of(event), [], 0, set()
    only = len(steps) == 1 and is_alone(steps[0], earlier, command)
    this = event.get("tool_use_id") if only and isinstance(event.get("tool_use_id"), str) else ""
    for step in steps:
        answer = step.approval(answers) if answers or step.kind != Public.kind else None
        if step.kind == Public.kind and step.adds:
            again = step.words.repeats or step.adds in added
            added.add(step.adds)
            if answer and (again or not (event.get("denied") or use(event, answer, step.adds, this))):
                answer = None  # one yes is for one issue, and not for one in every round or in a later call
        if not answer:
            more += step.kind == Public.kind
            if step.kind != Public.kind or more <= MOST:
                decisions.append(("ask", step.reason()))
            continue
        bound = {"went_to": step.goes_to} if step.kind == Public.kind else {}
        answer.update(bound)
        if answer["cwd"]:  # from now on it is about this repository and no other
            bound.update(cwd="", **{key: step.place[key] for key in ("root", "branch", "head", "shared")})
        if bound:
            complete(event, answer, **bound)
    if more > MOST:
        decisions.append(("ask", f"And {more - MOST} more changes of this kind."))
    if unread:
        decisions.append(("ask", NOT_READ))
    if decisions:
        return decisions
    alone = only and not call.get("dangerouslyDisableSandbox")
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
    stack = stacks.read(words)
    if stack:
        return stack.moves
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
