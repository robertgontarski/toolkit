"""Markdown pieces shared by the tools."""

import difflib
import re

LONG = 100


def one_line(text):
    return " ".join(str(text).split())


def clip(text, limit=LONG):
    text = one_line(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def table(rows):
    """A Markdown table. The first row is the header; the cells are Markdown already."""
    lines = [rows[0], ["---"] * len(rows[0]), *rows[1:]]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines)


def facts(rows):
    """A two-column table of names and plain values."""
    return table([("Field", "Value"), *((name, one_line(value).replace("|", "\\|")) for name, value in rows)])


def fence(text, info=""):
    longest = max(map(len, re.findall(r"`+", text)), default=0)
    ticks = "`" * max(3, longest + 1)
    return f"{ticks}{info}\n{text}\n{ticks}"


def diff(before, after):
    """The changed lines of two texts with one line around them, or "" when they are the same."""
    lines = list(difflib.unified_diff(before.split("\n"), after.split("\n"), lineterm="", n=1))[2:]
    return fence("\n".join("..." if line.startswith("@@") else line for line in lines), "diff") if lines else ""
