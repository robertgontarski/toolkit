"""Tests of the search in the digests of earlier sessions. The digests are those that the hook writes."""

import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

from test_history import HistoryCase

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
SCRIPT = PLUGIN / "scripts/history_find.py"
SKILL = PLUGIN / "skills/history/SKILL.md"
STORES = (("Redis", "Fast and shared"), ("Postgres", "Nothing new to run"))


class FindCase(HistoryCase):
    def setUp(self):
        super().setUp()
        self.env["TZ"] = "UTC"
        identity = ("-c", "user.name=a", "-c", "user.email=a@example.com")
        self.git(*identity, "commit", "--quiet", "--allow-empty", "-m", "x")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True)

    def worktree(self, name="tree"):
        self.git("worktree", "add", "--quiet", "-b", name, str(self.base / name))
        return self.base / name

    def session(self, name, *prompts, project=None, last=None):
        """Let the hook write a digest of these prompts and of what is in `self.rows`, and empty the rows."""
        for prompt in prompts:
            self.prompt(prompt)
        self.stop(name, env={"CLAUDE_PROJECT_DIR": str(project or self.repo)})
        self.rows = []
        if last:
            self.change(name, r"(?m)^(- Last activity: ).*", rf"\g<1>{last}")

    def change(self, name, pattern, new):
        text, count = re.subn(pattern, new, self.digest(name))
        self.assertEqual(count, 1)
        (self.folder / f"{name}.md").write_text(text, encoding="utf-8")

    def run_find(self, *args, cwd=None, data=None, session="now", env=()):
        command = [sys.executable, "-B", str(SCRIPT), "--data", str(data or self.base / "data"), "--session", session]
        where = {"cwd": cwd or self.repo, "env": {**self.env, **dict(env)}}
        return subprocess.run([*command, *args], **where, capture_output=True, encoding="utf-8", timeout=30)

    def find(self, *args, **options):
        done = self.run_find(*args, **options)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def found(self, *args, **options):
        """Return the sessions in the order of the output."""
        return re.findall(r"(?m)^## Session (\S+)", self.find(*args, **options))


class FindTest(FindCase):
    def test_a_decision_from_another_worktree(self):
        tree = self.worktree()
        self.ask(("Cache", "Where does the cache live?", STORES, "Postgres"), at="2026-03-01T12:00:00Z")
        self.session("s1", "Add a cache", project=tree, last="2026-03-02 09:00")
        (self.repo / "src").mkdir()
        for cwd in (self.repo, self.repo / "src", tree):
            with self.subTest(cwd):
                text = self.find("postgres", cwd=cwd)
                self.assertTrue(text.startswith("1 of 1 session of this repository match."), text)
                line = "Where does the cache live? -> Postgres: Nothing new to run (not chosen: Redis)"
                self.assertIn(f"- Decisions: 2026-03-01 12:00 {line}\n", text)
                self.assertIn("- Last activity: 2026-03-02 09:00\n", text)
                self.assertIn("- Branch: feature\n", text)
                self.assertIn(f"- Project: {tree}\n", text)
                self.assertIn("`claude --resume s1`", text)
                self.assertIn(str(self.folder / "s1.md"), text)
                self.assertNotIn("Add a cache", text)  # only the lines that match

    def test_another_repository_only_on_request(self):
        other = self.init(self.base / "other")
        self.session("here", "Add a cache")
        self.session("there", "Add a cache", project=other)
        self.assertEqual(self.found("cache"), ["here"])
        self.assertEqual(self.found("cache", cwd=other), ["there"])
        self.assertCountEqual(self.found("--all", "cache"), ["here", "there"])
        self.assertTrue(self.find("--all", "cache").startswith("2 of 2 sessions of all repositories match"))

    def test_a_session_of_an_older_version(self):
        """Its digest does not name the repository, so its folder has to be a worktree that still exists."""
        tree = self.worktree()
        self.folder.mkdir(parents=True)
        (self.folder / "old.recap.md").write_text("# Login\n\n- SAML was too slow\n", encoding="utf-8")
        self.session("old", "Add a cache", project=tree)
        self.change("old", r"- Repository: .*\n", "")
        self.assertIn("- Prompts: Add a cache\n", self.find("cache"))
        self.assertIn("- Recap: SAML was too slow\n", self.find("saml"))
        self.assertEqual(self.found("cache", cwd=tree), ["old"])
        self.git("worktree", "remove", str(tree))
        self.assertEqual(self.found("cache"), [])
        self.assertEqual(self.found("--all", "cache"), ["old"])

    def test_an_older_session_of_the_main_checkout(self):
        self.session("old", "Add a cache")
        self.change("old", r"- Repository: .*\n", "")
        self.assertEqual(self.found("cache", cwd=self.worktree()), ["old"])

    def test_no_match(self):
        self.session("s1", "Add a cache")
        self.session("s2", "Add a login")
        text = self.find("kafka")
        self.assertEqual(text, "No match. Searched 2 sessions of this repository.\n")

    def test_what_is_searched(self):
        self.ask(("Cache", "Which one?", STORES, "Redis"))
        self.call("Write", file_path=str(self.repo / "billing.py"), content="x")
        self.bash("git switch -c invoices")
        self.call("Agent", subagent_type="toolkit:reviewer", prompt="x")
        self.session("s1", "Add a cache")
        self.assertIn("- Files changed: billing.py\n", self.find("billing"))
        self.assertIn("- git and gh commands: `git switch -c invoices`\n", self.find("invoices"))
        for word in ("reviewer", "feature", "Project", "without", "Decisions"):  # headers, titles and agents
            with self.subTest(word):
                self.assertEqual(self.found(word), [])

    def test_a_question_to_the_history_is_no_match(self):
        self.session("asked", "/toolkit:history why kafka", "Go on")
        self.assertEqual(self.found("kafka"), [])
        self.session("both", "/toolkit:history why kafka", "Remove kafka")
        text = self.find("kafka")
        self.assertIn("- Prompts: Remove kafka\n", text)
        self.assertNotIn("why kafka", text)

    def test_without_words_the_newest(self):
        for day in (2, 3, 1):
            self.session(f"s{day}", f"Prompt {day}", last=f"2026-03-0{day} 10:00")
        self.assertEqual(self.found(), ["s3", "s2", "s1"])
        text = self.find()
        self.assertTrue(text.startswith("The newest of 3 sessions of this repository."), text)
        self.assertIn("- Prompts: Prompt 3\n", text)

    def test_this_session_is_marked(self):
        self.session("s1", "Add a cache")
        self.session("s2", "Add a cache")
        text = self.find("cache", session="s2")
        self.assertIn("## Session s2 (this session)\n", text)
        self.assertIn("## Session s1\n", text)

    def test_order(self):
        def decide(name, day, last, answer="Redis"):
            self.ask(("Cache", "Which cache?", ("Redis", "Files"), answer), at=f"2026-03-{day}T12:00:00Z")
            self.session(name, "Go on", last=last)

        decide("older", "01", "2026-03-20 10:00")  # an older decision in a session that went on for longer
        decide("newer", "05", "2026-03-06 10:00")
        self.session("prompt", "Try redis", last="2026-03-25 10:00")
        self.session("words", "A redis cluster", last="2026-01-01 10:00")
        self.assertEqual(self.found("redis"), ["newer", "older", "prompt", "words"])
        self.assertEqual(self.found("redis", "cluster"), ["words", "newer", "older", "prompt"])
        self.assertEqual(self.found("redis", "REDIS", "cluster", "nothing")[0], "words")

    def test_time_of_the_matching_decision_counts(self):
        """A newer decision about something else, or a match in the recap alone, does not make a decision newer."""
        self.ask(("Cache", "Which cache?", ("Redis",), "Redis"), at="2026-03-01T12:00:00Z")
        self.ask(("Login", "Which login?", ("SAML",), "SAML"), at="2026-03-09T12:00:00Z")
        self.session("s1", last="2026-03-10 10:00")
        self.ask(("Cache", "Which cache?", ("Redis",), "Redis"), at="2026-03-05T12:00:00Z")
        self.session("s2", last="2026-03-05 13:00")
        (self.folder / "s3.recap.md").write_text("Redis stays\n", encoding="utf-8")
        self.session("s3", last="2026-03-03 10:00")
        self.assertEqual(self.found("redis"), ["s2", "s3", "s1"])

    def test_newer_decisions_of_a_session_first(self):
        for day, answer in (("01", "Redis"), ("02", "Files")):
            self.ask(("Cache", f"Which cache on day {day}?", ("Redis", "Files"), answer), at=f"2026-03-{day}T12:00:00Z")
        self.session("s1")
        text = self.find("cache")
        self.assertLess(text.index("day 02"), text.index("day 01"))

    def test_outside_a_repository(self):
        plain, sub = self.base / "plain", self.base / "plain/sub"
        sub.mkdir(parents=True)
        self.session("plain", "Add a cache", project=plain)
        self.session("sub", "Add a cache", project=sub)
        self.session("repo", "Add a cache")
        text = self.find("cache", cwd=plain)
        first = text.partition("\n")[0]
        self.assertIn("Git finds no repository here", first)
        self.assertIn(f"only the sessions of the folder {plain} ", first)
        self.assertEqual(self.found("cache", cwd=plain), ["plain"])
        self.assertIn("Git finds no repository here", self.find("kafka", cwd=plain).partition("\n")[0])

    def test_git_does_not_answer(self):
        self.session("repo", "Add a cache")
        empty = self.base / "empty"
        empty.mkdir()
        text = self.find("cache", env={"PATH": str(empty)})
        self.assertIn(f"only the sessions of the folder {self.repo} ", text.partition("\n")[0])
        self.assertIn("## Session repo\n", text)

    def test_letters(self):
        self.session("s1", "Zażółć GĘŚLĄ jaźń")
        for word in ("gęślą", "ZAŻÓŁĆ", "jaz\u0301n\u0301"):  # the last one as macOS writes file names
            with self.subTest(word):
                self.assertEqual(self.found(word), ["s1"])

    def test_words_that_look_like_options_or_patterns(self):
        self.session("s1", "Why git push --force here")
        self.session("s2", "Read a.b")
        self.assertEqual(self.found("--", "--force"), ["s1"])
        self.assertEqual(self.found("--all", "--", "--force"), ["s1"])
        self.assertEqual(self.found("a.b"), ["s2"])
        self.assertEqual(self.found("p.sh"), [])

    def test_nothing_recorded(self):
        text = "No match. Searched 0 sessions of this repository.\n"
        self.assertEqual(self.find("cache"), text)
        self.assertFalse((self.base / "data").exists())
        self.folder.mkdir(parents=True)
        (self.folder / "s1.recap.md").write_text("cache", encoding="utf-8")
        (self.folder / "notes.md").mkdir()
        self.assertEqual(self.find("cache"), text)
        self.assertIn("0 sessions", self.find())

    def test_writes_nothing(self):
        self.session("s1", "Add a cache")

        def state():
            return {path: path.stat().st_mtime_ns for path in self.base.rglob("*")}

        before = state()
        self.find("cache")
        self.assertEqual(state(), before)

    def test_wrong_use(self):
        for args in (["--unknown"], ["--al", "x"], ["--data"], ["--data", ""]):
            with self.subTest(args):
                done = self.run_find(*args)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("usage: history_find.py", done.stderr)
        for args in (["--data", str(self.base)], ["--session", "s1"], []):
            with self.subTest(args):
                command = [sys.executable, "-B", str(SCRIPT), *args]
                self.assertEqual(subprocess.run(command, env=self.env, capture_output=True).returncode, 2)

    def test_at_most_ten_sessions(self):
        for number in range(10, 21):
            self.session(f"s{number}", "Add a cache", last=f"2026-03-{number} 10:00")
            if number == 19:
                self.assertNotIn("left out", self.find("cache"))
        text = self.find("cache")
        self.assertEqual(re.findall(r"## Session s(\d+)", text), [str(number) for number in range(20, 10, -1)])
        self.assertTrue(text.startswith("11 of 11 sessions"))
        self.assertTrue(text.endswith("\n1 more session is left out.\n"), text[-200:])

    def test_at_most_20000_characters(self):
        for number in range(10, 22):
            self.session(f"s{number}", *(f"cache {line} " + "x" * 180 for line in range(150)))
        text = self.find("cache")
        self.assertLessEqual(len(text), 20_000)
        self.assertGreater(len(text), 15_000)
        self.assertEqual(text.count("## Session "), 10)  # one long session does not push out the others
        shown = text.count("- Prompts: ")
        left = sum(int(count) for count in re.findall(r"(\d+) more lines? of this session", text))
        self.assertEqual(shown + left, 1500)
        self.assertTrue(text.endswith("\n2 more sessions are left out.\n"))

    def test_one_very_long_line(self):
        self.folder.mkdir(parents=True)
        (self.folder / "s1.recap.md").write_text("cache " + "x" * 50_000, encoding="utf-8")
        self.session("s1", "Another cache")
        text = self.find("cache")
        self.assertLessEqual(len(text), 20_000)
        self.assertIn("- Recap: cache xxx", text)
        self.assertIn("1 more line of this session", text)


class SkillTest(FindCase):
    """The command as it stands in the skill, with the variables that Claude Code fills in."""

    def skill(self, words, session="now", everywhere=False, cwd=None):
        commands = re.findall(r"```bash\n(.*?)```", SKILL.read_text(encoding="utf-8"), re.S)
        self.assertEqual(len(commands), 1)
        command = commands[0].strip()
        self.assertNotIn("--all", command)  # other repositories only on request
        values = {
            "${CLAUDE_PLUGIN_ROOT}": str(PLUGIN),
            "${CLAUDE_PLUGIN_DATA}": str(self.base / "data"),
            "${CLAUDE_SESSION_ID}": session,
            "-- '<stem>' '<stem>'": "--all " * everywhere + "-- " + words,
        }
        for name, value in values.items():
            self.assertEqual(command.count(name), 1, name)
            command = command.replace(name, value)
        self.assertNotRegex(command, r"[$<>]")
        self.assertTrue(command.startswith("python3 "))
        command = shlex.quote(sys.executable) + command[len("python3") :]
        where = {"cwd": cwd or self.repo, "env": self.env}
        done = subprocess.run(["sh", "-c", command], **where, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def test_the_command_finds_a_decision(self):
        tree = self.worktree()
        self.ask(("Cache", "Where does the cache live?", STORES, "Postgres"), at="2026-03-01T12:00:00Z")
        self.session("s1", "Add a cache", project=tree)
        for words in ("'cach' 'postgr'", "'--force' 'cach'", ""):
            with self.subTest(words):
                text = self.skill(words)
                self.assertIn("- Decisions: 2026-03-01 12:00 Where does the cache live? -> Postgres", text)
                self.assertIn("`claude --resume s1`", text)

    def test_the_command_without_a_match(self):
        self.session("s1", "Add a cache")
        self.assertTrue(self.skill("'kafka'").startswith("No match."))

    def test_the_command_for_all_repositories(self):
        self.session("there", "Add a cache", project=self.init(self.base / "other"))
        self.assertTrue(self.skill("'cach'").startswith("No match."))
        self.assertIn("## Session there", self.skill("'cach'", everywhere=True))

    def test_the_skill_quotes_the_output(self):
        """What the skill tells Claude to look for is what the script prints."""
        self.session("s1", "Add a cache")
        skill = SKILL.read_text(encoding="utf-8")
        for quoted, output in (
            ("(this session)", self.skill("'cach'", session="s1")),
            ("No match.", self.skill("'kafka'")),
            ("Git finds no repository here", self.skill("'cach'", cwd=self.base)),
        ):
            with self.subTest(quoted):
                self.assertIn(f"`{quoted}`", skill)
                self.assertIn(quoted, output)


if __name__ == "__main__":
    unittest.main()
