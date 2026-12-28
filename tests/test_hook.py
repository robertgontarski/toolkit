"""Tests of hook.py, the one entry point of all hooks: how it routes events, merges answers and survives errors."""

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
SCRIPTS = PLUGIN / "scripts"
HOOKS = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
ENTRY = "${CLAUDE_PLUGIN_ROOT}/scripts/hook.py"

BASH = ("git_guard", "command_guard", "approvals", "loop")  # the guards first, the notes of `loop` can wait
# Every kind of event that a module answers, and the modules in their order
ROUTES = {
    ("PreToolUse", "Bash"): BASH,
    ("PreToolUse", "Monitor"): BASH,
    ("PreToolUse", "Edit"): ("edit_guard",),
    ("PreToolUse", "Write"): ("edit_guard",),
    ("PreToolUse", "NotebookEdit"): ("edit_guard",),
    ("PreToolUse", "AskUserQuestion"): ("approvals",),
    ("PreToolUse", "Workflow"): ("reviews",),
    ("PreToolUse", "Skill"): ("reviews",),
    ("PreToolUse", "Agent"): ("reviews",),
    ("PreToolUse", "mcp__phpstorm__execute_terminal_command"): ("ide_guard", "loop"),
    ("PostToolUse", "AskUserQuestion"): ("approvals", "answered"),
    ("PostToolUse", "Edit"): ("reviews", "format_check"),
    ("PostToolUse", "Write"): ("reviews", "format_check"),
    ("PostToolUse", "NotebookEdit"): ("reviews", "format_check"),
    ("PostToolUse", "SubagentHandback"): ("reviews",),
    ("PostToolUse", "mcp__phpstorm__create_new_file"): ("reviews",),
    ("PostToolUseFailure", "Bash"): ("approvals",),
    ("UserPromptExpansion", None): ("reviews",),
    ("UserPromptSubmit", None): ("context_watch",),
    ("SubagentStop", None): ("loop", "reviews"),
    ("Stop", None): ("loop", "reviews", "context_watch", "history"),
    ("SessionStart", None): ("session", "loop", "reviews", "history"),
    ("SessionEnd", None): ("reviews", "history"),
    ("Interrupt", None): ("loop",),
}
MODULES = sorted({name for names in ROUTES.values() for name in names})


sys.path.insert(0, str(SCRIPTS))
import common  # noqa: E402


def load_hook():
    spec = importlib.util.spec_from_file_location("toolkit_hook", SCRIPTS / "hook.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hook = load_hook()


class RoutingTest(unittest.TestCase):
    def test_every_event_reaches_its_modules(self):
        for (event, tool), modules in ROUTES.items():
            with self.subTest(event, tool=tool):
                found = hook.concerned({"hook_event_name": event, "tool_name": tool})
                self.assertEqual(tuple(found), modules)

    def test_an_edit_of_a_document_can_be_the_start_of_the_work(self):
        for path, modules in (
            ("docs/plans/a.md", ["edit_guard", "reviews"]), ("a.py", ["edit_guard"]), (None, ["edit_guard"]),
        ):
            with self.subTest(path):
                event = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": path}}
                self.assertEqual(hook.concerned(event), modules)

    def test_other_events_reach_nobody(self):
        for event in (
            {},
            {"hook_event_name": "Notification"},
            {"hook_event_name": "PreToolUse"},
            {"hook_event_name": "PreToolUse", "tool_name": "Read"},
            {"hook_event_name": "PostToolUse", "tool_name": "Bash"},
        ):
            with self.subTest(event):
                self.assertEqual(hook.concerned(event), [])

    def test_the_table_above_is_complete(self):
        tree = ast.parse((SCRIPTS / "hook.py").read_text(encoding="utf-8"))
        function = next(node for node in tree.body if getattr(node, "name", "") == "concerned")
        constants = [node.value for node in ast.walk(function) if isinstance(node, ast.Constant)]
        texts = {value for value in constants if isinstance(value, str)}
        events = {text for text in texts if text in HOOKS or re.fullmatch(r"(?:[A-Z][a-z]+){2,}|Stop|Interrupt", text)}
        tools = {tool for _, tool in ROUTES if tool}
        self.assertEqual(events - tools, {event for event, _ in ROUTES})
        self.assertEqual({text for text in texts if (SCRIPTS / f"{text}.py").is_file()} | set(MODULES), set(MODULES))

    def test_every_module_exists_and_answers_its_events(self):
        for name in MODULES:
            path = SCRIPTS / f"{name}.py"
            with self.subTest(name):
                self.assertTrue(path.is_file(), f"hook.py names {name}, but there is no such module")
                body = ast.parse(path.read_text(encoding="utf-8")).body
                functions = {node.name for node in body if isinstance(node, ast.FunctionDef)}
                events = {event for (event, _), modules in ROUTES.items() if name in modules}
                self.assertLessEqual({"judge" if event == "PreToolUse" else "react" for event in events}, functions)

    def test_the_configuration_sends_every_event(self):
        def starts_the_hook(group):
            return any(ENTRY in entry.get("args", ()) for entry in group["hooks"])

        for event, tool in ROUTES:
            with self.subTest(event, tool=tool):
                groups = [group for group in HOOKS.get(event, ()) if starts_the_hook(group)]
                if tool:
                    groups = [group for group in groups if re.fullmatch(group["matcher"], tool)]
                self.assertEqual(len(groups), 1, "the hook has to start once for this event")

    def test_the_configuration_sends_nothing_that_nobody_reads(self):
        self.assertEqual(set(HOOKS), {event for event, _ in ROUTES})
        for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
            for group in HOOKS[event]:
                for tool in group["matcher"].split("|") if "(" not in group["matcher"] else ():
                    with self.subTest(event, tool=tool):
                        self.assertIn((event, tool), ROUTES)

    def test_every_tool_of_an_ide_that_a_guard_knows_is_sent(self):
        code = "import ide_guard; print(*ide_guard.FILES); print(*ide_guard.RUNS)"
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=SCRIPTS, capture_output=True, text=True)
        files, runs = (set(line.split()) for line in done.stdout.splitlines())
        source = ast.parse((SCRIPTS / "ide_guard.py").read_text(encoding="utf-8"))
        judge = next(node for node in source.body if getattr(node, "name", "") == "judge_tool")
        compared = [node for node in ast.walk(judge) if isinstance(node, ast.Compare)]
        compared = [node.comparators[0] for node in compared if getattr(node.left, "id", "") == "tool"]
        named = {node.value for node in compared if isinstance(node, ast.Constant)}
        self.assertIn("apply_patch", named)

        def sent(event):
            matcher = next(group["matcher"] for group in HOOKS[event] if group["matcher"].startswith("mcp__"))
            return set(re.fullmatch(r"mcp__\.\*__\((.*)\)", matcher)[1].split("|"))

        self.assertEqual(sent("PreToolUse"), files | runs | named)
        self.assertEqual(sent("PostToolUse"), files | {"apply_patch"})


class MergingTest(unittest.TestCase):
    """Runs a copy of hook.py next to modules that answer what a test wants."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        for name in ("hook.py", "common.py"):
            shutil.copy(SCRIPTS / name, self.folder)
        self.env = {name: value for name, value in os.environ.items() if name != "CLAUDE_PLUGIN_DATA"}

    def run_hook(self, event, *stdin, **modules):
        """`modules` maps each name to the expression that its function returns."""
        for name in hook.concerned(event):
            function = "judge" if event["hook_event_name"] == "PreToolUse" else "react"
            code = f"def {function}(event):\n    return {modules.get(name, None)}\n"
            (self.folder / f"{name}.py").write_text(code, encoding="utf-8")
        text = stdin[0] if stdin else json.dumps(event, ensure_ascii=False).encode()
        done = subprocess.run(
            [sys.executable, "-B", str(self.folder / "hook.py")],
            input=text, capture_output=True, timeout=30, env=self.env,
        )
        return done.returncode, json.loads(done.stdout) if done.stdout else None, done.stderr.decode()

    def decide(self, **modules):
        code, output, errors = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, **modules)
        self.assertEqual((code, errors), (0, ""))
        if output is None:
            return None, None
        given = output["hookSpecificOutput"]
        self.assertEqual(given["hookEventName"], "PreToolUse")
        return given["permissionDecision"], given.get("permissionDecisionReason")

    def test_the_strongest_decision_wins(self):
        for modules, expected in (
            ({}, (None, None)),
            ({"loop": "[]"}, (None, None)),
            ({"loop": '[("allow", "")]'}, ("allow", None)),
            ({"loop": '[("allow", "")]', "git_guard": '[("ask", "A?")]'}, ("ask", "A?")),
            ({"approvals": '[("allow", "")]', "git_guard": '[("deny", "No.")]'}, ("deny", "No.")),
            ({"git_guard": '[("ask", "A?")]', "command_guard": '[("deny", "No.")]'}, ("deny", "No.")),
            ({"git_guard": '[("ask", "A?"), ("ask", "B?")]', "approvals": '[("ask", "C?")]'}, ("ask", "A? B? C?")),
            ({"git_guard": '[("deny", "Same.")]', "command_guard": '[("deny", "Same.")]'}, ("deny", "Same.")),
        ):
            with self.subTest(modules):
                self.assertEqual(self.decide(**modules), expected)

    def test_nobody_takes_notes_about_a_command_that_is_refused(self):
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
        self.assertEqual(self.decide(git_guard='[("deny", "No.")]', loop='[("deny", "Late.")]'), ("deny", "No."))
        self.assertEqual(self.run_hook(event, git_guard='[("deny", "No.")]', loop="1 / 0")[2], "")
        self.assertIn("ZeroDivisionError", self.run_hook(event, git_guard='[("ask", "A?")]', loop="1 / 0")[2])

    def test_the_time_for_all_modules_together(self):
        left = '[("ask", str(__import__("common").time_left(99)))]'
        self.assertTrue(5 < float(self.decide(git_guard=left)[1]) <= 8)
        late = f"__import__('time').sleep(0.2) or {left}"
        source = (self.folder / "common.py").read_text(encoding="utf-8")
        (self.folder / "common.py").write_text(source.replace("TIME_LIMIT = 8", "TIME_LIMIT = 0.1"), encoding="utf-8")
        code, output, errors = self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, git_guard=late)
        self.assertEqual((code, output), (1, None))
        self.assertIn("TimeoutExpired", errors)

    def test_other_events_give_context_and_a_message(self):
        event = {"hook_event_name": "Stop"}
        code, output, errors = self.run_hook(
            event,
            loop='{"context": "First."}',
            reviews='{"context": "Second.", "message": "One"}',
            context_watch='{"message": "Two", "context": ""}',
        )
        self.assertEqual((code, errors), (0, ""))
        self.assertEqual(
            output,
            {
                "hookSpecificOutput": {"hookEventName": "Stop", "additionalContext": "First.\n\nSecond."},
                "systemMessage": "One\nTwo",
            },
        )
        self.assertEqual(self.run_hook(event, reviews='{"context": "", "message": ""}'), (0, None, ""))

    def test_an_error_in_one_module_does_not_silence_the_others(self):
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
        code, output, errors = self.run_hook(event, git_guard="1 / 0", command_guard='[("deny", "No.")]')
        self.assertEqual(code, 0)
        self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("git_guard: ZeroDivisionError", errors)

    def test_a_changed_result_of_a_tool_goes_with_the_context(self):
        event = {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion"}
        changed = {"hookEventName": "PostToolUse", "updatedToolOutput": {"a": 1}}
        for modules, expected in (
            ({"answered": '{"output": {"a": 1}}'}, changed),
            (
                {"approvals": '{"context": "Read."}', "answered": '{"output": {"a": 1}}'},
                {**changed, "additionalContext": "Read."},
            ),
        ):
            with self.subTest(modules):
                self.assertEqual(self.run_hook(event, **modules), (0, {"hookSpecificOutput": expected}, ""))

    def test_a_changed_result_does_not_hide_an_error_of_a_dialog(self):
        """Without the answer that `approvals` could not keep the hook asks again, and the user has to see why."""
        event = {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion"}
        code, output, errors = self.run_hook(event, approvals="1 / 0", answered='{"output": {"a": 1}}')
        self.assertEqual(code, 0)
        self.assertEqual(output["hookSpecificOutput"]["updatedToolOutput"], {"a": 1})
        self.assertEqual(output["systemMessage"], "toolkit hook: approvals: ZeroDivisionError: division by zero")
        self.assertIn("approvals: ZeroDivisionError", errors)
        code, output, errors = self.run_hook(event, approvals="1 / 0")
        self.assertEqual((code, output), (1, None))
        self.assertIn("approvals: ZeroDivisionError", errors)

    def test_other_events_show_errors_only_to_claude_code(self):
        for event in ({"hook_event_name": "PostToolUse", "tool_name": "Edit"}, {"hook_event_name": "Stop"}):
            with self.subTest(event):
                code, output, errors = self.run_hook(event, reviews="1 / 0", format_check='{"message": "M"}',
                                                     context_watch='{"message": "M"}')
                self.assertEqual((code, output), (0, {"systemMessage": "M"}))
                self.assertIn("reviews: ZeroDivisionError", errors)

    def test_an_error_takes_back_an_allow(self):
        """The user's yes to a commit is no answer to what a guard could not check."""
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
        code, output, errors = self.run_hook(event, git_guard="1 / 0", approvals='[("allow", "")]')
        self.assertEqual((code, output), (1, None))
        self.assertIn("git_guard: ZeroDivisionError", errors)
        output = self.run_hook(event, git_guard="1 / 0", command_guard='[("ask", "A?")]', approvals='[("allow", "")]')[1]
        self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_an_error_alone_blocks_nothing_and_is_reported(self):
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
        code, output, errors = self.run_hook(event, git_guard="1 / 0", loop="unknown")
        self.assertEqual((code, output), (1, None))  # only 2 would block the command
        self.assertIn("git_guard: ZeroDivisionError", errors)
        self.assertIn("loop: NameError", errors)

    def test_a_module_that_cannot_be_imported(self):
        event = {"hook_event_name": "SessionEnd"}
        self.assertEqual(self.run_hook(event), (0, None, ""))
        (self.folder / "history.py").write_text("import a_module_that_does_not_exist\n", encoding="utf-8")
        done = subprocess.run(
            [sys.executable, "-B", str(self.folder / "hook.py")],
            input=json.dumps(event), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("history: ModuleNotFoundError", done.stderr)

    def test_input_that_is_no_event(self):
        event = {"hook_event_name": "SessionEnd"}
        for text in (b"", b"not json", b"[]", b"\xff\xfe"):
            with self.subTest(text):
                code, output, errors = self.run_hook(event, text)
                self.assertEqual((code, output), (1, None))
                self.assertIn("toolkit hook:", errors)

    def test_text_in_any_language(self):
        event = {"hook_event_name": "UserPromptSubmit", "prompt": "Zażółć gęślą jaźń"}
        for encoding in ("utf-8", "ascii"):  # events are always UTF-8, whatever the locale says
            with self.subTest(encoding):
                self.env["PYTHONIOENCODING"] = encoding
                code, output, errors = self.run_hook(event, context_watch='{"message": event["prompt"]}')
                self.assertEqual((code, output, errors), (0, {"systemMessage": "Zażółć gęślą jaźń"}, ""))

    def test_compiled_modules_are_kept_in_the_data_directory(self):
        data = self.folder / "data"
        old = data / "pycache/an/earlier/version/loop.cpython-39.pyc"
        old.parent.mkdir(parents=True)
        old.touch()
        os.utime(old, (1, 1))
        self.env["CLAUDE_PLUGIN_DATA"] = str(data)
        self.run_hook({"hook_event_name": "PreToolUse", "tool_name": "Skill"})
        self.assertEqual({path.name.split(".")[0] for path in data.rglob("reviews.*.pyc")}, {"reviews"})
        self.assertFalse((self.folder / "__pycache__").exists())
        self.assertTrue(old.exists())
        self.run_hook({"hook_event_name": "SessionStart"})
        self.assertFalse(old.exists())
        self.assertTrue(list(data.rglob("common.*.pyc")))


class CommonTest(unittest.TestCase):
    """What the modules share."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_what_is_saved(self):
        path = self.folder / "new/a.json"
        for content, text in (({"a": ["ż", 1]}, '{"a": ["ż", 1]}'), ("# ż\n", "# ż\n"), ("half \ud83e", "half ?")):
            with self.subTest(content):
                common.save(str(path), content)
                self.assertEqual(path.read_text(encoding="utf-8"), text)
                self.assertEqual(common.read(str(self.folder), "new", "a.json"), text)
                self.assertEqual([file.name for file in path.parent.iterdir()], ["a.json"])
                if os.name != "nt":
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_bytes(b"\xff")
        self.assertEqual(common.read(str(path)), "\ufffd")
        self.assertEqual(common.read(str(self.folder / "missing")), "")
        self.assertEqual(common.load(str(path), {}), {})

    def test_what_is_removed_after_some_days(self):
        day = 86_400
        for name, age, stays in (
            ("a.json", 31, False), ("a.json.4711", 31, False), ("deep/b.json", 31, False), ("c.json", 29, True),
            ("a.json.4712", 0, True), ("plans.json", 31, True), ("a.md", 31, True), ("a.json.bak", 31, True),
        ):
            with self.subTest(name):
                path = self.folder / name
                path.parent.mkdir(exist_ok=True)
                path.touch()
                os.utime(path, (time.time() - age * day,) * 2)
                common.remove_old(str(self.folder), ".json", 30, keep=("plans.json",))
                self.assertEqual(path.exists(), stays)
        common.remove_old(str(self.folder / "missing"), ".json", 30)

    def test_which_session(self):
        for event, session in (
            ({"session_id": "a-1_B"}, "a-1_B"), ({"session_id": "../x"}, None), ({"session_id": 5}, None), ({}, None),
        ):
            with self.subTest(event):
                self.assertEqual(common.session_of(event), session)

    def test_what_lies_in_a_folder(self):
        for path, folder, inside in (("/a/b", "/a", True), ("/a", "/a", True), ("/ab", "/a", False), ("/a", "/", True)):
            with self.subTest(path, folder=folder):
                self.assertEqual(common.within(path, folder), inside)


if __name__ == "__main__":
    unittest.main()
