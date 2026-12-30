"""Tests of the guard for the output file of a local model: the rules of the hook `edit` hold for it, and the call
counts as a change for the hook `review`. No model is asked and no file is written by these calls."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_edit_guard import PLUGIN, SECRET, HookCase
from test_reviews import ReviewCase

sys.path.insert(0, str(PLUGIN / "scripts"))
import ide_guard  # noqa: E402

ASK = "mcp__plugin_toolkit-local-models_models__ask_model"
# The name of the tool until the plugin got a name of its own. `toolkit` can be updated before `toolkit-local-models`.
OLD_ASK = "mcp__plugin_toolkit_models__ask_model"


class OutputCase(HookCase):
    only = ("ide", "edit")

    def ask_model(self, given, tool=ASK, **options):
        return self.decide(tool, {"instruction": "Rewrite it.", **given}, **options)

    def check(self, table, root=None, **options):
        """`table` maps a path below `root` to the decision, with the words of its reason behind it."""
        for name, (expected, *words) in table.items():
            with self.subTest(name):
                decision, text = self.ask_model({"output": str((root or self.repo) / name)}, **options)
                self.assertEqual(decision, expected, text)
                for word in words:
                    self.assertIn(word, text)

    def test_no_model_writes_on_a_protected_branch(self):
        self.check({"new.md": ("deny", "protected branch `main`")}, root=self.main, cwd=self.main)
        self.check({"new.md": ("deny", "protected branch `main`")}, root=self.main, cwd=self.repo)
        self.check({"new.md": (None,)})

    def test_private_files_and_the_files_of_git_are_refused(self):
        self.check(
            {
                ".env": ("deny", "`.env`", "real settings"),
                ".git/notes.txt": ("deny", "git commands"),
            }
        )

    def test_a_lock_file_leads_to_a_question(self):
        self.check({"composer.lock": ("ask", "lock file")})

    def test_nothing_but_the_output_is_judged(self):
        """The server judges what is read, and the text that a model writes does not exist yet."""
        given = {
            "input": f'password = "{SECRET}"',
            "files": [str(self.main / ".env"), str(self.main / ".git/config")],
            "diff": "HEAD",
        }
        self.assertEqual(self.ask_model(given, cwd=self.main), (None, ""))
        self.assertEqual(self.ask_model({**given, "output": str(self.repo / "new.md")}), (None, ""))

    def test_the_output_is_judged_under_the_old_name_and_the_new_one(self):
        for tool in (ASK, OLD_ASK):
            with self.subTest(tool):
                decision, text = self.ask_model({"output": str(self.repo / ".env")}, tool=tool)
                self.assertEqual(decision, "deny", text)
                self.assertIn("real settings", text)
                self.assertEqual(self.ask_model({"output": str(self.repo / "new.md")}, tool=tool), (None, ""))

    def test_switched_off(self):
        given = {"output": str(self.repo / ".env")}
        self.assertEqual(self.ask_model(given, TOOLKIT_HOOKS_OFF="ide"), (None, ""))

    def test_a_tool_of_this_name_of_another_server_is_not_judged(self):
        """Its `output` can mean anything, such as a format."""
        for tool in (
            "mcp__other__ask_model",
            "mcp__models__ask_model",
            "mcp__plugin_toolkit_other__ask_model",
            "mcp__plugin_toolkit-local-models_other__ask_model",
            "mcp__plugin_toolkit-jira_models__ask_model",
        ):
            for output in ("json", ".env"):
                with self.subTest(tool, output=output):
                    self.assertEqual(self.ask_model({"output": output}, tool=tool, cwd=self.main), (None, ""))

    def test_the_ide_running_a_tool_of_this_name_still_asks(self):
        for command in (
            "ask_model --instruction x",
            f"ask_model --output {self.repo / 'new.md'}",
            f"{ASK} --output {self.repo / '.env'}",
        ):
            with self.subTest(command):
                decision, text = self.decide("mcp__phpstorm__execute_tool", {"command": command})
                self.assertEqual(decision, "ask", text)
                self.assertIn("`ask_model`, which this guard does not know", text)

    def test_the_name_is_that_of_the_server(self):
        manifest = PLUGIN.parent / "local-models/.claude-plugin/plugin.json"
        manifest = json.loads(manifest.read_text(encoding="utf-8"))
        (server,) = manifest["mcpServers"]
        self.assertEqual(ide_guard.MODELS_ASK, (f"mcp__plugin_{manifest['name']}_{server}__ask_model", OLD_ASK))


class OutputReviewTest(ReviewCase):
    in_process = True

    def call_of_a_model(self, given, tool=ASK):
        """In a run of develop a call of a local model ends, and two files have changed meanwhile."""
        self.develop()
        self.write("out.md", "from the model\n")
        self.write("app.txt", "two\n")
        self.hook("PostToolUse", tool_name=tool, tool_input={"instruction": "Rewrite it.", **given})

    def test_the_output_counts_as_a_changed_file(self):
        self.call_of_a_model(
            {
                "output": str(self.repo / "out.md"),
                "files": [str(self.repo / "app.txt")],
                "input": "app.txt",
            }
        )
        self.assertEqual(self.state()["run"]["touched"], ["out.md"])
        self.assertIn("no independent review", self.stop()[0])

    def test_the_output_counts_under_the_old_name_too(self):
        self.call_of_a_model({"output": str(self.repo / "out.md")}, tool=OLD_ASK)
        self.assertEqual(self.state()["run"]["touched"], ["out.md"])
        self.assertIn("no independent review", self.stop()[0])

    def test_no_other_field_does(self):
        path = str(self.repo / "app.txt")
        self.call_of_a_model({"files": [path], "input": path, "diff": "HEAD", "config": path})
        self.assertEqual(self.state()["run"]["touched"], [])
        self.assertEqual(self.stop(), ("", ""))

    def test_the_output_of_another_server_does_not(self):
        """Its `output` can be a format, and approved work would no longer count as approved."""
        self.develop()
        for tool in (
            "mcp__other__ask_model",
            "mcp__models__ask_model",
            "mcp__plugin_toolkit-local-models_other__ask_model",
        ):
            for output in ("json", str(self.repo / "app.txt")):
                with self.subTest(tool, output=output):
                    self.hook("PostToolUse", tool_name=tool, tool_input={"output": output})
                    self.assertEqual(self.state()["run"]["touched"], [])
                    self.assertFalse(self.state()["run"].get("edited"))


if __name__ == "__main__":
    unittest.main()
