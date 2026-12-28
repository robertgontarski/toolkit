"""The assignee of a new pull request, and the labels it gets from its title."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from test_publishing import workflow

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/pr_labels.py"


def missing(title, *present):
    done = subprocess.run([sys.executable, str(SCRIPT), title], input="\n".join(present).encode(),
                          stdout=subprocess.PIPE, check=True)
    return done.stdout.decode().split()


# Stands in for gh: notes each call, and answers with the labels in $HAVE or fails.
GH = """\
#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in *--jq*) test -z "$BROKEN" || exit 1; printf '%s\\n' "$HAVE";; esac
"""


class LabelsTest(unittest.TestCase):
    def test_the_labels_of_each_title(self):
        for title, labels in {
            "feat: add x": ["enhancement", "minor"],
            "feat(jira): add x": ["enhancement", "minor"],
            "fix: repair x": ["bug", "patch"],
            "docs: explain x": ["documentation"],
            "ci: run x": ["maintenance"],
            "test: cover x": ["maintenance"],
            "chore(deps): bump x": ["maintenance"],
            "refactor: move x": ["maintenance"],
            "feat!: rename x": ["enhancement", "major"],
            "fix(jira)!: rename x": ["bug", "major"],
            "chore!: drop x": ["maintenance", "major"],
            "Add x": ["maintenance"],
            "Stop! feat: x": ["maintenance"],
            "feature: add x": ["maintenance"],
            "": ["maintenance"],
        }.items():
            with self.subTest(title=title):
                self.assertEqual(missing(title), labels)

    def test_a_label_set_by_hand_stays_the_only_one_of_its_kind(self):
        self.assertEqual(missing("feat: add x", "patch"), ["enhancement"])
        self.assertEqual(missing("feat: add x", "documentation"), ["minor"])
        self.assertEqual(missing("feat!: add x", "bug", "minor"), [])

    def test_other_labels_do_not_count(self):
        self.assertEqual(missing("fix: x", "accessibility", "good first issue"), ["bug", "patch"])

    def test_a_title_is_only_text(self):
        self.assertEqual(missing("fix: $(echo x) `y` --help"), ["bug", "patch"])
        self.assertEqual(missing("--help"), ["maintenance"])


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow("labels.yml")
        self.job = self.workflow["jobs"]["label"]

    def test_it_runs_for_a_new_pull_request_and_a_new_title(self):
        self.assertEqual(self.workflow["on"], {"pull_request": {"types": ["opened", "edited"]}})
        # An edit of the description must not bring back a label that somebody removed.
        self.assertEqual(self.job["if"], "github.event.action == 'opened' || github.event.changes.title")

    def test_a_skipped_run_does_not_push_a_waiting_one_out_of_the_queue(self):
        # Only a job that really starts takes a place in the queue of the job. One of the workflow is taken always.
        self.assertNotIn("concurrency", self.workflow)
        self.assertEqual(self.job["concurrency"], {
            "group": "labels-${{ github.event.pull_request.number }}", "cancel-in-progress": "false"})

    def test_only_the_job_may_write_and_only_to_pull_requests(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.job["permissions"], {"contents": "read", "pull-requests": "write"})

    def test_the_title_never_becomes_part_of_the_script(self):
        for step in self.job["steps"]:
            self.assertNotIn("${{", step.get("run", ""))
        self.assertNotIn("secrets.", repr(self.workflow))

    def test_the_step_gets_the_title_and_the_labels_of_this_pull_request(self):
        self.assertEqual(self.job["steps"][-1]["env"], {
            "GH_TOKEN": "${{ github.token }}",
            "LABELS": "repos/${{ github.repository }}/issues/${{ github.event.pull_request.number }}/labels",
            "TITLE": "${{ github.event.pull_request.title }}",
        })

    def test_a_new_pull_request_is_assigned_to_its_author_unless_that_is_a_bot(self):
        step = self.job["steps"][0]
        # A new title must not bring back an assignee that somebody removed. GitHub cannot assign Dependabot.
        self.assertEqual(
            step["if"], "github.event.action == 'opened' && github.event.pull_request.user.type != 'Bot'")
        self.assertEqual(step["env"], {
            "GH_TOKEN": "${{ github.token }}",
            "ASSIGNEES": "repos/${{ github.repository }}/issues/${{ github.event.pull_request.number }}/assignees",
            "AUTHOR": "${{ github.event.pull_request.user.login }}",
        })

    def test_the_actions_are_pinned(self):
        for step in self.job["steps"]:
            if "uses" in step:
                self.assertTrue(re.search(r"@[0-9a-f]{40}\b", step["uses"]), step["uses"])


@unittest.skipUnless(shutil.which("bash"), "no bash")
class StepTest(unittest.TestCase):
    def run_step(self, title, have="", broken=""):
        """Run the shell script of the workflow. Return its exit code and the labels it added."""
        text = (ROOT / ".github/workflows/labels.yml").read_text(encoding="utf-8")
        script = textwrap.dedent(text.partition("        run: |\n")[2])
        with tempfile.TemporaryDirectory() as temp:
            gh = Path(temp, "gh")
            gh.write_text(GH, encoding="utf-8")
            gh.chmod(0o755)
            calls = Path(temp, "calls")
            done = subprocess.run(["bash", "-e", "-c", script], cwd=ROOT, stderr=subprocess.DEVNULL, env={
                **os.environ, "PATH": f"{temp}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
                "TITLE": title, "HAVE": have, "BROKEN": broken, "LABELS": "repos/o/r/issues/1/labels"})
            return done.returncode, re.findall(r"labels\[\]=(\S+)", calls.read_text(encoding="utf-8"))

    def test_it_adds_what_is_missing(self):
        self.assertEqual(self.run_step("feat: add x"), (0, ["enhancement", "minor"]))
        self.assertEqual(self.run_step("feat: $(exit 3) `exit 3`", "good first issue\npatch"), (0, ["enhancement"]))

    def test_it_adds_nothing_when_all_are_there(self):
        self.assertEqual(self.run_step("docs: explain x", "documentation"), (0, []))

    def test_it_adds_nothing_when_the_labels_cannot_be_read(self):
        self.assertEqual(self.run_step("fix: x", broken="yes"), (1, []))


@unittest.skipUnless(shutil.which("bash"), "no bash")
class AssigneeTest(unittest.TestCase):
    def run_step(self, code):
        """Run the command of the workflow with a gh that ends with `code`. Return its exit code and the calls."""
        script = workflow("labels.yml")["jobs"]["label"]["steps"][0]["run"]
        with tempfile.TemporaryDirectory() as temp:
            gh = Path(temp, "gh")
            gh.write_text(f'#!/bin/sh\necho "$*" >> "$CALLS"\nexit {code}\n', encoding="utf-8")
            gh.chmod(0o755)
            calls = Path(temp, "calls")
            done = subprocess.run(["bash", "-e", "-c", script], env={
                **os.environ, "PATH": f"{temp}{os.pathsep}{os.environ['PATH']}", "CALLS": str(calls),
                "AUTHOR": "somebody", "ASSIGNEES": "repos/o/r/issues/1/assignees"})
            return done.returncode, calls.read_text(encoding="utf-8").splitlines()

    def test_it_adds_the_author(self):
        self.assertEqual(self.run_step(0), (
            0, ["api repos/o/r/issues/1/assignees --raw-field assignees[]=somebody --silent"]))

    def test_a_refusal_of_github_fails_the_step(self):
        self.assertEqual(self.run_step(1)[0], 1)


class GuideTest(unittest.TestCase):
    def test_the_guide_names_every_label(self):
        guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        section = guide.partition("\n## Labels\n")[2].partition("\n## ")[0]
        for label in ("enhancement", "bug", "documentation", "maintenance", "patch", "minor", "major"):
            with self.subTest(label=label):
                self.assertIn(f"`{label}`", section)


if __name__ == "__main__":
    unittest.main()
