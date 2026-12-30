"""Keeps the verdicts on plans and on finished work, and asks for the one that is missing.

Whoever wrote a plan or a change does not judge it. Two agents judge a plan, one judges the work, and each answers with
a line `VERDICT: approve` or `VERDICT: revise`. Only the hooks below write what is kept in the data directory:
  reviews/plans.json      the verdicts on a plan, by its contract, see plan.py: ticks and Notes leave them valid
  reviews/<session>.json  the run of a skill, the plans edited, the verdict on the work, and what was already said

  SubagentStop, SubagentHandback   store the verdict
  UserPromptExpansion, Skill       start a run of develop, plan or submit
  Edit, Write, tools of an IDE     remember an edited plan, and that Claude has changed files
  Bash, Monitor, Interrupt         the same for the files that a command changes, also one that an IDE runs. loop.py
                                   passes these on
  Agent                            keep the state of the files in which the reviewer of the work starts
  Edit, Write, before they run     refuse a `Base:` line, with which the work begins, in a plan that nobody judged
  Stop                             tell Claude once, then the user once, that a review is missing or its blockers are
                                   open, one turn later if a command still runs in the background, and send a question
                                   in plain text back
  SessionStart, SessionEnd         name the work that an earlier session left here without an approval
  Workflow                         refuse a run of develop-flow from a plan that nobody judged, ask before any other of
                                   it, and keep the state of the files in which a review of own work starts

A verdict on the work belongs to the content of the changed files. Any later edit makes it worthless, and a commit of
these files does not. It is about the state in which the reviewer started, also when something changes meanwhile. The run
goes on after an approval until its files are committed, because a later edit needs a review again. What the user or a
server changes needs none, so nobody is reminded of it.
Files that git does not track in a directory for output, such as coverage/, are no part of the work, unless Claude wrote
them with a tool or somebody stages them. So a script that a command puts into build/ is overlooked.
loop.py uses `plan_gap`, `chose`, `goes_on` and `work_verdict`, and approvals.py the last one.
"""

import hashlib
import json
import os
import re
import stat
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import common

PLAN_REVIEWERS = ("toolkit:plan-repo-reviewer", "toolkit:plan-request-reviewer")
WORK_REVIEWER = "toolkit:reviewer"
DEVELOP, PLAN, SUBMIT = "toolkit:develop", "toolkit:plan", "toolkit:submit"
SKILLS = {DEVELOP: 5, PLAN: 1, SUBMIT: 1}  # turns without any work after which the run of the skill is over
FLOW, REVIEW_FLOW = "toolkit:develop-flow", "toolkit:pr-review-flow"
WORK_TREE = "work tree"  # what the review of a local change has as its `head`
ROUNDS = 2  # of the review of one piece of work, as the skill says
SENT = 3  # times that one turn can be sent on
GUESSES = 3  # times in one run that a command counts as the one that changed the files
MOST_FILES = 2000  # that a run remembers as changed by Claude
KEPT = 200  # plans with verdicts, plans edited in one session, and also things said in it
FORGOTTEN = 30  # days after which the state of a session is deleted
MOST_SESSIONS = 50  # of which the state is read to find what another session has left
AT_WORK = 2 * 3600  # seconds in which another session without an end may still be at work
LARGE = 5_000_000  # bytes, of a larger file only size and time count
GIT_TIMEOUT = 8
UNBORN = "(initial)"  # what git calls the commit of a branch that has none yet

VERDICT = re.compile(r"^[^\w\n]{0,20}VERDICT[^\w\n]{1,20}(approve|revise)d?\b(?!\s*[|/])", re.IGNORECASE | re.MULTILINE)
PLAN_LINE = re.compile(r"^[^\w\n]{0,20}PLAN[^\w\n]{0,5}:(.*)$", re.IGNORECASE | re.MULTILINE)
PLAN_START = re.compile(r"^[\s*`\"'<\[(@]*(?:file://)?|\]\(<?|[`\"'>(@]\s*")
PLAN_END = re.compile(r"\.md\b", re.IGNORECASE)
PLAN_SHAPE = (re.compile(rb"^#+\s+Acceptance criteria", re.I | re.M), re.compile(rb"^#+\s+Steps\b", re.I | re.M))
FLOW_FILE = re.compile(r"(?:.*[/\\])?([\w-]+?)(?:-wf_[\w-]+)?\.js")
FLOW_NAME = re.compile(r"\bname\s*:\s*[\"'`]([\w-]+)[\"'`]")

CODE = re.compile(r"(```|~~~).*?(?:\1|\Z)|`[^`\n]*`", re.DOTALL)
ADDRESS = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
BULLET = re.compile(r"\s*(?:[-*+•]|\(?(?:\d{1,2}|[A-Za-z])[.)])\s+\S")
QUESTION = re.compile(r"[?\uff1f][^\w\n.]*(?:\([^()\n]*\)[^\w\n]*)?\Z")

# The words with which a user takes a plan as it is. "Fix the blockers" as the first option is no acceptance.
ACCEPTANCE = re.compile(
    r"\W*(?:(?:yes|ok|okay|tak|ja|oui|sí|si|i|we)\W+)*(?:accept|accett|acept|aceit|akcept|zaakcept|akzept|przyjm|"
    r"zatwierdź|annehm|hinnehm|aanvaard|přijm|přijím|прийн|прийм|take\b.{0,30}\bas\b)"
    r"(?!.*\b(?:and|then|i)\s+(?:fix|correct|repair|popraw|napraw))",
    re.IGNORECASE,
)
AGAINST = re.compile(
    r"\b(?:unlike|not|no|without|instead|than|never|bez|nie|zamiast|niż|ohne|nicht|kein\w*|statt|sans|pas|sin|senza|non"
    r"|sem|não|zonder|niet|geen|ne|без|не|замість)\b",
    re.IGNORECASE,
)

# Commands that change no file of the repository, unless they write their output to one
HARMLESS = frozenset(
    ": [ cat cd cut date df diff du echo export false file find gh git glab grep head jq less ls printf ps pwd read rg "
    "sleep sort stat tail test tr tree true type uniq wait wc which".split()
)
GIT_EDITS = ("am", "apply", "cherry-pick", "merge", "mv", "pull", "revert", "rm", "stash")
# Tools that can change files without naming them. All but the first two belong to an IDE.
COMMANDS = ("Bash", "Monitor", "execute_terminal_command", "execute_tool")
COMMANDS += ("invoke_ide_action", "execute_run_configuration", "build_project")
# Directories for what programs write. In some projects they hold source code, see `look`.
OUTPUT = frozenset("dist build out coverage target .cache htmlcov test-results playwright-report .nyc_output".split())

# Headers of the dialogs about the work, as the skills write them: before it starts, and when it has stopped
MODE, START = ("mode",), ("start",)
STARTING = (*MODE, *START, "next", "plan")
STOPPED = ("step", "check", "blocker")
# What ends the work under any header. A bare no, leave, change or skip can be about a detail: "No, only the status".
ENDS = re.compile(
    r"\A\W*(?:stop|cancel|abort|wait|later|talk|not (?:yet|now)|anuluj|przerwij|wstrzymaj|później|jeszcze nie|nie teraz"
    r"|rozmawiajmy|porozmawiajmy|omów(?:my)?|zatrzymaj|zakończ|stopp|abbrechen|später|arrêter|plus tard|parar|cancelar"
    r"|annulla|annuleren|zrušit|скасувати)\b|\btakes?\s+(?:it\s+)?(?:over|from here)\b|\bprzejm",
    re.IGNORECASE,
)
# What lets a stopped loop go on. After any other words, such as "I'll fix it myself", the hook asks.
ONWARD = re.compile(
    r"\W*(?:yes|ok|okay|done|skip|try|retry|again|repeat|one more|tak|gotowe|zrobione|pomiń|spróbuj|ponów"
    r"|jeszcze raz)\b",
    re.IGNORECASE,
)


# --- Files ---

NUMBER = (int, float)
JUDGED = {"verdict": str, "time": NUMBER}
WORK = {**JUDGED, "head": str, "files": dict}
RUN = {"skill": str, "started": NUMBER, "root": str, "common": str, "head": str, "files": dict}
AT_REVIEW = {"time": NUMBER, "root": str, "head": str, "files": dict}


def has_form(value, form):
    return isinstance(value, dict) and all(isinstance(value.get(key), kind) for key, kind in form.items())


def sound(name, content):
    """Drop what does not have the form that these hooks write. A damaged entry would stop them at every event."""
    if name == "plans":
        return {
            contract: {
                who: found
                for who, found in entry.items()
                if (isinstance(found, NUMBER) if who == "accepted" else has_form(found, JUDGED))
            }
            for contract, entry in content.items()
            if isinstance(entry, dict)
        }

    def fits(key, value):
        if key == "run":
            return (
                has_form(value, RUN)
                and value["skill"] in SKILLS
                and all(isinstance(value.get(name) or {}, dict) for name in ("before", "first", "left", "guest"))
                and isinstance(value.get("touched") or [], list)
            )
        if key == "work":
            return has_form(value, WORK) and isinstance(value.get("root", ""), str)
        if key == "approved":
            return isinstance(value, dict)
        if key == "at_review":
            return has_form(value, AT_REVIEW) and isinstance(value.get("revised", 0), int)
        if key == "ended":
            return isinstance(value, NUMBER)
        if key == "sent":
            return isinstance(value, int)
        return isinstance(value, list) and all(isinstance(item, str) for item in value)

    return {key: value for key, value in content.items() if fits(key, value)}


@contextmanager
def ledger(name):
    """Give the content of reviews/<name>.json for a change that no other hook can disturb."""
    folder = common.data_folder("reviews")
    path = os.path.join(folder, f"{name}.json")
    with common.locked(folder):
        content = sound(name, common.load(path, {}))
        before = json.dumps(content)
        yield content
        if json.dumps(content) == before:
            return
        if not os.path.exists(path):
            common.remove_old(folder, ".json", FORGOTTEN, keep=("plans.json",))
        common.save(path, content)


def stored(name):
    folder = common.data_folder("reviews")
    return sound(name, common.load(os.path.join(folder, f"{name}.json"), {})) if folder and name else {}


def git(directory, *args):
    """Return the output as bytes, or None if git failed or took too long."""
    options = ("--no-optional-locks", "-c", "core.fsmonitor=false")
    try:
        done = subprocess.run(
            ["git", *options, *args],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=common.time_left(GIT_TIMEOUT),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def repository(directory):
    """Return the root of the working tree, and the directory that all worktrees of the repository share."""
    directory = directory or os.getcwd()
    output = git(directory, "rev-parse", "--show-toplevel", "--git-common-dir")
    if not output:
        return "", ""
    root, shared = os.fsdecode(output).rstrip("\n").rsplit("\n", 1)
    return os.path.realpath(root), os.path.realpath(os.path.join(directory, shared))


def toplevel(directory):
    """Return the root of the repository, or an empty string outside of one."""
    return repository(directory)[0]


# --- The plan ---


def read_plan(path):
    """Return the plan, or None if it cannot be read."""
    import plan as plans

    folder = os.path.dirname(path)
    try:  # the file of plan mode lies outside of the repository
        return plans.read(path, toplevel(folder) or toplevel(common.project({})) or folder)
    except (OSError, UnicodeError):
        return None


def looks_like_plan(content):
    return all(heading.search(content) for heading in PLAN_SHAPE)


def judged(contract, session, path):
    """Return what keeps this version of the plan from being carried out: "", "missing" or "revise", and by whom."""
    verdicts = stored("plans").get(contract, {})
    absent = [agent for agent in PLAN_REVIEWERS if agent not in verdicts]
    if absent:
        return "missing", absent
    against = [agent for agent in PLAN_REVIEWERS if verdicts[agent]["verdict"] != "approve"]
    if not against:
        return "", []
    last = max(verdicts[agent]["time"] for agent in against)
    if verdicts.get("accepted", 0) > last:
        return "", []
    if accepted_since(last, session, path):
        with ledger("plans") as plans:  # the answer is known only in this session, and the work may go on in another
            plans.setdefault(contract, verdicts)["accepted"] = time.time()
        return "", []
    return "revise", against


def answers(session):
    """Return what the user chose in the dialogs of this session, the oldest first."""
    import approvals

    return approvals.answers_of(session or "")


def accepted_since(moment, session, path):
    """Whether the user was asked about the blockers of this plan after the verdict, and took them as they are."""
    import approvals

    named, words = [os.path.basename(path)], (("plan", "blockers"), ACCEPTANCE)
    return approvals.yes(session or "", words[0], named, since=moment, label=words[1]) or approvals.yes(
        session or "", ("plan open accept",), named, since=moment  # so that no language is left out
    )


ACCEPT = (
    "show the user the blockers word for word and ask with AskUserQuestion whether they accept them, with the header "
    "`Plan open`, the path of the plan in the question, and accepting them as the first option, all in the language of the "
    "conversation, and with `toolkit: plan open accept` in `metadata.source`"
)


def plan_gap(contract, session, path):
    """Return a sentence that says which verdict this version of the plan lacks, or an empty string."""
    if common.is_off("review") or not common.data_folder("reviews"):
        return ""
    kind, agents = judged(contract, session, path)
    if kind == "missing":
        return (
            f"the plan {path} was not judged in its current version by {' and '.join(agents)}. Start "
            f"{'both in one message' if len(agents) > 1 else 'it'}, correct what is found, and try again after that"
        )
    if kind == "revise":
        return (
            f"the plan {path} has open blockers: {' and '.join(agents)} answered `revise` for its current version. "
            f"Correct them and have both reviewers judge the new version. After the second round {ACCEPT}"
        )
    return ""


def chose(session, path, flag, contract):
    """Return what the user agreed to when they chose `--loop` or `--flow` for this version of the plan, or "".

    Only their last word about the start counts, and only the option they picked: "Stop here" is also an answer to
    "Start it with --loop?". The answer is about the version that was judged before it, and it starts one loop and not
    two. If they had the plan changed, the choice of the mode is older, and a later yes to the start confirms it.
    """
    import approvals
    import loop

    given = answers(session)
    deciding = [answer for answer in given if decides(answer, path, STARTING)]
    last = deciding[-1]["time"] if deciding else 0
    verdicts, ended = stored("plans").get(contract, {}), loop.last_end(session)
    judged_at = max((verdicts[agent]["time"] for agent in PLAN_REVIEWERS if agent in verdicts), default=0)
    if last <= max(judged_at, ended):
        return ""
    call = [answer for answer in given if answer["time"] == last]  # one dialog can hold up to four questions
    if any(map(refuses, call)) or not all(map(starts, call)):
        return ""
    if any(approvals.begins(answer["header"], START) and approvals.agrees(answer) for answer in call):
        modes = [answer for answer in deciding if approvals.begins(answer["header"], MODE) and answer["time"] > ended]
        call += modes[-1:]
    return next((approvals.shown(answer) for answer in call if names(answer, path) and picks(answer, flag)), "")


def starts(answer):
    """Whether this is no obstacle to a start: under `Start?` only a yes, because a no can be in any language."""
    import approvals

    if not approvals.begins(answer["header"], START):
        return True
    return approvals.agrees(answer) or approvals.says(answer["label"], approvals.YES, approvals.WITH_YES)


def names(answer, path):
    import approvals

    return approvals.stands(os.path.basename(path), approvals.squeezed(answer["question"]))


def decides(answer, path, headers):
    """Whether this is a word on whether or how the work on this plan goes on.

    A no counts under every header of the skills, elsewhere only when the question names the plan. Anything else counts
    only under `headers`, and it is about this plan unless the question names another .md file.
    """
    import approvals

    if refuses(answer):
        return approvals.begins(answer["header"], (*STARTING, *STOPPED)) or names(answer, path)
    return approvals.begins(answer["header"], headers) and (names(answer, path) or ".md" not in answer["question"])


def refuses(answer):
    """Whether the user does not want the work to start or to go on.

    In a dialog about the start that is every no, also typed text and a dialog that closed by itself.
    """
    import approvals

    if ENDS.search(answer["label"]):
        return True
    is_no = not answer["label"] or approvals.REFUSAL.match(answer["label"])
    return bool(is_no) and approvals.begins(answer["header"], STARTING)


def goes_on(session, path, since):
    """Whether the last word of the user since then lets the loop go on that has stopped for them.

    That is an answer about a step, a red check or blockers, which rarely names the plan, or a yes to the start that
    does. So a red check of other work is taken for one of this plan when the question names no .md file.
    """
    import approvals

    given = [answer for answer in answers(session) if answer["time"] > since]
    deciding = [answer for answer in given if decides(answer, path, (*STARTING, *STOPPED))]
    if not deciding or any(approvals.begins(answer["header"], MODE) for answer in deciding):
        return False  # see `chose` for the mode
    last = deciding[-1]["time"]
    if any(refuses(answer) for answer in given if answer["time"] == last):
        return False
    return any(
        approvals.begins(answer["header"], (*STOPPED, *START) if names(answer, path) else STOPPED)
        for answer in deciding
        if answer["time"] == last and ONWARD.match(answer["label"])
    )


def picks(answer, flag):
    """Whether the chosen option is the one for this flag. "Unlike --loop, it stops after every step" is another one."""
    label, text = answer["label"], answer["description"]
    for word in (flag, flag.strip("-")):
        before, found, _ = label.lower().partition(word)
        if found:
            return not AGAINST.search(before) and flag in f"{label} {text}"
    flag = re.escape(flag)
    return bool(re.match(rf"\W*{flag}[`*\"']*\s*(?:[,.:;()–—-]|$)", text) or re.search(rf"\([`*]*{flag}[`*]*\)", text))


# --- The work ---


def look(root, session=""):
    """Return the last commit and the changed files with their stamps, {"head", "files"}, or None without git.

    What is staged makes no difference, because a verdict has to survive the `git add` before the commit. Plans do not
    count: ticks and Notes are written after the review too. Nor does what a test run or a build leaves behind, which is
    every untracked file in a directory for output that Claude has not written in this session, see `on_edit`.
    """
    options = ("--porcelain=v2", "--branch", "-z", "--no-renames", "--untracked-files=all", "--ignore-submodules=none")
    output = git(root, "status", *options, "--", ":(top)", ":(top,exclude)docs/plans")
    if output is None:
        return None
    head, files, written = "", {}, stored(session).get("written", ())
    for item in output.split(b"\0"):
        if item.startswith(b"# branch.oid "):
            head = item.split(b" ", 2)[2].decode()
        elif item[:2] in (b"1 ", b"u ", b"? "):
            path = item.split(b" ", {b"1": 8, b"u": 10, b"?": 1}[item[:1]])[-1]
            path = path.decode("latin-1")  # any bytes can be written to JSON this way
            if item[:1] == b"?" and is_output(path) and path not in written:
                continue
            if not (path.endswith("/") and is_worktree(full(root, path))):
                files[path] = stamp(full(root, path))
    return {"head": head, "files": files}


def is_left_out(path):
    """Whether `look` does not list this file, or not always."""
    return path.startswith("docs/plans/") or is_output(path)


def is_output(path):
    return not OUTPUT.isdisjoint(path.lower().split("/")[:-1])


def full(root, path):
    return os.path.join(os.fsencode(root), path.encode("latin-1"))


def is_worktree(folder):
    """Whether this is another working tree of a repository. Below this one it is no part of it: others work there."""
    try:
        with open(os.path.join(os.fsdecode(folder), ".git"), "rb") as file:
            return bool(re.search(rb"[/\\]worktrees[/\\][^/\\]+\s*\Z", file.read(4096)))
    except OSError:
        return False


def stamp(path):
    """Return a short text that changes when the file does."""
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            content = b"link " + os.fsencode(os.readlink(path))
        elif stat.S_ISDIR(info.st_mode):  # a submodule or a repository inside this one
            inside = look(os.fsdecode(path)) if os.path.exists(os.path.join(path, b".git")) else None
            content = b"directory " + json.dumps(inside, sort_keys=True).encode()
        elif not stat.S_ISREG(info.st_mode) or info.st_size > LARGE:
            content = f"{info.st_size} {info.st_mtime_ns}".encode()
        else:
            with open(path, "rb") as file:
                content = file.read()
            if path.endswith(b".md") and looks_like_plan(content):  # a plan outside of docs/plans
                import plan as plans

                content = plans.contract(content.decode("utf-8", "replace")).encode()
            content = b"%d " % bool(info.st_mode & 0o100) + content
    except (FileNotFoundError, NotADirectoryError):
        content = b"deleted"
    except OSError:
        content = b"unreadable"
    return hashlib.sha256(content).hexdigest()[:20]


def altered(files, since):
    """Return the changed files that were not changed, or changed in another way, before."""
    return {path for path, mark in files.items() if since.get(path) != mark}


def holds(work, root, now, stamps):
    """Whether the files are as the reviewer saw them, also when some of them have been committed since then."""

    def present(path):
        if path not in stamps:
            stamps[path] = stamp(full(root, path))
        return stamps[path]

    seen = work["files"]
    if altered(now["files"], seen):
        return False
    if any(present(path) != mark for path, mark in seen.items() if path not in now["files"]):
        return False
    if now["head"] == work["head"]:
        return True
    committed = files_between(root, work["head"])
    return committed is not None and committed <= seen.keys()


def files_between(root, commit):
    """Return the files in which this commit and HEAD differ, or None if git does not know it."""
    command = ("diff-tree", "-r", "--name-only", "--no-renames", "-z", commit, "HEAD")
    if commit == UNBORN:
        command = ("ls-tree", "-r", "--name-only", "--full-tree", "-z", "HEAD")
    output = git(root, *command)
    if output is None:
        return None
    return {path.decode("latin-1") for path in output.split(b"\0") if path and not path.startswith(b"docs/plans/")}


def verdict_on(work, root, now, stamps=None):
    return work["verdict"] if work and now and holds(work, root, now, {} if stamps is None else stamps) else None


def work_verdict(event_or_session, root, anywhere=False):
    """Return "approve" or "revise" if toolkit:reviewer has judged the files exactly as they are now, otherwise None.

    `anywhere` also takes the verdict that another session has for exactly these files, such as the one before a /clear.
    A loop does not: its approval has to come from a reviewer who knew its plan.
    """
    session = event_or_session if isinstance(event_or_session, str) else common.session_of(event_or_session)
    if not root:
        return None
    works = [stored(session).get("work")]
    works += [state.get("work") for _, state, _ in other_sessions(session, root)] if anywhere else []
    works = [work for work in works if work]
    if not works:
        return None
    now, stamps = look(root, session), {}  # the same file is read only once, however many sessions there were
    for work in works[:1] + sorted(works[1:], key=lambda work: -work["time"]):
        found = verdict_on(work, root, now, stamps)
        if found:
            return found
        common.time_left(1)  # raises when the time of the hook is over
    return None


def other_sessions(session, root):
    """Return (session, state, last active) of the others that worked in this working tree, the latest first."""
    folder, found = common.data_folder("reviews"), []
    for name in os.listdir(folder) if folder and os.path.isdir(folder) else ():
        other, kind = os.path.splitext(name)
        if kind != ".json" or other in (session, "plans"):
            continue
        try:
            changed = os.path.getmtime(os.path.join(folder, name))
        except OSError:
            continue
        if changed > time.time() - FORGOTTEN * 86400:
            found.append((changed, other))
    states = [(other, stored(other), changed) for changed, other in sorted(found, reverse=True)[:MOST_SESSIONS]]
    return [(other, state, changed) for other, state, changed in states if root in roots(state)]


def roots(state):
    return {state.get(key, {}).get("root") for key in ("run", "work")}


def left_behind(session, root, now=None):
    """Return the files with work of earlier sessions that is not approved, as those sessions left them.

    After a /clear nobody remembers it, and it would pass for changes of the user. A session that has not ended may
    still be at work, so its files are named only when it has been silent for a while.
    """
    runs, others = [], other_sessions(session, root) if root else []
    for other, state, changed in others:
        run = state.get("run")
        if not run or run["skill"] != DEVELOP or run["root"] != root:
            continue
        blocked = run.get("judged") == "revise" and not settled(other, state.get("work"))
        if (run.get("edited") or blocked) and (state.get("ended") or changed < time.time() - AT_WORK):
            runs.append(run)
    now = (now or look(root, session)) if runs else None
    if not now:
        return set()
    approved = []
    for one, state in ((session, stored(session)), *((other, state) for other, state, _ in others)):
        work = state.get("work")
        approved.append(state.get("approved", {}))
        if work and (work["verdict"] == "approve" or settled(one, work)):
            approved.append(work["files"])
    found = set()
    for run in runs:
        left = run.get("left")
        for path, mark in (share(run, now) if left is None else left).items():
            # What a session wrote into a directory for output is not in the list of another one.
            present = now["files"].get(path) or is_output(path) and untracked(root, path) and stamp(full(root, path))
            if present == mark and not any(files.get(path) == mark for files in approved):
                found.add(path)
    return found


def untracked(root, path):
    return git(root, "ls-files", "-z", "--", f":(top,literal){os.fsdecode(path.encode('latin-1'))}") == b""


def share(run, now):
    """Return the files that Claude has changed in this run and that are not committed, with their stamps."""
    changed = altered(now["files"], run.get("first", run["files"]))
    if "touched" in run:
        changed &= set(run["touched"])
    return {path: now["files"][path] for path in changed}


def touch(run, paths):
    """Remember which files Claude has changed. The user can work beside it, and theirs are not named to anybody.

    Without the list, in a run of an older version or after too many files, all changes count as the work.
    """
    if "touched" in run:
        run["touched"] = [*dict.fromkeys([*run["touched"], *paths])]
        if len(run["touched"]) > MOST_FILES:
            del run["touched"]


def settled(session, work):
    """Whether the user has said what becomes of the blockers of this verdict on the work."""
    import approvals

    return bool(work) and any(
        answer["time"] > work["time"] and answer["label"] and approvals.begins(answer["header"], ("blocker",))
        for answer in answers(session)
    )


# --- What happens before the end of a turn ---


def react(event):
    session = common.session_of(event)
    if common.is_off("review") or not session or not common.data_folder("reviews"):
        return None
    name, call = event.get("hook_event_name"), event.get("tool_input") or {}
    if name == "Stop":
        return on_stop(event, session)
    if name == "SubagentStop":
        on_report(event, session, event.get("last_assistant_message"))
    elif name == "UserPromptExpansion":
        start_run(event, session, event.get("command_name"))
    elif name == "Interrupt":
        on_interrupt(session)
    elif name == "SessionStart":
        return on_session_start(event, session)
    elif name == "SessionEnd":
        on_session_end(session)
    elif event.get("tool_name") == "SubagentHandback":
        on_report(event, session, call.get("message"))
    else:
        for path in edited_files(event, call):
            on_edit(event, session, path)
    return None


def on_report(event, session, report):
    agent = event.get("agent_type")
    found = VERDICT.search(report) if isinstance(report, str) else None
    if not found and agent == WORK_REVIEWER and (stored(session).get("work") or {}).get("handed"):
        with ledger(session) as content:  # its next verdict is a new one, and not the same for the second time
            if event.get("hook_event_name") == "SubagentStop" and content.get("work"):
                content["work"]["handed"] = False
    if not found or agent not in (*PLAN_REVIEWERS, WORK_REVIEWER):
        return
    entry = {"verdict": found[1].lower(), "time": time.time()}
    if agent in PLAN_REVIEWERS:
        path = named_plan(event, report)
        plan = read_plan(path) if path else None
        if plan is None:
            with ledger(session) as content:
                content["lost"] = [*dict.fromkeys([*content.get("lost", ()), agent])]
            return
        with ledger("plans") as plans:
            plans[plan.contract] = {**plans.pop(plan.contract, {}), agent: entry}
            for contract in list(plans)[:-KEPT]:
                del plans[contract]
        return
    run = follow(session, event.get("cwd"))
    root, shared = repository(event.get("cwd"))
    if run and run["root"] and (not root or shared == run["common"]):
        root = run["root"]
    start = stored(session).get("at_review") or {}
    if "revised" in start:  # a workflow judges the repository that its call names
        root = start["root"]
        if start.get("elsewhere"):
            return  # the run reviews another version than the files here
    started = time.time()
    now = look(root, session) if root else None
    if now is None:
        return
    # The same report comes twice when the agent hands it over with a tool and then stops.
    handed = event.get("hook_event_name") != "SubagentStop"
    entry.update(agent=event.get("agent_id"), root=root, handed=handed)
    with ledger(session) as content:
        before, run, seen = content.get("work") or {}, content.get("run"), content.pop("at_review", None)
        run = run if run and run["skill"] == DEVELOP else {}
        seen = seen if seen and seen["root"] == root else None  # the state in which this reviewer was started
        in_flow, replaces = bool(seen) and "revised" in seen, bool(seen) and seen.get("judged", False)
        if in_flow:  # another reviewer of the same workflow can follow, and its verdict is about the same state
            content["at_review"] = {**seen, "judged": True}
            run = run if run and run["root"] == root else {}
        same = entry["agent"] and all(before.get(key) == entry[key] for key in ("agent", "verdict"))
        if same and before.get("handed") and not handed and not seen:
            before["handed"] = False
            return
        ran, edited, last_edit = "before" in run, run.get("edited"), run.get("last_edit", 0)
        if run:
            settle(run, now)
        again = same and last_edit <= before["time"] and run.get("edited") == edited
        # Something can change while the reviewer works, and nobody knows whether it has seen that. If it is sent on
        # after its verdict, there is no new start, and it judges what is there now.
        state = {"head": seen["head"], "files": seen["files"]} if seen else now
        if before.get("verdict") == "approve" and not replaces:
            content["approved"] = dict([*content.get("approved", {}).items(), *before["files"].items()][-MOST_FILES:])
        content["work"] = {**entry, **state}
        if not run:
            return
        if entry["verdict"] == "approve":
            run["revised"] = 0  # a later change gets two rounds of its own
        elif in_flow:
            run["revised"] = seen["revised"] + 1  # one round, however many verdicts it gives
        elif not again:
            run["revised"] = run.get("revised", 0) + 1
        run.pop("renewed", None)
        run.setdefault("first", run["files"])
        run.update(state, judged=entry["verdict"], reminded=False, warned=False, quiet=0, guesses=0)
        # Claude can go on while a reviewer works in the background, with a tool or with a command.
        # What the first verdict of a workflow found changed is still unseen at the second.
        run["edited"] = last_edit > (seen["time"] if seen else started) or bool(replaces and edited)
        meanwhile = altered(now["files"], seen["files"]) if seen and ran else ()
        if meanwhile:
            touch(run, meanwhile)
            run["edited"] = True


def before_review(event, session):
    """Keep the state of the files when toolkit:reviewer starts, because its verdict is about this one.

    It can work in the background, and it cannot be expected to have seen what changes meanwhile.
    """
    run = stored(session).get("run")
    root = run["root"] if run and run["skill"] == DEVELOP and run["root"] else toplevel(event.get("cwd"))
    now = look(root, session) if root else None
    if now:
        with ledger(session) as content:
            content["at_review"] = {"time": time.time(), "root": root, **now}


def before_review_flow(session, args):
    """Keep the state of the files when a workflow starts to review work of this conversation.

    It holds for every verdict of that run, until another review or workflow starts. Without `own` nothing is kept: the
    change of somebody else is not what lies in the working tree. Nor is a commit, unless it is HEAD and nothing else is
    changed. Then the verdicts of the run say nothing about the files here, and none is stored.
    """
    if not session or not isinstance(args, dict) or args.get("own") is not True:
        return
    named, head = args.get("root"), args.get("head")
    if not isinstance(head, str):
        return  # the script refuses that
    root = toplevel(named) if isinstance(named, str) and os.path.isabs(named) else ""
    now = look(root, session) if root else None
    if now:
        with ledger(session) as content:
            run = content.get("run") or {}
            revised = run.get("revised", 0) if run.get("root") == root else 0
            here = head.strip() == WORK_TREE or (not now["files"] and is_commit(root, head.strip(), now["head"]))
            content["at_review"] = {"time": time.time(), "root": root, **now, "revised": revised, "elsewhere": not here}


def is_commit(root, name, commit):
    """Whether this name, such as a shortened hash or a branch, stands for that commit."""
    if not name or name.startswith("-"):
        return False
    found = git(root, "rev-parse", "--verify", "--quiet", name + "^{commit}")
    return bool(found) and found.decode("latin-1").strip() == commit


def forget_review_flow(session):
    """A reviewer in the workflow that starts now has not judged the state that an earlier review was about."""
    if session and "revised" in stored(session).get("at_review", {}):
        with ledger(session) as content:
            content.pop("at_review", None)


def named_plan(event, report):
    """Return the full path of the plan that the report names."""
    folders = [event.get("cwd") or os.getcwd(), toplevel(event.get("cwd")), common.project(event)]
    # "Plan: ..." can also be the beginning of a sentence, so the line as it was asked for comes first.
    for line in sorted(PLAN_LINE.finditer(report), key=lambda line: "PLAN" not in line[0]):
        for name in possible_paths(line[1]):
            for folder in folders:
                path = os.path.realpath(os.path.join(folder, os.path.expanduser(name)))
                if os.path.isfile(path):
                    return path
    return None


def possible_paths(text):
    """Yield what can be the path in a text such as `[the plan](docs/a.md), version 2`, the longest first."""
    ends = [found.end() for found in PLAN_END.finditer(text)]
    for start in PLAN_START.finditer(text):
        yield from (text[start.end() : end] for end in reversed(ends) if end > start.end())


def start_run(event, session, skill):
    """Remember where the work began. A run of develop goes on when the skill is called again or loads another one."""
    if not isinstance(skill, str) or skill not in SKILLS or event.get("agent_id"):
        return
    root, shared = repository(event.get("cwd"))
    now = (look(root, session) if root else None) or {"head": "", "files": {}}
    earlier = left_behind(session, root, now) if skill == DEVELOP else set()
    with ledger(session) as content:
        active = content.get("run")
        if active and active["skill"] == DEVELOP and "before" in active and active["root"] == root:
            settle(active, now)
        goes_on = active and active["skill"] == DEVELOP and (skill != DEVELOP or active["root"] == root)
        if goes_on and not (skill == DEVELOP and is_approved(active)):
            active["quiet"] = 0
            if skill == DEVELOP:  # the user has asked for something new
                blocked = is_blocked(session, active, content.get("work"), now)
                active.update(revised=0, reminded=False, warned=False, guesses=0, renewed=True)
                if not blocked:
                    active["judged"] = None
            elif is_approved(active):
                active["guest"] = {"skill": skill}  # the approved work is still watched, and this skill as always
        else:
            content["run"] = {"skill": skill, "started": time.time(), "root": root, "common": shared, **now}
            if skill == DEVELOP:
                content["run"]["touched"] = []
            if earlier:
                files = {path: mark for path, mark in now["files"].items() if path not in earlier}
                content["run"].update(files=files, edited=True, earlier=True)
                touch(content["run"], sorted(earlier))
                content["written"] = [*dict.fromkeys([*content.get("written", ()), *filter(is_output, sorted(earlier))])]


def is_approved(run):
    """Whether the work is approved and unchanged since then. What comes next is a new piece of work."""
    return run.get("judged") == "approve" and not run.get("edited")


def edited_files(event, call):
    """Return the files that a tool of Claude or of an IDE has changed, as far as its call names them."""
    tool = event.get("tool_name") or ""
    if not tool.startswith("mcp__"):
        return [call.get("file_path") or call.get("notebook_path")]
    import ide_guard

    if tool.endswith("__ask_model") and tool not in ide_guard.MODELS_ASK:  # its `output` can be a format
        return []
    tool, folder = tool.rpartition("__")[2], call.get("projectPath")
    if tool == "apply_patch":
        found = ide_guard.patched("\n".join(str(call.get(name) or "") for name in ("input", "patch")))
    else:
        found = ide_guard.paths(call, ide_guard.FILES.get(tool, ()))
    folder = folder if isinstance(folder, str) and os.path.isdir(folder) else event.get("cwd") or os.getcwd()
    return [os.path.join(folder, path) for path in list(found)[: ide_guard.MOST_FILES]]


def on_edit(event, session, path):
    if not isinstance(path, str):
        return
    path = os.path.realpath(os.path.join(event.get("cwd") or os.getcwd(), path))
    state = stored(session)
    run = state.get("run")
    if is_plan(path):
        if path not in state.get("plans", ()) or run and (run.get("quiet") or (run.get("guest") or {}).get("quiet")):
            with ledger(session) as content:
                content["plans"] = [*dict.fromkeys([*content.get("plans", ()), path])][-KEPT:]
                if content.get("run"):
                    content["run"]["quiet"] = 0
                    if content["run"].get("guest"):
                        content["run"]["guest"]["quiet"] = 0
        return
    if not run or run["skill"] != DEVELOP or not run["root"]:
        return
    if not event.get("agent_id"):  # an agent can have a worktree of its own, which is not where the session works
        run = follow(session, os.path.dirname(path), path)
    if not run or not path.startswith(run["root"] + os.sep):
        return
    name = os.fsencode(path[len(run["root"]) + 1 :].replace(os.sep, "/")).decode("latin-1")
    with ledger(session) as content:
        if is_output(name):  # Claude wrote it with a tool, so it is source code
            content["written"] = [*dict.fromkeys([*content.get("written", ()), name])][-KEPT:]
        if content.get("run"):
            content["run"].update(edited=True, last_edit=time.time(), reminded=False, warned=False, quiet=0)
            content["run"].pop("left", None)
            touch(content["run"], [name])


def is_plan(path):
    if not path.endswith(".md"):
        return False
    if "/docs/plans/" in path.replace(os.sep, "/"):
        return True
    try:
        with open(path, "rb") as file:
            return looks_like_plan(file.read(LARGE))
    except OSError:
        return False


def follow(session, directory, edited=None):
    """Return the run. If the session has gone on in another worktree of the repository, move the run there first.

    An edited file always moves it. The directory of the session moves it only when nothing was edited where it is.
    """
    import shell

    run = stored(session).get("run")
    if not run or run["skill"] != DEVELOP or not run["root"] or not directory:
        return run
    if not edited and (run.get("edited") or run.get("judged") == "revise" or not os.path.isdir(run["root"])):
        return run
    if shell.top(os.path.realpath(directory)) in ("", run["root"]):  # without git, because this runs often
        return run
    root, shared = repository(directory)
    now = look(root, session) if root != run["root"] and shared == run["common"] else None
    if now is None:
        return run
    link = os.path.join(root, ".git")
    if os.path.isfile(link) and os.path.getmtime(link) >= run["started"]:
        files = {}  # made for this work, so everything that is changed in it belongs to the work
    else:
        files = {path: mark for path, mark in now["files"].items() if os.fsdecode(full(root, path)) != edited}
    with ledger(session) as content:
        if content.get("run"):
            content["run"].update(root=root, head=now["head"], files=files, before=None)
            for name in ("first", "left"):
                content["run"].pop(name, None)
            content["run"]["touched"] = [path for path in now["files"] if path not in files]
        return content.get("run")


def before_command(event, session):
    """Remember the changed files before the first command of a turn that can change some.

    `before` is None when they are the same as in `files`, which is a long list in a repository with many new files.
    """
    run = stored(session).get("run")
    command = (event.get("tool_input") or {}).get("command")
    if not run or run["skill"] != DEVELOP or isinstance(command, str) and not can_edit(command):
        return
    if not event.get("agent_id"):
        run = follow(session, event.get("cwd"))
    now = look(run["root"], session) if run["root"] and "before" not in run else None
    if now:
        with ledger(session) as content:
            if content.get("run"):
                same = now["files"] == content["run"]["files"]
                content["run"].setdefault("before", None if same else now["files"])


def can_edit(command):
    import shell

    try:
        for words in shell.commands(command):
            if isinstance(words, str):
                continue
            if words.program not in HARMLESS or any(target != "/dev/null" for target in words.targets):
                return True
            args = shell.after_options(words[1:], shell.GIT) if words.program == "git" else []
            if args and args[0] in GIT_EDITS:
                return True
    except shell.CannotParse:
        return True
    return False


def on_interrupt(session):
    """The turn has no Stop, and what the user changes from now on is not the work of its commands."""
    run = stored(session).get("run")
    if run and "before" in run:
        now = look(run["root"], session)
        with ledger(session) as content:
            if content.get("run"):
                settle(content["run"], now)
                note_what_is_left(content["run"], now)


def note_what_is_left(run, now):
    """Keep which files hold work without an approval, for the session that comes after this one."""
    if now and run["skill"] == DEVELOP and (run.get("edited") or run.get("judged") == "revise"):
        run["left"] = share(run, now)
    else:
        run.pop("left", None)


def settle(run, now, again=False):
    """Decide whether the commands since `before` have changed files. All other changes were not made by Claude."""
    ran = "before" in run
    before = run.pop("before", None)
    before = run["files"] if before is None else before
    if not now:
        return
    changed = altered(now["files"], before) if ran else set()
    touch(run, sorted(changed))
    if changed and run.get("guesses", 0) < GUESSES:
        run.update(edited=True, reminded=False, quiet=0, guesses=run.get("guesses", 0) + 1)
        if not again:
            run["warned"] = False
    if not run.get("edited"):
        run.update(now)


# --- The beginning and the end of a session ---


def on_session_start(event, session):
    if event.get("source") in ("resume", "compact"):  # the same session, which knows its own work
        if stored(session).get("ended"):
            with ledger(session) as content:
                content.pop("ended", None)
        return None
    from git_guard import listed

    found = left_behind(session, toplevel(event.get("cwd")))
    if not found:
        return None
    return {"context": EARLIER.format(listed([os.fsdecode(path.encode("latin-1")) for path in sorted(found)]))}


def on_session_end(session):
    if stored(session).get("run"):
        with ledger(session) as content:
            content["ended"] = time.time()


EARLIER = (
    "An earlier session changed files in this working tree, and no independent review has approved that work: {}. These "
    "are not changes of the user. Before you go on with this work or commit it, tell the user so in one line and have "
    "toolkit:reviewer judge it, with these files as part of the work. If the task is another one, leave them alone."
)


# --- The end of a turn ---


def on_stop(event, session):
    import loop

    if not stored(session) or event.get("agent_id"):
        return None
    if loop.running(session) or loop.waits_for_agents(event):
        return None
    if session in loop.ended:
        return None  # by this very event, and its message says what is still open
    again = bool(event.get("stop_hook_active"))  # a hook has already sent this turn on
    run = follow(session, event.get("cwd"))
    now = look(run["root"], session) if run and run["root"] and run["skill"] != PLAN else None
    plans = [open_plan(path, session) for path in stored(session).get("plans", ())]
    plans = [found for found in plans if found is not None]
    context, messages = [], []
    with ledger(session) as content:
        sent = content.get("sent", 0) if again else 0
        told = content.setdefault("told", [])
        for agent in content.pop("lost", ()):
            if sent < SENT:
                context.append(LOST.format(agent))
            else:
                messages.append(LOST_MESSAGE.format(agent))
        for key, instruction, message in filter(None, plans):
            if key not in told and sent < SENT:
                context.append(instruction)
                told.append(key)
            elif told.count(key) < 2:
                messages.append(message)
                told.extend([key, key])
        if content.get("run"):
            instruction, message = end_of_run(event, session, content, now, plans, again)
            context += instruction
            messages += message
        del told[:-KEPT]
        content["sent"] = sent + bool(context)
    return {"context": "\n\n".join(context), "message": "\n".join(messages)}


def end_of_run(event, session, content, now, plans, again):
    """Return what to tell Claude and the user about the run of a skill, and forget the run when it is over."""
    run, context, messages = content["run"], [], []
    if run["root"] and not os.path.isdir(run["root"]):  # a worktree that was removed after the work
        del content["run"]
        return [], []
    quiet, over = run.get("quiet", 0), False
    moved = bool(now) and now["head"] != run["head"]  # by a commit, or because another one was checked out
    if run["skill"] == DEVELOP:
        settle(run, now, again)
        lacking, over = state_of_work(run, content.get("work"), now, moved)
        blocked = not lacking and not over and is_blocked(session, run, content.get("work"), now)
        if (lacking or blocked) and runs_command(event) and (again or not run.get("waited")):
            run["waited"] = True  # it can be the tests. Only for one turn, because a server does not end
        elif (lacking and run.get("revised", 0) < ROUNDS or blocked) and not again and not run.get("reminded"):
            context.append(BLOCKED_REMINDER if blocked else work_reminder(run))
            run["reminded"] = True
        elif (lacking or blocked) and not run.get("warned"):
            messages.append(BLOCKED_MESSAGE if blocked else WORK_MESSAGE)
            run["warned"] = True
        note_what_is_left(run, now)
    elif run["skill"] == SUBMIT:
        over = moved or bool(now) and not now["files"]
    else:
        over = bool(plans) and not any(plans)
    if not again:
        idle = quiet >= SKILLS[run["skill"]] and not run.get("edited")
        waits = is_approved(run) or not over and is_blocked(session, run, content.get("work"), now)
        at_work = run["skill"] == DEVELOP and not is_approved(run) and not (idle and waits)
        due = guest_asks(run, now, plans) or over or at_work or not quiet
        if due and asks(event.get("last_assistant_message") or ""):
            context.append(PLAIN_QUESTION)
        run["quiet"] = run.get("quiet", 0) + 1
        over = over or idle and not waits
    if over:
        guest = run.get("guest") or {}
        del content["run"]
        if guest.get("skill") == PLAN and now:  # the plan is still being written
            content["run"] = {key: run[key] for key in ("started", "root", "common")}
            content["run"].update(now, skill=PLAN, quiet=guest.get("quiet", 0))
    return context, messages


def runs_command(event):
    import loop

    return any(task.get("type") == "shell" for task in loop.at_work(event))


def state_of_work(run, work, now, moved):
    """Return whether Claude has changed files that nobody has judged, and whether there is nothing left to judge."""
    if not now:
        return False, False
    mine = set(run.get("touched") or run["files"])
    if moved and not run.get("edited") and run.get("judged") and not mine.isdisjoint(now["files"]):
        run["head"], moved = now["head"], False  # a commit of something else, or the first of several
    if not run.get("edited"):  # since the verdict, if there is one
        if moved and run.pop("renewed", False):
            run.update(judged=None, head=now["head"])  # the old work is committed, and the new one is still to come
            return False, False
        return False, bool(run.get("judged")) and moved
    if not altered(now["files"], run["files"]):
        if moved and run.get("judged") and not mine.isdisjoint(now["files"]):
            run.update(edited=False, head=now["head"])  # only the last edit is committed, not the work before it
            return False, False
        run["edited"] = moved  # without a commit it was undone, or git ignores it, and the work is still to come
        return False, moved
    verdict = verdict_on(work, run["root"], now)
    return verdict is None, verdict == "approve" and moved


def guest_asks(run, now, plans):
    """Whether plan or submit, started on approved work, is still at the point where its question has to be a dialog."""
    guest = run.get("guest")
    if not guest:
        return False
    over = bool(plans) and not any(plans) if guest.get("skill") == PLAN else bool(now) and not now["files"]
    quiet = guest.get("quiet", 0)
    guest["quiet"] = quiet + 1
    if over or quiet:
        del run["guest"]
    return over or not quiet


def is_blocked(session, run, work, now):
    """Whether the reviewer asked for changes, and neither Claude nor the user has touched that work or answered."""
    if run.get("edited") or run.get("judged") != "revise" or not work or work["verdict"] != "revise" or not now:
        return False
    mine = set(run.get("touched") or work["files"])
    same = all(now["files"].get(path) == work["files"].get(path) for path in mine)
    return same and not settled(session, work)


def work_reminder(run):
    if run.get("judged") == "approve":
        return f"{WORK_REMINDER} {AFTER_APPROVAL}"
    return f"{WORK_REMINDER} {FROM_EARLIER}" if run.get("earlier") else WORK_REMINDER


def open_plan(path, session):
    """Return what to tell about a plan that lacks its review: nothing if it has one, None if it is not ready for it."""
    plan = read_plan(path)
    if plan is None or plan.problems or plan.next() is None:
        return None  # a draft, another kind of file, or work that is done
    kind, agents = judged(plan.contract, session, path)
    if not kind:
        return ()
    root = toplevel(os.path.dirname(path))
    return (f"{plan.contract} {kind}", *plan_reminder(os.path.relpath(path, root) if root else path, kind, agents))


def plan_reminder(name, kind, agents):
    """Return what to tell Claude first and the user after that."""
    waiting = "If you are waiting for the user, say in one line that the review is still to come."
    if kind == "missing":
        one = len(agents) == 1
        return (
            f"{name} has changed and this version has not been judged. Start {' and '.join(agents)} "
            f"{'now' if one else 'in one message now'}, before you show or carry out the plan. {waiting}",
            f"The plan {name} was not reviewed in its current version.",
        )
    return (
        f"{name} has open blockers from {' and '.join(agents)}. Correct them and have both reviewers judge the new "
        f"version. After the second round {ACCEPT}. {waiting}",
        f"The review of the plan {name} found blockers that are still open.",
    )


def asks(message):
    """Whether a message ends with a question, or with the options below one."""
    text = CODE.sub(lambda found: "\n" if found[1] else "x", message)
    lines = ADDRESS.sub("x", text).rstrip().split("\n")
    first = at = len(lines)  # the first line of the list at the end
    while at and (not lines[at - 1].strip() or lines[at - 1][0].isspace() or BULLET.match(lines[at - 1])):
        at -= 1
        first = at if BULLET.match(lines[at]) else first
    above = "\n".join(lines[:first]).rstrip()
    is_heading = first < len(lines) and above.rpartition("\n")[2].startswith("#")
    return bool(QUESTION.search(lines[-1]) or QUESTION.search(above) and not is_heading)


WORK_REMINDER = (
    "You changed files and no independent review has judged this state. If the work is finished, start "
    "toolkit:reviewer now, before the summary. If you stop at a step or wait for the user, say in one line that the "
    "review is still to come."
)
AFTER_APPROVAL = (
    "The approval you have is about the state before your last change. A typo or an edit that the user dictated needs no "
    "new review: say in one line that it is not covered."
)
FROM_EARLIER = "A part of these changes comes from an earlier session, so name its files to the reviewer as well."
WORK_MESSAGE = "The changes were not reviewed in their current state."
BLOCKED_REMINDER = (
    "toolkit:reviewer asked for changes, and nothing has changed since. Repair the blockers and have the result judged, "
    "or, after the second round, ask `Blockers` with AskUserQuestion and every blocker word for word. If you wait for "
    "the user, say in one line that the blockers are open."
)
BLOCKED_MESSAGE = "The independent review asked for changes, and its blockers are still open."
PLAIN_QUESTION = (
    "You ended with a question in plain text. Ask it with AskUserQuestion, or leave it out if it is only an offer. If "
    "that tool does not exist here, repeat your last message whole, because the user may see only the last one."
)
LOST = (
    "{} gave a verdict that was not kept, because no line `PLAN: <path>` of its report names a plan that exists. Start "
    "it again and give it the path relative to the root of the repository for this line."
)
LOST_MESSAGE = "The verdict of {} was not kept, because its report names no plan that exists."


# --- Before a tool runs ---


def judge(event):
    if common.is_off("review") or not common.data_folder("reviews"):
        return None
    call, session, tool = event.get("tool_input") or {}, common.session_of(event), event.get("tool_name") or ""
    if tool == "Workflow":
        return on_workflow(event, session, call)
    if session and tool == "Skill":
        start_run(event, session, call.get("skill"))
    elif session and tool == "Agent" and call.get("subagent_type") == WORK_REVIEWER:
        before_review(event, session)
    elif session and tool in ("Edit", "Write"):
        return on_base(event, session, call)
    elif session and tool.rpartition("__")[2] in COMMANDS:
        before_command(event, session)
    return None


def on_base(event, session, call):
    """Refuse the `Base:` line, which is written directly before the first edit, in a plan that lacks its verdicts.

    So also the work step by step begins with a judged plan, as a loop and the workflow do. Later corrections pass.
    """
    import plan as plans

    path = call.get("file_path")
    if not isinstance(path, str) or not path.endswith(".md"):
        return None
    path = os.path.realpath(os.path.join(event.get("cwd") or os.getcwd(), path))
    before = common.read(path)
    after = call.get("content")
    if event["tool_name"] == "Edit":
        old, new = call.get("old_string"), call.get("new_string")
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            return None
        after = before.replace(old, new) if call.get("replace_all") else before.replace(old, new, 1)
    if not isinstance(after, str) or not looks_like_plan(after.encode("utf-8", "replace")):
        return None
    was, will = plans.Plan(), plans.Plan()
    plans.split(was, before)
    plans.split(will, after)
    if was.base or not will.base:
        return None
    root = toplevel(os.path.dirname(path)) if os.path.isdir(os.path.dirname(path)) else ""
    if "/docs/plans/" not in path.replace(os.sep, "/") and plans.parse(after, Path(root or os.getcwd())).problems:
        return None  # another document with these headings
    gap = plan_gap(will.contract, session, os.path.relpath(path, root) if root else path)
    return [("deny", f"The work cannot begin yet, because {gap}. Write `Base:` after that.")] if gap else None


def is_flow(call, flow):
    """Whether this starts our workflow: by name, by its file, of which Claude Code keeps a copy, or as a text."""
    short = flow.partition(":")[2]
    file = FLOW_FILE.fullmatch(str(call.get("scriptPath") or ""))
    names = FLOW_NAME.findall(str(call.get("script") or ""))
    return call.get("name") in (flow, short) or bool(file and file[1] == short) or short in names


def on_workflow(event, session, call):
    if is_flow(call, REVIEW_FLOW):
        before_review_flow(session, call.get("args"))
        return None  # it changes no file, so there is nothing to refuse or to ask
    found = before_develop_flow(event, session, call)
    if not found or found[0][0] != "deny":
        forget_review_flow(session)
    return found


def before_develop_flow(event, session, call):
    args = call.get("args")
    name = args.get("plan") if isinstance(args, dict) and is_flow(call, FLOW) else None
    if not name or not isinstance(name, str):
        return None  # another workflow, or the script itself refuses that
    path = os.path.realpath(os.path.join(event.get("cwd") or os.getcwd(), str(args.get("root") or ""), name))
    plan = read_plan(path)
    if plan is None:
        return [("deny", f"There is no readable plan at {path}. `plan` is its path relative to `root`.")]
    gap = plan_gap(plan.contract, session, name)
    if gap:
        return [("deny", f"{gap[0].upper()}{gap[1:]}. Do not start the work another way before that.")]
    if chose(session, path, "--flow", plan.contract):
        return None
    steps = len(args["steps"]) if isinstance(args.get("steps"), list) else 0
    after = " After the last one come the final checks and the independent review." if args.get("final") else ""
    question = (
        f"Work through {name} with one agent per step? {steps} step{'' if steps == 1 else 's'}, each with an agent "
        f"that writes and one that runs its checks.{after} It costs more than the same work in this conversation, and "
        "never commits or pushes."
    )
    return [("ask", question)]
