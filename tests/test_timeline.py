"""What the timeline of the site reads from GitHub, and what makes it refuse the answers."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import FakeServer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import timeline  # noqa: E402

REPOSITORY = "robertgontarski/toolkit"
API_PATH = f"/repos/{REPOSITORY}"
WEB = f"https://github.com/{REPOSITORY}"
# In a log of a workflow such a line is a command. No text of an answer may reach the output.
MARKER = "::error::from-github"


def milestone(number, title, description=None, due_on=None, state="open"):
    return {"number": number, "title": title, "description": description, "state": state, "due_on": due_on}


def issue(number, title="An issue", milestone=1, state="open", state_reason=None, type=None, **more):
    return {
        "number": number,
        "title": title,
        "state": state,
        "state_reason": state_reason,
        "type": None if type is None else {"name": type},
        "milestone": None if milestone is None else {"number": milestone},
        **more,
    }


def release(version, published_at="2026-12-01T10:00:00Z", draft=False, prerelease=False):
    return {"tag_name": f"v{version}", "published_at": published_at, "draft": draft, "prerelease": prerelease}


def versions(found):
    return [entry["version"] for entry in found]


class GitHubCase(unittest.TestCase):
    def setUp(self):
        self.github = self.server()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.file = self.folder / "timeline.json"
        self.waits = []
        # No setting of this machine: neither its token nor its proxy.
        self.patch(mock.patch.dict(os.environ, {}, clear=True))
        self.patch(mock.patch.object(timeline, "API", self.github.url))
        self.patch(mock.patch.object(timeline, "pause", self.waits.append))
        self.serve()

    def patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def server(self):
        fake = FakeServer()
        self.addCleanup(fake.close)
        return fake

    def answer(self, name, answer):
        self.github.on("GET", f"{API_PATH}/{name}", answer)

    def serve(self, milestones=(), issues=(), releases=(release("0.10.0"),)):
        self.answer("milestones", list(milestones))
        self.answer("issues", list(issues))
        self.answer("releases", list(releases))

    def run_fetch(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = timeline.main(["fetch", str(self.file)])
        self.output = output.getvalue()
        self.assertNotIn(MARKER, self.output)
        return code

    def fetch(self):
        self.assertEqual(self.run_fetch(), 0, self.output)
        return json.loads(self.file.read_text(encoding="utf-8"))

    def refuse(self):
        """Fail once without a file and once with an older one, which stays as it was."""
        self.assertEqual(self.run_fetch(), 1, self.output)
        self.assertEqual(os.listdir(self.folder), [])
        self.file.write_text("older", encoding="utf-8")
        self.github.log.clear()
        self.waits.clear()
        self.assertEqual(self.run_fetch(), 1, self.output)
        self.assertEqual(os.listdir(self.folder), [self.file.name])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "older")
        self.file.unlink()

    def requests(self, name):
        return sum(1 for _, path, *_ in self.github.log if path == f"{API_PATH}/{name}")


class VersionsTest(GitHubCase):
    def test_versions_are_split_by_release_and_ordered_by_number(self):
        self.serve(
            milestones=[milestone(n, title) for n, title in enumerate(["0.100.0", "0.11.0", "0.12.0"], 1)],
            releases=[release("0.9.0"), release("0.10.0")],
        )
        data = self.fetch()
        self.assertIs(data["sample"], False)
        self.assertEqual(data["inWork"]["version"], "0.11.0")
        self.assertEqual(versions(data["planned"]), ["0.12.0", "0.100.0"])
        self.assertEqual(versions(data["released"]), ["0.10.0", "0.9.0"])

    def test_every_field_of_every_kind_of_version(self):
        self.serve(
            milestones=[
                milestone(3, "0.10.0", "Releases by milestone", "2026-12-20T08:00:00Z", "closed"),
                milestone(4, "0.11.0", "A timeline", "2027-01-31T23:59:59Z"),
                milestone(5, "0.12.0"),
            ],
            issues=[issue(52, "Close to release", 3, "closed", "completed", "Feature"), issue(68, "Timeline", 4)],
            releases=[release("0.10.0", "2026-12-21T12:30:00Z"), release("0.9.0", "2026-11-02T00:00:00Z")],
        )
        self.assertEqual(self.fetch(), {
            "sample": False,
            "inWork": {
                "version": "0.11.0", "description": "A timeline", "due": "2027-01-31", "released": None,
                "url": f"{WEB}/milestone/4", "changelog": None, "progress": {"closed": 0, "total": 1},
                "issues": [{"number": 68, "title": "Timeline", "type": None, "state": "open",
                            "url": f"{WEB}/issues/68"}],
            },
            "planned": [{
                "version": "0.12.0", "description": None, "due": None, "released": None,
                "url": f"{WEB}/milestone/5", "changelog": None, "progress": None, "issues": [],
            }],
            "released": [{
                "version": "0.10.0", "description": "Releases by milestone", "due": "2026-12-20",
                "released": "2026-12-21", "url": f"{WEB}/milestone/3",
                "changelog": f"{WEB}/releases/tag/v0.10.0", "progress": {"closed": 1, "total": 1},
                "issues": [{"number": 52, "title": "Close to release", "type": "Feature", "state": "closed",
                            "url": f"{WEB}/issues/52"}],
            }, {
                "version": "0.9.0", "description": None, "due": None, "released": "2026-11-02",
                "url": f"{WEB}/releases/tag/v0.9.0", "changelog": f"{WEB}/releases/tag/v0.9.0",
                "progress": None, "issues": [],
            }],
        })

    def test_nothing_is_planned(self):
        data = self.fetch()
        self.assertEqual((data["inWork"], data["planned"], versions(data["released"])), (None, [], ["0.10.0"]))

        self.serve(milestones=[milestone(1, "0.11.0")])
        data = self.fetch()
        self.assertEqual((data["inWork"]["version"], data["planned"]), ("0.11.0", []))

    def test_a_closed_milestone_without_a_release_stays_in_work(self):
        self.serve(milestones=[milestone(1, "0.11.0", state="closed"), milestone(2, "0.12.0")])
        data = self.fetch()
        self.assertEqual((data["inWork"]["version"], versions(data["planned"])), ("0.11.0", ["0.12.0"]))

    def test_only_versions_that_can_still_come_show(self):
        titles = ["Later", "v0.12.0", "0.12", "0.12.0-rc1", "0.012.0", "0.9.0", "0.11.0"]
        self.serve(milestones=[milestone(n, title) for n, title in enumerate(titles, 1)])
        data = self.fetch()
        self.assertEqual((data["inWork"]["version"], data["planned"]), ("0.11.0", []))
        self.assertEqual(versions(data["released"]), ["0.10.0"])

    def test_drafts_prereleases_and_other_tags_are_no_release(self):
        other = {**release("0.10.0"), "tag_name": "nightly"}
        self.serve(
            milestones=[milestone(1, "0.11.0"), milestone(2, "0.12.0")],
            releases=[release("0.11.0", None, draft=True), release("0.12.0", prerelease=True), other,
                      release("0.10.0")],
        )
        data = self.fetch()
        self.assertEqual(versions(data["released"]), ["0.10.0"])
        self.assertEqual((data["inWork"]["version"], versions(data["planned"])), ("0.11.0", ["0.12.0"]))


class IssuesTest(GitHubCase):
    def in_work(self, *issues):
        self.serve(milestones=[milestone(1, "0.11.0"), milestone(2, "Someday")], issues=issues)
        return self.fetch()["inWork"]

    def test_pull_requests_and_issues_without_a_version_are_left_out(self):
        found = self.in_work(
            issue(3),
            issue(2),
            issue(4, state="closed", state_reason="completed", pull_request={"url": "x"}),
            issue(5, milestone=None),
            issue(6, milestone=2),
        )
        self.assertEqual([entry["number"] for entry in found["issues"]], [2, 3])
        self.assertEqual(found["progress"], {"closed": 0, "total": 2})

    def test_not_planned_and_duplicate_do_not_count(self):
        found = self.in_work(
            issue(1),
            issue(2, state="closed", state_reason="completed"),
            issue(3, state="closed"),
            issue(4, state="closed", state_reason="not_planned"),
            issue(5, state="closed", state_reason="duplicate"),
            issue(6, state_reason="reopened"),
        )
        self.assertEqual([entry["state"] for entry in found["issues"]],
                         ["open", "closed", "closed", "not planned", "not planned", "open"])
        self.assertEqual(found["progress"], {"closed": 2, "total": 4})

    def test_no_counted_issue_means_no_progress(self):
        found = self.in_work(issue(1, state="closed", state_reason="not_planned"))
        self.assertEqual((len(found["issues"]), found["progress"]), (1, None))

    def test_the_type_is_optional(self):
        without = issue(3)
        del without["type"]
        found = self.in_work(issue(1, type="Bug"), issue(2), without)
        self.assertEqual([entry["type"] for entry in found["issues"]], ["Bug", None, None])


class TextTest(GitHubCase):
    def texts(self, title, description, type=None):
        self.serve(milestones=[milestone(1, "0.11.0", description)], issues=[issue(1, title, type=type)])
        found = self.fetch()["inWork"]
        return found["issues"][0]["title"], found["description"], found["issues"][0]["type"]

    def test_control_and_bidirectional_characters_go_and_white_space_is_joined(self):
        hostile = ("  A\u202a\u202b\u202c\u202d\u202e\x07B \t\r\n\u2028 "
                   "C\u2066\u2067\u2068\u2069\u200e\u200f\u061c\x00\x9bD\ud800  ")
        self.assertEqual(self.texts(hostile, hostile, hostile), ("AB CD", "AB CD", "AB CD"))

    def test_markup_and_other_languages_stay_as_they_are(self):
        text = "<script>alert(1)</script> **Zażółć** 👩\u200d💻"
        self.assertEqual(self.texts(text, text)[:2], (text, text))

    def test_a_description_with_nothing_to_read_is_none(self):
        self.assertIsNone(self.texts("x", " \r\n\u202e ")[1])

    def test_a_title_is_cut_after_120_and_a_description_after_500_characters(self):
        self.assertEqual(self.texts("t" * 120, "d" * 500)[:2], ("t" * 120, "d" * 500))
        self.assertEqual(self.texts("t" * 121, "d" * 501)[:2], ("t" * 120 + "…", "d" * 500 + "…"))


class PagesTest(GitHubCase):
    def paged(self, name, first, second):
        """Serve two pages. GitHub names the next one in Link, by the number of the repository."""
        following = f"{self.github.url}/repositories/1/{name}?per_page=100&page=2"
        links = f'<{following}>; rel="next", <{following}>; rel="last"'
        self.answer(name, (200, first, {"Link": links}))
        self.github.on("GET", f"/repositories/1/{name}", second)

    def test_every_page_is_read_and_an_item_shows_once(self):
        self.paged("milestones", [milestone(1, "0.11.0")], [milestone(2, "0.12.0")])
        # An issue that is added while the pages are read moves another one to the next page.
        self.paged("issues", [issue(1), issue(2)], [issue(2), issue(3)])
        self.paged("releases", [release("0.10.0")], [release("0.9.0")])
        data = self.fetch()
        self.assertEqual(versions(data["planned"]), ["0.12.0"])
        self.assertEqual([entry["number"] for entry in data["inWork"]["issues"]], [1, 2, 3])
        self.assertEqual(data["inWork"]["progress"], {"closed": 0, "total": 3})
        self.assertEqual(versions(data["released"]), ["0.10.0", "0.9.0"])

    def test_it_asks_for_everything_in_pages_of_a_hundred(self):
        self.fetch()
        self.assertEqual({path: query for _, path, query, _, _ in self.github.log}, {
            f"{API_PATH}/milestones": {"state": ["all"], "per_page": ["100"]},
            f"{API_PATH}/issues": {"state": ["all"], "milestone": ["*"], "per_page": ["100"]},
            f"{API_PATH}/releases": {"per_page": ["100"]},
        })

    def test_the_token_does_not_follow_a_next_page_to_another_server(self):
        os.environ["GITHUB_TOKEN"] = "secret-token"
        other = self.server()
        self.answer("issues", (200, [], {"Link": f'<{other.url}/x>; rel="next"'}))
        self.refuse()
        self.assertEqual(other.log, [])

    def test_the_token_does_not_follow_a_redirect(self):
        os.environ["GITHUB_TOKEN"] = "secret-token"
        other = self.server()
        for status in (301, 302, 307):
            with self.subTest(status):
                self.answer("releases", (status, [], {"Location": f"{other.url}/x"}))
                self.refuse()
                self.assertEqual(other.log, [])

    def test_pages_without_an_end_are_refused(self):
        self.answer("releases", (200, [], {"Link": f'<{self.github.url}{API_PATH}/releases>; rel="next"'}))
        self.patch(mock.patch.object(timeline, "MAX_PAGES", 3))
        self.refuse()
        self.assertEqual(self.requests("releases"), 3)


class RequestTest(GitHubCase):
    def authorizations(self):
        return {headers.get("Authorization") for *_, headers in self.github.log}

    def test_the_token_is_optional(self):
        self.fetch()
        self.assertEqual(self.authorizations(), {None})
        os.environ["GITHUB_TOKEN"] = "secret-token"
        self.github.log.clear()
        self.fetch()
        self.assertEqual(self.authorizations(), {"Bearer secret-token"})
        self.assertNotIn("secret-token", self.output + self.file.read_text(encoding="utf-8"))

    def test_the_repository_comes_from_the_environment(self):
        os.environ["GITHUB_REPOSITORY"] = "someone/a.fork_1"
        for name, items in (("milestones", []), ("issues", []), ("releases", [release("0.10.0")])):
            self.github.on("GET", f"/repos/someone/a.fork_1/{name}", items)
        found = self.fetch()["released"][0]
        self.assertEqual(found["url"], "https://github.com/someone/a.fork_1/releases/tag/v0.10.0")

    def test_a_repository_or_a_token_of_another_form_is_refused_before_any_request(self):
        for name, value in (
            ("GITHUB_REPOSITORY", "toolkit"),
            ("GITHUB_REPOSITORY", "a/b/c"),
            ("GITHUB_REPOSITORY", "a/.."),
            ("GITHUB_REPOSITORY", "a/b?x=1"),
            ("GITHUB_TOKEN", "secret\nX-Other: 1"),
            ("GITHUB_TOKEN", "secret token"),
        ):
            with self.subTest(value), mock.patch.dict(os.environ, {name: value}):
                self.refuse()
                self.assertEqual(self.github.log, [])
                self.assertNotIn("secret", self.output)

    def test_the_script_runs_and_reports_a_refusal_with_1(self):
        done = subprocess.run([sys.executable, str(ROOT / "scripts/timeline.py"), "fetch", str(self.file)],
                              env={"GITHUB_REPOSITORY": "no-slash"}, capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, os.listdir(self.folder)), (1, []), done.stderr)
        self.assertIn("GITHUB_REPOSITORY", done.stderr)


class RefusedTest(GitHubCase):
    def test_an_error_of_the_server_is_tried_three_times(self):
        self.answer("releases", (500, {"message": MARKER}))
        self.refuse()
        self.assertEqual((self.requests("releases"), self.waits), (3, [1, 2]))
        self.assertIn("releases, page 1: HTTP 500", self.output)

    def test_a_refusal_of_github_is_not_tried_again(self):
        for status, headers in ((404, {}), (401, {}), (403, {"X-RateLimit-Remaining": "0", "Retry-After": "1"})):
            with self.subTest(status):
                self.answer("milestones", (status, {"message": MARKER}, headers))
                self.refuse()
                self.assertEqual((self.requests("milestones"), self.waits), (1, []))
                self.assertIn(f"milestones, page 1: HTTP {status}", self.output)

    def test_no_answer_in_time(self):
        never = threading.Event()
        self.addCleanup(never.set)
        # The server answers after the client has left and would print the broken pipe.
        self.github.server.handle_error = lambda request, address: None
        self.answer("releases", lambda query, body: never.wait(0.3) or (200, []))
        self.patch(mock.patch.object(timeline, "TIMEOUT", 0.05))
        self.refuse()
        self.assertEqual((self.requests("releases"), self.waits), (3, [1, 2]))

    def test_a_connection_that_breaks_in_the_answer(self):
        self.answer("releases", (200, [], {"Content-Length": "999"}))
        self.refuse()
        self.assertEqual((self.requests("releases"), self.waits), (3, [1, 2]))
        self.assertIn("IncompleteRead", self.output)

    def test_no_server(self):
        closed = FakeServer()
        closed.close()
        self.patch(mock.patch.object(timeline, "API", closed.url))
        self.refuse()
        self.assertEqual(self.waits, [1, 2])

    def test_an_answer_that_is_no_list_of_objects(self):
        for answer in (f"<html>{MARKER}</html>", "", "[" * 100000, {"message": MARKER}, [MARKER], [None]):
            with self.subTest(str(answer)[:30]):
                self.answer("issues", (200, answer))
                self.refuse()
                self.assertEqual(self.requests("issues"), 1)

    def test_an_answer_that_is_too_large(self):
        size = len(json.dumps([release("0.10.0")]))
        self.patch(mock.patch.object(timeline, "MAX_BYTES", size))
        self.fetch()
        self.file.unlink()
        self.patch(mock.patch.object(timeline, "MAX_BYTES", size - 1))
        self.refuse()

    def test_a_missing_field(self):
        complete = {
            "milestones": (milestone(1, "0.11.0", MARKER), ["number", "title", "description", "due_on"]),
            "issues": (issue(1, MARKER), ["number", "title", "state", "state_reason", "milestone"]),
            "releases": (release("0.10.0"), ["tag_name", "published_at", "draft", "prerelease"]),
        }
        for name, (item, fields) in complete.items():
            for field in fields:
                with self.subTest(name=name, field=field):
                    self.serve()
                    self.answer(name, [{key: value for key, value in item.items() if key != field}])
                    self.refuse()
                    self.assertIn(f"{name}: the field '{field}'", self.output)

    def test_an_unreadable_field(self):
        for name, item in (
            ("milestones", milestone("1", "0.11.0")),
            ("milestones", milestone(True, "0.11.0")),
            ("milestones", milestone(1, None)),
            ("milestones", milestone(1, "0.11.0", [MARKER])),
            ("milestones", milestone(1, "0.11.0", due_on=MARKER)),
            ("milestones", milestone(1, "0.11.0", due_on="2027-02-30T00:00:00Z")),
            ("issues", issue("1")),
            ("issues", issue(1, None)),
            ("issues", issue(1, state=MARKER)),
            ("issues", issue(1, state_reason=1)),
            ("issues", {**issue(1), "milestone": {}}),
            ("issues", {**issue(1), "milestone": MARKER}),
            ("issues", {**issue(1), "type": MARKER}),
            ("issues", {**issue(1), "type": {}}),
            ("releases", release("0.10.0", None)),
            ("releases", release("0.10.0", MARKER)),
            ("releases", release("0.10.0", draft=None)),
            ("releases", {**release("0.10.0"), "tag_name": None}),
        ):
            with self.subTest(name=name, item=item):
                self.serve()
                self.answer(name, [item])
                self.refuse()
                self.assertIn(f"{name}: the field", self.output)

    def test_no_release_at_all(self):
        for releases in ([], [release("0.10.0", None, draft=True), release("0.11.0", prerelease=True)]):
            with self.subTest(releases=releases):
                self.serve(milestones=[milestone(1, "0.11.0")], releases=releases)
                self.refuse()
                self.assertIn("no published release", self.output)

    def test_a_file_that_cannot_be_written(self):
        self.file = self.folder / "missing" / "timeline.json"
        self.assertEqual(self.run_fetch(), 1, self.output)
        self.assertIn("cannot write", self.output)
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_file_that_cannot_be_replaced_keeps_the_new_data_beside_it(self):
        self.file.mkdir()
        self.assertEqual(self.run_fetch(), 1, self.output)
        [kept] = [path for path in self.folder.iterdir() if path != self.file]
        self.assertIn(str(kept), self.output)
        self.assertEqual(versions(json.loads(kept.read_text(encoding="utf-8"))["released"]), ["0.10.0"])


class RetryTest(GitHubCase):
    def failing(self, status, headers=None, times=1):
        """Answer the releases with an error so many times, then with one release."""
        left = [(status, {"message": MARKER}, headers or {})] * times
        self.answer("releases", lambda query, body: left.pop() if left else (200, [release("0.10.0")]))

    def test_a_temporary_failure_is_tried_again(self):
        for status in (429, 500, 502, 503):
            with self.subTest(status):
                self.waits.clear()
                self.failing(status, times=2)
                self.assertEqual(versions(self.fetch()["released"]), ["0.10.0"])
                self.assertEqual(self.waits, [1, 2])
                self.assertIn(f"warning: releases, page 1: HTTP {status}", self.output)

    def test_a_short_retry_after_is_honoured(self):
        for status, after in ((429, 3), (503, 10)):
            with self.subTest(after=after):
                self.waits.clear()
                self.failing(status, {"Retry-After": str(after)})
                self.fetch()
                self.assertEqual(self.waits, [after])

    def test_a_long_retry_after_ends_the_run(self):
        self.failing(429, {"Retry-After": "11"}, times=2)
        self.assertEqual(self.run_fetch(), 1, self.output)
        self.assertEqual((self.requests("releases"), self.waits, os.listdir(self.folder)), (1, [], []))


if __name__ == "__main__":
    unittest.main()
