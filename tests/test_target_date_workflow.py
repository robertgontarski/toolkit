"""When "Target date" is brought in line with the milestones, and what the workflow asks the script to do."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_publishing import ROOT, WORKFLOWS, position, workflow

NAME = "target-date.yml"
CONDITION = ("github.event_name != 'milestone' || github.event.changes.due_on"
             " || !(github.event.changes.title || github.event.changes.description)")
GROUP = "target-date-${{ github.event_name }}-${{ github.event.issue.number || github.event.milestone.number }}"

DUE = "2026-12-29T00:00:00Z"
OLD_DUE = {"due_on": {"from": "2026-12-28T00:00:00Z"}}
FIRST_DUE = {"due_on": {"from": None}}
TITLE = {"title": {"from": "0.10"}}
DESCRIPTION = {"description": {"from": "old"}}

# What an edit of milestone 3 sends: its due date afterwards, what changed, whether the job runs and whether the script
# may remove dates.
EDITS = (
    ("a first due date", DUE, FIRST_DUE, True, True),
    ("a first due date that GitHub leaves out", DUE, {}, True, False),
    ("a changed due date", DUE, OLD_DUE, True, True),
    ("a removed due date", None, OLD_DUE, True, True),
    ("only a title", DUE, TITLE, False, False),
    ("only a description", DUE, DESCRIPTION, False, False),
    ("a title and a description", DUE, {**TITLE, **DESCRIPTION}, False, False),
    ("a due date together with a title", DUE, {**OLD_DUE, **TITLE}, True, True),
    ("nothing named and no due date", None, {}, True, False),
)


class Value:
    """A property of an event. GitHub counts every object as true, also an empty one, and a missing key as null."""

    def __init__(self, keys):
        self.keys = keys

    def __getattr__(self, name):
        value = None if self.keys is None else self.keys.get(name)
        return Value(value) if value is None or isinstance(value, dict) else value

    def __bool__(self):
        return self.keys is not None


def evaluate(expression, event_name, event):
    """Work out an expression of GitHub that uses only `github`."""
    code = re.sub(r"!(?!=)", " not ", expression).replace("&&", " and ").replace("||", " or ")
    github = Value({"event_name": event_name, "event": event})
    return eval(code.strip(), {"__builtins__": {}}, {"github": github})


def fill(template, event_name, event):
    """Put the values of an event into a text, as GitHub does."""
    def value(match):
        found = evaluate(match.group(1), event_name, event)
        return "" if isinstance(found, Value) else str(found)

    return re.sub(r"\$\{\{(.*?)\}\}", value, template)


def edit(due, changes):
    return {"milestone": {"number": 3, "due_on": due}, "changes": changes}


def of_issue(number):
    # An event of an issue carries its milestone too.
    return {"issue": {"number": number}, "milestone": {"number": 3, "due_on": DUE}}


class TargetDateTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow(NAME)
        self.job = self.workflow["jobs"]["sync"]
        self.step = self.job["steps"][position(self.job["steps"], "target_dates.py")]

    def test_exactly_these_events_start_it(self):
        # Without `demilestoned` an issue that is taken out of a milestone keeps its date.
        self.assertEqual(self.workflow["on"], {
            "milestone": {"types": ["edited"]},
            "issues": {"types": ["milestoned", "reopened"]},
            "workflow_dispatch": None,
        })

    def test_it_may_write_issues_and_nothing_else(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(list(self.workflow["jobs"]), ["sync"])
        self.assertEqual(self.job["permissions"], {"contents": "read", "issues": "write"})
        self.assertNotIn("environment", self.job)
        text = (WORKFLOWS / NAME).read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)secrets\.|ssh-key")

    def test_runs_wait_for_each_other_in_one_group_for_each_issue_or_milestone(self):
        self.assertNotIn("concurrency", self.workflow)
        self.assertEqual(self.job["concurrency"], {"group": GROUP, "cancel-in-progress": "false"})
        for event_name, event, group in (
            # Two issues of one milestone must not share a group, or a replaced run loses its issue.
            ("issues", of_issue(7), "target-date-issues-7"),
            ("issues", of_issue(8), "target-date-issues-8"),
            ("milestone", edit(DUE, OLD_DUE), "target-date-milestone-3"),
            ("workflow_dispatch", {}, "target-date-workflow_dispatch-"),
        ):
            with self.subTest(group=group):
                self.assertEqual(fill(GROUP, event_name, event), group)

    def test_an_edit_that_names_only_a_title_or_a_description_is_skipped(self):
        self.assertEqual(self.job["if"], CONDITION)
        for name, due, changes, runs, _ in EDITS:
            with self.subTest(name):
                self.assertEqual(bool(evaluate(self.job["if"], "milestone", edit(due, changes))), runs)

    def test_events_of_issues_and_a_run_by_hand_are_never_skipped(self):
        for event_name, event in ("issues", of_issue(7)), ("workflow_dispatch", {}):
            with self.subTest(event_name):
                self.assertTrue(evaluate(self.job["if"], event_name, event))

    def test_the_present_main_is_checked_out_with_a_pinned_action(self):
        checkout, script = self.job["steps"]
        self.assertRegex(checkout["uses"], r"^actions/checkout@[0-9a-f]{40}$")
        self.assertEqual(checkout["with"], {"ref": "refs/heads/main", "persist-credentials": "false"})
        self.assertIs(script, self.step)
        for step in self.job["steps"]:
            self.assertNotIn("if", step)
            self.assertNotIn("continue-on-error", step)

    def test_the_script_gets_its_values_from_the_event(self):
        self.assertEqual(self.step["env"], {
            "GH_TOKEN": "${{ github.token }}",
            "GH_REPO": "${{ github.repository }}",
            "EVENT": "${{ github.event_name }}",
            "ISSUE": "${{ github.event.issue.number }}",
            "MILESTONE": "${{ github.event.milestone.number }}",
            "DUE_CHANGED": "${{ github.event.changes.due_on && 'yes' || '' }}",
        })
        self.assertNotIn("${{", self.step["run"])


@unittest.skipUnless(shutil.which("bash"), "no bash")
class StepTest(unittest.TestCase):
    def setUp(self):
        job = workflow(NAME)["jobs"]["sync"]
        self.step = job["steps"][position(job["steps"], "target_dates.py")]

    def run_step(self, event_name, event, code=0):
        """Run the script as GitHub does for this event. Return its code and what python3 was called with."""
        with tempfile.TemporaryDirectory() as temp:
            python = Path(temp, "python3")
            python.write_text(f'#!/bin/sh\necho "$*" >> "$CALLS"\nexit {code}\n', encoding="utf-8")
            python.chmod(0o755)
            calls = Path(temp, "calls")
            calls.touch()
            env = {name: fill(value, event_name, event) for name, value in self.step["env"].items()}
            env.update(PATH=f"{temp}{os.pathsep}{os.environ['PATH']}", CALLS=str(calls))
            done = subprocess.run(["bash", "-e", "-c", self.step["run"]], cwd=temp, env=env, capture_output=True)
            return done.returncode, calls.read_text(encoding="utf-8").splitlines()

    def test_an_edit_that_names_the_due_date_may_remove_dates(self):
        for name, due, changes, runs, clear in EDITS:
            if runs:
                with self.subTest(name):
                    call = "scripts/target_dates.py milestone 3" + (" --clear" if clear else "")
                    self.assertEqual(self.run_step("milestone", edit(due, changes)), (0, [call]))

    def test_an_event_of_an_issue_handles_that_issue(self):
        self.assertEqual(self.run_step("issues", of_issue(7)), (0, ["scripts/target_dates.py issue 7"]))

    def test_a_run_by_hand_handles_every_milestone(self):
        self.assertEqual(self.run_step("workflow_dispatch", {}), (0, ["scripts/target_dates.py all"]))

    def test_the_script_is_where_it_is_called(self):
        self.assertTrue((ROOT / "scripts/target_dates.py").is_file())

    def test_a_failure_of_the_script_fails_the_step(self):
        for event_name, event in (("milestone", edit(None, OLD_DUE)), ("milestone", edit(DUE, {})),
                                  ("issues", of_issue(7)), ("workflow_dispatch", {})):
            with self.subTest(event_name=event_name, event=event):
                self.assertEqual(self.run_step(event_name, event, code=1)[0], 1)


class GuideTest(unittest.TestCase):
    def test_the_guide_says_what_happens_and_how_to_start_a_run(self):
        guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        section = guide.partition("\n## Due dates\n")[2].partition("\n## ")[0]
        for wanted in ("`.github/workflows/target-date.yml`", '"Target date"', "\ngh workflow run target-date.yml\n"):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, section)
        self.assertLess(guide.index("\n## Due dates\n"), guide.index("\n## Releasing\n"))


if __name__ == "__main__":
    unittest.main()
