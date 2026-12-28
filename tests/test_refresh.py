"""What a refresh of the site builds and publishes, and what the steps with real data hand on."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import FakeServer
from test_publishing import WORKFLOWS, evaluate, position, workflow

ROOT = Path(__file__).resolve().parent.parent
REFRESH = "what is online"
ONLINE = "https://robertgontarski.github.io/toolkit/build.json"
# A line that starts so is a command in the log of a workflow.
MARKER = "::error::from-the-site"
# Stands in for curl: notes how it was called and answers as the test says.
CURL = """#!/bin/sh
printf '%s\\n' "$@" >> "$CALLS"
while [ $# -gt 0 ]; do
  if [ "$1" = --output ]; then
    cp "$BODY" "$2"
  fi
  shift
done
printf '%s 0.100000' "$STATUS"
exit "$CODE"
"""


def step(job, wanted):
    steps = workflow("pages.yml")["jobs"][job]["steps"]
    return steps[position(steps, wanted)]


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "repository"
        self.root.mkdir()
        self.output = self.temp / "output"
        self.output.touch()

    def script(self, run, **env):
        """Run a script as GitHub does, without the settings of this machine for git or a proxy."""
        base = {"PATH": os.environ["PATH"], "HOME": str(self.temp), "GIT_CONFIG_NOSYSTEM": "1",
                "GITHUB_OUTPUT": str(self.output)}
        return subprocess.run(["bash", "-ec", run], cwd=self.root, env={**base, **env}, capture_output=True,
                              text=True, timeout=60)

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        signing = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        done = subprocess.run(["git", "-C", str(self.root), *identity, *signing, *args], check=True,
                              capture_output=True, text=True)
        return done.stdout.strip()

    def commit(self, message):
        self.git("commit", "--allow-empty", "--message", message)
        return self.git("rev-parse", "HEAD")


class BuildJobTest(unittest.TestCase):
    def setUp(self):
        self.build = workflow("pages.yml")["jobs"]["build"]
        self.steps = self.build["steps"]

    def test_each_start_runs_its_own_steps_before_the_build(self):
        conditional = {
            "refusal": position(self.steps, "release.py publishable"),
            "newest release": position(self.steps, 'git checkout --detach "refs/tags/$tag"'),
            "what is online": position(self.steps, "scripts/site_source.py"),
        }
        for tag, source, runs in (
            ("", "main", ["refusal"]),
            ("", "", ["refusal"]),
            ("", "newest release", ["newest release"]),
            ("", REFRESH, ["what is online"]),
            ("v1.2.3", "", []),
        ):
            with self.subTest(tag=tag, source=source):
                found = [name for name, at in conditional.items()
                         if evaluate(self.steps[at]["if"], tag=tag, source=source)]
                self.assertEqual(found, runs)
        # Every other step runs for every start.
        others = [at for at, found in enumerate(self.steps) if "if" in found]
        self.assertEqual(others, sorted(conditional.values()))

    def test_a_refresh_checks_out_what_site_source_names_before_anything_of_it_is_used(self):
        switch = position(self.steps, "scripts/site_source.py")
        self.assertEqual(self.steps[switch]["run"].count('git checkout --detach "$ref"'), 1)
        for later in ("actions/setup-node@", "timeline.py fetch", "ci --ignore-scripts", "run build"):
            with self.subTest(later):
                self.assertLess(switch, position(self.steps, later))

    def test_build_json_is_read_where_the_site_is_served(self):
        config = (ROOT / "site/astro.config.mjs").read_text(encoding="utf-8")
        site = re.search(r"\bsite: '([^']+)'", config).group(1)
        base = re.search(r"\bbase: '([^']+)'", config).group(1)
        self.assertEqual(workflow("pages.yml")["env"], {"ONLINE": f"{site}{base}/build.json"})
        self.assertEqual(ONLINE, f"{site}{base}/build.json")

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

    def test_build_json_is_written_after_the_build_and_before_the_upload(self):
        written = position(self.steps, "site/dist/build.json")
        self.assertLess(position(self.steps, "run build"), written)
        self.assertLess(position(self.steps, "run check"), written)
        self.assertLess(written, position(self.steps, "actions/upload-pages-artifact@"))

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


class SwitchStepTest(Case):
    """The script of a refresh with the real site_source.py, against a local site."""

    def setUp(self):
        super().setUp()
        self.run = step("build", "scripts/site_source.py")["run"]
        (self.root / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/site_source.py", self.root / "scripts/site_source.py")
        self.git("init", "--initial-branch=main")
        self.old = self.commit("0.9.0")
        self.git("tag", "--annotate", "v0.9.0", "--message", "v0.9.0")
        self.released = self.commit("0.10.0")
        self.git("tag", "--annotate", "v0.10.0", "--message", "v0.10.0")
        self.correction = self.commit("correction")
        self.main = self.commit("not published yet")
        self.git("update-ref", "refs/remotes/origin/main", self.main)
        self.site = FakeServer()
        self.addCleanup(self.site.close)

    def switch(self, answer):
        self.git("checkout", "main")
        self.output.write_text("", encoding="utf-8")
        self.site.on("GET", "/build.json", answer)
        done = self.script(self.run, ONLINE=self.site.url + "/build.json")
        return done, self.git("rev-parse", "HEAD"), self.output.read_text(encoding="utf-8")

    def test_it_checks_out_the_ref_and_hands_on_what_is_online(self):
        for name, answer, head, ref, online in (
            ("a correction is kept", {"commit": self.correction, "version": "0.10.0"},
             self.correction, self.correction, self.correction),
            ("an older version", {"commit": self.old, "version": "0.9.0"},
             self.released, "refs/tags/v0.10.0", self.old),
            ("no build.json yet", (404, "not found"), self.released, "refs/tags/v0.10.0", ""),
        ):
            with self.subTest(name):
                done, found, output = self.switch(answer)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(found, head)
                self.assertEqual(output, f"ref={ref}\nonline={online}\n")

    def test_a_doubt_fails_the_step_and_nothing_is_switched(self):
        done, head, output = self.switch((500, "broken"))
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("HTTP 500", done.stderr)
        self.assertEqual((head, output), (self.main, ""))


class FetchStepTest(Case):
    """timeline.py would ask GitHub, so a script in its place notes how it was called."""

    def setUp(self):
        super().setUp()
        self.run = step("build", "timeline.py fetch")["run"]
        self.environment = self.temp / "environment"
        self.environment.touch()
        self.runner = self.temp / "runner temp"
        self.runner.mkdir()

    def fetch(self, code=None):
        """Run the step in a commit whose script exits with `code`, or that has no script."""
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

    def test_a_commit_without_the_script_is_built_without_data(self):
        done = self.fetch()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.environment.read_text(), "")
        self.assertEqual(list(self.runner.iterdir()), [])

    def test_a_failing_fetch_fails_the_step(self):
        done = self.fetch(1)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(self.environment.read_text(), "")


class BuiltStepTest(Case):
    def setUp(self):
        super().setUp()
        self.run = step("build", "site/dist/build.json")["run"]
        (self.root / "site/src/data").mkdir(parents=True)
        (self.root / "site/dist").mkdir()

    def test_build_json_names_the_commit_of_an_annotated_tag_and_the_version(self):
        (self.root / "site/src/data/hooks.json").write_text('{"version": "0.10.0"}', encoding="utf-8")
        self.git("init", "--initial-branch=main")
        released = self.commit("release")
        self.git("tag", "--annotate", "v0.10.0", "--message", "v0.10.0")
        self.commit("later")
        self.git("checkout", "--detach", "refs/tags/v0.10.0")
        self.assertNotEqual(self.git("rev-parse", "v0.10.0"), released, "the tag is not annotated")

        done = self.script(self.run)
        self.assertEqual(done.returncode, 0, done.stderr)
        written = json.loads((self.root / "site/dist/build.json").read_text(encoding="utf-8"))
        self.assertEqual(written, {"commit": released, "version": "0.10.0"})
        self.assertEqual(self.output.read_text(), "version=0.10.0\n")

    def test_a_build_without_a_version_fails_and_writes_nothing(self):
        self.git("init", "--initial-branch=main")
        self.commit("release")
        done = self.script(self.run)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.root / "site/dist/build.json").exists())


class DeployTest(Case):
    """The deployment of a refresh must not undo what was published while it was built."""

    def setUp(self):
        super().setUp()
        self.step = step("deploy", "curl")
        self.tools = self.temp / "tools"
        self.tools.mkdir()
        (self.tools / "curl").write_text(CURL, encoding="utf-8")
        (self.tools / "curl").chmod(0o755)
        self.calls = self.temp / "calls"
        self.body = self.temp / "body"
        self.commit_a, self.commit_b = "a" * 40, "b" * 40

    def deploy(self, started_with, body="", status="200", source=REFRESH, code="0"):
        self.calls.write_text("", encoding="utf-8")
        self.body.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
        return self.script(
            self.step["run"], PATH=f"{self.tools}:{os.environ['PATH']}", FROM=source, STARTED_WITH=started_with,
            ONLINE=ONLINE, RUNNER_TEMP=str(self.temp), GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1",
            CALLS=str(self.calls), BODY=str(self.body), STATUS=status, CODE=code)

    def online(self, commit):
        return {"commit": commit, "version": "0.10.0"}

    def assert_stops(self, done):
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertTrue(self.calls.read_text(), "it did not look")
        self.assertNotIn(MARKER, done.stdout + done.stderr)

    def test_it_stands_between_the_check_of_the_version_and_the_deployment(self):
        steps = workflow("pages.yml")["jobs"]["deploy"]["steps"]
        look = position(steps, "curl")
        self.assertLess(position(steps, "git ls-remote"), look)
        self.assertLess(look, position(steps, "actions/deploy-pages@"))
        self.assertEqual(self.step["env"], {
            "FROM": "${{ inputs.from }}",
            "STARTED_WITH": "${{ needs.build.outputs.online }}",
        })
        self.assertNotIn("if", self.step)

    def test_a_refresh_goes_on_when_the_commit_online_is_still_the_same(self):
        done = self.deploy(self.commit_a, self.online(self.commit_a))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_refresh_goes_on_when_there_was_and_is_no_build_json(self):
        done = self.deploy("", "<html>not found</html>", status="404")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_a_refresh_stops_when_something_else_is_online(self):
        for name, started_with, body, status in (
            ("another commit", self.commit_a, self.online(self.commit_b), "200"),
            ("published for the first time", "", self.online(self.commit_b), "200"),
            ("build.json is gone", self.commit_a, "", "404"),
        ):
            with self.subTest(name):
                done = self.deploy(started_with, body, status)
                self.assert_stops(done)
                self.assertRegex(done.stdout, r"(?m)^::error::.*Nothing was published")

    def test_a_refresh_stops_when_it_cannot_tell_what_is_online(self):
        for name, body, status, code in (
            ("forbidden", "", "403", "0"),
            ("an error of the server", self.online(self.commit_a), "500", "0"),
            ("an unknown redirect", "", "302", "0"),
            ("no answer in time", "", "000", "28"),
            ("an answer cut short", self.online(self.commit_a), "200", "18"),
            ("no JSON", f"<html>{MARKER}", "200", "0"),
            ("an empty answer", "", "200", "0"),
            ("no commit", {"version": "0.10.0"}, "200", "0"),
            ("an empty commit", {"commit": "", "version": "0.10.0"}, "200", "0"),
            ("a null", {"commit": None}, "200", "0"),
            ("a short commit", {"commit": "a" * 39}, "200", "0"),
            ("a long commit", {"commit": "a" * 41}, "200", "0"),
            ("a command of the log", {"commit": MARKER}, "200", "0"),
        ):
            # Also without a commit from the start: an answer that says nothing is not the same as no build.json.
            for started_with in (self.commit_a, ""):
                with self.subTest(name, started_with=started_with):
                    self.assert_stops(self.deploy(started_with, body, status, code=code))

    def test_the_other_starts_go_on_and_do_not_look(self):
        for source in ("", "main", "newest release"):
            with self.subTest(source=source):
                done = self.deploy("", self.online(self.commit_b), source=source)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(self.calls.read_text(), "")

    def test_it_asks_with_a_new_query_string_and_a_time_limit(self):
        asked = []
        for _ in range(3):
            self.deploy(self.commit_a, self.online(self.commit_a))
            arguments = self.calls.read_text().splitlines()
            self.assertEqual(arguments[arguments.index("--max-time") + 1], "30")
            self.assertEqual(arguments[arguments.index("--write-out") + 1], "%{http_code} %{time_total}")
            self.assertIn("--location", arguments)
            url, = [argument for argument in arguments if argument.startswith("https://")]
            self.assertTrue(url.startswith(f"{ONLINE}?t="), url)
            asked.append(url)
        # The same address could be answered from the cache of GitHub Pages.
        self.assertGreater(len(set(asked)), 1)


if __name__ == "__main__":
    unittest.main()
