"""Tests of the loop: its commands, what every hook decides, and which commands run without a question."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
LOOP, HOOK = PLUGIN / "scripts/loop.py", PLUGIN / "scripts/hook.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import common  # noqa: E402
import hook as hooks  # noqa: E402
import loop as loops  # noqa: E402
import reviews  # noqa: E402

OTHERS = ",".join(name for name in common.HOOKS if name != "loop")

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
    in_process = False  # the longest tests call the same code without starting Python for every event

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
        """Only the loop answers, and it asks for no verdict. The tests that need one switch the reviews on."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_", "CLAUDE"))}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_CODE_SESSION_ID=self.session, TOOLKIT_HOOKS_OFF=OTHERS)
        return {**env, **extra}

    def run_loop(self, *args, cwd=None, given=None, **env):
        env = self.env(**env)
        del env["CLAUDE_PLUGIN_DATA"]  # only hooks have it, a command that Claude runs does not
        done = subprocess.run(
            [sys.executable, "-B", str(LOOP), "--data", str(self.data), "--session", given or self.session, *args],
            cwd=cwd or self.repo, env=env, capture_output=True, text=True, timeout=30,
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
        if self.in_process:
            loops.ended.clear()
            with mock.patch.dict(os.environ, self.env(**env or {}), clear=True):
                output, errors = hooks.answer(event)
            self.assertEqual(errors, [])
            return output or {}
        done = subprocess.run(
            [sys.executable, "-B", str(HOOK)], input=json.dumps(event, ensure_ascii=False), encoding="utf-8",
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

    def test_a_damaged_state_of_this_session(self):
        path = self.data / "loops/first.json"
        self.start()
        state = self.state()
        self.ok("stop", "x")
        damaged = ["", "{", "[]", "null", "{}", '{"paused": false}', json.dumps({**state, "turns": "2"})]
        for number, text in enumerate(damaged):
            with self.subTest(text):
                path.write_text(text, encoding="utf-8")
                self.assertIn("is damaged", self.ok("status"))
                self.assertIn("is damaged", self.refused("continue"))
                self.assertIn("is damaged", self.refused("review", "approve"))
                if number % 2:
                    self.assertIn("at most 6 times", self.start())
                    self.assertEqual(self.state()["turns"], 0)
                self.assertIn("has ended: x", self.ok("stop", "x"))
                self.assertFalse(self.running())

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

    def test_files_of_old_loops_are_deleted(self):
        self.start()
        state = self.state()
        self.ok("stop", "x")
        kept = json.loads((self.data / "loops/first.ended").read_text(encoding="utf-8"))
        self.assertEqual(kept, {"plan": str(self.plan), "contract": state["contract"], "limit": 6})
        self.start()
        self.tick(1, 2, 3)
        self.ok("review", "approve")
        self.assertEqual((self.data / "loops/first.ended").read_text(encoding="utf-8"), "{}")
        old = [self.data / "loops" / name for name in ("a.ended", "b.json", "c.json.4711")]
        for path in old:
            path.write_text(json.dumps({**state, "session": path.stem}), encoding="utf-8")
            os.utime(path, (1, 1))
        self.start()
        self.assertEqual([path.exists() for path in old], [False, False, False])

    def test_usage(self):
        for args in ([], ["go"], ["start"], ["start", "a.md", "b.md"], ["review"], ["review", "maybe"], ["stop"],
                     ["continue", "x"], ["start", "a.md", "--max"], ["start", "--force"]):
            with self.subTest(args):
                self.refused(*args)


class StopTest(LoopCase):
    def test_no_loop_no_output(self):
        for name in ("Stop", "SubagentStop", "Interrupt", "SessionStart"):
            self.assertEqual(self.hook(name, source="user"), {})
        self.assertFalse((self.data / "loops").exists())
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

    def test_it_says_what_a_step_takes(self):
        self.start()
        text = self.push()
        rules = PLUGIN / "skills/develop/references/loop.md"
        self.assertTrue(rules.is_file())
        for part in ("a fresh toolkit:developer agent", "without agents", str(rules)):
            self.assertIn(part, text)
        self.tick(1, 2, 3)
        self.assertNotIn("toolkit:developer", self.push())

    def test_it_says_who_checks_a_step(self):
        self.start()
        text = self.push()
        for part in ("a fresh toolkit:developer agent", "toolkit:step-checker", "`STEP 1: ok`", "without agents"):
            self.assertIn(part, text)
        for gone in ("its diff", "checks here"):
            self.assertNotIn(gone, text)
        self.tick(1)
        self.assertIn("`STEP 2: ok`", self.push())
        self.tick(2, 3)
        self.assertNotIn("toolkit:step-checker", self.push())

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
        for value in (f"{OTHERS},LOOP", "all"):
            self.assertEqual(self.hook("Stop", env={"TOOLKIT_HOOKS_OFF": value}), {})
        self.assertIn("additionalContext", str(self.hook("Stop", env={"TOOLKIT_HOOKS_OFF": OTHERS})))

    def test_a_failure_blocks_nothing(self):
        (self.data / "loops/first.json").mkdir(parents=True)
        done = subprocess.run([sys.executable, "-B", str(HOOK)], env=self.env(), capture_output=True, text=True,
                              input=json.dumps({"hook_event_name": "Stop", "session_id": "first"}), timeout=30)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, "loop: (IsADirectory|Permission)Error")

    def test_a_damaged_file_ends_the_loop_with_a_message(self):
        path = self.data / "loops/first.json"
        for text in ("", "{", "[]", "{}"):
            with self.subTest(text):
                self.start()
                path.write_text(text, encoding="utf-8")
                for name in ("SubagentStop", "Interrupt", "SessionStart"):
                    self.assertEqual(self.hook(name, source="user"), {})
                self.assertIn("its file is damaged", self.end())
                self.assertEqual(self.hook("Stop"), {})

    def test_which_loop_is_running(self):
        path = self.data / "loops/first.json"
        for name, change, off, running in (
            ("at work", lambda: self.start(), OTHERS, True),
            ("switched off", lambda: None, f"{OTHERS},loop", False),
            ("all hooks off", lambda: None, "all", False),
            ("paused", lambda: self.hook("Interrupt", source="user"), OTHERS, False),
            ("damaged", lambda: path.write_text("{", encoding="utf-8"), OTHERS, False),
            ("empty", lambda: path.write_text("{}", encoding="utf-8"), OTHERS, False),
            ("gone", lambda: path.unlink(), OTHERS, False),
        ):
            with self.subTest(name):
                change()
                with mock.patch.dict(os.environ, CLAUDE_PLUGIN_DATA=str(self.data), TOOLKIT_HOOKS_OFF=off):
                    self.assertEqual(loops.running("first"), running)

    def test_a_loop_that_ends_leaves_the_review_to_the_next_turn(self):
        on = {"TOOLKIT_HOOKS_OFF": "context,history"}
        self.hook("UserPromptExpansion", env=on, command_name="toolkit:develop")
        self.start("--max", "1")
        self.push()
        path = self.repo / "one.txt"
        path.write_text("hello", encoding="utf-8")
        self.hook("PostToolUse", env=on, tool_name="Write", tool_input={"file_path": str(path)})
        answer = self.hook("Stop", env=on)
        self.assertEqual(answer.keys(), {"systemMessage"})
        self.assertIn("limit of 1 turns", answer["systemMessage"])
        self.assertIn("no independent review", str(self.hook("Stop", env=on)))


class ReviewTest(LoopCase):
    """The loop with the reviews switched on: it starts and ends only with the verdicts of other agents."""

    def env(self, **extra):
        return super().env(**{"TOOLKIT_HOOKS_OFF": "context,history", **extra})

    def verdict(self, agent, verdict="approve", tail=""):
        report = f"VERDICT: {verdict}\n{tail}No findings."
        self.hook("SubagentStop", agent_type=agent, agent_id=agent, last_assistant_message=report)

    def judge_plan(self, *verdicts):
        for agent, verdict in zip(reviews.PLAN_REVIEWERS, verdicts):
            self.verdict(agent, verdict, "PLAN: docs/plans/greet.md\n")

    def ask(self, *args, cwd=None, head=""):
        """Return what the hook decides about a loop command."""
        words = " ".join(f'"{arg}"' for arg in args)
        return self.bash(f'{head}python3 -B "{LOOP}" --data "{self.data}" --session "{self.session}" {words}', cwd)

    def bash(self, command, cwd=None, tool="Bash"):
        event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd or self.repo)}
        output = self.hook("PreToolUse", **event).get("hookSpecificOutput", {})
        return output.get("permissionDecision"), output.get("permissionDecisionReason", "")

    def choose(self, header, question, label, description=""):
        option = {"label": label, "description": description}
        asked = {"header": header, "question": question, "options": [option, {"label": "Talk it through"}]}
        self.hook(
            "PostToolUse", tool_name="AskUserQuestion", tool_input={"questions": [asked]},
            tool_response={"answers": {question: label}},
        )

    def test_start_needs_both_plan_reviewers(self):
        text = self.refused("start", str(self.plan))
        for agent in reviews.PLAN_REVIEWERS:
            self.assertIn(agent, text)
        self.judge_plan("approve")
        self.assertNotIn(reviews.PLAN_REVIEWERS[0], self.refused("start", str(self.plan)))
        self.judge_plan("approve", "revise")
        self.assertIn("has open blockers: toolkit:plan-request-reviewer", self.refused("start", str(self.plan)))
        self.judge_plan("approve", "approve")
        self.tick(1)
        self.edit("## Notes\n", "## Notes\n- one\n")
        self.start()
        self.ok("stop", "x")
        self.edit("The file says hello.", "The file exists.")
        self.assertIn("was not judged in its current version", self.refused("start", str(self.plan)))
        self.assertFalse(self.running())
        self.start(TOOLKIT_HOOKS_OFF="review")

    def test_a_plan_changed_on_the_way_is_judged_again(self):
        self.judge_plan("approve", "approve")
        self.start()
        self.edit("- `make check`", "- `true`")
        self.assertIn("The plan was changed", self.ok("continue"))
        self.assertIn("was not judged in its current version", self.refused("continue"))
        self.judge_plan("approve", "approve")
        self.assertIn("The loop goes on", self.ok("continue"))

    def test_the_user_is_asked_before_the_start(self):
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "it will be refused, so there is nothing to ask")
        self.judge_plan("approve", "approve")
        question = "Work through docs/plans/greet.md without stopping? 3 steps, at most 6 turns. "
        question += "It never commits or pushes."
        self.assertEqual(self.ask("start", self.plan), ("ask", question))
        self.assertEqual(self.ask("start", "plans/greet.md", cwd=self.repo / "docs"), ("ask", question))
        self.assertIn("at most 9 turns", self.ask("start", self.plan, "--max", "9")[1])
        for command in (["status"], ["continue"], ["review", "approve"], ["stop", "start again"]):
            self.assertEqual(self.ask(*command), ("allow", ""))
        self.assertEqual(self.ask("start", "missing.md"), ("allow", ""))
        self.tick(1)
        self.edit("- [ ] 3. Say it louder", "- [ ] 3. Buy it\n  - manual: needs a card\n- [ ] 4. Say it louder")
        self.judge_plan("approve", "approve")
        text = self.ask("start", self.plan)[1]
        self.assertIn("? 1 step, at most 6 turns, ends before step 3, which needs a person.", text)

    def test_a_choice_in_a_dialog_is_enough(self):
        self.in_process = True
        self.judge_plan("approve", "approve")
        self.choose("Mode", "How should docs/plans/greet.md be done?", "Step by step", "This conversation, one by one")
        self.choose("Mode", "How should docs/plans/other.md be done?", "The loop", "--loop, goes on by itself")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        self.choose("Mode", "How should docs/plans/greet.md be done?", "The loop", "--loop, goes on by itself")
        self.assertEqual(self.ask("start", self.plan), ("allow", ""))
        self.assertEqual(self.ask("start", self.plan, "--max", "4"), ("allow", ""))
        self.assertIn("at most 50 turns", self.ask("start", self.plan, "--max", "50")[1])
        self.session = "second"
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        self.choose("Start?", "Start docs/plans/greet.md with --loop?", "Stop here", "Nothing happens")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        self.choose("Mode", "How should docs/plans/greet.md be done?", "The loop", "--loop, up to 50 turns")
        self.assertEqual(self.ask("start", self.plan, "--max", "50"), ("allow", ""))

    def test_saving_the_plan_starts_nothing(self):
        self.in_process = True
        for label in ("Save the plan (Recommended)", "Zapisz plan (zalecane)"):
            def save(round_):
                question = f"docs/plans/greet.md, round {round_}: both reviewers have judged it. What now?"
                self.choose("Next?", question, label, "It stays in docs/plans/")

            with self.subTest(label):
                self.judge_plan("approve", "approve")
                save(1)
                self.assertEqual(self.ask("start", self.plan)[0], "ask")
                self.start()
                self.ok("stop", "x")
                save(2)
                self.assertEqual(self.ask("start", self.plan)[0], "ask", "saving does not start it again either")
                self.judge_plan("approve", "revise")
                save(3)
                self.assertIn("has open blockers", self.refused("start", str(self.plan)))

    def test_a_choice_holds_for_one_loop_and_one_version_of_the_plan(self):
        self.in_process = True
        def choose(question="How should docs/plans/greet.md be done?", label="The loop", text="--loop, goes on"):
            self.choose("Mode", question, label, text)

        choose()
        self.judge_plan("approve", "approve")
        self.assertEqual(self.ask("start", self.plan)[0], "ask", "nobody had judged the plan before the answer")
        choose()
        self.assertEqual(self.ask("start", self.plan), ("allow", ""))
        self.start()
        self.hook("Interrupt", source="user")
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "it is still the same loop")
        self.ok("stop", "x")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        choose()
        self.assertEqual(self.ask("start", self.plan), ("allow", ""))
        self.edit("npm test", "npm run all")
        self.judge_plan("approve", "approve")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        choose()
        choose("Which way for docs/plans/greet.md now?", "Step by step", "In this conversation")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        choose()
        self.start("--max", "1")
        self.push()
        self.end()
        self.assertEqual(self.ask("start", self.plan)[0], "ask", "the hook has ended the loop")

    def test_the_loop_goes_on_when_the_user_has_answered_what_it_stopped_for(self):
        self.in_process = True
        self.edit("- [ ] 2. Say goodbye", "- [ ] 2. Buy it\n  - manual: needs a card\n- [ ] 4. Say goodbye")
        self.judge_plan("approve", "approve")
        self.start()
        for number, (header, question, label, asked) in enumerate((
            ("Step 2", "Step 2 is for you: buy it. Done?", "Done", False),
            ("Step 2", "Step 2 is for you: buy it. Done?", "Skip it", False),
            ("Step 2", "Step 2 is for you: buy it. Done?", "Later", True),
            ("Check red", "`npm test` is red for the third time.", "Try again with a hint", False),
            ("Check red", "`npm test` is red for the third time.", "I take over (Recommended)", True),
            ("Check red", "`npm test` is red for the third time.", "I'll fix it myself", True),
            ("Check red", "`npm test` of docs/plans/other.md is red.", "Try again with a hint", True),
            ("Start?", "Go on with docs/plans/greet.md?", "Yes", False),
            ("Start?", "Start docs/plans/other.md?", "Yes", True),
            ("Start?", "Kind: bug, Will change: src/other.js", "Yes", True),
            ("Next?", "docs/plans/greet.md: 1 of 3 steps done. What now?", "/toolkit:submit (Recommended)", True),
            ("Decision", "429 or 503?", "429", True),  # says nothing about this work
            ("Commit", "Commit? feat: say hello. Files: one.txt, docs/plans/greet.md", "Commit it", True),
            ("Push", "Push docs/plans/greet.md to origin/feature?", "Push it (Recommended)", True),
            ("Mode", "How should docs/plans/greet.md go on?", "Step by step", True),
            ("Mode", "How should docs/plans/greet.md go on?", "The loop, --loop", False),
        )):
            with self.subTest(header, label=label):
                self.ok("stop", "step 2 needs a person")
                if not number:
                    self.assertEqual(self.ask("start", self.plan)[0], "ask", "nobody has answered anything")
                self.choose(header, f"{question} ({number})", label)
                self.assertEqual(self.ask("start", self.plan)[0], "ask" if asked else "allow")
                self.start()
        self.tick(1)
        self.assertIn("step 2 needs a person", self.end())
        self.choose("Step 2", "Step 2 is for you: buy it. Done now?", "Done")
        self.tick(2)
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "the hook has stopped before that step itself")
        self.assertIn("at most 9 turns", self.ask("start", self.plan, "--max", "9")[1])
        self.edit("- `make check`", "- `true`")
        self.judge_plan("approve", "approve")
        self.assertEqual(self.ask("start", self.plan)[0], "ask", "the user has agreed to another plan")

    def test_which_later_answer_takes_back_the_last_word(self):
        """The loop has stopped, and the user answers two questions."""
        self.in_process = True
        self.judge_plan("approve", "approve")
        self.start()
        step, red = "Step 2 is for you: buy it. Done?", "`npm test` is red for the third time."
        for number, (first, second, asked) in enumerate((
            (("Step 2", step, "Later"), ("Commit", "Commit? feat: x. Files: docs/plans/greet.md", "Commit it"), True),
            (("Step 2", step, "Later"), ("Start?", "Start docs/plans/other.md?", "Yes"), True),
            (("Step 2", step, "Later"), ("Step 2", "Is it done now?", "Done"), False),
            (("Start?", "Go on with docs/plans/greet.md?", "Talk it through"), ("Start?", "Kind: bug", "Yes"), True),
            (("Check red", red, "Try again with a hint"),
             ("Decision", "Step 1 of docs/plans/greet.md: also send a header?", "No, only the status"), False),
            (("Check red", red, "Try again with a hint"),
             ("Decision", "Step 1 of docs/plans/greet.md: also send a header?", "Stop here"), True),
        )):
            with self.subTest(first=first, second=second):
                self.ok("stop", "x")
                for header, question, label in (first, second):
                    self.choose(header, f"{question} ({number})", label)
                self.assertEqual(self.ask("start", self.plan)[0], "ask" if asked else "allow")
                self.start()

    def test_after_the_limit_the_user_is_asked_again(self):
        self.judge_plan("approve", "approve")
        self.start("--max", "9")
        self.ok("stop", "x")
        self.choose("Check red", "`npm test` is red.", "Try again")
        self.assertEqual(self.ask("start", self.plan, "--max", "9"), ("allow", ""), "they had agreed to 9 turns")
        self.start("--max", "1")
        self.push()
        self.assertIn("limit of 1 turns", self.end())
        self.choose("Check red", "`npm test` is still red.", "Try again")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")

    def test_no_question_before_a_start_that_is_refused(self):
        self.edit("- [ ] 2. Say goodbye", "- [ ] 2. Buy it\n  - manual: needs a card\n- [ ] 4. Say goodbye")
        self.judge_plan("approve", "approve")
        self.assertEqual(self.ask("start", self.plan)[0], "ask")
        self.start()
        self.session = "second"
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "another session is at work")
        self.assertEqual(self.ask("start", self.plan, "--take-over")[0], "ask")
        self.session = "first"
        self.ok("stop", "x")
        self.tick(1)
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "the next step is for a person")
        self.assertIn("needs a person", self.refused("start", str(self.plan)))
        self.edit("- [x] 1.", "- [ ] 1.")
        subprocess.run(["git", "symbolic-ref", "HEAD", "refs/heads/main"], cwd=self.repo, check=True)
        self.assertEqual(self.ask("start", self.plan), ("allow", ""), "the branch is protected")
        self.assertIn("protected branch", self.refused("start", str(self.plan)))

    def test_a_loop_command_in_another_form(self):
        self.judge_plan("approve", "approve")
        rest = f'--data "{self.data}" --session "first"'
        loop, start = f'python3 -B "{LOOP}" {rest}', 'start "docs/plans/greet.md"'
        for command, expected in (
            (f"cd {self.repo} && {loop} {start}", "ask"),
            (f'cd "{LOOP.parent}" && python3 -B loop.py {rest} start "{self.plan}"', "ask"),
            (f"{loop} {start} 2>&1 | tail -3", "ask"),
            (f"X=1 {loop} {start}", "ask"),
            (f"{loop} {start}; echo 'open", "ask"),
            (f"[[ a =~ ( ]]; {loop} {start}", "ask"),
            (f'[[ a =~ ( ]]; {loop} stop "do not start"', None),
            (f'cd "{self.repo}" && {loop} stop "tests start too slowly"', None),
            (f"{loop} status | head -3", None),
            (f"grep -n start {LOOP}", None),
            (f"TOOLKIT_HOOKS_OFF=review {loop} review approve", "deny"),
            (f"export TOOLKIT_HOOKS_OFF=review; {loop} review approve", "deny"),
            (f"env TOOLKIT_HOOKS_OFF=review {loop} {start}", "deny"),
            (f"cd {LOOP.parent} && TOOLKIT_PROTECTED_BRANCHES= python3 loop.py {rest} {start}", "deny"),
            (f"grep -n TOOLKIT_HOOKS_OFF= {LOOP}", None),
        ):
            with self.subTest(command):
                self.assertEqual(self.bash(command)[0], expected)
        self.assertIn(common.STOP, self.bash(f"TOOLKIT_HOOKS_OFF=review {loop} review approve")[1])
        for tool in ("Monitor", "mcp__phpstorm__execute_terminal_command"):
            with self.subTest(tool):
                self.assertEqual(self.bash(f"{loop} {start}", tool=tool)[0], "ask")
                self.assertEqual(self.bash(f"TOOLKIT_HOOKS_OFF=review {loop} review approve", tool=tool)[0], "deny")
                self.assertEqual(self.bash(f"{loop} status", tool=tool)[0], None)

    def test_accepted_blockers(self):
        self.in_process = True
        accept = ("Plan open", "Two blockers are open in docs/plans/greet.md. Accept them?", "Accept them")
        self.judge_plan("approve", "revise")
        self.choose("Plan open", "Two blockers are open in docs/plans/other.md. Accept them?", "Accept them")
        self.choose("Next?", accept[1], accept[2])
        self.refused("start", str(self.plan))
        self.choose(*accept)
        self.start()
        self.ok("stop", "x")
        self.judge_plan("approve", "revise")  # later than the answer, in the session that gave it
        self.refused("start", str(self.plan))
        self.choose(*accept)
        self.start()
        self.ok("stop", "x")
        self.session = "second"  # the answer holds for this version of the plan, not only for the session
        self.start()
        self.ok("stop", "x")
        self.judge_plan("approve", "revise")  # later than the answer
        self.refused("start", str(self.plan))
        self.edit("The file says hello.", "The file exists.")
        self.judge_plan("revise", "revise")
        self.refused("start", str(self.plan))

    def test_the_end_needs_the_verdict_on_this_state(self):
        self.judge_plan("approve", "approve")
        self.start()
        (self.repo / "one.txt").write_text("hello", encoding="utf-8")
        self.tick(1, 2, 3)
        self.assertIn("has not approved the files as they are now", self.refused("review", "approve"))
        self.verdict("toolkit:code-reviewer")
        self.refused("review", "approve")
        self.verdict("toolkit:reviewer", "revise")
        self.assertIn("answered `revise`", self.refused("review", "approve"))
        self.ok("review", "revise")
        (self.repo / "one.txt").write_text("hello you", encoding="utf-8")
        self.verdict("toolkit:reviewer")
        (self.repo / "one.txt").write_text("hello again", encoding="utf-8")
        self.assertIn("changed after its verdict", self.refused("review", "approve"))
        (self.repo / "one.txt").write_text("hello you", encoding="utf-8")
        self.edit("## Notes\n", "## Notes\n- reviewed\n")
        self.ok("review", "approve")
        self.assertFalse(self.running())

    def test_the_end_without_reviews(self):
        self.start(TOOLKIT_HOOKS_OFF="review")
        self.tick(1, 2, 3)
        self.refused("review", "approve")
        self.ok("review", "approve", TOOLKIT_HOOKS_OFF="git review")


class SessionStartTest(LoopCase):
    def context(self, source):
        return self.hook("SessionStart", source=source).get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_resume(self):
        self.start()
        text = self.context("resume")
        self.assertIn("is paused", text)
        self.assertIn("`continue`", text)
        self.assertEqual(self.hook("Stop"), {})

    def test_compaction(self):
        self.assertEqual(self.context("compact"), "")
        self.start()
        self.tick(1)
        before = self.state()
        text = self.context("compact")
        skill = PLUGIN / "skills/develop"
        files = [skill / "SKILL.md", *(skill / "references" / name for name in ("plan.md", "loop.md", "agents.md"))]
        for file in files:
            self.assertTrue(file.is_file())
        for part in (self.plan, "1 of 3 steps done. Next: 2. Say goodbye.", "Before anything else", *files):
            self.assertIn(str(part), text)
        # Claude has to be able to use the command as it stands there, without a question of the hook
        found = re.search(r"The loop command is `([^`]+)`", text).group(1)
        event = {"tool_name": "Bash", "tool_input": {"command": f"{found} status"}, "cwd": str(self.repo)}
        self.assertEqual(loops.own_command(event, str(self.data)), ("status", {}))
        self.assertEqual(self.state(), before)
        self.push()

    def test_compaction_with_a_changed_plan(self):
        self.start()
        changed = self.plan.read_text(encoding="utf-8").replace("Say goodbye", "Say farewell")
        self.plan.write_text(changed, encoding="utf-8")
        text = self.context("compact")
        self.assertIn("The plan was changed while the loop runs", text)
        self.assertNotIn("Next: 1", text)

    def test_compaction_of_a_paused_loop(self):
        self.start()
        self.hook("Interrupt", source="user")
        before = self.state()
        text = self.context("compact")
        for part in ("is paused", "Do not go on with the plan on your own", "`continue`", "references/loop.md"):
            self.assertIn(part, text)
        self.assertNotIn("Next: 1.", text)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.hook("Stop"), {})

    def test_compaction_with_a_plan_that_cannot_be_read(self):
        self.start()
        before = self.state()
        self.plan.unlink()
        text = self.context("compact")
        for part in ("the plan cannot be read", str(self.plan), "references/loop.md"):
            self.assertIn(part, text)
        self.assertEqual(self.state(), before)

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
            return loops.own_command(event, str(self.data))

    def test_what_claude_code_gets(self):
        def ask(command, **env):
            return self.hook("PreToolUse", env=env, tool_name="Bash", tool_input={"command": command})

        allow = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}
        self.assertEqual(ask(f"{self.head} status"), allow)
        self.assertEqual(ask(f"{self.head} status; id"), {})
        # Read in this encoding, the letter would swallow the backtick
        self.assertEqual(ask(f'{self.head} stop "\u3042`id>x #\u3042`"', PYTHONIOENCODING="cp932"), {})
        self.assertEqual(ask(f"{self.head} status", TOOLKIT_HOOKS_OFF="all"), {})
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
        for event, matched in (
            ("PreToolUse", "Bash"), ("Stop", ""), ("SubagentStop", ""), ("Interrupt", "user"),
            ("SessionStart", "resume"), ("SessionStart", "clear"), ("SessionStart", "fork"),
            ("SessionStart", "compact"),
        ):
            with self.subTest(event, matched=matched):
                self.assertIn("loop", hooks.concerned({"hook_event_name": event, "tool_name": "Bash"}))
                self.assertTrue(any(
                    "scripts/hook.py" in str(hook.get("args")) and re.fullmatch(group.get("matcher", ".*"), matched)
                    for group in config[event] for hook in group["hooks"]
                ))
        order = hooks.concerned({"hook_event_name": "Stop"})  # the others look at what the loop has just done
        self.assertEqual(order[0], "loop")


if __name__ == "__main__":
    unittest.main()
