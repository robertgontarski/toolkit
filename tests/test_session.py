"""Tests of what the hook tells Claude at the start of a session."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
HOOK = PLUGIN / "scripts/hook.py"
VERSION = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))["version"]
LIMIT = 1950  # characters
OTHERS = "loop,history"  # the other hooks that answer this event


class SessionCase(unittest.TestCase):
    """A repository on the branch `feature`."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "work"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_", "CLAUDE"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.env.update(CLAUDE_PLUGIN_DATA=str(self.base / "data"))
        self.git("init", "--quiet", "--initial-branch=feature", str(self.repo), cwd=self.base)

    def git(self, *args, cwd=None):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        command = ["git", *identity, *args]
        subprocess.run(command, cwd=cwd or self.repo, env=self.env, check=True, capture_output=True)

    def text(self, source="startup", cwd=None, off=OTHERS, **env):
        """Return what Claude reads, or an empty string."""
        event = {"hook_event_name": "SessionStart", "source": source, "session_id": "s1", "cwd": str(cwd or self.repo)}
        done = subprocess.run(
            [sys.executable, "-B", str(HOOK)],
            input=json.dumps(event).encode(),
            env={**self.env, "TOOLKIT_HOOKS_OFF": off, **env},
            capture_output=True,
            timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        if not done.stdout:
            return ""
        answer = json.loads(done.stdout)
        self.assertEqual(list(answer), ["hookSpecificOutput"])
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "SessionStart")
        text = answer["hookSpecificOutput"]["additionalContext"]
        self.assertLessEqual(len(text), LIMIT)
        return text

    def assert_holds(self, text, *parts):
        for part in parts:
            with self.subTest(part):
                self.assertIn(part, text)


class SessionTest(SessionCase):
    def test_every_source(self):
        for source in ("startup", "resume", "clear", "compact", "fork"):
            with self.subTest(source):
                text = self.text(source)
                self.assertTrue(text.startswith(f"toolkit {VERSION} is active."), text)
                self.assertIn("The branch is `feature`.", text)

    def test_gates(self):
        self.assert_holds(
            self.text(),
            "AskUserQuestion",
            "closed by itself is not a yes",
            "toolkit:submit",
            "every comment, issue, release or other public change",
            "credits Claude",
            "toolkit:plan",
            "toolkit:develop",
            "toolkit:pr-review",
            "a separate reviewer",
            "A refusal of a hook is final",
            "TOOLKIT_*",
        )

    def test_names_what_is_switched_off(self):
        text = self.text(off="GIT, loop,history,nonsense")
        self.assertIn("Switched off by the user: git, history, loop.\n", text)
        self.assertNotIn("nonsense", text)

    def test_a_gate_goes_with_its_hook(self):
        gates = {"confirm": "toolkit:submit", "attribution": "credits Claude", "review": "a separate reviewer"}
        for hook, part in gates.items():
            with self.subTest(hook):
                text = self.text(off=f"{OTHERS},{hook}")
                self.assertNotIn(part, text)
                self.assert_holds(text, "AskUserQuestion", *(other for other in gates.values() if other != part))

    def test_off(self):
        self.assertEqual(self.text(off=f"{OTHERS},session"), "")
        self.assertEqual(self.text(off="all"), "")

    def test_stays_short(self):
        self.git("switch", "--quiet", "--create", "feature/" + "x" * 200)
        self.git("commit", "--quiet", "--allow-empty", "--message", "first")
        # The hooks that take no gate with them, so these are the longest texts there can be.
        for edit in ("", ",edit"):
            with self.subTest(edit):
                off = "git,commands,format,ide,context,history,loop,answers" + edit
                text = self.text(off=off, TOOLKIT_PROTECTED_BRANCHES="feature/*")
                self.assertIn("`feature/" + "x" * 72 + "...`", text)
                self.assertIn("A refusal of a hook is final", text)


class BranchTest(SessionCase):
    def test_protected(self):
        self.git("switch", "--quiet", "--create", "main")
        self.assertIn("The branch is `main`.", self.text())  # before the first commit every edit passes
        self.git("commit", "--quiet", "--allow-empty", "--message", "first")
        self.assertIn("The branch `main` is protected: ask the user", self.text())
        self.assertIn("The branch is `main`.", self.text(off=f"{OTHERS},edit"))
        self.assertIn("The branch is `main`.", self.text(TOOLKIT_PROTECTED_BRANCHES="release/*"))
        self.git("switch", "--quiet", "--create", "release/2")
        self.assertIn("`release/2` is protected", self.text(TOOLKIT_PROTECTED_BRANCHES="release/*"))

    def test_worktree(self):
        self.git("commit", "--quiet", "--allow-empty", "--message", "first")
        other = self.base / "other"
        self.git("worktree", "add", "--quiet", "-b", "second", str(other))
        self.assertIn("The branch is `second`.", self.text(cwd=other, CLAUDE_PROJECT_DIR=str(self.repo)))
        self.assertIn("The branch is `feature`.", self.text(cwd=self.repo, CLAUDE_PROJECT_DIR=str(other)))

    def test_nothing_to_say(self):
        self.assertNotIn("The branch", self.text(cwd=self.base))
        self.assertNotIn("The branch", self.text(cwd=self.base / "gone"))
        self.git("commit", "--quiet", "--allow-empty", "--message", "first")
        self.git("switch", "--quiet", "--detach")
        self.assertNotIn("The branch", self.text())

    def test_without_git(self):
        text = self.text(PATH=str(self.base))
        self.assertNotIn("The branch", text)
        self.assertIn("AskUserQuestion", text)


if __name__ == "__main__":
    unittest.main()
