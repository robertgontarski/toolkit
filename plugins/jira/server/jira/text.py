"""Markdown pieces shared by the tools, and the conversion of Jira wiki markup to Markdown."""

import json
import re

LONG = 80


def one_line(text):
    return " ".join(str(text).split())


def clip(text, limit=LONG):
    text = one_line(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def is_long(text):
    return "\n" in text or len(text) > LONG


def table(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(one_line(c).replace("|", "\\|") for c in line) + " |" for line in lines)


def fence(text, language=""):
    ticks = "`" * max(3, *(len(run) + 1 for run in re.findall(r"`+", text)), 3)
    return f"{ticks}{language}\n{text}\n{ticks}"


def arguments_block(tool, arguments):
    """The end of every preview: what to pass to the tool that writes."""
    return (
        f"### Arguments for {tool}\n{fence(json.dumps(arguments, indent=2, ensure_ascii=False), 'json')}\n\n"
        f"Nothing is written yet. Show this preview to the user, then call {tool} with exactly these arguments."
    )


def label(value):
    """A short readable form of any value of a Jira field."""
    if value is None or value in ("", [], {}):
        return "(empty)"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        for key in ("displayName", "value", "name", "key"):
            if value.get(key):
                child = value.get("child")
                return f"{value[key]} / {label(child)}" if isinstance(child, dict) else str(value[key])
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return ", ".join(label(item) for item in value)
    return str(value)


def person(user):
    if not isinstance(user, dict) or not (user.get("name") or user.get("displayName")):
        return "nobody"
    name = user.get("displayName") or user["name"]
    return f"{name} ({user['name']})" if user.get("name") else name


CODE = re.compile(r"\{(code|noformat)(?::([^}]*))?\}(.*?)\{\1\}", re.S)
MONO = re.compile(r"\{\{(.+?)\}\}")
KEPT = re.compile("\0(\\d+)\0")


def to_markdown(wiki):
    """Convert the common constructs of wiki markup. Anything else stays as it is."""
    kept = []

    def keep(text):
        kept.append(text)
        return f"\0{len(kept) - 1}\0"

    def keep_code(match):
        options = (match[2] or "").split("|")
        language = next((o for o in options if o and "=" not in o), "") if match[1] == "code" else ""
        return "\n" + keep(fence(match[3].strip("\n"), language.strip())) + "\n"

    text = (wiki or "").replace("\0", "").replace("\r\n", "\n").replace("\r", "\n")
    # Code is set aside first, so that nothing below changes it.
    text = CODE.sub(keep_code, text)
    text = MONO.sub(lambda m: keep(f"`{m[1]}`"), text)
    text = re.sub(r"\{quote\}(.*?)\{quote\}", _quote, text, flags=re.S)
    text = re.sub(r"\{color(?::[^}]*)?\}|\{panel(?::[^}]*)?\}", "", text)
    # Lists before headings: "#" is a numbered item in wiki markup and a heading in Markdown.
    text = re.sub(r"(?m)^[ \t]*([*#-]{1,6})[ \t]+(?=\S)", _list_item, text)
    text = re.sub(r"(?m)^[ \t]*h([1-6])\.[ \t]*", lambda m: "#" * int(m[1]) + " ", text)
    text = re.sub(r"(?m)^bq\.[ \t]*", "> ", text)
    text = re.sub(r"!([^!\s|][^!\n|]*\.\w{2,5})(?:\|[^!\n]*)?!", r"[image: \1]", text)
    text = re.sub(r"\[~([^\]\n]+)\]", r"@\1", text)
    text = re.sub(r"\[([^|\]\n]+)\|([^|\]\n]+)(?:\|[^\]\n]*)?\]", r"[\1](\2)", text)
    text = re.sub(r"\[((?:https?|ftp|mailto):[^\]\n]+)\]", r"<\1>", text)
    text = re.sub(r"(?<![\w*])\*(?![\s*])([^*\n]+?)(?<!\s)\*(?![\w*])", r"**\1**", text)
    text = _tables(text)
    return KEPT.sub(lambda m: kept[int(m[1])], text).strip("\n")


def _quote(match):
    return "\n" + "\n".join(f"> {line}" for line in match[1].strip("\n").split("\n")) + "\n"


def _list_item(match):
    marks = match[1]
    if set(marks) == {"-"} and len(marks) > 1:  # a dash or a horizontal line
        return match[0]
    return "    " * (len(marks) - 1) + ("1. " if marks[-1] == "#" else "- ")


def _tables(text):
    lines, inside = [], False
    for line in text.split("\n"):
        row = line.strip()
        if not (len(row) > 2 and row.startswith("|") and row.endswith("|")):
            lines.append(line)
            inside = False
            continue
        cells = [cell.strip() for cell in re.split(r"\|\|?", row)[1:-1]]
        lines.append("| " + " | ".join(cells) + " |")
        if not inside:
            lines.append("| " + " | ".join(["---"] * len(cells)) + " |")
            inside = True
    return "\n".join(lines)
