"""What decides whether, and from which commit, the site is published."""

import contextlib
import io
import os
import re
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
            "permissions": {"contents": "read", "pages": "write", "id-token": "write"},
            "uses": "./.github/workflows/pages.yml",
            "with": {"tag": "v${{ needs.release.outputs.version }}"},
        })

    def test_the_release_does_not_depend_on_the_site(self):
        self.assertEqual(self.jobs["release"]["needs"], "ci")
        self.assertNotRegex(repr(self.jobs["release"]["steps"]), r"(?i)pages|deploy-")


class PagesTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow("pages.yml")
        self.build = self.workflow["jobs"]["build"]
        self.deploy = self.workflow["jobs"]["deploy"]

    def test_two_ways_in(self):
        ways = self.workflow["on"]
        self.assertEqual(sorted(ways), ["workflow_call", "workflow_dispatch"])
        tag = ways["workflow_call"]["inputs"]["tag"]
        self.assertEqual((tag["type"], tag["required"]), ("string", "true"))
        source = ways["workflow_dispatch"]["inputs"]["from"]
        self.assertEqual((source["options"], source["default"]), (["main", "newest release"], "main"))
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
        self.assertFalse(evaluate(condition, tag="v1.2.3"))

    def test_the_newest_release_is_checked_out_before_the_site_is_built(self):
        steps = self.build["steps"]
        switch = position(steps, "git checkout")
        self.assertLess(switch, position(steps, "actions/setup-node@"))
        self.assertIn("git describe --tags --abbrev=0 --match 'v*'", steps[switch]["run"])
        condition = steps[switch]["if"]
        self.assertTrue(evaluate(condition, source="newest release"))
        self.assertFalse(evaluate(condition, source="main"))
        self.assertFalse(evaluate(condition, tag="v1.2.3"))

    def test_a_call_with_a_tag_builds_that_tag(self):
        checkout = self.build["steps"][0]
        self.assertTrue(checkout["uses"].startswith("actions/checkout@"))
        self.assertEqual(checkout["with"]["fetch-depth"], "0")
        self.assertEqual(evaluate(checkout["with"]["ref"], tag="v1.2.3"), "refs/tags/v1.2.3")
        self.assertEqual(evaluate(checkout["with"]["ref"], source="main"), "refs/heads/main")
        # The run of a release started from the commit before it.
        self.assertNotIn("github.sha", (WORKFLOWS / "pages.yml").read_text(encoding="utf-8"))

    def test_only_the_deployment_may_write(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.build["permissions"], {"contents": "read"})
        self.assertEqual(self.deploy["permissions"], {"pages": "write", "id-token": "write"})
        self.assertEqual(self.deploy["environment"]["name"], "github-pages")
        self.assertEqual(self.deploy["concurrency"]["group"], "pages")
        self.assertEqual(self.deploy["concurrency"]["cancel-in-progress"], "false")

    def test_the_version_comes_from_the_built_site(self):
        steps = self.build["steps"]
        version = position(steps, "site/src/data/hooks.json")
        self.assertLess(position(steps, "run build"), version)
        self.assertEqual(self.build["outputs"], {"version": "${{ steps.%s.outputs.version }}" % steps[version]["id"]})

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
