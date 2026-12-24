import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

SERVER = Path(__file__).resolve().parent.parent / "plugins/jira/server"
sys.path.insert(0, str(SERVER))

import main  # noqa: E402
from atlassian import config, rest  # noqa: E402
from atlassian.errors import ToolError  # noqa: E402
from atlassian.mcp import validate  # noqa: E402
from jira import sprints  # noqa: E402
from jira.text import to_markdown  # noqa: E402

API = "/rest/api/2"
AGILE = "/rest/agile/1.0"
ANN = {"name": "ann", "displayName": "Ann Smith", "emailAddress": "ann@example.com"}
BOB = {"name": "bob", "displayName": "Bob Jones"}
LEGACY_SPRINT = (
    "com.atlassian.greenhopper.service.sprint.Sprint@1f[id=7,rapidViewId=1,state=ACTIVE,"
    "name=Sprint 7, part [b],startDate=2026-01-05T09:00:00.000Z,sequence=7]"
)


def meta(name, kind, required=False, custom=None, items=None, allowed=None, default=False, **extra):
    schema = {"type": kind, **({"custom": custom} if custom else {}), **({"items": items} if items else {})}
    return {
        "name": name,
        "required": required,
        "schema": {**schema, **extra},
        "hasDefaultValue": default,
        "operations": ["set"],
        **({"allowedValues": allowed} if allowed else {}),
    }


SCREEN = {
    "project": meta("Project", "project", True),
    "issuetype": meta("Issue Type", "issuetype", True),
    "summary": meta("Summary", "string", True),
    "description": meta("Description", "string"),
    "priority": meta("Priority", "priority", True, default=True, allowed=[{"id": "1", "name": "High"}]),
    "labels": meta("Labels", "array", items="string", system="labels"),
    "components": meta(
        "Components", "array", items="component", allowed=[{"id": "31", "name": "API"}, {"id": "32", "name": "Web"}]
    ),
    "assignee": meta("Assignee", "user"),
    "duedate": meta("Due Date", "date"),
    "parent": meta("Parent", "issuelink"),
    "customfield_1": meta(
        "Kind of work",
        "option",
        True,
        allowed=[{"id": "11", "value": "Feature"}, {"id": "12", "value": "Fix"}, {"id": "13", "value": "Old", "disabled": True}],
    ),
    "customfield_2": meta("Points", "number"),
    "customfield_7": meta("Sprint", "array", items="string", custom="com.pyxis.greenhopper.jira:gh-sprint"),
    "customfield_8": meta("Odd", "something-else"),
}


class FakeJira:
    """Answers registered requests and records all of them. Anything else is a 404."""

    def __init__(self):
        self.routes, self.log = {}, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                url = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(body) if body else None
                fake.log.append((self.command, url.path, parse_qs(url.query), body, dict(self.headers)))
                answer = fake.routes.get((self.command, url.path), (404, {"errorMessages": ["not registered"]}))
                if callable(answer):
                    answer = answer(parse_qs(url.query), body)
                status, content, *headers = answer if isinstance(answer, tuple) else (200, answer)
                data = content.encode() if isinstance(content, str) else json.dumps(content).encode()
                if status == 204:
                    data = b""
                self.send_response(status)
                for name, value in headers[0].items() if headers else ():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = handle_any

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def on(self, method, path, answer):
        self.routes[method, path] = answer

    def writes(self):
        return [(method, path, body) for method, path, _, body, _ in self.log if method != "GET"]

    def issue(self, key, state):
        """Serve the live content of `state` as the fields of an issue."""

        def answer(query, _):
            names = query.get("fields", ["*all"])[0].split(",")
            return {"key": key, "fields": {k: v for k, v in state.items() if k in names or "*all" in names}}

        self.on("GET", f"{API}/issue/{key}", answer)


class JiraCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name)
        self.jira = FakeJira()
        self.addCleanup(self.jira.close)
        clean = {k: v for k, v in os.environ.items() if not re.match("(?i)JIRA_|CURL_CA|.*_proxy$", k)}
        clean.update(CLAUDE_CONFIG_DIR=temp.name, JIRA_BASE_URL=self.jira.url, JIRA_PAT="secret-token")
        patch = mock.patch.dict(os.environ, clean, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        sprints._sprint_fields.clear()
        self.server = main.create_server()
        self.jira.on("GET", f"{API}/myself", ANN)

    def ok(self, tool, **arguments):
        text, failed = self.server.call(tool, arguments)
        self.assertFalse(failed, text)
        return text

    def fails(self, tool, **arguments):
        text, failed = self.server.call(tool, arguments)
        self.assertTrue(failed, text)
        self.assertNotIn("Internal error", text)
        return text

    def arguments(self, preview, tool):
        found = re.search(rf"### Arguments for {tool}\n```json\n(.*?)\n```", preview, re.S)
        self.assertTrue(found, preview)
        return json.loads(found[1])


class ProtocolTest(JiraCase):
    def test_every_write_asks_the_user(self):
        tools = self.server.answer({"id": 1, "method": "tools/list"})["result"]["tools"]
        flagged = {t["name"] for t in tools if t.get("_meta") == {"anthropic/requiresUserInteraction": True}}
        self.assertEqual(
            flagged,
            {"add_comment", "edit_comment", "transition_issue", "create_issue", "edit_issue", "assign_issue",
             "move_to_sprint", "add_worklog"},
        )  # fmt: skip
        for tool in tools:
            self.assertEqual(tool["annotations"]["readOnlyHint"], tool["name"] not in flagged)

    def test_unknown_method_and_tool_are_protocol_errors(self):
        self.assertEqual(self.server.answer({"id": 1, "method": "server/discover"})["error"]["code"], -32601)
        unknown = {"id": 1, "method": "tools/call", "params": {"name": "nope"}}
        self.assertEqual(self.server.answer(unknown)["error"]["code"], -32602)
        self.assertIsNone(self.server.answer({"method": "notifications/initialized"}))

    def test_a_bug_does_not_show_its_message(self):
        with mock.patch.object(self.server, "connect", side_effect=ValueError("secret-token")):
            with redirect_stderr(io.StringIO()) as log:
                text, failed = self.server.call("whoami", {})
        self.assertTrue(failed)
        self.assertNotIn("secret-token", text + log.getvalue())

    def test_arguments_are_checked_before_any_request(self):
        self.assertIn("key has the wrong form", self.fails("get_issue", key="../../2/myself"))
        self.assertIn("key has the wrong form", self.fails("get_issue", key="proj-1"))
        self.assertIn("project has the wrong form", self.fails("list_sprints", project="PROJ/../x"))
        self.assertIn("out of range", self.fails("preview_move_to_sprint", key="PROJ-1", sprint_id=0))
        self.assertIn("must be of type integer", self.fails("preview_move_to_sprint", key="PROJ-1", sprint_id=True))
        self.assertIn("missing key", self.fails("get_issue"))
        self.assertIn("unknown colour", self.fails("get_issue", key="PROJ-1", colour="red"))
        self.assertIn("must not be empty", self.fails("add_comment", key="PROJ-1", body="  "))
        self.assertEqual(self.jira.log, [])

    def test_validate_normalises(self):
        self.assertEqual(validate({"type": "integer"}, " 12 "), 12)
        self.assertEqual(validate({"type": "string", "pattern": "^[A-Z]+$"}, " AB\n"), "AB")


class ConfigTest(JiraCase):
    def write_env(self, text):
        (self.config / "jira.env").write_text(text, encoding="utf-8")

    def clear(self):
        for name in ("JIRA_BASE_URL", "JIRA_PAT"):
            os.environ.pop(name, None)

    def test_env_file(self):
        self.write_env(
            "# comment\nexport JIRA_BASE_URL=\"https://jira.example.com/\"  # note\nJIRA_PAT=ab#cd # note\nJIRA_USER=''\n"
        )
        self.clear()
        found = config.load("jira")
        self.assertEqual((found.base_url, found.token), ("https://jira.example.com", "ab#cd"))
        self.assertNotIn("ab#cd", repr(found))

    def test_plugin_options_and_empty_options(self):
        self.clear()
        os.environ.update(JIRA_OPTION_BASE_URL="", JIRA_OPTION_PAT="")
        self.assertIn("not configured", self.fails("whoami"))
        os.environ.update(JIRA_OPTION_BASE_URL="https://a.example.com", JIRA_OPTION_PAT="t")
        self.assertEqual(config.load("jira").source, "the plugin options")

    def test_sources_are_not_mixed(self):
        self.write_env("JIRA_BASE_URL=https://file.example.com\nJIRA_PAT=file-token\n")
        del os.environ["JIRA_BASE_URL"]
        found = config.load("jira")
        self.assertEqual((found.base_url, found.token), ("https://file.example.com", "file-token"))
        (self.config / "jira.env").write_text("JIRA_BASE_URL=https://file.example.com\n", encoding="utf-8")
        text = self.fails("whoami")
        self.assertIn("the session environment has no address", text)
        self.assertNotIn("secret-token", text)

    def test_refused_addresses(self):
        for url, reason in {
            "http://jira.example.com": "unencrypted",
            "https://team.atlassian.net": "Cloud",
            "https://user:pass@jira.example.com": "must not contain a user",
            "jira.example.com": "must look like",
            "https://jira.example.com:port": "must look like",
        }.items():
            os.environ["JIRA_BASE_URL"] = url
            with self.assertRaisesRegex(ToolError, reason):
                config.load("jira")
        os.environ.update(JIRA_BASE_URL="http://jira.example.com", JIRA_ALLOW_HTTP="1")
        self.assertEqual(config.load("jira").base_url, "http://jira.example.com")

    def test_basic_login(self):
        del os.environ["JIRA_PAT"]
        os.environ.update(JIRA_USER="ann", JIRA_PASS="pw")
        self.assertIn("Ann Smith (ann)", self.ok("whoami"))
        self.assertEqual(self.jira.log[0][4]["Authorization"], "Basic YW5uOnB3")


class RestTest(JiraCase):
    def client(self):
        self.waits = []
        return rest.Client(config.load("jira"), sleep=self.waits.append)

    def test_a_segment_cannot_leave_its_place(self):
        self.assertEqual(rest.path_of("a", "b/../c?d"), "a/b%2F..%2Fc%3Fd")
        with self.assertRaises(ToolError):
            rest.path_of("a", "..")

    def test_redirect_is_not_followed(self):
        other = FakeJira()
        self.addCleanup(other.close)
        self.jira.on("GET", f"{API}/myself", (302, "", {"Location": f"{other.url}/login?token=x"}))
        text = self.fails("whoami")
        self.assertIn(other.url, text)
        self.assertNotIn("token=x", text)
        self.assertEqual(other.log, [])

    def test_reads_are_repeated_and_writes_are_not(self):
        answers = [(503, ""), (429, "", {"Retry-After": "99"}), ANN]
        self.jira.on("GET", "/x", lambda *_: answers.pop(0))
        client = self.client()
        self.assertEqual(client.get("x"), ANN)
        self.assertEqual(self.waits, [1, rest.MAX_WAIT])
        self.jira.on("POST", "/x", (503, ""))
        with self.assertRaisesRegex(ToolError, "may have been saved"):
            client.post("x", body={})
        self.assertEqual(len(self.jira.writes()), 1)

    def test_errors(self):
        self.jira.on("GET", "/html", "<html>Log in</html>")
        with self.assertRaisesRegex(ToolError, "login page"):
            self.client().get("html")
        self.jira.on("GET", "/bad", (400, {"errorMessages": ["No."], "errors": {"summary": "Too long"}}))
        with self.assertRaisesRegex(ToolError, r"HTTP 400.*No\. summary: Too long"):
            self.client().get("bad")

    def test_unreachable_server(self):
        self.jira.close()
        with self.assertRaises(ToolError) as caught:
            self.client().post("x", body={})
        self.assertIn("Check the VPN", str(caught.exception))
        self.assertNotIn("may have been saved", str(caught.exception))

    def test_missing_ca_bundle_is_an_error(self):
        os.environ["JIRA_CA_BUNDLE"] = "/no/such.pem"
        self.assertIn("CA bundle", self.fails("whoami"))


class MarkdownTest(unittest.TestCase):
    def test_code_is_left_alone(self):
        wiki = "{code:title=a.sh|bash}\n# not a list\n*x* [a|b]\n{code}\nand {{*y*}}"
        self.assertEqual(to_markdown(wiki), "```bash\n# not a list\n*x* [a|b]\n```\n\nand `*y*`")

    def test_common_markup(self):
        for wiki, markdown in {
            "h2. Title": "## Title",
            "# one\n## two\n* three": "1. one\n    1. two\n- three",
            "a *bold* 2*3*4": "a **bold** 2*3*4",
            "[Docs|https://example.com/a]": "[Docs](https://example.com/a)",
            "[https://example.com]": "<https://example.com>",
            "[~ann] !shot.png|width=300!": "@ann [image: shot.png]",
            "{quote}a\nb{quote}": "> a\n> b",
            "||A||B||\n|1|2|": "| A | B |\n| --- | --- |\n| 1 | 2 |",
            "----": "----",
            None: "",
        }.items():
            self.assertEqual(to_markdown(wiki), markdown)


class ReadTest(JiraCase):
    def test_get_issue(self):
        comments = [
            {"id": str(i), "author": ANN, "created": f"2026-01-0{i}T10:00:00.000+0000", "body": f"text {i}"}
            for i in range(1, 8)
        ]
        data = {
            "key": "PROJ-1",
            "names": {"customfield_7": "Sprint", "customfield_9": "Secret notes", "customfield_2": "Story Points"},
            "schema": {"customfield_7": {"custom": "com.pyxis.greenhopper.jira:gh-sprint"}},
            "fields": {
                "summary": "Fix it",
                "status": {"name": "Open"},
                "assignee": BOB,
                "description": "h1. Why",
                "customfield_7": [LEGACY_SPRINT],
                "customfield_9": "hidden",
                "customfield_2": 3.0,
                "attachment": [{"filename": "log.txt", "size": 2048, "created": "2026-01-02T00:00:00"}],
                "issuelinks": [
                    {
                        "type": {"outward": "blocks", "inward": "is blocked by"},
                        "inwardIssue": {"key": "PROJ-2", "fields": {"summary": "Other", "status": {"name": "Done"}}},
                    }
                ],
                "comment": {"comments": comments},
            },
        }
        self.jira.on("GET", f"{API}/issue/PROJ-1", data)
        text = self.ok("get_issue", key="PROJ-1")
        for part in (
            "## PROJ-1: Fix it",
            "| Assignee | Bob Jones (bob) |",
            "| Sprint | Sprint 7, part [b] (active) |",
            "| Story Points | 3.0 |",
            "- is blocked by **PROJ-2**: Other (Done)",
            "# Why",
            "| log.txt | 2 KB | 2026-01-02 |",
            "**Ann Smith (ann)**, 2026-01-07 10:00, id 7:",
        ):
            self.assertIn(part, text)
        self.assertNotIn("hidden", text)
        self.assertNotIn("text 2", text)
        self.assertIn("text 1", self.ok("get_issue", key="PROJ-1", comments="all"))

    def test_search_names_the_next_page(self):
        issues = [{"key": f"PROJ-{i}", "fields": {"summary": "a | b"}} for i in (3, 4)]
        self.jira.on("GET", f"{API}/search", {"issues": issues, "total": 9})
        text = self.ok("search", jql="project = PROJ", start_at=2, max_results=2)
        self.assertIn("Issues 3 to 4 of 9", text)
        self.assertIn("pass start_at=4", text)
        self.assertIn("a \\| b", text)


class CommentAndStatusTest(JiraCase):
    def test_edit_comment(self):
        comment = {"id": "5", "author": ANN, "body": "old"}
        path = f"{API}/issue/PROJ-1/comment/5"
        self.jira.on("GET", path, lambda *_: comment)
        self.jira.on("PUT", path, lambda _, body: comment.update(body) or comment)
        self.assertIn("No change", self.ok("edit_comment", key="PROJ-1", comment_id="5", body="old\n"))
        self.assertEqual(self.jira.writes(), [])
        self.assertIn("old -> new (confirmed)", self.ok("edit_comment", key="PROJ-1", comment_id=5, body="new"))
        comment["author"] = BOB
        self.assertIn("written by Bob Jones", self.fails("edit_comment", key="PROJ-1", comment_id=5, body="x"))
        self.assertEqual(len(self.jira.writes()), 1)

    def transitions(self, **fields):
        done = {"id": "3", "name": "Done"}
        self.state = {"summary": "S", "status": {"id": "1", "name": "Open"}}
        self.jira.issue("PROJ-1", self.state)
        path = f"{API}/issue/PROJ-1/transitions"
        self.jira.on("GET", path, {"transitions": [{"id": "31", "name": "Finish", "to": done, "fields": fields}]})
        self.jira.on("POST", path, lambda *_: self.state.update(status=done) or (204, ""))

    def test_transition(self):
        self.transitions()
        self.assertIn("Available: 31 (Finish)", self.fails("transition_issue", key="PROJ-1", transition_id="9"))
        self.assertEqual(self.jira.writes(), [])
        text = self.ok("transition_issue", key="PROJ-1", transition_id="31", comment="ok")
        self.assertIn("Status: Open -> Done (confirmed)", text)
        body = {"transition": {"id": "31"}, "update": {"comment": [{"add": {"body": "ok"}}]}}
        self.assertEqual(self.jira.writes()[0][2], body)

    def test_transition_with_a_required_field_is_not_sent(self):
        self.transitions(resolution=meta("Resolution", "resolution", True))
        self.assertIn("| Resolution |", self.ok("list_transitions", key="PROJ-1"))
        self.assertIn("needs Resolution", self.fails("transition_issue", key="PROJ-1", transition_id="31"))
        self.assertEqual(self.jira.writes(), [])

    def test_a_failed_check_is_not_a_failed_write(self):
        self.transitions()

        def post(*_):
            self.jira.on("GET", f"{API}/issue/PROJ-1", (500, ""))
            return 204, ""

        self.jira.on("POST", f"{API}/issue/PROJ-1/transitions", post)
        text = self.ok("transition_issue", key="PROJ-1", transition_id="31")
        self.assertIn("Jira accepted the change", text)
        self.assertIn("Do not call transition_issue again", text)


class CreateTest(JiraCase):
    def setUp(self):
        super().setUp()
        base = f"{API}/issue/createmeta/PROJ/issuetypes"
        self.jira.on("GET", base, {"values": [{"id": "3", "name": "Task"}], "isLast": True})
        fields = [{"fieldId": field_id, **field} for field_id, field in SCREEN.items()]
        half = len(fields) // 2

        def page(query, _):
            start = int(query["startAt"][0])
            return {"values": fields[start : start + half], "total": len(fields)}

        self.jira.on("GET", f"{base}/3", page)
        self.jira.on("POST", f"{API}/issue", (201, {"id": "1", "key": "PROJ-9"}))

    def preview(self, _links=None, **fields):
        links = {"links": _links} if _links else {}
        return self.ok("preview_create_issue", project="PROJ", issue_type="task", fields=fields, **links)

    def test_fields(self):
        text = self.ok("get_create_fields", project="PROJ", issue_type="3")
        self.assertIn("| Kind of work (customfield_1) | yes | option | Feature (11), Fix (12) | - |", text)
        self.assertIn("| Priority (priority) | Jira has a default |", text)
        self.assertIn("use move_to_sprint", text)
        self.assertNotIn("Issue Type", text)

    def test_missing_required_field(self):
        text = self.fails("preview_create_issue", project="PROJ", issue_type="Task", fields={"summary": "S"})
        self.assertIn("Kind of work (customfield_1): Feature (11), Fix (12)", text)
        self.assertNotIn("Priority", text)

    def test_preview_and_create_send_the_same(self):
        (self.config / "jira-defaults.json").write_text(
            '{"PROJ": {"Kind of work": "Fix", "Labels": ["api"], "Gone": 1}, "OTHER": {"Points": 5}}'
        )
        preview = self.preview(
            Summary="S", components=["web", "31"], Points="2", labels=["x"], parent="PROJ-1", assignee="bob"
        )
        self.assertIn("| Kind of work (customfield_1) | Fix | saved default |", preview)
        self.assertIn("| Labels (labels) | x | given |", preview)
        self.assertIn("cannot take: Gone", preview)
        self.assertEqual(self.jira.writes(), [])

        text = self.ok("create_issue", **self.arguments(preview, "create_issue"))
        self.assertIn("Created PROJ-9", text)
        [(_, _, body)] = self.jira.writes()
        self.assertEqual(
            body["fields"],
            {
                "project": {"key": "PROJ"},
                "issuetype": {"id": "3"},
                "summary": "S",
                "labels": ["x"],
                "components": [{"id": "32"}, {"id": "31"}],
                "assignee": {"name": "bob"},
                "parent": {"key": "PROJ-1"},
                "customfield_1": {"id": "12"},
                "customfield_2": 2,
            },
        )

    def test_values_that_are_refused(self):
        for fields, reason in (
            ({"Kind of work": "Old"}, "not an allowed value. Allowed: Feature"),
            ({"Nope": 1}, "no field 'Nope'"),
            ({"labels": ["a b"]}, "cannot contain spaces"),
            ({"duedate": "2026-02-30"}, "YYYY-MM-DD"),
            ({"Points": True}, "takes a number"),
            ({"Odd": "x"}, "not supported"),
            ({"Sprint": "7"}, "move_to_sprint"),
            ({"summary": None}, "needs a value"),
            ({"summary": "a", "Summary": "b"}, "given twice"),
            ({"project": "X"}, "no field"),
        ):
            text = self.fails("create_issue", project="PROJ", issue_type="3", fields=fields)
            self.assertIn(reason, text)
        self.assertEqual(self.jira.writes(), [])

    def test_broken_defaults_file(self):
        (self.config / "jira-defaults.json").write_text("{")
        text = self.fails("preview_create_issue", project="PROJ", issue_type="3", fields={"summary": "S"})
        self.assertIn("jira-defaults.json is not valid JSON", text)

    def link_types(self, *extra):
        types = [{"name": "Blocks", "outward": "blocks", "inward": "is blocked by"}, *extra]
        self.jira.on("GET", f"{API}/issueLinkType", {"issueLinkTypes": types})
        self.jira.issue("PROJ-1", {"summary": "Old one"})

    def test_links(self):
        self.link_types()
        self.jira.on("POST", f"{API}/issueLink", (201, ""))
        links = [{"phrase": "Is blocked by", "key": "PROJ-1"}, {"phrase": "blocks", "key": "PROJ-1"}]
        preview = self.preview(_links=links, summary="S", customfield_1="11")
        self.assertIn("- the new issue Is blocked by PROJ-1: Old one", preview)
        self.ok("create_issue", **self.arguments(preview, "create_issue"))
        old, new = {"key": "PROJ-1"}, {"key": "PROJ-9"}
        blocks = {"name": "Blocks"}
        self.assertEqual(
            [body for _, path, body in self.jira.writes() if path.endswith("issueLink")],
            [
                {"type": blocks, "outwardIssue": new, "inwardIssue": old},
                {"type": blocks, "inwardIssue": new, "outwardIssue": old},
            ],
        )

    def test_a_refused_link_keeps_the_issue(self):
        self.link_types()
        self.jira.on("POST", f"{API}/issueLink", (400, {"errorMessages": ["Linking is off."]}))
        text = self.ok(
            "create_issue", project="PROJ", issue_type="3", fields={"summary": "S", "customfield_1": "11"},
            links=[{"phrase": "blocks", "key": "PROJ-1"}],
        )  # fmt: skip
        self.assertIn("Created PROJ-9", text)
        self.assertIn("NOT linked: PROJ-9 blocks PROJ-1", text)
        self.assertIn("do not create it again", text)

    def test_ambiguous_link_phrase(self):
        self.link_types({"name": "Gate", "outward": "blocks", "inward": "waits for"})
        call = {"project": "PROJ", "issue_type": "3", "fields": {"summary": "S", "customfield_1": "11"}}
        link = {"phrase": "blocks", "key": "PROJ-1"}
        self.assertIn("Blocks, Gate", self.fails("preview_create_issue", **call, links=[link]))
        self.ok("preview_create_issue", **call, links=[{**link, "type": "Gate"}])


class EditTest(JiraCase):
    def setUp(self):
        super().setUp()
        self.state = {
            "summary": "S",
            "updated": "t1",
            "description": "a\r\nb",
            "labels": ["x", "y"],
            "customfield_1": {"id": "11", "value": "Feature"},
            "customfield_2": 3.0,
            "parent": {"id": "900", "key": "PROJ-5"},
            "duedate": "2026-01-01",
        }
        self.jira.issue("PROJ-1", self.state)
        self.jira.on("GET", f"{API}/issue/PROJ-1/editmeta", {"fields": SCREEN})
        self.jira.on("PUT", f"{API}/issue/PROJ-1", self.put)

    def put(self, _, body):
        self.state.update(body["fields"], updated="t2")
        return 204, ""

    def test_same_values_are_no_change(self):
        fields = {"description": "a\nb", "labels": ["y", "x"], "Kind of work": "feature", "Points": 3, "parent": "PROJ-5"}
        self.assertIn("No change", self.ok("preview_edit_issue", key="PROJ-1", fields=fields))
        self.assertIn("No change", self.ok("edit_issue", key="PROJ-1", fields=fields, expected_updated="t1"))
        self.assertEqual(self.jira.writes(), [])

    def test_edit_and_clear(self):
        preview = self.ok(
            "preview_edit_issue", key="PROJ-1", fields={"summary": "S", "Points": 5, "Due Date": None, "Labels": []}
        )
        self.assertIn("| Points (customfield_2) | 3.0 | 5 |", preview)
        self.assertIn("| Due Date (duedate) | 2026-01-01 | (empty) |", preview)
        self.assertIn("left out: Summary (summary)", preview)
        text = self.ok("edit_issue", **self.arguments(preview, "edit_issue"))
        self.assertEqual(self.jira.writes()[0][2], {"fields": {"labels": [], "duedate": None, "customfield_2": 5}})
        self.assertEqual(text.count("(confirmed)"), 3)

    def test_a_change_after_the_preview_is_not_overwritten(self):
        preview = self.ok("preview_edit_issue", key="PROJ-1", fields={"description": "mine"})
        self.state.update(description="theirs", updated="t9")
        self.assertIn("changed after the preview", self.fails("edit_issue", **self.arguments(preview, "edit_issue")))
        self.assertEqual(self.jira.writes(), [])

    def test_a_value_jira_did_not_take(self):
        self.jira.on("PUT", f"{API}/issue/PROJ-1", (204, ""))
        text = self.ok("edit_issue", key="PROJ-1", fields={"Points": 5}, expected_updated="t1")
        self.assertIn("NOT confirmed. Jira shows 3.0, expected 5", text)

    def test_fields_of_other_tools(self):
        for name, tool in {"Assignee": "assign_issue", "status": "transition_issue", "Sprint": "move_to_sprint"}.items():
            self.assertIn(tool, self.fails("preview_edit_issue", key="PROJ-1", fields={name: "x"}))
        self.assertIn("cannot be cleared", self.fails("preview_edit_issue", key="PROJ-1", fields={"summary": None}))


class AssignTest(JiraCase):
    def test_find(self):
        self.jira.on("GET", f"{API}/user/assignable/search", [ANN, BOB])
        self.assertIn("Ask the user which one", self.ok("find_assignee", project="PROJ", query="n"))
        text = self.ok("find_assignee", project="PROJ", query="me")
        self.assertIn("| ann | Ann Smith |", text)
        self.assertNotIn("bob", text)

    def test_assign(self):
        state = {"summary": "S", "assignee": BOB}
        self.jira.issue("PROJ-1", state)
        self.jira.on("GET", f"{API}/user/assignable/search", [ANN])
        self.jira.on("PUT", f"{API}/issue/PROJ-1/assignee", lambda *_: state.update(assignee=ANN) or (204, ""))
        self.assertIn("No change", self.ok("preview_assign_issue", key="PROJ-1", login="BOB"))
        self.assertIn("not the login", self.ok("preview_assign_issue", key="PROJ-1", login="Ann Smith"))
        preview = self.ok("preview_assign_issue", key="PROJ-1", login="ann")
        text = self.ok("assign_issue", **self.arguments(preview, "assign_issue"))
        self.assertIn("Bob Jones (bob) -> Ann Smith (ann) (confirmed)", text)
        self.assertEqual(self.jira.writes(), [("PUT", f"{API}/issue/PROJ-1/assignee", {"name": "ann"})])


class SprintTest(JiraCase):
    def setUp(self):
        super().setUp()
        self.jira.on("GET", f"{API}/field", [{"id": "customfield_7", "schema": {"custom": sprints.SPRINT}}])
        self.state = {"summary": "S", "customfield_7": None}
        self.jira.issue("PROJ-1", self.state)
        self.active = {"id": 7, "state": "active", "name": "Sprint 7", "startDate": "2026-01-05T09:00:00.000Z"}
        self.future = {"id": 8, "state": "future", "name": "Sprint 8"}
        for sprint in (self.active, self.future, {"id": 6, "state": "closed", "name": "Sprint 6"}):
            self.jira.on("GET", f"{AGILE}/sprint/{sprint['id']}", sprint)

    def test_list(self):
        boards = [{"id": 1, "name": "One"}, {"id": 2, "name": "Two"}]
        self.jira.on("GET", f"{AGILE}/board", {"values": boards, "isLast": True})
        self.jira.on("GET", f"{AGILE}/board/2", {**boards[1], "type": "scrum"})
        self.jira.on("GET", f"{AGILE}/board/3", {"id": 3, "type": "kanban"})
        self.jira.on("GET", f"{AGILE}/board/2/sprint", {"values": [self.future, self.active], "isLast": True})
        self.assertIn("Ask the user which one", self.ok("list_sprints", project="PROJ"))
        text = self.ok("list_sprints", project="PROJ", board_id=2)
        self.assertLess(text.index("| 7 | Sprint 7 | active | 2026-01-05 |"), text.index("| 8 |"))
        self.assertIn("not a Scrum board", self.fails("list_sprints", project="PROJ", board_id=3))
        self.jira.on("GET", f"{AGILE}/board", {"values": [], "isLast": True})
        self.assertIn("sees no Scrum board", self.ok("list_sprints", project="PROJ"))

    def test_move(self):
        path = f"{AGILE}/sprint/7/issue"
        self.jira.on("POST", path, lambda *_: self.state.update(customfield_7=[LEGACY_SPRINT]) or (204, ""))
        preview = self.ok("preview_move_to_sprint", key="PROJ-1", sprint_id=7)
        self.assertIn("WARNING", preview)
        self.assertNotIn("WARNING", self.ok("preview_move_to_sprint", key="PROJ-1", sprint_id=8))
        text = self.ok("move_to_sprint", **self.arguments(preview, "move_to_sprint"))
        self.assertIn("(confirmed)", text)
        self.assertEqual(self.jira.writes(), [("POST", path, {"issues": ["PROJ-1"]})])
        self.assertIn("No change", self.ok("move_to_sprint", key="PROJ-1", sprint_id=7))
        self.assertEqual(len(self.jira.writes()), 1)

    def test_closed_sprint_and_missing_permission(self):
        self.assertIn("closed", self.fails("preview_move_to_sprint", key="PROJ-1", sprint_id=6))
        self.jira.on("POST", f"{AGILE}/sprint/8/issue", (403, ""))
        self.assertIn("Schedule Issues", self.fails("move_to_sprint", key="PROJ-1", sprint_id=8))


class WorklogTest(JiraCase):
    def setUp(self):
        super().setUp()
        self.start = (datetime.now() - timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
        self.day = f"{self.start:%Y-%m-%d}"
        started = self.start.astimezone().strftime("%Y-%m-%dT%H:%M:%S.000%z")
        self.path = f"{API}/issue/PROJ-1/worklog"
        entries = [
            {"id": "1", "author": ANN, "started": started, "timeSpentSeconds": 5400, "comment": "review"},
            {"id": "2", "author": BOB, "started": started, "timeSpentSeconds": 3600},
        ]
        self.jira.on("GET", self.path, {"worklogs": entries})
        self.jira.on("POST", self.path, (201, {"id": "3"}))

    def test_read_own_entries(self):
        self.jira.on("GET", f"{API}/search", {"issues": [{"key": "PROJ-1"}], "total": 2})
        text = self.ok("get_worklogs", **{"from": self.day})
        self.assertIn("1h 30m", text)
        self.assertIn("review", text)
        self.assertNotIn("1h 00m", text)
        self.assertIn("INCOMPLETE", text)

    def test_time_tracking_not_available(self):
        self.jira.on("GET", f"{API}/search", (400, {"errorMessages": ["No such field."]}))
        self.assertIn("Time tracking may be turned off", self.fails("get_worklogs", **{"from": self.day}))

    def test_add(self):
        call = {"key": "PROJ-1", "date": self.day, "start_time": "11:00"}
        self.assertIn("already logged", self.fails("add_worklog", **call, minutes=90))
        self.assertEqual(self.jira.writes(), [])
        self.assertIn("worklog 3", self.ok("add_worklog", **call, minutes=60, comment="x"))
        self.assertIn("worklog 3", self.ok("add_worklog", **call, minutes=90, allow_duplicate=True))
        body = self.jira.writes()[0][2]
        self.assertEqual((body["timeSpentSeconds"], body["comment"]), (3600, "x"))
        self.assertRegex(body["started"], rf"^{self.day}T11:00:00\.000[+-]\d{{4}}$")

    def test_future_and_unreal_days(self):
        call = {"key": "PROJ-1", "start_time": "09:00", "minutes": 60}
        self.assertIn("future", self.fails("add_worklog", date="2999-01-01", **call))
        self.assertIn("not a real date", self.fails("add_worklog", date="2026-02-30", **call))
        self.assertEqual(self.jira.writes(), [])


if __name__ == "__main__":
    unittest.main()
