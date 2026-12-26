"""Starts the MCP servers as processes. The other tests import their modules and would not see a broken start."""

import json
import unittest

from support import PLUGINS, talk

TEXT = "zażółć gęślą jaźń"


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


if __name__ == "__main__":
    unittest.main()
