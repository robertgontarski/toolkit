"""What decides whether a release starts, and whether and from which commit the site is published."""

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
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


def evaluate(expression, tag="", source=""):
    """Work out an expression of GitHub that uses only the inputs of pages.yml."""
    expression = re.sub(r"^\$\{\{(.*)\}\}$", r"\1", expression).strip()
    code = re.sub(r"!(?!=)", " not ", expression).replace("&&", " and ").replace("||", " or ")
    code = code.replace("inputs.from", "inputs.source").strip()
    names = {"inputs": types.SimpleNamespace(tag=tag, source=source), "format": lambda text, *args: text.format(*args)}
    return eval(code, {"__builtins__": {}}, names)


def position(steps, wanted):
    """Return where the only step stands that runs or uses this."""
    found = [i for i, step in enumerate(steps) if wanted in step.get("run", "") or wanted in step.get("uses", "")]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} steps with {wanted!r}")
    return found[0]


class PublishableTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write("plugins/demo/skill.md", "one\n")
        self.write("plugins/demo/other.md", "two\n")
        self.git("init", "--initial-branch=main")
        self.commit()
        self.git("tag", "--annotate", "v1.2.3", "--message", "v1.2.3")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        signing = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        subprocess.run(["git", "-C", str(self.root), *identity, *signing, *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--message", "change")

    def publishable(self, tag="v1.2.3"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = release.main(["--root", str(self.root), "publishable", tag])
        return code, err.getvalue()

    def assert_refused(self, tag="v1.2.3"):
        code, message = self.publishable(tag)
        self.assertEqual(code, 1)
        self.assertIn(tag, message)

    def test_the_tagged_commit_passes(self):
        self.assertEqual(self.publishable(), (0, ""))

    def test_a_change_outside_the_plugins_passes(self):
        self.write("site/page.md", "new\n")
        self.write("plugins.md", "not in the directory\n")
        self.commit()
        self.assertEqual(self.publishable(), (0, ""))

    def test_a_changed_file_is_refused(self):
        self.write("plugins/demo/skill.md", "changed\n")
        self.commit()
        self.assert_refused()

    def test_a_new_file_is_refused(self):
        self.write("plugins/new/skill.md", "new\n")
        self.commit()
        self.assert_refused()

    def test_a_deleted_file_is_refused(self):
        (self.root / "plugins/demo/other.md").unlink()
        self.commit()
        self.assert_refused()

    def test_a_change_that_was_taken_back_passes(self):
        self.write("plugins/demo/skill.md", "changed\n")
        self.commit()
        self.write("plugins/demo/skill.md", "one\n")
        self.commit()
        self.assertEqual(self.publishable(), (0, ""))

    def test_an_unknown_tag_is_refused(self):
        self.assert_refused("v9.9.9")

    def test_a_branch_is_no_tag(self):
        self.git("branch", "v2.0.0")
        self.assert_refused("v2.0.0")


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

    def test_a_release_publishes_the_site_of_its_tag(self):
        self.assertEqual(self.jobs["release"]["outputs"], {"version": "${{ steps.bump.outputs.version }}"})
        self.assertEqual(self.jobs["pages"], {
            "needs": "release",
            "if": "${{ !inputs.dry_run }}",
            "permissions": {"contents": "read", "issues": "read", "pages": "write", "id-token": "write"},
            "uses": "./.github/workflows/pages.yml",
            "with": {"tag": "v${{ needs.release.outputs.version }}"},
        })

    def test_the_release_does_not_depend_on_the_site(self):
        self.assertEqual(self.jobs["release"]["needs"], "ci")
        self.assertNotRegex(repr(self.jobs["release"]["steps"]), r"(?i)pages|deploy-")


class MilestoneTest(unittest.TestCase):
    """Closing a milestone starts a release, so every doubt has to end without one."""

    def setUp(self):
        self.workflow = workflow("milestone.yml")
        self.job = self.workflow["jobs"]["release"]
        self.step = self.job["steps"][position(self.job["steps"], "gh workflow run")]

    def test_only_closing_a_milestone_starts_it(self):
        self.assertEqual(self.workflow["on"], {"milestone": {"types": ["closed"]}})

    def test_it_may_start_a_workflow_and_nothing_else(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(list(self.workflow["jobs"]), ["release"])
        self.assertEqual(self.job["permissions"], {"contents": "read", "actions": "write"})
        self.assertNotIn("environment", self.job)
        text = (WORKFLOWS / "milestone.yml").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?i)secrets\.|ssh-key")

    def test_the_present_main_is_checked_out(self):
        checkout, script = self.job["steps"]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual(checkout["with"], {"ref": "refs/heads/main", "persist-credentials": "false"})
        self.assertIs(script, self.step)
        # A run that is repeated would see the version from before the release.
        self.assertNotIn("github.sha", (WORKFLOWS / "milestone.yml").read_text(encoding="utf-8"))

    def test_the_script_gets_its_values_from_the_event(self):
        self.assertEqual(self.step["env"], {
            "GH_TOKEN": "${{ github.token }}",
            "GH_REPO": "${{ github.repository }}",
            "TITLE": "${{ github.event.milestone.title }}",
            "OPEN": "${{ github.event.milestone.open_issues }}",
        })
        for step in self.job["steps"]:
            self.assertNotIn("if", step)
            self.assertNotIn("continue-on-error", step)

    def test_the_release_workflow_accepts_what_is_sent(self):
        inputs = workflow("release.yml")["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual((inputs["bump"]["type"], inputs["bump"]["options"]), ("choice", ["patch", "minor", "major"]))
        self.assertEqual(inputs["dry_run"]["default"], "false")

    def test_the_next_version_is_released(self):
        for title, bump in (("0.9.1", "patch"), ("0.10.0", "minor"), ("1.0.0", "major")):
            with self.subTest(title=title):
                code, _, calls = self.close(title)
                self.assertEqual(code, 0)
                self.assertEqual(calls, ["workflow", "run", "release.yml", "--ref", "main", "--raw-field", f"bump={bump}"])

    def test_a_released_version_is_left_alone(self):
        for title in ("0.9.0", "0.8.0"):
            for still_open in ("0", "1"):
                with self.subTest(title=title, open=still_open):
                    code, output, calls = self.close(title, still_open)
                    self.assertEqual((code, calls), (0, []))
                    self.assertRegex(output, r"(?m)^::notice::.*" + re.escape(title))

    def test_a_title_that_is_no_version_is_left_alone(self):
        for title in ("v0.10.0", "0.10", "0.10.0.0", "0.10.0-rc.1", " 0.10.0", "Ideas", "", "0.10.0\n", "Ideas\n0.10.0",
                      "0.10.0\n::error::planted", "$(touch planted)", "`touch planted`", "--help", "*"):
            with self.subTest(title=title):
                code, output, calls = self.close(title)
                self.assertEqual((code, calls), (0, []))
                self.assertRegex(output, r"\A::notice::[^\n]*\n\Z")
                self.assertNotIn("planted", output)

    def test_a_version_that_cannot_come_next_is_refused(self):
        for title in ("0.12.0", "0.9.2", "2.0.0", "0.10.1", "0.8.1", "0.010.0"):
            with self.subTest(title=title):
                code, output, calls = self.close(title)
                self.assertEqual((code, calls), (1, []))
                self.assertRegex(output, r"(?m)^::error::.*" + re.escape(title) + ".* cannot follow 0.9.0")

    def test_a_broken_manifest_is_refused_with_the_whole_message(self):
        code, output, calls = self.close("0.10.0", plugin="0.8.0")
        self.assertEqual((code, calls), (1, []))
        self.assertRegex(output, r"(?m)^::error::versions differ.*0\.9\.0.*0\.8\.0$")

    def test_open_work_is_refused(self):
        for still_open in ("1", "12", "", "none", "00"):
            with self.subTest(open=still_open):
                code, output, calls = self.close("0.10.0", still_open)
                self.assertEqual((code, calls), (1, []))
                self.assertRegex(output, r"(?m)^::error::.*0\.10\.0.*open")

    def test_a_release_that_cannot_be_started_fails_the_run(self):
        code, _, calls = self.close("0.10.0", gh_code=1)
        self.assertNotEqual(code, 0)
        self.assertEqual(calls[:3], ["workflow", "run", "release.yml"])

    def close(self, title, still_open="0", gh_code=0, plugin="0.9.0"):
        """Run the script as GitHub does after 0.9.0. Return its code, its output and what gh was called with."""
        with tempfile.TemporaryDirectory() as directory:
            root, tools = Path(directory) / "repository", Path(directory) / "tools"
            for path in (root / "scripts", root / ".claude-plugin", root / "plugins/demo/.claude-plugin", tools):
                path.mkdir(parents=True)
            shutil.copy(ROOT / "scripts/release.py", root / "scripts/release.py")
            entry = {"name": "demo", "source": "./plugins/demo", "version": "0.9.0"}
            release.write_json(root / release.MARKETPLACE, {"plugins": [entry]})
            release.write_json(root / "plugins/demo/.claude-plugin/plugin.json", {"name": "demo", "version": plugin})
            (root / release.CHANGELOG).write_text(
                "## [Unreleased]\n\n### Added\n\n- Something.\n\n## [0.9.0] - 2026-01-02\n\n## [0.8.0] - 2026-01-01\n\n"
                "[Unreleased]: https://example.com/compare/v0.9.0...HEAD\n", encoding="utf-8")
            before = sorted(root.rglob("*"))

            calls = Path(directory) / "calls"
            calls.touch()
            gh = tools / "gh"
            gh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" >> "$CALLS"\nexit {gh_code}\n', encoding="utf-8")
            gh.chmod(0o755)
            env = {"PATH": f"{tools}:{os.environ['PATH']}", "CALLS": str(calls), "TITLE": title, "OPEN": still_open}
            done = subprocess.run(["bash", "-ec", self.step["run"]], cwd=root, env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual(sorted(root.rglob("*")), before, "the script left something behind")
            return done.returncode, done.stdout, calls.read_text(encoding="utf-8").splitlines()


class PagesTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow("pages.yml")
        self.build = self.workflow["jobs"]["build"]
        self.deploy = self.workflow["jobs"]["deploy"]

    def test_two_ways_in(self):
        ways = self.workflow["on"]
        self.assertEqual(sorted(ways), ["workflow_call", "workflow_dispatch"])
        tag = ways["workflow_call"]["inputs"]["tag"]
        self.assertEqual((tag["type"], tag["required"]), ("string", "false"))
        called = ways["workflow_call"]["inputs"]["from"]
        self.assertEqual((called["type"], called["required"]), ("string", "false"))
        self.assertEqual(sorted(ways["workflow_call"]["inputs"]), ["from", "tag"])
        source = ways["workflow_dispatch"]["inputs"]["from"]
        self.assertEqual((source["options"], source["default"]), (["main", "newest release", "what is online"], "main"))
        self.assertEqual(self.build["if"], "github.ref == 'refs/heads/main'")

    def test_main_is_refused_before_the_site_is_built(self):
        steps = self.build["steps"]
        guard = position(steps, "release.py publishable")
        self.assertLess(position(steps, "actions/checkout@"), guard)
        self.assertLess(guard, position(steps, "run build"))
        self.assertNotIn("continue-on-error", steps[guard])
        self.assertIn("git describe --tags --abbrev=0 --match 'v*'", steps[guard]["run"])

        condition = steps[guard]["if"]
        self.assertTrue(evaluate(condition, source="main"))
        self.assertTrue(evaluate(condition, source=""), "started without the input")
        self.assertFalse(evaluate(condition, source="newest release"))
        self.assertFalse(evaluate(condition, source="what is online"))
        self.assertFalse(evaluate(condition, tag="v1.2.3"))

    def test_the_newest_release_is_checked_out_before_the_site_is_built(self):
        steps = self.build["steps"]
        # The other step with a checkout is the one of a refresh, see test_refresh.py.
        self.assertEqual(sum("git checkout" in step.get("run", "") for step in steps), 2)
        switch = position(steps, 'git checkout --detach "refs/tags/$tag"')
        self.assertLess(switch, position(steps, "actions/setup-node@"))
        self.assertIn("git describe --tags --abbrev=0 --match 'v*'", steps[switch]["run"])
        condition = steps[switch]["if"]
        self.assertTrue(evaluate(condition, source="newest release"))
        self.assertFalse(evaluate(condition, source="main"))
        self.assertFalse(evaluate(condition, source="what is online"))
        self.assertFalse(evaluate(condition, tag="v1.2.3"))

    def test_a_call_with_a_tag_builds_that_tag(self):
        checkout = self.build["steps"][0]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["fetch-depth"], "0")
        self.assertEqual(checkout["with"]["persist-credentials"], "false")
        # A refresh needs main, its tags and origin/main before it switches.
        self.assertEqual(evaluate(checkout["with"]["ref"], source="what is online"), "refs/heads/main")
        self.assertEqual(evaluate(checkout["with"]["ref"], tag="v1.2.3"), "refs/tags/v1.2.3")
        self.assertEqual(evaluate(checkout["with"]["ref"], source="main"), "refs/heads/main")
        # The run of a release started from the commit before it.
        self.assertNotIn("github.sha", (WORKFLOWS / "pages.yml").read_text(encoding="utf-8"))

    def test_only_the_deployment_may_write(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.build["permissions"], {"contents": "read", "issues": "read"})
        self.assertEqual(self.deploy["permissions"], {"pages": "write", "id-token": "write"})
        self.assertEqual(self.deploy["environment"]["name"], "github-pages")
        self.assertEqual(self.deploy["concurrency"],
                         {"group": "pages", "cancel-in-progress": "false", "queue": "max"})

    def test_the_version_comes_from_the_built_site(self):
        steps = self.build["steps"]
        version = position(steps, "site/src/data/hooks.json")
        self.assertLess(position(steps, "run build"), version)
        online = steps[position(steps, "scripts/site_source.py")]
        self.assertEqual(self.build["outputs"], {
            "version": "${{ steps.%s.outputs.version }}" % steps[version]["id"],
            "online": "${{ steps.%s.outputs.online }}" % online["id"],
        })

    def test_only_the_newest_version_is_deployed(self):
        self.assertEqual(self.deploy["needs"], "build")
        self.assertNotIn("if", self.deploy)
        guard, *rest = self.deploy["steps"]
        self.assertNotIn("if", guard)
        self.assertNotIn("continue-on-error", guard)
        self.assertEqual(guard["env"]["VERSION"], "${{ needs.build.outputs.version }}")
        self.assertIn("git ls-remote --tags --refs --sort=-v:refname", guard["run"])
        self.assertEqual(position(rest, "actions/deploy-pages@"), len(rest) - 1)
        self.assertNotIn("if", rest[-1])

        tags = "1\trefs/tags/v1.10.0\n2\trefs/tags/v1.9.0\n"
        for version, answer, deployed in (
            ("1.10.0", tags, True), ("1.9.0", tags, False), ("1.1", tags, False), ("", tags, False),
            ("1.10.0", "", False), ("", "", False), ("1.10.0", None, False),
        ):
            with self.subTest(version=version, answer=answer):
                self.assertEqual(self.run_guard(guard["run"], version, answer) == 0, deployed)

    def run_guard(self, script, version, answer):
        """Run the script as GitHub does, with a git that names these tags, or fails."""
        with tempfile.TemporaryDirectory() as directory:
            git = Path(directory) / "git"
            git.write_text("#!/bin/sh\n" + ("exit 128\n" if answer is None else f"cat <<'END'\n{answer}END\n"))
            git.chmod(0o755)
            env = {"PATH": f"{directory}:{os.environ['PATH']}", "VERSION": version, "REPOSITORY": "https://example.com/r"}
            done = subprocess.run(["bash", "-ec", script], env=env, capture_output=True)
            return done.returncode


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
