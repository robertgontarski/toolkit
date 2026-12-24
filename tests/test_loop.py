"""Tests of the loop: its commands, what every hook decides, and which commands run without a question."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
LOOP = PLUGIN / "scripts/loop.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import loop as loops  # noqa: E402

PLAN = """\
# Plan: Greetings
Branch: feature
Base: 1a2b3c4

## Goal
People are greeted.
## Acceptance criteria
- A1: The file says hello.
## Out of scope
- Other languages
## Steps
- [ ] 1. Say hello
  - files: `one.txt` (new)
  - check: `test -f one.txt || false`
  - covers: A1
- [ ] 2. Say goodbye
  - files: `two.txt` (new)
  - check: `npm test`
- [ ] 3. Say it louder
  - files: `three.txt` (new)
  - check: `test -f three.txt || false`
## Checks
- `make check`
## Notes
"""


class LoopCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.new_repo("work")
        self.data = self.base / "data"
        self.plan = self.repo / "docs/plans/greet.md"
        self.plan.parent.mkdir(parents=True)
        self.plan.write_text(PLAN, encoding="utf-8")
        self.session = "first"

    def new_repo(self, name, branch="feature"):
        path = self.base / name
        subprocess.run(["git", "init", "--quiet", f"--initial-branch={branch}", str(path)], check=True)
        return path

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_", "CLAUDE"))}
        return {**env, "CLAUDE_PLUGIN_DATA": str(self.data), "CLAUDE_CODE_SESSION_ID": self.session, **extra}

    def run_loop(self, *args, cwd=None, given=None, **env):
        done = subprocess.run(
            [sys.executable, "-B", str(LOOP), "--data", str(self.data), "--session", given or self.session, *args],
            cwd=cwd or self.repo, env=self.env(**env), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(done.stderr, "")
        return done.returncode, done.stdout

    def ok(self, *args, **options):
        code, text = self.run_loop(*args, **options)
        self.assertEqual(code, 0, text)
        return text

    def refused(self, *args, **options):
        code, text = self.run_loop(*args, **options)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("Refused: "))
        return text

    def start(self, *args, **options):
        return self.ok("start", str(self.plan), *args, **options)

    def hook(self, name, env=None, **event):
        event = {"hook_event_name": name, "session_id": self.session, "cwd": str(self.repo), **event}
        done = subprocess.run(
            [sys.executable, "-B", str(LOOP), "hook"], input=json.dumps(event, ensure_ascii=False), encoding="utf-8",
            cwd=self.repo, env=self.env(**env or {}), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout) if done.stdout else {}

    def push(self, **event):
        """The Stop hook sends Claude on. Return what it says."""
        answer = self.hook("Stop", **event)
        self.assertEqual(answer.keys(), {"hookSpecificOutput"}, answer)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "Stop")
        return answer["hookSpecificOutput"]["additionalContext"]

    def end(self, **event):
        """The Stop hook ends the loop. Return the reason for the user."""
        answer = self.hook("Stop", **event)
        self.assertEqual(answer.keys(), {"systemMessage"}, answer)
        self.assertFalse(self.running())
        return answer["systemMessage"]

    def running(self, session=None):
        return (self.data / f"loops/{session or self.session}.json").exists()

    def state(self):
        return json.loads((self.data / f"loops/{self.session}.json").read_text(encoding="utf-8"))

    def edit(self, old, new):
        text = self.plan.read_text(encoding="utf-8")
        self.assertIn(old, text)
        self.plan.write_text(text.replace(old, new, 1), encoding="utf-8")

    def tick(self, *steps):
        for step in steps:
            self.edit(f"- [ ] {step}.", f"- [x] {step}.")


class CommandTest(LoopCase):
    def test_start(self):
        text = self.start()
        self.assertIn("at most 6 times", text)
        self.assertIn("Next: 1. Say hello", text)
        self.assertNotIn("Base:", text)
        state = self.state()
        self.assertEqual((state["plan"], state["root"], state["turns"]), (str(self.plan), str(self.repo), 0))

    def test_relative_path_from_a_subdirectory(self):
        self.ok("start", "plans/greet.md", cwd=self.repo / "docs")
        self.assertEqual(self.state()["plan"], str(self.plan))

    def test_limit(self):
        steps = "".join(f"- [ ] {n}. More\n  - files: `one.txt`\n  - check: `true`\n" for n in range(4, 11))
        self.edit("## Checks", steps + "## Checks")
        self.assertIn("at most 20 times", self.start())
        self.assertIn("at most 9 times", self.start("--max", "9"))
        self.assertIn("at most 9 times", self.start())
        self.push()
        self.assertIn("turn 1 of 3", self.start("--max", "2"))
        self.ok("stop", "x")
        self.edit("- [ ] 5. More\n  - files: `one.txt`\n  - check: `true`", "- [ ] 5. More\n  - manual: a purchase")
        self.assertIn("at most 8 times", self.start())
        self.ok("stop", "x")
        self.edit("- [ ] 5. More\n  - manual: a purchase\n", "".join(
            f"- [ ] {n}. More\n  - files: `one.txt`\n  - check: `true`\n" for n in range(20, 50)))
        self.assertIn("at most 50 times", self.start())
        for value in ("0", "51", "x", "-1"):
            self.assertIn("number from 1 to 50", self.refused("start", str(self.plan), "--max", value))

    def test_start_refuses(self):
        self.edit("- [ ] 1.", "- [ ] 1. Buy it\n  - manual: needs a card\n- [ ] 4.")
        self.assertIn("step 1 needs a person: Buy it (needs a card)", self.refused("start", str(self.plan)))
        self.edit("- [ ] 1.", "- [x] 1.")
        self.start()
        self.ok("stop", "x")
        self.edit("  - check: `npm test`\n", "")
        self.assertIn("step 2 has no 'check:'", self.refused("start", str(self.plan)))
        self.assertIn("cannot be read", self.refused("start", "missing.md"))
        self.assertIn("not a git repository", self.refused("start", str(self.plan), cwd=self.base))
        self.assertIn("switched off", self.refused("start", str(self.plan), TOOLKIT_HOOKS_OFF="Loop, x"))
        self.assertFalse(self.running())

    def test_start_refuses_a_protected_branch(self):
        text = self.refused("start", str(self.plan), TOOLKIT_PROTECTED_BRANCHES="fea*")
        self.assertIn("feature is a protected", text)
        main = self.new_repo("other", branch="main")
        self.assertIn("main is a protected", self.refused("start", str(self.plan), cwd=main))
        self.ok("start", str(self.plan), cwd=main, TOOLKIT_PROTECTED_BRANCHES="")

    def test_start_again_keeps_the_counters(self):
        self.start()
        self.push()
        self.push()
        self.hook("Interrupt", source="user")
        self.assertIn("turn 2 of 6", self.start())
        state = self.state()
        self.assertEqual((state["turns"], state["stall"], state["paused"]), (2, 0, False))
        self.ok("stop", "x")
        self.assertIn("at most 6 times", self.start())
        self.assertEqual(self.state()["turns"], 0)

    def test_notes_on_start(self):
        self.edit("Base: 1a2b3c4\n", "")
        self.edit("- [ ] 3. Say it louder\n  - files: `three.txt` (new)\n  - check: `test -f three.txt || false`",
                  "- [ ] 3. Buy it\n  - manual: needs a card")
        text = self.start()
        self.assertIn("no `Base:` line", text)
        self.assertIn("ends before step 3, which needs a person: needs a card", text)

    def test_another_session(self):
        self.start()
        self.push()
        other_plan = self.plan.with_name("other.md")
        other_plan.write_text(PLAN, encoding="utf-8")
        self.session = "second"
        for plan in (self.plan, other_plan):
            text = self.refused("start", str(plan))
            self.assertIn("session first", text)
            self.assertIn("last active 0 min ago", text)
        self.assertIn("Session first", self.ok("status"))
        elsewhere = self.new_repo("elsewhere")
        self.assertIn("session first", self.refused("start", str(self.plan), cwd=elsewhere))
        self.ok("start", str(other_plan), cwd=elsewhere)  # another worktree with its own plan
        self.ok("stop", "x")
        self.assertIn("turn 1 of 6", self.start("--take-over"))
        self.assertFalse(self.running("first"))
        self.assertTrue(self.running("second"))
        self.assertEqual(self.state()["session"], "second")

    def test_take_over_with_another_plan_starts_anew(self):
        self.start()
        self.push()
        other_plan = self.plan.with_name("other.md")
        other_plan.write_text(PLAN, encoding="utf-8")
        self.assertIn("this session has a loop", self.refused("start", str(other_plan)))
        self.assertIn("at most 6 times", self.ok("start", str(other_plan), "--take-over"))
        self.assertEqual(self.state()["turns"], 0)

    def test_a_damaged_state_of_another_session(self):
        for name, text in (("a.json", "{"), ("b.json", "[1]"), ("c.json", '{"a": 1}'), ("notes.txt", "x")):
            path = self.data / "loops" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.start()

    def test_the_last_active_session_comes_first(self):
        self.start()
        state = self.state()
        hour = 3600
        for name, age in (("old", 72 * hour), ("young", 3 * hour)):
            path = self.data / f"loops/{name}.json"
            path.write_text(json.dumps({**state, "session": name}), encoding="utf-8")
            os.utime(path, (time.time() - age,) * 2)
        self.ok("stop", "x")
        self.assertIn("session young", self.refused("start", str(self.plan)))
        text = self.ok("status")
        self.assertIn("last active 3 hours ago", text)
        self.assertIn("last active 3 days ago", text)
        self.start("--take-over")
        self.assertEqual([path.stem for path in (self.data / "loops").glob("*.json")], ["first"])

    def test_new_id_of_the_same_conversation(self):
        self.start()
        self.session = "second"
        for verb in (["continue"], ["review", "approve"]):
            text = self.refused(*verb, given="first")
            self.assertIn(f'start "{self.plan}" --take-over', text)
        self.assertTrue(self.running("first"))
        self.start("--take-over", given="first")
        self.assertTrue(self.running("second"))
        self.assertIn("Next: 1.", self.ok("continue", given="first"))
        self.session = "third"
        self.ok("stop", "x", given="second")  # also when the plan is broken and nobody could take it over
        self.assertFalse(self.running("second"))

    def test_without_the_variable_the_given_id_counts(self):
        self.start(given="given", CLAUDE_CODE_SESSION_ID="")
        self.assertTrue(self.running("given"))
        self.assertIn("not a session id", self.refused("status", given="../x", CLAUDE_CODE_SESSION_ID=""))

    def test_continue(self):
        self.assertIn("start <plan>", self.refused("continue"))
        self.start()
        self.push()
        self.hook("Interrupt", source="user")
        self.assertIn("turn 1 of 6", self.ok("continue"))
        self.assertIn("turn 2 of 6", self.push())

    def test_continue_before_a_manual_step(self):
        self.edit("- [ ] 2. Say goodbye", "- [ ] 2. Buy it\n  - manual: needs a card\n- [ ] 4. Say goodbye")
        self.start()
        self.tick(1)
        for verb in ("continue", "status"):
            text = self.ok(verb)
            self.assertIn("Stop here, because step 2 needs a person", text)
            self.assertNotIn("Next:", text)

    def test_what_starts_the_count_anew(self):
        for verb in (["continue"], ["start", str(self.plan)]):
            self.start()
            self.push()
            self.push()
            self.tick(1)
            self.ok(*verb)
            self.push()
            self.push()
            self.end()
            self.edit("- [x] 1.", "- [ ] 1.")
        self.start()
        self.tick(1, 2, 3)
        self.push()
        self.push()
        self.push()
        self.hook("Interrupt", source="user")
        self.ok("review", "revise")
        self.push()

    def test_switched_off(self):
        self.start()
        self.assertIn("switched off", self.refused("continue", TOOLKIT_HOOKS_OFF="loop"))
        self.ok("stop", "x", TOOLKIT_HOOKS_OFF="loop")

    def test_status_with_a_broken_plan(self):
        self.start()
        self.plan.write_text("x", encoding="utf-8")
        text = self.ok("status")
        self.assertIn("turn 0 of 6", text)
        self.assertRegex(text, r"There is a problem: .* and \d+ more")

    def test_continue_accepts_a_changed_plan_the_second_time(self):
        self.start()
        self.edit("- `make check`", "- `true`")
        self.assertIn("The plan was changed", self.ok("status"))
        self.hook("Interrupt", source="user")
        self.assertIn("The plan was changed", self.ok("continue"))
        self.tick(1, 2, 3)
        self.assertIn("The plan was changed", self.refused("review", "approve"))
        self.ok("continue")
        self.ok("review", "approve")

    def test_start_does_not_accept_a_changed_plan(self):
        self.start()
        self.edit("The file says hello.", "The file exists.")
        self.assertIn("The plan was changed", self.start())
        self.assertIn("The plan was changed", self.push())

    def test_review(self):
        self.start()
        self.assertIn("step 1 is still open", self.refused("review", "approve"))
        self.tick(1, 2, 3)
        self.edit("The file says hello.", "The file exists.")
        self.assertIn("The plan was changed", self.refused("review", "approve"))
        self.edit("The file exists.", "The file says hello.")
        self.assertIn("finished", self.ok("review", "approve"))
        self.assertFalse(self.running())
        self.assertIn("nothing to record", self.refused("review", "approve"))

    def test_two_reviews(self):
        self.start()
        self.tick(1, 2, 3)
        self.assertIn("second and last time", self.ok("review", "revise"))
        self.assertIn("The first review asked for changes", self.push())
        self.assertIn("word for word", self.ok("review", "revise"))
        self.assertFalse(self.running())
        self.assertEqual(self.hook("Stop"), {})

    def test_stop_and_status(self):
        self.assertIn("no loop", self.ok("status"))
        self.assertIn("no loop", self.refused("stop", "x"))
        self.start()
        self.hook("Interrupt", source="user")
        self.assertIn("turn 0 of 6, paused", self.ok("status"))
        self.assertIn("has ended: npm is missing", self.ok("stop", "npm is missing"))
        self.assertEqual(list((self.data / "loops").glob("*.json")), [])

    def test_usage(self):
        for args in ([], ["go"], ["start"], ["start", "a.md", "b.md"], ["review"], ["review", "maybe"], ["stop"],
                     ["continue", "x"], ["start", "a.md", "--max"], ["start", "--force"]):
            with self.subTest(args):
                self.refused(*args)


class StopTest(LoopCase):
    def test_no_loop_no_output(self):
        for name in ("Stop", "SubagentStop", "Interrupt", "SessionStart"):
            self.assertEqual(self.hook(name, source="user"), {})
        self.assertFalse(self.data.exists())
        self.start()
        self.session = "second"
        self.assertEqual(self.hook("Stop"), {})

    def test_it_names_the_next_step(self):
        self.start()
        text = self.push()
        for part in ("turn 1 of 6", str(self.plan), "0 of 3 steps done. Next: 1. Say hello.", 'stop "<reason>"'):
            self.assertIn(part, text)
        self.assertNotIn("\n", text)
        self.tick(1)
        self.assertIn("turn 2 of 6", self.push())
        self.tick(2, 3)
        self.assertIn("review approve", self.push())

    def test_three_turns_without_progress(self):
        self.start()
        self.push()
        self.push()
        self.tick(1)
        self.push()
        self.push()
        self.push()
        self.edit("## Notes\n", "## Notes\n- still trying\n")  # a note is not progress
        text = self.end()
        self.assertIn("3 turns in a row", text)
        self.assertIn("Step 2 is still open: Say goodbye", text)
        self.assertIn("docs/plans/greet.md", text)

    def test_unticking_is_not_progress(self):
        self.start()
        self.tick(1)
        self.push()
        self.edit("- [x] 1.", "- [ ] 1.")
        self.push()
        self.tick(1)
        self.push()
        self.end()

    def test_the_review_is_missing(self):
        self.start()
        self.tick(1, 2, 3)
        for _ in range(3):
            self.push()
        text = self.end()
        self.assertIn("the review is not", text)
        self.assertNotIn("loop command", text)

    def test_limit(self):
        self.start("--max", "2")
        self.push()
        self.tick(1)
        self.push()
        self.tick(2)
        self.assertIn("limit of 2 turns", self.end())

    def test_manual_step(self):
        self.edit("- [ ] 2. Say goodbye", "- [ ] 2. Buy it\n  - manual: needs a card\n- [ ] 4. Say goodbye")
        self.start()
        self.push()
        self.tick(1)
        self.assertIn("step 2 needs a person: Buy it (needs a card)", self.end())

    def test_plan_that_cannot_be_used(self):
        self.start()
        self.edit("  - check: `npm test`\n", "")
        self.assertIn("step 2 has no 'check:'", self.end())
        self.edit("  - files: `two.txt` (new)\n", "  - files: `two.txt` (new)\n  - check: `npm test`\n")
        self.start()
        text = self.plan.read_bytes()
        self.plan.write_bytes(b"\xff")
        self.assertIn("cannot be read", self.end())
        self.plan.write_bytes(text)
        self.start()
        self.plan.unlink()
        self.assertIn("cannot be read", self.end())

    def test_changed_plan(self):
        self.start()
        self.edit("The file says hello.", "The file exists.")
        self.assertIn("The plan was changed", self.push())
        self.tick(1)
        self.assertIn("Next: 2.", self.push())  # only once
        self.edit("The file exists.", "The file says hello.")
        self.assertIn("Next: 2.", self.push())
        self.edit("The file says hello.", "The file exists.")
        self.assertIn("The plan was changed", self.push())
        self.ok("continue")
        self.assertIn("Next: 2.", self.push())
        self.tick(2, 3)
        self.ok("review", "approve")

    def test_a_check_with_special_characters(self):
        check = "pytest 'a[1].py' -k 'x or (y)'"
        self.edit("npm test", check)
        self.start()
        task = {"type": "shell", "status": "running", "command": check}
        self.assertEqual(self.hook("Stop", background_tasks=[task]), {})

    def test_background_work(self):
        self.start()
        waiting = [
            {"type": "subagent", "status": "running"},
            {"type": "workflow", "status": "running", "name": "x"},
            {"type": "shell", "status": "running", "command": "npm test"},
            {"type": "shell", "status": "running", "command": "cd app && npm test 2>&1 | tail -5"},
            {"type": "shell", "status": "running", "command": "make check > out.txt"},
            {"type": "shell", "status": "running", "command": 'CI=1 npm test > "$OUT" 2>&1; echo "exit $?"'},
        ]
        for command in (
            'npm test 2>&1 | grep -E "fail|error" | tail -3', "npm test &> out.txt", "npm test && make check",
            "timeout 600 npm test", "cd app; npm test", "make check 2>&1 | tee log 2>&1; echo done",
            "(npm test) > out.txt 2>&1", "{ npm test; } 2>&1 | tail -5",
        ):
            waiting.append({"type": "shell", "status": "running", "command": command})
        path = self.data / "loops/first.json"
        for task in waiting:
            os.utime(path, (1, 1))
            with self.subTest(task):
                self.assertEqual(self.hook("Stop", background_tasks=[task]), {})
                self.assertGreater(path.stat().st_mtime, time.time() - 60)
        self.assertEqual(self.state()["turns"], 0)
        other = [
            {"type": "shell", "status": "running", "command": "npm test-server"},
            {"type": "shell", "status": "running", "command": "npm test --watch"},
            {"type": "shell", "status": "running", "command": "my-npm test"},
            {"type": "shell", "status": "running", "command": "npm test && npm start"},
            {"type": "shell", "status": "running", "command": "npm test | grep 'a'; npm start"},
            {"type": "shell", "status": "running", "command": "npm test; node server.js"},
            {"type": "shell", "status": "running", "command": "(npm test; npm start)"},
            {"type": "shell", "status": "running", "command": "npm test & node server.js"},
            {"type": "shell", "status": "running", "command": "npm test\nnode server.js"},
            {"type": "shell", "status": "running", "command": "npm test | tee log; tail -f log"},
            {"type": "shell", "status": "running", "command": "while ! npm test; do sleep 5; done"},
            {"type": "monitor", "status": "running", "command": "tail -f log"},
            {"type": "subagent", "status": "completed"},
        ]
        self.push(background_tasks=other)

    def test_agent_that_has_just_finished(self):
        self.start()
        self.push()
        self.push()
        self.hook("SubagentStop", agent_id="a", agent_type="toolkit:reviewer")
        text = self.push(background_tasks=[])  # would be the third turn without progress
        self.assertIn("An agent has just finished", text)
        self.push()
        path = self.data / "loops/first.json"
        path.write_text(json.dumps({**self.state(), "agent": time.time() - 31}), encoding="utf-8")
        self.end()

    def test_agent_that_finished_long_ago(self):
        self.start()
        self.hook("SubagentStop")
        path = self.data / "loops/first.json"
        path.write_text(json.dumps({**self.state(), "agent": 1}), encoding="utf-8")
        self.assertNotIn("just finished", self.push())
        self.assertEqual(self.state()["stall"], 1)

    def test_agents_do_not_get_around_the_limit(self):
        self.start("--max", "3")
        for _ in range(3):
            self.hook("SubagentStop")
            self.push()
        self.hook("SubagentStop")
        self.assertIn("limit of 3", self.end())
        self.assertEqual(list((self.data / "loops").glob("*.json")), [])

    @unittest.skipIf(os.name == "nt", "without a lock on Windows")
    def test_events_at_the_same_time(self):
        for _ in range(8):
            self.start()
            with ThreadPoolExecutor(3) as pool:
                for event in ("Stop", "Interrupt", "SubagentStop"):
                    pool.submit(self.hook, event, source="user")
            self.assertTrue(self.state()["paused"])
            self.assertTrue(self.state()["agent"])
            self.ok("stop", "x")

    def test_pause(self):
        self.start()
        self.hook("Interrupt", source="session")
        self.push()
        self.hook("Interrupt", source="user", reason="stop")
        self.assertEqual(self.hook("Stop"), {})
        self.ok("continue")
        self.push()

    def test_switching_off(self):
        self.start()
        for value in ("loop", "all", "git,LOOP"):
            self.assertEqual(self.hook("Stop", env={"TOOLKIT_HOOKS_OFF": value}), {})
        self.assertIn("additionalContext", str(self.hook("Stop", env={"TOOLKIT_HOOKS_OFF": "git"})))

    def test_a_failure_blocks_nothing(self):
        for text in ("not json", "[]"):
            done = subprocess.run([sys.executable, "-B", str(LOOP), "hook"], input=text, env=self.env(),
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.start()
        (self.data / "loops/first.json").write_text("{", encoding="utf-8")
        done = subprocess.run([sys.executable, "-B", str(LOOP), "hook"], env=self.env(), capture_output=True, text=True,
                              input=json.dumps({"hook_event_name": "Stop", "session_id": "first"}), timeout=30)
        self.assertEqual((done.returncode, done.stdout), (1, ""))


class SessionStartTest(LoopCase):
    def context(self, source):
        return self.hook("SessionStart", source=source).get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_resume(self):
        self.start()
        text = self.context("resume")
        self.assertIn("is paused", text)
        self.assertIn("`continue`", text)
        self.assertEqual(self.hook("Stop"), {})

    def test_new_id(self):
        self.start()
        self.session = "second"
        self.assertEqual(self.context("resume"), "")
        for source in ("clear", "fork"):
            text = self.context(source)
            self.assertIn("Session first has an unfinished loop", text)
            self.assertIn(f'start "{self.plan}" --take-over', text)
        self.assertTrue(self.running("first"))
        self.session = "first"
        self.assertEqual(self.context("clear"), "")
        self.session = "second"
        self.repo = self.new_repo("elsewhere")
        self.assertEqual(self.context("clear"), "")


class ApprovalTest(LoopCase):
    """What the hook accepts runs without a question, so everything but the exact form has to fail."""

    def setUp(self):
        super().setUp()
        self.head = f'python3 -B "{LOOP}" --data "{self.data}" --session "first"'
        self.check_plan = f'python3 -B "{PLUGIN}/scripts/plan.py" check'

    def allows(self, command, project="", **event):
        call = {"command": command, **event.pop("tool_input", {})}
        event = {"tool_name": "Bash", "cwd": str(self.repo), **event, "tool_input": call}
        with mock.patch.dict(os.environ, CLAUDE_PROJECT_DIR=str(project)):
            return loops.approved(event, str(self.data))

    def test_what_claude_code_gets(self):
        def ask(command, **env):
            return self.hook("PreToolUse", env=env, tool_name="Bash", tool_input={"command": command})

        allow = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}
        self.assertEqual(ask(f"{self.head} status"), allow)
        self.assertEqual(ask(f"{self.head} status; id"), {})
        # Read in this encoding, the letter would swallow the backtick
        self.assertEqual(ask(f'{self.head} stop "\u3042`id>x #\u3042`"', PYTHONIOENCODING="cp932"), {})
        self.assertEqual(ask(f"{self.head} status", TOOLKIT_HOOKS_OFF="loop"), {})
        self.assertEqual(ask(f"{self.head} status", CLAUDE_PLUGIN_DATA=""), {})

    def test_own_commands(self):
        for command in (
            f'{self.head} start "docs/plans/greet.md"',
            f"{self.head} start docs/plans/greet.md --max 10 --take-over",
            f'{self.head} start "{self.plan}"',
            f"{self.head} continue",
            f"{self.head} review approve",
            f"{self.head} review revise",
            f'{self.head} stop "npm test fails; it needs a server & a key (see Notes)"',
            f"{self.head} stop 'costs 5 $'",
            f"{self.head} status",
            f'{self.check_plan} "docs/plans/greet.md"',
            f'{self.check_plan} "{self.plan}"',
        ):
            with self.subTest(command):
                self.assertTrue(self.allows(command))

    def test_everything_else(self):
        loop, plan = self.head, f'{self.check_plan} "docs/plans/greet.md"'
        for command in (
            f"{loop} status; id", f"{loop} status && id", f"{loop} status | sh", f"{loop} status & id",
            f"{loop} status\nid", f"{loop} status\rid", f"{loop} status > x", f"{loop} status < x", f"{loop} status #x",
            f"id; {loop} status", f"cd / && {loop} status", f"X=1 {loop} status", f" {loop} status", f"{loop} status ",
            f"{loop}\tstatus", f'{loop} stop "$(id)"', f'{loop} stop "`id`"', f'{loop} stop "$HOME"',
            f"{loop} stop $HOME",
            f'{loop} stop "a\\"; id; \\""', f'{loop} stop "a""b"', f'{loop} stop "a"; id "b"', f"{loop} stop {{a,b}}",
            f'{loop} stop "!!"', f"{loop} stop *", f"{loop} stop ~", f"{loop} stop =id", f"{loop} stop <(id)",
            f'{loop} stop "a\nb"', f"{loop} stop", f"{loop} stop a b", f"{loop} go", loop, f"{loop} hook",
            f"{loop} start x.md --max 99", f"{loop} start .env", f"{loop} start ../../etc/x.md",
            f"{loop} start /etc/x.md",
            loop.replace("python3", "python"), loop.replace("python3", "./python3") + " status",
            loop.replace("-B", "-c") + " status", loop.replace(" -B", "") + " status",
            loop.replace(str(LOOP), "/tmp/loop.py") + " status",
            loop.replace("scripts/loop.py", "scripts/../scripts/loop.py") + " status",
            loop.replace("scripts/loop.py", "scripts/git_guard.py") + " status",
            loop.replace(str(self.data), "/tmp") + " status", loop.replace('"first"', '"../x"') + " status",
            f'{loop} stop "a\\" ";id;" "\\"', f"{self.check_plan} ../work-other/x.md",
            f"{plan}; id", f"{plan} x", f"{self.check_plan} .env", f'{self.check_plan} "/etc/x.md"',
            f'{self.check_plan} "docs/plans/greet.md" > x.md', self.check_plan, f"{self.check_plan} -x.md",
            "", "id",
        ):
            with self.subTest(command):
                self.assertFalse(self.allows(command))

    def test_a_plan_behind_a_link(self):
        (self.base / "secret.md").write_text("x", encoding="utf-8")
        (self.repo / "link.md").symlink_to(self.base / "secret.md")
        self.assertFalse(self.allows(f"{self.check_plan} link.md"))
        (self.base / "alias").symlink_to(self.repo)
        self.assertTrue(self.allows(f"{self.check_plan} docs/plans/greet.md", cwd=str(self.base / "alias")))

    def test_circumstances(self):
        command = f"{self.head} status"
        self.assertFalse(self.allows(command, tool_name="Monitor"))
        self.assertFalse(self.allows(command, tool_input={"dangerouslyDisableSandbox": True}))
        self.assertFalse(self.allows(command, agent_id="a1"))
        self.assertTrue(self.allows(f"{self.check_plan} docs/plans/greet.md", agent_id="a1"))
        self.assertFalse(self.allows(f'{self.check_plan} "../docs/plans/greet.md"', cwd=str(self.repo / "src")))
        self.assertTrue(
            self.allows(f'{self.check_plan} "../docs/plans/greet.md"', cwd=str(self.repo / "src"), project=self.repo)
        )


class ConfigurationTest(unittest.TestCase):
    def test_hooks(self):
        config = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
        ours = {
            event: (group.get("matcher"), hook.get("if"))
            for event, groups in config.items() for group in groups for hook in group["hooks"]
            if hook["args"][-1] == "hook"
        }
        self.assertEqual(ours, {
            "PreToolUse": ("Bash", "Bash(python3 -B *)"), "Stop": (None, None), "SubagentStop": (None, None),
            "Interrupt": ("user", None), "SessionStart": ("resume|clear|fork", None),
        })


if __name__ == "__main__":
    unittest.main()
