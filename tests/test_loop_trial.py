"""Tests of the trial of the loop: the project it writes, and what it reads from a transcript."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRIAL, PLAN_CHECK = ROOT / "scripts/loop_trial.py", ROOT / "plugins/toolkit/scripts/plan.py"
sys.path.insert(0, str(PLAN_CHECK.parent))
import plan as plans  # noqa: E402

LOOP = 'python3 -B "/p/scripts/loop.py" --data "/d" --session "s1"'
START = f'{LOOP} start "docs/plans/trial.md"'
# Without the two settings of Python, a run of the tests leaves the files that a .gitignore has to hide
ENV = {
    name: value
    for name, value in os.environ.items()
    if not name.startswith(("GIT_", "TOOLKIT_", "CLAUDE", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"))
}


def run(*command, cwd=None, **env):
    return subprocess.run(command, cwd=cwd, env={**ENV, **env}, capture_output=True, encoding="utf-8", timeout=60)


class TrialCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def trial(self, *args, **env):
        return run(sys.executable, "-B", str(TRIAL), *map(str, args), **env)


class NewTest(TrialCase):
    def new(self, name="shop"):
        folder = self.base / name
        done = self.trial("new", folder)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return folder

    def git(self, folder, *args):
        done = run("git", *args, cwd=folder)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_the_work_starts_on_a_branch_beside_a_commit_on_main(self):
        folder = self.new()
        self.assertEqual(self.git(folder, "symbolic-ref", "--short", "HEAD"), "feature/trial")
        self.assertEqual(self.git(folder, "rev-parse", "main"), self.git(folder, "rev-parse", "HEAD"))
        self.assertEqual(self.git(folder, "status", "--porcelain", "--untracked-files=all"), "")

    def test_the_plan_passes_the_plan_check_and_all_steps_can_run_unattended(self):
        folder = self.new()
        done = run(sys.executable, "-B", str(PLAN_CHECK), "check", "docs/plans/trial.md", cwd=folder)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("OK: 0 of 6 steps done", done.stdout)
        self.assertIn("Can run unattended: 1, 2, 3, 4, 5, 6\n", done.stdout)

    def test_every_step_has_a_module_of_its_own_changes_shared_code_and_asks_for_15_cases(self):
        folder = self.new()
        text = (folder / "docs/plans/trial.md").read_text(encoding="utf-8")
        plan = plans.parse(text, folder)
        self.assertEqual([step.id for step in plan.steps], ["1", "2", "3", "4", "5", "6"])
        modules = []
        for step in plan.steps:
            own = [path for path, new in step.files if new and path.startswith("shop/")]
            self.assertEqual(len(own), 1, step.id)
            modules += own
            self.assertIn(("shop/common.py", False), step.files)
            self.assertEqual(step.checks, ["python3 -m unittest -v"])
        self.assertEqual(len(set(modules)), 6)
        details = text.split("## Steps")[1].split("## Checks")[0].split("- [ ] ")[1:]
        for step in details:
            self.assertIn("at least 15 test cases", step)

    def test_the_check_of_the_plan_is_green_before_the_first_step(self):
        folder = self.new()
        done = run(sys.executable, "-m", "unittest", "-v", cwd=folder)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stderr, r"Ran [1-9]\d* tests")
        self.assertEqual(self.git(folder, "status", "--porcelain", "--untracked-files=all"), "")

    def test_an_empty_directory_is_taken(self):
        (self.base / "shop").mkdir()
        self.assertTrue((self.new() / "docs/plans/trial.md").is_file())

    def test_a_directory_with_files_is_refused_and_left_alone(self):
        folder = self.base / "mine"
        folder.mkdir()
        (folder / ".env").write_text("kept", encoding="utf-8")
        done = self.trial("new", folder)
        self.assertEqual(done.returncode, 1)
        self.assertIn("is not empty", done.stderr)
        self.assertEqual([path.name for path in folder.iterdir()], [".env"])
        self.assertEqual((folder / ".env").read_text(encoding="utf-8"), "kept")

    def test_git_that_fails_is_named_with_its_reason(self):
        home = self.base / "home"
        home.mkdir()
        (home / ".gitconfig").write_text("[broken\n", encoding="utf-8")
        done = self.trial("new", self.base / "shop", HOME=str(home), XDG_CONFIG_HOME=str(home))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, r"git failed: .*bad config")

    def test_a_computer_without_git(self):
        done = self.trial("new", self.base / "shop", PATH=str(self.base))
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("the project could not be written", done.stderr)

    def test_a_file_is_refused(self):
        file = self.base / "notes.txt"
        file.write_text("kept", encoding="utf-8")
        done = self.trial("new", file)
        self.assertEqual(done.returncode, 1)
        self.assertIn("is not a directory", done.stderr)
        self.assertEqual(file.read_text(encoding="utf-8"), "kept")


def answer(size, *calls, **keys):
    """A row with an answer of Claude, whose request had this size, and the tools it calls."""
    usage = {"input_tokens": 3, "cache_read_input_tokens": size - 1003, "cache_creation_input_tokens": 1000}
    message = {"usage": {**usage, "output_tokens": 77_000}, "content": list(calls)}
    return {"type": "assistant", "isSidechain": False, "message": message, **keys}


def call(number, name="Bash", **given):
    return {"type": "tool_use", "id": number, "name": name, "input": given}


def result(number, content="ok", error=False, **keys):
    part = {"type": "tool_result", "tool_use_id": number, "content": content, "is_error": error}
    return {"type": "user", "isSidechain": False, "message": {"content": [part]}, **keys}


def compacted(size):
    return {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"postTokens": size}}


def start(size, number="start"):
    return answer(size, call(number, command=START))


def tick(size, step=3, number="tick"):
    return answer(size, call(number, "Edit", old_string=f"- [ ] {step}. Last", new_string=f"- [x] {step}. Last"))


class MeasureTest(TrialCase):
    def measure(self, *rows, steps=3):
        transcript = self.base / "talk.jsonl"
        lines = [row if isinstance(row, str) else json.dumps(row, separators=(",", ":")) for row in rows]
        transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return self.trial("measure", transcript, "--steps", steps)

    def measured(self, *rows, **options):
        done = self.measure(*rows, **options)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def lists(self, output):
        """Return the list of the calls with `diff` or `unittest`, and that of the largest results."""
        calls, _, largest = output.partition("Calls with diff or unittest")[2].partition("largest results")
        return calls, largest

    def assert_fails(self, message, *rows, **options):
        done = self.measure(*rows, **options)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn(message, done.stderr)

    def test_the_growth_from_the_start_of_the_loop_to_the_last_tick_and_per_step(self):
        output = self.measured(answer(20_000), start(50_000), result("start"), answer(65_000), tick(80_000))
        self.assertIn("growth: 30,000 tokens, 10,000 per step\n", output)
        self.assertIn("compactions: 0\n", output)
        self.assertIn("Growth after that tick: 0 tokens\n", output)

    def test_one_step_is_enough(self):
        output = self.measured(start(50_000), tick(80_000, step=1), steps=1)
        self.assertIn("growth: 30,000 tokens, 30,000 per step\n", output)

    def test_no_step_is_refused(self):
        done = self.measure(start(50_000), tick(80_000), steps=0)
        self.assertEqual((done.returncode, done.stdout), (2, ""))

    def test_rows_of_agents_do_not_count(self):
        agent = {"isSidechain": True}
        output = self.measured(
            answer(900_000, call("a1", command=START), **agent),
            start(50_000),
            answer(400_000, call("a2", "Edit", new_string="- [x] 3. Last"), **agent),
            answer(500_000, call("a3", command="git diff of an agent"), **agent),
            result("a3", "x" * 90_000, **agent),
            tick(80_000),
            answer(700_000, **agent),
        )
        self.assertIn("growth: 30,000 tokens,", output)
        self.assertIn("Growth after that tick: 0 tokens\n", output)
        self.assertNotIn("of an agent", output)
        self.assertNotIn("90,000", output)

    def test_a_compaction_does_not_lower_the_sum(self):
        # The first request after it is larger than what Claude Code names, because the system prompt comes on top
        output = self.measured(
            start(50_000),
            answer(90_000),
            compacted(12_000),
            answer(40_000),
            tick(60_000),
            compacted(9_000),
            answer(35_000),
            answer(45_000),
        )
        self.assertIn("growth: 60,000 tokens, 20,000 per step\n", output)
        self.assertIn("compactions: 1\n", output)
        self.assertIn("Growth after that tick: 10,000 tokens\n", output)

    def test_what_comes_after_the_last_tick_counts_only_on_its_own(self):
        output = self.measured(
            start(50_000),
            tick(80_000),
            answer(120_000, call("late", command="python3 -m unittest -v")),
            result("late", "y" * 5_000),
            answer(200_000),
        )
        self.assertIn("growth: 30,000 tokens,", output)
        self.assertIn("Growth after that tick: 120,000 tokens\n", output)
        self.assertNotIn("unittest -v", output)
        self.assertNotIn("5,000", output)

    def test_the_tick_is_that_of_the_named_step(self):
        rows = (start(50_000), tick(60_000, step=16, number="t16"), tick(70_000, step=2, number="t2"), tick(80_000))
        self.assertIn("growth: 30,000 tokens,", self.measured(*rows))
        self.assert_fails("no tick of step 6", *rows, steps=6)

    def test_a_tick_that_failed_is_none(self):
        output = self.measured(
            start(50_000),
            tick(60_000, number="bad"),
            result("bad", "String to replace not found", error=True),
            tick(80_000),
        )
        self.assertIn("growth: 30,000 tokens,", output)

    def test_a_refused_start_and_another_command_do_not_begin_the_loop(self):
        refused = (start(10_000, number="no"), result("no", "Exit code 1\nRefused: a problem", error=True))
        status = answer(20_000, call("status", command=f"{LOOP} status"))
        output = self.measured(*refused, status, start(50_000), result("start"), tick(80_000))
        self.assertIn("growth: 30,000 tokens,", output)
        self.assert_fails("no loop was started", *refused, status, tick(80_000))

    def test_a_transcript_without_the_tick_after_the_start(self):
        self.assert_fails("no tick of step 3", tick(40_000), start(50_000), answer(80_000))

    def test_a_missing_transcript(self):
        done = self.trial("measure", self.base / "gone.jsonl", "--steps", 3)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("cannot read", done.stderr)

    def test_a_line_that_is_half_written_is_passed_over(self):
        output = self.measured(start(50_000), tick(80_000), '{"type":"assistant","message":{"usage":')
        self.assertIn("growth: 30,000 tokens,", output)

    def test_every_diff_and_test_run_is_listed_however_small(self):
        output = self.measured(
            start(50_000),
            answer(51_000, call("d", command="git diff --stat")),
            result("d", "ab"),
            answer(52_000, call("u", command="cd app &&\npython3 -m unittest -q")),
            result("u", [{"type": "text", "text": "abc"}, {"type": "text", "text": "defg"}]),
            answer(53_000, call("o", command="git log --oneline")),
            result("o", "z" * 9),
            tick(80_000),
        )
        calls, _ = self.lists(output)
        self.assertRegex(calls, r"\n +2  Bash  git diff --stat\n")
        self.assertRegex(calls, r"\n +7  Bash  cd app && python3 -m unittest -q\n")
        self.assertNotIn("git log", calls)

    def test_the_five_largest_results_of_all_tools(self):
        rows = [start(50_000)]
        for number, size in enumerate((600, 100, 500, 200, 400, 300)):
            rows += [
                answer(50_000, call(f"r{number}", "Read", file_path=f"/f{size}")),
                result(f"r{number}", "x" * size),
            ]
        _, largest = self.lists(self.measured(*rows, tick(80_000)))
        shown = [line.split()[-1] for line in largest.splitlines() if "Read" in line]
        self.assertEqual(shown, ["/f600", "/f500", "/f400", "/f300", "/f200"])


if __name__ == "__main__":
    unittest.main()
