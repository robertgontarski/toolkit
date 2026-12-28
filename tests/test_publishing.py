"""What decides whether a release starts, and which release the site is published from."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import release  # noqa: E402

WORKFLOWS = ROOT / ".github/workflows"
KEY = re.compile(r"([\w./-]+):(?:\s+(.*))?$")


def parse(text):
    """Read the part of YAML that the workflows use. Comments are gone, also those inside a script."""
    lines = []
    for line in text.splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            lines.append((len(line) - len(line.lstrip()), line.strip()))
    value, rest = parse_block(lines)
    if rest:
        raise ValueError(f"cannot read {rest[0][1]!r}")
    return value


def parse_block(lines):
    indent = lines[0][0]
    if lines[0][1].startswith("- "):
        items = []
        while lines and lines[0][0] == indent and lines[0][1].startswith("- "):
            first = lines[0][1][2:]
            if KEY.match(first):
                item, lines = parse_block([(indent + 2, first)] + lines[1:])
            else:
                item, lines = scalar(first), lines[1:]
            items.append(item)
        return items, lines

    found = {}
    while lines and lines[0][0] == indent and not lines[0][1].startswith("- "):
        match = KEY.match(lines[0][1])
        if not match or match.group(1) in found:
            raise ValueError(f"cannot read {lines[0][1]!r}")
        key, value = match.group(1), re.sub(r"(^|\s+)#.*", "", match.group(2) or "")
        lines = lines[1:]
        if value == "|":
            size = next((i for i, line in enumerate(lines) if line[0] <= indent), len(lines))
            found[key], lines = "\n".join(line for _, line in lines[:size]), lines[size:]
        elif value:
            found[key] = scalar(value)
        elif lines and lines[0][0] > indent:
            found[key], lines = parse_block(lines)
        else:
            found[key] = None
    return found, lines


def scalar(value):
    if value.startswith("[") and value.endswith("]"):
        return [scalar(item.strip()) for item in value[1:-1].split(",")]
    quoted = re.fullmatch(r"""(["'])(.*)\1""", value)
    return quoted.group(2) if quoted else value


def workflow(name):
    return parse((WORKFLOWS / name).read_text(encoding="utf-8"))


def position(steps, wanted):
    """Return where the only step stands that runs or uses this."""
    found = [i for i, step in enumerate(steps) if wanted in step.get("run", "") or wanted in step.get("uses", "")]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} steps with {wanted!r}")
    return found[0]


def evaluate(expression, bump="", ref="refs/heads/main", dry_run=None):
    """Work out an expression of release.yml. For the event milestone every input is empty, so dry_run is None."""
    expression = re.fullmatch(r"(?:\$\{\{)?(.*?)(?:\}\})?", expression).group(1)
    values = {"needs.start.outputs.bump": bump, "github.ref": ref, "inputs.dry_run": dry_run,
              "secrets.RELEASE_DEPLOY_KEY": "key"}
    for name, value in values.items():
        expression = expression.replace(name, repr(value))
    code = re.sub(r"!(?!=)", " not ", expression).replace("&&", " and ").replace("||", " or ")
    return eval(code.strip(), {"__builtins__": {}})


def jobs_that_run(bump, ref="refs/heads/main", dry_run=None, failed=None):
    """Return the jobs of release.yml that run, when `start` hands on this bump and the job `failed` fails."""
    results = {}
    for name, job in workflow("release.yml")["jobs"].items():
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        condition = job.get("if")
        # A condition without a status function also asks for the success of every job that this one needs, and the
        # output of a job that is not needed is empty.
        if all(results[need] == "success" for need in needs) and (
                not condition or evaluate(condition, bump if "start" in needs else "", ref, dry_run)):
            results[name] = "failure" if name == failed else "success"
        else:
            results[name] = "skipped"
    return [name for name, result in results.items() if result != "skipped"]


class StepCase(unittest.TestCase):
    """A directory in which the script of a step runs."""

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


class ReaderTest(unittest.TestCase):
    """The tests below are worth nothing when the reader sees what GitHub does not."""

    def test_what_is_commented_out_is_gone(self):
        text = "jobs:\n  # old:\n  #   needs: a\n  new:\n    needs: [a, b] # why\n    run: |\n      # one\n      two\n"
        self.assertEqual(parse(text), {"jobs": {"new": {"needs": ["a", "b"], "run": "two"}}})

    def test_a_key_belongs_to_its_step(self):
        text = "steps:\n  - uses: a\n    with:\n      ref: x\n\n  - name: b\n    if: c\nother: d\n"
        steps = [{"uses": "a", "with": {"ref": "x"}}, {"name": "b", "if": "c"}]
        self.assertEqual(parse(text), {"steps": steps, "other": "d"})


class WorkflowsTest(unittest.TestCase):
    def test_every_action_is_pinned_to_a_commit_with_its_version(self):
        pins = {}
        for path in sorted(WORKFLOWS.glob("*.yml")):
            for line in path.read_text(encoding="utf-8").splitlines():
                used = re.match(r"\s*(?:- )?uses:\s*(.*)", line)
                if not used or used.group(1).startswith("./"):
                    continue
                with self.subTest(file=path.name, uses=used.group(1)):
                    self.assertRegex(used.group(1), r"^[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
                    action, pin = used.group(1).split("@")
                    self.assertEqual(pins.setdefault(action, pin), pin, "two versions of one action")
        self.assertIn("actions/deploy-pages", pins)

    def test_no_script_holds_an_expression(self):
        for path in sorted(WORKFLOWS.glob("*.yml")):
            for name, job in workflow(path.name)["jobs"].items():
                for step in job.get("steps", []):
                    with self.subTest(file=path.name, job=name, step=step.get("name")):
                        self.assertNotIn("${{", step.get("run", ""))


class CiTest(unittest.TestCase):
    def setUp(self):
        self.jobs = workflow("ci.yml")["jobs"]

    def test_check_needs_every_other_job(self):
        check = self.jobs["check"]
        self.assertEqual(sorted(check["needs"]), sorted(set(self.jobs) - {"check"}))
        self.assertEqual(check["if"], "always()")
        step = check["steps"][0]
        self.assertEqual(step["env"], {"RESULTS": "${{ join(needs.*.result, ' ') }}"})
        for results, code in (["success"] * len(check["needs"]), 0), (["success"] * (len(check["needs"]) - 1), 1):
            done = subprocess.run(["bash", "-ec", step["run"]], env={**os.environ, "RESULTS": " ".join(results)},
                                  capture_output=True)
            self.assertEqual(done.returncode, code, results)

    def test_the_site_is_built_and_tried_in_a_browser(self):
        site = self.jobs["site"]
        self.assertNotIn("if", site)
        steps = site["steps"]
        order = [position(steps, wanted) for wanted in (
            "actions/checkout@", "actions/setup-python@", "actions/setup-node@", "ci --ignore-scripts",
            "playwright install --with-deps --only-shell chromium", "run build", "run check", "npm --prefix site test",
        )]
        self.assertEqual(order, sorted(order))
        for step in steps:
            self.assertNotIn("if", step)
            self.assertNotIn("continue-on-error", step)


class ReleaseWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.jobs = workflow("release.yml")["jobs"]

    def test_a_release_publishes_the_site_after_it(self):
        self.assertEqual(self.jobs["pages"], {
            "needs": "release",
            "if": "${{ !inputs.dry_run }}",
            "permissions": {"contents": "read", "issues": "read", "pages": "write", "id-token": "write"},
            "uses": "./.github/workflows/pages.yml",
        })

    def test_the_release_does_not_depend_on_the_site(self):
        self.assertEqual(self.jobs["release"]["needs"], ["start", "ci"])
        self.assertNotRegex(repr(self.jobs["release"]["steps"]), r"(?i)pages|deploy-")

    def test_nothing_follows_without_a_bump(self):
        self.assertEqual(jobs_that_run(bump=""), ["start"])
        self.assertEqual(jobs_that_run(bump="patch", failed="start"), ["start"])
        # A status function would let a job run after a job before it failed or was skipped.
        for name, job in self.jobs.items():
            with self.subTest(name):
                self.assertNotRegex(job.get("if", ""), r"(always|success|failure|cancelled)\(")

    def test_every_job_waits_for_the_one_before(self):
        self.assertEqual(jobs_that_run(bump="minor"), ["start", "ci", "release", "pages"])
        self.assertEqual(jobs_that_run(bump="minor", failed="ci"), ["start", "ci"])
        self.assertEqual(jobs_that_run(bump="minor", failed="release"), ["start", "ci", "release"])

    def test_the_bump_of_start_is_released(self):
        steps = self.jobs["release"]["steps"]
        bump = steps[position(steps, "release.py bump")]
        self.assertEqual(bump["env"], {"BUMP": "${{ needs.start.outputs.bump }}"})

    def test_nothing_is_released_outside_of_main(self):
        self.assertEqual(jobs_that_run(bump="patch", ref="refs/heads/feature", dry_run=False), ["start", "ci"])

    def test_a_milestone_is_a_real_release_and_only_a_dry_run_is_none(self):
        # For a milestone there are no inputs, which has to count as no dry run.
        steps = self.jobs["release"]["steps"]
        key = steps[position(steps, "actions/checkout@")]["with"]["ssh-key"]
        pushes = steps[position(steps, "git push")]
        announces = steps[position(steps, "gh release create")]
        for dry_run, real in ((None, True), (False, True), (True, False)):
            with self.subTest(dry_run=dry_run):
                for step in pushes, announces:
                    self.assertEqual(bool(evaluate(step["if"], dry_run=dry_run)), real)
                self.assertEqual(evaluate(key, dry_run=dry_run), "key" if real else "")
                self.assertEqual("pages" in jobs_that_run(bump="patch", dry_run=dry_run), real)


class MilestoneTest(StepCase):
    """Closing a milestone starts a release, so every doubt has to end without one."""

    def setUp(self):
        super().setUp()
        self.workflow = workflow("release.yml")
        self.jobs = self.workflow["jobs"]
        # The repository after 0.9.0, with an entry that waits.
        for directory in "scripts", ".claude-plugin", "plugins/demo/.claude-plugin":
            (self.root / directory).mkdir(parents=True)
        shutil.copy(ROOT / "scripts/release.py", self.root / "scripts/release.py")
        source = {"source": "git-subdir", "url": "https://example.com/demo.git", "path": "plugins/demo",
                  "ref": "v0.9.0"}
        entry = {"name": "demo", "source": source, "description": "Demo.", "version": "0.9.0"}
        release.write_json(self.root / release.MARKETPLACE, {"plugins": [entry]})
        self.write_manifest("0.9.0")
        (self.root / release.CHANGELOG).write_text(
            "## [Unreleased]\n\n### Added\n\n- Something.\n\n## [0.9.0] - 2026-01-02\n\n"
            "## [0.8.0] - 2026-01-01\n\n[Unreleased]: https://example.com/compare/v0.9.0...HEAD\n", encoding="utf-8")

    def write_manifest(self, version):
        release.write_json(self.root / "plugins/demo/.claude-plugin/plugin.json", {
            "name": "demo", "version": version, "description": "Demo.", "repository": "https://example.com/demo"})

    def run_start(self, event="milestone", bump="", title="", still_open=""):
        """Run the script of `start` as GitHub does. Return its code, its output and what it hands on."""
        steps = self.jobs["start"]["steps"]
        script = steps[position(steps, "release.py part")]["run"]
        self.output.write_text("", encoding="utf-8")
        before = sorted(self.root.rglob("*"))
        done = self.script(script, EVENT=event, BUMP=bump, TITLE=title, OPEN=still_open)
        self.assertEqual(sorted(self.root.rglob("*")), before, "the script left something behind")
        return done.returncode, done.stdout + done.stderr, self.output.read_text(encoding="utf-8")

    def close(self, title, still_open="0"):
        return self.run_start(title=title, still_open=still_open)

    def test_closing_a_milestone_starts_the_release_itself(self):
        self.assertEqual(self.workflow["on"].get("milestone"), {"types": ["closed"]})
        self.assertEqual(sorted(self.workflow["on"]), ["milestone", "workflow_dispatch"])
        code, output, handed_on = self.close("0.10.0")
        self.assertEqual((code, handed_on), (0, "bump=minor\n"), output)
        self.assertEqual(jobs_that_run(bump="minor"), ["start", "ci", "release", "pages"])
        self.assertNotIn("gh workflow run", (WORKFLOWS / "release.yml").read_text(encoding="utf-8"))

    def test_no_other_workflow_listens_to_milestones(self):
        # A second one would start a release of its own for the same milestone.
        listening = [path.name for path in sorted(WORKFLOWS.glob("*.yml")) if "milestone" in workflow(path.name)["on"]]
        self.assertEqual(listening, ["release.yml"])

    def test_a_start_by_hand_keeps_its_inputs(self):
        inputs = self.workflow["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual(sorted(inputs), ["bump", "dry_run"])
        self.assertEqual((inputs["bump"]["type"], inputs["bump"]["options"]), ("choice", ["patch", "minor", "major"]))
        self.assertEqual(inputs["dry_run"]["default"], "false")

    def test_runs_wait_for_each_other(self):
        # Every closed milestone enters the group, and without the queue a new run drops the one that waits.
        self.assertEqual(self.workflow["concurrency"],
                         {"group": "release", "cancel-in-progress": "false", "queue": "max"})
        for name, job in self.jobs.items():
            with self.subTest(name):
                self.assertNotIn("concurrency", job)

    def test_start_may_read_and_nothing_else(self):
        start = self.jobs["start"]
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(start["permissions"], {"contents": "read"})
        for key in "environment", "needs", "if":
            with self.subTest(key=key):
                self.assertNotIn(key, start)
        self.assertNotRegex(repr(start), r"(?i)secrets|github\.token|GH_TOKEN|ssh-key")
        # Only the release reads a secret, and no job may start a workflow.
        self.assertEqual([name for name, job in self.jobs.items() if "secrets" in repr(job)], ["release"])
        for name, job in self.jobs.items():
            with self.subTest(job=name):
                self.assertNotIn("actions", job.get("permissions", {}))

    def test_the_present_main_is_checked_out(self):
        checkout, script = self.jobs["start"]["steps"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual(checkout["with"], {"ref": "refs/heads/main", "persist-credentials": "false"})
        self.assertIn("release.py part", script["run"])
        # A run that is repeated would see the version from before the release.
        self.assertNotIn("github.sha", repr(self.jobs["start"]))

    def test_the_tests_and_the_release_work_on_the_commit_of_the_event(self):
        # So what is released is what was tested. When main moved in between, the push is refused.
        self.assertNotIn("with", self.jobs["ci"])
        steps = self.jobs["release"]["steps"]
        self.assertNotIn("ref", steps[position(steps, "actions/checkout@")]["with"])

    def test_the_script_gets_its_values_from_the_event(self):
        start = self.jobs["start"]
        script = start["steps"][position(start["steps"], "release.py part")]
        self.assertEqual(script["env"], {
            "EVENT": "${{ github.event_name }}",
            "BUMP": "${{ inputs.bump }}",
            "TITLE": "${{ github.event.milestone.title }}",
            "OPEN": "${{ github.event.milestone.open_issues }}",
        })
        self.assertEqual(start["outputs"], {"bump": "${{ steps.%s.outputs.bump }}" % script["id"]})
        for step in start["steps"]:
            self.assertNotIn("if", step)
            self.assertNotIn("continue-on-error", step)

    def test_the_next_version_is_released(self):
        for title, bump in (("0.9.1", "patch"), ("0.10.0", "minor"), ("1.0.0", "major")):
            with self.subTest(title=title):
                code, output, handed_on = self.close(title)
                self.assertEqual((code, handed_on), (0, f"bump={bump}\n"), output)

    def test_a_released_version_is_left_alone(self):
        for title in ("0.9.0", "0.8.0"):
            for still_open in ("0", "1"):
                with self.subTest(title=title, open=still_open):
                    code, output, handed_on = self.close(title, still_open)
                    self.assertEqual((code, handed_on), (0, ""))
                    self.assertRegex(output, r"(?m)^::notice::.*" + re.escape(title))

    def test_a_title_that_is_no_version_is_left_alone(self):
        for title in ("v0.10.0", "0.10", "0.10.0.0", "0.10.0-rc.1", " 0.10.0", "Ideas", "", "0.10.0\n", "Ideas\n0.10.0",
                      "0.10.0\n::error::planted", "$(touch planted)", "`touch planted`", "--help", "*"):
            with self.subTest(title=title):
                code, output, handed_on = self.close(title)
                self.assertEqual((code, handed_on), (0, ""))
                self.assertRegex(output, r"\A::notice::[^\n]*\n\Z")
                self.assertNotIn("planted", output)

    def test_a_version_that_cannot_come_next_is_refused(self):
        for title in ("0.12.0", "0.9.2", "2.0.0", "0.10.1", "0.8.1", "0.010.0"):
            with self.subTest(title=title):
                code, output, handed_on = self.close(title)
                self.assertEqual((code, handed_on), (1, ""))
                self.assertRegex(output, r"(?m)^::error::.*" + re.escape(title) + ".* cannot follow 0.9.0")

    def test_a_broken_manifest_is_refused_with_the_whole_message(self):
        self.write_manifest("0.8.0")
        code, output, handed_on = self.close("0.10.0")
        self.assertEqual((code, handed_on), (1, ""))
        self.assertRegex(output, r"(?m)^::error::versions differ.*0\.9\.0.*0\.8\.0$")

    def test_open_work_is_refused(self):
        for still_open in ("1", "12", "", "none", "00"):
            with self.subTest(open=still_open):
                code, output, handed_on = self.close("0.10.0", still_open)
                self.assertEqual((code, handed_on), (1, ""))
                self.assertRegex(output, r"(?m)^::error::.*0\.10\.0.*open")

    def test_a_start_by_hand_hands_on_its_bump(self):
        for bump in ("patch", "minor", "major"):
            with self.subTest(bump=bump):
                code, output, handed_on = self.run_start(event="workflow_dispatch", bump=bump)
                self.assertEqual((code, handed_on), (0, f"bump={bump}\n"), output)

    def test_a_start_by_hand_with_another_word_is_refused(self):
        for bump in ("", "Patch", "patch ", "prepatch", "patches", "released", "0.10.0", "*", "patch|minor",
                     "patch\nbump=major", "$(touch planted)", "::error::planted"):
            with self.subTest(bump=bump):
                code, output, handed_on = self.run_start(event="workflow_dispatch", bump=bump)
                self.assertEqual((code, handed_on), (1, ""))
                self.assertRegex(output, r"\A::error::[^\n]*Nothing was released\.\n\Z")
                self.assertNotIn("planted", output)

    def test_nothing_but_a_bump_is_handed_on(self):
        # A script that says more than the bump, such as a warning of Python.
        (self.root / "scripts/release.py").write_text(
            "import sys\nprint('a warning', file=sys.stderr)\nprint('minor')\n", encoding="utf-8")
        code, output, handed_on = self.close("0.10.0")
        self.assertEqual((code, handed_on), (1, ""), output)


class PagesTest(StepCase):
    def setUp(self):
        super().setUp()
        self.workflow = workflow("pages.yml")
        self.build = self.workflow["jobs"]["build"]
        self.deploy = self.workflow["jobs"]["deploy"]

    def git(self, *args, date=None):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        signing = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        env = {**os.environ, "GIT_COMMITTER_DATE": date} if date else None
        done = subprocess.run(["git", "-C", str(self.root), *identity, *signing, *args], check=True,
                              capture_output=True, text=True, env=env)
        return done.stdout.strip()

    def commit(self, text):
        (self.root / "page.md").write_text(text, encoding="utf-8")
        self.git("add", "page.md")
        self.git("commit", "--message", text)
        return self.git("rev-parse", "HEAD")

    def release(self, tag, date=None):
        commit = self.commit(tag)
        self.git("tag", "--annotate", tag, "--message", tag, date=date)
        return commit

    def switch(self):
        """Run the step that switches to the release, on main. Return how it ended, HEAD and its output."""
        self.git("checkout", "main")
        self.output.write_text("", encoding="utf-8")
        done = self.script(self.build["steps"][1]["run"])
        return done, self.git("rev-parse", "HEAD"), self.output.read_text(encoding="utf-8")

    def test_only_the_newest_release_is_built(self):
        self.assertEqual(self.workflow["on"], {"workflow_call": None, "workflow_dispatch": None})
        self.assertEqual(self.build["if"], "github.ref == 'refs/heads/main'")
        steps = self.build["steps"]
        # Nothing of the repository is used before the switch: only the checkout stands in front of it.
        self.assertTrue(steps[0]["uses"].startswith("actions/checkout@"))
        self.assertEqual(sorted(steps[1]), ["id", "name", "run"])
        self.assertEqual([at for at, step in enumerate(steps) if "git checkout" in step.get("run", "")], [1])

        self.git("init", "--initial-branch=main")
        self.release("v0.9.0", date="2026-01-01T00:00:00Z")
        released = self.release("v0.10.0", date="2026-01-02T00:00:00Z")
        # 0.9.1 is tagged later than 0.10.0 and comes after it as a text, but it is the older version.
        self.git("checkout", "-b", "fix", "v0.9.0")
        self.release("v0.9.1", date="2026-01-03T00:00:00Z")
        self.git("checkout", "main")
        self.commit("not released yet")

        done, head, output = self.switch()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((head, output), (released, "tag=v0.10.0\n"))
        self.assertEqual((self.root / "page.md").read_text(encoding="utf-8"), "v0.10.0")

    def test_the_newest_release_counts_also_when_main_does_not_reach_it(self):
        self.git("init", "--initial-branch=main")
        self.release("v0.9.0")
        self.git("checkout", "-b", "side")
        released = self.release("v0.10.0")

        done, head, output = self.switch()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((head, output), (released, "tag=v0.10.0\n"))

    def test_a_newest_tag_that_is_no_release_or_missing_stops_the_build(self):
        self.git("init", "--initial-branch=main")
        main = self.commit("not released yet")
        for tags in ([], ["0.9.0"], ["v1.2"], ["v1.2.3.4"], ["v1.2.3x"], ["v0.10.0", "v0.10.0-rc.1"],
                     ["v1.2.3", "vplanted"]):
            with self.subTest(tags=tags):
                for tag in tags:
                    self.git("tag", tag)
                done, head, output = self.switch()
                if tags:
                    self.git("tag", "--delete", *tags)
                self.assertNotEqual(done.returncode, 0, done.stdout)
                self.assertEqual((head, output), (main, ""))
                self.assertRegex(done.stdout, r"(?m)^::error::.*Nothing was published")
                self.assertNotIn("planted", done.stdout + done.stderr)

    def test_the_build_and_the_deployment_mean_the_same_newest_release(self):
        guard = self.deploy["steps"][0]["run"]
        self.git("init", "--initial-branch=main")
        self.release("v0.9.0")
        self.release("v0.10.0")
        # A tag in a folder is no release, also when it sorts above all of them.
        self.git("tag", "zz/v9.9.9")

        done, _, output = self.switch()
        self.assertEqual(done.returncode, 0, done.stderr)
        tag = output.strip().partition("=")[2]
        deployed = self.script(guard, TAG=tag, REPOSITORY=str(self.root))
        self.assertEqual(deployed.returncode, 0, deployed.stdout + deployed.stderr)

        self.git("checkout", "main")
        self.release("v0.10.1")
        deployed = self.script(guard, TAG=tag, REPOSITORY=str(self.root))
        self.assertEqual(deployed.returncode, 1, deployed.stdout + deployed.stderr)

    def test_main_and_every_tag_are_checked_out(self):
        checkout = self.build["steps"][0]
        self.assertEqual(checkout["with"],
                         {"ref": "refs/heads/main", "fetch-depth": "0", "persist-credentials": "false"})
        # The run of a release started from the commit before it.
        self.assertNotIn("github.sha", (WORKFLOWS / "pages.yml").read_text(encoding="utf-8"))

    def test_only_the_deployment_may_write(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.build["permissions"], {"contents": "read", "issues": "read"})
        self.assertEqual(self.deploy["permissions"], {"pages": "write", "id-token": "write"})
        self.assertEqual(self.deploy["environment"]["name"], "github-pages")
        self.assertEqual(self.deploy["concurrency"],
                         {"group": "pages", "cancel-in-progress": "false", "queue": "max"})

    def test_the_build_hands_on_the_tag_that_it_built(self):
        switch = self.build["steps"][1]
        self.assertEqual(self.build["outputs"], {"tag": "${{ steps.%s.outputs.tag }}" % switch["id"]})
        self.assertEqual(self.deploy["steps"][0]["env"]["TAG"], "${{ needs.build.outputs.tag }}")

    def test_only_the_newest_release_is_deployed(self):
        self.assertEqual(self.deploy["needs"], "build")
        self.assertNotIn("if", self.deploy)
        guard, *rest = self.deploy["steps"]
        self.assertNotIn("if", guard)
        self.assertNotIn("continue-on-error", guard)
        self.assertIn("git ls-remote --tags --refs --sort=-v:refname", guard["run"])
        self.assertEqual(position(rest, "actions/deploy-pages@"), len(rest) - 1)
        self.assertNotIn("if", rest[-1])

        tags = "1\trefs/tags/v1.10.0\n2\trefs/tags/v1.9.0\n"
        for tag, answer, deployed in (
            ("v1.10.0", tags, True), ("v1.9.0", tags, False), ("v1.1", tags, False), ("", tags, False),
            ("v1.10.0", "", False), ("", "", False), ("v1.10.0", None, False),
            # An answer that cannot be read, also when it names what was built.
            ("v1.10.0", "<html>planted</html>\n", False),
            ("vplanted", "1\trefs/tags/vplanted\n", False),
            ("v1.10.0-rc.1", "1\trefs/tags/v1.10.0-rc.1\n", False),
        ):
            with self.subTest(tag=tag, answer=answer):
                done = self.run_guard(guard["run"], tag, answer)
                self.assertEqual(done.returncode == 0, deployed, done.stdout + done.stderr)
                self.assertNotIn("planted", done.stdout + done.stderr)

    def run_guard(self, script, tag, answer):
        """Run the script with a git that names these tags, or fails."""
        git = self.temp / "git"
        git.write_text("#!/bin/sh\n" + ("exit 128\n" if answer is None else f"cat <<'END'\n{answer}END\n"))
        git.chmod(0o755)
        return self.script(script, PATH=f"{self.temp}:{os.environ['PATH']}", TAG=tag,
                           REPOSITORY="https://example.com/r")


class DependabotTest(unittest.TestCase):
    def test_the_packages_of_the_site_are_updated(self):
        entries = parse((ROOT / ".github/dependabot.yml").read_text(encoding="utf-8"))["updates"]
        self.assertEqual([entry["package-ecosystem"] for entry in entries], ["github-actions", "npm"])
        npm = entries[1]
        self.assertEqual((npm["directory"], npm["schedule"]), ("/site", {"interval": "monthly"}))
        self.assertEqual([group["patterns"] for group in npm["groups"].values()], [["*"]])
        self.assertEqual(npm["commit-message"], {"prefix": "chore"})
        self.assertEqual(npm["ignore"], [
            {"dependency-name": "typescript", "update-types": ["version-update:semver-major"]},
        ])


if __name__ == "__main__":
    unittest.main()
