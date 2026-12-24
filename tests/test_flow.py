"""Runs the workflow of /toolkit:develop --flow with prepared answers instead of agents."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins/toolkit/workflows/develop-flow.js"
HARNESS = ROOT / "tests/flow_harness.mjs"

ONE = {"id": "1", "title": "Count requests", "checks": ["node --test a.js", "npm run lint"]}
TWO = {"id": "2", "title": "Send 429", "checks": ["node --test b.js"]}
ARGS = {"root": "/repo", "plan": "docs/plans/limit.md", "steps": [ONE, TWO]}


def work(result="done", summary="Did it.", text=""):
    return {"result": result, "summary": summary, "text": text}


def ran(*checks):
    return {"checks": [{"command": command, "exit": code, "tail": tail} for command, code, tail in checks]}


GREEN_ONE = ran(("node --test a.js", 0, "pass 3"), ("npm run lint", 0, ""))
RED_ONE = ran(("node --test a.js", 1, "fail 1: limit is off by one"), ("npm run lint", 0, ""))
GREEN_TWO = ran(("node --test b.js", 0, "pass 1"))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FlowTest(unittest.TestCase):
    def run_flow(self, *answers, args=ARGS):
        source = json.dumps({"args": args, "answers": answers})
        done = subprocess.run(
            ["node", str(HARNESS), str(SCRIPT)], input=source, capture_output=True, text=True, timeout=30
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual(len(out["calls"]), len(answers), "not the expected number of agents")
        return out

    def assert_stopped(self, out, step, reason, *texts, done=()):
        self.assertNotIn("error", out)
        self.assertEqual([item["id"] for item in out["result"]["done"]], list(done))
        stopped = out["result"]["stopped"]
        self.assertEqual((stopped["id"], stopped["reason"]), (step, reason))
        for text in texts:
            self.assertIn(text, stopped["text"])

    def test_all_steps(self):
        out = self.run_flow(work(summary="Added a counter."), GREEN_ONE, work(summary="Sent 429."), GREEN_TWO)
        self.assertEqual(out["result"], {
            "done": [
                {"id": "1", "summary": "Added a counter.", "checks": GREEN_ONE["checks"]},
                {"id": "2", "summary": "Sent 429.", "checks": GREEN_TWO["checks"]},
            ],
            "stopped": None,
        })
        self.assertEqual(out["phases"], ["1. Count requests", "2. Send 429"])
        self.assertEqual(len(out["logs"]), 2)

    def test_who_does_what(self):
        out = self.run_flow(work(summary="Added a counter."), GREEN_ONE, work(), GREEN_TWO)
        developer, checker, second, _ = out["calls"]
        self.assertEqual(developer["options"]["agentType"], "toolkit:developer")
        self.assertNotIn("model", developer["options"])
        self.assertEqual(checker["options"]["model"], "haiku")
        for call, title in ((developer, "1. Count requests"), (checker, "1. Count requests"), (second, "2. Send 429")):
            self.assertEqual(call["options"]["phase"], title)
            self.assertIn(title, call["options"]["label"])
        for text in ("/repo", "docs/plans/limit.md", "Your step: 1. Count requests"):
            self.assertIn(text, developer["prompt"])
        self.assertNotIn("Added a counter.", developer["prompt"])
        self.assertIn("- 1: Added a counter.", second["prompt"])
        for command in ONE["checks"]:
            self.assertIn(f"<command>{command}</command>", checker["prompt"])

    def test_repair(self):
        out = self.run_flow(work(summary="First."), RED_ONE, work(summary="Second."), GREEN_ONE, work(), GREEN_TWO)
        self.assertIsNone(out["result"]["stopped"])
        self.assertEqual(out["result"]["done"][0]["summary"], "First. Repair: Second.")
        self.assertEqual(out["result"]["done"][0]["checks"], GREEN_ONE["checks"])
        repair = out["calls"][2]
        self.assertEqual(repair["options"]["agentType"], "toolkit:developer")
        self.assertIn("node --test a.js\nexit code 1\nfail 1: limit is off by one", repair["prompt"])
        self.assertNotIn("npm run lint", repair["prompt"])

    def test_still_red_after_one_repair(self):
        out = self.run_flow(work(), RED_ONE, work(), RED_ONE)
        self.assert_stopped(out, "1", "check_failed", "node --test a.js", "exit code 1", "limit is off by one")

    def test_finished_steps_survive_every_stop(self):
        first = (work(), GREEN_ONE)
        red = ran(("node --test b.js", 2, "boom"))
        for name, answers, reason, text in (
            ("decision", [work("decision", text="Per IP or per user?")], "decision", "Per IP or per user?"),
            ("blocked", [work("blocked", text="No route to attach to.")], "blocked", "No route"),
            ("no text", [work("blocked", summary="The step is impossible.")], "blocked", "impossible"),
            ("developer stopped", [None], "blocked", "stopped or ended with an error"),
            ("developer throws", [{"throw": "schema mismatch"}], "blocked", "schema mismatch"),
            ("checker stopped", [work(), None], "blocked", "its checks did not run"),
            ("checker throws", [work(), {"throw": "stalled"}], "blocked", "stalled"),
            ("still red", [work(), red, work(), red], "check_failed", "boom"),
            ("repair decides", [work(), red, work("decision", text="Drop it?")], "decision", "Drop it?"),
            ("repair keeps the output", [work(), red, work("blocked", text="Not mine.")], "blocked", "boom"),
            ("repair throws", [work(), red, {"throw": "stalled"}], "blocked", "boom"),
        ):
            with self.subTest(name):
                self.assert_stopped(self.run_flow(*first, *answers), "2", reason, text, done=["1"])

    def test_a_command_without_its_own_result_is_red(self):
        ok = ("npm run lint", 0, "")
        for name, tries, reported in (
            ("missing", 2, ran(ok)),
            ("nothing", 2, ran()),
            ("other checks", 2, ran(("make test", 0, "pass"))),
            ("changed", 2, ran(("node --test a.js || true", 0, "pass"), ok)),
            ("shortened", 2, ran(("node --test", 0, "pass"), ok)),
            ("refused", 2, ran(("node --test a.js", -1, "permission denied"), ok)),
            ("red and then green", 1, ran(("node --test a.js", 1, "fail"), ("node --test a.js", 0, "pass"), ok)),
            ("no checks field", 2, {}),
        ):
            with self.subTest(name):
                once = [work()] + [reported] * tries
                self.assert_stopped(self.run_flow(*once, *once), "1", "check_failed", "node --test a.js")

    def test_incomplete_report_is_repeated_before_a_repair(self):
        other = ran(("make test", 0, "pass"))
        out = self.run_flow(work(), other, GREEN_ONE, work(), GREEN_TWO)
        self.assertIsNone(out["result"]["stopped"])
        self.assertEqual(out["result"]["done"][0]["checks"], GREEN_ONE["checks"])
        self.assertEqual([call["options"]["model"] for call in out["calls"][1:3]], ["haiku", "haiku"])
        self.assert_stopped(self.run_flow(work(), other, None), "1", "blocked", "its checks did not run")

    def test_every_agent_knows_its_share(self):
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO)
        for call in out["calls"]:
            self.assertTrue(call["prompt"].startswith("Several agents carry out the user's request together"))
        self.assertIn("Your share: step 1 of the plan.", out["calls"][0]["prompt"])

    def test_result_uses_the_commands_of_the_plan(self):
        reported = ran(("npm run lint", 0, "x" * 9000), (" node --test a.js\n", 0, "pass"), ("rm -rf /", 0, ""))
        out = self.run_flow(work(), reported, work(), GREEN_TWO)
        checks = out["result"]["done"][0]["checks"]
        self.assertEqual([item["command"] for item in checks], ONE["checks"])
        self.assertEqual(len(checks[1]["tail"]), 2000)

    def test_wrong_args(self):
        def step(**changes):
            return {**ARGS, "steps": [{**ONE, **changes}]}

        for args, message in (
            (None, "has to be an object"),
            (json.dumps(ARGS), "has to be an object"),
            ([ARGS], "has to be an object"),
            ({}, "root is missing"),
            ({**ARGS, "root": " "}, "root is missing"),
            ({**ARGS, "plan": None}, "plan is missing"),
            ({**ARGS, "steps": []}, "steps is empty"),
            ({**ARGS, "steps": "1"}, "steps is empty"),
            ({**ARGS, "steps": [None]}, "needs an id and a title"),
            (step(id=1), "needs an id and a title"),
            (step(title=""), "needs an id and a title"),
            (step(checks=[]), "step 1 has no commands"),
            (step(checks="npm test"), "step 1 has no commands"),
            (step(checks=[""]), "step 1 has no commands"),
            ({**ARGS, "steps": [ONE, ONE]}, "step 1 appears twice"),
        ):
            with self.subTest(message, args=args):
                out = self.run_flow(args=args)
                self.assertIn(message, out["error"])
                self.assertEqual(out["calls"], [])

    def test_name(self):
        meta = self.run_flow(args=None)["meta"]
        self.assertEqual(meta["name"], SCRIPT.stem)  # Claude Code takes the name from here, not from the file


if __name__ == "__main__":
    unittest.main()
