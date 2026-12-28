"""The "Target date" of the open issues follows the due date of their milestone."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/target_dates.py"

sys.path.insert(0, str(ROOT / "scripts"))

import target_dates  # noqa: E402

FIELD = 52061396
DUE = "2026-12-29T00:00:00Z"
DAY = "2026-12-29"


def issue(number, date=None, milestone=1, state="open", pull=False):
    """One issue as GitHub lists it: unset fields are left out, and a pull request has a key of its own."""
    values = [{"issue_field_id": 1, "value": "High"}]
    if date:
        values.append({"issue_field_id": FIELD, "value": date})
    found = {"number": number, "state": state, "milestone": milestone, "issue_field_values": values}
    if pull:
        found["pull_request"] = {}
    return found


class GitHub:
    """Stands in for `gh api`: answers from the milestones and issues it was given, and notes each call."""

    def __init__(self):
        self.due, self.issues, self.calls, self.failures = {1: DUE}, [], [], {}
        self.per_page = 100

    def __call__(self, command, **options):
        self.calls.append((command, options))
        arguments = command[2:]
        method = arguments[arguments.index("--method") + 1] if "--method" in arguments else "GET"
        url = urlsplit(next(argument for argument in arguments if argument.startswith("repos/")))
        path = url.path[len("repos/o/r/"):]
        failure = self.failures.get((method, path))
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, options["timeout"])
        if failure is not None:
            code, out, err = failure
        elif method != "GET":
            self.keep(path, options["input"])
            code, out, err = 0, "", ""
        else:
            code, out, err = 0, json.dumps(self.read(path, parse_qs(url.query), "--slurp" in arguments)), ""
        return subprocess.CompletedProcess(command, code, out, err)

    def read(self, path, query, slurp):
        parts = path.split("/")
        if parts == ["milestones"]:
            found = [{"number": number, "due_on": due} for number, due in self.due.items()]
        else:
            assert parts == ["issues"], path
            state = query.get("state", ["open"])[0]
            found = [self.shape(one) for one in self.issues
                     if str(one["milestone"]) in query["milestone"] and state in (one["state"], "all")]
        size = self.per_page
        pages = [found[start:start + size] for start in range(0, len(found), size)] or [[]]
        return pages if slurp else pages[0]

    def shape(self, one):
        number = one["milestone"]
        return {**one, "milestone": {"number": number, "due_on": self.due[number]} if number else None}

    def keep(self, path, body):
        """Keep what was written, so that the next run reads it."""
        one = next(one for one in self.issues if one["number"] == int(path.split("/")[1]))
        written, = json.loads(body)["issue_field_values"]
        others = [value for value in one["issue_field_values"] if value["issue_field_id"] != written["field_id"]]
        one["issue_field_values"] = [*others, {"issue_field_id": written["field_id"], "value": written["value"]}]

    def writes(self):
        """What was written, as (method, issue, day or None)."""
        found = []
        for command, options in self.calls:
            if "--method" not in command:
                continue
            method = command[command.index("--method") + 1]
            number = int(next(part for part in command if part.startswith("repos/")).split("/")[4])
            day = json.loads(options["input"])["issue_field_values"][0]["value"] if options.get("input") else None
            found.append((method, number, day))
        return found


class Case(unittest.TestCase):
    def setUp(self):
        self.github = GitHub()
        self.pauses = []
        for patch in (
            mock.patch.object(target_dates.subprocess, "run", self.github),
            mock.patch.object(target_dates.time, "sleep", self.pauses.append),
            mock.patch.dict(os.environ, {"GH_REPO": "o/r"}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_script(self, *arguments):
        """Return the exit code and the lines of the output."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = target_dates.main(list(arguments))
        return code, out.getvalue().splitlines()

    def errors(self, lines):
        return [line for line in lines if line.startswith("::error::")]


class MilestoneTest(Case):
    def test_a_new_date_reaches_every_open_issue_of_every_page(self):
        self.github.per_page = 2
        self.github.issues = [
            issue(10), issue(11, "2027-05-01"), issue(12), issue(13, state="closed"), issue(14, milestone=2),
        ]
        self.github.due[2] = None
        code, lines = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(self.github.writes(), [("POST", 10, DAY), ("POST", 11, DAY), ("POST", 12, DAY)])
        self.assertEqual(lines, [
            "Issue 10: Target date set to 2026-12-29.",
            "Issue 11: Target date set to 2026-12-29.",
            "Issue 12: Target date set to 2026-12-29.",
            "Issues changed: 3. Failures: 0.",
        ])

    def test_each_call_names_what_it_asks_for_and_has_a_limit(self):
        self.github.issues = [issue(10)]
        self.run_script()
        self.assertEqual([command for command, _ in self.github.calls], [
            ["gh", "api", "--paginate", "--slurp", "repos/o/r/milestones?state=open&per_page=100"],
            ["gh", "api", "--paginate", "--slurp", "repos/o/r/issues?milestone=1&state=open&per_page=100"],
            ["gh", "api", "--method", "POST", "repos/o/r/issues/10/issue-field-values", "--input", "-"],
        ])
        self.assertEqual(json.loads(self.github.calls[-1][1]["input"]),
                         {"issue_field_values": [{"field_id": FIELD, "value": DAY}]})
        self.assertEqual([options["timeout"] for _, options in self.github.calls], [30, 30, 30])

    def test_a_date_that_is_right_already_is_not_written_again(self):
        self.github.issues = [issue(10, DAY), issue(11, "2026-12-28")]
        code, lines = self.run_script()
        self.assertEqual(self.github.writes(), [("POST", 11, DAY)])
        self.assertEqual(lines[-1], "Issues changed: 1. Failures: 0.")

    def test_a_pull_request_is_left_alone(self):
        self.github.issues = [issue(10, pull=True), issue(11)]
        self.run_script()
        self.assertEqual(self.github.writes(), [("POST", 11, DAY)])

    def test_the_day_is_the_one_github_writes_in_every_time_zone(self):
        self.addCleanup(time.tzset)
        for zone in ("Etc/GMT+12", "Pacific/Kiritimati"):
            for due in ("2026-12-29T00:00:00Z", "2026-12-29T23:59:59Z"):
                with self.subTest(zone=zone, due=due), mock.patch.dict(os.environ, {"TZ": zone}):
                    time.tzset()
                    self.github.due, self.github.issues, self.github.calls = {1: due}, [issue(10)], []
                    self.run_script()
                    self.assertEqual(self.github.writes(), [("POST", 10, DAY)])

    def test_a_removed_due_date_leaves_the_dates_of_its_issues(self):
        self.github.due = {1: None}
        # A date of the milestone from before looks like one that somebody set by hand.
        self.github.issues = [issue(10, DAY), issue(11, "2027-05-01"), issue(12)]
        code, lines = self.run_script()
        self.assertEqual((code, self.github.writes()), (0, []))
        self.assertEqual(lines, ["Issues changed: 0. Failures: 0."])

    def test_a_second_run_in_a_row_writes_nothing(self):
        self.github.issues = [issue(10), issue(11, "2027-05-01")]
        self.run_script()
        self.assertEqual(self.github.writes(), [("POST", 10, DAY), ("POST", 11, DAY)])
        self.github.calls = []
        code, lines = self.run_script()
        self.assertEqual((code, self.github.writes()), (0, []))
        self.assertEqual(lines, ["Issues changed: 0. Failures: 0."])

    def test_it_waits_a_second_between_two_writes(self):
        self.github.issues = [issue(10), issue(11, DAY), issue(12), issue(13)]
        self.run_script()
        self.assertEqual(self.pauses, [1, 1])


class AllTest(Case):
    def test_it_keeps_its_date_otherwise(self):
        self.github.due = {1: DUE, 2: None}
        for name, one in {
            "closed": issue(10, "2027-05-01", state="closed"),
            "a pull request": issue(10, "2027-05-01", pull=True),
            "no milestone": issue(10, "2027-05-01", milestone=None),
            "a milestone without a date": issue(10, "2027-05-01", milestone=2),
        }.items():
            with self.subTest(name):
                self.github.issues = [one]
                code, lines = self.run_script()
                self.assertEqual((code, self.github.writes()), (0, []))
                self.assertEqual(lines, ["Issues changed: 0. Failures: 0."])

    def test_it_fills_the_milestones_with_a_date_and_clears_nothing(self):
        self.github.due = {1: DUE, 2: None, 3: "2027-01-31T00:00:00Z"}
        self.github.issues = [issue(10), issue(20, "2027-05-01", milestone=2), issue(30, milestone=3)]
        code, _ = self.run_script()
        self.assertEqual(code, 0)
        self.assertEqual(self.github.writes(), [("POST", 10, DAY), ("POST", 30, "2027-01-31")])
        self.assertEqual(self.github.calls[0][0],
                         ["gh", "api", "--paginate", "--slurp", "repos/o/r/milestones?state=open&per_page=100"])

    def test_milestones_on_a_second_page_count_too(self):
        self.github.per_page = 1
        self.github.due = {1: DUE, 2: DUE}
        self.github.issues = [issue(10), issue(20, milestone=2)]
        self.run_script()
        self.assertEqual(self.github.writes(), [("POST", 10, DAY), ("POST", 20, DAY)])

    def test_a_milestone_whose_issues_cannot_be_read_does_not_stop_the_others(self):
        self.github.due = {1: DUE, 2: DUE}
        self.github.issues = [issue(20, milestone=2)]

        def run(command, **options):
            first = "milestone=1&" in command[-1]
            broken = (1, "", "gh: Server Error (HTTP 502)")
            self.github.failures = {("GET", "issues"): broken} if first else {}
            return self.github(command, **options)

        with mock.patch.object(target_dates.subprocess, "run", run):
            code, lines = self.run_script()
        self.assertEqual(code, 1)
        self.assertEqual(self.github.writes(), [("POST", 20, DAY)])
        self.assertEqual(len(self.errors(lines)), 1)
        self.assertIn("Milestone 1", self.errors(lines)[0])


class FailureTest(Case):
    REFUSED = (1, '{"message": "Validation Failed"}', "gh: Validation Failed (HTTP 422)\nsecond line\r\nthird")

    def answer(self, number, failure):
        self.github.failures["POST", f"issues/{number}/issue-field-values"] = failure

    def test_a_refused_issue_does_not_stop_the_others_and_is_named(self):
        self.github.issues = [issue(10), issue(11), issue(12)]
        self.answer(11, self.REFUSED)
        code, lines = self.run_script()
        self.assertEqual(code, 1)
        self.assertEqual([number for _, number, _ in self.github.writes()], [10, 11, 12])
        error, = self.errors(lines)
        self.assertIn("Issue 11", error)
        self.assertIn("(HTTP 422)%0Asecond line%0Athird", error)
        self.assertNotIn("Issue 11: Target date set to 2026-12-29.", lines)
        self.assertEqual(lines[-1], "Issues changed: 2. Failures: 1.")

    def test_a_write_without_an_answer_fails_that_issue_only(self):
        self.github.issues = [issue(10), issue(11)]
        self.answer(10, "timeout")
        code, lines = self.run_script()
        self.assertEqual(code, 1)
        self.assertEqual([number for _, number, _ in self.github.writes()], [10, 11])
        error, = self.errors(lines)
        self.assertIn("Issue 10", error)
        self.assertIn("no answer within 30 s", error)
        self.assertEqual(lines[-1], "Issues changed: 1. Failures: 1.")

    def test_what_cannot_be_read_writes_nothing(self):
        self.github.issues = [issue(10)]
        for name, path, failure in (
            ("its issues", "issues", self.REFUSED),
            ("its issues, without an answer", "issues", "timeout"),
            ("an answer that is not JSON", "issues", (0, "<html>", "")),
            ("the milestones", "milestones", self.REFUSED),
        ):
            with self.subTest(name):
                self.github.failures = {("GET", path): failure}
                code, lines = self.run_script()
                self.assertEqual((code, self.github.writes()), (1, []))
                self.assertEqual(len(self.errors(lines)), 1)
                self.assertEqual(lines[-1], "Issues changed: 0. Failures: 1.")


class ArgumentsTest(Case):
    def refused(self, *arguments):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            target_dates.main(list(arguments))
        self.assertEqual((raised.exception.code, self.github.calls), (2, []))

    def test_any_argument_is_refused_before_any_call(self):
        # The commands of before among them: an old call fails and does not do something else.
        for arguments in (["all"], ["milestone", "1"], ["issue", "1"], ["--clear"], ["1"], [""]):
            with self.subTest(arguments=arguments):
                self.refused(*arguments)

    def test_the_repository_has_to_be_named(self):
        for repository in ("", "o", "o/r/x", "o/r?x=1"):
            with self.subTest(repository=repository), mock.patch.dict(os.environ, {"GH_REPO": repository}):
                self.refused()


# Stands in for gh: notes each call and the body it was sent.
GH = """\
#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in
*--method*) cat >> "$CALLS" ;;
*milestones[?]*) echo '[[{"number": 3, "due_on": "2026-12-29T00:00:00Z"}]]' ;;
*) echo '[[{"number": 5, "issue_field_values": []}]]' ;;
esac
"""


class ProgramTest(unittest.TestCase):
    def test_it_runs_as_a_program_with_the_gh_on_the_path(self):
        with tempfile.TemporaryDirectory() as directory:
            gh = Path(directory, "gh")
            gh.write_text(GH, encoding="utf-8")
            gh.chmod(0o755)
            calls = Path(directory, "calls")
            done = subprocess.run(
                [sys.executable, str(SCRIPT)],
                env={**os.environ, "PATH": directory + os.pathsep + os.environ["PATH"], "CALLS": str(calls),
                     "GH_REPO": "o/r"},
                stdin=subprocess.DEVNULL, capture_output=True, text=True,
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("Issue 5: Target date set to 2026-12-29.", done.stdout)
            self.assertIn('{"issue_field_values": [{"field_id": 52061396, "value": "2026-12-29"}]}',
                          calls.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
