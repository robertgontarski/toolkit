#!/usr/bin/env python3
"""Keeps a conversation working through a plan file until the plan is done.

  loop.py --data DIR --session ID start <plan> [--max N] [--take-over]
                                  continue | review approve | review revise | stop "<reason>" | status

The state is DIR/loops/<session>.json and exists only while the loop runs. <session>.ended says when it ended, and on
which plan if it only waits for the user. How far the work is stands in the plan and nowhere else, see plan.py. Who
judged the plan and the work stands in the files of reviews.py: `start` and `review approve` refuse without the verdicts
they need. The hooks:
  Stop          sends Claude back to the next step, or ends the loop and says why
  SubagentStop  remembers when an agent finished, because its result reaches Claude a moment later
  Interrupt     pauses the loop when the user presses Esc, so that another question gets a normal answer
  SessionStart  pauses it after a resume, says after a compaction what to read again, and points at a loop that an
                earlier session of this repository left
  PreToolUse    allows the plugin's own two commands, see `own_command`, but asks before a loop the user has not chosen
Interrupt and every tool that runs commands also concern reviews.py. hook.py asks only this module about them, which
passes them on.

Needs Python 3.9 and only the standard library.
"""

import json
import os
import re
import shlex
import sys
import time

import common

# What only a running loop needs is imported where it is used: these hooks run in every session.

STALL = 3  # turns without a step ticked off
FEWEST, MOST = 6, 50  # turns
REVIEWS = 2
FRESH = 30  # seconds in which the result of an agent may still be on its way to Claude
FORGOTTEN = 30  # days after which the file of a loop is deleted
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(SCRIPTS), "skills", "develop")
RULES = os.path.join(SKILL, "references", "loop.md")
SESSION = common.SESSION
WORD = r"""(?:[A-Za-z0-9_./-]+|"[^"$`\\!\x00-\x1f\x7f]*"|'[^'\x00-\x1f\x7f]*')"""
PLAIN = re.compile(rf"{WORD}(?: +{WORD})*")
# Finds what a call of this script is told to do when the parser cannot read the command
CALL = re.compile(r"loop\.py[\"']?\s+--data\b.*?--session\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s+[\"']?(\w*)", re.DOTALL)
SETTING = re.compile(r"\bTOOLKIT_\w+\s*\+?=")  # in front of the command it would switch off what `start` checks
ENDED = ("completed", "failed", "killed", "stopped", "cancelled")
USAGE = 'usage: start <plan> [--max N] [--take-over] | continue | review approve|revise | stop "<reason>" | status'


class Refused(Exception):
    pass


class Damaged(Refused):
    def __init__(self):
        super().__init__(
            "the file of this loop is damaged, so nobody knows how far it was. `start <plan>` begins anew, and `stop` "
            "removes the file"
        )


# --- State ---

# What the state holds, and of which type
FORM = {**dict.fromkeys(("session", "plan", "root", "contract", "told"), str), "paused": bool, "seen": list}
FORM.update(dict.fromkeys(("turns", "limit", "reviews", "stall", "agent"), (int, float)))


class Store:
    def __init__(self, data):
        self.folder = os.path.join(data, "loops")

    def path(self, session):
        return os.path.join(self.folder, f"{session}.json")

    def lock(self):
        """Hold off the other processes. Esc, an agent that finishes and the end of a turn can come at the same time."""
        return common.locked(self.folder)

    def load(self, session):
        """Return the state or None. A damaged file is an error, so that a loop never ends without a word."""
        if not SESSION.fullmatch(session or ""):
            return None
        try:
            with open(self.path(session), encoding="utf-8") as file:
                state = json.load(file)
        except FileNotFoundError:
            return None
        except ValueError:
            state = None
        if not isinstance(state, dict) or not all(isinstance(state.get(key), kind) for key, kind in FORM.items()):
            raise Damaged
        return state

    def save(self, state):
        path = self.path(state["session"])
        if not os.path.exists(path):
            for ending in (".json", ".ended"):
                common.remove_old(self.folder, ending, FORGOTTEN)
        common.save(path, state)

    def remove(self, session, pausing=None):
        """End the loop. What the user chose before this moment does not start another one, see `last_end`.

        `pausing` is the state of a loop that waits for the user, for a step they do or a word on how to go on. Then
        their answer is enough for the next start, see `start_question`.
        """
        kept = {key: pausing[key] for key in ("plan", "contract", "limit")} if pausing else {}
        common.save(os.path.join(self.folder, f"{session}.ended"), kept)
        os.remove(self.path(session))

    def others(self, session, root, plan=None):
        """Return the loops of other sessions on this repository or plan, the last active one first."""
        found = []
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            other, kind = os.path.splitext(name)
            if kind != ".json" or other == session:
                continue
            try:
                state, changed = self.load(other), os.path.getmtime(self.path(other))
            except (OSError, Damaged):
                continue  # a damaged file of another session is not this session's problem
            forgotten = changed < time.time() - FORGOTTEN * 86400  # `save` is going to delete it
            if state and not forgotten and (state["root"] == root or state["plan"] == plan):
                found.append((changed, state))
        return [(state, ago(changed)) for changed, state in sorted(found, key=lambda item: -item[0])]


def ago(moment):
    minutes = int(max(0, time.time() - moment) // 60)
    if minutes < 120:
        return f"{minutes} min ago"
    return f"{minutes // 60} hours ago" if minutes < 48 * 60 else f"{minutes // 1440} days ago"


def running(session):
    """Whether a loop of this session is sending Claude on. The other modules ask this.

    A file that was left behind sends nobody on when the hook is switched off or when it cannot be read.
    """
    folder = common.data_folder("loops")
    if common.is_off("loop") or not folder or not session:
        return False
    return common.load(os.path.join(folder, f"{session}.json"), {}).get("paused") is False


def end_file(session):
    folder = common.data_folder("loops")
    return os.path.join(folder, f"{session}.ended") if folder and session else ""


def last_end(session):
    """Return when a loop of this session ended last, or 0."""
    path = end_file(session)
    return os.path.getmtime(path) if os.path.isfile(path) else 0


def at_work(event):
    """Return the background tasks of a Stop event that have not ended."""
    return [task for task in event.get("background_tasks") or () if task.get("status") not in ENDED]


def waits_for_agents(event):
    return any(task.get("type") in ("workflow", "subagent") for task in at_work(event))


# --- The plan ---


def read_plan(path, root):
    """Return the plan, or refuse with its first problems."""
    import plan as plans

    try:
        plan = plans.read(path, root)
    except (OSError, UnicodeError) as error:
        raise Refused(f"the plan cannot be read: {error}")
    if plan.problems:
        shown = [f"line {line}: {text}" if line else text for line, text in plan.problems[:3]]
        more = f" and {len(plan.problems) - 3} more" if len(plan.problems) > 3 else ""
        raise Refused(f"the plan {path} has problems: {'; '.join(shown)}{more}")
    return plan


def budget(plan):
    return max(FEWEST, min(MOST, 2 * len(plan.unattended())))


def finished(plan):
    return [step.id for step in plan.steps if step.done]


def where(state, plan):
    """One or two sentences: how far the work is and what comes next."""
    step = plan.next()
    if step:
        done = f"{len(finished(plan))} of {len(plan.steps)} steps done."
        if step.manual:
            return f"{done} Stop here, because {manual_end(step)}."
        return f"{done} Next: {step.id}. {step.title}."
    again, last = "All steps are done. Now", "the reviewer"
    if state["reviews"]:
        again = "The first review asked for changes. Fix the blockers, then"
        last = "the reviewer for the second and last time"
    return (
        f"{again} run the checks of all steps and those under Checks, then {last}, "
        "then the loop command with `review approve` or `review revise`."
    )


def manual_end(step):
    return (
        f"step {step.id} needs a person: {step.title} ({step.manual}). When it is done, tell Claude, "
        "and it goes on with the next step"
    )


# --- Commands ---


def parse(args):
    """Return the verb and its options. The approval below accepts exactly what this accepts."""
    verb, rest = (args[0], list(args[1:])) if args else ("", [])
    options = {}
    if verb == "start":
        if "--take-over" in rest:
            rest.remove("--take-over")
            options["take_over"] = True
        if "--max" in rest:
            at = rest.index("--max")
            value = rest[at + 1] if at + 1 < len(rest) else ""
            if not re.fullmatch(r"[0-9]{1,3}", value) or not 1 <= int(value) <= MOST:
                raise Refused(f"--max takes a number from 1 to {MOST}")
            options["limit"] = int(value)
            del rest[at : at + 2]
        if len(rest) == 1 and not rest[0].startswith("-"):
            return verb, {**options, "plan": rest[0]}
    elif verb == "review" and rest in (["approve"], ["revise"]):
        return verb, {"verdict": rest[0]}
    elif verb == "stop" and len(rest) == 1:
        return verb, {"reason": rest[0]}
    elif verb in ("continue", "status") and not rest:
        return verb, {}
    raise Refused(USAGE)


def refuse_if_off():
    if common.is_off("loop"):
        raise Refused("the loop is switched off by TOOLKIT_HOOKS_OFF, so nothing would keep it going. Tell the user")


def prepare(store, session, directory, name, take_over=False):
    """Check what a start needs, or refuse. Return the plan, its path, the root, the own loop and those of others."""
    import reviews
    from git_guard import Repo, is_protected

    repo = Repo(directory)
    if not repo.root:
        raise Refused("this is not a git repository")
    root, path = os.path.realpath(repo.root), os.path.realpath(os.path.join(directory, name))
    plan = read_plan(path, root)
    branch = repo.line("symbolic-ref", "--quiet", "--short", "HEAD")
    if branch and is_protected(repo, branch):
        raise Refused(
            f"{branch} is a protected branch. Create a branch for this work and write it to `Branch:` in the plan"
        )
    step = plan.next()
    if step and step.manual:
        raise Refused(manual_end(step))

    try:
        own = store.load(session)
    except Damaged:
        own = None  # the new one takes its place
    if own and own["plan"] != path and not take_over:
        raise Refused(f"this session has a loop on {own['plan']}. End it first with `stop`, or add --take-over")
    others = store.others(session, root, path)
    if others and not take_over:
        other, active = others[0]
        raise Refused(
            f"session {other['session']} has a loop on {other['plan']}, last active {active}. Two sessions would "
            "overwrite each other. If the user says that it is abandoned, add --take-over"
        )
    gap = reviews.plan_gap(plan.contract, session, os.path.relpath(path, root))
    if gap:
        raise Refused(gap)
    return plan, path, root, own, [other for other, _ in others]


class Loop:
    """The commands of one session. Every method returns what Claude should read."""

    def __init__(self, data, given):
        self.store = Store(data)
        # The id in the text of the skill is outdated after /clear or a fork, the one in the environment is not.
        current = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        self.session = current if SESSION.fullmatch(current) else given
        self.given = given
        if not SESSION.fullmatch(self.session):
            raise Refused("--session is not a session id")

    def current(self, ended="The first start and every return after its end is `start <plan>`"):
        state = self.store.load(self.session)
        if state:
            return state
        earlier = self.store.load(self.given)
        if earlier:
            raise Refused(
                "this conversation has a new session id, and its loop is saved under the old one. "
                f'To go on with it, use `start "{earlier["plan"]}" --take-over`'
            )
        raise Refused(f"this session has no loop. {ended}")

    def start(self, plan, limit=None, take_over=False):
        refuse_if_off()
        parsed, path, root, own, others = prepare(self.store, self.session, os.getcwd(), plan, take_over)
        replaced = [other["session"] for other in others]
        state = next((state for state in [own, *others] if state and state["plan"] == path), None)
        if state is None:
            state = {"plan": path, "turns": 0, "reviews": 0, "agent": 0, "contract": parsed.contract, "told": ""}
            state["limit"] = budget(parsed)
        state.update(session=self.session, root=root, paused=False, stall=0)
        if limit:
            state["limit"] = state["turns"] + limit
        state["seen"] = finished(parsed)
        self.store.save(state)
        for session in replaced:
            self.store.remove(session)

        lines = [f"The loop runs on {path}. It sends you on at most {state['limit']} times."]
        if state["turns"]:
            lines[0] = f"The loop goes on with {path}, turn {state['turns']} of {state['limit']}."
        lines.append(where(state, parsed))
        manual = next((step for step in parsed.steps if step.manual and not step.done), None)
        if manual:
            lines.append(f"It ends before step {manual.id}, which needs a person: {manual.manual}.")
        if not parsed.base:
            lines.append("The plan has no `Base:` line. Write it before the first edit, the reviewer needs it.")
        if parsed.contract != state["contract"]:
            lines.append(CHANGED)
        lines.append("Tell the user in one line: Esc pauses the loop, and asking you to stop ends it.")
        return "\n".join(lines)

    def continue_(self):
        refuse_if_off()
        state = self.current()
        plan = read_plan(state["plan"], state["root"])
        changed = plan.contract not in (state["contract"], state["told"])
        if changed:
            state["told"] = plan.contract
        else:
            import reviews

            gap = reviews.plan_gap(plan.contract, self.session, os.path.relpath(state["plan"], state["root"]))
            if gap:
                raise Refused(gap)
            state.update(contract=plan.contract, told="")
        state.update(paused=False, stall=0, seen=finished(plan))
        self.store.save(state)
        if changed:
            return CHANGED
        return f"The loop goes on, turn {state['turns']} of {state['limit']}. {where(state, plan)}"

    def review(self, verdict):
        state = self.current(
            "There is nothing to record. If the work has not started yet, use `start` when it does. If the loop has "
            "ended, go on without it"
        )
        plan = read_plan(state["plan"], state["root"])
        if plan.next():
            raise Refused(f"step {plan.next().id} is still open. The review comes after the last step")
        if plan.contract != state["contract"]:
            raise Refused(CHANGED)
        if verdict == "approve":
            self.refuse_without_verdict(state["root"])
            self.store.remove(self.session)
            return "The loop is finished. Summarise the work for the user."
        state["reviews"] += 1
        if state["reviews"] >= REVIEWS:
            self.store.remove(self.session)
            return (
                "The loop has ended after the second review. Change nothing more, "
                "and give the user the open blockers word for word."
            )
        state.update(paused=False, stall=0)
        self.store.save(state)
        return "The loop goes on. " + where(state, plan)

    def refuse_without_verdict(self, root):
        import reviews

        if common.is_off("review"):
            return
        verdict = reviews.work_verdict(self.session, root)
        if verdict == "revise":
            raise Refused("toolkit:reviewer answered `revise` for this state. Use `review revise`")
        if verdict != "approve":
            raise Refused(
                "toolkit:reviewer has not approved the files as they are now. Start it. If it did approve, a file was "
                "changed after its verdict, so have it judge the work once more"
            )

    def stop(self, reason):
        for session in (self.session, self.given):  # also one from before a /clear
            try:
                state = self.store.load(session)
            except Damaged:
                self.store.remove(session)
                return f"The loop on a plan that its damaged file does not name has ended: {reason}\n{AGAIN}"
            if state:
                self.store.remove(session, pausing=state)
                return f"The loop on {state['plan']} has ended: {reason}\n{AGAIN}"
        raise Refused("there is no loop to stop")

    def status(self):
        from git_guard import Repo

        try:
            state, lines = self.store.load(self.session), ["This session has no loop."]
        except Damaged as damaged:
            state, lines = None, [f"There is a problem: {damaged}."]
        if state:
            paused = ", paused" if state["paused"] else ""
            lines = [f"Loop on {state['plan']}: turn {state['turns']} of {state['limit']}{paused}."]
            try:
                plan = read_plan(state["plan"], state["root"])
                lines.append(where(state, plan))
                if plan.contract != state["contract"]:
                    lines.append(CHANGED)
            except Refused as problem:
                lines.append(f"There is a problem: {problem}.")
        root = state["root"] if state else os.path.realpath(Repo(os.getcwd()).root or os.getcwd())
        for other, active in self.store.others(self.session, root):
            lines.append(f"Session {other['session']} has a loop on {other['plan']}, last active {active}.")
        return "\n".join(lines)


AGAIN = "Start it again only when the user has said how to go on, or asks for it."
CHANGED = (
    "The plan was changed while the loop runs, in more than its ticks and Notes. Unless the user has agreed to "
    "exactly this, show them what changed and ask with AskUserQuestion. If it is right, use the loop command with "
    "`continue`, otherwise undo it."
)


# --- Hooks ---

ended = set()  # sessions whose loop this process has ended, for the modules that hook.py asks after this one


def on_stop(event, store, state):
    if state["paused"]:
        return None
    file = store.path(state["session"])
    if waits_for_agents(event):
        os.utime(file)  # the time of the file tells other sessions whether this one is still at work
        return None

    def end(reason, pausing=None):
        store.remove(state["session"], pausing)
        ended.add(state["session"])
        return {"message": f"The loop on {os.path.relpath(state['plan'], state['root'])} has ended: {reason}."}

    try:
        plan = read_plan(state["plan"], state["root"])
    except Refused as problem:
        return end(str(problem))
    if any(is_check(task.get("command") or "", plan) for task in at_work(event) if task.get("type") == "shell"):
        os.utime(file)
        return None
    step = plan.next()
    if step and step.manual:
        return end(manual_end(step), pausing=state)

    just_finished = time.time() - state["agent"] < FRESH
    done = finished(plan)
    if set(done) - set(state["seen"]):
        state.update(seen=sorted({*done, *state["seen"]}), stall=0)
    elif not just_finished:
        state["stall"] += 1
    left = f"Step {step.id} is still open: {step.title}" if step else "All steps are done, but the review is not"
    if state["stall"] >= STALL:
        return end(f"{STALL} turns in a row finished no step. {left}. Ask Claude what is in the way")
    if state["turns"] >= state["limit"]:
        return end(f"it reached its limit of {state['limit']} turns. {left}. To go on, ask Claude to start it again")
    state["turns"] += 1

    if plan.contract == state["contract"]:
        state["told"] = ""
    text = [f"[toolkit loop, turn {state['turns']} of {state['limit']}, plan {state['plan']}]"]
    if plan.contract not in (state["contract"], state["told"]):
        state["told"] = plan.contract
        text.append(CHANGED)
    else:
        if just_finished:
            text.append("An agent has just finished. Its result is on its way: if you have not seen it, end the turn.")
            text.append("If you have:")
        text.append(where(state, plan))
        if step:  # after a compaction this may be all that Claude knows about the way a step is done
            text.append(
                "A step takes a fresh toolkit:developer agent and then a toolkit:step-checker agent, unless the user "
                f"wanted the loop without agents. After `STEP {step.id}: ok` write Notes and tick. The rest is in {RULES}."
            )
        text.append(
            "Go on without ending the turn. Ask for a decision of the user with AskUserQuestion. If an agent or a "
            "check in the background has not reported yet, end the turn and wait. If the user gave up the plan, use "
            'the loop command with `stop "<reason>"`.'
        )
    store.save(state)
    return {"context": " ".join(text)}


def is_check(command, plan):
    """Whether a background command ends together with the plan's checks. A server started after them does not."""
    checks = plan.checks + [check for step in plan.steps for check in step.checks]
    before = r"\s*(?:cd [^;&|\n]+(?:&&|;)\s*)?(?:\w+=\S*\s+)*(?:timeout \w+\s+)?"
    output = r"(?:\s*(?:&|\d)?>>?\s*(?:&\d|[^\s;&|]+))*"
    pipe = r"""(?:\s*\|\s*(?:tail|head|grep|tee)\b(?:"[^"\n]*"|'[^'\n]*'|\d?>&\d|[^;&|\n"'])*)*"""
    check = rf"[({{]?\s*(?:{'|'.join(map(re.escape, checks))})\s*;?\s*[)}}]?{output}{pipe}"
    return bool(checks and re.fullmatch(rf"{before}{check}(?:\s*&&\s*{check})*(?:\s*;\s*echo\b[^;&|\n]*)?\s*", command))


def after_compaction(store, state):
    """Return what Claude has to read again. The summary may name the next step, but not the rules for doing one."""
    references = [os.path.join(SKILL, "references", name) for name in ("plan.md", "loop.md", "agents.md")]
    # The file of the skill has only placeholders for the paths in this command.
    script, data = os.path.join(SCRIPTS, "loop.py"), os.path.dirname(store.folder)
    command = f'python3 -B "{script}" --data "{data}" --session "{state["session"]}"'
    files = f"the plan with its Notes, {', '.join([os.path.join(SKILL, 'SKILL.md'), *references])}"
    reason = f"The summary of this conversation does not hold their rules. The loop command is `{command}`."
    if state["paused"]:
        return (
            f"The loop on {state['plan']} is paused. Do not go on with the plan on your own. When the user wants to, "
            f"first read again {files}, then use the loop command with `continue`. {reason}"
        )
    try:
        plan = read_plan(state["plan"], state["root"])
        now = where(state, plan) if plan.contract == state["contract"] else CHANGED
    except Refused as problem:
        now = f"There is a problem: {problem}."
    return f"The loop on {state['plan']} is running. {now} Before anything else read again {files}. {reason}"


def on_session_start(event, store, state):
    source = event.get("source")
    if source == "resume" and state:
        state["paused"] = True
        store.save(state)
        text = (
            f"The loop on {state['plan']} is paused. Do not go on with the plan on your own. When the user wants to, "
            "use the loop command with `continue` first."
        )
    elif source == "compact" and state:
        text = after_compaction(store, state)
    elif source in ("clear", "fork") and not state:
        from git_guard import Repo

        others = store.others(event["session_id"], os.path.realpath(Repo(event["cwd"]).root or event["cwd"]))
        if not others:
            return None
        other, active = others[0]
        text = (
            f"Session {other['session']} has an unfinished loop on {other['plan']}, last active {active}. Session ids "
            "change with /clear, a fork and a move to the background. If this conversation was working through that "
            "plan, or the user wants to go on with it here, use the loop command of toolkit:develop with "
            f'`start "{other["plan"]}" --take-over`. Otherwise leave it alone.'
        )
    else:
        return None
    return {"context": text}


def own_command(event, data):
    """Return the verb and options if this is one of the plugin's own commands and nothing else, otherwise None.

    Claude Code runs what this accepts without asking the user, so it accepts one form and leaves the rest to the
    normal permission rules: plain words with spaces between them, which no shell expands or splits, then this very
    script or plan.py, the plugin's own data directory, a known verb, and a plan inside the project.
    """
    call = event.get("tool_input") or {}
    command = call.get("command")
    if event.get("tool_name") != "Bash" or not isinstance(command, str) or call.get("dangerouslyDisableSandbox"):
        return None
    if not PLAIN.fullmatch(command):
        return None
    words = shlex.split(command)
    if words[:2] != ["python3", "-B"]:
        return None
    if words[2:4] == [os.path.join(SCRIPTS, "plan.py"), "check"]:
        return ("check", {}) if len(words) == 5 and is_plan(words[4], event) else None
    if words[2:5] != [os.path.join(SCRIPTS, "loop.py"), "--data", data] or words[5:6] != ["--session"]:
        return None
    if event.get("agent_id") or not SESSION.fullmatch("".join(words[6:7])):
        return None  # the loop belongs to the conversation, not to its agents
    try:
        verb, options = parse(words[7:])
    except Refused:
        return None
    return (verb, options) if "plan" not in options or is_plan(options["plan"], event) else None


def is_plan(path, event):
    cwd = event.get("cwd") or os.getcwd()
    full = os.path.realpath(os.path.join(cwd, path))
    project = [os.path.realpath(folder) + os.sep for folder in (cwd, os.environ.get("CLAUDE_PROJECT_DIR")) if folder]
    return full.endswith(".md") and not path.startswith("-") and full.startswith(tuple(project))


def start_question(event, options):
    """Return what the user has to confirm before the loop starts.

    Nothing if they chose the loop for this plan in a dialog, if they have answered how it goes on since it stopped for
    them, or if `start` is going to refuse, because then Claude has something to repair first.
    """
    import reviews

    session, store = common.session_of(event), Store(os.environ["CLAUDE_PLUGIN_DATA"])
    directory = event.get("cwd") or os.getcwd()
    try:
        plan, path, root, _, _ = prepare(store, session, directory, options["plan"], options.get("take_over"))
    except Refused:
        return ""
    limit = options.get("limit") or budget(plan)
    agreed = reviews.chose(session, path, "--loop", plan.contract)
    if agreed and (limit <= budget(plan) or re.search(rf"\b{limit}\b", agreed)):
        return ""
    before = common.load(end_file(session), {})
    same = (before.get("plan"), before.get("contract")) == (path, plan.contract)
    if same and limit <= max(budget(plan), before["limit"]) and reviews.goes_on(session, path, last_end(session)):
        return ""
    steps = len(plan.unattended())
    left = f"{steps} step{'' if steps == 1 else 's'}" if steps else "Only the final checks and the review are left"
    manual = next((step for step in plan.steps if step.manual and not step.done), None)
    ends = f", ends before step {manual.id}, which needs a person" if manual else ""
    return (
        f"Work through {os.path.relpath(path, root)} without stopping? {left}, at most {limit} turns{ends}. "
        "It never commits or pushes."
    )


def other_form(command):
    """Judge a loop command that is not exactly the plugin's own: behind a `cd` or a setting, or with a pipe."""
    verbs = verbs_in(command) if "loop.py" in command else []
    if verbs and SETTING.search(command):
        return "deny", f"This changes a TOOLKIT_ setting, and with it what the loop command checks. {common.STOP}"
    if "start" in verbs:
        return "ask", "Start a loop that works without stopping? The command is not in the form that can be checked."
    return None


def verbs_in(command):
    """Return what every call of a loop.py in the command is told to do, such as "start"."""
    import shell

    verbs = []
    try:
        for words in shell.commands(command):
            at = next((at for at, word in enumerate(words) if shell.program(word) == "loop.py"), None)
            if at is not None and words[at + 1 : at + 2] == ["--data"] and words[at + 3 : at + 4] == ["--session"]:
                verbs += words[at + 5 : at + 6] or [""]
    except shell.CannotParse:
        verbs += CALL.findall(command)
    return verbs


def judge(event):
    import reviews

    data, command = os.environ.get("CLAUDE_PLUGIN_DATA"), (event.get("tool_input") or {}).get("command")
    if data and not common.is_off("loop") and isinstance(command, str):
        found = own_command(event, data)
        if found:
            question = start_question(event, found[1]) if found[0] == "start" else ""
            return [("ask", question)] if question else [("allow", "")]
        decision = other_form(command)
        if decision:
            return [decision]
    return reviews.judge(event)


def react(event):
    import reviews

    name = event.get("hook_event_name")
    answer = None if common.is_off("loop") else on_loop(name, event)
    if name == "Interrupt":
        reviews.react(event)
    return answer


def on_loop(name, event):
    data, session = os.environ.get("CLAUDE_PLUGIN_DATA"), common.session_of(event)
    if not data or not session:
        return None
    store = Store(data)
    if not os.path.isdir(store.folder) or name != "SessionStart" and not os.path.exists(store.path(session)):
        return None
    with store.lock():
        try:
            state = store.load(session)
        except Damaged:
            state = None
            if name == "Stop":
                store.remove(session)
                text = "The loop of this session has ended, because its file is damaged. Ask Claude to start it again."
                return {"message": text}
        return on_event(name, event, store, state)


def on_event(name, event, store, state):
    if name == "SessionStart":
        return on_session_start(event, store, state)
    if state and name == "Stop":
        return on_stop(event, store, state)
    if state and name == "SubagentStop":
        state["agent"] = time.time()
        store.save(state)
    elif state and name == "Interrupt" and event.get("source") == "user":
        state["paused"] = True
        store.save(state)
    return None


def command(args):
    try:
        if len(args) < 4 or args[0] != "--data" or args[2] != "--session":
            raise Refused(f"loop.py --data DIR --session ID, then {USAGE}")
        verb, options = parse(args[4:])
        os.environ["CLAUDE_PLUGIN_DATA"] = args[1]  # only hooks have it, and the other modules look there
        loop = Loop(args[1], args[3])
        with loop.store.lock():
            print(getattr(loop, "continue_" if verb == "continue" else verb)(**options))
    except Refused as problem:
        print(f"Refused: {problem}")
        return 1
    return 0


def main():
    try:
        return command(sys.argv[1:])
    except Exception as error:
        print(f"loop: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
