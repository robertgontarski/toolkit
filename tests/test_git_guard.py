"""Tests of the git guard. Every rule has commands it must stop and similar ones it must let through.

The guard only reads the commands in these tables, nothing runs them.
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
GUARD = PLUGIN / "scripts/git_guard.py"

# Built from parts, so that no scanner takes this file for a leak.
AWS_KEY = "AKIA" + "Q3EGRT7LUYH2WPSD"
GITHUB_TOKEN = "ghp" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1"
FAKE_SECRETS = {
    "AWS access key": AWS_KEY,
    "GitHub token": GITHUB_TOKEN,
    "GitLab token": "glpat" + "-" + "k3JxQ9mWvT2rLp8ZsYb5",
    "Slack token": "xoxb" + "-" + "294857102934-kJh3GfD8sLq2",
    "Stripe live key": "sk" + "_live_" + "9fKq2LmZx7RtVb4NwYc8",
    "Anthropic key": "sk" + "-ant-" + "api03-Zk8vQ2mXr7TpLw5NbYc3",
    "OpenAI key": "sk" + "-proj-" + "R7tVb4NwYc89fKq2LmZx",
    "Google key": "AIza" + "SyD4kP9xQmW2rTvL7nZbYc5HsJ8gFu3Ea6B",
    "npm token": "npm" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1",
    "PyPI token": "pypi" + "-AgEIcHlwaS5vcmc" + "CJDk4Mjc1ZjQwLTk2YzgtNGQ2Yi1hMmE3LTk4ZWY3YjJk",
    "SendGrid key": "SG" + ".k3JxQ9mWvT2rLp8ZsYb5Hd" + ".Zk8vQ2mXr7TpLw5NbYc3R7tVb4NwYc89fKq2LmZxD4k",
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
}


class GuardCase(unittest.TestCase):
    """A clone on the branch `feature`, next to a bare origin whose default branch is `main`."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "work"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.run_git("init", "--quiet", "--bare", "--initial-branch=main", "origin.git", cwd=self.base)
        self.run_git("clone", "--quiet", "origin.git", "work", cwd=self.base)
        self.write("app.py", "one\n")
        self.write("src/lib.py", "one\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "--message", "first")
        self.git("push", "--quiet", "origin", "HEAD:main")
        self.git("remote", "set-head", "origin", "main")
        self.git("switch", "--quiet", "--create", "feature")

    def run_git(self, *args, cwd):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=cwd, env=self.env, check=True, capture_output=True)

    def git(self, *args):
        self.run_git(*args, cwd=self.repo)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_guard(self, stdin, **env):
        return subprocess.run(
            [sys.executable, "-B", str(GUARD)],
            input=stdin, cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True, timeout=30,
        )

    def judge(self, command, cwd=None, **env):
        """Return the decision ("deny", "ask" or None) and its reason."""
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd or self.repo)}
        done = self.run_guard(json.dumps(event), **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""), command)
        if not done.stdout:
            return None, ""
        output = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        return output["permissionDecision"], output["permissionDecisionReason"]

    def check(self, table, reason="", **env):
        for command, expected in table.items():
            with self.subTest(command=command):
                decision, text = self.judge(command, **env)
                self.assertEqual(decision, expected, text)
                if expected:
                    self.assertIn(reason, text)


class ForcePushTest(GuardCase):
    def test_force_push_is_denied(self):
        self.check(
            {
                command: "deny"
                for command in (
                    "git push --force",
                    "git push -f origin feature",
                    "git push -fu origin feature",
                    "git push origin +feature",
                    "git push origin +HEAD:feature",
                    "git push --force-with-lease --force",
                    "git -C . push --force",
                    "/usr/bin/git push --force",
                    "GIT_TRACE=1 git push --force",
                    "npm test && git push --force",
                    "npm test\ngit push --force 2>&1 | tail -5",
                    "(cd src; git push --force)",
                    "if true; then git push --force; fi",
                    "timeout 60 git push --force",
                    'git push "--force"',
                    "echo $(git push --force)",
                    "echo done # don't stop\ngit push --force",
                    "sudo -u me git push --force",
                    "timeout -k 5 60 git push --force",
                    "time -p git push --force",
                    "cat <<-EOF\n\ttext\n\tEOF\ngit push --force",
                    "git commit -F - <<'EOF'\nit's a \"message\"\nEOF\ngit push --force",
                )
            },
            reason="--force-with-lease",
        )

    def test_similar_commands_pass(self):
        self.check(
            {
                command: None
                for command in (
                    "git push",
                    "git push --force-with-lease",
                    "git push --force-with-lease --force-if-includes origin feature",
                    "git push --dry-run --force",
                    "git push -o force origin feature",
                    "git push origin fix/f",
                    "git log --grep 'git push --force'",
                    "echo 'git push --force'",
                    "git commit --allow-empty -m 'explain git push --force'",
                    "git commit --allow-empty -m \"$(cat <<'EOF'\nStop `git push --force`; don't; git push -f\nEOF\n)\"",
                    "git status # git push --force",
                    "git push origin feature 2>&1",
                    "git push --force 'unbalanced",
                    "git fetch --force",
                    "git push --force --help",
                    "cmd=(git push --force)\necho \"${cmd[@]}\"",
                    "cat > t.md <<'EOF'\n\tEOF\ngit push --force\nEOF\ngit status",
                )
            }
        )


class ProtectedBranchTest(GuardCase):
    def test_push_to_the_default_branch_asks(self):
        self.check(
            {
                command: "ask"
                for command in (
                    "git push origin main",
                    "git push origin HEAD:main",
                    "git push origin feature:refs/heads/main",
                    "git push --force-with-lease origin main",
                    "git push --repo origin main",
                    "git push --all",
                    "git push origin :",
                    "git push origin 'refs/heads/*'",
                    "git push origin --delete main",
                    "git push origin -d feature main",
                    "git push origin :main",
                    "git checkout main && git push",
                    "git switch main; git push origin HEAD",
                )
            },
            reason="protected branch main",
        )
        self.assertIn("deletes", self.judge("git push origin :main")[1])
        self.assertIn("deletes", self.judge("git push origin --delete main")[1])
        self.check({"git push --mirror": "ask"})

    def test_other_pushes_pass(self):
        self.check(
            {
                command: None
                for command in (
                    "git push -u origin feature",
                    "git push -u origin HEAD",
                    "git push origin main:feature",
                    "git push origin --delete feature",
                    "git push origin feature/main",
                    "git push --tags",
                    "git push origin tag main",
                    "git push origin refs/tags/main",
                    "git push origin $BRANCH",
                    "git push --repo=origin feature",
                    "git push origin 'refs/tags/*'",
                    "git push origin 'refs/heads/feat*'",
                    "git push origin main --help",
                )
            }
        )

    def test_a_push_without_a_target_uses_the_current_branch(self):
        self.git("switch", "--quiet", "main")
        self.check(
            {
                "git push": "ask",
                "git push origin": "ask",
                "git push -u origin HEAD": "ask",
                'git push -u origin "$(git branch --show-current)"': "ask",
                "git switch -c topic && git push -u origin HEAD": None,
                "git checkout -b topic && git push": None,
                "git switch --create=topic && git push -u origin HEAD": None,
                "git switch -c topic && cd src && git push -u origin HEAD": None,
                "git checkout -b topic && git -C . push -u origin HEAD": None,
                "git branch topic && git checkout topic && git push -u origin HEAD": None,
                "git branch -m topic && git push -u origin HEAD": None,
                "git checkout feature && git checkout - && git push": "ask",
                "git checkout - && git push": None,
                "git checkout src && git push": "ask",
                "git push --tags": None,
            }
        )

    def test_a_branch_that_exists_only_on_the_remote(self):
        self.git("branch", "--quiet", "--delete", "--force", "main")
        self.check({"git checkout main && git push": "ask", "git checkout --track origin/main && git push": "ask"})

    def test_directories(self):
        self.run_git("clone", "--quiet", "origin.git", "other", cwd=self.base)  # is on main
        self.check(
            {
                "cd ../other && git push": "ask",
                "pushd ../other && git push": "ask",
                "pushd ../other && git pull && popd && git push": None,
                "(cd ../other && git pull) && git push": None,
                'cd ../other/src && cd "$(git rev-parse --show-toplevel)" && git push': "ask",
            }
        )

    def test_the_branch_that_push_default_selects(self):
        self.git("branch", "--quiet", "--set-upstream-to=origin/main")
        self.check({"git push": None})
        self.git("config", "push.default", "upstream")
        self.check({"git push": "ask"})

    def test_which_branches_are_protected(self):
        self.check({"git push origin main": None, "git push origin prod": "ask", "git push origin release/2": "ask"},
                   TOOLKIT_PROTECTED_BRANCHES="prod, release/*")
        self.check({"git push origin main": None}, TOOLKIT_PROTECTED_BRANCHES="")
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")
        self.git("remote", "set-head", "origin", "trunk")
        self.check({"git push origin trunk": "ask", "git push origin main": None})
        self.git("remote", "set-head", "origin", "--delete")
        self.check({"git push origin main": "ask", "git push origin master": "ask", "git push origin trunk": None})


class LostWorkTest(GuardCase):
    BROAD = (
        "git reset --hard",
        "git reset --hard origin/main",
        "git checkout .",
        "git checkout -- .",
        "git checkout HEAD -- .",
        "git checkout src/",
        "git checkout -f",
        "git checkout -f main",
        "git switch --discard-changes main",
        "git restore .",
        "git restore src",
        "git restore -SW .",
        "git restore --source=HEAD --worktree .",
        "cd src && git checkout ..",
        "git checkout :/",
        'cd "$(git rev-parse --show-toplevel)" && git reset --hard',
    )

    def test_nothing_to_lose(self):
        self.write("new.txt", "new\n")
        self.check({command: None for command in self.BROAD})

    def test_uncommitted_changes(self):
        self.write("app.py", "two\n")
        self.write("src/lib.py", "two\n")
        self.check({command: "ask" for command in self.BROAD}, reason="src/lib.py")
        self.check(
            {
                command: None
                for command in (
                    "git reset",
                    "git reset --soft HEAD~1",
                    "git checkout main",
                    "git checkout -b other",
                    "git checkout -- app.py",
                    "git restore app.py",
                    "git restore --staged .",
                    "git checkout -p .",
                    "git -C /nowhere reset --hard",
                    "cd $SOMEWHERE && git reset --hard",
                )
            }
        )

    def test_staged_changes_survive_a_restore_from_the_index(self):
        self.write("app.py", "two\n")
        self.git("add", "app.py")
        self.check(
            {"git checkout .": None, "git restore .": None, "git checkout HEAD .": "ask", "git reset --hard": "ask"}
        )

    def test_clean(self):
        self.check({"git clean -fd": None})
        self.write(".gitignore", "*.log\n")
        self.git("add", ".gitignore")
        self.write("run.log", "log\n")
        self.check({"git clean -fd": None})
        self.check({"git clean -fdx": "ask", "git clean -ffdX": "ask"}, reason="run.log")
        self.write("notes.txt", "mine\n")
        self.write("draft/a.txt", "mine\n")
        self.check({"git clean -f": "ask", "git clean --force -d": "ask"}, reason="notes.txt")
        self.check(
            {
                "git clean -n": None,
                "git clean -fdn": None,
                "git clean -f --dry-run": None,
                "git clean -f src": None,
                "git clean -fd -e notes.txt -e draft": None,
                "git clean -fd --exclude=notes.txt --exclude=draft": None,
            }
        )

    def test_stash_clear(self):
        self.check({"git stash clear": None})
        self.write("app.py", "two\n")
        self.git("stash")
        self.check({"git stash clear": "ask"}, reason="stash")
        self.check({"git stash list": None, "git stash drop": None, "git stash pop": None})


class CommitTest(GuardCase):
    def test_no_verify(self):
        self.check(
            {
                "git commit --no-verify -m x": "ask",
                "git commit -nm x": "ask",
                "git commit -anm x": "ask",
                "git push --no-verify": "ask",
            },
            reason="--no-verify",
        )
        self.check({"git -c core.hooksPath=/dev/null commit -m x": "ask"}, reason="core.hooksPath")
        self.check(
            {
                "git commit -m -n": None,
                "git commit -mn": None,
                "git commit -m 'drop --no-verify'": None,
                "git commit --verbose -m x": None,
                "git push -n": None,
                "git log -n 3": None,
                "git commit -uno -m x": None,
                "git commit -S1A2Bn3 -m x": None,
            }
        )

    def test_every_secret_format(self):
        for kind, value in FAKE_SECRETS.items():
            with self.subTest(kind=kind):
                self.write("config.py", f"# settings\nvalue = '''{value}\n")
                self.git("add", "config.py")
                decision, reason = self.judge("git commit -m x")
                self.assertEqual(decision, "ask")
                self.assertIn(f"config.py:2 ({kind})", reason)
                self.assertNotIn(value, reason)

    def test_text_that_only_resembles_a_secret(self):
        lines = (
            "password = 'required'",
            "key = '" + "AKIA" + "IOSFODNN7EXAMPLE'",
            "token = 'ghp_" + "x" * 36 + "'",
            "if '-----BEGIN " + "PRIVATE KEY-----' in text:",
            "-----BEGIN PUBLIC KEY-----",
            "pk" + "_live_" + "9fKq2LmZx7RtVb4NwYc8",
            "postgres://app:app@localhost/app",
            "xoxb" + "-your-slack-bot-token-here",
        )
        self.write("config.py", "\n".join(lines) + "\n")
        self.git("add", "config.py")
        self.check({"git commit -m x": None})

    def test_only_what_goes_into_the_commit_counts(self):
        self.write("app.py", f"key = '{AWS_KEY}'\n")
        self.check(
            {
                "git commit -m x": None,
                "git add src && git commit -m x": None,
                "git commit --dry-run -a -m x": None,
                "git add app.py": None,
            }
        )
        self.check(
            {
                "git commit -am x": "ask",
                "git commit -m x -- app.py": "ask",
                "git commit -m x app.py": "ask",
                "git add app.py && git commit -m x": "ask",
                "git add -A; git commit -m x": "ask",
                "git add -u && git commit -F - <<EOF\nx\nEOF": "ask",
                "cd src && git add ../app.py && git commit -m x": "ask",
            },
            reason="app.py:1",
        )
        self.git("add", "app.py")
        self.check({"git commit -m x": "ask", "git commit -m x -- src": None})
        self.git("commit", "--quiet", "--message", "leak")
        self.write("app.py", f"key = '{AWS_KEY}'\nother = 1\n")
        self.git("add", "app.py")
        self.check({"git commit -m x": None})

    def test_a_command_that_also_removes_the_secret(self):
        self.write("app.py", f"key = '{AWS_KEY}'\n")
        self.git("add", "app.py")
        self.write("app.py", "key = os.environ['KEY']\n")
        self.write("id_rsa", "x\n")
        self.check(
            {
                "git commit -m x": "ask",
                "git add app.py && git commit -m x": None,
                "git commit -am x": None,
                "git commit -m x app.py": None,
                "git restore --staged app.py && git commit -m x": None,
                "git rm --cached app.py && git commit -m x": None,
                "git add -A && git commit -m x": "ask",
                "git add -A && git restore --staged id_rsa && git commit -m x": None,
            }
        )

    def test_the_first_commit_of_a_repository(self):
        self.run_git("init", "--quiet", "fresh", cwd=self.base)
        (self.base / "fresh/a.py").write_text(f"{AWS_KEY}\n", encoding="utf-8")
        self.check({"cd ../fresh && git add . && git commit -m x": "ask"}, reason="a.py:1")
        self.run_git("add", ".", cwd=self.base / "fresh")
        self.check({"cd ../fresh && git commit -m x": "ask", "cd ../fresh && git commit -am x": "ask"}, reason="a.py:1")

    def test_moved_and_deleted_key_files(self):
        self.write("conf/id_rsa", "x\n" * 20)
        self.git("add", ".")
        self.git("commit", "--quiet", "--message", "key")
        self.git("mv", "conf/id_rsa", "conf/id_ed25519")
        self.check({"git commit -m x": None})
        self.git("mv", "conf/id_ed25519", "conf/id_rsa")
        (self.repo / "conf/id_rsa").unlink()
        self.check({"git add conf/id_rsa && git commit -m x": None})
        self.check({"echo A=1 > .env && git add .env && git commit -m x": "ask"}, reason=".env")

    def test_untracked_files(self):
        self.write("new file.py", f"\n\nkey = '{AWS_KEY}'\n")
        self.check(
            {"git add . && git commit -m x": "ask", "git add 'new file.py' && git commit -m x": "ask"},
            reason="new file.py:3",
        )
        self.check({"git add -u && git commit -m x": None, "git commit -am x": None})

    def test_file_names(self):
        for name in (".env", "config/.env.production", "id_ed25519", "certs/server.p12"):
            with self.subTest(name=name):
                self.write(name, "A=1\n")
                self.git("add", "--force", name)
                decision, reason = self.judge("git commit -m x")
                self.assertEqual(decision, "ask")
                self.assertIn(name, reason)
                self.git("rm", "--quiet", "--cached", name)
        for name in (".env.example", ".env.test", ".envrc", "id_rsa.pub", "locale/en.key", "environment.ts"):
            self.write(name, "A=1\n")
            self.git("add", "--force", name)
        self.check({"git commit -m x": None})

    def test_an_ignored_file_added_by_force(self):
        self.write(".gitignore", ".env\n")
        self.write(".env", "A=1\n")
        self.check({"git add -f .env && git commit -m x": "ask"}, reason=".env")
        self.check({"git add . && git commit -m x": None})

    def test_diff_settings_of_the_user(self):
        self.git("config", "diff.noprefix", "true")
        self.git("config", "diff.external", "false")
        self.git("config", "color.ui", "always")
        self.write("app.py", f"++ odd\n{AWS_KEY}\n")
        self.git("add", "app.py")
        self.check({"git commit -m x": "ask"}, reason="app.py:2")


class HookTest(GuardCase):
    def test_several_reasons(self):
        decision, reason = self.judge("git commit --no-verify -m x && git push origin main")
        self.assertEqual(decision, "ask")
        self.assertIn("--no-verify", reason)
        self.assertIn("protected branch main", reason)
        self.assertEqual(self.judge("git push origin main; git push --force")[0], "deny")

    def test_check_command(self):
        self.assertEqual(self.judge("git toolkit-hook-check"), ("deny", "toolkit hooks are active"))

    def test_switching_off(self):
        for value in ("git", "all", "loop,git", "LOOP, ALL"):
            self.check({"git push --force": None, "git toolkit-hook-check": None}, TOOLKIT_HOOKS_OFF=value)
        for value in ("", "loop"):
            self.check({"git push --force": "deny"}, TOOLKIT_HOOKS_OFF=value)

    def test_outside_a_repository(self):
        self.check({"git push --force": "deny"})
        self.assertEqual(self.judge("git commit -m x", cwd=self.base), (None, ""))
        self.assertEqual(self.judge("git reset --hard", cwd=self.base / "missing"), (None, ""))

    def test_a_failure_lets_the_command_through(self):
        done = self.run_guard("not json")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("git_guard", done.stderr)

    def test_a_failure_keeps_the_other_reasons(self):
        self.assertEqual(self.judge("git add /outside && git commit -m x; git push origin main")[0], "ask")

    def test_configuration(self):
        config = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))
        handler = config["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(handler["if"], "Bash(git *)")
        self.assertTrue(Path(handler["args"][-1].replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))).is_file())

    def test_python_3_9_can_read_the_script(self):
        ast.parse(GUARD.read_text(encoding="utf-8"), feature_version=(3, 9))


class ScanTest(GuardCase):
    def scan(self, *args, cwd=None):
        done = subprocess.run(
            [sys.executable, "-B", str(GUARD), "scan", *args],
            cwd=cwd or self.repo, env=self.env, capture_output=True, text=True, timeout=30,
        )
        return done.returncode, done.stdout + done.stderr

    def test_uncommitted_changes(self):
        self.assertEqual(self.scan(), (0, "No known secret formats found.\n"))
        self.write("app.py", f"one\n{AWS_KEY}\n")
        self.write("new.py", f"{GITHUB_TOKEN}\n")
        expected = "app.py:2 (AWS access key)\nnew.py:1 (GitHub token)\n"
        self.assertEqual(self.scan(), (1, expected))
        self.assertEqual(self.scan(cwd=self.repo / "src"), (1, expected))
        self.git("add", ".")
        self.assertEqual(self.scan(), (1, expected))
        self.assertEqual(self.scan("new.py"), (1, "new.py:1 (GitHub token)\n"))
        self.assertEqual(self.scan("src")[0], 0)
        self.git("rm", "--quiet", "src/lib.py")
        self.assertEqual(self.scan("src/lib.py")[0], 0)

    def test_commits(self):
        self.write("app.py", f"{AWS_KEY}\n")
        self.git("commit", "--quiet", "--all", "--message", "leak")
        self.write("app.py", "one\n")
        self.git("commit", "--quiet", "--all", "--message", "remove it")
        self.assertEqual(self.scan("--commits", "origin/main..HEAD"), (1, "app.py:1 (AWS access key)\n"))
        self.assertEqual(self.scan("--commits", "HEAD~1..HEAD")[0], 0)

    def test_what_was_not_scanned_is_not_reported_as_clean(self):
        self.assertEqual(self.scan("typo.py")[0], 2)
        self.assertEqual(self.scan("--commits", "nowhere..HEAD")[0], 2)
        self.assertEqual(self.scan("--commits")[0], 2)
        self.assertEqual(self.scan(cwd=self.base)[0], 2)
        self.write("big.txt", "a" * 2_000_001)
        self.write(".gitignore", "local.ini\n")
        self.write("local.ini", AWS_KEY)
        self.assertIn("not scanned: local.ini (ignored by git)", self.scan("local.ini")[1])
        self.write(".gitattributes", "app.py -diff\n")
        self.write("app.py", AWS_KEY)
        self.assertIn("not scanned: app.py (binary)", self.scan()[1])
        self.assertIn("not scanned: big.txt (too much text)", self.scan()[1])


if __name__ == "__main__":
    unittest.main()
