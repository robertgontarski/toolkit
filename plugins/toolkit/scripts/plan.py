#!/usr/bin/env python3
"""Reads a plan file and says whether it can be worked through step by step.

  plan.py check <plan>    print the problems with their line numbers, or where the plan stands and its contract

The contract is a short code that changes when anything but the progress does: ticks, `Branch:`, `Base:` and Notes. The
verdicts of the plan reviewers belong to it, see reviews.py.

Run it anywhere inside the repository that the plan changes. Exit code 0 means ready, 1 problems, 2 not readable.

  # Plan: Limit requests per IP
  Branch: feature/rate-limit                              both lines are written when the work starts
  Base: 1a2b3c4

  ## Goal
  One client can no longer slow the API down for the others.
  ## Acceptance criteria
  - A1: The 101st request from one IP within a minute gets 429.
  ## Out of scope
  - A limit shared by several instances
  ## Steps
  - [ ] 1. Count requests per IP
    - files: `src/limit.js` (new), `src/server.js`        relative to the root of the repository
    - check: `node --test test/limit.test.js`             one command, repeat the key for more
    - covers: A1
    - Follow the shape of `src/users.js`.                 any other bullet is a detail
  - [ ] 2. Raise the limit for the monitoring
    - manual: needs access to the production proxy
  ## Checks
  - `npm test`

A step names every file it changes and every command that proves it, unless it is manual. The keys stand directly
below the title. Only the exit code of a command counts, so there are no words next to it, and one with grep, find,
diff or test ends with `|| false`, because Claude Code does not show when those exit with 1. Commands run from the
root of the repository: `(cd api && npm test)` for a package below it. Other sections are optional: Open questions has
to be empty, and Notes, the last one, collects what came up during the work. Ticked boxes and Notes are the only record
of progress.

What looks like a step, a key or a command but cannot be read is a problem: an unattended run would pass it by.

Needs Python 3.9 and only the standard library.
"""

import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED = ("Goal", "Acceptance criteria", "Out of scope", "Steps", "Checks")
KNOWN = {name.lower() for name in REQUIRED} | {"assumptions", "decisions", "risks", "open questions", "notes"}
ITEM = r"(?:[-*+]|\d+[.)])\s+"
BULLET = re.compile(rf"(\s*){ITEM}(.*)")
FENCE = re.compile(rf"\s*(?:{ITEM})?(`{{3,}}(?!.*`)|~{{3,}})")
HEADING = re.compile(r"(#{1,6})\s+(.+?)[\s#]*$")
HEADER = re.compile(r"\W*(Branch|Base)\W*:\W*(.*?)\W*", re.IGNORECASE)
STEP = re.compile(r"\[([ xX])\]\s+\W*(?:step\s+)?(\d+)[.):]\W*?\s+(.+)", re.IGNORECASE)
KEY = re.compile(r"[*_`]*(files?|checks?|covers|manual)[*_`]*\s*:[*_]*\s*(.*)", re.IGNORECASE)
BOX = re.compile(r"\[[ xX]?\]")
LOST = re.compile(
    rf"\s*[-–—*+•]?\s*(?:{BOX.pattern}|[*_`]*(?:files?|checks?|covers|manual|A\d+)[*_`]*\s*:)", re.IGNORECASE
)
MANUAL_TITLE = re.compile(r"manual\W*:|manually\b|.*[(\[]\s*manual", re.IGNORECASE)
MANUAL = re.compile(r"\W*manual(?:ly)?\b", re.IGNORECASE)
LABELLED = re.compile(r"\W*(files?|checks?|covers)\s*(?:\d+|\([^)]*\))\W*:", re.IGNORECASE)
CRITERION = re.compile(r"(?:\[[ xX]\]\s*)?[*_`]*(A\d+)\b[*_`]*\s*[:.)–—-]*[*_`]*\s*(.*)", re.IGNORECASE)
COVERED = re.compile(r"\bA(\d+)\b(?:[\s*`]*(?:-|–|—|\.{2,}|to)[\s*`]*A(\d+)\b)?", re.IGNORECASE)
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
REMARK = re.compile(CODE.pattern + r"|\([^()]*(?:\([^()]*\)[^()]*)*\)")
NEW = re.compile(r"[\s*_]*\(\s*new\b[^)]*\)", re.IGNORECASE)
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
SILENT = re.compile(r"(?:^|[|&;(]\s*)(?:\w+=\S*\s+)*(?:[ef]?grep|rg|find|diff|test|\[|git\s[^|&;]*\b(?:diff|grep))\s")
LOUD = re.compile(r"\|\|\s*(?:false|exit [1-9]\d*)$")
SETTLED = re.compile(r"\W*(?:none\b[^?]{0,40}|n/?a|nothing|no open questions)?\W*", re.IGNORECASE)


@dataclass
class Step:
    id: str
    title: str
    line: int
    done: bool
    files: list = field(default_factory=list)  # (path, is new)
    checks: list = field(default_factory=list)
    covers: list = field(default_factory=list)
    manual: str = ""  # why a person has to do it


@dataclass
class Plan:
    title: str = ""
    branch: str = ""
    base: str = ""
    criteria: dict = field(default_factory=dict)  # id -> text
    steps: list = field(default_factory=list)
    checks: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # (line, text), line 0 is the plan as a whole
    contract: str = ""  # changes when anything but the progress does

    def next(self):
        return next((step for step in self.steps if not step.done), None)

    def unattended(self):
        """The open steps that need no person: those before the first open manual one."""
        steps = []
        for step in self.steps:
            if step.manual and not step.done:
                break
            if not step.done:
                steps.append(step)
        return steps


def read(path, root):
    """Parse the plan. The paths in it are checked against `root`. Raises OSError or UnicodeError."""
    return parse(Path(path).read_text(encoding="utf-8-sig"), Path(root))


def parse(source, root):
    plan = Plan()
    sections, filled = split(plan, source)
    for required in REQUIRED:
        if required.lower() not in sections:
            plan.problems.append((0, f"the section '## {required}' is missing"))
        elif required.lower() not in filled:
            plan.problems.append((0, f"the section '## {required}' is empty"))
    for name, kind, form in (
        ("Acceptance criteria", "criterion", "- A1: what can be observed"),
        ("Steps", "step", "- [ ] 1. Title"),
        ("Checks", "command", "- `command`"),
    ):
        if name.lower() in filled and not bullets(sections[name.lower()]):
            plan.problems.append((0, f"{name} has no {kind}: write each one as {form}"))
    read_criteria(plan, bullets(sections.get("acceptance criteria", [])))
    read_steps(plan, bullets(sections.get("steps", [])))
    commands = bullets(sections.get("checks", []))
    for number, indent, text in commands:
        if indent <= commands[0][1] + 1:  # what is nested below a command is a detail
            add_command(plan, plan.checks, number, text)
    for number, line in sections.get("open questions", []):
        if not SETTLED.fullmatch(line):
            plan.problems.append((number, "an open question is left: ask the user and move the answer to Decisions"))
            break
    for name in ("steps", "acceptance criteria"):
        for number, line in sections.get(name, []):
            if LOST.match(line) and not BULLET.match(line):
                plan.problems.append((number, "this line is not a bullet and would be passed by: start it with '- '"))
    for name in sections.keys() - {"steps", "acceptance criteria", "notes"}:
        for number, _, text in bullets(sections[name]):
            if BOX.match(text):
                plan.problems.append((number, "nobody works on a step outside of '## Steps': move it there"))
    check_coverage(plan)
    check_files(plan, root)
    plan.problems.sort(key=lambda problem: problem[0])
    return plan


def split(plan, source):
    """Return the lines of every section, and the names of those with content. Set the title, header and contract.

    Code blocks, comments and headings below a section become empty lines, so that they end a wrapped bullet.
    """
    sections, filled, contract = {}, set(), []
    name, level, fence, comment = "", 2, "", False
    for number, line in enumerate(source.split("\n"), 1):
        line = text = line.rstrip()
        content = bool(line)
        mark = None if comment else FENCE.match(line)
        if fence:
            fence, text = "" if mark and mark[1].startswith(fence) else fence, ""
        elif mark:
            fence, text = mark[1], ""
        elif comment or line.lstrip().startswith("<!--"):
            comment, text, content = "-->" not in line, "", False

        heading = HEADING.match(text)
        if heading:
            depth, words = len(heading[1]), heading[2].strip("*:")
            title = "open questions" if words.lower().startswith("open question") else words.lower()
            text, content = words if name == "open questions" else "", False
            starts = depth <= level or title == "open questions"
            if depth == 1:
                plan.title = plan.title or re.sub(r"^plan\s*:\s*", "", words, flags=re.IGNORECASE)
            elif starts and (name != "notes" or title in KNOWN):
                if title in sections and title != "notes":
                    plan.problems.append((number, f"there is a second section '{words}'"))
                name, level, text = title, max(depth, 2), ""
        header = None if name else HEADER.fullmatch(text)
        if header:
            if not re.search(r"\s", header[2]):
                setattr(plan, header[1].lower(), header[2])
            continue
        if content:
            filled.add(name)
        sections.setdefault(name, []).append((number, text))
        if line and name != "notes":
            contract.append(re.sub(r"^(\s*\S+\s+)\[[xX]\]", r"\1[ ]", line))
    plan.contract = hashlib.sha256("\n".join(contract).encode()).hexdigest()[:16]
    return sections, filled


def contract(source):
    """Return only the contract, without checking anything."""
    plan = Plan()
    split(plan, source)
    return plan.contract


def bullets(lines):
    """Return [line number, indent, text] of every bullet, with its wrapped lines joined to it."""
    found, joined = [], False
    for number, line in lines:
        match = BULLET.match(line)
        if match:
            found.append([number, len(match[1].expandtabs(4)), match[2]])
        elif line and joined:
            found[-1][2] = found[-1][2].rstrip("\\ ") + " " + line.strip()
        joined = bool(match or line and joined)
    return found


def read_criteria(plan, found):
    top = min((indent for _, indent, _ in found), default=0)
    for number, indent, text in found:
        match = CRITERION.match(text)
        if match and match[1].upper() in plan.criteria:
            plan.problems.append((number, f"the criterion {match[1].upper()} appears twice"))
        elif match:
            plan.criteria[match[1].upper()] = match[2]
        elif indent <= top:
            plan.problems.append((number, "the criterion has no id: write it as - A1: what can be observed"))


def read_steps(plan, found):
    top = min((indent for _, indent, _ in found), default=0)
    keys = []  # for each step: [key, line, [(line, value)]]
    step = level = entry = None
    inner = False
    for number, indent, text in found:
        if indent <= top + 1:
            step, level, entry, inner = read_title(plan, number, text), None, None, False
            if step:
                plan.steps.append(step)
                keys.append([])
            continue
        if step is None:
            continue
        level = indent if level is None else level
        match = KEY.match(text)
        if inner and match:
            plan.problems.append((number, "this belongs to a step inside a step: move that one to the left"))
            inner = False
        if indent > level + 1:  # below a key without a value it is one, anywhere else it is a detail
            if entry:
                entry[2].append((number, text))
            continue
        entry, inner = None, bool(STEP.match(text))
        if match:
            entry = [match[1].lower().rstrip("s"), number, [(number, match[2])] if match[2] else []]
            keys[-1].append(entry)
            entry = None if match[2] else entry
        elif MANUAL.match(text):
            plan.problems.append((number, "only a detail so far: write 'manual: why' if a person does it"))
        elif LABELLED.match(text):
            plan.problems.append((number, "only a detail so far: write the key without a label"))
    for step, entries in zip(plan.steps, keys):
        fill_step(plan, step, entries)


def read_title(plan, number, text):
    match = STEP.match(text)
    if not match:
        plan.problems.append((number, "this is not a step: write it as - [ ] 1. Title"))
        return None
    if any(other.id == match[2] for other in plan.steps):
        plan.problems.append((number, f"step {match[2]} appears twice"))
    if "~~" in text:
        plan.problems.append((number, f"step {match[2]} is struck out: remove it"))
    return Step(match[2], match[3].strip("* "), number, match[1] != " ")


def fill_step(plan, step, entries):
    for key, _, values in entries:
        if key == "manual":
            reason = " ".join(text for _, text in values).strip()
            step.manual = "" if reason.lower() in ("no", "none", "false", "n/a", "-") else reason or "no reason given"
    for key, number, values in entries:
        for line, text in values:
            if key == "cover":
                for first, last in COVERED.findall(text):
                    step.covers += [f"A{n}" for n in range(int(first), min(int(last or first), int(first) + 99) + 1)]
            elif key == "file":
                step.files += paths(text)
            elif key == "check" and not step.manual:
                add_command(plan, step.checks, line, text)
        if key == "check" and not values:
            plan.problems.append((number, "write the command in backticks on the line of 'check:'"))
    if step.manual:
        return
    if MANUAL_TITLE.match(step.title):
        plan.problems.append((step.line, f"step {step.id} sounds manual: write 'manual: why' below it, or reword it"))
    if not step.files:
        plan.problems.append((step.line, f"step {step.id} names no file in 'files:', or 'manual:' if a person does it"))
    if not any(key == "check" for key, _, _ in entries):
        plan.problems.append((step.line, f"step {step.id} has no 'check:', or 'manual:' if a person does it"))


def add_command(plan, commands, number, text):
    text = REMARK.sub(lambda match: match[0] if match[1] else "", text)
    code = [match[2].strip() for match in CODE.finditer(text)]
    if len(code) == 1 and re.fullmatch(r"[^\w~]*", CODE.sub("", text)):
        commands.append(code[0])
        bare = QUOTED.sub("''", code[0])  # the name of a test can contain these words too
        if SILENT.search(bare) and not LOUD.search(bare):
            plan.problems.append((number, "end the command with `|| false`, or Claude Code does not show when it fails"))
    else:
        plan.problems.append((number, "write one command in backticks and nothing else, only its exit code counts"))


def paths(text):
    """Return (path, is new) for every path in backticks, or between commas when there are no backticks."""
    text = REMARK.sub(lambda match: match[0] if match[1] else " (new)" if NEW.match(match[0]) else "", text)
    code = list(CODE.finditer(text))
    if code:
        found = [(NEW.sub("", match[2]), bool(NEW.search(match[2]) or NEW.match(text, match.end()))) for match in code]
    else:
        found = [(NEW.sub("", part), bool(NEW.search(part))) for part in text.split(",")]
    found = [(re.sub(r":\d+(?:-\d+)?$", "", path.strip()), new) for path, new in found]
    return [(path, new) for path, new in found if path.lower() not in ("", "-", "none", "n/a")]


def check_coverage(plan):
    covered = {name for step in plan.steps for name in step.covers}
    for step in plan.steps:
        for name in step.covers:
            if name not in plan.criteria:
                plan.problems.append((step.line, f"step {step.id} covers {name}, which is not a criterion"))
    for name in plan.criteria:
        if name not in covered:
            plan.problems.append((0, f"no step covers {name}"))


def check_files(plan, root):
    """A listed file has to exist, unless it is new or an earlier step creates it."""
    created = []
    started = plan.next() if plan.base else None  # this step may have moved or deleted its files already
    for step in plan.steps:
        for path, new in step.files:
            if step.manual or step.done or step is started:
                problem = ""
            elif Path(path).is_absolute() or path.startswith("~") or ".." in Path(path).parts:
                problem = "is not a path relative to the root of the repository"
            elif new or exists(root, path) or any(is_below(path, other) for other in created):
                problem = ""
            else:
                problem = "does not exist: correct the path or mark it (new)"
            if problem:
                plan.problems.append((step.line, f"step {step.id}: `{path}` {problem}"))
            if new:
                created.append(path)


def exists(root, path):
    if (root / path).exists():
        return True
    try:  # only * makes a pattern, the brackets of pages/[id].tsx are part of the name
        return "*" in path and any(root.glob(path.rstrip("/").replace("[", "[[]")))
    except ValueError:
        return False


def is_below(path, other):
    return Path(path) == Path(other) or Path(other) in Path(path).parents


def repository():
    done = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
    return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else Path.cwd()


def describe(plan):
    done = sum(step.done for step in plan.steps)
    lines = [f"OK: {done} of {len(plan.steps)} steps done"]
    step = plan.next()
    if step is None:
        return lines + ["Next: the commands under Checks"]
    lines.append(f"Next: {step.id}. {step.title}" + (f" (manual: {step.manual})" if step.manual else ""))
    ready = plan.unattended()
    if ready:
        lines.append("Can run unattended: " + ", ".join(step.id for step in ready))
    return lines


def main(args):
    if len(args) != 2 or args[0] != "check":
        print("usage: plan.py check <plan>", file=sys.stderr)
        return 2
    try:
        plan = read(args[1], repository())
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        print(f"cannot read the plan: {error}", file=sys.stderr)
        return 2
    if plan.problems:
        for line, problem in plan.problems:
            print(f"{args[1]}:{line}: {problem}" if line else f"{args[1]}: {problem}")
        return 1
    print("\n".join(describe(plan)))
    print(f"Contract: {plan.contract}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
