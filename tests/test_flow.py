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
FINAL = {
    "checks": ["npm test"], "base": "1a2b3c4", "branch": "feature/limit", "before": ["src/config.js", "notes.txt"],
    "request": "Limit the requests, please.",
}
WITH_FINAL = {**ARGS, "final": FINAL}
STEP_PHASES = ["1. Count requests", "2. Send 429"]
FINAL_PHASE = "Final checks and review"


def work(result="done", summary="Did it.", text="", warnings=()):
    return {"result": result, "summary": summary, "text": text, "warnings": list(warnings)}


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
        first = work(summary="Added a counter.", warnings=["Nothing calls the counter yet."])
        out = self.run_flow(first, GREEN_ONE, work(summary="Sent 429."), GREEN_TWO)
        self.assertEqual(out["result"], {
            "done": [
                {"id": "1", "summary": "Added a counter.", "warnings": ["Nothing calls the counter yet."],
                 "checks": GREEN_ONE["checks"]},
                {"id": "2", "summary": "Sent 429.", "warnings": [], "checks": GREEN_TWO["checks"]},
            ],
            "stopped": None,
        })
        self.assertEqual(out["phases"], STEP_PHASES + STEP_PHASES)  # all announced, then each when it starts
        self.assertEqual(len(out["logs"]), 2)

    def test_phases_are_listed_before_the_first_agent(self):
        answers = [work(), GREEN_ONE, work(), GREEN_TWO]
        final = [ran(("npm test", 0, "pass 9")), "VERDICT: approve"]
        for name, args, more, listed in (
            ("without final", ARGS, [], STEP_PHASES),
            ("final is null", {**ARGS, "final": None}, [], STEP_PHASES),
            ("with final", WITH_FINAL, final, [*STEP_PHASES, FINAL_PHASE]),
        ):
            with self.subTest(name):
                out = self.run_flow(*answers, *more, args=args)
                # Before the first agent, the first step has already been announced again as the current phase.
                self.assertEqual(out["calls"][0]["phases"], [*listed, STEP_PHASES[0]])
                self.assertEqual(out["phases"], listed + listed)
                for call in out["calls"]:
                    self.assertIn(call["options"]["phase"], listed)

    def test_phases_of_a_stopped_run(self):
        out = self.run_flow(work("decision", text="Per IP or per user?"), args=WITH_FINAL)
        self.assert_stopped(out, "1", "decision", "Per IP or per user?")
        self.assertNotIn("final", out["result"])
        self.assertEqual(out["phases"], [*STEP_PHASES, FINAL_PHASE, STEP_PHASES[0]])
        self.assertEqual([call["options"]["phase"] for call in out["calls"]], [STEP_PHASES[0]])

    def test_who_does_what(self):
        out = self.run_flow(work(summary="Added a counter."), GREEN_ONE, work(), GREEN_TWO)
        developer, checker, second, _ = out["calls"]
        self.assertEqual(developer["options"]["agentType"], "toolkit:developer")
        self.assertNotIn("model", developer["options"])
        self.assertEqual(developer["options"].get("effort"), "high")  # without it, the effort of the session applies
        self.assertEqual(checker["options"]["agentType"], "toolkit:check-runner")
        self.assertNotIn("model", checker["options"])  # the definition of the agent names the cheap model
        for text in ("Rules for this kind of work", "created.txt"):
            self.assertNotIn(text, developer["prompt"])
        for call, title in ((developer, "1. Count requests"), (checker, "1. Count requests"), (second, "2. Send 429")):
            self.assertEqual(call["options"]["phase"], title)
            self.assertIn(title, call["options"]["label"])
        for text in ("/repo", "docs/plans/limit.md", "Your step: 1. Count requests"):
            self.assertIn(text, developer["prompt"])
        self.assertNotIn("Added a counter.", developer["prompt"])
        self.assertIn("- 1: Added a counter.", second["prompt"])
        for command in ONE["checks"]:
            self.assertIn(f"<command>{command}</command>", checker["prompt"])

    def test_rules_and_copies(self):
        rules = ["/plugin/bug.md", "C:\\plugin\\interface.md"]
        args = {**ARGS, "copies": "/tmp/copies", "steps": [{**ONE, "rules": rules}, {**TWO, "rules": []}]}
        out = self.run_flow(work(), RED_ONE, work(), GREEN_ONE, work(), GREEN_TWO, args=args)
        self.assertIsNone(out["result"]["stopped"])
        first, checker, repair, _, second, _ = (call["prompt"] for call in out["calls"])
        for prompt in (first, repair):
            for text in ("- /plugin/bug.md\n- C:\\plugin\\interface.md", "as a decision", "uncommitted changes is settled",
                         "/tmp/copies/1/created.txt"):
                self.assertIn(text, prompt)
        self.assertIn("/tmp/copies/2/created.txt", second)
        self.assertNotIn("Rules for this kind of work", second)
        for text in ("bug.md", "/tmp/copies"):
            self.assertNotIn(text, checker)

    def test_repair(self):
        out = self.run_flow(work(summary="First."), RED_ONE, work(summary="Second."), GREEN_ONE, work(), GREEN_TWO)
        self.assertIsNone(out["result"]["stopped"])
        self.assertEqual(out["result"]["done"][0]["summary"], "First. Repair: Second.")
        self.assertEqual(out["result"]["done"][0]["checks"], GREEN_ONE["checks"])
        repair = out["calls"][2]
        self.assertEqual(repair["options"]["agentType"], "toolkit:developer")
        self.assertEqual(repair["options"].get("effort"), "high")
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

    def test_the_warnings_of_a_stopped_step(self):
        red, first = RED_ONE, work(warnings=["No test for A.", "none"], text="n/a")
        for name, answers in (
            ("decision", [{**first, "result": "decision", "text": "A or B?"}]),
            ("blocked", [{**first, "result": "blocked", "text": "No access."}]),
            ("a question in a done answer", [{**first, "text": "NEEDS DECISION: A or B?"}]),
            ("the repair fails", [first, red, {"throw": "gone"}]),
            ("still red", [first, red, work(), red]),
            ("no checks", [first, {"throw": "gone"}]),
        ):
            with self.subTest(name):
                stopped = self.run_flow(*answers)["result"]["stopped"]
                self.assertEqual(stopped["warnings"], ["No test for A."])

    def test_texts_in_another_script(self):
        text = "Лимит на адрес или на пользователя?"
        stopped = self.run_flow(work("decision", text=text, warnings=["没有测试"]))["result"]["stopped"]
        self.assertEqual((stopped["text"], stopped["summary"], stopped["warnings"]), (text, "Did it.", ["没有测试"]))

    def test_what_asks_and_what_does_not(self):
        for text, stops in (
            ("Added it. NEEDS DECISION: may an admin go over the limit?", True), ("1. NEEDS DECISION: A or B?", True),
            ("NEEDS DECISION 1: A or B?", True), ("NEEDS DECISION about the limit: A or B?", True),
            ("NEEDS DECISION\nA or B?", True), ("NEEDS DECISION: none", False), ("**NEEDS DECISION:** no.", False),
            ("NEEDS DECISION blocks are not used here", False),
        ):
            with self.subTest(text):
                args = {**ARGS, "steps": ARGS["steps"][:1]}
                answers = [work(warnings=[text]), *(() if stops else (GREEN_ONE,))]
                stopped = self.run_flow(*answers, args=args)["result"]["stopped"]
                self.assertEqual(bool(stopped), stops)

    def test_a_question_in_a_done_answer_stops_the_run(self):
        block = "NEEDS DECISION: Per IP or per user?\nOptions: A (recommended), B"
        for name, answer, text in (
            ("text", work(text=block), block),
            ("summary", work(summary=f"Added a counter.\n\n{block}"), f"Added a counter.\n\n{block}"),
            ("summary that points at the text", work(summary="NEEDS DECISION, see text", text="A or B?"),
             "NEEDS DECISION, see text\n\nA or B?"),
            ("warning", work(warnings=["No test for B.", block]), f"No test for B.\n{block}"),
            ("one warning per line", work(warnings=block.split("\n")), block),
            ("bold", work(text=f"**{block}"), f"**{block}"),
            ("heading", work(text=f"## `{block}"), f"## `{block}"),
            ("quoted list", work(text=f"> - {block}"), f"> - {block}"),
        ):
            with self.subTest(name):
                out = self.run_flow(work(), GREEN_ONE, answer)
                self.assert_stopped(out, "2", "decision", done=["1"])
                self.assertEqual(out["result"]["stopped"]["text"], text)
        out = self.run_flow(work(), RED_ONE, work(text=block))
        self.assert_stopped(out, "1", "decision", block, "limit is off by one")

    def test_the_words_alone_are_no_question(self):
        text = "The report has no NEEDS DECISION block.\nNothing here NEEDS DECISION."
        seen = "Seen: NEEDS DECISION in a comment"
        out = self.run_flow(work(text=text, warnings=[seen]), GREEN_ONE, work(), GREEN_TWO)
        self.assertIsNone(out["result"]["stopped"])
        self.assertEqual(out["result"]["done"][0]["warnings"], [seen, text])

    def test_warnings_reach_everybody_who_needs_them(self):
        first = work(summary="First.", text="The lint was red before.")
        first["warnings"] = ["No test for IPv6.", "Bug in b.js:3."]
        second = work(summary="Second.", warnings=["No test for IPv6.", "Copying was refused."])
        checks = ran(("npm test", 0, "pass 9"))
        out = self.run_flow(
            first, RED_ONE, second, GREEN_ONE, work(), GREEN_TWO, checks, "VERDICT: approve", args=WITH_FINAL
        )
        both = ["No test for IPv6.", "Bug in b.js:3.", "The lint was red before.", "Copying was refused."]
        self.assertEqual([item["warnings"] for item in out["result"]["done"]], [both, []])
        prompts = [call["prompt"] for call in out["calls"]]
        repair, later, reviewer = prompts[2], prompts[4], prompts[-1]
        self.assertIn("- 1: First.\n" + "\n".join(f"  - warning: {text}" for text in both[:3]), repair)
        self.assertIn("- 1: First. Repair: Second.\n" + "\n".join(f"  - warning: {text}" for text in both), later)
        self.assertIn("claims to check, not facts", reviewer)
        self.assertIn("\n".join(f"- step 1: {text}" for text in both), reviewer)
        for prompt in (prompts[0], prompts[1], prompts[3]):
            self.assertNotIn("IPv6", prompt)
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO, checks, "VERDICT: approve", args=WITH_FINAL)
        self.assertNotIn("claims to check", out["calls"][-1]["prompt"])

    def test_answers_that_do_not_keep_to_the_schema(self):
        for name, changes, warnings in (
            ("null", {"warnings": None}, []),
            ("a text", {"warnings": "No test."}, ["No test."]),
            ("other values", {"warnings": ["", " ", None, {"file": "a.js"}]}, ['{"file":"a.js"}']),
            ("no text", {"text": None, "summary": None}, []),
        ):
            with self.subTest(name):
                out = self.run_flow({**work(), **changes}, GREEN_ONE, work(), GREEN_TWO)
                self.assertNotIn("error", out)
                self.assertEqual(out["result"]["done"][0]["warnings"], warnings)
        out = self.run_flow({"result": "done", "summary": "Did it."}, GREEN_ONE, work(), GREEN_TWO)
        self.assertEqual(out["result"]["done"][0]["warnings"], [])
        self.assertIn("warnings", out["calls"][0]["options"]["schema"]["required"])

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
        self.assertEqual([call["options"]["agentType"] for call in out["calls"][1:3]], ["toolkit:check-runner"] * 2)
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
            (step(rules="/plugin/bug.md"), "step 1: rules has to be a list"),
            (step(rules=["references/bug.md"]), "step 1: rules has to be a list of absolute paths"),
            (step(rules=[1]), "step 1: rules has to be a list"),
            ({**ARGS, "copies": "copies"}, "copies has to be the absolute path"),
            ({**ARGS, "copies": 1}, "copies has to be the absolute path"),
        ):
            with self.subTest(message, args=args):
                out = self.run_flow(args=args)
                self.assertIn(message, out["error"])
                self.assertEqual(out["phases"], [])
                self.assertEqual(out["calls"], [])

    def test_final(self):
        steps = (work(), GREEN_ONE, work(), GREEN_TWO)
        green, red = ran(("npm test", 0, "pass 9")), ran(("npm test", 1, "fail 2"))
        report = "VERDICT: approve\n1. [warning] src/a.js:3 - no upper limit.\nNot checked: nothing"
        for name, answers, state, review in (
            ("approve", [green, report], "approve", report),
            ("revise", [green, "**VERDICT:** revise\n1. [blocker] x"], "revise", "**VERDICT:** revise\n1. [blocker] x"),
            ("words first", [green, "I read it.\n\nVERDICT: Revise"], "revise", "I read it.\n\nVERDICT: Revise"),
            ("the second try of the checks", [ran(), green, report], "approve", report),
            ("no verdict", [green, "All good, I approve."], "failed", "All good, I approve."),
            ("the form itself", [green, "VERDICT: approve | revise"], "failed", "VERDICT: approve | revise"),
            ("no answer", [green, None], "failed", "The review did not run: the agent was stopped"),
            ("an error", [green, {"throw": "stalled"}], "failed", "The review did not run: stalled"),
        ):
            with self.subTest(name):
                out = self.run_flow(*steps, *answers, args=WITH_FINAL)
                self.assertEqual([item["id"] for item in out["result"]["done"]], ["1", "2"])
                self.assertIsNone(out["result"]["stopped"])
                final = out["result"]["final"]
                self.assertEqual((final["state"], final["checks"]), (state, green["checks"]))
                self.assertTrue(final["review"].startswith(review), final["review"])
        out = self.run_flow(*steps, red, args=WITH_FINAL)
        self.assertEqual(out["result"]["final"], {"state": "checks_failed", "checks": red["checks"]})
        out = self.run_flow(*steps, None, args=WITH_FINAL)
        self.assertEqual((out["result"]["final"]["state"], out["result"]["final"]["checks"]), ("failed", []))
        self.assertIn("The final checks did not run", out["result"]["final"]["review"])

    def test_final_only_after_the_last_step(self):
        out = self.run_flow(work(), GREEN_ONE, work("blocked", text="No route."), args=WITH_FINAL)
        self.assert_stopped(out, "2", "blocked", "No route.", done=["1"])
        self.assertNotIn("final", out["result"])

    def test_what_the_reviewer_gets(self):
        checks = ran(("npm test", 0, "pass 9"))
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO, checks, "VERDICT: approve", args=WITH_FINAL)
        checker, reviewer = out["calls"][-2:]
        self.assertEqual(checker["options"]["agentType"], "toolkit:check-runner")
        self.assertIn("<command>npm test</command>", checker["prompt"])
        self.assertEqual(reviewer["options"]["agentType"], "toolkit:reviewer")
        self.assertNotIn("schema", reviewer["options"])  # its last message has to hold the verdict for the hooks
        self.assertEqual(checker["options"]["phase"], reviewer["options"]["phase"])
        for text in (
            "Your share: judge the finished work.", "Repository: /repo", "Plan: docs/plans/limit.md",
            "Branch: feature/limit", "Base commit: 1a2b3c4", "before the work: src/config.js, notes.txt",
            "npm test\nexit code 0\npass 9", "Round: 1", "not ticked yet, which is no finding: 1, 2",
            "Limit the requests, please.",
        ):
            self.assertIn(text, reviewer["prompt"])
        self.assertNotIn("in this language", reviewer["prompt"])
        polish = {**WITH_FINAL, "final": {**FINAL, "language": "Polish"}}
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO, checks, "VERDICT: approve", args=polish)
        self.assertIn("in this language: Polish", out["calls"][-1]["prompt"])
        bare = {**WITH_FINAL, "final": {**FINAL, "before": [], "request": None}}
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO, checks, "VERDICT: approve", args=bare)
        self.assertIn("before the work: none", out["calls"][-1]["prompt"])
        self.assertNotIn("The request behind", out["calls"][-1]["prompt"])

    def test_wrong_final(self):
        for changes, message in (
            ("x", "final has to be an object"),
            ([], "final has to be an object"),
            ({"checks": []}, "final has no commands"),
            ({"checks": "npm test"}, "final has no commands"),
            ({"checks": [" "]}, "final has no commands"),
            ({"base": ""}, "final.base is missing"),
            ({"branch": None}, "final.branch is missing"),
            ({"before": None}, "final.before is missing"),
            ({"before": "src/a.js"}, "final.before is missing"),
            ({"before": [1]}, "final.before is missing"),
            ({"request": ""}, "final.request has to be"),
            ({"language": " "}, "final.language has to be"),
        ):
            with self.subTest(changes):
                final = {**FINAL, **changes} if isinstance(changes, dict) else changes
                out = self.run_flow(args={**ARGS, "final": final})
                self.assertIn(message, out["error"])
                self.assertEqual(out["phases"], [])
                self.assertEqual(out["calls"], [])
        out = self.run_flow(work(), GREEN_ONE, work(), GREEN_TWO, args={**ARGS, "final": None})
        self.assertNotIn("final", out["result"])

    def test_name(self):
        meta = self.run_flow(args=None)["meta"]
        self.assertEqual(meta["name"], SCRIPT.stem)  # Claude Code takes the name from here, not from the file


if __name__ == "__main__":
    unittest.main()
