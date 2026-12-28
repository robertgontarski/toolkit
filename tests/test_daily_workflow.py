"""What the daily run does: when it starts, with which rights, what its two jobs run and what the guide says of it."""

import os
import shutil
import unittest

from test_publishing import ROOT, WORKFLOWS, StepCase, position, workflow

NAME = "daily.yml"


def workflows_listening_to(event):
    return [path.name for path in sorted(WORKFLOWS.glob("*.yml")) if event in workflow(path.name)["on"]]


class EventsTest(unittest.TestCase):
    def test_only_a_schedule_once_a_day_and_a_start_by_hand_begin_it(self):
        self.assertEqual(workflow(NAME)["on"], {"schedule": [{"cron": "17 4 * * *"}], "workflow_dispatch": None})

    def test_no_workflow_listens_to_issues(self):
        # Anybody can open an issue, and that alone must start nothing.
        self.assertEqual(workflows_listening_to("issues"), [])

    def test_no_other_workflow_has_a_schedule(self):
        self.assertEqual(workflows_listening_to("schedule"), [NAME])


class JobsTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow(NAME)
        self.dates = self.workflow["jobs"]["dates"]
        self.site = self.workflow["jobs"]["site"]

    def test_the_two_jobs_do_not_wait_for_each_other(self):
        self.assertEqual(sorted(self.workflow["jobs"]), ["dates", "site"])
        for name, job in self.workflow["jobs"].items():
            for key in ("needs", "if", "continue-on-error"):
                with self.subTest(job=name, key=key):
                    self.assertNotIn(key, job)

    def test_runs_wait_for_each_other(self):
        self.assertEqual(self.workflow["concurrency"], {"group": "daily", "cancel-in-progress": "false"})
        for name, job in self.workflow["jobs"].items():
            with self.subTest(name):
                self.assertNotIn("concurrency", job)

    def test_each_job_has_only_the_rights_it_needs(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.dates["permissions"], {"contents": "read", "issues": "write"})
        self.assertEqual(self.site["permissions"],
                         {"contents": "read", "issues": "read", "pages": "write", "id-token": "write"})
        self.assertNotIn("environment", self.dates)
        self.assertNotRegex((WORKFLOWS / NAME).read_text(encoding="utf-8"), r"(?i)secrets\.|secrets:|ssh-key")

    def test_the_site_job_grants_all_that_pages_asks_for(self):
        pages = workflow("pages.yml")
        asked = [pages["permissions"], *(job["permissions"] for job in pages["jobs"].values())]
        for permissions in asked:
            for name, level in permissions.items():
                with self.subTest(name):
                    self.assertIn(self.site["permissions"].get(name), [level, "write"])

    def test_the_site_job_calls_pages_which_takes_no_input(self):
        # Without `with`, `steps` and `env` there is no place for anything of the event.
        self.assertEqual(sorted(self.site), ["permissions", "uses"])
        self.assertEqual(self.site["uses"], "./.github/workflows/pages.yml")
        called = workflow("pages.yml")["on"]
        self.assertIn("workflow_call", called)
        self.assertIsNone(called["workflow_call"])

    def test_the_present_main_is_checked_out_with_a_pinned_action(self):
        checkout, script = self.dates["steps"]
        self.assertRegex(checkout["uses"], r"^actions/checkout@[0-9a-f]{40}$")
        # Without the ref, repeating an old run would check out its old commit and script.
        self.assertEqual(checkout["with"], {"ref": "refs/heads/main", "persist-credentials": "false"})
        self.assertIs(script, self.dates["steps"][position(self.dates["steps"], "target_dates.py")])
        self.assertEqual(self.dates["timeout-minutes"], "10")
        for step in self.dates["steps"]:
            self.assertNotIn("if", step)
            self.assertNotIn("continue-on-error", step)

    def test_the_script_gets_the_token_and_the_repository(self):
        step = self.dates["steps"][position(self.dates["steps"], "target_dates.py")]
        self.assertEqual(step["env"], {"GH_TOKEN": "${{ github.token }}", "GH_REPO": "${{ github.repository }}"})


@unittest.skipUnless(shutil.which("bash"), "no bash")
class StepTest(StepCase):
    def run_step(self, code=0):
        """Run the step with a python3 that only notes its arguments. Return the exit code and the notes."""
        steps = workflow(NAME)["jobs"]["dates"]["steps"]
        python = self.temp / "python3"
        python.write_text(f'#!/bin/sh\necho "$*" >> "$CALLS"\nexit {code}\n', encoding="utf-8")
        python.chmod(0o755)
        calls = self.temp / "calls"
        calls.touch()
        done = self.script(steps[position(steps, "target_dates.py")]["run"],
                           PATH=f"{self.temp}{os.pathsep}{os.environ['PATH']}", CALLS=str(calls))
        return done.returncode, calls.read_text(encoding="utf-8").splitlines()

    def test_the_script_is_called_without_arguments_where_it_is(self):
        self.assertEqual(self.run_step(), (0, ["scripts/target_dates.py"]))
        self.assertTrue((ROOT / "scripts/target_dates.py").is_file())

    def test_a_failure_of_the_script_fails_the_step(self):
        self.assertEqual(self.run_step(code=1)[0], 1)


class GuideTest(unittest.TestCase):
    def setUp(self):
        self.guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.section = self.guide.partition("\n## Due dates\n")[2].partition("\n## ")[0]

    def test_the_guide_names_the_workflow_and_how_to_start_a_run(self):
        for wanted in ("`.github/workflows/daily.yml`", '"Target date"', "\ngh workflow run daily.yml\n"):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, self.section)
        self.assertLess(self.guide.index("\n## Due dates\n"), self.guide.index("\n## Releasing\n"))

    def test_the_guide_says_what_happens_to_a_date_set_by_hand_and_after_a_removed_due_date(self):
        text = " ".join(self.section.split())
        for wanted in ("also over a date that somebody set by hand", "The run clears nothing",
                       "After a due date is removed", "a day behind"):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, text)


if __name__ == "__main__":
    unittest.main()
