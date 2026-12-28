"""What the steps of pages.yml need and hand on, whoever started it."""

import unittest

from test_publishing import WORKFLOWS, StepCase, position, workflow


def step(job, wanted):
    steps = workflow("pages.yml")["jobs"][job]["steps"]
    return steps[position(steps, wanted)]


class BuildJobTest(unittest.TestCase):
    def setUp(self):
        self.build = workflow("pages.yml")["jobs"]["build"]
        self.steps = self.build["steps"]

    def test_every_step_runs_for_every_start(self):
        for name, job in workflow("pages.yml")["jobs"].items():
            for found in job["steps"]:
                with self.subTest(job=name, step=found.get("name", found.get("uses"))):
                    self.assertNotIn("if", found)

    def test_only_the_step_that_fetches_gets_the_token(self):
        text = (WORKFLOWS / "pages.yml").read_text(encoding="utf-8")
        self.assertEqual(text.count("github.token"), 1)
        self.assertNotRegex(text, r"secrets\.|secrets: inherit|GH_TOKEN")
        fetch = position(self.steps, "timeline.py fetch")
        self.assertEqual(self.steps[fetch]["env"], {"GITHUB_TOKEN": "${{ github.token }}"})
        # Before any package of npm runs.
        self.assertLess(fetch, position(self.steps, "ci --ignore-scripts"))
        checkout = self.steps[position(self.steps, "actions/checkout@")]
        self.assertEqual(checkout["with"]["persist-credentials"], "false")

    def test_the_data_is_fetched_before_the_build_and_no_step_sets_the_variable_itself(self):
        self.assertLess(position(self.steps, "timeline.py fetch"), position(self.steps, "run build"))
        # An empty value fails the build, so it is set only through GITHUB_ENV.
        for found in self.steps:
            self.assertNotIn("TIMELINE_DATA", found.get("env", {}))

    def test_the_site_is_built_and_checked_before_it_is_uploaded(self):
        order = [position(self.steps, wanted) for wanted in ("run build", "run check", "actions/upload-pages-artifact@")]
        self.assertEqual(order, sorted(order))

    def test_no_step_goes_on_after_an_error(self):
        for name, job in workflow("pages.yml")["jobs"].items():
            self.assertNotIn("continue-on-error", job)
            for found in job["steps"]:
                with self.subTest(job=name, step=found.get("name", found.get("uses"))):
                    self.assertNotIn("continue-on-error", found)
                    # Another shell could run without -e.
                    self.assertNotIn("shell", found)
                    self.assertNotRegex(found.get("if", ""), r"always\(|failure\(|cancelled\(")
                    self.assertNotIn("set +e", found.get("run", ""))


class CallerTest(unittest.TestCase):
    def test_the_release_grants_all_that_pages_asks_for(self):
        pages = workflow("pages.yml")
        granted = workflow("release.yml")["jobs"]["pages"]["permissions"]
        asked = [pages["permissions"], *(job["permissions"] for job in pages["jobs"].values())]
        for permissions in asked:
            for name, level in permissions.items():
                with self.subTest(name):
                    self.assertIn(granted.get(name), [level, "write"])


class FetchStepTest(StepCase):
    """timeline.py would ask GitHub, so a script in its place notes how it was called."""

    def setUp(self):
        super().setUp()
        self.run = step("build", "timeline.py fetch")["run"]
        self.environment = self.temp / "environment"
        self.environment.touch()
        self.runner = self.temp / "runner temp"
        self.runner.mkdir()

    def fetch(self, code=None):
        """Run the step in a release whose script exits with `code`, or that has no script."""
        if code is not None:
            (self.root / "scripts").mkdir()
            (self.root / "scripts/timeline.py").write_text(
                "import pathlib, sys\n"
                "pathlib.Path('called').write_text('\\n'.join(sys.argv[1:]))\n"
                f"sys.exit({code})\n", encoding="utf-8")
        return self.script(self.run, GITHUB_ENV=str(self.environment), RUNNER_TEMP=str(self.runner))

    def test_the_build_gets_the_file_that_was_fetched(self):
        done = self.fetch(0)
        self.assertEqual(done.returncode, 0, done.stderr)
        path = f"{self.runner}/timeline.json"
        self.assertEqual((self.root / "called").read_text().split("\n"), ["fetch", path])
        self.assertEqual(self.environment.read_text(), f"TIMELINE_DATA={path}\n")

    def test_a_release_without_the_script_fails_the_step(self):
        done = self.fetch()
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.environment.read_text(), "")

    def test_a_failing_fetch_fails_the_step(self):
        done = self.fetch(1)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(self.environment.read_text(), "")


if __name__ == "__main__":
    unittest.main()
