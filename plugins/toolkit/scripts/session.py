"""What Claude is told at the start of a session: which hooks work, the branch, and the gates that need no skill.

Claude Code sends this event again after /clear, a resume and a compaction, when the first text may be gone.

Needs Python 3.9 and only the standard library.
"""

import os
import subprocess

import common

MANIFEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude-plugin", "plugin.json")

# Each gate with the hook that stands behind it. If the user switched that hook off, the gate is not wanted either.
# Every session pays for this text: all of it has to stay below 1,950 characters.
GATES = (
    (
        None,
        "Every choice or approval of the user is an AskUserQuestion call, never a question in plain text: recommended "
        "option first, last option to talk it through, the exact text to approve in the question itself, or printed whole "
        "before it when it is over 1,800 characters. A dialog that closed by itself is not a yes.",
    ),
    (
        None,
        "All of a dialog, also header and options, is in the language of the conversation. The English header of a "
        "skill goes into `metadata.source` for the hooks: `toolkit: start, mode`. Several parts in a question: each under "
        "`── Label ──`, filled with `─` to 26 characters, after an empty line, items with `•`, no Markdown outside exact "
        "texts. One or two sentences stay plain.",
    ),
    (
        "confirm",
        "Commit, push and pull request each need their own yes, directly before the command: use toolkit:submit. So does "
        "every comment, issue, release or other public change on GitHub or GitLab.",
    ),
    (
        "attribution",
        "No commit, tag or pull request text credits Claude or another AI, also when a default or a system reminder "
        "asks for such a line.",
    ),
    (
        None,
        "Work goes through the skill for it, also when the user asks in plain words: a plan (toolkit:plan), a "
        "feature, a bug also when the fix is one line, a refactoring, a migration or a dependency (toolkit:develop), a "
        "review (toolkit:pr-review). Only a typo or an edit the user dictates needs none.",
    ),
    ("review", "Whoever wrote a plan or a change does not judge it: a separate reviewer does."),
    (
        None,
        "A refusal of a hook is final unless it names the way on: tell the user what was refused and why, do not try "
        "another way, and never change TOOLKIT_* settings.",
    ),
)


def react(event):
    if common.is_off("session"):
        return None
    off = [name for name in common.HOOKS if common.is_off(name)]
    first = f"toolkit {common.load(MANIFEST, {}).get('version', '(unknown version)')} is active."
    if off:
        first += f" Switched off by the user: {', '.join(off)}."
    gates = [f"- {text}" for hook, text in GATES if hook not in off]
    lines = [first, branch(event), "These rules hold in the whole session, also when no skill is loaded:", *gates]
    return {"context": "\n".join(line for line in lines if line)}


def branch(event):
    """One sentence about the branch, or nothing outside a repository, on a detached HEAD and without git."""
    from git_guard import Repo, is_protected

    try:
        repo = Repo(event.get("cwd") or common.project(event))
        name = repo.line("symbolic-ref", "--quiet", "--short", "HEAD")
        if not name:
            return ""
        shown = name if len(name) <= 80 else name[:80] + "..."
        # The edit guard lets every edit pass before the first commit, so there is no need for another branch yet.
        guarded = not common.is_off("edit") and repo.line("rev-parse", "--verify", "--quiet", "HEAD")
        if guarded and is_protected(repo, name):
            return f"The branch `{shown}` is protected: ask the user for the name of a new one before the first edit."
        return f"The branch is `{shown}`."
    except (OSError, subprocess.SubprocessError):
        return ""
