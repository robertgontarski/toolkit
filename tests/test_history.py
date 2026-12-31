"""Tests of the digest of a session: what it holds, what it must never hold, and the way to a recap after a /clear."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts/hook.py"
OTHERS = "loop,review,context,session"  # the other hooks that answer these events
DAY = 24 * 3600

# Built from parts, so that no scanner takes this file for a leak.
VALUE = "Zk8vQ2mX" + "r7TpLw5NbYc3"
GITHUB_TOKEN = "ghp" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1"
AWS_KEY = "AKIA" + "Q3EGRT7LUYH2WPSD"
KEY_START = "-----BEGIN RSA " + "PRIVATE KEY-----"


class HistoryCase(unittest.TestCase):
    """A repository and a transcript that holds the rows of `self.rows`."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "work"
        self.folder = self.base / "data/history"
        self.transcript = self.base / "talk.jsonl"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_", "CLAUDE"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", TOOLKIT_HOOKS_OFF=OTHERS)
        self.env.update(CLAUDE_PLUGIN_DATA=str(self.base / "data"), CLAUDE_PROJECT_DIR=str(self.repo))
        self.init(self.repo)
        self.rows = []

    def init(self, folder):
        folder.mkdir(parents=True)
        subprocess.run(["git", "init", "--quiet", "--template="], cwd=folder, env=self.env, check=True)
        return folder

    # What happened in the session

    def row(self, kind, **keys):
        common = {"type": kind, "isSidechain": False, "gitBranch": "feature", "timestamp": "2026-03-01T12:00:00.123Z"}
        self.rows.append({**common, **keys})

    def prompt(self, text, **keys):
        self.row("user", message={"role": "user", "content": text}, **keys)

    def call(self, tool, error="", denied=False, **given):
        """One tool call and its result."""
        number = f"call{len(self.rows)}"
        use = {"type": "tool_use", "id": number, "name": tool, "input": given}
        self.row("assistant", message={"content": [{"type": "text", "text": "I do that"}, use]})
        result = {"type": "tool_result", "tool_use_id": number, "content": error or "OUTPUT", "is_error": bool(error)}
        keys = {"toolDenialKind": "user-rejected"} if denied else {}
        self.row("user", message={"content": [result]}, toolUseResult={"stdout": "OUTPUT"}, **keys)

    def bash(self, *commands):
        for command in commands:
            self.call("Bash", command=command)

    def ask(self, *asked, source=None, at="2026-03-01T12:00:00.123Z", **response):
        """One dialog and what came back. Each question is (header, question, options, answer[, note])."""
        number, questions, answers, notes = f"call{len(self.rows)}", [], {}, {}
        for header, question, options, answer, *note in asked:
            several = isinstance(options, list)  # a tuple stands for a single choice
            options = [option if isinstance(option, tuple) else (option, "") for option in options]
            options = [{"label": label, "description": description} for label, description in options]
            questions.append({"question": question, "header": header, "options": options, "multiSelect": several})
            answers.update({question: answer} if answer is not None else {})
            notes.update({question: {"notes": text} for text in note})
        given = {"questions": questions, **({"metadata": {"source": source}} if source else {})}
        use = {"type": "tool_use", "id": number, "name": "AskUserQuestion", "input": given}
        self.row("assistant", message={"content": [use]})
        result = {"type": "tool_result", "tool_use_id": number, "content": "Your questions have been answered"}
        response = {"questions": questions, "answers": answers, "annotations": notes, **response}
        self.row("user", message={"content": [result]}, toolUseResult=response, timestamp=at)

    # What the hook does

    def hook(self, name, session="s1", env=(), **keys):
        event = {"hook_event_name": name, "session_id": session, "cwd": str(self.repo), **keys}
        command = [sys.executable, "-B", str(HOOK)]
        env = {**self.env, **dict(env)}
        done = subprocess.run(command, input=json.dumps(event).encode(), env=env, capture_output=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] if done.stdout else ""

    def stop(self, session="s1", **options):
        lines = [json.dumps(row, separators=(",", ":"), ensure_ascii=False) for row in self.rows]
        text = "\n".join(lines) + '\n{"type":"user","mess'
        self.transcript.write_text(text, encoding="utf-8", errors="backslashreplace")  # half an emoji as \ud83d
        self.assertEqual(self.hook("Stop", session, transcript_path=str(self.transcript), **options), "")

    def digest(self, session="s1"):
        return (self.folder / f"{session}.md").read_text(encoding="utf-8")

    def section(self, title):
        """Return the points of the section whose title begins like this."""
        for part in self.digest().split("\n## ")[1:]:
            if part.startswith(title):
                return [line[2:] for line in part.splitlines() if line.startswith("- ")]
        return []


class DigestTest(HistoryCase):
    def test_header(self):
        self.prompt("Add a login")
        self.row("user", message={"content": "Go on"}, gitBranch="feature/login", timestamp="2026-03-01T13:00:00Z")
        self.stop()
        header = self.digest().partition("\n## ")[0]
        self.assertIn(f"- Project: {self.repo}\n- Branch: feature/login\n", header)
        self.assertRegex(header, r"- Started: 2026-0[23]-\d\d \d\d:\d\d\n- Last activity: 20\d\d-")
        self.assertIn("`claude --resume s1`", header)

    def test_only_the_user_can_read_it(self):
        self.prompt("Add a login")
        for _ in range(2):
            self.stop()
            self.assertEqual(stat.S_IMODE((self.folder / "s1.md").stat().st_mode), 0o600)
        self.assertEqual([file.name for file in self.folder.iterdir()], ["s1.md"])

    def test_prompts(self):
        self.prompt("  First line \nsecond line")
        picture = {"type": "image", "source": {}}
        self.prompt([{"type": "text", "text": "With a picture"}, picture], origin={"kind": "human"})
        self.prompt("ż" * 300)
        self.prompt("<command-message>toolkit:plan</command-message>\n<command-name>/toolkit:plan</command-name>\n"
                    "<command-args>a login\nwith SSO</command-args>")
        queued = {"type": "queued_command", "commandMode": "prompt", "prompt": "Typed during work"}
        self.row("attachment", attachment={**queued, "origin": {"kind": "human"}})
        # Written by Claude Code and not by the user
        self.prompt("SKILL TEXT", isMeta=True)
        self.prompt("SUMMARY", isCompactSummary=True)
        self.prompt("AGENT", isSidechain=True)
        self.prompt("DONE", origin={"kind": "task-notification"})
        self.prompt("<command-name>/clear</command-name>", rowSource="local")
        for tag in ("local-command-stdout", "system-reminder", "task-notification"):
            self.prompt(f"<{tag}>x")
        self.prompt("[Request interrupted by user]")
        self.row("attachment", attachment={**queued, "prompt": "PEER", "origin": {"kind": "peer"}})
        self.row("attachment", attachment={"type": "file", "content": "FILE", "note": '"type":"queued_command"'})
        self.stop()
        expected = ["First line", "With a picture", "ż" * 200 + "...", "/toolkit:plan a login", "Typed during work"]
        self.assertEqual(self.section("Prompts"), expected)
        self.assertEqual(self.section("Skills"), ["toolkit:plan"])

    def test_calls(self):
        for name in ("app.py", "src/lib.py", "app.py"):
            self.call("Edit", file_path=str(self.repo / name), old_string="OLD", new_string="NEW")
        self.call("Write", file_path="/elsewhere/notes.md", content="CONTENT")
        self.call("NotebookEdit", notebook_path=str(self.repo / "a.ipynb"), new_source="NEW")
        self.call("Write", file_path=str(self.repo / "refused.py"), content="x", error="no", denied=True)
        self.call("Edit", file_path=str(self.repo / "failed.py"), error="String to replace not found")
        for agent in ("toolkit:reviewer", "toolkit:developer", "toolkit:reviewer"):
            self.call("Agent", subagent_type=agent, prompt="PROMPT")
        self.call("Workflow", name="toolkit:develop-flow", args={"plan": "p.md"})
        self.call("Skill", skill="toolkit:develop", args="ARGS")
        self.stop()
        self.assertEqual(self.section("Files changed"), ["app.py", "src/lib.py", "/elsewhere/notes.md", "a.ipynb"])
        agents = ["toolkit:reviewer (2)", "toolkit:developer", "workflow toolkit:develop-flow"]
        self.assertEqual(self.section("Agents"), agents)
        self.assertEqual(self.section("Skills"), ["toolkit:develop"])
        for text in ("OLD", "NEW", "CONTENT", "OUTPUT", "PROMPT", "ARGS", "I do that"):
            self.assertNotIn(text, self.digest())

    def test_half_an_emoji(self):
        """Such text cannot be written as UTF-8."""
        self.prompt("cut \ud83d here")
        self.bash("git commit -m 'cut \ud83d'")
        self.call("Write", file_path=str(self.repo / "a\ud83d.py"), content="x")
        self.prompt("a later one")
        self.stop()
        self.assertEqual(self.section("Prompts"), ["cut ? here", "a later one"])
        self.assertEqual(self.section("git and gh"), ["`git commit -m 'cut ?'`"])
        self.assertEqual(self.section("Files changed"), ["a?.py"])

    def test_a_failure_leaves_no_file_behind(self):
        (self.folder / "s1.md").mkdir(parents=True)  # nothing can take this place
        self.transcript.write_text("", encoding="utf-8")
        event = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": str(self.transcript)}
        command = [sys.executable, "-B", str(HOOK)]
        done = subprocess.run(command, input=json.dumps(event).encode(), env=self.env, capture_output=True, timeout=30)
        self.assertEqual(done.returncode, 1)
        self.assertEqual([file.name for file in self.folder.iterdir()], ["s1.md"])

    def test_project_behind_a_link(self):
        link = self.base / "link"
        link.symlink_to(self.repo)
        plain = self.base / "plain"
        plain.mkdir()
        (self.base / "to-plain").symlink_to(plain)
        for project, real in ((link, self.repo), (self.base / "to-plain", plain)):
            with self.subTest(project):
                self.rows = []
                self.call("Write", file_path=str(project / "app.py"), content="x")
                self.stop(env={"CLAUDE_PROJECT_DIR": str(project)})
                self.assertIn(f"- Project: {real}\n", self.digest())
                self.assertEqual(self.section("Files changed"), ["app.py"])

    def test_empty_sections_are_left_out(self):
        self.stop()
        self.assertNotIn("## ", self.digest())


class CommandsTest(HistoryCase):
    def test_listed(self):
        cases = {
            "git commit -m 'feat: a; b && c'": ["git commit -m 'feat: a; b && c'"],
            "cd app && git switch -c x && git status": ["git switch -c x"],
            "git -C /x --no-pager push origin x 2>&1 | tail -3": ["git -C /x --no-pager push origin x"],
            "(cd a; GIT_TRACE=1 git rebase main)": ["git rebase main"],
            "git commit -F - <<'EOF'\nfix: the subject\n\ngit push --force\nEOF\ngh pr create --fill": [
                "git commit -F - <<< 'fix: the subject...'",
                "gh pr create --fill",
            ],
            "gh pr create --body-file - <<EOF\nWhat changes\nEOF": ["gh pr create --body-file - <<< 'What changes'"],
            'git commit -m "first\nsecond"': ["git commit -m first..."],
            "git commit -m \"$(cat <<'EOF'\nfix: don't\n\nbody\nEOF\n)\"": ['git commit -m "fix: don\'t..."'],
            "git commit -m \"it's $(date)\"": ['git commit -m "it\'s $(...)"'],
            "git commit -m ''": ["git commit -m ''"],
            "git stash; git stash list; git stash pop": ["git stash", "git stash pop"],
            "git branch -D old; git branch --show-current; git branch -a; git branch": ["git branch -D old"],
            "git tag v1 && git tag -a v2 && git tag -l && git tag": ["git tag v1", "git tag -a v2"],
            "glab mr merge 5": ["glab mr merge 5"],
            "gh api -X DELETE repos/x": ["gh api -X DELETE repos/x"],
            "git push; echo 'open": ["git push"],
            # Commands in other commands, and what can stand in front of one
            'GIT_AUTHOR_DATE="2026-01-01 12:00" git commit -m x': ["git commit -m x"],
            "if git push; then echo ok; fi": ["git push"],
            "for b in a b; do git push origin $b; done": ["git push origin $b"],
            "url=$(gh pr create --title t --body b)": ["gh pr create --title t --body b"],
            "env A=1 git push; timeout 60 git push; sudo git push": ["git push"] * 3,
            "/usr/bin/git push; bash -c 'git push'; ! git push": ["git push"] * 3,
            "git \\\npush origin x": ["git push origin x"],
            "BRANCH=feature/login; git push origin $BRANCH": ["git push origin feature/login"],
        }
        for command, expected in cases.items():
            with self.subTest(command):
                self.rows = []
                self.bash(command)
                self.stop()
                self.assertEqual(self.section("git and gh"), [f"`{line}`" for line in expected])

    def test_left_out(self):
        self.bash("git status", "git log --oneline -3", "git -C x diff", "git fetch", "git add .", "git push --help")
        self.bash("git --version", "git remote -v", "git config --get x")
        self.bash("gh pr view 5", "gh pr list", "gh auth status", "glab mr view 5")
        self.bash("npm test", "echo 'x; git push'", "legit push", "cat > a.md <<EOF\ntext\ngit push\nEOF")
        self.call("Bash", command="git push --force", error="refused by a hook", denied=True)
        self.stop()
        self.assertEqual(self.section("git and gh"), [])

    def test_long_commands_take_no_time(self):
        """At the end of a turn the whole transcript is read, so a slow command would cost every later turn as well."""
        code = "  std::cout << name << std::endl;\n" * 5000
        commands = [f"cat > a.cpp <<{mark}\n{code}EOF\ngit commit -m x" for mark in ("\\EOF", "'EOF'", "EOF")]
        commands.append(f"cat > a.cpp <<'END-OF-FILE'\n{code}END-OF-FILE\ngit commit -m x")
        commands.append(f"git commit -m x; python3 -c '{code}'")
        self.bash(*commands)
        self.prompt("token" * 1000 + " password=" * 400)
        started = time.monotonic()
        self.stop()
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(self.section("git and gh"), ["`git commit -m x`"] * len(commands))

    def test_a_command_that_failed_did_run(self):
        self.call("Bash", command="git push", error="Exit code 1")
        self.stop()
        self.assertEqual(self.section("git and gh"), ["`git push`"])


class SecretsTest(HistoryCase):
    def test_masked(self):
        forms = (
            f"use {GITHUB_TOKEN} here",
            f"the key is {AWS_KEY}",
            f"DB_PASSWORD={VALUE}",
            f'export API_KEY="{VALUE} {VALUE}"',
            f'{{"client_secret": "{VALUE}"}}',
            f"'access_token' => '{VALUE}'",
            f"password: {VALUE}",
            f"mytool --token {VALUE}",
            f"mytool --api-key={VALUE}",
            f"curl -u admin:{VALUE} https://example.com",
            f"Authorization: Basic {VALUE}",
            f"send Bearer {VALUE}",
            f"postgres://app:{VALUE}@db/x",
            f"{KEY_START}\\n{VALUE}{VALUE}\\n{VALUE}",
            f"DB_PASS={VALUE}",
            f"pass: {VALUE}",
            f"pwd={VALUE}",
            f"userPwd={VALUE}",
            f"AUTH={VALUE}",
            f"hasło: {VALUE}",
            "password: 123456",
            "the password: hunter",
            "the password: hunterhunter opens it",
            f'password="a\\"{VALUE}"',
            f'{{\\"password\\": \\"{VALUE}\\"}}',
            f'config["password"] = "{VALUE}"',
            f'password: str = "{VALUE}"',
            f'if password == "{VALUE}"',
            f"**Password:** {VALUE}",
            f"user: password={VALUE}",
            f"mysql -uroot -p{VALUE} db",
            f"redis://:{VALUE}@h",
            f"https://{VALUE}@example.com/x.git",
            "x" * 190 + f" PASSWORD={VALUE}",  # cut in the middle of the value
        )
        for text in forms:
            self.prompt(text)
        self.stop()
        digest = self.digest()
        self.assertEqual(len(self.section("Prompts")), len(forms))
        for text, line in zip(forms, self.section("Prompts")):
            with self.subTest(text):
                self.assertEqual(line.count("[hidden]"), 0 if text.startswith("xxx") else 1, line)
        for secret in (GITHUB_TOKEN, AWS_KEY, VALUE[:4], VALUE[-4:], "123456", "hunter"):
            self.assertNotIn(secret, digest)

    def test_masked_in_commands(self):
        cases = {
            f"git push https://me:{VALUE}@example.com/x.git": "git push https://[hidden]@example.com/x.git",
            f"git clone https://{VALUE}@example.com/x.git": "git clone https://[hidden]@example.com/x.git",
            f"git commit -m 'use {GITHUB_TOKEN}'": "git commit -m 'use [hidden]'",
            f"gh secret set API_KEY --body {VALUE}": "gh secret set API_KEY",
            f"gh secret set API_KEY -b '{VALUE}'": "gh secret set API_KEY",
            f"gh secret set API_KEY <<< {VALUE}": "gh secret set API_KEY",
            f"gh secret set API_KEY <<'EOF'\n{VALUE}\nEOF": "gh secret set API_KEY",
            f"gh secret set --body {VALUE} API_KEY": "gh secret set",
            f"gh variable set DEPLOY_TOKEN --body {VALUE}": "gh variable set DEPLOY_TOKEN",
            f"glab variable set DB_PASSWORD {VALUE}": "glab variable set DB_PASSWORD",
            f"glab variable update DB_PASSWORD --value {VALUE}": "glab variable update DB_PASSWORD",
            f"git config --global user.password {VALUE}": "git config --global user.password [hidden]",
            f"glab config set token {VALUE} --host x": "glab config set token [hidden] --host x",
            f"glab api x/variables -f key=A -f value={VALUE}": "glab api x/variables -f key=A -f value=[hidden]",
            f"gh workflow run a.yml -f password='{VALUE} {VALUE}'": "gh workflow run a.yml -f password=[hidden]",
            f"glab mr create --token {VALUE}": "glab mr create --token [hidden]",
            f"DB_PASS={VALUE}; gh workflow run a.yml -f key=$DB_PASS": "gh workflow run a.yml -f key=$DB_PASS",
            f"T={VALUE}; gh workflow run a.yml -f key=$T": "gh workflow run a.yml -f key=$T",
            "gh pr create --title 'max_tokens=5 is enough'": "gh pr create --title 'max_tokens=5 is enough'",
        }
        self.bash(*cases)
        self.stop()
        self.assertEqual(self.section("git and gh"), [f"`{line}`" for line in cases.values()])
        self.assertNotIn(VALUE[:4], self.digest())

    def test_masked_in_the_recap(self):
        self.folder.mkdir(parents=True)
        recap = f"# Login\n\nThe token {GITHUB_TOKEN}\n{KEY_START}\n{VALUE}\n-----END KEY-----\n- Auth: done\n"
        (self.folder / "s1.recap.md").write_text(recap, encoding="utf-8")
        self.stop()
        digest = self.digest()
        self.assertIn(f"\nThe token [hidden]\n{KEY_START}[hidden]-----END KEY-----\n- Auth: done\n", digest)
        self.assertNotIn(VALUE, digest)

    def test_plain_text_stays(self):
        texts = [
            "Reset the password after three attempts",
            "Why does the token expire so early?",
            "Rename secretary to assistant in https://example.com/a:b",
            "Compare max_length = 5 with user:group",
            "Fix the token: it expires too early",
            "Fix the token: it's too short",
            "The password: must be long",
            "Add password: string to User",
            "Update password: Optional[str] = None",
            "max_tokens=4096 is too small",
            "Why is secretKey = null here?",
            "TOKEN=$TOKEN is not set",
            "tokenizer: use the new one please",
            "All tests pass: commit it",
            "Turn compass=north and author: Jan Kowalski around",
            "docker run -p8080:80 mysql",
        ]
        for text in texts:
            self.prompt(text)
        self.stop()
        self.assertEqual(self.section("Prompts"), texts)


class DecisionsTest(HistoryCase):
    STORES = (("Redis", "Fast and shared"), ("Postgres", "Nothing new to run"), ("Files", ""))
    NOON = "2026-03-01 17:30"  # of 12:00 in UTC, in the time zone below

    def setUp(self):
        super().setUp()
        self.env["TZ"] = "XXX-5:30"

    def decisions(self):
        self.stop()
        return self.section("Decisions")

    def answered(self, header, options, answer, *note, source=None):
        """Return the lines for one dialog alone."""
        self.rows = []
        self.ask((header, "What now?", options, answer, *note), source=source)
        return self.decisions()

    def test_a_choice(self):
        self.prompt("Add a cache")
        self.ask(("Cache", "Where does the cache live?", self.STORES, "Postgres"))
        line = "Where does the cache live? -> Postgres: Nothing new to run (not chosen: Redis; Files)"
        self.assertEqual(self.decisions(), [f"{self.NOON} {line}"])
        self.assertLess(self.digest().index("## Decisions\n"), self.digest().index("## Prompts\n"))

    def test_without_description_and_others(self):
        self.assertEqual(self.answered("Cache", ("Files",), "Files"), [f"{self.NOON} What now? -> Files"])

    def test_several_choices(self):
        options = [*self.STORES, ("Files, zipped", "Small")]
        cases = {
            "Redis, Files": "Redis: Fast and shared; Files (not chosen: Postgres; Files, zipped)",
            "Redis, Files, zipped": "Redis: Fast and shared; Files, zipped: Small (not chosen: Postgres; Files)",
            "Redis, Files, zipped, Files": "Redis: Fast and shared; Files, zipped: Small; Files (not chosen: Postgres)",
            # A label that begins like another one must not hide what else was chosen
            "Redis, and Kafka": '"Redis, and Kafka" (not chosen: Postgres; Files; Files, zipped)',
        }
        for answer, expected in cases.items():
            with self.subTest(answer):
                self.assertEqual(self.answered("Cache", options, answer), [f"{self.NOON} What now? -> {expected}"])
        overlapping = self.answered("Parts", ["A", "A, B", "B, C"], "A, B, C")
        self.assertEqual(overlapping, [f"{self.NOON} What now? -> A; B, C (not chosen: A, B)"])

    def test_typed(self):
        for answer in ("Use SQLite", "tak", "Redis but smaller", "redis"):
            with self.subTest(answer):
                line = f'{self.NOON} What now? -> "{answer}" (not chosen: Redis; Postgres; Files)'
                self.assertEqual(self.answered("Cache", self.STORES, answer), [line])

    def test_a_note(self):
        chosen = self.answered("Cache", self.STORES, "Redis", "only for\nsessions")
        line = 'What now? -> Redis: Fast and shared, note: "only for sessions" (not chosen: Postgres; Files)'
        self.assertEqual(chosen, [f"{self.NOON} {line}"])
        typed = self.answered("Cache", ("Redis",), "SQLite", "for now")
        self.assertEqual(typed, [f'{self.NOON} What now? -> "SQLite", note: "for now" (not chosen: Redis)'])

    def test_order_and_time(self):
        self.ask(("A", "First?", ("x", "y"), "x"), ("B", "Second?", ("x", "y"), "y"), at="2026-03-01T20:00:00Z")
        self.ask(("C", "Third?", ("x",), "x"), at="2026-03-02T08:15:00Z")
        self.ask(("A", "First?", ("x", "y"), "y"), at="2026-03-03T09:00:00Z")
        self.ask(("C", "Third?", ("x",), "typed"), at="2026-03-04T09:00:00Z", afkTimeoutMs=60000)
        expected = [
            "2026-03-02 01:30 Second? -> y (not chosen: x)",
            "2026-03-02 13:45 Third? -> x",
            "2026-03-03 14:30 First? -> y (not chosen: x)",
        ]
        self.assertEqual(self.decisions(), expected)

    def test_no_answer(self):
        question = ("Cache", "Where?", ("Redis", "Files"))
        self.ask((*question, "Redis"), afkTimeoutMs=60000)
        self.ask((*question, ""))
        self.ask((*question, None))
        self.call("AskUserQuestion", error="The user doesn't want to proceed", denied=True, questions=[])
        self.rows[-1]["toolUseResult"] = "User rejected tool use"
        self.assertEqual(self.decisions(), [])

    def test_other_tools_and_shapes(self):
        """Another tool can have such answers too, and an unknown shape must not cost the whole digest."""
        self.ask(("Cache", "Where?", ("Redis",), "Redis"))
        self.rows[0]["message"]["content"][0]["name"] = "mcp__quiz__ask"
        broken = (
            {"questions": None},
            {"questions": ["x", {"question": 5}, {"question": "Where?", "options": 7}]},
            {"questions": [{"question": "Where?", "options": ["x", {"label": 5}, {"label": "Redis"}]}]},
            {"questions": [{"question": "Where?", "options": [{"label": "Redis", "description": 5}]}]},
            {"annotations": []},
            {"annotations": {"Where?": {"notes": 5}}},
            {"answers": ["Redis"]},
            {"answers": {"Where?": 5}},
        )
        for response in broken:
            self.ask(("Cache", "Where?", ("Redis",), "Redis"), **response)
        self.ask(("Cache", "Which one?", ("Redis",), "Redis"))
        self.rows[-2]["message"]["content"][0]["input"]["metadata"] = "x"
        self.assertEqual(self.decisions(), [f"{self.NOON} {text} -> Redis" for text in ("Where?", "Which one?")])

    def test_a_yes_is_left_out(self):
        cases = (
            ("Commit", ("Commit (Recommended)", "Change it"), "Commit (Recommended)"),
            ("Commit", ("Commit", "Change it"), "tak"),
            ("Push?", ("push it", "Keep it local"), "push it"),
            ("MR", ("Create it", "Change it"), "Create it"),
            ("Pull request", ("Open as a draft", "Change it"), "Open as a draft"),
            ("Merge?", ("Yes, merge", "No"), "Yes, merge"),
            ("Publish?", ("Publish", "Later"), "Publish"),
            ("Start?", ("With step 1", "Talk first"), "With step 1"),
            ("Zaczynamy?", ("Od kroku 1 (zalecane)", "Porozmawiajmy"), "Od kroku 1 (zalecane)"),
            ("2. PUSH", ("Push", "No"), "yes please"),
        )
        for header, options, answer in cases:
            with self.subTest(header, answer=answer):
                self.assertEqual(self.answered(header, options, answer), [])

    def test_a_yes_named_in_the_metadata_is_left_out(self):
        options = ("Zapisz tak (zalecane)", "Popraw")
        for name in ("commit approved", "commit changes", "commit none", "Commit", "pull request", "comment", "rerun"):
            with self.subTest(name):
                self.assertEqual(self.answered("Zapis", options, options[0], source=f"toolkit: {name}"), [])
        self.ask(
            ("Zaczynamy?", "Start?", ("Tak, od kroku 1", "Nie"), "Tak, od kroku 1"),
            ("Tryb", "How?", ("Workflow", "Here"), "Workflow"),
            source="toolkit: start, mode",
        )
        self.assertEqual(self.decisions(), [])

    def test_moving_on_in_a_tour_is_left_out(self):
        first = ("Next place (Recommended)", "Stop here", "Ask about this place")
        polish = ("Następne miejsce (zalecane)", "Zatrzymaj się tutaj", "Zapytaj o to miejsce")
        steps = (
            ("Place", first),
            ("Miejsce", polish),
            ("Place", ("Done (Recommended)", "Ask about this place")),
            ("Miejsce", ("Gotowe (zalecane)", "Zapytaj o to miejsce")),
        )
        for header, options in steps:
            with self.subTest(options[0]):
                self.assertEqual(self.answered(header, options, options[0], source="toolkit: place"), [])
                self.assertEqual(len(self.answered(header, options, options[0])), 1)  # "Place" can be a real choice
        for header, options in (("Place", first), ("Miejsce", polish)):
            with self.subTest(options[1]):
                self.assertEqual(len(self.answered(header, options, options[1], source="toolkit: place")), 1)
        typed = self.answered("Place", first, "Why is the key stored first?", source="toolkit: place")
        line = 'What now? -> "Why is the key stored first?"'
        others = "(not chosen: Next place (Recommended); Stop here; Ask about this place)"
        self.assertEqual(typed, [f"{self.NOON} {line} {others}"])

    def test_listed_in_doubt(self):
        yes = ("Commit", "Change it")
        cases = (
            ("Commit style", ("Conventional", "Free"), "Conventional", None),
            ("Commit style", ("Conventional", "Free"), "Conventional", "toolkit: commit style"),
            ("Workflow", ("Create a release job", "None"), "Create a release job", None),
            ("Mode", ("Workflow", "Here"), "Workflow", None),
            ("Tryb", ("Workflow", "Tutaj"), "Workflow", None),
            ("Komentarz", ("Opublikuj", "Nie"), "Opublikuj", None),
            ("Zapis", ("Commit", "Push"), "Commit", "toolkit: commit, push"),  # two names for one question
            ("Push?", ("Push", "Keep it local"), "Keep it local", None),
            ("Push?", ("Push", "Keep it local"), "Keep it local", "toolkit: push"),
            ("Commit", ("Commit", "Fix the test first"), "Fix the test first", None),
            ("Commit", yes, "Change it", "toolkit: commit approved"),
            ("Commit", yes, "Change it", None),
            ("Commit", yes, "no, split it", None),
            ("Commit", yes, "commit?", None),
            ("Start?", ("Yes", "No"), "yes, but use Redis", "toolkit: start"),
            ("Start?", ("Yes", "No"), "No", None),
            ("Next?", ("Record the decision", "Stop"), "Record the decision", "toolkit: next"),
            ("Merge", ("By e-mail address", "By hand"), "By e-mail address", None),
            ("PR", ("Two pull requests", "One"), "Two pull requests", None),
            ("Publish", ("npm", "GitHub"), "npm", None),
            ("Merge", ["Merge it", "By hand"], "Merge it, By hand", None),
        )
        for header, options, answer, source in cases:
            with self.subTest(header, answer=answer, source=source):
                lines = self.answered(header, options, answer, source=source)
                self.assertEqual(len(lines), 1)
                self.assertIn(answer.split(", ")[0], lines[0])

    def test_a_yes_with_a_note_is_listed(self):
        for source in (None, "toolkit: commit approved"):
            lines = self.answered("Commit", ("Commit", "Change it"), "Commit", "but split it next time", source=source)
            line = 'What now? -> Commit, note: "but split it next time" (not chosen: Change it)'
            self.assertEqual(lines, [f"{self.NOON} {line}"])
        self.assertEqual(self.answered("Commit", ("Commit", "Change it"), "Commit", " \n"), [])

    def test_secrets(self):
        cut = "x" * 190 + f" PASSWORD={VALUE}"
        key = f"{KEY_START}\n{VALUE}\n{VALUE}\n-----END KEY-----"
        for text in (f"use {GITHUB_TOKEN} here", f"password: {VALUE}", key, cut):
            places = {
                "question": (text, ("a", "b"), "a"),
                "description": ("Which?", (("a", text), "b"), "a"),
                "typed": ("Which?", ("a", "b"), text),
                "note": ("Which?", ("a", "b"), "a", text),
                "chosen": ("Which?", (text, "b"), text),
                "chosen of several": ("Which?", [text, "b", "c"], f"{text}, b"),
                "not chosen": ("Which?", ("a", text), "a"),
            }
            for name, asked in places.items():
                with self.subTest(name, text=text[:20]):
                    self.rows = []
                    self.ask(("Login", *asked))
                    self.assertEqual(len(self.decisions()), 1)
                    self.assertIn("..." if text == cut else "[hidden]", self.digest())
                    for part in (GITHUB_TOKEN, VALUE[:4], VALUE[-4:]):
                        self.assertNotIn(part, self.digest())

    def test_a_secret_that_only_the_question_names(self):
        """Typed alone, nothing in the text itself tells that it is one."""
        options, key = ("Generate one", "Skip"), "0123456789ab"
        hidden = (
            ("Database", "Which password shall it get?", VALUE),
            ("Database", "Which password shall it get?", f" {VALUE}\n"),
            ("Database", "Which password shall it get?", "20261228"),  # a password can be simple
            ("DB_PASSWORD", "What is it?", "simple"),
            ("Baza", "Jakie hasło ma dostać?", "Zima2026!"),
            ("Baza", "Jakiego hasła ma użyć?", "Zima2026!"),
            ("Baza", "Ile haseł, i jakie?", "Zima2026!"),
            ("Service", "What is the API key?", key),
            ("Service", "What is the Stripe key?", key),
            ("Service", "Which encryption key?", key),
            ("Service", "Jaki jest klucz API?", key),
            ("Token", "What is it?", key),
            # Names as they stand in code
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("DB_PASS", "DB_PWD", "pwd", "dbPass")),
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("dbPwd", "PASS_PROD", "HASLO_DB")),
            *(("Env", f"What value shall {name} get?", key) for name in ("apiKey", "apikey", "privateKey", "API_KEY")),
            *(("Env", f"What value shall {name} get?", key) for name in ("stripeKey", "SSH_KEYS")),
            *(("Env", f"What value shall {name} get?", key) for name in ("BASIC_AUTH", "dbAuth")),
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("dbpass", "DBPass", "DBPASS")),
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("dbpwd", "adminpass", "rootpass2")),
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("mysqlpass", "redispass", "smtppass")),
            *(("Env", f"What is the value of {name}?", "Zima2026!") for name in ("ftppass", "dbpassProd", "DBPwd")),
            *(("Env", f"What value shall {name} get?", key) for name in ("SSHKey", "AWSKey", "AWSKeys", "sshkey")),
            *(("Env", f"What value shall {name} get?", key) for name in ("awskey", "gpgkey", "sshkeyProd")),
        )
        for header, question, value in hidden:
            for asked in ((value,), ("Generate one", value)):  # typed, and as the note of a choice
                with self.subTest(header, question=question, asked=asked):
                    self.rows = []
                    self.ask((header, question, options, *asked))
                    lines = self.decisions()
                    self.assertEqual(len(lines), 1)
                    self.assertIn('"[hidden]"', lines[0])
                    self.assertNotIn(value.strip(), self.digest())
        shown = (
            ("Login", "Which password shall it get?", "the one from Vault"),
            ("Login", "Shall the password expire?", "tak"),
            ("Login", "Shall the password expire?", "nie"),
            ("Login", "Which passwordless login?", "WebAuthn"),
            ("Login", "Where do we store the session tokens?", "Redis"),
            ("Login", "How long shall the token live?", "24h"),
            ("Login", "What is the API key?", key[1:]),  # one character less than what counts as random
            ("Login", "Which token format?", "OpaqueReference"),
            ("Login", "Which monkey?", key),
            ("Login", "Which keyboard?", key),
            ("Login", "Which bypass?", key),
            ("Login", "Which passenger list?", key),
            ("Login", "Which compass?", VALUE),
            *(("Login", f"Which {word}?", VALUE) for word in ("trespass", "underpass", "DBPassenger", "SSHKeyboard")),
            ("Login", "Which OAuth redirect URL?", "http://localhost:8080/callback"),
            ("Login", "Which OAuth2 provider?", "auth0-tenant-eu1"),
            # Programs, files and methods, not names of a secret
            ("Deploy", "Do we use sshpass or something else?", "ssh-agent"),
            ("Database", "Where do we put .pgpass?", "/root/.pgpass"),
            ("Vault", "Which method, userpass or another?", "ldap"),
            ("Worker", "How do we pass the tenant id to the worker?", "header"),
            ("Tests", "How many tests must pass?", "100"),
            ("Auth", "Which auth provider?", "Keycloak"),
        )
        for header, question, value in shown:
            for asked, line in (((value,), f'-> "{value}"'), (("Skip", value), f'-> Skip, note: "{value}"')):
                with self.subTest(header, question=question, asked=asked):
                    self.rows = []
                    self.ask((header, question, options, *asked))
                    self.assertIn(line, self.decisions()[0])
        # Next to options that were ticked, one of them with a comma
        several = ["Generate one", "Rotate, monthly", "Skip"]
        for answer, expected in (
            ("Generate one, Zima2026!", "Generate one, [hidden]"),
            ("Rotate, monthly, Generate one, Zima2026!", "Rotate, monthly, Generate one, [hidden]"),
            ("Zima2026!, Generate one", "[hidden], Generate one"),
            ("Generate one, not a word", "Generate one, not a word"),
        ):
            with self.subTest(answer):
                self.rows = []
                self.ask(("Login", "Which password shall it get?", several, answer))
                self.assertIn(f'-> "{expected}"', self.decisions()[0])
        self.rows = []
        self.ask(("Login", "Which password shall it get?", options, "Skip"))
        self.assertIn("-> Skip (not chosen: Generate one)", self.decisions()[0])

    def test_one_line_each(self):
        typed = "first\n\n  - second\r\n## Prompts\u2028third"
        self.ask(("A", "One\ntwo?", ("x\ny",), typed), ("B", "ż" * 201, (("w" * 200, "v" * 201),), "w" * 200))
        expected = [
            f'{self.NOON} One two? -> "first - second ## Prompts third" (not chosen: x y)',
            f"{self.NOON} {'ż' * 200}... -> {'w' * 200}: {'v' * 200}...",
        ]
        self.assertEqual(self.decisions(), expected)

    def test_long_text_takes_no_time(self):
        self.ask(("A", "Which?", ("x",), "token password= a:b https://x " * 10_000))
        started = time.monotonic()
        self.assertEqual(len(self.decisions()), 1)
        self.assertLess(time.monotonic() - started, 5)

    def test_repository_shared_by_the_worktrees(self):
        identity = ("-c", "user.name=a", "-c", "user.email=a@example.com")
        for command in (
            ("git", *identity, "commit", "--quiet", "--allow-empty", "-m", "x"),
            ("git", "worktree", "add", "--quiet", "-b", "other", str(self.base / "tree")),
        ):
            subprocess.run(command, cwd=self.repo, env=self.env, check=True, capture_output=True)
        (self.repo / "src").mkdir()
        for project in (self.repo, self.base / "tree", self.repo / "src"):
            with self.subTest(project):
                self.stop(env={"CLAUDE_PROJECT_DIR": str(project)})
                self.assertIn(f"\n- Branch: none\n- Repository: {self.repo / '.git'}\n- Started: ", self.digest())

    def test_no_repository_without_git(self):
        plain = self.base / "plain"
        plain.mkdir()
        self.stop(env={"CLAUDE_PROJECT_DIR": str(plain)})
        self.assertIn(f"- Project: {plain}\n", self.digest())
        self.assertNotIn("- Repository:", self.digest())


class EndTest(HistoryCase):
    def test_end_is_only_marked(self):
        self.prompt("Add a login")
        self.stop()
        self.transcript.unlink()
        self.assertEqual(self.hook("SessionEnd", transcript_path=str(self.transcript), reason="clear"), "")
        self.assertRegex(self.digest(), r"- Add a login\n\nEnded: 20\d\d-\d\d-\d\d \d\d:\d\d\n$")
        self.stop()  # after `claude --resume`
        self.assertNotIn("Ended", self.digest())

    def test_end_without_a_digest(self):
        self.hook("SessionEnd", transcript_path=str(self.transcript))
        self.assertFalse(self.folder.exists())

    def age(self, name, days):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / name).write_text("x", encoding="utf-8")
        os.utime(self.folder / name, (time.time() - days * DAY,) * 2)

    def test_old_digests_are_removed(self):
        cases = {"": 365, "30": 30, "x": 365, "0": 10_000}
        for given, limit in cases.items():
            with self.subTest(given):
                for file in self.folder.glob("*"):
                    file.unlink()
                ages = (29, 31, 364, 366)
                for days in ages:
                    self.age(f"d{days}.md", days)
                    self.age(f"d{days}.recap.md", days)
                self.age("notes.txt", 500)
                self.stop(env={"TOOLKIT_HISTORY_DAYS": given})
                kept = {f"d{days}{end}" for days in ages if days < limit for end in (".md", ".recap.md")}
                self.assertEqual({file.name for file in self.folder.iterdir()}, kept | {"s1.md", "notes.txt"})
        self.age("old.md", 10_000)
        self.stop()  # only the first turn of a session looks for old files
        self.assertTrue((self.folder / "old.md").exists())

    def test_kept_for_a_year(self):
        for days in (364, 366):
            self.age(f"d{days}.md", days)
            self.age(f"d{days}.recap.md", days)
        self.assertNotIn("TOOLKIT_HISTORY_DAYS", self.env)
        self.stop()
        self.assertEqual({file.name for file in self.folder.iterdir()}, {"d364.md", "d364.recap.md", "s1.md"})

    def test_off(self):
        self.stop(env={"TOOLKIT_HOOKS_OFF": f"{OTHERS},history"})
        self.stop(env={"CLAUDE_PLUGIN_DATA": ""})
        self.stop(session="../s1")
        self.stop(agent_id="a1")
        self.hook("Stop", transcript_path=str(self.base / "gone.jsonl"))
        self.assertFalse(self.folder.exists())


class RecapTest(HistoryCase):
    def recap(self, session, hours=0):
        file = self.folder / f"{session}.recap.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("# Login\n\n## Open\n- the tests\n", encoding="utf-8")
        os.utime(file, (time.time() - hours * 3600,) * 2)
        return str(file)

    def session(self, name, hours=0, **options):
        """An earlier session that left a digest and a recap."""
        self.stop(name, **options)
        return self.recap(name, hours)

    def after_clear(self, **keys):
        return self.hook("SessionStart", "new", **{"source": "clear", **keys})

    def test_stands_on_top(self):
        self.recap("s1")
        self.prompt("Add a login")
        self.stop()
        recap = r"\n\n## Recap\n\n### Login\n\n#### Open\n- the tests\n\n## Prompts\n"
        self.assertRegex(self.digest(), rf"- To go on with it: .*{recap}")

    def test_after_clear(self):
        self.session("older", hours=2)
        newest = self.session("newest", hours=1)
        written = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(newest)))
        text = self.after_clear()
        self.assertIn(f"a recap of work in this repository, written {written}.", text)
        self.assertIn(f"read {newest} and go on from its open points", text)
        for source in ("startup", "resume", "compact", "fork"):
            with self.subTest(source):
                self.assertEqual(self.after_clear(source=source), "")
        folder = self.repo / "src"
        folder.mkdir()
        self.assertIn(newest, self.after_clear(env={"CLAUDE_PROJECT_DIR": str(folder)}))

    def end(self, name):
        self.hook("SessionEnd", name, transcript_path=str(self.transcript), reason="clear")

    def test_work_after_the_recap(self):
        """Another conversation ended since then without a recap, so the old one is not what the user comes from."""
        recap = self.session("morning", hours=5)
        os.utime(self.folder / "morning.md", (time.time() - 5 * 3600,) * 2)
        self.assertIn(recap, self.after_clear())
        self.assertIn(recap, self.after_clear())  # nothing has happened since the last /clear
        self.stop("evening")
        self.assertIn(recap, self.after_clear())  # it may still be at work in another window
        self.end("evening")
        self.assertEqual(self.after_clear(), "")
        self.assertIn(self.recap("evening"), self.after_clear())

    def test_a_conversation_next_to_it_ends_first(self):
        recap = self.session("s1", hours=2)
        self.stop("another")
        self.end("another")
        os.utime(self.folder / "another.md", (time.time() - 3600,) * 2)
        self.end("s1")
        self.assertIn(recap, self.after_clear())

    def test_nothing_to_read(self):
        self.assertEqual(self.after_clear(), "")
        self.session("old", hours=25)
        self.session("new")  # its own
        self.recap("without-a-digest")
        elsewhere = self.init(self.base / "elsewhere")
        self.prompt(f"x\n- Project: {self.repo}")
        self.prompt(f"- Project: {self.repo}")
        self.session("elsewhere", env={"CLAUDE_PROJECT_DIR": str(elsewhere)})
        self.assertEqual(self.after_clear(), "")


if __name__ == "__main__":
    unittest.main()
