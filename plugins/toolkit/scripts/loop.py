#!/usr/bin/env python3
"""Keeps a conversation working through a plan file until the plan is done.

  loop.py --data DIR --session ID start <plan> [--max N] [--take-over]
                                  continue | review approve | review revise | stop "<reason>" | status
  loop.py hook                    reads a hook event from stdin

The state is DIR/loops/<session>.json and exists only while the loop runs. How far the work is stands in the plan and
nowhere else, see plan.py. The hooks:
  Stop          sends Claude back to the next step, or ends the loop and says why
  SubagentStop  remembers when an agent finished, because its result reaches Claude a moment later
  Interrupt     pauses the loop when the user presses Esc, so that another question gets a normal answer
  SessionStart  pauses it after a resume, and points at a loop that an earlier session of this repository left
  PreToolUse    allows the plugin's own two commands, see `approved`

If a hook itself fails, it exits with 1, which Claude Code reports without blocking anything.

Needs Python 3.9 and only the standard library.
"""

import json
import os
import re
import shlex
import sys
import time
from contextlib import contextmanager

# What only a running loop needs is imported where it is used: these hooks run in every session.

STALL = 3  # turns without a step ticked off
FEWEST, MOST = 6, 50  # turns
REVIEWS = 2
FRESH = 30  # seconds in which the result of an agent may still be on its way to Claude
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")
WORD = r"""(?:[A-Za-z0-9_./-]+|"[^"$`\\!\x00-\x1f\x7f]*"|'[^'\x00-\x1f\x7f]*')"""
PLAIN = re.compile(rf"{WORD}(?: +{WORD})*")
ENDED = ("completed", "failed", "killed", "stopped", "cancelled")
USAGE = 'usage: start <plan> [--max N] [--take-over] | continue | review approve|revise | stop "<reason>" | status'


class Refused(Exception):
    pass


# --- State ---


class Store:
    def __init__(self, data):
        self.folder = os.path.join(data, "loops")

    def path(self, session):
        return os.path.join(self.folder, f"{session}.json")

    @contextmanager
    def lock(self):
        """Hold off the other processes. Esc, an agent that finishes and the end of a turn can come at the same time."""
        try:
            import fcntl
        except ImportError:  # Windows
            yield
            return
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, ".lock"), "w") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield

    def load(self, session):
        if not SESSION.fullmatch(session or ""):
            return None
        try:
            with open(self.path(session), encoding="utf-8") as file:
                return json.load(file)
        except FileNotFoundError:
            return None

    def save(self, state):
        os.makedirs(self.folder, exist_ok=True)
        path = self.path(state["session"])
        with open(f"{path}.{os.getpid()}", "w", encoding="utf-8") as file:
            json.dump(state, file, indent=1)
        os.replace(file.name, path)

    def remove(self, session):
        os.remove(self.path(session))

    def others(self, session, root, plan=None):
        """Return the loops of other sessions on this repository or plan, the last active one first."""
        found = []
        for name in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            other, kind = os.path.splitext(name)
            if kind != ".json" or other == session:
                continue
            try:
                state = self.load(other)
                if state and (state["root"] == root or state["plan"] == plan):
                    found.append((os.path.getmtime(self.path(other)), state))
            except (OSError, ValueError, KeyError, TypeError):
                continue  # a damaged file of another session is not this session's problem
        return [(state, ago(changed)) for changed, state in sorted(found, key=lambda item: -item[0])]


def ago(moment):
    minutes = int(max(0, time.time() - moment) // 60)
    if minutes < 120:
        return f"{minutes} min ago"
    return f"{minutes // 60} hours ago" if minutes < 48 * 60 else f"{minutes // 1440} days ago"


def is_off():
    return bool({"loop", "all"} & set(os.environ.get("TOOLKIT_HOOKS_OFF", "").lower().replace(",", " ").split()))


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
    if is_off():
        raise Refused("the loop is switched off by TOOLKIT_HOOKS_OFF, so nothing would keep it going. Tell the user")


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
        from git_guard import Repo, is_protected

        refuse_if_off()
        repo = Repo(os.getcwd())
        if not repo.root:
            raise Refused("this is not a git repository")
        root, path = os.path.realpath(repo.root), os.path.realpath(plan)
        parsed = read_plan(path, root)
        branch = repo.line("symbolic-ref", "--quiet", "--short", "HEAD")
        if branch and is_protected(repo, branch):
            raise Refused(f"{branch} is a protected branch. Create a branch for this work and write it to `Branch:` in the plan")
        step = parsed.next()
        if step and step.manual:
            raise Refused(manual_end(step))

        own = self.store.load(self.session)
        if own and own["plan"] != path and not take_over:
            raise Refused(f"this session has a loop on {own['plan']}. End it first with `stop`, or add --take-over")
        others = self.store.others(self.session, root, path)
        replaced = [other["session"] for other, _ in others]
        if others and not take_over:
            other, active = others[0]
            raise Refused(
                f"session {other['session']} has a loop on {other['plan']}, last active {active}. Two sessions would "
                "overwrite each other. If the user says that it is abandoned, add --take-over"
            )
        state = next((s for s in [own] + [other for other, _ in others] if s and s["plan"] == path), None)
        if state is None:
            state = {"plan": path, "turns": 0, "reviews": 0, "agent": 0, "contract": parsed.contract, "told": ""}
            state["limit"] = max(FEWEST, min(MOST, 2 * len(parsed.unattended())))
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
            state.update(contract=plan.contract, told="")
        state.update(paused=False, stall=0, seen=finished(plan))
        self.store.save(state)
        if changed:
            return CHANGED
        return f"The loop goes on, turn {state['turns']} of {state['limit']}. {where(state, plan)}"

    def review(self, verdict):
        state = self.current(
            "There is nothing to record. If the work has not started yet, use `start` when it does. If the loop has ended, "
            "go on without it"
        )
        plan = read_plan(state["plan"], state["root"])
        if plan.next():
            raise Refused(f"step {plan.next().id} is still open. The review comes after the last step")
        if plan.contract != state["contract"]:
            raise Refused(CHANGED)
        if verdict == "approve":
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

    def stop(self, reason):
        state = self.store.load(self.session) or self.store.load(self.given)  # also one from before a /clear
        if state is None:
            raise Refused("there is no loop to stop")
        self.store.remove(state["session"])
        return f"The loop on {state['plan']} has ended: {reason}\nStart it again only when the user asks for it."

    def status(self):
        from git_guard import Repo

        state = self.store.load(self.session)
        lines = ["This session has no loop."]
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


CHANGED = (
    "The plan was changed while the loop runs, in more than its ticks and Notes. Unless the user has agreed to "
    "exactly this, show them what changed and ask with AskUserQuestion. If it is right, use the loop command with "
    "`continue`, otherwise undo it."
)


# --- Hooks ---


def on_stop(event, store, state):
    if state["paused"]:
        return None
    file = store.path(state["session"])
    tasks = [task for task in event.get("background_tasks") or () if task.get("status") not in ENDED]
    if any(task.get("type") in ("workflow", "subagent") for task in tasks):
        os.utime(file)  # the time of the file tells other sessions whether this one is still at work
        return None

    def end(reason):
        store.remove(state["session"])
        return {"systemMessage": f"The loop on {os.path.relpath(state['plan'], state['root'])} has ended: {reason}."}

    try:
        plan = read_plan(state["plan"], state["root"])
    except Refused as problem:
        return end(str(problem))
    if any(is_check(task.get("command") or "", plan) for task in tasks if task.get("type") == "shell"):
        os.utime(file)
        return None
    step = plan.next()
    if step and step.manual:
        return end(manual_end(step))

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
        text.append(
            "Go on without ending the turn. Ask for a decision of the user with AskUserQuestion. If an agent or a "
            "check in the background has not reported yet, end the turn and wait. If the user gave up the plan, use the loop "
            'command with `stop "<reason>"`.'
        )
    store.save(state)
    return {"hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": " ".join(text)}}


def is_check(command, plan):
    """Whether a background command ends together with the plan's checks. A server started after them does not."""
    checks = plan.checks + [check for step in plan.steps for check in step.checks]
    before = r"\s*(?:cd [^;&|\n]+(?:&&|;)\s*)?(?:\w+=\S*\s+)*(?:timeout \w+\s+)?"
    output = r"(?:\s*(?:&|\d)?>>?\s*(?:&\d|[^\s;&|]+))*"
    pipe = r"""(?:\s*\|\s*(?:tail|head|grep|tee)\b(?:"[^"\n]*"|'[^'\n]*'|\d?>&\d|[^;&|\n"'])*)*"""
    check = rf"[({{]?\s*(?:{'|'.join(map(re.escape, checks))})\s*;?\s*[)}}]?{output}{pipe}"
    return bool(checks and re.fullmatch(rf"{before}{check}(?:\s*&&\s*{check})*(?:\s*;\s*echo\b[^;&|\n]*)?\s*", command))


def on_session_start(event, store, state):
    source = event.get("source")
    if source == "resume" and state:
        state["paused"] = True
        store.save(state)
        text = (
            f"The loop on {state['plan']} is paused. Do not go on with the plan on your own. When the user wants to, "
            "use the loop command with `continue` first."
        )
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
    return {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}


def approved(event, data):
    """Whether this is one of the plugin's own commands and nothing else.

    Claude Code runs what this accepts without asking the user, so it accepts one form and leaves the rest to the
    normal permission rules: plain words with spaces between them, which no shell expands or splits, then this very
    script or plan.py, the plugin's own data directory, a known verb, and a plan inside the project.
    """
    call = event.get("tool_input") or {}
    command = call.get("command")
    if event.get("tool_name") != "Bash" or not isinstance(command, str) or call.get("dangerouslyDisableSandbox"):
        return False
    if not PLAIN.fullmatch(command):
        return False
    words = shlex.split(command)
    if words[:2] != ["python3", "-B"]:
        return False
    if words[2:4] == [os.path.join(SCRIPTS, "plan.py"), "check"]:
        return len(words) == 5 and is_plan(words[4], event)
    if words[2:5] != [os.path.join(SCRIPTS, "loop.py"), "--data", data] or words[5:6] != ["--session"]:
        return False
    if event.get("agent_id") or not SESSION.fullmatch("".join(words[6:7])):
        return False  # the loop belongs to the conversation, not to its agents
    try:
        _, options = parse(words[7:])
    except Refused:
        return False
    return is_plan(options["plan"], event) if "plan" in options else True


def is_plan(path, event):
    cwd = event.get("cwd") or os.getcwd()
    full = os.path.realpath(os.path.join(cwd, path))
    project = [os.path.realpath(folder) + os.sep for folder in (cwd, os.environ.get("CLAUDE_PROJECT_DIR")) if folder]
    return full.endswith(".md") and not path.startswith("-") and full.startswith(tuple(project))


def hook():
    event = json.load(sys.stdin.buffer)  # as bytes, because the locale may not be UTF-8
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    if is_off() or not data:
        return 0
    name = event.get("hook_event_name")
    answer = None
    if name == "PreToolUse":
        if approved(event, data):
            answer = {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "allow"}}
    else:
        store = Store(data)
        session = event.get("session_id")
        if os.path.isdir(store.folder) and (name == "SessionStart" or store.load(session)):
            with store.lock():
                answer = on_event(name, event, store, store.load(session))
    if answer:
        print(json.dumps(answer))
    return 0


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
        loop = Loop(args[1], args[3])
        with loop.store.lock():
            print(getattr(loop, "continue_" if verb == "continue" else verb)(**options))
    except Refused as problem:
        print(f"Refused: {problem}")
        return 1
    return 0


def main():
    try:
        return hook() if sys.argv[1:] == ["hook"] else command(sys.argv[1:])
    except Exception as error:  # a hook must never block the work because of its own fault
        print(f"loop: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
