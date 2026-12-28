"""Takes the drawn lines out of the question of an answered dialog, for Claude and for the summary in the terminal.

The skills put each part of a question under a line such as `── Files ─────`. The open dialog needs it. Later it is only
noise, so the result of the tool gets `Files:` instead. The other hooks read the event as it came, so what they keep and
compare is the question that was asked.

  PostToolUse of AskUserQuestion  react  the whole result with the questions cleaned, also where they are the keys of
                                         the answers and notes, or nothing

A line stays when it is not safe to change: in a code block, or not after an empty line. The whole result stays when two
questions would become the same, because their answers would be mixed up.

Needs Python 3.9 and only the standard library.
"""

import re

import common
from plan import FENCE

LABEL = r"[^─\s](?:[^─]*[^─\s])?"
FILLED = re.compile(rf"── ({LABEL}) ─+")
UNFILLED = re.compile(rf"── ({LABEL}) *")
# A label too long for a filling leaves a line at least this long. A shorter one without it is text of somebody else.
UNFILLED_FROM = 25


def react(event):
    response = event.get("tool_response")
    if common.is_off("answers") or not isinstance(response, dict):
        return None
    questions, answers, notes = (response.get(key) for key in ("questions", "answers", "annotations"))
    if not isinstance(questions, list) or not isinstance(answers, dict) or not isinstance(notes, (dict, type(None))):
        return None
    if not all(isinstance(question, dict) and isinstance(question.get("question"), str) for question in questions):
        return None
    texts = {question["question"]: cleaned(question["question"]) for question in questions}
    if all(old == new for old, new in texts.items()) or len(set(texts.values())) < len(texts):
        return None
    changed = [{**question, "question": texts[question["question"]]} for question in questions]
    output = {**response, "questions": changed, "answers": renamed(answers, texts)}
    if notes is not None:
        output["annotations"] = renamed(notes, texts)
    return {"output": output}


def renamed(by_question, texts):
    return {texts.get(question, question): value for question, value in by_question.items()}


def cleaned(text):
    """Return the text with `Label:` in place of each line with a label that is safe to change."""
    lines, fence = text.split("\n"), ""
    for number, line in enumerate(lines):
        if fence:
            end = line.strip()
            if end.startswith(fence) and set(end) == {fence[0]}:
                fence = ""
            continue
        opened = FENCE.match(line)
        if opened:
            fence = opened[1]
        elif number and not lines[number - 1]:
            lines[number] = labelled(line)
    return "\n".join(lines)


def labelled(line):
    found = FILLED.fullmatch(line) or len(line.rstrip(" ")) >= UNFILLED_FROM and UNFILLED.fullmatch(line)
    if not found:
        return line
    label = found[1]
    return label if label.endswith((":", "?", "!")) else f"{label}:"
