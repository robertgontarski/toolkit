"""Starts the MCP servers as processes. The other tests import their modules and would not see a broken start."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from support import PLUGINS, FakeServer, talk

TEXT = "zażółć gęślą jaźń"
LIST_MODELS = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_models", "arguments": {}}}


def models_said(options, arguments=None, env=None):
    """Call list_models on a started server of local-models and return (is it an error, its text)."""
    message = {**LIST_MODELS, "params": {"name": "list_models", "arguments": arguments or {}}}
    answers, done = talk("local-models", message, options=options, env=env)
    if done.returncode or done.stderr:
        raise AssertionError(done.stderr.decode())
    result = answers[0]["result"]
    return result["isError"], result["content"][0]["text"]


class ServersTest(unittest.TestCase):
    def test_a_server_starts_and_answers(self):
        for plugin in ("jira", "confluence"):
            with self.subTest(plugin):
                hello = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": TEXT, "version": "1"}}
                answers, done = talk(
                    plugin,
                    {"jsonrpc": "2.0", "id": TEXT, "method": "initialize", "params": hello},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
                )
                self.assertEqual((done.returncode, done.stderr.decode()), (0, ""))
                self.assertEqual([answer["id"] for answer in answers], [TEXT, 2, 3])
                start, tools, call = (answer["result"] for answer in answers)
                manifest = json.loads((PLUGINS / plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
                self.assertEqual(start["serverInfo"], {"name": plugin, "version": manifest["version"]})
                self.assertEqual(start["protocolVersion"], "2025-11-25")
                self.assertIn("whoami", {tool["name"] for tool in tools["tools"]})
                self.assertTrue(call["isError"])
                self.assertIn("is not configured", call["content"][0]["text"])
                self.assertIn(f"/plugin configure toolkit-{plugin}@robertgontarski, or", call["content"][0]["text"])

    def test_the_options_of_the_manifest_reach_the_server(self):
        ann = {"name": "ann", "username": "ann", "displayName": "Ann Smith"}
        whoami = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}}
        for plugin, path in (("jira", "/rest/api/2/myself"), ("confluence", "/rest/api/user/current")):
            with self.subTest(plugin):
                fake = FakeServer()
                self.addCleanup(fake.close)
                fake.on("GET", path, ann)
                answers, done = talk(plugin, whoami, options={"base_url": fake.url, "pat": "option-token"})
                self.assertEqual((done.returncode, done.stderr.decode()), (0, ""))
                result = answers[0]["result"]
                self.assertFalse(result["isError"], result["content"][0]["text"])
                self.assertIn("Ann Smith (ann)", result["content"][0]["text"])
                self.assertEqual(fake.log[0][4]["Authorization"], "Bearer option-token")

    def test_the_instructions_name_skills_that_the_plugin_has(self):
        # Claude would look for a skill that is not there and write without its rules.
        hello = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}
        first_write = {"jira": "issues", "confluence": "pages", "local-models": None}
        for plugin, skill in first_write.items():
            with self.subTest(plugin):
                answers, done = talk(plugin, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello})
                self.assertEqual((done.returncode, done.stderr.decode()), (0, ""))
                instructions = answers[0]["result"]["instructions"]
                for name in re.findall(r"\bthe ([a-z][a-z0-9-]*) skill\b", instructions):
                    self.assertTrue((PLUGINS / plugin / "skills" / name / "SKILL.md").is_file(), name)
                if skill:
                    self.assertIn(f"Load the {skill} skill of this plugin before the first write.", instructions)

    def test_local_models_starts_without_a_configuration(self):
        hello = {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": TEXT, "version": "1"}}
        answers, done = talk(
            "local-models",
            {"jsonrpc": "2.0", "id": TEXT, "method": "initialize", "params": hello},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {**LIST_MODELS, "id": 3},
        )
        self.assertEqual((done.returncode, done.stderr.decode()), (0, ""))
        self.assertEqual([answer["id"] for answer in answers], [TEXT, 2, 3])
        start, tools, call = (answer["result"] for answer in answers)
        manifest = json.loads((PLUGINS / "local-models/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(start["serverInfo"], {"name": "models", "version": manifest["version"]})
        self.assertEqual({tool["name"] for tool in tools["tools"]}, {"list_models", "ask_model"})
        self.assertTrue(call["isError"])
        self.assertIn("No model is configured", call["content"][0]["text"])
        self.assertIn("do not do the work yourself unasked", call["content"][0]["text"])

    def test_the_options_of_local_models_make_a_model(self):
        fake = FakeServer()
        self.addCleanup(fake.close)
        fake.on("GET", "/v1/models", {"data": [{"id": "tiny"}]})
        failed, said = models_said({"model_url": f"{fake.url}/v1", "model_name": "tiny", "model_key": "made-up-key"})
        self.assertFalse(failed, said)
        self.assertIn("- default, tiny on 127.0.0.1 (used when none is named). Answers and has the model.", said)
        self.assertNotIn("made-up-key", said)
        self.assertEqual([entry[4].get("Authorization") for entry in fake.log], ["Bearer made-up-key"])

    def test_the_options_for_http_and_context_of_local_models_arrive(self):
        # A name that no network resolves, so nothing leaves this machine
        remote = {"model_url": "http://model.invalid/v1", "model_name": "tiny"}
        failed, said = models_said({**remote, "model_http": "false"})
        self.assertTrue(failed)
        self.assertIn("model_http", said)
        failed, said = models_said({**remote, "model_http": "true"})
        self.assertFalse(failed, said)
        self.assertIn("tiny on model.invalid, not encrypted", said)
        failed, said = models_said({**remote, "model_http": "true", "model_context": "many"})
        self.assertTrue(failed)
        self.assertIn("model_context must be a whole number", said)

    def test_local_models_finds_a_file_of_config_from_the_project(self):
        with tempfile.TemporaryDirectory() as project:
            Path(project, "tasks").mkdir()
            Path(project, "tasks/team-check.md").write_text("Check it.\n", encoding="utf-8")
            Path(project, "team.json").write_text('{"tasks": "tasks"}', encoding="utf-8")
            options = {"model_url": "http://127.0.0.1:1/v1", "model_name": "tiny"}
            failed, said = models_said(options, {"config": "team.json"}, {"CLAUDE_PROJECT_DIR": project})
        self.assertFalse(failed, said)
        self.assertIn("- team-check (--config)", said)

    def test_only_the_sensitive_option_of_local_models_stays_out_of_the_arguments(self):
        # Other users of the machine can read the arguments of a process
        manifest = json.loads((PLUGINS / "local-models/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
        server = manifest["mcpServers"]["models"]
        options = manifest["userConfig"]
        self.assertEqual({name for name, option in options.items() if option.get("sensitive")}, {"model_key"})
        self.assertNotIn("model_key", " ".join(server["args"]))
        self.assertEqual(server["env"], {"MODELS_OPTION_API_KEY": "${user_config.model_key}"})
        self.assertFalse([name for name, option in options.items() if option.get("required")])


if __name__ == "__main__":
    unittest.main()
