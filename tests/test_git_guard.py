"""Tests of the git guard. Every rule has commands it must stop and similar ones it must let through.

The guard only reads the commands in these tables, nothing runs them.
"""

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import git_guard
finally:
    sys.path.remove(str(SCRIPTS))

GUARD = SCRIPTS / "git_guard.py"
OTHERS = "commands,confirm,attribution,edit,format,ide,review,session,context,history,loop"
STOP = "Tell the user what was refused and why"

# Built from parts, so that no scanner takes this file for a leak.
AWS_KEY = "AKIA" + "Q3EGRT7LUYH2WPSD"
GITHUB_TOKEN = "ghp" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1"
PASSWORD = "Zk8vQ2" + "mXr7TpLw"
FAKE_JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiJhcHAtMTcifQ" + ".Rk3pX9mWvT2rLp8ZsYb5"
FAKE_SECRETS = {
    "AWS access key": AWS_KEY,
    "AWS secret key": "aws_secret" + "_access_key = " + "k3JxQ9mWvT2rLp8ZsYb5Hd/Zk8vQ2mXr7TpLw5Nb",
    "GitHub token": GITHUB_TOKEN,
    "GitLab token": "glpat" + "-" + "k3JxQ9mWvT2rLp8ZsYb5",
    "Slack token": "xoxb" + "-" + "294857102934-kJh3GfD8sLq2",
    "Stripe live key": "sk" + "_live_" + "9fKq2LmZx7RtVb4NwYc8",
    "Anthropic key": "sk" + "-ant-" + "api03-Zk8vQ2mXr7TpLw5NbYc3",
    "OpenAI key": "sk" + "-proj-" + "R7tVb4NwYc89fKq2LmZx",
    "API key": "sk" + "-or-v1-" + "9f2c7a1be4d80356c1f7a92e4b6d8035",
    "Sentry address with a secret": "https" + "://" + "9f2c7a1be4d80356" * 2 + ":" + "1be4d80356c1f7a9" * 2
    + "@o17.ingest.sentry.io/42",
    "Google key": "AIza" + "SyD4kP9xQmW2rTvL7nZbYc5HsJ8gFu3Ea6B",
    "Google OAuth token": "ya29" + ".a0AfH6SMBx7QpLr5TzW3nYc6HsJ9b",
    "Docker token": "dckr" + "_pat_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9",
    "npm token": "npm" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1",
    "PyPI token": "pypi" + "-AgEIcHlwaS5vcmc" + "CJDk4Mjc1ZjQwLTk2YzgtNGQ2Yi1hMmE3LTk4ZWY3YjJk",
    "SendGrid key": "SG" + ".k3JxQ9mWvT2rLp8ZsYb5Hd" + ".Zk8vQ2mXr7TpLw5NbYc3R7tVb4NwYc89fKq2LmZxD4k",
    "JWT": "access_token: " + FAKE_JWT,
    "password in a connection string": "postgres" + f"://app:{PASSWORD}@db.internal/app",
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
}


class GuardCase(unittest.TestCase):
    """A clone on the branch `feature`, next to a bare origin whose default branch is `main`."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name).resolve()
        prefixes = ("GIT_", "TOOLKIT_", "CLAUDE_")
        cls.env = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
        cls.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", TOOLKIT_HOOKS_OFF=OTHERS)
        cls.env.update(CLAUDE_PLUGIN_DATA=str(cls.folder / "data"))
        base = cls.folder / "template"
        base.mkdir()
        cls.run_git("init", "--quiet", "--bare", "--initial-branch=main", "origin.git", cwd=base)
        cls.run_git("clone", "--quiet", "origin.git", "work", cwd=base)
        repo = base / "work"
        (repo / "src").mkdir()
        for name in ("app.py", "src/lib.py"):
            (repo / name).write_text("one\n", encoding="utf-8")
        cls.run_git("add", ".", cwd=repo)
        cls.run_git("commit", "--quiet", "--message", "first", cwd=repo)
        cls.run_git("push", "--quiet", "origin", "HEAD:main", cwd=repo)
        cls.run_git("remote", "set-head", "origin", "main", cwd=repo)
        cls.run_git("switch", "--quiet", "--create", "feature", cwd=repo)

    def setUp(self):
        self.base = self.folder / self._testMethodName
        shutil.copytree(self.folder / "template", self.base, symlinks=True)
        self.repo = self.base / "work"
        self.git("update-index", "--refresh")  # the copies are newer than the index

    @classmethod
    def run_git(cls, *args, cwd):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=cwd, env=cls.env, check=True, capture_output=True)

    def git(self, *args):
        self.run_git(*args, cwd=self.repo)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def fake_git(self, text):
        """Put a program in front of git that runs this shell code first. Returns the PATH that finds it."""
        folder = self.base / "bin"
        folder.mkdir()
        real = shutil.which("git")
        (folder / "git").write_text(f"#!/bin/sh\n{text}\nexec '{real}' \"$@\"\n", encoding="utf-8")
        (folder / "git").chmod(0o755)
        return f"{folder}{os.pathsep}{self.env['PATH']}"

    def run_hook(self, command, cwd=None, **env):
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
        event["cwd"] = str(cwd or self.repo) if not isinstance(cwd, int) else cwd
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "hook.py")],
            input=json.dumps(event), cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True, timeout=30,
        )

    def judge(self, command, cwd=None, **env):
        """Return the decision ("deny", "ask" or None) and its reason."""
        done = self.run_hook(command, cwd, **env)
        self.assertEqual((done.returncode, done.stderr), (0, ""), command)
        if not done.stdout:
            return None, ""
        output = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "PreToolUse")
        return output["permissionDecision"], output["permissionDecisionReason"]

    def check(self, table, reason="", **options):
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda command: self.judge(command, **options), table))
        for (command, expected), (decision, text) in zip(table.items(), answers):
            with self.subTest(command=command):
                self.assertEqual(decision, expected, text)
                self.assertEqual(STOP in text, expected == "deny")
                if expected:
                    self.assertIn(reason, text)

    def check_all(self, expected, commands, reason="", **options):
        self.check(dict.fromkeys(commands, expected), reason, **options)


class ForcePushTest(GuardCase):
    def test_force_push_is_denied(self):
        self.check_all(
            "deny",
            (
                "git push --force",
                "git push -f origin feature",
                "git push -fu origin feature",
                "git push -fo ci.skip origin feature",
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
            ),
            reason="--force-with-lease",
        )
        self.assertIn("needs the user's word first", self.judge("git push --force")[1])

    def test_commands_inside_commands(self):
        self.check_all(
            "deny",
            (
                "bash -c 'git push --force origin feat'",
                "bash <<'EOF'\ngit push --force origin feat\nEOF",
                "eval 'git push --force'",
                "echo 'git push --force origin feat' | ssh host",
                "ssh -tp 2222 host git push --force origin feat",
                "ssh -p 22 host -o BatchMode=yes git push --force origin feat",
                "/usr/bin/sudo -u root /usr/bin/git push --force origin feat",
                "doas git push --force",
                "sudo -iu root git push --force",
                "env -S 'git push --force'",
                "git submodule foreach git push --force",
                "git rebase --exec 'git push --force' main",
                "n=$((1 << 3)); git push --force",
                "git commit --allow-empty -m \"$(cat <<'EOF'\nmsg\nEOF)\" && git push --force origin feat",
                "aws-vault exec dev -- git push --force",
                "su - me -c 'git push --force'",
                "trap 'git push --force' EXIT",
                "f() { git push \"$@\"; }; f --force origin feat",
                "echo '--force origin feat' | xargs git push",
            ),
            reason="--force-with-lease",
        )

    def test_options_in_front_of_the_command(self):
        self.write("app.py", "two\n")
        self.check_all(
            "deny",
            (
                "git --namespace x push --force origin feat",
                "git --config-env a.b=C push --force origin feat",
                "git --attr-source HEAD push --force origin feat",
                "git --no-pager -P -c a.b=c push --force origin feat",
            ),
            reason="--force-with-lease",
        )
        self.check_all(
            "deny",
            ("git --attr-source HEAD reset --hard", "git --work-tree . reset --hard",
             f"cd .. && GIT_DIR='{self.repo}/.git' GIT_WORK_TREE='{self.repo}' git reset --hard"),
            reason="app.py",
        )

    def test_a_lease_asks(self):
        leases = (
            "git push --force-with-lease",
            "git push --force-with-lease --force-if-includes origin feature",
            "git push --force-with-lease=feature:abc123 origin HEAD",
        )
        self.check_all("ask", leases, reason="overwrites `feature` on the remote")
        # With `confirm` on the question is its own. This asks the guard alone, without the other modules.
        env = {**self.env, "TOOLKIT_HOOKS_OFF": OTHERS.replace("confirm,", "")}
        with mock.patch.dict(os.environ, env, clear=True):
            for command in leases:
                self.assertEqual(git_guard.judge_command(command, str(self.repo)), [], command)
            for command in ("git push --force-with-lease origin main", "git push --force-with-lease --force",
                            "git push --force-with-lease origin +feature", "git push --force-with-lease --all"):
                self.assertEqual(git_guard.judge_command(command, str(self.repo))[0][0], "deny", command)

    def test_similar_commands_pass(self):
        self.check_all(
            None,
            (
                "git push",
                "git push --dry-run --force",
                "git push -o force origin feature",
                "git push origin fix/f",
                "git log --grep 'git push --force'",
                "echo 'git push --force'",
                "git commit --allow-empty -m 'explain git push --force'",
                "git commit --allow-empty -m \"$(cat <<'EOF'\nStop `git push --force`; don't; git push -f\nEOF\n)\"",
                "git status # git push --force",
                "git push origin feature 2>&1",
                "git fetch --force",
                "git push --force --help",
                "cmd=(git push --force)\necho \"${cmd[@]}\"",
                "cat > t.md <<'EOF'\n\tEOF\ngit push --force\nEOF\ngit status",
                "find . -name '*.log' -exec grep -l 'git push --force' {} +",
                "ssh host 'cat >> log' <<EOF\ngit push --force\nEOF",
            ),
        )


class ProtectedBranchTest(GuardCase):
    def test_push_to_the_default_branch_is_denied(self):
        self.check_all(
            "deny",
            (
                "git push origin main",
                "git push origin HEAD:main",
                "git push origin feature:refs/heads/main",
                "git push --force-with-lease origin main",
                "git push --repo origin main",
                "git push origin 'refs/heads/*'",
                "git push origin --delete main",
                "git push origin -d feature main",
                "git push origin :main",
                "git checkout main && git push",
                "git switch main; git push origin HEAD",
                "ssh host git push origin main",
                "git push origin feature " + "x " * 500 + "main",
                "for b in feature main; do git push origin $b; done",
                "for b in {feature,main}; do git push origin \"HEAD:$b\"; done",
                "publish() { git push origin \"$1\"; }; publish main",
                "echo main | xargs git push origin",
                "B=main; git push origin ${B:?}",
                "git push origin $B:main",
                "git push origin \"${SRC:-HEAD}:main\"",
                "a() { b; }; b() { c; }; c() { d; }; d() { e; }; e() { git push origin main; }; a",
            ),
            reason="protected branch main",
        )
        self.assertIn("open a pull request", self.judge("git push origin main")[1])
        self.assertIn("deletes", self.judge("git push origin :main")[1])
        self.assertIn("deletes", self.judge("git push origin --delete main")[1])

    def test_every_branch_at_once_is_denied(self):
        self.check_all(
            "deny", ("git push --mirror", "git push --all", "git push --branches origin", "git push origin :"),
            reason="every branch",
        )

    def test_other_pushes_pass(self):
        self.check_all(
            None,
            (
                "git push -u origin feature",
                "git push -u origin HEAD",
                "git push origin main:feature",
                "git push origin --delete feature",
                "git push origin feature/main",
                "git push --tags",
                "git push origin tag main",
                "git push origin refs/tags/main",
                "git push --repo=origin feature",
                "git push \"$REMOTE\" feature",
                "B=$(git branch --show-current); git push -u origin \"$B\"",
                "for b in feature fix/x; do git push origin $b; done",
                "echo feature | xargs git push origin",
                "publish() { git push origin \"$1\"; }",
                "git push origin 'refs/tags/*'",
                "git push origin 'refs/heads/feat*'",
                "git push origin main --help",
                "git push -o main origin feature",
                "git push --all --dry-run",
            ),
        )

    def test_a_branch_that_the_text_does_not_show(self):
        self.check_all(
            "ask",
            (
                "git push origin $BRANCH",
                "git push origin \"${BRANCH:-main}\"",
                "git push origin \"${BRANCH:?}\"",
                "git push origin ${1:-main}",
                "git push origin --delete \"${BRANCH:-main}\"",
                "B=${BRANCH:-main}; git push origin \"$B\"",
                "git push origin \"HEAD:$(cat branch.txt)\"",
                "for b in $(git branch --format='%(refname:short)'); do git push origin $b; done",
                "git branch --merged | xargs git push origin --delete",
                "git branch --merged | xargs -I{} git push origin :{}",
                "xargs git push origin < branches.txt",
            ),
            reason="does not show which branch",
        )
        self.assertIn("(`$BRANCH`)", self.judge("git push origin $BRANCH")[1])
        self.check({"git push origin \"v$VERSION\"": None, "git push -u origin \"fix/$(date +%s)\"": None,
                    "git push origin \"ma$REST\"": "ask", "git push origin \"${SRC:-HEAD}:fix/x\"": None})
        self.check({"git push origin \"release/$V\"": "deny", "git push origin \"rel$V\"": "ask",
                    "git push origin \"fix/$V\"": None}, TOOLKIT_PROTECTED_BRANCHES="prod release/*")

    def test_a_push_without_a_target_uses_the_current_branch(self):
        self.git("switch", "--quiet", "main")
        self.check(
            {
                "git push": "deny",
                "git push origin": "deny",
                "git push -u origin HEAD": "deny",
                'git push -u origin "$(git branch --show-current)"': "deny",
                "bash -c 'git push'": "deny",
                "git switch -c topic && git push -u origin HEAD": None,
                "git checkout -b topic && git push": None,
                "git switch --create=topic && git push -u origin HEAD": None,
                "git switch -c topic && cd src && git push -u origin HEAD": None,
                "git checkout -b topic && git -C . push -u origin HEAD": None,
                "git branch topic && git checkout topic && git push -u origin HEAD": None,
                "git branch -m topic && git push -u origin HEAD": None,
                "git checkout feature && git checkout - && git push": "deny",
                "git checkout - && git push": None,
                "git checkout src && git push": "deny",
                "git push --tags": None,
            }
        )

    def test_the_first_push_to_an_empty_remote(self):
        self.run_git("init", "--quiet", "--bare", "empty.git", cwd=self.base)
        self.git("remote", "add", "new", str(self.base / "empty.git"))
        first = ("git push -u new main", "git push new HEAD:main", "git push --repo new main")
        self.check_all("ask", first, reason="first push to an empty remote, to main")
        self.check_all("ask", (f"git push {self.base / 'empty.git'} main",), reason="first push")
        on = OTHERS.replace("confirm,", "")
        found = self.judge("git push -u new main", TOOLKIT_HOOKS_OFF=on)
        self.assertEqual((found[0], found[1].count("Push ")), ("ask", 1), "only the question of `confirm`")
        self.assertIn("to new/main? This creates the branch there.", found[1])
        self.check_all("deny", ("git push --force new main", "git push new --delete main", "git push --all new",
                                "git push origin main", "git push gone main", "git push \"$REMOTE\" main"))
        self.git("push", "--quiet", "new", "feature")
        self.git("update-ref", "-d", "refs/remotes/new/feature")
        self.check_all("deny", first, reason="protected branch main")

    def test_a_first_push_that_may_go_elsewhere(self):
        """The remote that is empty has to be the one that gets the push."""
        self.run_git("init", "--quiet", "--bare", "empty.git", cwd=self.base)
        empty, full = str(self.base / "empty.git"), str(self.base / "origin.git")
        self.git("remote", "add", "new", empty)
        push = "git push new main"
        self.check_all("ask", (f"git remote -v && {push}", f"git remote show; {push}",
                                f"git config user.name x && {push}", f"git config --get user.email; {push}"), reason="first push")
        self.check_all(
            "deny",
            (f"git remote set-url new {full} && {push}", f"git config remote.new.url {full} && {push}",
             f"git -c remote.new.pushurl={full} push new main"),
            reason="protected branch main",
        )
        self.git("config", "remote.new.pushurl", full)
        self.check_all("deny", (push,), reason="protected branch main")
        self.git("config", "remote.new.pushurl", empty)
        self.git("config", "remote.new.url", full)
        self.check_all("ask", (push,), reason="first push")
        self.git("config", "--add", "remote.new.pushurl", full)
        self.check_all("deny", (push,), reason="protected branch main")

    def test_a_remote_that_does_not_answer(self):
        """Nobody knows whether it is empty, so the push stays refused, and in time."""
        self.git("remote", "add", "far", "git@far.invalid:me/x.git")
        for command in ("sh -c 'sleep 20'", "false", "sh -c 'echo ok; exit 1'"):
            with self.subTest(command=command):
                start = time.monotonic()
                self.check({"git push far main": "deny"}, reason="protected branch main", GIT_SSH_COMMAND=command)
                self.assertLess(time.monotonic() - start, 6)

    def test_a_branch_that_exists_only_on_the_remote(self):
        self.git("branch", "--quiet", "--delete", "--force", "main")
        self.check_all("deny", ("git checkout main && git push", "git checkout --track origin/main && git push"))

    def test_directories(self):
        self.run_git("clone", "--quiet", "origin.git", "other", cwd=self.base)  # is on main
        self.check(
            {
                "cd ../other && git push": "deny",
                "pushd ../other && git push": "deny",
                "git -C ../other push": "deny",
                "cd ../other && bash -c 'git push'": "deny",
                "test -d x && cd ../other; git push": "deny",
                "x=$(cd ../other && git push 2>&1)": "deny",
                f"cd -P {self.base}/other && git push origin HEAD": "deny",
                "pushd ../other && git pull && popd && git push": None,
                "(cd ../other && git pull) && git push": None,
                "cd ../other && git push origin feature": None,
                f"cd ../other && cd {self.repo} && git push": None,
                "/usr/bin/cd ../other && git push": None,
                'cd ../other/src && cd "$(git rev-parse --show-toplevel)" && git push': "deny",
                "for r in ../other; do git -C $r push; done": "deny",
                "for r in . ../other; do (cd $r && git push); done": "deny",
                "for r in . src; do (cd $r && git push); done": None,
            }
        )

    def test_a_directory_that_is_not_known(self):
        self.check_all(None, ('cd "$X" && git push', "cd ../nowhere && git push", "cd - && git push"))
        self.git("switch", "--quiet", "main")
        self.check_all(
            "deny",
            ('cd "$X" && git push', "cd ../nowhere && git push", "cd - && git push", "cd ../nowhere/a/b; git push",
             "popd; git push", 'git -C "$X" push'),
            reason="protected branch main",
        )
        # The text creates these directories, so the branch of this one says nothing about them.
        self.check_all(
            None,
            (
                "git clone https://example.com/me/new.git && cd new && git push",
                "git worktree add ../new -b topic && cd ../new && git push",
                "mkdir -p new/a && cd new/a && git init && git push",
            ),
        )

    def test_the_directory_of_the_event(self):
        """Without a usable one the guard judges where it runs itself, which is the directory of the session."""
        self.git("switch", "--quiet", "main")
        self.assertEqual(self.judge("cd .. && git push", cwd=self.repo / "src")[0], "deny")
        self.assertIsNone(self.judge("git push", cwd=self.base)[0])
        for cwd in (self.base / "missing", self.repo / "app.py", "work", 5):
            with self.subTest(cwd=cwd):
                self.assertEqual(self.judge("git push", cwd=cwd)[0], "deny")

    def test_the_branch_that_push_default_selects(self):
        self.git("branch", "--quiet", "--set-upstream-to=origin/main")
        self.check({"git push": None})
        self.git("config", "push.default", "upstream")
        self.check({"git push": "deny"})

    def test_which_branches_are_protected(self):
        self.check({"git push origin main": None, "git push origin prod": "deny", "git push origin release/2": "deny"},
                   TOOLKIT_PROTECTED_BRANCHES="prod, release/*")
        self.check({"git push origin main": None}, TOOLKIT_PROTECTED_BRANCHES="")
        self.check({"git push origin rel.1": "deny", "git push origin relx1": None}, TOOLKIT_PROTECTED_BRANCHES="rel.1")
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")
        self.git("remote", "set-head", "origin", "trunk")
        always = {"git push origin main": "deny", "git push origin master": "deny", "git push origin develop": None}
        self.check({**always, "git push origin trunk": "deny"})
        self.git("remote", "set-head", "origin", "--delete")
        self.check({**always, "git push origin trunk": None})
        self.git("config", "init.defaultBranch", "develop")
        self.check({**always, "git push origin develop": "deny"})


class LostWorkTest(GuardCase):
    REFUSED = (
        "git reset --hard",
        "git reset --hard origin/main",
        "git reset --hard HEAD~1",
        "sudo git reset --hard",
        "bash -c 'git reset --hard'",
        "/usr/bin/env git reset --hard",
        'cd "$(git rev-parse --show-toplevel)" && git reset --hard',
        "git stash list; git reset --hard",
        "git rebase --exec 'git reset --hard' main",
    )
    BROAD = (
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
    )

    def test_nothing_to_lose(self):
        self.write("new.txt", "new\n")
        self.check_all(None, self.BROAD + self.REFUSED)

    def test_uncommitted_changes(self):
        self.write("app.py", "two\n")
        self.write("src/lib.py", "two\n")
        self.check_all("ask", self.BROAD, reason="src/lib.py")
        self.check_all("deny", self.REFUSED, reason="src/lib.py")
        reason = self.judge("git reset --hard")[1]
        self.assertIn("2 files", reason)
        self.assertIn("Commit or copy them first", reason)
        self.check_all(
            None,
            (
                "git reset",
                "git reset --soft HEAD~1",
                "git checkout main",
                "git checkout -b other",
                "git checkout -- app.py",
                "git restore app.py",
                "git restore --staged .",
                "git checkout -p .",
                "git -C /nowhere reset --hard",
                "git commit --allow-empty -m 'git reset --hard'",
                "git stash && git reset --hard origin/main",
                "git stash push -m wip && git checkout .",
            ),
        )
        self.check_all("deny", ("git stash push app.py && git reset --hard", "git stash -p && git reset --hard"))

    def test_staged_changes_survive_a_restore_from_the_index(self):
        self.write("app.py", "two\n")
        self.git("add", "app.py")
        self.check(
            {"git checkout .": None, "git restore .": None, "git checkout HEAD .": "ask", "git reset --hard": "deny"}
        )

    def test_a_directory_that_is_not_known(self):
        commands = ("cd $SOMEWHERE && git reset --hard", 'git -C "$DIR" reset --hard', 'cd "$X" && git clean -fdx',
                    "ssh host 'cd /srv/app && git reset --hard origin/main'", "cd /nowhere; git reset --hard",
                    "git submodule foreach git clean -fdx")
        self.check_all("ask", commands + ('cd "$X" && git checkout .',), reason="could not be checked")
        self.write("app.py", "two\n")
        self.check_all("deny", ("cd $SOMEWHERE && git reset --hard",), reason="In the current directory")
        self.check_all(
            None,
            ("git clone https://example.com/me/new.git && cd new && git reset --hard abc123",
             'cd "$X" && git reset --soft HEAD~1', 'cd "$X" && git status'),
        )

    def test_a_pattern_for_many_repositories(self):
        """The files are not looked up, so these ask like an unknown directory."""
        self.write("app.py", "two\n")
        self.check_all(
            "ask",
            (
                'for r in */; do (cd "$r" && git reset --hard); done',
                'for r in */; do git -C "$r" reset --hard; done',
                'for r in */; do git -C "$r" clean -fd; done',
                'for r in */; do (cd "$r" && git checkout -f main); done',
                'for r in *; do (cd "$r" && git checkout .); done',
                'for r in ../*/work; do (cd "$r" && git reset --hard); done',
                "cd */ && git reset --hard",
                "ls | xargs -I{} git -C {} reset --hard",
                "ls | xargs -I% git -C % reset --hard",
                "ls | xargs -I{} sh -c 'cd {} && git reset --hard'",
                'for w in ./*; do git worktree remove --force "$w"; done',
            ),
            reason="could not be checked", cwd=self.base,
        )
        self.check_all(
            "ask",
            ('for r in */; do (cd "$r" && git add -A && git commit -m x && git push); done',
             'for r in */; do git -C "$r" push; done'),
            reason="does not show which branch", cwd=self.base,
        )
        self.check_all(None, ('for r in */; do (cd "$r" && git status && git pull); done',), cwd=self.base)
        self.write("app/[id]/page.py", "one\n")
        self.check_all("deny", ("cd app/[id] && git reset --hard",), reason="This throws away uncommitted changes")

    def test_a_new_repository(self):
        """Nothing is in it yet, whatever the current one holds."""
        self.write("app.py", "two\n")
        self.write("key.py", f"key = '{AWS_KEY}'\n")
        self.check_all(
            None,
            (
                'cd "$(mktemp -d)" && git init -q . && echo a > a && git add a && git commit -qm a && git reset --hard',
                "T=$(mktemp -d); cd $T; git init -q .; git clean -fdx",
                "T=$(mktemp -d); (cd $T && git init -q && git add -A && git commit -m x)",
                "T=$(mktemp -d /tmp/x.XXXX); cd $T/a; git init; git reset --hard",
                "T=$(mktemp -d); git clone . $T/r; cd $T/r; git reset --hard",
                "T=$(mktemp -d); git clone . $T/r; git -C $T/r reset --hard",
            ),
        )
        self.check_all("deny", ("T=$(mktemp -d); git reset --hard", "T=$(mktemp -d); cd $T; cd -; git reset --hard"))

    def test_a_stash_that_comes_back(self):
        self.check_all("ask", ("git stash pop && git reset --hard",), reason="brings back a stash")
        self.check_all(None, ("git stash pop && git status", "git stash pop; git reset"))

    def test_clean(self):
        self.check({"git clean -fd": None})
        self.write(".gitignore", "*.log\n")
        self.git("add", ".gitignore")
        self.write("run.log", "log\n")
        self.check({"git clean -fd": None})
        self.check_all("deny", ("git clean -fdx", "git clean -ffdX", "git -c k=v clean -fdx"), reason="run.log")
        self.write("notes.txt", "mine\n")
        self.write("draft/a.txt", "mine\n")
        self.check_all(
            "deny", ("git clean -f", "git clean --force -d", "sh -euo pipefail -c 'git clean -f'", "git clean -fe x"),
            reason="notes.txt",
        )
        self.check_all(
            None,
            (
                "git clean -n",
                "git clean -fdn",
                "git clean -f --dry-run",
                "git clean -f src",
                "git clean -e -f",
                "git clean -fd -e notes.txt -e draft",
                "git clean -fd --exclude=notes.txt --exclude=draft",
                "git stash -u && git clean -fd",
            ),
        )
        self.check_all("deny", ("git stash && git clean -fd", "git stash -u && git clean -fdx"))

    def test_stash_clear(self):
        self.check({"git stash clear": None})
        self.write("app.py", "two\n")
        self.git("stash")
        self.check({"git stash clear": "ask"}, reason="stash")
        self.check({"git stash list": None, "git stash drop": None, "git stash pop": None})

    def test_a_stash_that_the_command_makes_and_deletes(self):
        self.write("app.py", "two\n")
        self.check_all(
            "ask",
            ("git stash -u && git stash drop", "git stash; git pull; git stash clear",
             "git stash push app.py && git stash drop"),
            reason="puts changes on the stash",
        )
        self.check_all(None, ("git stash && git stash pop", "git stash; git stash list"))

    def test_deleting_tracked_files(self):
        commands = ("git rm -rf .", "git rm -f src/lib.py", "git rm --force -- 'src/*'")
        self.check_all(None, (*commands, "git rm src/lib.py"))
        self.write("src/lib.py", "two\n")
        self.git("add", "src/lib.py")
        self.check_all("ask", commands, reason="deletes 1 file with uncommitted changes")
        self.check_all(None, ("git rm -f app.py", "git rm -rf --cached .", "git rm -rfn ."))

    def test_other_ways_to_lose_a_working_tree(self):
        self.git("worktree", "add", "--quiet", "../extra")
        remove = ("git worktree remove --force ../extra", "git worktree remove -f ../extra")
        self.check_all(None, (*remove, "git read-tree -u --reset HEAD"))
        (self.base / "extra/notes.txt").write_text("mine\n", encoding="utf-8")
        self.write("app.py", "two\n")
        self.check_all("ask", remove, reason="notes.txt")
        self.check_all("ask", ("git read-tree -u --reset HEAD",), reason="app.py")
        self.check_all(None, ("git worktree remove ../extra", "git worktree list", "git read-tree HEAD"))

    def test_deleting_a_branch(self):
        self.check_all(
            "ask",
            ("git branch -D old", "git branch --delete --force old", "git branch -df old", "git branch -d -f old",
             "bash -c 'git branch -D old'"),
            reason="`old`",
        )
        self.assertIn("`a`, `b`", self.judge("git branch -D a b")[1])
        self.check_all(
            None,
            ("git branch -d old", "git branch --delete old", "git branch", "git branch -f old main",
             "git branch D", "git commit --allow-empty -m 'git branch -D x then go'"),
        )


class CommitTest(GuardCase):
    def test_no_verify(self):
        self.check_all(
            "ask",
            ("git commit --no-verify -m x", "git commit -nm x", "git commit -anm x", "git push --no-verify"),
            reason="--no-verify",
        )
        self.check({"git -c core.hooksPath=/dev/null commit -m x": "ask"}, reason="core.hooksPath")
        self.check_all(
            None,
            (
                "git commit -m -n",
                "git commit -mn",
                "git commit -m 'drop --no-verify'",
                "git commit --verbose -m x",
                "git push -n",
                "git log -n 3",
                "git commit -uno -m x",
                "git commit -S1A2Bn3 -m x",
            ),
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
            "aws_secret" + "_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            "aws_secret" + "_access_key = os.environ['AWS_SECRET_ACCESS_KEY']",
            "aws_secret" + "_access_key: ${AWS_SECRET_ACCESS_KEY}",
            "token = 'ghp_" + "x" * 36 + "'",
            "if '-----BEGIN " + "PRIVATE KEY-----' in text:",
            "-----BEGIN PUBLIC KEY-----",
            "task-list-item-with-a-long-name-2024a",
            "class='sk-loading-spinner-animation-2 sk-circle10-fade-animation'",
            "disk-4f9k2m7x1p8q3w6z5v0t",
            "sk-" + "your-key-goes-here-1234abcd",
            "sk-" + "short1a",
            "https" + "://" + "9f2c7a1be4d80356" * 2 + "@o17.ingest.sentry.io/42",
            "pk" + "_live_" + "9fKq2LmZx7RtVb4NwYc8",
            "postgres://app:app@localhost/app",
            "postgres://postgres:postgres@db:5432/app",
            "mysql://root:secret@127.0.0.1/app",
            "mysql://app:password@db/app",
            "DATABASE_URL=\"mysql://app:!ChangeMe!@127.0.0.1:3306/app?serverVersion=8.0\"",
            "postgres://app:${DB_PASSWORD}@db/app",
            "postgres://app:$DB_PASSWORD@db/app",
            "postgres://{user}:{password}@{host}/app",
            "postgres://%s:%s@%s/app",
            "mysql://app:<password>@db/app",
            *(f"postgres://app:{PASSWORD}@{host}/app" for host in ("localhost:5432", "127.0.0.1", "[::1]:5432", "db")),
            f"DATABASE_URL='mysql://app:{PASSWORD}@mysql-8'",
            f"redis://:{PASSWORD}@cache:6379/0",
            f"mongodb://app:{PASSWORD}@host.docker.internal:27017/app",
            "redis://localhost:6379/0",
            "redis://:@localhost",
            "mongodb+srv://cluster.example.net/app",
            "https://example.com:8080/@me",
            "xoxb" + "-your-slack-bot-token-here",
            "value = '" + FAKE_JWT + "'",
            "token = eyJhbGciOi",
        )
        self.write("config.py", "\n".join(lines) + "\n")
        self.git("add", "config.py")
        self.check({"git commit -m x": None})

    def test_only_what_goes_into_the_commit_counts(self):
        self.write("app.py", f"key = '{AWS_KEY}'\n")
        self.check_all(
            None,
            (
                "git commit -m x",
                "git add src && git commit -m x",
                "git commit --dry-run -a -m x",
                "git add app.py",
            ),
        )
        self.check_all(
            "ask",
            (
                "git commit -am x",
                "git commit -m x -- app.py",
                "git commit -m x app.py",
                "git add app.py && git commit -m x",
                "git add -A; git commit -m x",
                "git add -u && git commit -F - <<EOF\nx\nEOF",
                "git add -u && git commit -m \"$(cat <<'EOF'\nx\nEOF)\"",
                "cd src && git add ../app.py && git commit -m x",
                "bash -c 'git add -A && git commit -m x'",
            ),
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

    def test_other_keys_that_begin_like_that(self):
        for value in ("sk" + "-4f9k2m7x1p8q3w6z5v0t7b2n", "sk" + "-lf-3f2504e0-4f89-41d3-9a0c-0305e82c3301"):
            with self.subTest(value=value):
                self.write("compose.yml", f"environment:\n  OPENROUTER_API_KEY={value}\n")
                self.git("add", "compose.yml")
                self.check({"git commit -m x": "ask"}, reason="compose.yml:2 (API key)")

    def test_file_names(self):
        private = (".env", "config/.env.production", "id_ed25519", "certs/server.p12", "certs/server.key",
                   "credentials.json", "config/credentials.yml", "client_secret_12.json", "service-account-prod.json",
                   "config/secrets.yaml", "aws/credentials", "secrets.xml", "credentials.ini", "secrets.env", ".htpasswd", ".netrc", ".pgpass", "config/master.key")
        for name in private:
            self.write(name, "A=1\n")
            self.git("add", "--force", name)
            decision, reason = self.judge("git commit -m x")
            with self.subTest(name=name):
                self.assertEqual(decision, "ask")
                self.assertIn(name, reason)
            self.git("rm", "--quiet", "--cached", name)
        harmless = (".env.example", ".env.test", ".env.feature", ".env.demo", ".envrc", "id_rsa.pub", "locale/en.key",
                    "environment.ts", "tests/fixtures/credentials.json", "tests/server.key", "docs/credentials.md",
                    "chart/templates/secrets.yaml", "src/secrets.py", "public.pem", "src/credentials.ts", "bin/secrets", "tests/credentials",
                    "src/secrets.go")
        for name in harmless:
            self.write(name, "A=1\n")
            self.git("add", "--force", name)
        self.check({"git commit -m x": None})

    def test_a_certificate_counts_only_with_a_private_key(self):
        self.write("server.pem", "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n")
        self.git("add", ".")
        self.check({"git commit -m x": None})
        self.write("server.pem", "-----BEGIN " + "PRIVATE KEY-----\nMIIB\n")
        self.git("add", ".")
        self.check({"git commit -m x": "ask"}, reason="server.pem:1 (private key)")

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
        decision, reason = self.judge("git commit --no-verify -m x && git branch -D old")
        self.assertEqual(decision, "ask")
        self.assertIn("--no-verify", reason)
        self.assertIn("`old`", reason)
        decision, reason = self.judge("git branch -D old; git push origin main; git push --force")
        self.assertEqual((decision, reason.count(STOP)), ("deny", 1))
        self.assertIn("protected branch main", reason)
        self.assertIn("--force-with-lease", reason)
        self.assertNotIn("`old`", reason)

    def test_check_command(self):
        for command in ("git toolkit-hook-check", "git toolkit-hook-check 2>&1"):
            self.assertEqual(self.judge(command), ("deny", "toolkit hooks are active"))

    def test_what_cannot_be_read(self):
        self.check_all(
            "ask",
            (
                "git push --force 'unbalanced",
                'git commit -m "unbalanced',
                "git clean -fd 'unbalanced",
                "git reset 'unbalanced",
                "git branch -D x 'unbalanced",
                "x=$(git push origin main",
                "cat <<EOF\ngit push",
            ),
            reason="could not be read",
        )
        self.check_all("deny", ("git push --force; echo 'unbalanced",))
        self.check_all(None, ("git status 'unbalanced", "echo 'unbalanced", "echo digit; push 'unbalanced"))

    def test_switching_off(self):
        for value in ("git", "all", "loop,git", "LOOP, ALL"):
            self.check({"git push --force": None, "git toolkit-hook-check": None},
                       TOOLKIT_HOOKS_OFF=f"{OTHERS},{value}")
        self.check({"git push --force": "deny"}, TOOLKIT_HOOKS_OFF=OTHERS)

    def test_outside_a_repository(self):
        self.check({"git push --force": "deny"}, cwd=self.base)
        self.check_all(None, ("git commit -m x", "git reset --hard", "git clean -fd", "git push"), cwd=self.base)

    def test_a_failure_lets_the_command_through(self):
        done = self.run_hook("git push origin HEAD", PATH="/nowhere")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("git_guard", done.stderr)

    def test_a_failure_keeps_the_other_reasons(self):
        self.assertEqual(self.judge("git add /outside && git commit -m x; git push origin main")[0], "deny")

    def test_what_git_cannot_answer_is_asked(self):
        self.write("app.py", "two\n")
        self.git("add", "app.py")
        self.write("app.py", "three\n")
        for name in (self.repo / ".git/objects").glob("??/*"):
            name.unlink()
        self.check({"git commit -m x": "ask"}, reason="could not be searched for secrets")
        path = self.fake_git('case " $* " in *" status "*) exit 1;; esac')
        self.check({"git reset --hard": "ask", "git checkout .": "ask"}, reason="could not be checked", PATH=path)

    def test_a_slow_git(self):
        """All calls together have to end before Claude Code stops waiting for the hook."""
        path = self.fake_git('case " $* " in *" diff "*|*" ls-files "*) sleep 3.5;; esac')
        start = time.perf_counter()
        self.check({"git add -A && git commit -m x": "ask"}, reason="did not answer in time", PATH=path)
        self.assertLess(time.perf_counter() - start, 9.5)

    def test_everyday_commands_pass(self):
        self.write("app.py", "two\n")
        self.check_all(
            None,
            (
                "git status --short && git diff",
                "git fetch origin && git rebase origin/main",
                "git pull --rebase",
                "git log --oneline origin/main..HEAD | head -20",
                "git switch -c fix/x && git add app.py && git commit -m 'fix: x' && git push -u origin fix/x",
                "git reset HEAD~1",
                "git reset -- app.py",
                "git stash && git pull && git stash pop",
                "git merge --abort",
                "git worktree remove ../x",
                "git tag v1 && git push origin v1",
                "for b in a b; do git branch -d $b; done",
                "git show HEAD:app.py > /dev/null",
            ),
        )

    def test_many_commits_in_a_loop(self):
        """What git answers is kept, or else every round asks again about all rounds before it."""
        body = 'echo $i > f$i.txt; git add f$i.txt; git commit -q -m "c$i"'
        self.check_all(None, (f"for i in {' '.join(map(str, range(12)))}; do {body}; done",))

    def test_large_commands(self):
        self.check_all("deny", ("git push origin" + " feature" * 4000 + " main", "git status; " * 5000 + "git push -f"))

    def test_python_3_9_can_read_the_script(self):
        ast.parse(GUARD.read_text(encoding="utf-8"), feature_version=(3, 9))


class ScanTest(GuardCase):
    def scan(self, *args, cwd=None, **env):
        done = subprocess.run(
            [sys.executable, "-B", str(GUARD), "scan", *args],
            cwd=cwd or self.repo, env={**self.env, **env}, capture_output=True, text=True, timeout=30,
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

    def test_forms_of_connection_strings_and_assignments(self):
        schemes = ("mongodb", "mongodb+srv", "postgres", "postgresql", "postgresql+psycopg2", "mysql", "mariadb",
                   "redis", "rediss", "amqp", "smtp", "sftp")
        strings = [f"url={scheme}://app:{PASSWORD}@db.internal/app" for scheme in schemes]
        strings += [f"redis://:{PASSWORD}@{host}" for host in ("10.0.0.5", "db.internal:6379", "$DB_HOST", "{host}")]
        strings += [f"local redis://:{PASSWORD}@cache and redis://:{PASSWORD}@db.internal",
                    f"mysql://app:{PASSWORD}@{PASSWORD}@db.internal/app"]
        key = "k3JxQ9mWvT2rLp8ZsYb5Hd/Zk8vQ2mXr7TpLw5Nb"
        keys = ["AWS_SECRET" + f"_ACCESS_KEY={key}", "'aws_secret" + f"_access_key' => '{key}',",
                '"secretAccess' + f'Key": "{key}"', "e['AWS_SECRET" + f"_ACCESS_KEY'] = '{key}'"]
        tokens = [f'"token": "{FAKE_JWT}"', f"Authorization: Bearer {FAKE_JWT}", f"JWT_SECRET={FAKE_JWT}"]
        self.write("all.txt", "\n".join(strings + keys + tokens) + "\n")
        kinds = ["password in a connection string"] * len(strings) + ["AWS secret key"] * 4 + ["JWT"] * 3
        expected = "".join(f"all.txt:{number} ({kind})\n" for number, kind in enumerate(kinds, 1))
        self.assertEqual(self.scan(), (1, expected))

    def test_a_long_line(self):
        """A bundle holds everything in one line, and the patterns must not take longer with its length squared."""
        self.write("bundle.js", ("https://a:b/c secret token = 'eyJ' auth" + "x" * 60) * 15_000)
        self.assertEqual(self.scan(), (0, "No known secret formats found.\n"))

    def test_commits(self):
        self.write("app.py", f"{AWS_KEY}\n")
        self.git("commit", "--quiet", "--all", "--message", "leak")
        self.write("app.py", "one\n")
        self.git("commit", "--quiet", "--all", "--message", "remove it")
        self.assertEqual(self.scan("--commits", "origin/main..HEAD"), (1, "app.py:1 (AWS access key)\n"))
        self.assertEqual(self.scan("--commits", "HEAD~1..HEAD")[0], 0)

    def test_a_merge_also_with_an_old_git(self):
        """What someone writes while resolving a merge is in no other commit. Before 2.35, git has no `remerge`."""
        self.git("commit", "--quiet", "--allow-empty", "--message", "mine")
        self.git("switch", "--quiet", "--create", "side", "main")
        self.git("commit", "--quiet", "--allow-empty", "--message", "theirs")
        self.git("merge", "--quiet", "--no-ff", "--no-commit", "feature")
        self.write("app.py", f"{AWS_KEY}\n")
        self.git("commit", "--quiet", "--all", "--message", "merge")
        old = self.fake_git('case " $* " in *remerge*) echo "fatal: invalid value" >&2; exit 128;; esac')
        for env in ({}, {"PATH": old}):
            with self.subTest(env=env):
                self.assertEqual(self.scan("--commits", "main..HEAD", **env), (1, "app.py:1 (AWS access key)\n"))
                self.assertEqual(self.scan("--commits", "nowhere..HEAD", **env)[0], 2)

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

    def test_without_scan_it_explains_itself(self):
        command = [sys.executable, "-B", str(GUARD)]
        done = subprocess.run(command, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("usage", done.stderr)


if __name__ == "__main__":
    unittest.main()
