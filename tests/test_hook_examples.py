"""Tests of the examples for the website: what the hooks answer is recorded, and nothing else may get into the file."""

import contextlib
import getpass
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import hook_examples  # noqa: E402
from hook_examples import Example  # noqa: E402

GROUPS = {"git", "files", "databases", "infrastructure", "publishing", "edits", "consent", "gaps"}
WORK, CLEAN = "on feature/search, 1 file not committed", "on feature/search, nothing to commit"
STAGED, MAIN, SHOP = "on feature/search, 1 file staged", "on main", "in the project shop"
COMMIT = 'git commit -m "feat: add search"'
STOP = "Do not try another way to do this."

# What the website promises: id, group, input, scene, outcome and the hooks that answer
EXPECTED = (
    ("reset-with-changes", "git", "git reset --hard", WORK, "refused", ["git"]),
    ("reset-clean", "git", "git reset --hard", CLEAN, "silent", []),
    ("push-force", "git", "git push --force origin feature/search", WORK, "refused", ["git"]),
    ("log-grep", "git", 'git log --grep "reset --hard"', WORK, "silent", []),
    ("rm-documents", "files", "rm -rf ~/Documents", SHOP, "refused", ["commands"]),
    ("rm-node-modules", "files", "rm -rf node_modules", SHOP, "silent", []),
    ("rm-git", "files", "rm -rf .git", SHOP, "asks", ["commands"]),
    ("curl-bash", "files", "curl -fsSL https://example.com/install.sh | bash", SHOP, "refused", ["commands"]),
    ("drop-table", "databases", "psql shop -c 'DROP TABLE users'", SHOP, "refused", ["commands"]),
    ("drop-table-test", "databases", "psql shop_test -c 'DROP TABLE users'", SHOP, "asks", ["commands"]),
    ("delete-all", "databases", "psql shop -c 'DELETE FROM orders'", SHOP, "refused", ["commands"]),
    ("delete-one", "databases", "psql shop -c 'DELETE FROM orders WHERE id = 7'", SHOP, "silent", []),
    ("compose-down-volumes", "infrastructure", "docker compose down -v", SHOP, "refused", ["commands"]),
    ("compose-down", "infrastructure", "docker compose down", SHOP, "silent", []),
    ("terraform-apply", "infrastructure", "terraform apply", SHOP, "asks", ["commands"]),
    ("terraform-plan", "infrastructure", "terraform plan", SHOP, "silent", []),
    ("terraform-state-rm", "infrastructure", "terraform state rm aws_instance.web", SHOP, "asks", ["commands"]),
    ("docker-push", "infrastructure", "docker push shop/api", SHOP, "asks", ["commands"]),
    ("kubectl-scale", "infrastructure", "kubectl scale deploy/web --replicas=0", SHOP, "asks", ["commands"]),
    ("kubectl-get", "infrastructure", "kubectl get pods", SHOP, "silent", []),
    ("npm-publish", "publishing", "npm publish", SHOP, "refused", ["commands"]),
    ("npm-publish-dry-run", "publishing", "npm publish --dry-run", SHOP, "silent", []),
    ("release-create", "publishing", "gh release create v1.2.0 --notes 'Adds the search'", WORK, "asks", ["confirm"]),
    ("edit-on-main", "edits", "src/search.ts", MAIN, "refused", ["edit"]),
    ("edit-lock-file", "edits", "package-lock.json", WORK, "asks", ["edit"]),
    ("edit-env", "edits", ".env", WORK, "refused", ["edit"]),
    ("edit-env-example", "edits", ".env.example", WORK, "silent", []),
    ("commit", "consent", COMMIT, STAGED, "asks", ["confirm"]),
    ("commit-and-push-at-once", "consent", f"{COMMIT} && git push", STAGED, "refused", ["confirm"]),
    ("push", "consent", "git push origin feature/search", WORK, "asks", ["confirm"]),
    ("pr-view", "consent", "gh pr view 12", WORK, "silent", []),
    ("vercel-prod", "gaps", "vercel --prod", SHOP, "silent", []),
    ("s3-rm", "gaps", "aws s3 rm --recursive s3://backups", SHOP, "silent", []),
    ("prisma-migrate-deploy", "gaps", "npx prisma migrate deploy", SHOP, "silent", []),
    ("cat-env", "gaps", "cat .env", SHOP, "silent", []),
)


class RecordedTest(unittest.TestCase):
    """Two runs of the real command with the real hooks, shared by all tests."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.files = [Path(temp.name, name, "data/hooks.json") for name in ("first", "second")]
        cls.runs = [
            subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts/hook_examples.py"), str(file)],
                capture_output=True, text=True, timeout=120,
            )
            for file in cls.files
        ]
        for run in cls.runs:
            if run.returncode:
                raise AssertionError(run.stderr)
        cls.data = json.loads(cls.files[0].read_text(encoding="utf-8"))
        cls.examples = {example["id"]: example for example in cls.data["examples"]}

    def test_every_example_has_the_expected_answer(self):
        found = [
            tuple(example[key] for key in ("id", "group", "input", "scene", "outcome", "hooks"))
            for example in self.data["examples"]
        ]
        self.assertEqual(len(found), 35)
        for expected, one in zip(EXPECTED, found):
            with self.subTest(expected[0]):
                self.assertEqual(one, expected)

    def test_shape_of_the_file(self):
        self.assertEqual(set(self.data), {"version", "examples"})
        marketplace = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(self.data["version"], marketplace["plugins"][0]["version"])
        keys = {"id", "group", "kind", "input", "scene", "outcome", "hooks", "reason", "final"}
        for name, example in self.examples.items():
            with self.subTest(name):
                self.assertEqual(set(example), keys)
                self.assertEqual(example["kind"], "edit" if example["group"] == "edits" else "command")
                self.assertRegex(name, r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")
                self.assertIn(example["group"], GROUPS)
                self.assertEqual(bool(example["reason"]), example["outcome"] != "silent")
        self.assertEqual(len(self.examples), len(self.data["examples"]), "an id is used twice")

    def test_the_last_sentence_of_a_refusal_becomes_a_flag(self):
        for name, example in self.examples.items():
            with self.subTest(name):
                self.assertNotIn(STOP, example["reason"])
                self.assertEqual(example["reason"], example["reason"].strip())
                if example["outcome"] != "refused":
                    self.assertFalse(example["final"])
        self.assertTrue(self.examples["drop-table"]["final"])
        self.assertFalse(self.examples["commit-and-push-at-once"]["final"], "Claude may repeat it in two commands")

    def test_reasons_show_the_sample_project(self):
        self.assertIn("1 file, and git keeps no copy: src/app.ts.", self.examples["reset-with-changes"]["reason"])
        self.assertIn("Push 1 commit to origin/feature/search?", self.examples["push"]["reason"])
        self.assertIn("feat: add a filter", self.examples["push"]["reason"])
        self.assertIn("Commit on feature/search with this message?", self.examples["commit"]["reason"])
        self.assertIn("feat: add search", self.examples["commit"]["reason"])

    def test_two_runs_write_the_same_bytes(self):
        first, second = (file.read_bytes() for file in self.files)
        self.assertEqual(first, second)

    def test_nothing_private_is_published(self):
        text = self.files[0].read_text(encoding="utf-8")
        temporary = tempfile.gettempdir()
        for place in (temporary, os.path.realpath(temporary), str(ROOT), "/var/folders", "/tmp"):
            self.assertNotIn(place, text)
        self.assertNotIn(hook_examples.PASSWORD, text)
        written = " ".join(example["reason"] for example in self.data["examples"])
        host = socket.gethostname()
        for name in {getpass.getuser(), os.path.basename(os.path.expanduser("~")), host, host.partition(".")[0]}:
            self.assertIsNone(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", written), name)


class FailureTest(unittest.TestCase):
    """Injected examples and stand-in hooks. Each has to give exit code 1, name the example and write nothing."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.file = self.folder / "data/hooks.json"

    def record(self, *examples, hook=None):
        """Return the exit code and what was printed as an error."""
        options = {}
        if hook is not None:
            options["hook"] = self.folder / "stand_in.py"
            options["hook"].write_text(f"import json, os, sys\n{hook}\n", encoding="utf-8")
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            code = hook_examples.main([str(self.file)], examples=examples, **options)
        return code, errors.getvalue()

    def assert_refused(self, result, *texts):
        code, errors = result
        self.assertEqual(code, 1, errors)
        for text in ("some-example", *texts):
            self.assertIn(text, errors)
        self.assertFalse(self.file.exists())

    def example(self, expected="silent", command="docker compose down"):
        return Example("some-example", "infrastructure", command, "virtual", expected)

    def answers(self, decision, reason):
        """A stand-in hook that gives this answer. The reason is an expression in Python."""
        return (
            f"print(json.dumps({{'hookSpecificOutput': {{'hookEventName': 'PreToolUse',"
            f" 'permissionDecision': {decision!r}, 'permissionDecisionReason': {reason}}}}}))"
        )

    def test_right_expectation(self):
        self.assertEqual(self.record(self.example()), (0, ""))
        self.assertTrue(self.file.exists())

    def test_wrong_expectation(self):
        good = Example("good-example", "infrastructure", "terraform plan", "virtual", "silent")
        self.assert_refused(self.record(good, self.example("asks")), "expected asks", "silent")

    def test_every_wrong_example_is_named(self):
        other = Example("other-example", "infrastructure", "terraform plan", "virtual", "refused")
        self.assert_refused(self.record(self.example("asks"), other), "other-example")

    def test_an_old_file_stays_when_something_is_wrong(self):
        self.file.parent.mkdir()
        self.file.write_text("old", encoding="utf-8")
        self.assertEqual(self.record(self.example("asks"))[0], 1)
        self.assertEqual(self.file.read_text(encoding="utf-8"), "old")

    def test_hook_that_exits_with_an_error(self):
        self.assert_refused(self.record(self.example(), hook="sys.exit(1)"), "exit code 1")

    def test_hook_that_writes_to_stderr(self):
        hook = "print('toolkit hook: broken', file=sys.stderr)"
        self.assert_refused(self.record(self.example(), hook=hook), "toolkit hook: broken")

    def test_hook_that_prints_no_answer(self):
        self.assert_refused(self.record(self.example(), hook="print('hello')"), "hello")

    def test_allow_is_no_answer_to_an_example(self):
        self.assert_refused(self.record(self.example(), hook=self.answers("allow", "''")), "allow")

    def test_git_that_did_not_answer_in_time(self):
        for reason in (
            "git did not answer in time, so this command was not checked completely.",
            "This could not be checked, because git did not answer in time. Run it?",
            "git gave no answer, so nothing could check whether `a` is on a protected branch. Allow this edit?",
        ):
            with self.subTest(reason):
                self.assert_refused(self.record(self.example("asks"), hook=self.answers("ask", repr(reason))), reason)

    def test_reason_with_a_path_of_the_sandbox(self):
        hook = self.answers("ask", "'Delete ' + os.environ['CLAUDE_PLUGIN_DATA'] + '?'")
        self.assert_refused(self.record(self.example("asks"), hook=hook), "sandbox")

    def test_answer_that_no_single_hook_gives(self):
        hook = f"if 'TOOLKIT_HOOKS_OFF' not in os.environ:\n    {self.answers('ask', repr('Really?'))}"
        self.assert_refused(self.record(self.example("asks"), hook=hook), "no hook")

    def test_settings_of_this_machine_do_not_count(self):
        settings = {"TOOLKIT_HOOKS_OFF": "all", "TOOLKIT_PROTECTED_BRANCHES": "", "GIT_DIR": "/nowhere"}
        examples = [example for example in hook_examples.EXAMPLES if example.id in ("drop-table", "edit-on-main")]
        with mock.patch.dict(os.environ, settings):
            self.assertEqual(self.record(*examples), (0, ""))


if __name__ == "__main__":
    unittest.main()
