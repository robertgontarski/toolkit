#!/usr/bin/env python3
"""Searches the digests that history.py keeps, for the skill /toolkit:history.

  history_find.py --data DIR --session ID [--all] [--] [word ...]

DIR is the data directory of the plugin and ID the session that asks. Prints the sessions of the repository of the
working directory in which a prompt, a decision, the recap, a changed file or a command holds one of the words, or
without words the newest ones. --all searches every repository. Outside of a repository, or when git does not answer,
only the sessions of this very folder are searched. It writes nothing. The exit code is 2 for wrong use, otherwise 0.

Needs Python 3.9 and only the standard library.
"""

import argparse
import os
import re
import sys
import unicodedata
from typing import NamedTuple

import common
import reviews

SESSIONS = 10
LENGTH = 20_000  # characters of the whole output
# How a section begins in the digest, in the order of the output
SECTIONS = ("Decisions", "Recap", "Prompts", "Files changed", "git and gh commands")
MARK = re.compile(r"\s*(?:#+|[-*]) +")  # of a point or a heading
ENDED = re.compile(r"(?:\nEnded: [\d: -]+\n?)+\Z")
TIME = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d")


class Digest(NamedTuple):
    session: str
    path: str
    header: dict
    lines: list  # of (section, text)


# --- Reading ---


def digests(folder):
    names = os.listdir(folder) if os.path.isdir(folder) else []
    for name in names:
        session, ending = os.path.splitext(name)
        if ending == ".md" and common.SESSION.fullmatch(session):  # a recap has one more dot in its name
            path = os.path.join(folder, name)
            text = common.read(path)
            if text:
                yield parse(session, path, text)


def parse(session, path, text):
    head, *parts = ENDED.sub("", text).split("\n## ")
    header = dict(line[2:].split(": ", 1) for line in head.split("\n") if line.startswith("- ") and ": " in line)
    found = {name: [] for name in SECTIONS}
    for part in parts:
        title, *lines = part.split("\n")
        for name in SECTIONS:
            if title.startswith(name):
                found[name] += [MARK.sub("", line, count=1).strip() for line in lines if line.strip()]
    found["Decisions"].reverse()  # the newest first
    # Otherwise every search would find the earlier searches for the same
    found["Prompts"] = [line for line in found["Prompts"] if not line.startswith("/toolkit:history")]
    return Digest(session, path, header, [(name, line) for name in SECTIONS for line in found[name]])


def scope(everywhere):
    """Return a test whether a digest is to be searched, and the words for what is searched."""
    if everywhere:
        return lambda digest: True, "all repositories"
    here = os.path.realpath(os.getcwd())
    root, shared = reviews.repository(here)
    if not shared:
        return lambda digest: digest.header.get("Project") == here, ""
    listed = os.fsdecode(reviews.git(here, "worktree", "list", "--porcelain") or b"").split("\n")
    trees = {os.path.realpath(line[len("worktree ") :]) for line in listed if line.startswith("worktree ")}
    trees.add(root)  # git lists a submodule under another path

    def belongs(digest):
        header = digest.header
        # Digests of older versions do not name the repository
        return header["Repository"] == shared if "Repository" in header else header.get("Project") in trees

    return belongs, "this repository"


# --- Searching ---


def plain(text):
    return unicodedata.normalize("NFC", text).casefold()


def search(digest, words):
    """Return what sorts this session among the others, and its lines with one of the words. No words match all."""
    lines, hit = [], set()
    for section, text in digest.lines:
        found = {word for word in words if word in plain(text)}
        hit |= found
        if found or not words:
            lines.append((section, text))
    last = digest.header.get("Last activity", "")
    if not words:
        return (last,), lines
    times = [found[0] for name, text in lines if name == "Decisions" for found in [TIME.match(text)] if found]
    weighty = any(name in ("Decisions", "Recap") for name, _ in lines)
    return (len(hit), weighty, max(times, default=last)), lines


# --- The output ---


def count(number, noun):
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def show(digest, lines, current, room):
    """Return the entry of a session, with as many of its lines as there is room for, but at least one."""
    header = digest.header
    top = [
        f"## Session {digest.session}" + (" (this session)" if digest.session == current else ""),
        "",
        *(f"- {name}: {header.get(name, 'unknown')}" for name in ("Last activity", "Branch", "Project")),
        f"- To go on with it: `claude --resume {digest.session}`",
        f"- Digest: {digest.path}",
        "",
    ]
    room -= len("\n".join(top)) + 60  # for the line about what is left out
    shown = []
    for section, text in lines:
        line = f"- {section}: {text}"
        if len(line) >= room:
            if shown:
                break
            line = line[: max(room - 4, 0)] + "..."
        shown.append(line)
        room -= len(line) + 1
    left = len(lines) - len(shown)
    more = ["", f"{count(left, 'more line')} of this session left out."] if left else []
    return "\n".join([*top, *shown, *more])


def report(folder, current, everywhere, words):
    belongs, where = scope(everywhere)
    searched = [digest for digest in digests(folder) if belongs(digest)]
    results = [(*search(digest, words), digest) for digest in searched]
    results = [result for result in results if result[1] or not words]
    results.sort(key=lambda result: result[0], reverse=True)
    first = ""
    if not where:
        where = "this folder"
        first = f"Git finds no repository here, so only the sessions of the folder {os.path.realpath(os.getcwd())} "
        first += "were searched.\n"
    total = f"{count(len(searched), 'session')} of {where}"
    if not results:
        return f"{first}No match. Searched {total}."
    if words:
        first += f"{len(results)} of {total} match. The best match comes first."
    else:
        first += f"The newest of {total}."
    left = len(results) - SESSIONS
    last = f"{count(left, 'more session')} {'is' if left == 1 else 'are'} left out." if left > 0 else ""
    results = results[:SESSIONS]
    blocks, room = [first], LENGTH - len(first) - len(last) - 4
    for number, (_, lines, digest) in enumerate(results):
        share = room // (len(results) - number)  # what one session does not need is there for the next ones
        blocks.append(show(digest, lines, current, share - 2))
        room -= len(blocks[-1]) + 2
    return "\n\n".join([*blocks, last] if last else blocks)


def main(args):
    parser = argparse.ArgumentParser(prog="history_find.py", allow_abbrev=False)
    parser.add_argument("--data", required=True, metavar="DIR")
    parser.add_argument("--session", required=True, metavar="ID")
    parser.add_argument("--all", action="store_true", help="search every repository")
    parser.add_argument("words", nargs="*", metavar="word")
    given = parser.parse_args(args)
    if not given.data:  # a variable that nobody filled in
        parser.error("--data is empty")
    words = {plain(word.strip()) for word in given.words} - {""}
    print(report(os.path.join(given.data, "history"), given.session, given.all, words))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
