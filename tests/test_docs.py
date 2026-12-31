"""Checks the book in docs/: its links and headings lead somewhere, it names only what the plugins have, and each
page has the layout of its kind. The tables of the README and the site lead to these pages.

The plans in docs/plans/ are no part of the book.
"""

import importlib
import json
import posixpath
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from support import server_modules  # noqa: E402
from test_plugin import frontmatter  # noqa: E402
from test_site_content import NAME, PREFIXES, SETTING, common, hint, real_settings, section  # noqa: E402
from test_site_content import unknown_names  # noqa: E402
from test_site_content import page as site_page  # noqa: E402
from test_site_links import README, anchors, book_files, dead_addresses  # noqa: E402

import hook  # noqa: E402  # test_site_content puts the scripts of the plugin on sys.path

# A link in code is none. An inline span does not go over an empty line, so a lone backtick takes no links with it.
CODE = re.compile(
    r"^[ \t]*(```+|~~~+).*?(?:^[ \t]*\1[ \t]*$|\Z)|(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)\2(?!`)", re.M | re.S
)
LINK = re.compile(r"\]\(\s*([^)\s]+)")
SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
SITE = "https://robertgontarski.github.io/toolkit"
# Headings of a page stand outside of its code blocks.
FENCE = re.compile(r"^[ \t]*(```+|~~~+).*?^[ \t]*\1[ \t]*$", re.M | re.S)
# The facts and headings of the pages of each chapter, in their order. How it works has headings of its own.
LAYOUTS = {
    "how-it-works": None,
    "skills": (
        ("Call", "Loads by itself", "Agents", "Needs", "Source"),
        ("When to use it", "How it works", "What it asks", "What it changes", "Example", "Limits", "Related"),
    ),
    "hooks": (
        ("Events", "Answers", "Settings", "Source"),
        (
            "When it runs", "What it does", "What it lets through", "What it asks", "What it changes", "Example",
            "Limits", "Related",
        ),
    ),
}
# The script whose module hook.py asks for each hook
HOOK_MODULES = {
    "git": "git_guard", "commands": "command_guard", "confirm": "approvals", "attribution": "approvals",
    "edit": "edit_guard", "format": "format_check", "ide": "ide_guard", "review": "reviews", "session": "session",
    "context": "context_watch", "history": "history", "loop": "loop", "answers": "answered",
}
# A skill that holds rules for writing code is a page of the chapter skills with headings of its own.
LAYOUTS["rules"] = (
    LAYOUTS["skills"][0],
    (
        "When to use it", "The rules", "Details it reads when needed", "What it asks", "What it changes", "Example",
        "Limits", "Related",
    ),
)
# The pages of the agents and of the workflows have the same headings.
STARTED = (
    "When it runs", "What it gets", "What it does", "What it asks", "What it changes", "Example", "Limits", "Related",
)
LAYOUTS["agents"] = (("Started by", "Tools", "Model", "Effort", "Source"), STARTED)
LAYOUTS["workflows"] = (("Started by", "Agents", "Arguments", "Source"), STARTED)
LAYOUTS["servers"] = (
    ("Plugin", "Tools", "Works with", "Settings", "Source"),
    (
        "When to use it", "How it works", "Tools", "What it asks", "What it changes", "Example", "Limits", "Related",
    ),
)
# The plugin of each MCP server
SERVERS = {
    server: path.parent.parent.name
    for path in ROOT.glob("plugins/*/.claude-plugin/plugin.json")
    for server in json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
}
AGENTS = {path.stem: path for path in ROOT.glob("plugins/*/agents/*.md")}
WORKFLOWS = {path.stem: path for path in ROOT.glob("plugins/*/workflows/*.js")}
RULE_SKILLS = ("design", "devops", "go", "java", "migrations", "php", "security", "side-effects", "typescript")
CALLED = (
    "plan", "develop", "pr-review", "submit", "adr", "agents-md", "decide", "discover", "doctor", "explain", "history",
    "recap", "tour", "write-tests",
)
# The page of every component that is named behind the name of its plugin
NAMED = {
    f"{PREFIXES[name]}:{name}": f"{chapter}/{name}.md"
    for chapter, names in (
        ("skills", [path.parent.name for path in ROOT.glob("plugins/*/skills/*/SKILL.md")]),
        ("agents", AGENTS),
        ("workflows", WORKFLOWS),
    )
    for name in names
}
CALLED_AS = re.compile(r"/?(toolkit(?:-[a-z]+)*:[\w-]+)")
# Characters beside a name in a table, as a reader sees them
TEXT_LIMIT = 200
# The text of a link may hold code with brackets.
LINKED = re.compile(r"\[((?:`[^`]*`|[^\[\]`])*)\]\(([^)\s]+)\)")
# The kind in front of a name, also of a list of names, as in "the hooks `git` and `edit`"
KIND_BEFORE = r"\b%ss?\s+(?:\[?`[\w-]+`(?:\]\([^)]*\))?(?:,\s+|\s+and\s+))*\[?$"


def headings(path, root):
    """Return the anchors that a page has on GitHub and on the site."""
    text = path.read_text(encoding="utf-8")
    parts = path.relative_to(root).parts
    # The first line of a page becomes its title on the site, which has no anchor there.
    is_page = len(parts) == 3 and parts[0] == "docs" and parts[2] != "README.md"
    return anchors(text.split("\n", 1)[1] if is_page else text)


def is_dead(target, file, root):
    path, _, anchor = target.partition("#")
    other = (file.parent / path).resolve() if path else file
    if not other.is_relative_to(root) or not other.exists():
        return True
    return bool(anchor) and other.suffix == ".md" and anchor not in headings(other, root)


def problems(root):
    """Return "file: target" for every link, address and name in the book that leads nowhere."""
    root = root.resolve()
    found = []
    for file in book_files(root):
        text = file.read_text(encoding="utf-8")
        dead = [link for link in LINK.findall(CODE.sub("", text)) if not SCHEME.match(link) and is_dead(link, file, root)]
        dead += [f"{SITE}{address}" for address in dead_addresses(text)]
        dead += unknown_names(text)
        found += [f"{file.relative_to(root).as_posix()}: {target}" for target in dead]
    return found


def plain(markdown):
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", markdown).replace("`", "").replace("\n", " ")


def right_call(name):
    """Return the value of the fact Call: the name of the skill with its argument-hint, if it has one."""
    call = f"/{PREFIXES[name]}:{name} {hint(next(ROOT.glob(f'plugins/*/skills/{name}/SKILL.md')))}".strip()
    return f"`{call}`"


def tools_of(matcher):
    """Return a tool name for every choice of a matcher of hooks.json."""
    ide = re.fullmatch(r"mcp__\.\*__\((.+)\)", matcher)
    return [f"mcp__ide__{tool}" for tool in ide[1].split("|")] if ide else matcher.split("|")


def events_of(name):
    """Return the events at which this hook works, in the order of hooks.json."""
    # approvals.py also keeps the answers of dialogs at later events, which is the work of the hook confirm.
    if name == "attribution":
        return ["PreToolUse"]
    registered = json.loads((ROOT / "plugins/toolkit/hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
    found = []
    for event, entries in registered.items():
        tools = [tool for entry in entries for tool in tools_of(entry.get("matcher", ""))]
        calls = [{"hook_event_name": event, "tool_name": tool, "tool_input": {"file_path": "a.md"}} for tool in tools]
        # hook.py asks only loop.py about an interrupt, and loop.py passes it on to reviews.py.
        passed_on = (name, event) == ("review", "Interrupt")
        if passed_on or any(HOOK_MODULES[name] in hook.concerned(call) for call in calls):
            found.append(event)
    return found


def codes(names):
    return ", ".join(f"`{name}`" for name in names)


def agent_facts(name):
    """Return the facts of an agent as the header of its file has them."""
    header = frontmatter(AGENTS[name])
    kind, key = ("only", "tools") if "tools" in header else ("all except", "disallowedTools")
    effort = f"`{header['effort']}`" if "effort" in header else "not set"
    return {"Tools": f"{kind} {codes(header[key].split(', '))}", "Model": f"`{header['model']}`", "Effort": effort}


def agents_in(script):
    """Return the agents that a workflow script names."""
    found = set(NAME.findall(script))
    if "`toolkit:${subject}-reviewer`" in script:  # pr-review-flow.js puts the names of its specialists together
        for subjects in re.findall(r"(?m)^const (?:ALWAYS|FOR_USERS) = \[(.*)\]$", script):
            found |= {f"{subject}-reviewer" for subject in re.findall(r"'(\w+)'", subjects)}
    return found & set(AGENTS)


def named_by(skill):
    """Return what the files of a skill name behind `toolkit:`, also in another SKILL.md that they send Claude to."""
    text = "".join(path.read_text(encoding="utf-8") for path in sorted(skill.rglob("*.md")))
    for other in re.findall(r"\bskills/([\w-]+)/SKILL\.md", text):
        text += (skill.parent / other / "SKILL.md").read_text(encoding="utf-8")
    return set(NAME.findall(text))


def starters(name):
    """Return (chapter, name) of every skill and workflow that starts this agent or workflow.

    A skill that names a workflow also starts the agents of that workflow.
    """
    flows = {flow: agents_in(path.read_text(encoding="utf-8")) for flow, path in WORKFLOWS.items()}
    found = {("workflows", flow) for flow, agents in flows.items() if name in agents}
    for skill in ROOT.glob("plugins/*/skills/*"):
        named = named_by(skill)
        if name in named.union(*(flows[flow] for flow in named & set(flows))):
            found.add(("skills", skill.name))
    return found


def argument_keys(script):
    """Return the keys on the first level of the comment `// args:` of a workflow."""
    comment = re.search(r"(?m)^// args:(.*(?:\n//.*)*)", script)[1].replace("\n//", " ")
    depth, level = 0, ""
    for char in comment[comment.index("{"):]:
        depth += (char in "{[") - (char in "}]")
        if not depth:
            break
        if depth == 1:
            level += char
    return [re.match(r"\W*(\w+)", entry)[1] for entry in level.split(",")]


def started_problems(rows, chapter, name):
    """Return the wrong facts of the page of an agent or a workflow."""
    found = []
    wanted = starters(name)
    if set(re.findall(r"\]\(\.\./(skills|workflows)/([\w-]+)\.md\)", rows.get("Started by", ""))) != wanted:
        found.append(f"Started by does not link exactly {', '.join(sorted('/'.join(page) for page in wanted))}")
    if chapter == "agents":
        found += [f"{fact} is not {value}" for fact, value in agent_facts(name).items() if rows.get(fact) != value]
        return found
    script = WORKFLOWS[name].read_text(encoding="utf-8")
    agents = agents_in(script)
    if set(re.findall(r"\]\(\.\./agents/([\w-]+)\.md\)", rows.get("Agents", ""))) != agents:
        found.append(f"Agents does not link exactly {', '.join(sorted(agents))}")
    keys = argument_keys(script)
    if sorted(re.findall(r"`(\w+)`", rows.get("Arguments", ""))) != sorted(keys):
        found.append(f"Arguments are not {codes(keys)}")
    return found


def server_tools(name):
    """Return whether it changes something for every tool of a server, as its tools.py has them."""
    with server_modules(SERVERS[name]):
        return {tool.name: tool.writes for tool in importlib.import_module(f"{name}.tools").TOOLS}


def tool_problems(section, name):
    """Return the wrong rows under Tools of the page of a server."""
    tools = server_tools(name)
    # Without the head of the table and the line under it
    rows = re.findall(r"(?m)^\| (.+?) \|.*\| (.+?) \|$", section)[2:]
    found = []
    if sorted(tool for tool, _ in rows) != sorted(f"`{tool}`" for tool in tools):
        found.append(f"the rows under Tools are not {codes(sorted(tools))}")
    for tool, writes in tools.items():
        answer = "Yes" if writes else "No"
        if any(row == f"`{tool}`" and said != answer for row, said in rows):
            found.append(f"`{tool}` changes something is not {answer}")
    return found


def layout_problems(text, chapter, name):
    """Return what keeps a page from the layout of its chapter: title, opening paragraph, facts and headings."""
    first, _, rest = FENCE.sub("(code)", text).partition("\n")
    head, *parts = re.split(r"(?m)^## (.*)$", rest)
    blocks = head.strip().split("\n\n")
    found = []
    if not first.startswith("# "):
        found.append("no title")
    # The site makes the description of the page from its first sentence, see site/tests/finish.spec.ts.
    sentence = re.match(r"(?![|#]).+?\.(?=\s|$)", blocks[0], re.S)
    if not sentence or not 40 <= len(plain(sentence[0])) <= 160:
        found.append("no opening paragraph with a first sentence of 40 to 160 characters")
    found += [f"unknown setting: {setting}" for setting in sorted(set(SETTING.findall(text)) - set(real_settings()))]
    layout = LAYOUTS["rules" if chapter == "skills" and name in RULE_SKILLS else chapter]
    if not layout:
        return found
    facts, headings_wanted = layout
    started = chapter in ("agents", "workflows")
    if chapter == "hooks":
        title = f"The {name} hook"
    elif chapter == "servers":
        title = f"{name} MCP server"
    else:
        title = f"{'' if started else '/'}{PREFIXES[name]}:{name}"
    if plain(first) != f"# {title}":
        found.append(f"the title is not {title}")
    if len(blocks) != 2 or not blocks[1].startswith("| Fact | Value |\n| --- | --- |\n"):
        found.append("no table of facts after one opening paragraph")
    else:
        rows = dict(re.findall(r"(?m)^\| (.+?) \| (\S.*?) \|$", blocks[1].split("\n", 2)[2]))
        if tuple(rows) != facts:
            found.append(f"facts: {', '.join(rows)}")
        if "Call" in rows and rows["Call"] != right_call(name):
            found.append(f"Call is not {right_call(name)}")
        if chapter == "hooks":
            events = ", ".join(f"`{event}`" for event in events_of(name))
            if "Events" in rows and rows["Events"] != events:
                found.append(f"Events are not {events}")
            if "Settings" in rows and f"`TOOLKIT_HOOKS_OFF={name}`" not in rows["Settings"]:
                found.append(f"Settings do not name `TOOLKIT_HOOKS_OFF={name}`")
        if started:
            found += started_problems(rows, chapter, name)
        if chapter == "servers":
            count = str(len(server_tools(name)))
            if "Tools" in rows and rows["Tools"] != count:
                found.append(f"Tools is not {count}")
    if chapter == "servers":
        found += tool_problems(dict(zip(parts[::2], parts[1::2])).get("Tools", ""), name)
    if tuple(parts[::2]) != headings_wanted:
        found.append(f"headings: {', '.join(parts[::2])}")
    found += [f"empty section: {heading}" for heading, body in zip(parts[::2], parts[1::2]) if not body.strip()]
    if chapter == "workflows":
        gets = dict(zip(parts[::2], parts[1::2])).get("What it gets", "")
        keys = argument_keys(WORKFLOWS[name].read_text(encoding="utf-8"))
        found += [f"What it gets does not name `{key}`" for key in keys if f"`{key}`" not in gets]
    return found


def missing_rows(listing, names, label=None):
    """Return the components that the list of the chapter does not name with a link to their page. Without a label a
    row names a skill as it is called."""
    rows = re.findall(r"(?m)^\| \[`?([^\]`]+)`?\]\(([\w-]+)\.md\) \|", listing)
    return [name for name in names if (label.format(name) if label else f"/{PREFIXES[name]}:{name}", name) not in rows]


def page_differences(pages, components, kind="skill"):
    """Return the components without a page and the pages without a component."""
    missing = [f"no page: {name}" for name in sorted(components - pages)]
    return missing + [f"no {kind}: {name}" for name in sorted(pages - components)]


def unnamed_references(text, folder):
    """Return the files in the references of a rule skill that no row under the details of its page names."""
    section = re.search(r"(?ms)^## Details it reads when needed$(.*?)(?=^## |\Z)", text)
    named = re.findall(r"(?m)^\| \[?`([\w.-]+)`", section[1] if section else "")
    return sorted(path.name for path in folder.glob("*") if path.name not in named)


def component_page(code, before, listed):
    """Return the page of the component that a span of code names, or None.

    before is the text in front of the span, listed tells whether it stands in a fact or under Related, where every name
    of a hook is one. On a page of How it works `git` is also the program, so it needs "hook" in front of it, and `jira`
    is a plugin too, so it needs "server" everywhere.
    """
    called = CALLED_AS.match(code)
    if called:
        return NAMED.get(called[1])
    if code in common.HOOKS:
        return f"hooks/{code}.md" if code != "git" or listed or re.search(KIND_BEFORE % "hook", before) else None
    if code in SERVERS and re.search(KIND_BEFORE % "server", before):
        return f"servers/{code}.md"
    return None


def unlinked(markdown, chapter, name):
    """Return the components that a page names without a link to their page: the first time in the facts Agents and
    Started by and under Related, and on a page of How it works the first time on the page."""
    body = FENCE.sub("(code)", markdown)
    listed = chapter != "how-it-works"
    if listed:
        places = re.findall(r"(?m)^\| (Agents|Started by) \| (.*) \|$", body)
        places += [("Related", text) for text in re.findall(r"(?ms)^## Related$(.*?)(?=^## |\Z)", body)]
    else:
        # A heading takes no link, because others link to it by its words.
        places = [("page", re.sub(r"(?m)^#.*$", "", body))]
    found = []
    for place, text in places:
        named = [
            (code.start(), component_page(code[1], text[: code.start()], listed))
            for code in re.finditer(r"`([^`]+)`", text)
        ]
        servers = rf"(?<![\w`])({'|'.join(SERVERS)}) MCP server\b"
        named += [(server.start(), f"servers/{server[1]}.md") for server in re.finditer(servers, text)]
        links = [
            (link.start(1), link.end(1), posixpath.normpath(f"{chapter}/{link[2].partition('#')[0]}"))
            for link in LINKED.finditer(text)
        ]
        seen = {None, f"{chapter}/{name}.md"}
        for position, page in sorted(named, key=lambda mention: mention[0]):
            if page not in seen:
                seen.add(page)
                if not any(start <= position < end and target == page for start, end, target in links):
                    found.append(f"{place}: no link to {page}")
    return found


def table_rows(markdown):
    """Return the cells of each row of the tables in this text, without their heads."""
    tables = re.findall(r"(?m)^\|.*\|\n\| ---.*\|\n((?:\|.*\|(?:\n|\Z))*)", markdown)
    return [row[2:-2].split(" | ") for table in tables for row in table.splitlines()]


def row_page(code):
    """Return the page of the component that the first cell of a row names, or None."""
    called = CALLED_AS.match(code)
    if called:
        return NAMED.get(called[1])
    if code in common.HOOKS:
        return f"hooks/{code}.md"
    return f"servers/{code}.md" if code in SERVERS else None


def in_repository(page_of_book):
    return f"docs/{page_of_book}"


def on_site(page_of_book):
    return f"/toolkit/{page_of_book.removesuffix('.md')}/"


def unlinked_rows(markdown, address):
    """Return the rows whose name does not link to its own page. address makes the target of a link from a page."""
    found = []
    for name, *_ in table_rows(markdown):
        code = re.search(r"`([^`]+)`", name)
        own = code and row_page(code[1])
        link = LINKED.fullmatch(name)
        if not own:
            found.append(f"{name}: no component")
        elif not link or link[2] != address(own):
            found.append(f"{code[1]}: no link to {address(own)}")
    return found


def long_rows(markdown):
    """Return the names beside which a table says more than a short row holds."""
    return [
        f"{name}: {len(plain(text))} characters"
        for name, *texts in table_rows(markdown)
        for text in texts
        if len(plain(text)) > TEXT_LIMIT
    ]


def unlisted(root):
    """Return the chapters that the contents do not link and the pages that the list of their chapter does not."""
    wanted = {}
    for path in book_files(root):
        if path.name != "README.md":
            chapter = path.parent.name
            wanted.setdefault("docs/README.md", set()).add(f"{chapter}/README.md")
            wanted.setdefault(f"docs/{chapter}/README.md", set()).add(path.name)
    found = []
    for name, targets in sorted(wanted.items()):
        file = root / name
        text = file.read_text(encoding="utf-8") if file.exists() else ""
        linked = set(LINK.findall(CODE.sub("", text)))
        found += [f"{name}: no link to {target}" for target in sorted(targets - linked)]
    return found


class BookTest(unittest.TestCase):
    maxDiff = None

    def test_components_are_linked(self):
        pages = [path for path in book_files(ROOT) if path.name != "README.md"]
        self.assertIn(ROOT / "docs/how-it-works/parts.md", pages)
        for path in pages:
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertEqual(unlinked(path.read_text(encoding="utf-8"), path.parent.name, path.stem), [])

    def test_layout(self):
        pages = [path for path in book_files(ROOT) if path.name != "README.md"]
        self.assertIn(ROOT / "docs/how-it-works/parts.md", pages)
        for path in pages:
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertEqual(layout_problems(path.read_text(encoding="utf-8"), path.parent.name, path.stem), [])

    def test_skills_that_users_call(self):
        folder = ROOT / "docs/skills"
        self.assertEqual(missing_rows((folder / "README.md").read_text(encoding="utf-8"), CALLED), [])
        for name in CALLED:
            with self.subTest(name):
                page = (folder / f"{name}.md").read_text(encoding="utf-8")
                self.assertEqual(layout_problems(page, "skills", name), [])

    def test_every_skill(self):
        folder = ROOT / "docs/skills"
        skills = {path.parent.name: path.parent for path in ROOT.glob("plugins/*/skills/*/SKILL.md")}
        pages = {path.stem for path in folder.glob("*.md") if path.name != "README.md"}
        self.assertEqual(page_differences(pages, set(skills)), [])
        self.assertEqual(missing_rows((folder / "README.md").read_text(encoding="utf-8"), sorted(skills)), [])
        self.assertLessEqual(set(RULE_SKILLS), set(skills))
        for name, source in sorted(skills.items()):
            with self.subTest(name):
                page = (folder / f"{name}.md").read_text(encoding="utf-8")
                self.assertEqual(layout_problems(page, "skills", name), [])
                if name in RULE_SKILLS:
                    self.assertEqual(unnamed_references(page, source / "references"), [])

    def test_every_hook(self):
        folder = ROOT / "docs/hooks"
        pages = {path.stem for path in folder.glob("*.md") if path.name != "README.md"}
        self.assertEqual(page_differences(pages, set(common.HOOKS), "hook"), [])
        listing = (folder / "README.md").read_text(encoding="utf-8")
        self.assertEqual(missing_rows(listing, common.HOOKS, "{}"), [])
        for name in common.HOOKS:
            with self.subTest(name):
                page = (folder / f"{name}.md").read_text(encoding="utf-8")
                self.assertEqual(layout_problems(page, "hooks", name), [])

    def test_every_agent_and_workflow(self):
        for chapter, kind, components in (("agents", "agent", AGENTS), ("workflows", "workflow", WORKFLOWS)):
            folder = ROOT / "docs" / chapter
            pages = {path.stem for path in folder.glob("*.md") if path.name != "README.md"}
            self.assertEqual(page_differences(pages, set(components), kind), [])
            listing = (folder / "README.md").read_text(encoding="utf-8")
            self.assertEqual(missing_rows(listing, sorted(components), "toolkit:{}"), [])
            for name in sorted(components):
                with self.subTest(name):
                    page = (folder / f"{name}.md").read_text(encoding="utf-8")
                    self.assertEqual(layout_problems(page, chapter, name), [])

    def test_every_server(self):
        folder = ROOT / "docs/servers"
        pages = {path.stem for path in folder.glob("*.md") if path.name != "README.md"}
        self.assertLessEqual({"jira", "confluence"}, set(SERVERS))
        self.assertEqual(page_differences(pages, set(SERVERS), "server"), [])
        listing = (folder / "README.md").read_text(encoding="utf-8")
        self.assertEqual(missing_rows(listing, sorted(SERVERS), "{} MCP server"), [])
        for name in sorted(SERVERS):
            with self.subTest(name):
                page = (folder / f"{name}.md").read_text(encoding="utf-8")
                self.assertEqual(layout_problems(page, "servers", name), [])

    def test_every_link_and_name_leads_somewhere(self):
        files = [path.relative_to(ROOT).as_posix() for path in book_files(ROOT)]
        self.assertIn("docs/README.md", files)
        self.assertIn("docs/how-it-works/parts.md", files)
        self.assertEqual(problems(ROOT), [])


class DifferenceTest(unittest.TestCase):
    """The check above finds what is wrong, shown with a made-up book."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write("scripts/tool.py", "")
        self.write("docs/how-it-works/other.md", "# Other page\n\nText.\n\n## A part\n")

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def found(self, body):
        self.write("docs/how-it-works/page.md", f"# A page\n\n{body}\n\n## Own part\n")
        return problems(self.root)

    def assert_dead(self, body, target):
        with self.subTest(target):
            self.assertEqual(self.found(body), [f"docs/how-it-works/page.md: {target}"])

    def test_right_links(self):
        body = (
            "[one](other.md), [two](other.md#a-part), [three](#own-part), [four](../../scripts/tool.py#L1),\n"
            f"[five]({SITE}/hooks/#git), [six](https://example.com/gone) and `toolkit:plan`, `toolkit:reviewer`.\n"
            "In code: `[no](gone.md)`.\n\n```md\n[no](gone.md)\n```"
        )
        self.assertEqual(self.found(body), [])

    def test_a_dead_relative_link(self):
        self.assert_dead("[gone](gone.md)", "gone.md")
        self.assert_dead("[gone](../../scripts/gone.py)", "../../scripts/gone.py")
        self.assert_dead("[out of the repository](../../../x.md)", "../../../x.md")
        self.assert_dead("[`a name`\nover two lines](gone.md)", "gone.md")
        self.assert_dead("A lone ` backtick.\n\n[gone](gone.md) and ` another one.", "gone.md")

    def test_a_dead_anchor(self):
        self.assert_dead("[gone](other.md#gone)", "other.md#gone")
        self.assert_dead("[gone](#gone)", "#gone")
        # GitHub has an anchor for the first line, the site makes the title of the page from it.
        self.assert_dead("[the title](other.md#other-page)", "other.md#other-page")

    def test_a_dead_address_of_the_site(self):
        self.assert_dead(f"See [this]({SITE}/gone/).", f"{SITE}/gone/")
        self.assert_dead(f"See [this]({SITE}/hooks/#gone).", f"{SITE}/hooks/#gone")

    def test_an_unknown_name(self):
        self.assert_dead("Call `/toolkit:ship-it`.", "toolkit:ship-it")

    def test_plans_are_left_out(self):
        self.write("docs/plans/a.md", "[gone](gone.md) and `toolkit:gone`\n")
        self.assertEqual(self.found("Text."), [])


class LayoutDifferenceTest(unittest.TestCase):
    """The checks of the layout find what is wrong, shown with made-up pages."""

    CALL = "`/toolkit:plan <what to build, change or fix>`"
    HEADINGS = "When to use it, How it works, What it asks, What it changes, Example, Limits, Related"

    def page(self, name="plan", call=CALL, kind="skills", title=None, values=None):
        facts, headings_of_kind = LAYOUTS[kind]
        values = {"Call": call, **(values or {})}
        rows = "".join(f"| {fact} | {values.get(fact, 'Text.')} |\n" for fact in facts)
        sections = "".join(f"\n## {heading}\n\nText.\n" for heading in headings_of_kind)
        opening = "Writes a made-up page, long enough for a description. More."
        title = title or f"/toolkit:{name}"
        return f"# {title}\n\n{opening}\n\n| Fact | Value |\n| --- | --- |\n{rows}{sections}"

    def hook_page(self, name="git", events="`PreToolUse`", settings="`TOOLKIT_HOOKS_OFF=git`"):
        values = {"Events": events, "Settings": settings}
        return self.page(name, kind="hooks", title=f"The {name} hook", values=values)

    def assert_found(self, old, new, *problems_wanted):
        with self.subTest(old=old, new=new):
            self.assertIn(old, self.page())
            self.assertEqual(layout_problems(self.page().replace(old, new, 1), "skills", "plan"), list(problems_wanted))

    def test_a_right_page(self):
        self.assertEqual(layout_problems(self.page(), "skills", "plan"), [])
        self.assertEqual(layout_problems(self.page("doctor", "`/toolkit:doctor`"), "skills", "doctor"), [])

    def test_a_wrong_hint(self):
        wrong = f"Call is not {self.CALL}"
        self.assert_found(self.CALL, "`/toolkit:plan <what to build>`", wrong)
        self.assert_found(self.CALL, "`/toolkit:plan`", wrong)
        page = self.page("doctor", "`/toolkit:doctor <what>`")
        self.assertEqual(layout_problems(page, "skills", "doctor"), ["Call is not `/toolkit:doctor`"])

    def test_wrong_headings(self):
        without = self.HEADINGS.replace("Limits, ", "")
        self.assert_found("## Limits\n\nText.\n", "", f"headings: {without}")
        swapped = self.HEADINGS.replace("What it asks, What it changes", "What it changes, What it asks")
        self.assert_found(
            "## What it asks\n\nText.\n\n## What it changes", "## What it changes\n\nText.\n\n## What it asks",
            f"headings: {swapped}",
        )
        self.assert_found("## Limits\n\nText.\n", "## Limits\n\n", "empty section: Limits")

    def test_a_heading_in_code_is_none(self):
        self.assert_found("## Example\n\nText.\n", "## Example\n\n```md\n## Goal\n```\n")

    def test_wrong_facts(self):
        self.assert_found("| Loads by itself | Text. |\n", "", "facts: Call, Agents, Needs, Source")
        self.assert_found("| Needs | Text. |", "| Needs |  |", "facts: Call, Loads by itself, Agents, Source")
        self.assert_found("| Fact | Value |", "| Name | Value |", "no table of facts after one opening paragraph")

    def test_a_wrong_title_or_opening(self):
        opening = "no opening paragraph with a first sentence of 40 to 160 characters"
        self.assert_found("# /toolkit:plan", "# Plan", "the title is not /toolkit:plan")
        sentence = "Writes a made-up page, long enough for a description. More."
        for length, problems_wanted in ((39, [opening]), (40, []), (160, []), (161, [opening])):
            self.assert_found(sentence, "a" * (length - 1) + ".", *problems_wanted)
        self.assert_found(sentence + "\n\n", "", opening, "no table of facts after one opening paragraph")

    def test_a_page_of_how_it_works(self):
        page = "# Limits\n\nWhat a made-up page leaves out, in one long sentence.\n\n## Own heading\n\nText.\n"
        self.assertEqual(layout_problems(page, "how-it-works", "limits"), [])
        self.assertEqual(layout_problems(page.replace("# Limits", "Limits"), "how-it-works", "limits"), ["no title"])
        self.assertEqual(
            layout_problems("# Limits\n\n## Own heading\n\nText.\n", "how-it-works", "limits"),
            ["no opening paragraph with a first sentence of 40 to 160 characters"],
        )

    def test_a_rule_skill_without_its_rules(self):
        page = self.page("go", "`/toolkit:go`", "rules")
        self.assertEqual(layout_problems(page, "skills", "go"), [])
        found = layout_problems(page.replace("## The rules\n\nText.\n", ""), "skills", "go")
        self.assertEqual(
            found,
            [
                "headings: When to use it, Details it reads when needed, What it asks, What it changes, Example, "
                "Limits, Related"
            ],
        )
        # The headings of a skill that users call are not those of a rule skill.
        called = self.page("go", "`/toolkit:go`")
        self.assertEqual(layout_problems(called, "skills", "go"), [f"headings: {self.HEADINGS}"])

    def test_a_hook_page_without_a_heading(self):
        self.assertEqual(layout_problems(self.hook_page(), "hooks", "git"), [])
        found = layout_problems(self.hook_page().replace("## What it lets through\n\nText.\n", ""), "hooks", "git")
        self.assertEqual(
            found,
            ["headings: When it runs, What it does, What it asks, What it changes, Example, Limits, Related"],
        )

    def test_a_wrong_fact_of_a_hook(self):
        for events in ("`Stop`", "`PreToolUse`, `Stop`", "Before a command."):
            with self.subTest(events):
                page = self.hook_page(events=events)
                self.assertEqual(layout_problems(page, "hooks", "git"), ["Events are not `PreToolUse`"])
        for settings in ("Nothing.", "`TOOLKIT_HOOKS_OFF=commands`", "`TOOLKIT_HOOKS_OFF=github`"):
            with self.subTest(settings):
                page = self.hook_page(settings=settings)
                found = layout_problems(page, "hooks", "git")
                self.assertEqual(found, ["Settings do not name `TOOLKIT_HOOKS_OFF=git`"])
        page = self.hook_page().replace("# The git hook", "# The git guard")
        self.assertEqual(layout_problems(page, "hooks", "git"), ["the title is not The git hook"])

    def test_the_events_of_a_hook(self):
        self.assertEqual(events_of("git"), ["PreToolUse"])
        self.assertEqual(events_of("format"), ["PostToolUse"])
        self.assertEqual(events_of("confirm"), ["PreToolUse", "PostToolUse", "PostToolUseFailure"])
        self.assertEqual(events_of("attribution"), ["PreToolUse"])
        self.assertIn("Interrupt", events_of("review"))
        self.assertEqual(set(HOOK_MODULES), set(common.HOOKS))

    def test_a_setting_that_does_not_exist(self):
        page = self.hook_page(settings="`TOOLKIT_HOOKS_OFF=git`, `TOOLKIT_GONE`")
        self.assertEqual(layout_problems(page, "hooks", "git"), ["unknown setting: TOOLKIT_GONE"])

    def test_a_missing_page_and_a_page_of_a_removed_hook(self):
        self.assertEqual(page_differences({"git", "ide"}, {"git"}, "hook"), ["no hook: ide"])
        self.assertEqual(page_differences({"git"}, {"git", "ide"}, "hook"), ["no page: ide"])
        listing = "| Hook | What it does |\n| --- | --- |\n| [`git`](git.md) | Guards. |\n"
        self.assertEqual(missing_rows(listing, ("git", "ide"), "{}"), ["ide"])

    def test_a_missing_page_and_a_page_of_a_removed_skill(self):
        self.assertEqual(page_differences({"go", "plan"}, {"go", "plan"}), [])
        self.assertEqual(page_differences({"plan"}, {"go", "plan"}), ["no page: go"])
        self.assertEqual(page_differences({"go", "plan"}, {"plan"}), ["no skill: go"])

    def test_a_detail_file_that_the_page_does_not_name(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        for name in ("input.md", "jdbc.md"):
            (folder / name).write_text("", encoding="utf-8")
        rows = "| File | What it covers |\n| --- | --- |\n| [`input.md`](input.md) | Input. |\n"
        page = f"## Details it reads when needed\n\n{rows}\n## Limits\n\nSee `jdbc.md`.\n"
        self.assertEqual(unnamed_references(page, folder), ["jdbc.md"])
        both = page.replace("| Input. |\n", "| Input. |\n| `jdbc.md` | SQL. |\n")
        self.assertEqual(unnamed_references(both, folder), [])
        self.assertEqual(unnamed_references(page, folder / "none"), [])

    def test_a_missing_row_of_the_list(self):
        listing = "| Skill | What it does |\n| --- | --- |\n| [`/toolkit:plan`](plan.md) | Plans. |\n"
        self.assertEqual(missing_rows(listing, ("plan",)), [])
        self.assertEqual(missing_rows(listing, ("plan", "adr")), ["adr"])
        self.assertEqual(missing_rows(listing.replace("plan.md", "develop.md"), ("plan",)), ["plan"])
        optional = "| [`/toolkit-jira:issues`](issues.md) | Issues. |\n"
        self.assertEqual(missing_rows(optional, ("issues",)), [])
        self.assertEqual(missing_rows(optional.replace("toolkit-jira", "toolkit"), ("issues",)), ["issues"])

    FLOW_STARTERS = "[a](../skills/develop.md), [b](../workflows/develop-flow.md)"
    FLOW_AGENTS = "[a](../agents/developer.md), [b](../agents/check-runner.md), [c](../agents/reviewer.md)"
    KEYS = "`root`, `plan`, `copies`, `steps`, `final`"

    def agent_page(self, name="check-runner", **changed):
        values = {"Started by": self.FLOW_STARTERS, "Tools": "only `Bash`", "Model": "`haiku`", "Effort": "not set"}
        return self.page(name, kind="agents", title=f"toolkit:{name}", values={**values, **changed})

    def workflow_page(self, gets=KEYS, **changed):
        values = {"Started by": "[a](../skills/develop.md)", "Agents": self.FLOW_AGENTS, "Arguments": self.KEYS}
        page = self.page("develop-flow", kind="workflows", title="toolkit:develop-flow", values={**values, **changed})
        return page.replace("## What it gets\n\nText.\n", f"## What it gets\n\n{gets}\n")

    def test_an_agent_page_without_a_heading(self):
        self.assertEqual(layout_problems(self.agent_page(), "agents", "check-runner"), [])
        page = self.agent_page().replace("## What it gets\n\nText.\n", "")
        self.assertEqual(
            layout_problems(page, "agents", "check-runner"),
            ["headings: When it runs, What it does, What it asks, What it changes, Example, Limits, Related"],
        )
        page = self.agent_page().replace("# toolkit:check-runner", "# /toolkit:check-runner")
        self.assertEqual(layout_problems(page, "agents", "check-runner"), ["the title is not toolkit:check-runner"])

    def test_a_wrong_model_tool_or_effort_of_an_agent(self):
        for fact, value, right in (
            ("Model", "`opus`", "`haiku`"),
            ("Tools", "only `Bash`, `Read`", "only `Bash`"),
            ("Tools", "all except `Bash`", "only `Bash`"),
            ("Effort", "`high`", "not set"),
        ):
            with self.subTest(value):
                page = self.agent_page(**{fact: value})
                self.assertEqual(layout_problems(page, "agents", "check-runner"), [f"{fact} is not {right}"])
        right = "all except `Agent`, `Edit`, `Write`, `NotebookEdit`"
        values = {"Started by": "[a](../skills/pr-review.md), [b](../workflows/pr-review-flow.md)", "Model": "`opus`"}
        page = self.agent_page("code-reviewer", Tools=right, Effort="`high`", **values)
        self.assertEqual(layout_problems(page, "agents", "code-reviewer"), [])
        for tools in ("all except `Agent`, `Edit`, `Write`", f"{right}, `Bash`"):
            with self.subTest(tools):
                found = layout_problems(page.replace(right, tools), "agents", "code-reviewer")
                self.assertEqual(found, [f"Tools is not {right}"])

    def test_a_wrong_starter(self):
        wrong = "Started by does not link exactly skills/develop, workflows/develop-flow"
        for value in (
            "Text.",
            "[b](../workflows/develop-flow.md)",
            "[a](../skills/develop.md)",
            f"{self.FLOW_STARTERS}, [c](../skills/plan.md)",
        ):
            with self.subTest(value):
                page = self.agent_page(**{"Started by": value})
                self.assertEqual(layout_problems(page, "agents", "check-runner"), [wrong])

    def test_who_starts_an_agent(self):
        skills = {name: ("skills", name) for name in ("plan", "develop", "pr-review", "write-tests")}
        flows = {name: ("workflows", name) for name in ("develop-flow", "pr-review-flow")}
        # check-runner is named only by the workflow, plan-repo-reviewer by develop only through the skill plan.
        self.assertEqual(starters("check-runner"), {skills["develop"], flows["develop-flow"]})
        self.assertEqual(starters("plan-repo-reviewer"), {skills["plan"], skills["develop"]})
        self.assertEqual(starters("i18n-reviewer"), {skills["pr-review"], flows["pr-review-flow"]})
        self.assertEqual(starters("report-writer"), {skills["pr-review"], flows["pr-review-flow"]})
        called = {skills["develop"], skills["pr-review"], skills["write-tests"], *flows.values()}
        self.assertEqual(starters("reviewer"), called)
        self.assertEqual(starters("develop-flow"), {skills["develop"]})

    def test_the_arguments_of_a_workflow(self):
        script = "// args:    {root, steps: [{id, rules: [path]}],\n//           purpose: null | {text}, language}\nx\n"
        self.assertEqual(argument_keys(script), ["root", "steps", "purpose", "language"])
        self.assertEqual(layout_problems(self.workflow_page(), "workflows", "develop-flow"), [])
        wrong = f"Arguments are not {self.KEYS}"
        for value in ("`root`, `plan`, `copies`, `steps`", f"{self.KEYS}, `base`"):
            with self.subTest(value):
                page = self.workflow_page(Arguments=value)
                self.assertEqual(layout_problems(page, "workflows", "develop-flow"), [wrong])
        page = self.workflow_page(gets="`root`, `plan`, `copies`, `final`")
        self.assertEqual(layout_problems(page, "workflows", "develop-flow"), ["What it gets does not name `steps`"])

    def test_a_wrong_agent_of_a_workflow(self):
        wrong = "Agents does not link exactly check-runner, developer, reviewer"
        for value in ("[a](../agents/developer.md)", f"{self.FLOW_AGENTS}, [d](../agents/code-reviewer.md)"):
            with self.subTest(value):
                page = self.workflow_page(Agents=value)
                self.assertEqual(layout_problems(page, "workflows", "develop-flow"), [wrong])

    def test_a_missing_page_and_a_page_of_a_removed_agent(self):
        found = page_differences({"reviewer", "gone"}, {"reviewer", "developer"}, "agent")
        self.assertEqual(found, ["no page: developer", "no agent: gone"])
        listing = "| Agent | What it does |\n| --- | --- |\n| [`toolkit:reviewer`](reviewer.md) | Judges. |\n"
        self.assertEqual(missing_rows(listing, ("reviewer", "developer"), "toolkit:{}"), ["developer"])

    def server_page(self, name="jira", count="20"):
        rows = "".join(
            f"| `{tool}` | Text. | {'Yes' if writes else 'No'} |\n" for tool, writes in server_tools(name).items()
        )
        table = f"| Tool | What it does | Changes something |\n| --- | --- | --- |\n{rows}"
        page = self.page(name, kind="servers", title=f"{name} MCP server", values={"Tools": count})
        return page.replace("## Tools\n\nText.\n", f"## Tools\n\n{table}")

    def test_the_tools_of_a_server(self):
        changing = {
            "jira": {
                "add_comment", "edit_comment", "transition_issue", "create_issue", "edit_issue", "assign_issue",
                "move_to_sprint", "add_worklog",
            },
            "confluence": {"create_page", "update_page", "add_comment"},
            "models": {"ask_model"},
        }
        for name, count in (("jira", 20), ("confluence", 9), ("models", 2)):
            with self.subTest(name):
                tools = server_tools(name)
                self.assertEqual(len(tools), count)
                self.assertEqual({tool for tool, writes in tools.items() if writes}, changing[name])

    def test_a_server_page_without_a_heading(self):
        self.assertEqual(layout_problems(self.server_page(), "servers", "jira"), [])
        self.assertEqual(layout_problems(self.server_page("confluence", "9"), "servers", "confluence"), [])
        page = self.server_page().replace("## Limits\n\nText.\n", "")
        self.assertEqual(
            layout_problems(page, "servers", "jira"),
            ["headings: When to use it, How it works, Tools, What it asks, What it changes, Example, Related"],
        )
        page = self.server_page().replace("# jira MCP server", "# jira server")
        self.assertEqual(layout_problems(page, "servers", "jira"), ["the title is not jira MCP server"])

    def test_a_wrong_tool_or_number_of_a_server(self):
        for count in ("19", "21", "Twenty."):
            with self.subTest(count):
                page = self.server_page(count=count)
                self.assertEqual(layout_problems(page, "servers", "jira"), ["Tools is not 20"])
        row = "| `get_issue` | Text. | No |\n"
        rows = f"the rows under Tools are not {codes(sorted(server_tools('jira')))}"
        self.assertIn(row, self.server_page())
        for new in ("", row * 2, f"{row}| `delete_issue` | Text. | Yes |\n", "| get_issue | Text. | No |\n"):
            with self.subTest(new):
                page = self.server_page().replace(row, new)
                self.assertEqual(layout_problems(page, "servers", "jira"), [rows])
        for tool, said, right in (("create_issue", "No", "Yes"), ("get_issue", "Yes", "No")):
            with self.subTest(tool):
                page = self.server_page().replace(f"| `{tool}` | Text. | {right} |", f"| `{tool}` | Text. | {said} |")
                wrong = f"`{tool}` changes something is not {right}"
                self.assertEqual(layout_problems(page, "servers", "jira"), [wrong])

    def test_a_missing_page_and_a_page_of_a_removed_server(self):
        found = page_differences({"jira", "gone"}, {"jira", "confluence"}, "server")
        self.assertEqual(found, ["no page: confluence", "no server: gone"])
        listing = "| Server | What it does |\n| --- | --- |\n| [jira MCP server](jira.md) | Issues. |\n"
        self.assertEqual(missing_rows(listing, ("jira", "confluence"), "{} MCP server"), ["confluence"])
        self.assertEqual(missing_rows(listing.replace("jira.md", "confluence.md"), ("jira",), "{} MCP server"), ["jira"])


class UnlinkedTest(unittest.TestCase):
    """The check of the links between the pages finds what is not linked, shown with made-up pages."""

    def related(self, text, chapter="skills", name="plan"):
        return unlinked(f"## Limits\n\nSee `toolkit:adr`.\n\n## Related\n\n{text}\n", chapter, name)

    def how(self, text):
        return unlinked(f"# A page\n\n{text}\n", "how-it-works", "parts")

    def test_the_names_under_related(self):
        for named, page in (
            ("`toolkit:developer`", "agents/developer.md"),
            ("`toolkit:develop-flow`", "workflows/develop-flow.md"),
            ("`/toolkit:develop <plan> --flow`", "skills/develop.md"),
            ("`git`", "hooks/git.md"),
            ("The server `jira`", "servers/jira.md"),
            ("The jira MCP server", "servers/jira.md"),
        ):
            with self.subTest(named):
                self.assertEqual(self.related(f"- {named} does it."), [f"Related: no link to {page}"])
                right = f"- [{named}](../{page}#limits) does it, and {named} again."
                self.assertEqual(self.related(right), [])

    def test_what_is_no_component_to_link(self):
        for text in (
            "`/toolkit:plan` is this page, `toolkit` the plugin and `Replaces toolkit:php.` a sentence.",
            "~~~text\n`toolkit:developer`\n~~~",
            "The plugin `jira`, `git log` and `TOOLKIT_HOOKS_OFF=git`.",
        ):
            with self.subTest(text):
                self.assertEqual(self.related(text), [])

    def test_a_link_to_another_page(self):
        wrong = ["Related: no link to agents/reviewer.md"]
        for target, found in (
            ("reviewer.md", []),
            ("developer.md", wrong),
            ("../skills/reviewer.md", wrong),
            ("https://example.com/reviewer.md", wrong),
            ("#reviewer", wrong),
        ):
            with self.subTest(target):
                self.assertEqual(self.related(f"[`toolkit:reviewer`]({target})", "agents", "developer"), found)

    def test_the_names_in_the_facts(self):
        for fact in ("Agents", "Started by"):
            with self.subTest(fact):
                page = f"| Fact | Value |\n| --- | --- |\n| {fact} | `toolkit:reviewer` after every change |\n"
                self.assertEqual(unlinked(page, "skills", "develop"), [f"{fact}: no link to agents/reviewer.md"])
                right = page.replace("`toolkit:reviewer`", "[`toolkit:reviewer`](../agents/reviewer.md)")
                self.assertEqual(unlinked(right, "skills", "develop"), [])
        self.assertEqual(unlinked("| Needs | `toolkit:reviewer` |\n", "skills", "develop"), [])

    def test_the_first_mention_on_a_page_of_how_it_works(self):
        link = "[`/toolkit:plan`](../skills/plan.md)"
        self.assertEqual(self.how(f"{link} plans. Then `/toolkit:plan` asks."), [])
        self.assertEqual(self.how(f"`/toolkit:plan` plans, see {link}."), ["page: no link to skills/plan.md"])
        self.assertEqual(self.how(f"## What `/toolkit:plan` does\n\n{link} plans."), [])

    def test_a_name_that_also_means_something_else(self):
        for text in ("`git`, `gh` and `glab` commands.", "The plugins `jira` and `confluence`."):
            with self.subTest(text):
                self.assertEqual(self.how(text), [])
        for text, pages in (
            ("The hook `edit`.", ["hooks/edit.md"]),
            ("`confirm` asks you.", ["hooks/confirm.md"]),
            ("The hooks [`commands`](../hooks/commands.md) and `git`.", ["hooks/git.md"]),
            ("The servers `jira` and\n`confluence`.", ["servers/jira.md", "servers/confluence.md"]),
        ):
            with self.subTest(text):
                self.assertEqual(self.how(text), [f"page: no link to {page}" for page in pages])


class TablesTest(unittest.TestCase):
    """The tables of the README and the site, and the list of the hooks, which makes their tiles on the site, are short
    and lead to the pages, shown also with made-up tables."""

    maxDiff = None

    def tables(self):
        """Return each text with tables of components, and how it links to a page of the book."""
        hooks = (ROOT / "docs/hooks/README.md").read_text(encoding="utf-8")
        return (
            ("README.md", section(README, "Components"), in_repository),
            ("components.mdx", site_page("reference/components.mdx"), on_site),
            ("docs/hooks/README.md", hooks, lambda page: page.removeprefix("hooks/")),
        )

    def test_every_name_links_to_its_page(self):
        for name, text, address in self.tables():
            with self.subTest(name):
                self.assertGreaterEqual(len(table_rows(text)), len(common.HOOKS))
                self.assertEqual(unlinked_rows(text, address), [])

    def test_the_text_beside_a_name_is_short(self):
        for name, text, _ in self.tables():
            with self.subTest(name):
                self.assertEqual(long_rows(text), [])

    def test_the_skills_further_up_in_the_readme(self):
        text = section(README, "From a task to a pull request")
        self.assertEqual(len(table_rows(text)), 4)
        self.assertEqual(unlinked_rows(text, in_repository), [])

    def test_the_readme_leads_to_the_contents(self):
        self.assertIn("docs/README.md", [target for _, target in LINKED.findall(README)])

    def test_the_contents_and_the_lists_lead_to_every_page(self):
        self.assertEqual(unlisted(ROOT), [])

    @staticmethod
    def made_up(*rows):
        return "Text.\n\n| Name | What it does |\n| --- | --- |\n" + "".join(f"{row}\n" for row in rows) + "\nText.\n"

    def test_a_name_without_a_link_and_one_with_the_link_of_another_page(self):
        for cell, address, found in (
            ("[`/toolkit:plan <task>`](docs/skills/plan.md)", in_repository, []),
            ("[`/toolkit:develop [--loop]`](/toolkit/skills/develop/)", on_site, []),
            ("[`toolkit:reviewer`](/toolkit/agents/reviewer/)", on_site, []),
            ("[`git`](docs/hooks/git.md)", in_repository, []),
            ("[`jira` MCP server](docs/servers/jira.md)", in_repository, []),
            ("`/toolkit:plan <task>`", in_repository, "/toolkit:plan <task>: no link to docs/skills/plan.md"),
            (
                "[`/toolkit:plan`](docs/skills/develop.md)", in_repository,
                "/toolkit:plan: no link to docs/skills/plan.md",
            ),
            ("[`git`](/toolkit/hooks/#git)", on_site, "git: no link to /toolkit/hooks/git/"),
            ("`jira` MCP server", in_repository, "jira: no link to docs/servers/jira.md"),
            ("[`jira`](/toolkit/skills/jira/)", on_site, "jira: no link to /toolkit/servers/jira/"),
            (
                "[`toolkit:develop-flow`](docs/agents/develop-flow.md)", in_repository,
                "toolkit:develop-flow: no link to docs/workflows/develop-flow.md",
            ),
            ("`gone`", in_repository, "`gone`: no component"),
        ):
            with self.subTest(cell):
                text = self.made_up(f"| {cell} | What it does. |")
                self.assertEqual(unlinked_rows(text, address), [found] if found else [])

    def test_a_long_text_beside_a_name(self):
        link = "[aa](/toolkit/guides/plan/)"
        for text, found in (
            ("a" * 200, []),
            ("a" * 201, ["`git`: 201 characters"]),
            # The address of a link and the backticks of code are not read.
            (f"`{'a' * 200}`", []),
            (f"{'a' * 198}{link}", []),
            (f"{'a' * 199}{link}", ["`git`: 201 characters"]),
        ):
            with self.subTest(text=text[-40:], length=len(text)):
                self.assertEqual(long_rows(self.made_up(f"| `git` | {text} |")), found)
        self.assertEqual(long_rows(self.made_up(f"| `git` | Short. | {'a' * 201} |")), ["`git`: 201 characters"])

    def test_a_chapter_or_a_page_that_nothing_leads_to(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        files = {
            "docs/README.md": "[Skills](skills/README.md)",
            "docs/skills/README.md": "[`/toolkit:plan`](plan.md)",
            "docs/skills/plan.md": "Text.",
            "docs/plans/a.md": "A plan is no page.",
        }
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        self.assertEqual(unlisted(root), [])
        (root / "docs/skills/adr.md").write_text("Text.", encoding="utf-8")
        self.assertEqual(unlisted(root), ["docs/skills/README.md: no link to adr.md"])
        (root / "docs/hooks").mkdir()
        (root / "docs/hooks/git.md").write_text("Text. `[no](git.md)`", encoding="utf-8")
        self.assertEqual(
            unlisted(root),
            [
                "docs/README.md: no link to hooks/README.md",
                "docs/hooks/README.md: no link to git.md",
                "docs/skills/README.md: no link to adr.md",
            ],
        )


if __name__ == "__main__":
    unittest.main()
