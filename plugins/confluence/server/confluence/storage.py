"""Parse storage format, the XHTML with macros that Confluence saves, and show it as Markdown.

Markdown cannot carry everything a page holds. The Renderer counts what it could not carry in
`special` (content, such as macros) and `styles` (looks only), so that a write can tell what
would disappear from the page.
"""

import re
from collections import Counter
from html.entities import name2codepoint
from html.parser import HTMLParser
from urllib.parse import quote, quote_plus, urljoin
from xml.etree import ElementTree

from atlassian.errors import ToolError

from .text import clip, fence, table

AC, RI = "{ac}", "{ri}"
MACRO = f"{AC}structured-macro"
MARK = "⟦macro"  # starts the placeholder of a macro; the conversion from Markdown refuses it
PANELS = ("info", "note", "tip", "warning")
# Languages that every version of the code macro knows, and the other names people use for them.
LANGUAGES = {
    "actionscript3": "", "applescript": "", "bash": "sh shell zsh console", "c#": "cs csharp",
    "coldfusion": "", "cpp": "c c++", "css": "", "delphi": "pascal", "diff": "patch", "erl": "erlang",
    "groovy": "gradle", "java": "", "javafx": "jfx", "js": "javascript jsx node", "php": "", "perl": "pl",
    "powershell": "ps ps1", "py": "python python3", "ruby": "rb", "sass": "scss", "scala": "", "sql": "",
    "text": "plain txt none", "vb": "vbnet", "xml": "html xhtml svg", "yml": "yaml",
}  # fmt: skip
BARE_URL = re.compile(r"(?<![\w/])https?://[^\s<>\"]*[^\s<>\"'.,;:!?)\]}*_~`\\|]")
ENTITY = re.compile(r"<!\[CDATA\[.*?\]\]>|&([A-Za-z][A-Za-z0-9]*);", re.S)
KEEP_ENTITIES = ("amp", "lt", "gt", "quot", "apos", "nbsp")
VOID = "area base br col embed hr img input link meta source track wbr".split()
CELL_BLOCKS = ("ul", "ol", "table", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", MACRO)
TRANSPARENT = ("span", "u", "sub", "sup", "small", "big", "font", "ins", "cite", "abbr", "var", "kbd", "samp")


def readable_entities(storage):
    """Replace &oacute; and the like with the character. The meaning stays the same."""

    def character(match):
        name = match[1]
        known = name and name not in KEEP_ENTITIES and name in name2codepoint
        return chr(name2codepoint[name]) if known else match[0]

    return ENTITY.sub(character, storage)


def parse(storage):
    """The element tree of a storage format text. A text that is not well-formed is a ToolError."""
    text = ENTITY.sub(lambda m: "\u00a0" if m[1] == "nbsp" else m[0], readable_entities(storage))
    head = '<root xmlns:ac="ac" xmlns:ri="ri">'
    try:
        return ElementTree.fromstring(f"{head}{text}</root>")
    except ElementTree.ParseError as error:
        line, column = error.position
        column -= len(head) if line == 1 else 0
        lines = text.split("\n")
        near = lines[line - 1][max(0, column - 40) : column + 40] if line <= len(lines) else ""
        reason = str(error).split(":")[0]
        raise ToolError(f"The storage format is not well-formed XML: {reason}, near {near!r}.") from error
    except ValueError as error:
        raise ToolError("The text holds characters that Confluence cannot save.") from error


class _HtmlTree(HTMLParser):
    """The HTML that Confluence displays, as an element tree. It need not be well-formed."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = ElementTree.Element("root")
        self.open = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        element = ElementTree.SubElement(self.open[-1], tag, {name: value or "" for name, value in attrs})
        if tag not in VOID:
            self.open.append(element)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.open.pop()

    def handle_endtag(self, tag):
        for depth in range(len(self.open) - 1, 0, -1):
            if self.open[depth].tag == tag:
                del self.open[depth:]
                return

    def handle_data(self, data):
        parent = self.open[-1]
        if len(parent):
            parent[-1].tail = (parent[-1].tail or "") + data
        else:
            parent.text = (parent.text or "") + data


def parse_html(html):
    return _HtmlTree(html).root


def escape_markdown(text):
    """Escape what the conversion back would take for markup, and nothing more."""
    text = re.sub(r"\\(?=[!-/:-@\[-`{-~]|$)", r"\\\\", text)
    text = re.sub(r"`|~~|\](?=\()|<(?=https?:|mailto:|br\b)", r"\\\g<0>", text)
    text = re.sub(r"(?<!\s)\*|\*(?!\s)", r"\\*", text)
    return re.sub(r"(?<![^\W_])_(?!\s)|(?<!\s)_(?![^\W_])", r"\\_", text)


def _escape_line_start(line):
    line = re.sub(r"^(#{1,6}(?=\s|$)|[-+*](?=\s|$)|>|```(?=[^`]*$)|~~~|=+$|-+$|[-*_](?:\s*[-*_]){2,}$)", r"\\\1", line)
    return re.sub(r"^(\d{1,9})([.)])(?=\s|$)", r"\1\\\2", line)


def _wrap(mark, text):
    """Put `mark` around the text, inside the spaces at its ends."""
    inner = text.strip(" \n")
    if not inner:
        return text
    start = text.index(inner)
    return f"{text[:start]}{mark}{inner}{mark}{text[start + len(inner):]}"


def _destination(url):
    return f"<{url}>" if re.search(r"[\s()]", url) else url


class Renderer:
    """Markdown of one page. `people` maps user keys to names, `space` is the space of the page."""

    def __init__(self, base_url="", space="", people=None):
        self.base_url, self.space, self.people = base_url, space, people or {}
        self.special, self.styles = Counter(), set()

    def render(self, root):
        return "\n\n".join(self.blocks(root))

    # Blocks

    def blocks(self, node):
        """The content of an element as a list of Markdown blocks."""
        made, run = [], [self.text(node.text)]

        def flush():
            paragraph = self.paragraph("".join(run))
            if paragraph:
                made.append(paragraph)
            run.clear()

        for child in node:
            block = self.block(child)
            if block is None:
                run.append(self.inline(child))
            else:
                flush()
                made += [part for part in block if part]
            run.append(self.text(child.tail))
        flush()
        return made

    @staticmethod
    def paragraph(text):
        """A newline in inline text stands for a line break."""
        lines = [" ".join(line.split()) for line in text.strip().split("\n")]
        return "\\\n".join(map(_escape_line_start, lines)).strip()

    def block(self, node):
        """The Markdown blocks of a block element, or None for an inline one."""
        tag = node.tag
        if tag in ("p", "div", "section", "article", "center"):
            self.look(node, tag)
            return self.blocks(node)
        if re.fullmatch("h[1-6]", tag):
            self.look(node, tag)
            title = re.sub(r"(?<!\S)(#+)$", r"\\\1", " ".join(self.inlines(node).split()))
            return [f"{'#' * int(tag[1])} {title}"] if title else []
        if tag in ("ul", "ol"):
            return [self.list(node)]
        if tag == "table":
            return [self.table(node)]
        if tag == "pre":
            self.styles.add("preformatted text (becomes a code block)")
            brush = re.search(r"brush:\s*([\w#+]+)", node.get("data-syntaxhighlighter-params", ""))
            return [fence("".join(node.itertext()).strip("\n"), brush[1] if brush else "")]
        if tag == "blockquote":
            self.look(node, tag)
            return [self.quote("\n\n".join(self.blocks(node)))]
        if tag == "hr":
            return ["---"]
        if tag in ("script", "style", "colgroup", "head"):
            if any(col.get("style") for col in node):
                self.styles.add("column widths")
            return []
        if tag == f"{AC}task-list":
            self.special["task list"] += 1
            return ["\n".join(self.task(item) for item in node if item.tag == f"{AC}task")]
        if tag == f"{AC}layout":
            self.special["page layout"] += 1
            return self.blocks(node)
        if tag in (f"{AC}layout-section", f"{AC}layout-cell", f"{AC}rich-text-body"):
            return self.blocks(node)
        if tag == MACRO:
            return self.macro_block(node)
        return None

    @staticmethod
    def quote(text):
        return "\n".join(f"> {line}".rstrip() for line in text.split("\n")) if text else ""

    def item(self, marker, node):
        text = ""
        for block in self.blocks(node):
            tight = re.match(r"(?:[-*+]|\d+[.)])\s", block)
            text += (("\n" if tight else "\n\n") if text else "") + block
        pad = " " * len(marker)
        return marker + "\n".join(f"{pad}{line}" if line else "" for line in text.split("\n")).lstrip(" ")

    def list(self, node):
        self.look(node, node.tag, "start")
        start = int(node.get("start")) if node.get("start", "").isdigit() else 1
        lines = []
        for child in node:
            if child.tag == "li":
                self.look(child, "li")
                marker = f"{start + len(lines)}. " if node.tag == "ol" else "- "
                lines.append(self.item(marker, child))
            elif child.tag in ("ul", "ol") and lines:  # a nested list outside of its item
                lines[-1] += "\n" + "\n".join(f"    {line}" for line in self.list(child).split("\n"))
        return "\n".join(lines)

    def task(self, node):
        done = (node.findtext(f"{AC}task-status") or "").strip() == "complete"
        body = node.find(f"{AC}task-body")
        return self.item("- ", body if body is not None else node).replace("- ", f"- [{'x' if done else ' '}] ", 1)

    def table(self, node):
        self.look(node, "table", "class")
        parts = [[part] if part.tag == "tr" else part for part in node if part.tag in ("tr", "thead", "tbody", "tfoot")]
        found = [row for part in parts for row in part if row.tag == "tr"]
        rows, above, header = [], {}, False
        for number, row in enumerate(found):
            cells, column = [], 0
            sources = [cell for cell in row if cell.tag in ("td", "th")]
            heads = [cell.tag == "th" for cell in sources]
            if number == 0:
                header = all(heads)
            elif any(heads):
                self.styles.add("header cells outside the first row")
            while sources or column in above:
                if column in above:  # a cell that spans rows is repeated in each of them
                    left, text = above.pop(column)
                    if left > 1:
                        above[column] = (left - 1, text)
                    cells.append(text)
                    column += 1
                    continue
                cell = sources.pop(0)
                self.look(cell, "table cell", "colspan", "rowspan", "class")
                text = self.cell(cell)
                wide, high = (int(cell.get(n)) if cell.get(n, "").isdigit() else 1 for n in ("colspan", "rowspan"))
                if wide > 1 or high > 1:
                    self.special["merged table cells"] += 1
                for _ in range(max(1, min(wide, 100))):
                    cells.append(text)
                    if high > 1:
                        above[column] = (high - 1, text)
                    column += 1
            rows.append(cells)
        if not rows or not any(rows):
            return ""
        if not header:
            if any(cell.tag == "th" for cell in found[0]):
                self.styles.add("header cells outside the first row")
            rows.insert(0, [])
        width = max(map(len, rows))
        return table([row + [""] * (width - len(row)) for row in rows])

    def cell(self, node):
        if any(inner.tag in CELL_BLOCKS and self._has_body(inner) for inner in node.iter() if inner is not node):
            self.special["table cells with lists, code or other blocks"] += 1
        text = "\n".join(self.blocks(node)).replace("\\\n", "\n")
        return re.sub(r"\n+", "<br>", text).replace("|", "\\|")

    @staticmethod
    def _has_body(node):
        return node.tag != MACRO or any(part.tag != f"{AC}parameter" for part in node)

    # Macros

    @staticmethod
    def parameters(node):
        found = {}
        for item in node.findall(f"{AC}parameter"):
            value = "".join(item.itertext()).strip()
            for inner in item.iter():  # a page or a file, named by an attribute
                value = value or inner.get(f"{RI}content-title") or inner.get(f"{RI}filename") or ""
            found[item.get(f"{AC}name") or ""] = value
        return found

    def placeholder(self, name, parameters):
        self.special[f"macro {name}"] += 1
        shown = ", ".join(f"{k}={clip(v)}" if k else clip(v) for k, v in parameters.items() if v)
        return f"{MARK} {name}{': ' if shown else ''}{shown}⟧"

    def macro_block(self, node):
        name = node.get(f"{AC}name") or "?"
        rich, plain = node.find(f"{AC}rich-text-body"), node.find(f"{AC}plain-text-body")
        parameters = self.parameters(node)
        title = " ".join(parameters.get("title", "").split())
        if name == "code" and (plain is not None or rich is None):
            language = parameters.get("language") or ""
            if language and language not in LANGUAGES:
                self.styles.add(f"code language {language}")
            if set(parameters) - {"language", "title"}:
                self.styles.add("options of code blocks")
            info = language.replace(" ", "")
            if title:
                quoted = re.sub('["`]', "'", title)
                info = f'{info or "text"} title="{quoted}"'
            return [fence((plain.text or "") if plain is not None else "", info)]
        if name in PANELS and rich is not None:
            if set(parameters) - {"title"}:
                self.styles.add("options of panels")
            head = f"[!{name.upper()}] {escape_markdown(title)}".strip()
            body = "\n\n".join(self.blocks(rich))
            return [self.quote(f"{head}\n{body}" if body else head)]
        if rich is None and plain is None:
            return None
        head = self.placeholder(name, parameters)
        if plain is not None:
            return [head, fence((plain.text or "").strip("\n"))]
        return [head, *self.blocks(rich)]

    # Inline content

    def text(self, text):
        text = re.sub(r"\s+", " ", (text or "").replace("\u00ad", ""))
        parts, end = [], 0
        for url in BARE_URL.finditer(text):
            parts += [escape_markdown(text[end : url.start()]), url[0]]
            end = url.end()
        return "".join([*parts, escape_markdown(text[end:])])

    def inlines(self, node):
        parts = [self.text(node.text)]
        for child in node:
            block = self.block(child)
            parts.append(self.inline(child) if block is None else "\n".join(["", *block, ""]))
            parts.append(self.text(child.tail))
        return "".join(parts)

    def inline(self, node):
        tag = node.tag
        if tag == "br":
            return "\n"
        if tag in ("strong", "b"):
            return _wrap("**", self.inlines(node))
        if tag in ("em", "i"):
            return _wrap("*", self.inlines(node))
        if tag in ("s", "del", "strike") or "line-through" in node.get("style", ""):
            return _wrap("~~", self.inlines(node))
        if tag == "code":
            code = " ".join("".join(node.itertext()).split())
            if not code:
                return ""
            ticks = "`" * (max(map(len, re.findall("`+", code)), default=0) + 1)
            pad = " " if code[0] == "`" or code[-1] == "`" else ""
            return f"{ticks}{pad}{code}{pad}{ticks}"
        if tag == "a":
            return self.link(node.get("href", ""), self.inlines(node))
        if tag == "img":
            source = node.get("src", "")
            source = "" if source.startswith("data:") else urljoin(f"{self.base_url}/", source)
            return f"![{escape_markdown(node.get('alt', ''))}]({_destination(source)})"
        if tag == "time":
            self.special["date"] += 1
            return node.get("datetime") or self.inlines(node)
        if tag == MACRO:
            name = node.get(f"{AC}name") or "?"
            return self.placeholder(name, self.parameters(node))
        if tag == f"{AC}link":
            return self.confluence_link(node)
        if tag == f"{AC}image":
            return self.image(node)
        if tag == f"{AC}emoticon":
            self.special["emoticon"] += 1
            return node.get(f"{AC}emoji-fallback") or f":{node.get(f'{AC}name') or 'emoticon'}:"
        if tag == f"{AC}inline-comment-marker":
            self.special["place of an inline comment"] += 1
            return self.inlines(node)
        if tag == f"{AC}placeholder":
            self.special["template placeholder"] += 1
            return ""
        if tag in TRANSPARENT:
            self.styles.add("underline, colour or other text style")
        elif tag.startswith((AC, RI)):
            self.special[tag.replace("{", "").replace("}", ":")] += 1
        return self.inlines(node)

    def link(self, address, text):
        text = " ".join(text.split())
        if not address:
            return text
        if text.count("[") != text.count("]"):
            text = re.sub(r"(?<!\\)[\[\]]", r"\\\g<0>", text)
        if address.startswith("/") and self.base_url:
            address = urljoin(f"{self.base_url}/", address)
        if text == address and BARE_URL.fullmatch(text):
            return text
        if not text or text == address:
            return f"<{address}>" if re.match(r"(?:https?|mailto):[^\s<>]+$", address) else address
        return f"[{text}]({_destination(address)})"

    def confluence_link(self, node):
        body = node.find(f"{AC}link-body")
        plain = node.find(f"{AC}plain-text-link-body")
        text = self.inlines(body) if body is not None else self.text(plain.text) if plain is not None else ""
        anchor = node.get(f"{AC}anchor")
        page, user, file = (node.find(f"{RI}{kind}") for kind in ("page", "user", "attachment"))
        if user is not None:
            self.special["mention of a person"] += 1
            key = user.get(f"{RI}userkey") or user.get(f"{RI}username") or "somebody"
            return f"@{self.people.get(key, key)}"
        if file is not None:
            name = file.get(f"{RI}filename") or "?"
            if len(file):
                self.special["link to a file of another page"] += 1
            return f"[{text or self.text(name)}](attachment:{quote(name)})"
        if page is not None:
            self.special["link to a page (becomes a plain address)"] += 1
            title = page.get(f"{RI}content-title") or ""
            space = page.get(f"{RI}space-key") or self.space
            address = f"{self.base_url}/display/{quote(space, safe='~')}/{quote_plus(title)}"
            return self.link(address + (f"#{quote(anchor)}" if anchor else ""), text or self.text(title))
        if anchor and not any(child.tag.startswith(RI) for child in node):
            self.special["link to an anchor"] += 1
            return f"[{text or self.text(anchor)}](#{quote(anchor)})"
        self.special["link to something else in Confluence"] += 1
        names = [value for child in node for value in child.attrib.values()]
        return f"{text} ({', '.join(names)})" if text and names else text or ", ".join(names)

    def image(self, node):
        if set(node.attrib) - {f"{AC}alt"}:
            self.styles.add("size, position or border of images")
        file, url = node.find(f"{RI}attachment"), node.find(f"{RI}url")
        if len(node) != 1 or (file is None and url is None) or (file is not None and len(file)):
            self.special["image with a caption or from another page"] += 1
        name = file.get(f"{RI}filename") or "?" if file is not None else ""
        source = f"attachment:{quote(name)}" if name else (url.get(f"{RI}value") or "") if url is not None else ""
        return f"![{escape_markdown(node.get(f'{AC}alt') or '')}]({_destination(source)})"

    def look(self, node, what, *known):
        """Note attributes that only change how an element looks."""
        if set(node.attrib) - set(known):
            self.styles.add(f"alignment, colour or other style of {what}")
