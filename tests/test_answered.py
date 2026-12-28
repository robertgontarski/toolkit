"""Tests of what Claude and the summary get after a dialog: its question without the drawn lines around the labels.

The approvals read the question as it was asked, so their tests run here once more with the cleaning on.
"""

import copy
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

# As modules and not by name, so that their tests do not run a second time from here
import test_approvals
import test_dialog_approvals as samples
import test_history

SCRIPTS = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"
sys.path.insert(0, str(SCRIPTS))
import answered  # noqa: E402

laid_out = samples.laid_out


def asked(text):
    options = [{"label": "Yes", "description": "Go on"}, {"label": "No", "description": ""}]
    return {"question": text, "header": "Commit", "options": options, "multiSelect": False}


def result_of(*texts, **more):
    """Return what the tool gives back when each of these questions was answered with its first option."""
    answers = {text: "Yes" for text in texts}
    return {"questions": [asked(text) for text in texts], "answers": answers, "annotations": {}, **more}


def event_of(response):
    return {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_response": response}


class ReactCase(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ, {"TOOLKIT_HOOKS_OFF": ""})
        patch.start()
        self.addCleanup(patch.stop)

    def cleaned(self, text):
        """Return the question of the changed result, or None when nothing changes."""
        found = answered.react(event_of(result_of(text)))
        return found and found["output"]["questions"][0]["question"]


class LabelTest(ReactCase):
    def test_labels_in_any_language(self):
        for question, parts, expected in (
            (
                "Commit this on `feature`?",
                (("Files", "• app/limit.py"), ("Checks", "• tests: green")),
                "Commit this on `feature`?\n\nFiles:\n• app/limit.py\n\nChecks:\n• tests: green",
            ),
            (
                "Zapisać to na gałęzi `feature`?",
                (("Pliki", "• app/limit.py"), ("Otwarte punkty", "• brak")),
                "Zapisać to na gałęzi `feature`?\n\nPliki:\n• app/limit.py\n\nOtwarte punkty:\n• brak",
            ),
        ):
            with self.subTest(question):
                self.assertEqual(self.cleaned(laid_out(question, *parts)), expected)

    def test_a_label_that_ends_with_a_sign_of_its_own(self):
        for label, expected in (("Why now?", "Why now?"), ("Note:", "Note:"), ("Stop!", "Stop!"), ("v2.0", "v2.0:")):
            with self.subTest(label):
                self.assertEqual(self.cleaned(laid_out("Go?", (label, "x"))), f"Go?\n\n{expected}\nx")

    def test_a_long_label_has_no_filling(self):
        """`── ` and 22 characters are the 25 from which on there was no room for the closing signs."""
        label = "Potem w obu wariantach"
        for line in (f"── {label}", f"── {label} ", f"── {label}, a potem jeszcze"):
            with self.subTest(line):
                expected = line[3:].rstrip() + ":"
                self.assertEqual(self.cleaned(f"Go?\n\n{line}\nx"), f"Go?\n\n{expected}\nx")

    def test_the_longest_label_that_gets_a_filling(self):
        label = "x" * 21
        self.assertEqual(self.cleaned(f"Go?\n\n── {label} ─\nx"), f"Go?\n\n{label}:\nx")
        for line in (f"── {label}", f"── {label} ", f"── {label}    "):  # 24 characters, and spaces do not count
            with self.subTest(line):
                self.assertIsNone(self.cleaned(f"Go?\n\n{line}\nx"))

    def test_lines_of_another_form(self):
        for line in (
            "── Files", "──  Files ────", " ── Files ────", "── Files────", "─── Files ───", "── Files ─── more",
            "── a ─ b ────────", "── ─────────", "-- Files ----", "── Files ──── ",
            "── a label that is long ─ and has a line in it",
        ):
            with self.subTest(line):
                self.assertIsNone(self.cleaned(f"Go?\n\n{line}\nx"))


class UnsafeLineTest(ReactCase):
    LINE = "── Files ─────────────────"

    def test_a_line_that_stays(self):
        for name, text in {
            "in a code block": f"Go?\n\n```\n\n{self.LINE}\n```",
            "in a block of tildes": f"Go?\n\n~~~text\n\n{self.LINE}\n~~~",
            "after a shorter fence": f"Go?\n\n````\n```\n\n{self.LINE}\n````",
            "after the other fence": f"Go?\n\n```\n~~~\n\n{self.LINE}\n```",
            "after a fence with a language": f"Go?\n\n```\n```python\n\n{self.LINE}\n```",
            "in a block of a list": f"Go?\n\n1. ```sh\n\n{self.LINE}\n   ```",
            "in a block that never ends": f"Go?\n\n```\ncode\n\n{self.LINE}",
            "directly after text": f"Go?\n{self.LINE}",
            "on the first line": f"{self.LINE}\nGo?\n",
        }.items():
            with self.subTest(name):
                self.assertIsNone(self.cleaned(text))

    def test_the_other_lines_of_the_question_are_cleaned(self):
        before = f"Go?\n{self.LINE}\n\n```\n\n{self.LINE}\n```\n\n── Checks ────────────────\nx"
        after = f"Go?\n{self.LINE}\n\n```\n\n{self.LINE}\n```\n\nChecks:\nx"
        self.assertEqual(self.cleaned(before), after)


class ResultTest(ReactCase):
    def test_only_the_question_changes(self):
        drawn = "\n\n── Files ─────────────────\n• `a.py`, see **this**"
        question = f"Commit?{drawn}"
        option = {"label": f"Yes{drawn}", "description": drawn}
        response = {
            "questions": [{"question": question, "header": drawn, "options": [option], "multiSelect": True, "x": 1}],
            "answers": {question: f"typed{drawn}"},
            "annotations": {question: {"notes": f"note{drawn}"}},
            "afkTimeoutMs": 60000,
            "other": [drawn],
        }
        clean = "Commit?\n\nFiles:\n• `a.py`, see **this**"
        self.assertEqual(
            answered.react(event_of(response)),
            {
                "output": {
                    "questions": [
                        {"question": clean, "header": drawn, "options": [option], "multiSelect": True, "x": 1}
                    ],
                    "answers": {clean: f"typed{drawn}"},
                    "annotations": {clean: {"notes": f"note{drawn}"}},
                    "afkTimeoutMs": 60000,
                    "other": [drawn],
                }
            },
        )

    def test_several_questions(self):
        first, second = laid_out("First?", ("Files", "a")), laid_out("Second?", ("Checks", "b"))
        response = result_of(first, "Third?", second)
        response["answers"] = {first: "Yes", "Third?": "No", second: "typed"}
        response["annotations"] = {second: {"notes": "later"}, first: {"notes": "now"}}
        output = answered.react(event_of(response))["output"]
        texts = ["First?\n\nFiles:\na", "Third?", "Second?\n\nChecks:\nb"]
        self.assertEqual([question["question"] for question in output["questions"]], texts)
        self.assertEqual(output["answers"], {texts[0]: "Yes", "Third?": "No", texts[2]: "typed"})
        self.assertEqual(output["annotations"], {texts[2]: {"notes": "later"}, texts[0]: {"notes": "now"}})

    def test_without_notes(self):
        response = result_of(laid_out("Go?", ("Files", "a")))
        del response["annotations"]
        output = answered.react(event_of(response))["output"]
        self.assertEqual(sorted(output), ["answers", "questions"])
        self.assertEqual(output["answers"], {"Go?\n\nFiles:\na": "Yes"})

    def test_the_event_stays_as_it_came(self):
        question = laid_out("Go?", ("Files", "a"))
        event = event_of(result_of(question, annotations={question: {"notes": "n"}}))
        before = copy.deepcopy(event)
        self.assertIsNotNone(answered.react(event))
        self.assertEqual(event, before)

    def test_two_questions_that_would_become_the_same(self):
        drawn = laid_out("Go?", ("Files", "a"))
        for other in ("Go?\n\nFiles:\na", "Go?\n\n── Files ─\na"):
            with self.subTest(other):
                self.assertIsNone(answered.react(event_of(result_of(drawn, other))))

    def test_nothing_to_clean(self):
        self.assertIsNone(answered.react(event_of(result_of("Commit this on `feature`?"))))

    def test_another_shape(self):
        good = result_of(laid_out("Go?", ("Files", "a")))
        for name, response in {
            "no result": None,
            "text": "User rejected tool use",
            "a list": [good],
            "no questions": {"answers": good["answers"]},
            "questions are no list": {**good, "questions": {}},
            "no answers": {"questions": good["questions"]},
            "answers are a list": {**good, "answers": []},
            "notes are a list": {**good, "annotations": []},
            "a question is text": {**good, "questions": [*good["questions"], "Go?"]},
            "a question without text": {**good, "questions": [*good["questions"], {"question": None}]},
        }.items():
            with self.subTest(name):
                self.assertIsNone(answered.react(event_of(response)))

    def test_switched_off(self):
        event = event_of(result_of(laid_out("Go?", ("Files", "a"))))
        for off, stays in (("answers", True), ("all", True), ("history,confirm", False)):
            with self.subTest(off), mock.patch.dict(os.environ, {"TOOLKIT_HOOKS_OFF": off}):
                self.assertEqual(answered.react(event) is None, stays)


class HookTest(test_approvals.HookCase):
    only = ("answers",)

    def test_the_answer_holds_the_changed_result(self):
        event = event_of(result_of(laid_out("Go?", ("Files", "a"))))
        output = {"hookEventName": "PostToolUse", "updatedToolOutput": result_of("Go?\n\nFiles:\na")}
        self.assertEqual(self.run_hook(event), {"hookSpecificOutput": output})
        self.assertEqual(self.run_hook(event, TOOLKIT_HOOKS_OFF="answers"), {})

    def test_the_open_dialog_stays_as_it_is(self):
        call = {"questions": [asked(laid_out("Go?", ("Files", "a")))]}
        event = {"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "tool_input": call}
        self.assertEqual(self.run_hook(event), {})


class CleanedApprovalTest(samples.LayoutApprovalTest):
    """Every yes counts for the same commands as without the cleaning."""

    only = (*samples.LayoutApprovalTest.only, "answers")

    def run_hook(self, event, **env):
        if event["hook_event_name"] != "PostToolUse":
            output = super().run_hook(event, **env)
            if event.get("tool_name") == "AskUserQuestion":
                self.assertNotIn("updatedInput", output.get("hookSpecificOutput", {}))
            return output
        questions = event["tool_input"]["questions"]
        response = {"questions": questions, **event["tool_response"]}
        output = super().run_hook({**event, "tool_response": response}, **env)
        changed = output["hookSpecificOutput"]["updatedToolOutput"]["questions"][0]["question"]
        self.assertNotIn("──", changed)
        self.assertEqual([answer["question"] for answer in self.stored()], [questions[0]["question"]])
        return output


class DigestTest(test_history.HistoryCase):
    def answered(self, *asked_here):
        """A dialog in the transcript with the result as the hook changes it."""
        self.ask(asked_here)
        use, result = self.rows[-2]["message"]["content"][0], self.rows[-1]
        event = {**event_of(result["toolUseResult"]), "session_id": "s1", "cwd": str(self.repo)}
        done = subprocess.run(
            [sys.executable, "-B", str(test_history.HOOK)], input=json.dumps({**event, "tool_input": use["input"]}),
            env=self.env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        result["toolUseResult"] = json.loads(done.stdout)["hookSpecificOutput"]["updatedToolOutput"]

    def test_the_decision_is_found(self):
        question = laid_out(
            "Which login stays?",
            ("Password", "kept in the vault"),
            ("Token", "rotated weekly"),
            ("Authorization", "checked on the server"),
        )
        stores = (("Redis", "Fast"), ("Postgres", ""), ("Files", ""))
        self.answered("Login", question, stores, "Redis", "for now")
        self.stop()
        line = (
            "Which login stays? Password: kept in the vault Token: rotated weekly "
            'Authorization: [hidden] on the server -> Redis: Fast, note: "for now" (not chosen: Postgres; Files)'
        )
        self.assertEqual([point.split(" ", 2)[2] for point in self.section("Decisions")], [line])


if __name__ == "__main__":
    unittest.main()
