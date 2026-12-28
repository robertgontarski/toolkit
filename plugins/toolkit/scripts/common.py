"""What the hooks of this plugin share: the switch, the time they have, the files they keep, and where the project is.

Needs Python 3.9 and only the standard library.
"""

import json
import math
import os
import re
import time
from contextlib import contextmanager, suppress

SESSION = re.compile(r"[A-Za-z0-9_-]{1,100}")
HOOKS = (
    "git",  # git commands that lose work, force pushes, protected branches, secrets in a commit
    "commands",  # other dangerous commands: rm, SQL, docker, terraform, publishing, production hosts
    "confirm",  # commit, push and pull request need the user's yes
    "attribution",  # no text credits an AI
    "edit",  # edits on a protected branch, private and generated files, secrets in new text
    "format",  # the project's formatter in check mode after an edit
    "ide",  # the same guards for the MCP tools of an IDE
    "review",  # plans and finished work are judged by an agent that did not write them
    "session",  # what Claude is told when a session starts
    "context",  # a warning when the conversation gets very long
    "history",  # a short digest of every session
    "loop",  # /toolkit:develop --loop
    "answers",  # the question of an answered dialog without its drawn lines
)
# The end of every refusal that Claude must not go around
STOP = "Do not try another way to do this. Tell the user what was refused and why, and let them decide."
# Seconds for all modules together. Claude Code stops waiting after 10, and then the command runs without an answer.
TIME_LIMIT = 8
until = math.inf  # when the time for this event is over. hook.py sets it, a command line has no limit


def is_off(name):
    listed = os.environ.get("TOOLKIT_HOOKS_OFF", "").lower().replace(",", " ").split()
    return bool({name, "all"} & set(listed))


def time_left(most):
    """Return for how many seconds a program may still run, at most `most`. Raises TimeoutExpired when time is up."""
    left = until - time.monotonic()
    if left <= 0:
        from subprocess import TimeoutExpired  # late, because not every event starts a program

        raise TimeoutExpired("the hooks", TIME_LIMIT)
    return min(most, left)


def data_folder(name):
    """Return the folder with this name in the plugin's data directory, or None if Claude Code did not name one."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    return os.path.join(data, name) if data else None


def session_of(event):
    session = event.get("session_id")
    return session if isinstance(session, str) and SESSION.fullmatch(session) else None


@contextmanager
def locked(folder):
    """Hold off the other hook processes, because several events can come at the same time. Windows has no such lock."""
    os.makedirs(folder, exist_ok=True)
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(os.path.join(folder, ".lock"), "w") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def load(path, default):
    """Return the content of a JSON file. A missing or damaged file is the same as an empty one."""
    try:
        with open(path, encoding="utf-8") as file:
            found = json.load(file)
    except (OSError, ValueError):
        return default
    return found if isinstance(found, type(default)) else default


def read(*path):
    """Return the text of a file. One that is missing or cannot be read is the same as an empty one."""
    try:
        with open(os.path.join(*path), encoding="utf-8", errors="replace") as file:
            return file.read()
    except OSError:
        return ""


def save(path, content):
    """Replace a file in one step: with this text, or with anything else as JSON. Only the user can read it."""
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}"
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with open(handle, "w", encoding="utf-8", errors="replace") as file:  # what Claude writes can hold half an emoji
            file.write(text)
        os.replace(temporary, path)
    except OSError:
        os.remove(temporary)
        raise


def remove_old(folder, ending, days, keep=()):
    """Delete the files with this ending that are older than that, also below it and what a stopped `save` left."""
    name, before = re.compile(rf".*{re.escape(ending)}(?:\.\d+)?"), time.time() - days * 86400
    for place, _, files in os.walk(folder):
        for file in files:
            path = os.path.join(place, file)
            if name.fullmatch(file) and file not in keep:
                with suppress(OSError):  # another session may do the same right now
                    if os.path.getmtime(path) < before:
                        os.remove(path)


def within(path, folder):
    """Whether this path is the folder or lies in it. Both have to be real paths, without links and `..`."""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def project(event):
    """The directory the session was started in."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
