"""Tests of the commands of `gh stack` and `glab stack`: what each of them does, that their commits need the same
yes and the same search as `git commit`, and that their pushes and changes of pull requests are asked or refused.

The hooks only read the commands, nothing runs them: neither tool has to be installed.
"""

import json
import sys
import unittest
from pathlib import Path

from test_approvals import HOOKS, NONE, REVISE, SUBJECT, TRAILER, HookCase

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
sys.path[:0] = [str(PLUGIN / "scripts"), str(PLUGIN / "skills/doctor/scripts")]
try:
    import check
    import shell
    import stacks
finally:
    del sys.path[:2]

# Built from parts, so that no scanner takes this file for a leak.
TOKEN = "ghp" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1"
SECRET = f"TOKEN = '{TOKEN}'\n"
MOVED = "An earlier part of the same command changes the branch"
LEASE = "unless someone has pushed there since the last fetch"
FORCED = "The lease only makes sure"  # what the hook `git` says about a force push
UNATTENDED = "Nothing is committed, pushed or published during this run."


def read(command):
    (words,) = shell.walk(command, "/")
    return stacks.read(words)


class ReadTest(unittest.TestCase):
    def check(self, tool, table):
        """Each command has to give (verb, effect, moves)."""
        for command, expected in table.items():
            with self.subTest(command=command):
                stack = read(command)
                self.assertIsNotNone(stack)
                self.assertEqual((stack.tool, stack.verb, stack.effect, stack.moves), (tool, *expected))

    def test_gh(self):
        self.check(
            "gh",
            {
                "gh stack add -m x": ("add", "commit", True),
                "gh stack add --message x name": ("add", "commit", True),
                "gh stack add --message=x": ("add", "commit", True),
                "gh stack add -A": ("add", "commit", True),
                "gh stack add --all name": ("add", "commit", True),
                "gh stack add -u": ("add", "commit", True),
                "gh stack add --update": ("add", "commit", True),
                "gh stack add -Am x": ("add", "commit", True),
                "gh stack add -A -m ''": ("add", "commit", True),
                "gh stack add": ("add", "local", True),
                "gh stack add name": ("add", "local", True),
                "gh stack add -m '' name": ("add", "local", True),
                "gh stack add --all=false name": ("add", "local", True),
                "gh stack push": ("push", "push", False),
                "gh stack sync": ("sync", "push", True),
                "gh stack submit": ("submit", "both", True),
                "gh stack link 1 2": ("link", "link", False),
                "gh stack merge 2": ("merge", "request", False),
                "gh stack unstack": ("unstack", "request", False),
                "gh stack delete": ("unstack", "request", False),
                "gh stack unstack --local": ("unstack", "local", False),
                "gh stack delete --local": ("unstack", "local", False),
                "gh stack unstack --local=false": ("unstack", "request", False),
                "gh stack alias": ("alias", "alias", False),
                "gh stack alias gs": ("alias", "alias", False),
                "gh stack alias --remove": ("alias", "local", False),
                "gh stack alias --remove=false": ("alias", "alias", False),
                "gh stack init": ("init", "local", True),
                "gh stack view": ("view", "local", False),
                "gh stack checkout 3": ("checkout", "local", True),
                "gh stack modify": ("modify", "local", True),
                "gh stack rebase": ("rebase", "local", True),
                "gh stack up": ("up", "local", True),
                "gh stack down 2": ("down", "local", True),
                "gh stack top": ("top", "local", True),
                "gh stack bottom": ("bottom", "local", True),
                "gh stack trunk": ("trunk", "local", True),
                "gh stack switch": ("switch", "local", True),
                "gh stack feedback": ("feedback", "local", False),
                "gh stack help add": ("help", "local", False),
                "gh stack completion zsh": ("completion", "local", False),
                "gh stack create x": ("create", "unknown", True),
                "gh stack publish": ("publish", "unknown", True),
                "gh extension exec stack push": ("push", "push", False),
                "gh extensions exec stack push": ("push", "push", False),
                "gh ext exec stack add -m x": ("add", "commit", True),
                "gh -R o/n stack push": ("push", "push", False),
                "gh stack --repo o/n push": ("push", "push", False),
                "/opt/homebrew/bin/gh stack push": ("push", "push", False),
            },
        )

    def test_glab(self):
        self.check(
            "glab",
            {
                "glab stack save -m x": ("save", "commit", True),
                "glab stack amend -m x": ("amend", "commit", True),
                "glab stacks save": ("save", "commit", True),
                "glab -R o/n stack save -m x": ("save", "commit", True),
                "glab stack -R o/n amend -m x": ("amend", "commit", True),
                "glab stack sync": ("sync", "both", True),
                "glab stack sync --skip-mr-creation": ("sync", "push", True),
                "glab stack sync --skip-mr-creation=false": ("sync", "both", True),
                "glab stack sync --skip-push": ("sync", "local", True),
                "glab stack sync --skip-push --skip-mr-creation": ("sync", "local", True),
                "glab stack sync --skip-push=false": ("sync", "both", True),
                "glab stack sync --label --skip-push": ("sync", "both", True),  # the name of a label
                "glab stack sync -a --skip-mr-creation": ("sync", "both", True),
                "glab stack reorder": ("reorder", "request", True),
                "glab stack reorder --continue": ("reorder", "request", True),
                "glab stack reorder --abort": ("reorder", "local", True),
                "glab stack create x": ("create", "local", False),
                "glab stack new x": ("create", "local", False),
                "glab stack first": ("first", "local", True),
                "glab stack last": ("last", "local", True),
                "glab stack next": ("next", "local", True),
                "glab stack prev": ("prev", "local", True),
                "glab stack move": ("move", "local", True),
                "glab stack switch x": ("switch", "local", True),
                "glab stack infer HEAD~2..HEAD": ("infer", "local", True),
                "glab stack list": ("list", "local", False),
                "glab stack ls": ("list", "local", False),
                "glab stack delete": ("delete", "local", False),
                "glab stack help": ("help", "local", False),
                "glab stack publish": ("publish", "unknown", True),
            },
        )

    def test_what_is_no_command_of_a_stack(self):
        for command in (
            "gh stack",
            "glab stacks",
            "gh stack --help",
            "gh stack add --help",
            "gh stack push -h",
            "glab stack save -h",
            "gh pr create",
            "glab mr create",
            "gh stacks add -m x",
            "gh extension exec other add",
            "gh extension install github/gh-stack",
            "git stack add",
            "echo gh stack add -m x",
        ):
            with self.subTest(command=command):
                self.assertIsNone(read(command))

    def test_what_only_looks_like_a_request_for_help(self):
        for command, effect in {
            "gh stack push -h=false": "push",
            "gh stack push --help=false": "push",
            "gh stack submit -h=0": "both",
            "gh stack merge 7 --yes -h=false": "request",
            "glab stack sync -h=F": "both",
            "glab stack save -m x -h=false": "commit",
            "gh stack add -m -h": "commit",  # the message
            "gh stack add -mhotfix": "commit",
            "glab stack save -m x -- -h": "commit",  # a file
            "gh stack publish -mhotfix": "unknown",
            "glab stack publish -xh": "unknown",
        }.items():
            with self.subTest(command=command):
                stack = read(command)
                self.assertIsNotNone(stack)
                self.assertEqual(stack.effect, effect)
        for command in ("gh stack -h push", "gh stack add -m x -h", "gh stack publish -h", "gh stack publish --help"):
            with self.subTest(command=command):
                self.assertIsNone(read(command))

    def test_what_goes_into_a_commit(self):
        """Each command has to give (message, amend, paths, takes)."""
        for command, expected in {
            "glab stack save -m x -h=false new.py": ("x", False, ["new.py"], "paths"),
            "glab stack save -m x -a=false new.py": ("x", False, ["new.py"], "paths"),
            "gh stack add -m x": ("x", False, [], "staged"),
            "gh stack add -m a -m b name": ("b", False, [], "staged"),
            "gh stack add -A name": (None, False, [], "all"),
            "gh stack add -u": (None, False, [], "tracked"),
            "gh stack add -um x": ("x", False, [], "tracked"),
            "gh stack add -A -m ''": ("", False, [], "all"),
            "glab stack save": (None, False, [], "staged"),
            "glab stack save -m x": ("x", False, [], "staged"),
            "glab stack save -d one": ("one", False, [], "staged"),
            "glab stack save --description=two": ("two", False, [], "staged"),
            "glab stack save -R o/n -m x": ("x", False, [], "staged"),
            "glab stack save -m x a.py b.py": ("x", False, ["a.py", "b.py"], "paths"),
            "glab stack save -m x -- -a.py": ("x", False, ["-a.py"], "paths"),
            "glab stack save -am x a.py": ("x", False, [], "tracked"),
            "glab stack save --all -m x": ("x", False, [], "tracked"),
            "glab stack amend -m x": ("x", True, [], "staged"),
            "glab stack amend . --message x": ("x", True, ["."], "paths"),
            "glab stack amend --reword -m x": ("x", True, [], "nothing"),
            "glab stack amend --reword=false -m x": ("x", True, [], "staged"),
            "gh stack add name": (None, False, [], "nothing"),
            "gh stack push": (None, False, [], "nothing"),
        }.items():
            with self.subTest(command=command):
                stack = read(command)
                self.assertEqual((stack.message, stack.amend, list(stack.paths), stack.takes), expected)

    def test_the_doctor_looks_for_the_module(self):
        self.assertIn("scripts/stacks.py", check.hook_modules())


class StackCommitTest(HookCase):
    only = ("confirm", "attribution", "review")

    def test_the_question_shows_the_message(self):
        self.check_questions(
            {
                "gh stack add -m 'fix: a bug' name": ("Commit on top of feature with this message?", "fix: a bug"),
                "gh stack add -um 'fix: a bug'": ("Commit on top of feature with this message?", "fix: a bug"),
                "gh extension exec stack add -m 'fix: a bug'": ("Commit on top of feature", "fix: a bug"),
                "glab stack save -m 'fix: a bug'": ("Commit on top of feature with this message?", "fix: a bug"),
                "glab stacks save -d 'fix: a bug'": ("Commit on top of feature with this message?", "fix: a bug"),
                "glab stack amend -m 'fix: a bug'": ("Amend the last commit on feature", "fix: a bug"),
                "glab stack amend --reword -m 'fix: a bug'": ("Amend the last commit on feature", "fix: a bug"),
                "gh stack add -m \"$(cat <<'EOF'\nfix: a bug\n\nWhy.\nEOF\n)\"": ("fix: a bug\n\nWhy.",),
                "glab stack save -m \"$MESSAGE\"": ("could not be read", "variable $MESSAGE"),
                "cd \"$SOMEWHERE\" && gh stack add -m x": ("in a directory that the command does not name",),
                "gh stack add -m 'fix: a bug": ("could not be read",),
                "glab stack amend -m 'fix: a bug": ("could not be read",),
            }
        )
        self.assertEqual(self.judge("gh stack add -m x", tool="Monitor")[0], "ask")
        self.assertEqual(self.judge("gh stack add -m x", TOOLKIT_HOOKS_OFF="confirm")[0], None)

    def test_a_yes(self):
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        self.check(
            {
                f"gh stack add -m '{SUBJECT}' name": "allow",
                f"gh extension exec stack add -m '{SUBJECT}'": "allow",
                f"glab stack save -m '{SUBJECT}'": "allow",
                f"gh stack view && gh stack add -m '{SUBJECT}'": None,  # the rest needs the usual permission
                f"gh stack add -m '{SUBJECT}' -m 'More.'": "ask",
                "gh stack add -m 'fix: something else'": "ask",
                "glab stack save -m 'fix: something else'": "ask",
                f"glab stack amend -m '{SUBJECT}'": "ask",  # the dialog says nothing about amending
                f"glab stack amend --reword -m '{SUBJECT}'": "ask",
            }
        )
        self.assertEqual(self.judge(f"gh stack add -m '{SUBJECT}'", tool="Monitor")[0], None)

    def test_a_yes_to_amend(self):
        self.ask("Commit", f"Amend the last commit with this message? {SUBJECT}")
        self.check({f"glab stack amend -m '{SUBJECT}'": "allow"})

    def test_files_that_change_after_the_yes(self):
        repo = self.new_clone("changing")
        for name in ("a.txt", "b.txt"):
            self.write(f"changing/{name}", "one\n")
        self.git("add", "--all", cwd=repo)
        self.git("commit", "--quiet", "--message", "files", cwd=repo)
        self.write("changing/a.txt", "staged\n")
        self.git("add", "a.txt", cwd=repo)
        self.ask("Commit", f"Amend the last commit with this message? {SUBJECT}", cwd=repo)
        add, save = f"gh stack add -m '{SUBJECT}'", f"glab stack save -m '{SUBJECT}'"
        commands = (add, f"{add} -u", f"{add} -A", save, f"{save} -a", f"{save} a.txt", f"{save} b.txt")
        self.check(dict.fromkeys(commands, "allow"), cwd=repo)

        def changed(expected):
            """`expected` are the commands that have to name these files, by the files."""
            for command, decision, reason in self.judge_all(expected, cwd=repo):
                with self.subTest(command=command):
                    self.assertEqual(decision, "ask" if expected[command] else "allow", reason)
                    named = reason.partition("Changed since your yes: ")[2].partition("\n")[0]
                    self.assertEqual(named, expected[command])

        (repo / "new.txt").write_text("new\n", encoding="utf-8")
        changed({add: "", f"{add} -u": "", f"{add} -A": "new.txt", f"{save} -a": "", f"{save} new.txt": "new.txt"})
        (repo / "new.txt").unlink()
        (repo / "b.txt").write_text("two\n", encoding="utf-8")
        changed(
            {
                add: "",
                save: "",
                f"{add} -u": "b.txt",
                f"{add} -A": "b.txt",
                f"{save} -a": "b.txt",
                f"{save} -a a.txt": "b.txt",
                f"{save} a.txt": "",
                f"{save} b.txt": "b.txt",
                f"{save} .": "b.txt",
                f'{save} "$FILE"': "b.txt",
            }
        )
        (repo / "a.txt").write_text("written after the yes\n", encoding="utf-8")
        changed({f"{save} -a": "a.txt, b.txt", add: "a.txt", f"glab stack amend --reword -m '{SUBJECT}'": ""})

    def test_an_editor_would_open(self):
        commands = (
            "gh stack add -A name",
            "gh stack add -u",
            "gh stack add -A -m ''",
            "glab stack save",
            "glab stack amend",
        )
        self.check_questions(dict.fromkeys(commands, ("could not be read", "editor")))
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.judge(command, agent="toolkit:developer")[0], "deny")
        self.loop(dict.fromkeys(commands, "deny"))

    def test_what_commits_nothing(self):
        self.check(
            dict.fromkeys(
                (
                    "gh stack add",
                    "gh stack add name",
                    "gh stack add -m '' name",
                    "gh stack add --help",
                    "gh stack view",
                    "gh stack up",
                    "gh stack checkout 3",
                    "gh stack rebase",
                    "gh stack unstack --local",
                    "gh stack alias --remove",
                    "glab stack create x",
                    "glab stack list",
                    "glab stack next",
                    "glab stack sync --skip-push",
                    "glab stack reorder --abort",
                ),
                None,
            ),
            agent="toolkit:developer",
        )

    def test_a_credit(self):
        for command in (
            f"gh stack add -m 'fix: a bug\n\n{TRAILER}'",
            f"gh stack add -A -m x -m '{TRAILER}'",
            f"glab stack save -m 'fix: a bug\n\n{TRAILER}'",
            f"glab stack amend -d 'fix: a bug\n\n{TRAILER}'",
            f"GIT_AUTHOR_NAME={TRAILER.split()[1]} glab stack save -m x",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command)[0], "deny")

    def test_an_agent(self):
        self.ask("Commit", "Commit with this message? fix: a bug")
        # What another agent gets, to which the yes of the user still applies
        for command, other in {
            "gh stack add -m 'fix: a bug'": "allow",
            "glab stack save -m 'fix: a bug'": "allow",
            "glab stack amend -m x": "ask",
        }.items():
            with self.subTest(command=command):
                decision, reason = self.judge(command, agent="toolkit:developer")
                self.assertEqual(decision, "deny")
                self.assertIn("Report that the work is ready.", reason)
                self.assertEqual(self.judge(command, agent="general-purpose")[0], other)

    def loop(self, table):
        """Judge while a loop runs."""
        state = self.base / "data/loops" / f"{self.session}.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"paused": False}), encoding="utf-8")
        off = ",".join(name for name in HOOKS if name not in (*self.only, "loop"))
        self.check(table, TOOLKIT_HOOKS_OFF=off)

    def test_a_running_loop(self):
        self.ask("Commit", "Commit with this message? fix: a bug")
        self.loop({"gh stack add -m 'fix: a bug'": "deny", "glab stack save -m 'fix: a bug'": "deny"})

    def test_a_commit_and_a_push_in_one_call(self):
        for command in ("gh stack add -m x && git push", "git push; glab stack save -m x"):
            with self.subTest(command=command):
                decision, reason = self.judge(command)
                self.assertEqual(decision, "deny")
                self.assertIn("Run them as separate commands", reason)

    def test_the_review(self):
        repo, command = self.new_clone("reviewed"), f"gh stack add -m '{SUBJECT}'"
        self.assertIn(NONE, self.judge(command, cwd=repo)[1])
        event = {"hook_event_name": "SubagentStop", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.run_hook({**event, "cwd": str(repo), "last_assistant_message": "A bug.\n\nVERDICT: revise"})
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        decision, reason = self.judge(command, cwd=repo)
        self.assertEqual(decision, "ask", "the question had no line about the review")
        self.assertIn(REVISE, reason)
        self.ask("Commit", f"Commit with this message? {SUBJECT}\n{REVISE}", cwd=repo)
        self.assertEqual(self.judge(command, cwd=repo)[0], "allow")


class StackSecretTest(HookCase):
    only = ("git",)

    def setUp(self):
        super().setUp()
        self.clone = self.new_clone(self._testMethodName)
        self.write(f"{self._testMethodName}/app.py", "one\n")
        self.git("add", "app.py", cwd=self.clone)
        self.git("commit", "--quiet", "--message", "files", cwd=self.clone)

    def secrets(self, name, asked, passed):
        """The first commands have to ask about a secret in this file, the others have to pass."""
        table = {**dict.fromkeys(asked, True), **dict.fromkeys(passed, False)}
        for command, decision, reason in self.judge_all(table, cwd=self.clone):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask" if table[command] else None, reason)
                if table[command]:
                    self.assertIn(f"seems to contain a secret: {name}", reason)

    def test_a_staged_file(self):
        self.write(f"{self._testMethodName}/new.py", SECRET)
        self.git("add", "new.py", cwd=self.clone)
        self.secrets(
            "new.py",
            (
                "gh stack add -m x",
                "gh stack add -um x",
                "gh stack add -Am x",
                "gh extension exec stack add -m x",
                "glab stack save -m x",
                "glab stack save",
                "glab stack save -a",
                "glab stack save app.py",
                "glab stack amend -m x",
            ),
            (
                "glab stack amend --reword -m x",
                "gh stack add name",
                "gh stack view",
                "glab stack sync --skip-push",
                "gh stack add --help -m x",
            ),
        )

    def test_a_tracked_file(self):
        self.write(f"{self._testMethodName}/app.py", SECRET)
        self.secrets(
            "app.py",
            (
                "gh stack add -u",
                "gh stack add -um x",
                "gh stack add -A name",
                "glab stack save -a -m x",
                "glab stack amend --all",
                "glab stack save app.py -m x",
                "glab stack save . -m x",
                "git add app.py && gh stack add -m x",
                "git add -u && glab stack save -m x",
            ),
            ("gh stack add -m x", "glab stack save -m x", "glab stack amend --reword -m x", "gh stack add name"),
        )

    def test_a_new_file(self):
        self.write(f"{self._testMethodName}/new.py", SECRET)
        self.secrets(
            "new.py",
            (
                "gh stack add -A name",
                "gh stack add --all -m x",
                "glab stack save new.py -m x",
                "glab stack amend . -m x",
                "glab stack save -m x -- new.py",
                "git add new.py && gh stack add -m x",
                "git add -A && glab stack save -m x",
            ),
            (
                "gh stack add -m x",
                "gh stack add -um x",
                "glab stack save -m x",
                "glab stack save -a -m x",
                "glab stack save -a new.py -m x",
                "glab stack save app.py -m x",
                "glab stack amend --reword -m x",
            ),
        )

    def test_no_verify(self):
        for command, expected in {
            "glab stack save --no-verify -m x": "commit",
            "glab stack amend -m x --no-verify": "commit",
            "glab stack amend --reword --no-verify -m x": "commit",
            "glab stack sync --no-verify": "push",
            "glab stack sync --skip-mr-creation --no-verify": "push",
            "glab stack save --no-verify=false -m x": None,
            "glab stack sync --help --no-verify": None,
        }.items():
            with self.subTest(command=command):
                decision, reason = self.judge(command, cwd=self.clone)
                self.assertEqual(decision, "ask" if expected else None, reason)
                if expected:
                    self.assertIn(f"`--no-verify` skips the checks this project runs before a {expected}.", reason)
        # This hook asks about the force push here, because `confirm` is off, and says nothing about `--no-verify`
        decision, reason = self.judge("glab stack sync", cwd=self.clone)
        self.assertEqual(decision, "ask", reason)
        self.assertNotIn("--no-verify", reason)

    def test_a_command_that_cannot_be_read(self):
        commands = ("gh stack add -m 'x", "glab stack save -m 'x", "glab stacks amend -m 'x")
        for command in commands:
            with self.subTest(command=command):
                decision, reason = self.judge(command, cwd=self.clone)
                self.assertEqual(decision, "ask")
                self.assertIn("could not be read completely", reason)
        self.assertEqual(self.judge("echo 'stack", cwd=self.clone)[0], None)


class StackServerTest(HookCase):
    """Pushes, pull requests, what is not known and the alias."""

    only = ("confirm", "attribution")
    loop = StackCommitTest.loop

    # What asks, apart from a commit
    ASKED = (
        "gh stack push",
        "gh stack sync",
        "glab stack sync --skip-mr-creation",
        "gh stack merge 7",
        "gh stack unstack",
        "gh stack link 1 2",
        "glab stack reorder",
        "gh stack publish",
        "gh stack alias",
    )
    REFUSED = ("gh stack submit", "gh stack link feature other", "glab stack sync")
    GH_WAY = (
        "each needs its own yes",
        "`gh stack push`",
        "`gh pr create --base <branch below> --head <branch>` for each branch",
        "`gh stack link <numbers>`",
    )
    GLAB_WAY = (
        "each needs its own yes",
        "`git push -u origin <branch>`",
        "`glab mr create --source-branch <branch> --target-branch <branch below>` for each new branch",
        "then `glab stack sync --skip-mr-creation`",
        "later syncs need `--skip-mr-creation`",
    )

    @staticmethod
    def hooks(*on):
        return ",".join(name for name in HOOKS if name not in on)

    def test_what_is_refused(self):
        table = {
            "gh stack submit": self.GH_WAY,
            "gh stack submit --auto --open": self.GH_WAY,
            "gh extension exec stack submit": self.GH_WAY,
            "gh stack link feature other": (*self.GH_WAY, "`feature`, `other`", "as numbers"),
            "gh stack link 1 other": (*self.GH_WAY, "`other`"),
            'gh stack link 1 "$PR"': (*self.GH_WAY, "`$PR`", "as numbers"),
            "gh stack link --base main --remote origin 1 other": self.GH_WAY,
            "glab stack sync": self.GLAB_WAY,
            "glab stacks sync --skip-mr-creation=false --update-base": self.GLAB_WAY,
        }
        self.ask("Push", "Push the stack, open its pull requests and link feature, other and 1 into a stack?")
        for command, decision, reason in self.judge_all(table):
            with self.subTest(command=command):
                self.assertEqual(decision, "deny", reason)
                self.assertNotIn("Do not try another way", reason)
                for text in table[command]:
                    self.assertIn(text, reason)

    def test_a_number_that_is_also_a_branch(self):
        repo = self.new_clone("numbered")
        self.git("branch", "7", cwd=repo)
        self.check({"gh stack link 7 8": "deny", "gh stack link 8 9": "ask"}, cwd=repo)
        self.assertIn("`7`", self.judge("gh stack link 7 8", cwd=repo)[1])

    def test_the_questions(self):
        numbered = ("does not show which",)
        reorder = ("order of its branches", "target branches of its merge requests")
        self.check_questions(
            {
                "gh stack push": ("Push all branches of the stack?", "overwrites", LEASE),
                "gh stack push --remote upstream": ("The remote is upstream.",),
                "gh -R o/n stack push": ("The repository is o/n.",),
                "GH_REPO=o/n gh stack push": ("The repository is o/n.",),
                "gh stack sync": ("rebases", "updates the stack on GitHub", "overwrites", LEASE),
                "gh stack sync --prune": ("`--prune` also deletes the local branches of merged pull requests.",),
                "gh stack sync --remote=upstream": ("The remote is upstream.",),
                "glab stack sync --skip-mr-creation": (
                    "rebases", "target branches of the merge requests", "overwrites", LEASE,
                    "deletes the local branches of merged merge requests",
                ),
                "glab -R o/n stack sync --skip-mr-creation": ("The repository is o/n.",),
                "gh stack merge": ("Merge the whole stack of this branch?",),
                "gh stack merge 42": ("#42?", *numbered, "a stack is merged whole", "all below it"),
                "gh stack merge https://github.com/example/work/pull/42": ("/pull/42", "all below it"),
                "gh stack unstack": ("Delete the stack of this branch on GitHub?", "The pull requests stay."),
                "gh stack delete 3": ("Delete stack #3 on GitHub?", "The pull requests stay."),
                "gh stack link 1 2": (
                    "Link #1, #2 into a stack?", *numbered, "added to it", "changes the base branches",
                ),
                "gh stack link --open 1 2": ("`--open` marks them as ready for review.",),
                "glab stack reorder": reorder,
                "glab stack reorder --continue": reorder,
                "gh stack publish": ("`gh stack publish` is not a command that this hook knows", "may push"),
                "glab stacks publish": ("`glab stack publish` is not a command that this hook knows",),
                "gh stack alias": ("`gs`", "get past"),
                "gh stack alias st": ("`st`", "get past"),
                'cd "$SOMEWHERE" && gh stack push': ("does not name the directory",),
                "gh stack up && gh stack push": (MOVED,),
                "gh stack top && gh stack merge 7": (MOVED,),
            }
        )
        self.assertNotIn("--prune", self.judge("gh stack sync")[1])
        self.assertNotIn("--open", self.judge("gh stack link 1 2")[1])
        self.assertEqual(self.judge("gh stack push", tool="Monitor")[0], "ask")
        self.assertEqual(self.judge("gh stack submit", tool="Monitor")[0], "deny")

    def test_help_that_is_switched_off(self):
        table = {
            "gh stack push -h=false": "ask",
            "gh stack submit -h=0": "deny",
            "gh stack merge 7 --yes -h=false": "ask",
            "gh stack publish -mhotfix": "ask",
            "glab stack save -m x -h=false": "ask",
        }
        self.check(table)
        self.check(dict.fromkeys(table, "deny"), agent="toolkit:developer")

    def test_no_dialog_covers_a_push(self):
        self.ask("Push", "Push 2 commits of the stack to `origin/feature`? It overwrites them (force with lease).")
        self.check(
            {
                "git push": "allow",  # the dialog is a yes to this
                "gh stack push": "ask",
                "gh stack sync": "ask",
                "glab stack sync --skip-mr-creation": "ask",
            }
        )

    def test_no_dialog_covers_what_is_not_known(self):
        self.ask("Run", "Run `gh stack publish` of the stack?")
        self.ask("Stack", "Create the alias `gs` with `gh stack alias`?")
        self.ask("Stack", "Reorder the stack with `glab stack reorder`?")
        self.check(dict.fromkeys(("gh stack publish", "gh stack alias", "glab stack reorder"), "ask"))

    def test_dialogs_about_merge_unstack_and_link(self):
        merge, address = "Merge stack #7 into main?", "https://github.com/example/work/pull/42"
        unstack, link = "Unstack #3?", "Link #1 and #2 into a stack?"
        rows = (
            ("Merge", "Merge the stack up to pull request #42?", "gh stack merge 42", "allow"),
            ("Merge", merge, "gh stack merge 7 --yes", "allow"),
            ("Stack", "Scalić stack #7?", "gh stack merge 7 --squash -y", "allow"),
            ("Merge", merge, "gh stack merge --merge-method rebase 7", "allow"),
            ("Merge", merge, "gh stack merge --merge-method=squash 7", "allow"),
            ("Merge", "Merge stack #7 and keep the branches?", "gh stack merge 7 --merge", "allow"),
            ("Pull request", "Merge PR #42 with the stack below it?", "gh stack merge 42", "allow"),
            ("Merge", "Merge pull request #42?", "gh stack merge 42", "ask"),
            ("Merge", "Merge pull request #42, not the whole stack?", "gh stack merge 42", "ask"),
            ("Merge", "Look at the stack of #42?", "gh stack merge 42", "ask"),
            ("Merge", "Do not merge the stack #7 yet?", "gh stack merge 7", "ask"),
            ("Merge", merge, "gh stack merge 8", "ask"),
            ("Merge", "Merge stack #7.5?", "gh stack merge 7", "ask"),
            ("Merge", "Merge the stack with its 7 pull requests?", "gh stack merge 7", "ask"),
            ("Merge", merge, "gh stack merge", "ask"),
            ("Merge", merge, 'gh stack merge "$STACK"', "ask"),
            ("Merge", f"Merge the stack up to {address}?", f"gh stack merge {address}", "ask"),
            ("Merge", merge, "gh stack merge 7 -R example/work", "ask"),
            ("Merge", merge, "GH_REPO=example/work gh stack merge 7", "ask"),
            ("Merge", merge, "gh stack merge 7 --auto", "ask"),
            ("Merge", merge, "gh stack unstack 7", "ask"),
            ("Merge", merge, "gh stack up && gh stack merge 7", "ask"),
            ("Push", merge, "gh stack merge 7", "ask"),
            ("Stack", unstack, "gh stack unstack 3", "allow"),
            ("Stack", "Delete the stack #3 on GitHub?", "gh stack delete 3", "allow"),
            ("Stack", "Delete the branches of stack #3?", "gh stack unstack 3", "ask"),
            ("Stack", unstack, "gh stack unstack", "ask"),
            ("Stack", unstack, "gh stack unstack 4", "ask"),
            ("Stack", link, "gh stack link 1 2", "allow"),
            ("Stack", link, "gh stack link 1 2 3", "ask"),
            ("Stack", "Link #1 and #2?", "gh stack link 1 2", "ask"),
            ("Stack", link, "gh stack link --open 1 2", "ask"),
            ("Stack", link, "gh stack link --base dev 1 2", "ask"),
            ("Stack", link, "gh stack link --remote origin 1 2", "ask"),
            ("Stack", link, "gh stack link https://github.com/example/work/pull/1 2", "ask"),
        )
        self.check_answers([(dict(header=header, question=asked), command, expected)
                            for header, asked, command, expected in rows])
        self.check_answers([(dict(header="Merge", question=merge, answer=1), "gh stack merge 7", "ask")])

    def test_an_agent(self):
        self.ask("Merge", "Merge stack #7 into main?")
        commands = (*self.ASKED, *self.REFUSED)
        for command, decision, reason in self.judge_all(commands, agent="toolkit:developer"):
            with self.subTest(command=command):
                self.assertEqual(decision, "deny", reason)
                self.assertIn(UNATTENDED, reason)
        other = {**dict.fromkeys(self.ASKED, "ask"), **dict.fromkeys(self.REFUSED, "deny")}
        other["gh stack merge 7"] = "allow"
        self.check(other, agent="general-purpose")

    def test_a_running_loop(self):
        self.ask("Merge", "Merge stack #7 into main?")
        self.loop(dict.fromkeys((*self.ASKED, *self.REFUSED), "deny"))

    def test_two_actions_in_one_call(self):
        for command in (
            "git commit -m x && gh stack push",
            "gh stack add -m x && gh stack push",
            "glab stack save -m x && glab stack sync --skip-mr-creation",
            "gh stack push && gh stack merge 7",
        ):
            with self.subTest(command=command):
                decision, reason = self.judge(command)
                self.assertEqual(decision, "deny", reason)
                self.assertIn("Run them as separate commands", reason)

    def test_the_hook_git_alone(self):
        forced = ("gh stack push", "gh stack sync", "gh stack submit", "glab stack sync")
        forced += ("glab stack sync --skip-mr-creation",)
        other = ("gh stack merge 7", "gh stack unstack", "gh stack link 1 2", "gh stack link feature other")
        other += ("glab stack reorder", "gh stack publish", "gh stack alias", "gh stack view")
        other += ("glab stack sync --skip-push", "gh stack push --help")
        alone = self.hooks("git")
        for command, decision, reason in self.judge_all(forced, TOOLKIT_HOOKS_OFF=alone):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask", reason)
                self.assertIn(FORCED, reason)
        self.check(dict.fromkeys(other), TOOLKIT_HOOKS_OFF=alone)
        self.check(dict.fromkeys((*forced, *other)), TOOLKIT_HOOKS_OFF=self.hooks())
        # With both on there is one question, the one of `confirm`
        both = self.hooks("git", "confirm")
        for command, decision, reason in self.judge_all(("gh stack push", "gh stack sync"), TOOLKIT_HOOKS_OFF=both):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask", reason)
                self.assertNotIn(FORCED, reason)

    def test_a_text_that_cannot_be_read(self):
        commands = ("push", "sync", "submit", "link 1 2", "merge", "unstack", "delete", "alias", "publish")
        commands = [f"gh stack {command} 'x" for command in commands]
        commands += ["gh ext exec stack push 'x", "gh -R o/n stack push 'x"]
        commands += ["glab stack sync 'x", "glab stacks reorder 'x", "glab stack publish 'x"]
        for command, decision, reason in self.judge_all(commands):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask")
                self.assertIn("could not be read", reason)
        forced = ("gh stack push 'x", "gh stack sync 'x", "gh stack submit 'x", "glab stack sync 'x")
        for command, decision, reason in self.judge_all(forced, TOOLKIT_HOOKS_OFF=self.hooks("git")):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask")
                self.assertIn("could not be read completely", reason)

    def test_what_only_reads_or_stays_here(self):
        commands = (
            "gh stack",
            "gh stack view",
            "gh stack init",
            "gh stack rebase",
            "gh stack checkout 3",
            "gh stack feedback",
            "gh stack unstack --local",
            "gh stack alias --remove",
            "gh stack submit --help",
            "gh stack push -h",
            "gh stack link --help",
            "glab stack list",
            "glab stack next",
            "glab stack sync --skip-push",
            "glab stack reorder --abort",
        )
        self.check(dict.fromkeys(commands), TOOLKIT_HOOKS_OFF=self.hooks("git", "confirm"))
        self.check(dict.fromkeys(commands), agent="toolkit:developer")


class MovedTest(HookCase):
    """A yes is about a branch, so it does not count after a command that can leave that branch."""

    only = ("confirm",)

    def test_a_commit(self):
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        commit = f"git commit -m '{SUBJECT}'"
        for command in (
            "gh stack up",
            "gh stack trunk",
            "gh stack add name",
            "gh extension exec stack down",
            "glab stack next",
            "glab stacks switch x",
        ):
            with self.subTest(command=command):
                decision, reason = self.judge(f"{command} && {commit}")
                self.assertEqual(decision, "ask")
                self.assertIn(MOVED, reason)
        self.check(
            dict.fromkeys(
                (
                    f"gh stack view && {commit}",
                    f"gh stack push --help && {commit}",
                    f"glab stack list && {commit}",
                    f"glab stack create x && {commit}",
                ),
                None,
            )
        )
        self.assertIn(MOVED, self.judge(f"gh stack up && gh stack add -m '{SUBJECT}'")[1])
        # A sync is a push too, and a commit and a push each need a call of their own
        decision, reason = self.judge(f"gh stack sync && {commit}")
        self.assertEqual(decision, "deny", reason)
        self.assertIn("Run them as separate commands", reason)

    def test_a_push(self):
        self.ask("Push", "Push 2 commits to `origin/feature`?")
        self.check({"gh stack view && git push": None, "gh stack up && git push": "ask"})
        self.assertIn(MOVED, self.judge("gh stack up && git push")[1])


if __name__ == "__main__":
    unittest.main()
