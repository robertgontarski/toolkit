"""Convert Markdown to storage format.

Supported: headings, paragraphs, line breaks, lists, quotes, code, tables, rules, links, images,
bold, italic and strikethrough, as in GitHub's Markdown, and alerts such as "> [!WARNING] Title",
which become panels. Text that is not markup stays text. What would be lost or would break the
page is refused with an explanation.
"""

import re
from urllib.parse import unquote

from atlassian.errors import ToolError

from .storage import BARE_URL, LANGUAGES, MARK, PANELS

FENCE = re.compile(r"(`{3,}(?=[^`]*$)|~{3,})[ \t]*(.*?)\s*$")
HEADING = re.compile(r"(#{1,6})(?:[ \t]+(.*?))??(?:[ \t]+#+)?[ \t]*$")
RULE = re.compile(r"([-*_])(?:[ \t]*\1){2,}[ \t]*$")
MARKER = re.compile(r"([-+*]|(\d{1,9})[.)])([ \t]+|$)")
TABLE_RULE = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
ALERT = re.compile(r"\[!(\w+)\][ \t]*(.*)$")
ALERTS = {**{name: name for name in PANELS}, "important": "note", "caution": "warning"}
ALIASES = {alias: name for name, others in LANGUAGES.items() for alias in [name, *others.split()]}

SPECIAL = re.compile(r"[\\`*_~\[!<\n]|https?://")
AUTOLINK = re.compile(r"<((?:https?://|mailto:)[^\s<>]+)>", re.I)
BREAK = re.compile(r"<br\s*/?>", re.I)
TARGET = re.compile(
    r"""\(\s*(?:<([^<>\n]*)>|((?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*))(?:\s+(?:"[^"]*"|'[^']*'))?\s*\)"""
)
SCHEME = re.compile(r"([a-z][a-z0-9+.-]*):", re.I)
SCHEMES = ("http", "https", "mailto", "ftp", "tel", "attachment")
PUNCTUATION = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
STRIKE = 'span style="text-decoration: line-through;"'
TAGS = {("*", 1): "em", ("*", 2): "strong", ("_", 1): "em", ("_", 2): "strong", ("~", 2): STRIKE}


def to_storage(markdown):
    lines = markdown.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "".join(html for _, html in _blocks(lines))


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _attribute(text):
    return _escape(text).replace('"', "&quot;")


def _cdata(text):
    return f"<![CDATA[{text.replace(']]>', ']]]]><![CDATA[>')}]]>"


# Blocks


def _indent(line):
    """The width of the leading white space. A tab ends at the next multiple of 4."""
    width = 0
    for character in line:
        if character not in " \t":
            break
        width += 4 - width % 4 if character == "\t" else 1
    return width


def _dedent(line, columns):
    """Remove up to `columns` columns of leading white space."""
    width = 0
    for position, character in enumerate(line):
        if width >= columns or character not in " \t":
            return " " * (width - columns) + line[position:]
        width += 4 - width % 4 if character == "\t" else 1
    return " " * (width - columns)


def _fence_opens(line):
    """The match of the line that opens a code block, or None."""
    return FENCE.match(line.lstrip(" ")) if _indent(line) < 4 else None


def _fence_closes(line, mark):
    text = line.strip()
    return _indent(line) < 4 and len(text) >= len(mark) and set(text) == {mark[0]}


def _interrupts(lines, i):
    """Whether line i ends the paragraph before it."""
    line = lines[i]
    if _indent(line) > 3:
        return False
    text = line.strip()
    marker = MARKER.match(text)
    return bool(
        FENCE.match(text)
        or HEADING.match(text)
        or RULE.match(text)
        or text.startswith(">")
        or (marker and text != marker[0].strip() and marker[2] in (None, "1"))
        or _is_table(lines, i)
    )


def _blocks(lines):
    """A list of (kind, storage format)."""
    made, i = [], 0
    while i < len(lines):
        line = lines[i]
        text = line.strip()
        if not text:
            i += 1
        elif _indent(line) > 3:
            end = i
            while end < len(lines) and (not lines[end].strip() or _indent(lines[end]) > 3):
                end += 1
            code = "\n".join(_dedent(part, 4) for part in lines[i:end]).rstrip()
            made.append(("code", _code(code, "")))
            i = end
        elif _fence_opens(line):
            opening = _fence_opens(line)
            end = next((n for n in range(i + 1, len(lines)) if _fence_closes(lines[n], opening[1])), None)
            if end is None:
                raise ToolError(f"The code block that starts with {text[:60]!r} is never closed.")
            code = "\n".join(_dedent(part, _indent(line)) for part in lines[i + 1 : end])
            made.append(("code", _code(code, opening[2])))
            i = end + 1
        elif HEADING.match(text):
            found = HEADING.match(text)
            level = len(found[1])
            if found[2]:
                made.append(("heading", f"<h{level}>{inline(found[2])}</h{level}>"))
            i += 1
        elif RULE.match(text):
            made.append(("rule", "<hr/>"))
            i += 1
        elif text.startswith(">"):
            i = _quote(lines, i, made)
        elif MARKER.match(text):
            i = _list(lines, i, made)
        elif _is_table(lines, i):
            i = _table(lines, i, made)
        else:
            i = _paragraph(lines, i, made)
    return made


def _paragraph(lines, i, made):
    taken = [lines[i].lstrip()]
    i += 1
    while i < len(lines) and lines[i].strip():
        underline = re.fullmatch(r" {0,3}(=+|-+)\s*", lines[i])
        if underline:
            level = 1 if "=" in underline[1] else 2
            made.append(("heading", f"<h{level}>{inline(' '.join(part.strip() for part in taken))}</h{level}>"))
            return i + 1
        if _interrupts(lines, i):
            break
        taken.append(lines[i].lstrip())
        i += 1
    made.append(("paragraph", f"<p>{inline(chr(10).join(taken).rstrip())}</p>"))
    return i


def _code(code, info):
    title = re.search(r'\btitle="([^"]*)"', info)
    word = "" if info.startswith("title=") else (info.split() or [""])[0].strip("{}.").lower()
    language = ALIASES.get(word, "text") if word else ""
    found = [("language", language), ("title", title[1] if title else "")]
    found = [(name, value) for name, value in found if value]
    return (
        '<ac:structured-macro ac:name="code">'
        + "".join(f'<ac:parameter ac:name="{name}">{_escape(value)}</ac:parameter>' for name, value in found)
        + f"<ac:plain-text-body>{_cdata(code)}</ac:plain-text-body></ac:structured-macro>"
    )


def _quote(lines, i, made):
    inner = []
    while i < len(lines) and lines[i].strip():
        text = lines[i].strip() if _indent(lines[i]) < 4 else ""
        if text.startswith(">"):
            inner.append(re.sub(r"^\s*> ?", "", lines[i]))
        elif inner[-1].strip() and not _interrupts(lines, i):
            inner.append(lines[i].strip())
        else:
            break
        i += 1
    alert = ALERT.match(inner[0].strip())
    name = ALERTS.get(alert[1].lower()) if alert else None
    if not name:
        made.append(("quote", f"<blockquote>{_joined(inner)}</blockquote>"))
        return i
    title = f'<ac:parameter ac:name="title">{_escape(_unescape(alert[2]))}</ac:parameter>' if alert[2] else ""
    body = f"<ac:rich-text-body>{_joined(inner[1:])}</ac:rich-text-body>"
    made.append(("panel", f'<ac:structured-macro ac:name="{name}">{title}{body}</ac:structured-macro>'))
    return i


def _joined(lines):
    return "".join(html for _, html in _blocks(lines)) or "<p></p>"


def _list(lines, i, made):
    """One list with everything nested in it. Items may be indented less than CommonMark asks for."""
    ordered = MARKER.match(lines[i].strip())[2]
    items = []
    while i < len(lines):
        text = lines[i].strip()
        marker = MARKER.match(text)
        if not marker or RULE.match(text) or (marker[2] is None) != (ordered is None) or _indent(lines[i]) > 3:
            break
        base = _indent(lines[i])
        gap = len(marker[3].expandtabs(4))
        offset = base + len(marker[1]) + (gap if 1 <= gap <= 4 else 1)
        content = [_dedent(text[len(marker[1]) :], offset - base - len(marker[1]))]
        i += 1
        if _fence_opens(content[0]):
            i = _take_code(lines, i, offset, content)
        while i < len(lines):
            line = lines[i]
            width = _indent(line)
            if not line.strip():
                content.append("")
            elif width >= offset or (width >= base + 2 and (MARKER.match(line.strip()) or _fence_opens(line.strip()))):
                offset = min(offset, width)
                content.append(_dedent(line, offset))
                if _fence_opens(content[-1]):
                    i = _take_code(lines, i + 1, offset, content)
                    continue
            elif not content[-1].strip() or MARKER.match(line.strip()) or _interrupts(lines, i):
                break
            else:
                content.append(line.strip())
            i += 1
        items.append(f"<li>{_item(content)}</li>")
        while i < len(lines) and not lines[i].strip():
            i += 1
    tag = "ul" if ordered is None else "ol"
    start = f' start="{int(ordered)}"' if ordered and int(ordered) != 1 else ""
    made.append(("list", f"<{tag}{start}>{''.join(items)}</{tag}>"))
    return i


def _take_code(lines, i, offset, content):
    """Move the rest of a code block into its list item, also when it is indented less than the item."""
    mark = _fence_opens(content[-1])[1]
    end = next((n for n in range(i, len(lines)) if _fence_closes(_dedent(lines[n], offset), mark)), len(lines))
    code = lines[i:end]
    shared = min([offset, *(_indent(line) for line in code if line.strip())])
    content += [_dedent(line, shared) for line in code]
    content += [mark] if end < len(lines) else []
    return end + 1


def _item(lines):
    blocks = _blocks(lines)
    if blocks and blocks[0][0] == "paragraph" and all(kind != "paragraph" for kind, _ in blocks[1:]):
        blocks[0] = ("text", blocks[0][1][len("<p>") : -len("</p>")])
    return "".join(html for _, html in blocks)


# Tables


def _cells(line):
    """The cells of a table row. "\\|" is a bar inside a cell."""
    text = line.strip()
    text = text[1:] if text.startswith("|") else text
    cells = re.split(r"(?<!\\)\|", text)
    if len(cells) > 1 and not cells[-1].strip():
        cells.pop()
    return [cell.strip().replace("\\|", "|") for cell in cells]


def _is_table(lines, i):
    if i + 1 >= len(lines) or "|" not in lines[i] or "|" not in lines[i + 1]:
        return False
    return bool(TABLE_RULE.match(lines[i + 1].strip())) and len(_cells(lines[i])) == len(_cells(lines[i + 1]))


def _table(lines, i, made):
    header = _cells(lines[i])
    rows = [header] if any(header) else []  # an empty header stands for a table without one
    i += 2
    while i < len(lines) and "|" in lines[i] and lines[i].strip():
        cells = _cells(lines[i])
        if len(cells) > len(header):
            raise ToolError(
                f"This table row has {len(cells)} cells and the header {len(header)}: {lines[i].strip()[:80]!r}. "
                "Write a bar inside a cell as \\|, also in code."
            )
        rows.append(cells + [""] * (len(header) - len(cells)))
        i += 1
    html = []
    for number, row in enumerate(rows):
        tag = "th" if number == 0 and rows[0] is header else "td"
        html.append("<tr>" + "".join(f"<{tag}>{inline(cell)}</{tag}>" for cell in row) + "</tr>")
    made.append(("table", f"<table><tbody>{''.join(html)}</tbody></table>"))
    return i


# Inline content


class _Run:
    """A run of *, _ or ~ that may open or close emphasis."""

    def __init__(self, text, start, end):
        self.mark, self.count = text[start], end - start
        before, after = text[start - 1 : start] or " ", text[end : end + 1] or " "
        left = not after.isspace()
        right = not before.isspace()
        if self.count == 1:  # a single mark next to punctuation is often not emphasis, as in count(*)
            left = left and (after not in PUNCTUATION or before.isspace())
            right = right and (before not in PUNCTUATION or not after.isalnum() and before not in "([{")
        if self.mark == "_":
            left, right = left and not before.isalnum(), right and not after.isalnum()
        self.opens, self.closes = left, right
        self.head = self.tail = ""

    def __str__(self):
        return f"{self.head}{self.mark * self.count}{self.tail}"


def _emphasis(nodes):
    """Pair the runs, as CommonMark does, and return the text."""
    runs = [node for node in nodes if isinstance(node, _Run)]
    waiting = []
    for run in runs:
        while run.closes and run.count:
            for depth in range(len(waiting) - 1, -1, -1):
                other = waiting[depth]
                size = 2 if min(run.count, other.count) > 1 else 1
                odd = (run.opens or other.closes) and (run.count + other.count) % 3 == 0 and run.count % 3
                if other.mark == run.mark and not odd and (run.mark, size) in TAGS:
                    break
            else:
                break
            tag = TAGS[run.mark, size]
            other.tail = f"<{tag}>{other.tail}"
            run.head += f"</{tag.split()[0]}>"
            other.count -= size
            run.count -= size
            del waiting[depth + 1 :]
            if not other.count:
                waiting.pop()
        if run.opens and run.count:
            waiting.append(run)
    return "".join(map(str, nodes))


def _unescape(text):
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", text)


def _closing_bracket(text, start):
    """The position of the bracket that closes the one at `start`, or -1."""
    depth, i = 0, start
    while i < len(text):
        if text[i] == "\\":
            i += 1
        elif text[i] == "`":
            i = _code_span(text, i)[1] - 1
        elif text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if not depth:
                return i
        i += 1
    return -1


def _code_span(text, start):
    """(content or None, end) of the code span at `start`."""
    ticks = re.compile("`+").match(text, start)[0]
    end = start + len(ticks)
    close = re.compile(f"(?<!`){ticks}(?!`)").search(text, end)
    if not close:
        return None, end
    code = text[end : close.start()].replace("\n", " ")
    if code.startswith(" ") and code.endswith(" ") and code.strip():
        code = code[1:-1]
    return code, close.end()


def _link(address, label, html):
    if address.startswith("attachment:"):
        name = _attribute(unquote(address[len("attachment:") :]))
        body = f"<ac:plain-text-link-body>{_cdata(label)}</ac:plain-text-link-body>"
        return f'<ac:link><ri:attachment ri:filename="{name}"/>{body}</ac:link>'
    return f'<a href="{_attribute(address)}">{html}</a>'


def _image(address, alt):
    if address.startswith("attachment:"):
        source = f'<ri:attachment ri:filename="{_attribute(unquote(address[len("attachment:") :]))}"/>'
    elif re.match("https?://", address, re.I):
        source = f'<ri:url ri:value="{_attribute(address)}"/>'
    else:
        raise ToolError(
            f"The image {address[:80]!r} is not on the web. Ask the user to attach the file to the page in "
            "Confluence and write ![text](attachment:name.png)."
        )
    described = f' ac:alt="{_attribute(alt)}"' if alt else ""
    return f"<ac:image{described}>{source}</ac:image>"


def _bracket(text, i, links):
    """(storage format, end) of the link or image at i, or None."""
    image = text[i] == "!"
    close = _closing_bracket(text, i + image)
    target = TARGET.match(text, close + 1) if close > 0 else None
    if not target:
        return None
    address = _unescape(target[1] if target[1] is not None else target[2])
    scheme = SCHEME.match(address)
    if scheme and scheme[1].lower() not in SCHEMES:
        return None
    label = text[i + image + 1 : close]
    if image:
        return _image(address, _unescape(label)), target.end()
    if not links or not address:
        return None
    return _link(address, _unescape(label) or address, inline(label, links=False) or _escape(address)), target.end()


def inline(text, links=True):
    """Storage format of inline Markdown. A newline is a space, or a break after "\\" or two spaces."""
    if MARK in re.sub(r"(`+).+?\1", "", text):
        raise ToolError(
            "The text contains a placeholder of a macro (⟦macro ...⟧). It only shows that the page has one and "
            "cannot be written. To keep macros, change the page with edits in storage format."
        )
    nodes, i, brackets = [], 0, True
    while i < len(text):
        found = SPECIAL.search(text, i)
        if not found:
            break
        start = found.start()
        nodes.append(_escape(text[i:start]))
        character, i = text[start], start + 1
        if character == "\\" and text[i : i + 1] == "\n":
            nodes.append("<br/>")
            i += 1
        elif character == "\\" and text[i : i + 1] in PUNCTUATION and i < len(text):
            nodes.append(_escape(text[i]))
            i += 1
        elif character == "\n":
            hard = text[:start].endswith("  ")
            nodes[-1] = nodes[-1].rstrip(" ")
            nodes.append("<br/>" if hard else " ")
        elif character == "`":
            code, i = _code_span(text, start)
            nodes.append(_escape(text[start:i]) if code is None else f"<code>{_escape(code)}</code>")
        elif character in "*_~":
            i = re.compile(re.escape(character) + "+").match(text, start).end()
            plain = character == "~" and i - start != 2
            nodes.append(text[start:i] if plain else _Run(text, start, i))
        elif character == "<":
            address, line_break = AUTOLINK.match(text, start), BREAK.match(text, start)
            if address and links:
                i = address.end()
                nodes.append(_link(address[1], address[1], _escape(address[1])))
            elif line_break:
                i = line_break.end()
                nodes.append("<br/>")
            else:
                nodes.append("&lt;")
        elif character == "h":
            url = BARE_URL.match(text, start)
            i = url.end() if url else i
            address = _escape(text[start:i])
            nodes.append(_link(text[start:i], "", address) if url and links else address)
        elif character == "[" or text[i : i + 1] == "[":
            made = _bracket(text, start, links) if brackets else None
            if made:
                i = made[1]
                nodes.append(made[0])
            else:
                nodes.append(character)
                brackets = brackets and text.find("](", i) >= 0
        else:
            nodes.append(character)
    nodes.append(_escape(text[i:]))
    return _emphasis(nodes)
