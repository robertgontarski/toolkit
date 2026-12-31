"""The commands of `gh stack` and `glab stack`, and how `gh` and `glab` write their options.

approvals.py and git_guard.py both have to know what a command of a stack does, so it stands here once. It reads the
words of a command only and asks git nothing. The verbs and options are those of gh-stack 0.3.0 and glab 1.119.

Needs Python 3.9 and only the standard library.
"""

import re
from typing import NamedTuple, Optional

from shell import Options

GROUPS = {"gh": ("stack",), "glab": ("stack", "stacks")}
EXTENSION = ("extension", "extensions", "ext")  # `gh extension exec stack` runs the same
ALIASES = {"gh": {"delete": "unstack"}, "glab": {"ls": "list", "new": "create"}}
# What a verb does, where no option changes it. A verb that is not here is "unknown".
EFFECTS = {
    "gh": {
        **dict.fromkeys(
            "init add view checkout modify rebase up down top bottom trunk switch feedback help completion".split(),
            "local",
        ),
        **dict.fromkeys(("push", "sync"), "push"),
        "submit": "both",
        "link": "link",
        **dict.fromkeys(("merge", "unstack"), "request"),
        "alias": "alias",
    },
    "glab": {
        **dict.fromkeys("create first last next prev move switch list infer delete help".split(), "local"),
        **dict.fromkeys(("save", "amend"), "commit"),
        "sync": "both",
        "reorder": "request",
    },
}
# These leave the branch and its commits as they are
STAYS = {
    "gh": ("push", "view", "link", "merge", "unstack", "alias", "feedback", "help", "completion"),
    "glab": ("list", "delete", "create", "help"),
}
MESSAGE = {"gh": ("m", "message"), "glab": ("d", "description", "m", "message")}
# The options that take the next word, besides `-R`
VALUES = {
    ("gh", "add"): MESSAGE["gh"],
    ("gh", "push"): ("remote",),
    ("gh", "sync"): ("remote",),
    ("gh", "submit"): ("remote",),
    ("gh", "link"): ("base", "remote"),
    ("gh", "merge"): ("merge-method",),
    ("glab", "save"): MESSAGE["glab"],
    ("glab", "amend"): MESSAGE["glab"],
    ("glab", "sync"): ("a", "assignee", "l", "label", "reviewer"),
}


class Stack(NamedTuple):
    """One command. The last four fields are about the commit that it makes."""

    tool: str
    verb: str  # not its alias
    options: Options
    effect: str  # "commit", "push", "both" (push and pull requests), "link", "request", "alias", "local" or "unknown"
    moves: bool  # whether it can change the branch or its commits
    message: Optional[str] = None
    amend: bool = False
    paths: tuple = ()
    takes: str = "nothing"  # what goes into the commit: "all", "tracked", "paths", "staged" or "nothing"


def next_name(args, skipped):
    """Take the next word that is no option: gh and glab accept `-R owner/name` in front of each of their names."""
    while args and args[0].startswith("-"):
        skipped.append(args.pop(0))
        if skipped[-1] in ("-R", "--repo") and args:
            skipped.append(args.pop(0))
    return args.pop(0) if args else ""


def is_switched_off(word, valued):
    """Whether this is an option such as `--draft=false`."""
    name, _, value = word.partition("=")
    return word.startswith("--") and name[2:] not in valued and value.lower() in ("false", "f", "0")


def is_short_off(word, valued):
    """The same for one letter, `-h=false`. Its value is not to be read as more letters."""
    found = re.fullmatch(r"-(\w)=(?:false|f|0)", word, re.IGNORECASE)
    return bool(found) and found[1] not in valued


def read(words):
    """Return the `Stack` of a command, or None if it is none, or only asks for help."""
    tool, args, skipped = words.program, list(words[1:]), []
    if tool not in GROUPS:
        return None
    group = next_name(args, skipped)
    if tool == "gh" and group in EXTENSION:
        if next_name(args, skipped) != "exec":
            return None
        group = next_name(args, skipped)
    verb = next_name(args, skipped) if group in GROUPS[tool] else ""
    if not verb:
        return None
    verb = ALIASES[tool].get(verb, verb)
    valued = (*VALUES.get((tool, verb), ()), "R", "repo")
    args = [word for word in skipped + args if not is_switched_off(word, valued) and not is_short_off(word, valued)]
    # Unlike git, these two accept no abbreviations
    names = [word[2:].partition("=")[0] for word in args if word.startswith("--")]
    options = Options(args, names=names, values=valued)
    # Only a word of its own asks for help: `-mhotfix` of a verb that is not known has an "h" in its value
    others = [*(value for _, value in options.given), *(options.paths or [])]
    if options.has("help") or args.count("-h") > others.count("-h"):
        return None
    effect = EFFECTS[tool].get(verb, "unknown")
    if verb == "unstack" and options.has("local") or verb == "alias" and options.has("remove"):
        effect = "local"
    elif verb == "reorder" and options.has("abort"):
        effect = "local"
    elif tool == "glab" and verb == "sync" and options.has("skip-push"):
        effect = "local"
    elif tool == "glab" and verb == "sync" and options.has("skip-mr-creation"):
        effect = "push"
    message = options.value(*MESSAGE[tool])
    if tool == "gh" and verb == "add" and (message or options.has("A", "all", "u", "update")):
        effect = "commit"
    stack = Stack(tool, verb, options, effect, verb not in STAYS[tool])
    if effect != "commit":
        return stack
    paths = ()
    if tool == "gh":
        takes = "all" if options.has("A", "all") else "tracked" if options.has("u", "update") else "staged"
    elif verb == "amend" and options.has("reword"):
        takes = "nothing"
    elif options.has("a", "all"):
        takes = "tracked"  # glab ignores the paths then
    else:
        paths = tuple(options.args + (options.paths or []))
        takes = "paths" if paths else "staged"
    return stack._replace(message=message, amend=verb == "amend", paths=paths, takes=takes)
