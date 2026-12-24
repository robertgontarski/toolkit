import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import PLUGINS, FakeServer, server_modules

with server_modules("confluence"):
    import main
    from atlassian.errors import ToolError
    from confluence.markdown import to_storage
    from confluence.storage import Renderer, parse, parse_html, readable_entities

API = "/wiki/rest/api"
ANN = {"username": "ann", "displayName": "Ann Smith", "userKey": "k1"}
TOC = '<ac:structured-macro ac:name="toc"/>'


def code(text, language=""):
    parameter = f'<ac:parameter ac:name="language">{language}</ac:parameter>' if language else ""
    body = f"<ac:plain-text-body><![CDATA[{text}]]></ac:plain-text-body>"
    return f'<ac:structured-macro ac:name="code">{parameter}{body}</ac:structured-macro>'


def to_markdown(storage):
    return Renderer("https://wiki.example.com", "DOCS").render(parse(storage))


class FakeConfluence(FakeServer):
    """Holds pages. A write changes them the way Confluence does."""

    def __init__(self):
        super().__init__()
        self.pages = {}
        self.on("GET", f"{API}/user/current", ANN)
        self.on("GET", f"{API}/space/DOCS", {"key": "DOCS", "name": "Documents"})
        self.on("GET", f"{API}/content", self.by_title)
        self.on("POST", f"{API}/content", self.create)

    def page(self, page_id, title, storage, version=1, space="DOCS", **more):
        self.pages[page_id] = {
            "id": page_id,
            "type": "page",
            "title": title,
            "space": {"key": space, "name": "Documents"},
            "version": {"number": version, "when": "2026-01-02T10:00:00.000Z", "by": ANN},
            "body": {"storage": {"value": storage}},
            "_links": {"webui": f"/display/{space}/x{page_id}"},
            **more,
        }
        self.on("GET", f"{API}/content/{page_id}", lambda *_: self.pages[page_id])
        self.on("PUT", f"{API}/content/{page_id}", lambda _, body: self.update(page_id, body))
        return self.pages[page_id]

    def by_title(self, query, _):
        wanted = (query["spaceKey"][0], query["title"][0])
        return {"results": [p for p in self.pages.values() if (p["space"]["key"], p["title"]) == wanted]}

    def create(self, _, body):
        if body["type"] == "comment":
            return {"id": "900"}
        return self.page("77", body["title"], body["body"]["storage"]["value"])

    def update(self, page_id, body):
        page = self.pages[page_id]
        if body["version"]["number"] != page["version"]["number"] + 1:
            return 409, {"message": "Version must be incremented"}
        page.update(title=body["title"], version=body["version"], body=body["body"])
        return page


class ConfluenceCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.wiki = FakeConfluence()
        self.addCleanup(self.wiki.close)
        clean = {k: v for k, v in os.environ.items() if not re.match("(?i)CONFLUENCE_|CURL_CA|.*_proxy$", k)}
        self.base = f"{self.wiki.url}/wiki"
        clean.update(CLAUDE_CONFIG_DIR=temp.name, CONFLUENCE_BASE_URL=self.base, CONFLUENCE_PAT="secret-token")
        patch = mock.patch.dict(os.environ, clean, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.server = main.create_server()

    def ok(self, tool, **arguments):
        text, failed = self.server.call(tool, arguments)
        self.assertFalse(failed, text)
        return text

    def fails(self, tool, **arguments):
        text, failed = self.server.call(tool, arguments)
        self.assertTrue(failed, text)
        self.assertNotIn("Internal error", text)
        return text

    def after_preview(self, preview, arguments):
        found = re.search(r"and also:\n```json\n(.*?)\n```", preview, re.S)
        self.assertTrue(found, preview)
        return {**arguments, **json.loads(found[1])}


class SharedLayerTest(unittest.TestCase):
    def test_both_plugins_have_the_same_copy(self):
        def files(plugin):
            root = PLUGINS / plugin / "server/atlassian"
            return {path.name: path.read_bytes() for path in root.glob("*") if path.is_file()}

        jira, confluence = files("jira"), files("confluence")
        self.assertIn("rest.py", jira)
        self.assertEqual(sorted(jira), sorted(confluence))
        for name in jira:
            self.assertTrue(jira[name] == confluence[name], f"atlassian/{name} differs between the plugins")

    def test_the_servers_do_not_share_modules(self):
        self.assertIn("plugins/confluence/", Path(main.__file__).as_posix())
        with server_modules("jira"):
            import main as other
        self.assertIn("plugins/jira/", Path(other.__file__).as_posix())


class ProtocolTest(ConfluenceCase):
    def test_every_write_asks_the_user(self):
        tools = self.server.answer({"id": 1, "method": "tools/list"})["result"]["tools"]
        flagged = {t["name"] for t in tools if t.get("_meta") == {"anthropic/requiresUserInteraction": True}}
        self.assertEqual(flagged, {"create_page", "update_page", "add_comment"})
        for tool in tools:
            self.assertEqual(tool["annotations"]["readOnlyHint"], tool["name"] not in flagged)

    def test_configuration(self):
        self.assertIn("Ann Smith (ann)", self.ok("whoami"))
        self.assertEqual(self.wiki.log[0][4]["Authorization"], "Bearer secret-token")
        for name in ("BASE_URL", "PAT"):
            del os.environ[f"CONFLUENCE_{name}"]
            os.environ[f"CONFLUENCE_OPTION_{name}"] = ""
        text = self.fails("whoami")
        self.assertIn("Confluence is not configured", text)
        self.assertIn('CONFLUENCE_BASE_URL="https://confluence.example.com"', text)
        os.environ.update(CONFLUENCE_BASE_URL="http://wiki.example.com", CONFLUENCE_PAT="t")
        self.assertIn("CONFLUENCE_ALLOW_HTTP=1", self.fails("whoami"))

    def test_an_anonymous_answer_is_not_a_login(self):
        self.wiki.on("GET", f"{API}/user/current", {"type": "anonymous", "displayName": "Anonymous"})
        self.assertIn("one from Jira does not work", self.fails("whoami"))


class ToStorageTest(unittest.TestCase):
    def check(self, markdown, storage):
        self.assertEqual(to_storage(markdown), storage)
        parse(storage)

    def test_blocks(self):
        for markdown, storage in {
            "# A\n\nb\nc": "<h1>A</h1><p>b c</p>",
            "## A ##\ntext": "<h2>A</h2><p>text</p>",
            "Title\n---\n\n---": "<h2>Title</h2><hr/>",
            "a  \nb\\\nc": "<p>a<br/>b<br/>c</p>",
            "> a\n> - b": "<blockquote><p>a</p><ul><li>b</li></ul></blockquote>",
            "3. a\n4. b": '<ol start="3"><li>a</li><li>b</li></ol>',
            "- a\n\n  b": "<ul><li><p>a</p><p>b</p></li></ul>",
            "a\n- b\n\nc": "<p>a</p><ul><li>b</li></ul><p>c</p>",
            "In\n2020. was": "<p>In 2020. was</p>",
            "#hash": "<p>#hash</p>",
            "": "",
        }.items():
            with self.subTest(markdown):
                self.check(markdown, storage)

    def test_nested_lists(self):
        nested = "<ol><li>a<ul><li>b<ul><li>c</li></ul></li><li>d</li></ul></li><li>e</li></ol>"
        self.check("1. a\n   - b\n     - c\n   - d\n2. e", nested)
        self.check("1. a\n  - b\n    - c\n  - d\n2. e", nested)  # less indented than CommonMark asks for

    def test_inline(self):
        for markdown, inner in {
            "**a** *b* _c_ ***d***": "<strong>a</strong> <em>b</em> <em>c</em> <em><strong>d</strong></em>",
            "~~a~~ ~b~": '<span style="text-decoration: line-through;">a</span> ~b~',
            "snake_case_name 2 * 3 * 4": "snake_case_name 2 * 3 * 4",
            "count(*) and sum(*)": "count(*) and sum(*)",
            r"\*a\* \\ C:\dir": r"*a* \ C:\dir",
            "a < b & <script>": "a &lt; b &amp; &lt;script&gt;",
            "[a](https://e.com/x_(y)?a=1&b=2)": '<a href="https://e.com/x_(y)?a=1&amp;b=2">a</a>',
            "[**a**](#b)": '<a href="#b"><strong>a</strong></a>',
            "[a](javascript:alert)": "[a](javascript:alert)",
            "see https://e.com/a_b_c.": 'see <a href="https://e.com/a_b_c">https://e.com/a_b_c</a>.',
            "[x] [y]": "[x] [y]",
            "![a](https://e.com/a.png)": '<ac:image ac:alt="a"><ri:url ri:value="https://e.com/a.png"/></ac:image>',
            "![](attachment:a%20b.png)": '<ac:image><ri:attachment ri:filename="a b.png"/></ac:image>',
        }.items():
            with self.subTest(markdown):
                self.check(markdown, f"<p>{inner}</p>")

    def test_code_is_left_alone(self):
        source = 'def f(a):\n\treturn "**x** <b> &nbsp; ]]>"\n\n\n# not a heading\n- not a list\n'
        for markdown in (f"```\n{source}\n```", "1. item\n\n   ```\n   " + source.replace("\n", "\n   ") + "\n   ```"):
            macro = parse(to_storage(markdown)).find(".//{ac}plain-text-body")
            self.assertEqual(macro.text, source)
        self.check("`a|b **c** <d>` ``e`f``", "<p><code>a|b **c** &lt;d&gt;</code> <code>e`f</code></p>")
        self.check("- a\n  ```\nx\n  y\n  ```\n- b", f"<ul><li>a{code(chr(10).join(['x', '  y']))}</li><li>b</li></ul>")
        self.check("    x\n      y", code("x\n  y"))
        self.check("````\n```\nx\n```\n````", code("```\nx\n```"))
        with self.assertRaisesRegex(ToolError, "never closed"):
            to_storage("```\nx\n\n# rest of the page")

    def test_code_language_and_title(self):
        self.check("```python\nx\n```", code("x", "py"))
        self.check("```rust\nx\n```", code("x", "text"))
        self.assertIn('<ac:parameter ac:name="title">a.sh</ac:parameter>', to_storage('```sh title="a.sh"\nx\n```'))

    def test_panels(self):
        body = "<ac:rich-text-body><p>b</p></ac:rich-text-body></ac:structured-macro>"
        title = '<ac:parameter ac:name="title">Be careful</ac:parameter>'
        self.check("> [!WARNING] Be careful\n> b", f'<ac:structured-macro ac:name="warning">{title}{body}')
        self.check("> [!IMPORTANT]\n> b", f'<ac:structured-macro ac:name="note">{body}')

    def test_tables(self):
        self.check(
            "| A | B |\n|---|:-:|\n| `x \\| y` | a<br>b |\n| c |\ntext",
            "<table><tbody><tr><th>A</th><th>B</th></tr><tr><td><code>x | y</code></td><td>a<br/>b</td></tr>"
            "<tr><td>c</td><td></td></tr></tbody></table><p>text</p>",
        )
        with self.assertRaisesRegex(ToolError, "3 cells and the header 2"):
            to_storage("| A | B |\n|---|---|\n| `x | y` | b |")

    def test_what_cannot_be_saved_is_refused(self):
        for markdown, reason in {
            "![a](./a.png)": "attach the file",
            "a ⟦macro toc⟧": "placeholder of a macro",
        }.items():
            with self.assertRaisesRegex(ToolError, reason):
                to_storage(markdown)
        self.assertIn("⟦macro", to_storage("`⟦macro toc⟧`"))

    def test_long_input_is_fast(self):
        for text in ("[" * 40000, "*a " * 20000, "` `` " * 8000, "[a](" * 10000, "#" + " " * 40000 + "x"):
            to_storage(text)


class ToMarkdownTest(unittest.TestCase):
    def test_what_markdown_can_hold_survives_both_ways(self):
        for storage in (
            '<p><span style="text-decoration: line-through;">a</span></p>',
            "<h2>A # b</h2><p>1. x <strong>b</strong><br/>- c</p><hr/>",
            "<p>*a* _b_ `c` [d](e) &lt;br&gt; ~~f~~ C:\\*.txt &amp;amp;</p>",
            '<p><a href="https://e.com/(x)?a=1&amp;b=2">l [1</a> <code>a`|b</code></p>',
            f"<ol><li>a{code('x')}</li><li><p>b</p><p>c</p></li><li>d<ul><li>e</li></ul></li></ol>",
            "<table><tbody><tr><th>A</th></tr><tr><td><code>a|b</code><br/>c</td></tr></tbody></table>",
            "<table><tbody><tr><td>no header</td><td></td></tr></tbody></table>",
            '<blockquote><p>q</p></blockquote><ac:structured-macro ac:name="info"><ac:rich-text-body><p>a</p>'
            f"{code('b')}</ac:rich-text-body></ac:structured-macro>",
            code("```\n\n</p> ", "sql"),
        ):
            with self.subTest(storage):
                self.assertEqual(to_storage(to_markdown(storage)), storage)

    def lost(self, storage):
        renderer = Renderer("https://wiki.example.com", "DOCS", {"k1": "Ann Smith"})
        return renderer.render(parse(storage)), dict(renderer.special), renderer.styles

    def test_what_markdown_cannot_hold_is_counted(self):
        jira = '<ac:structured-macro ac:name="jira"><ac:parameter ac:name="key">PROJ-1</ac:parameter></ac:structured-macro>'
        for storage, text, special in (
            (TOC, "⟦macro toc⟧", "macro toc"),
            (f"<p>See {jira}</p>", "See ⟦macro jira: key=PROJ-1⟧", "macro jira"),
            ('<p><ac:link><ri:user ri:userkey="k1"/></ac:link></p>', "@Ann Smith", "mention of a person"),
            (
                '<p><ac:link><ri:page ri:content-title="A &amp; b"/></ac:link></p>',
                "[A & b](https://wiki.example.com/display/DOCS/A+%26+b)",
                "link to a page (becomes a plain address)",
            ),
            (
                "<ac:task-list><ac:task><ac:task-status>complete</ac:task-status><ac:task-body>a</ac:task-body>"
                "</ac:task></ac:task-list>",
                "- [x] a",
                "task list",
            ),
            (
                '<ac:structured-macro ac:name="expand"><ac:rich-text-body><p>a</p></ac:rich-text-body>'
                "</ac:structured-macro>",
                "⟦macro expand⟧\n\na",
                "macro expand",
            ),
            ("<ac:new-thing>a</ac:new-thing>", "a", "ac:new-thing"),
        ):
            with self.subTest(special):
                self.assertEqual(self.lost(storage)[:2], (text, {special: 1}))

    def test_tables_with_merged_cells_and_lists(self):
        text, special, styles = self.lost(
            '<table class="wrapped"><tbody><tr><th>A</th><th>B</th></tr><tr><td rowspan="2">x</td>'
            '<td style="color: red;"><ul><li>1</li><li>2</li></ul></td></tr><tr><td>y</td></tr></tbody></table>'
        )
        self.assertEqual(text, "| A | B |\n| --- | --- |\n| x | - 1<br>- 2 |\n| x | y |")
        self.assertEqual(special, {"merged table cells": 1, "table cells with lists, code or other blocks": 1})
        self.assertEqual(styles, {"alignment, colour or other style of table cell"})

    def test_entities_outside_code(self):
        self.assertEqual(readable_entities("&oacute;&nbsp;&lt;<![CDATA[&oacute;]]>"), "ó&nbsp;&lt;<![CDATA[&oacute;]]>")
        with self.assertRaisesRegex(ToolError, "mismatched tag, near '<p>a</b>"):
            parse("<p>a</b></p>")

    def test_displayed_html_need_not_be_well_formed(self):
        html = '<p>a<br>b &amp; c</p><script>x()</script><ul><li><a href="/display/DOCS/A">A</a><li>B</ul>'
        text = Renderer("https://wiki.example.com").render(parse_html(html))
        self.assertIn("a\\\nb & c", text)
        self.assertIn("[A](https://wiki.example.com/display/DOCS/A)", text)
        self.assertNotIn("x()", text)


class ReadTest(ConfluenceCase):
    def test_get_page(self):
        self.wiki.page(
            "12", "Plan", f'<h1>Why</h1>{TOC}<p><ac:link><ri:user ri:userkey="k1"/></ac:link></p>', 3,
            ancestors=[{"title": "Home"}, {"title": "Work"}], metadata={"labels": {"results": [{"name": "api"}]}},
        )  # fmt: skip
        self.wiki.on("GET", f"{API}/user", ANN)
        text = self.ok("get_page", page="12")
        for part in (
            "## Plan", f"{self.base}/display/DOCS/x12", "| Space | Documents (DOCS) |", "| Path | Home > Work |",
            "| Version | 3, 2026-01-02, Ann Smith (ann) |", "| Labels | api |", "# Why", "@Ann Smith",
            "Not fully shown in Markdown: macro toc, mention of a person.",
        ):  # fmt: skip
            self.assertIn(part, text)
        self.assertIn(TOC, self.ok("get_page", page="12", format="storage"))

    def test_macros_with_text_from_other_places(self):
        page = self.wiki.page("12", "Plan", '<ac:structured-macro ac:name="children"/>')
        page["body"]["view"] = {"value": "<ul><li>Child</li></ul>"}
        self.assertIn("format=rendered", self.ok("get_page", page="12"))
        self.assertIn("- Child", self.ok("get_page", page="12", format="rendered"))

    def test_links(self):
        self.wiki.page("66051", "A + b/c", "<p>text</p>")
        for path in (
            "/pages/viewpage.action?pageId=66051",
            "/display/DOCS/A+%2B+b%2Fc?focusedCommentId=1#x",
            "/spaces/DOCS/pages/66051/A+b",
            "/x/AwIB",
        ):
            with self.subTest(path):
                self.assertIn("text", self.ok("get_page", page=self.base + path))
        before = len(self.wiki.log)
        for other in ("https://other.example.com/x/AwIB", self.wiki.url + "/pages/viewpage.action?pageId=1", "../1"):
            self.assertIn("starts with", self.fails("get_page", page=other))
        self.assertIn("does not name a page", self.fails("get_page", page=f"{self.base}/display/DOCS"))
        self.assertEqual(len(self.wiki.log), before)

    def test_by_title(self):
        self.wiki.page("12", "Plan", "<p>text</p>")
        self.assertIn("text", self.ok("get_page_by_title", space="DOCS", title="Plan"))
        self.assertIn('title ~ "part', self.fails("get_page_by_title", space="DOCS", title="Pla"))

    def test_only_pages(self):
        self.wiki.page("12", "file.txt", "", type="attachment")
        self.assertIn("not a page but: attachment", self.fails("get_page", page="12"))

    def test_search_pages(self):
        item = {"id": "1", "type": "page", "title": "a | b", "space": {"key": "DOCS"}, "_links": {"webui": "/x"}}
        path = f"{API}/content/search"
        for following, name, token in (
            ("/rest/api/content/search?cql=x&limit=1&start=1", "start", "1"),
            ("/rest/api/content/search?cql=x&cursor=_t%3D1&start=1", "cursor", "_t=1"),
        ):
            self.wiki.on("GET", path, {"results": [item], "_links": {"next": following}})
            text = self.ok("search", cql="type = page", max_results=1)
            self.assertIn("a \\| b", text)
            self.assertIn(f'next="{token}"', text)
            self.wiki.on("GET", path, {"results": [item], "totalSize": 2})
            text = self.ok("search", cql="type = page", next=token)
            self.assertIn("1 results of 2.", text)
            self.assertNotIn("There are more", text)
            self.assertEqual(self.wiki.log[-1][2][name], [token])


class CreateTest(ConfluenceCase):
    def setUp(self):
        super().setUp()
        self.wiki.page("5", "Parent", "<p>x</p>")
        self.new = {"space": "DOCS", "title": "New", "body": "# Why\n\n- a", "parent_id": "5"}

    def test_preview_and_create(self):
        preview = self.ok("preview_create_page", **self.new)
        self.assertIn("| Parent | Parent |", preview)
        self.assertIn("# Why\n\n- a", preview)
        self.assertEqual(self.wiki.writes(), [])
        text = self.ok("create_page", **self.after_preview(preview, self.new))
        self.assertIn("Created 'New' in DOCS (id 77)", text)
        self.assertIn("Confirmed: version 1", text)
        [(_, _, body)] = self.wiki.writes()
        self.assertEqual(body["ancestors"], [{"id": "5"}])
        self.assertEqual(body["body"]["storage"]["value"], "<h1>Why</h1><ul><li>a</li></ul>")

    def test_only_what_was_previewed_is_written(self):
        arguments = self.after_preview(self.ok("preview_create_page", **self.new), self.new)
        for change in ({"body": "other"}, {"title": "Other"}, {"preview_code": "x"}):
            self.assertIn("not the change that was previewed", self.fails("create_page", **{**arguments, **change}))
        self.assertIn("missing preview_code", self.fails("create_page", **self.new))
        self.assertEqual(self.wiki.writes(), [])

    def test_refused_before_the_preview(self):
        taken = self.fails("preview_create_page", **{**self.new, "title": "Parent"})
        self.assertIn("already has a page titled 'Parent' (id 5)", taken)
        self.wiki.page("6", "Elsewhere", "", space="OTHER")
        elsewhere = self.fails("preview_create_page", **{**self.new, "parent_id": "6"})
        self.assertIn("not a page of the space DOCS", elsewhere)
        broken = {**self.new, "body": "<p>a", "format": "storage"}
        self.assertIn("not well-formed", self.fails("preview_create_page", **broken))

    def test_the_reason_of_a_refusal(self):
        reason = {"data": {"errors": [{"message": {"key": "x", "translation": "No permission here."}}]}}
        self.wiki.on("POST", f"{API}/content", (403, reason))
        arguments = self.after_preview(self.ok("preview_create_page", **self.new), self.new)
        self.assertIn("No permission here.", self.fails("create_page", **arguments))


class UpdateTest(ConfluenceCase):
    def setUp(self):
        super().setUp()
        self.before = f"<h1>Why</h1>{TOC}<p>Old &oacute; text</p>"
        self.page = self.wiki.page("12", "Plan", self.before, 3)

    def text(self):
        return self.page["body"]["storage"]["value"]

    def test_edits_keep_everything_else(self):
        call = {"id": "12", "edits": [{"old_text": "Old ó", "new_text": "New &oacute;"}], "message": "Fix"}
        preview = self.ok("preview_update_page", **call)
        self.assertIn("| Version | 3 -> 4 |", preview)
        self.assertIn("-<p>Old ó text</p>\n+<p>New ó text</p>", preview)
        self.assertNotIn("WARNING", preview)
        self.assertEqual(self.wiki.writes(), [])
        text = self.ok("update_page", **self.after_preview(preview, call))
        self.assertIn("Confirmed: version 4", text)
        self.assertEqual(self.text(), f"<h1>Why</h1>{TOC}<p>New ó text</p>")
        self.assertEqual(self.wiki.writes()[0][2]["version"], {"number": 4, "message": "Fix"})

    def test_edits_that_do_not_fit(self):
        for old, new, reason in (
            ("nope", "x", "is not on the page"),
            ("<", "x", "times"),
            ("<p>", "", "not well-formed"),
        ):
            text = self.fails("preview_update_page", id="12", edits=[{"old_text": old, "new_text": new}])
            self.assertIn(reason, text)

    def test_a_body_that_would_remove_a_macro(self):
        call = {"id": "12", "body": "# Why\n\nNew"}
        text = self.fails("preview_update_page", **call)
        self.assertIn("would remove from the page: macro toc", text)
        self.assertIn("pass edits", text)
        call["accept_loss"] = True
        preview = self.ok("preview_update_page", **call)
        self.assertIn("WARNING: this removes from the page: macro toc", preview)
        arguments = self.after_preview(preview, call)
        self.assertIn("would remove", self.fails("update_page", **{**arguments, "accept_loss": False}))
        self.assertEqual(self.wiki.writes(), [])
        self.ok("update_page", **arguments)
        self.assertEqual(self.text(), "<h1>Why</h1><p>New</p>")

    def test_a_storage_body_that_keeps_the_macro(self):
        preview = self.ok("preview_update_page", id="12", body=f"{TOC}<p>New</p>", format="storage")
        self.assertNotIn("WARNING", preview)

    def test_removed_formatting_is_a_warning(self):
        self.page["body"]["storage"]["value"] = '<p style="text-align: center;">a</p>'
        self.assertIn("removes formatting", self.ok("preview_update_page", id="12", body="b"))
        self.assertIn("No change", self.ok("preview_update_page", id="12", body="a"))

    def test_a_change_after_the_preview_is_not_overwritten(self):
        call = {"id": "12", "title": "Plan B"}
        arguments = self.after_preview(self.ok("preview_update_page", **call), call)
        self.page["version"]["number"] = 4
        self.assertIn("at version 4 and the preview saw 3", self.fails("update_page", **arguments))
        # Passing the new number without a new preview does not help.
        self.assertIn("not the change", self.fails("update_page", **{**arguments, "expected_version": 4}))
        self.assertEqual(self.wiki.writes(), [])

    def test_rename_keeps_the_text_and_the_type(self):
        self.page["type"] = "blogpost"
        call = {"id": "12", "title": "Plan B"}
        preview = self.ok("preview_update_page", **call)
        self.assertIn("| Title | Plan -> Plan B |", preview)
        self.ok("update_page", **self.after_preview(preview, call))
        self.assertEqual((self.page["title"], self.text()), ("Plan B", readable_entities(self.before)))
        self.assertEqual(self.wiki.writes()[0][2]["type"], "blogpost")

    def test_a_failed_check_is_not_a_failed_write(self):
        call = {"id": "12", "title": "Plan B"}
        arguments = self.after_preview(self.ok("preview_update_page", **call), call)

        def put(*_):
            self.wiki.on("GET", f"{API}/content/12", (500, ""))
            return {"id": "12"}

        self.wiki.on("PUT", f"{API}/content/12", put)
        text = self.ok("update_page", **arguments)
        self.assertIn("Confluence accepted it", text)
        self.assertIn("Do not call update_page again", text)

    def test_a_text_confluence_changed_is_not_confirmed(self):
        call = {"id": "12", "edits": [{"old_text": "Old", "new_text": "New"}]}
        arguments = self.after_preview(self.ok("preview_update_page", **call), call)
        self.wiki.on("PUT", f"{API}/content/12", lambda *_: self.page["version"].update(number=4) or self.page)
        self.assertIn("NOT confirmed: the saved text differs", self.ok("update_page", **arguments))

    def test_nothing_to_change(self):
        self.assertIn("Pass edits, body or title", self.fails("preview_update_page", id="12"))
        self.assertIn("not both", self.fails("preview_update_page", id="12", body="a", edits=[]))
        self.assertIn("No change", self.ok("preview_update_page", id="12", title="Plan"))


class CommentTest(ConfluenceCase):
    def test_add_comment(self):
        self.wiki.page("12", "Plan", "<p>x</p>")
        self.assertIn("comment 900", self.ok("add_comment", id="12", body="**ok**"))
        [(_, _, body)] = self.wiki.writes()
        self.assertEqual(body["container"], {"id": "12", "type": "page"})
        self.assertEqual(body["body"]["storage"]["value"], "<p><strong>ok</strong></p>")


if __name__ == "__main__":
    unittest.main()
