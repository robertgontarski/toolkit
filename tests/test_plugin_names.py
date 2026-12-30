"""Checks the names of the plugins, `toolkit` and `toolkit-<folder>`, and that every command, tool and installation
name in the plugins, the book, the site, README.md and CONTRIBUTING.md is one of them.

Claude Code builds the names of commands and tools from the name of the plugin, so a text with another name leads
nowhere.
"""

import importlib
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from support import server_modules  # noqa: E402
from test_plugin import frontmatter, manifest, names  # noqa: E402

PLUGINS = sorted(path.parent.parent for path in ROOT.glob("plugins/*/.claude-plugin/plugin.json"))
TEXT_FILES = (".astro", ".js", ".json", ".md", ".mdx", ".mjs", ".py", ".ts")
# The guard of `toolkit` also knows the tool by the name it had, because the two plugins are updated on their own.
OLD_NAMES = {"plugins/toolkit/scripts/ide_guard.py": {"mcp__plugin_toolkit_models__ask_model"}}
# `toolkit:plan` and `toolkit-jira:issues`, and also a plugin named by its folder alone, which is no prefix of anything.
# Not behind a dot, as in the field types of Jira such as `com.pyxis.greenhopper.jira:gh-sprint`.
COMMAND = re.compile(r"(?<![\w.-])(toolkit(?:-[a-z]+)*|jira|confluence|local-models):([a-z][a-z0-9-]*)")
TOOL = re.compile(r"mcp__plugin_([a-z0-9-]+)_([a-z0-9-]+)__(\w*)")
INSTALLED = re.compile(r"(?<![\w-])([a-z][a-z0-9-]*)@robertgontarski\b")


def command_names():
    """Return each skill, agent and workflow as `<plugin>:<name>`."""
    return {f"{manifest(plugin)['name']}:{name}" for plugin in PLUGINS for name in names(plugin)}


def server_tools():
    """Return (plugin, server) with the tools of every MCP server."""
    found = {}
    for plugin in PLUGINS:
        for server in manifest(plugin).get("mcpServers", {}):
            with server_modules(plugin.name):
                tools = importlib.import_module(f"{server}.tools").TOOLS
                found[manifest(plugin)["name"], server] = {tool.name for tool in tools}
    return found


COMMANDS, TOOLS = command_names(), server_tools()
NAMES = {manifest(plugin)["name"] for plugin in PLUGINS}


def wrong_names(path, text):
    """Return the names in the file at this path from the root that no plugin has."""
    found = [f"{prefix}:{name}" for prefix, name in COMMAND.findall(text) if f"{prefix}:{name}" not in COMMANDS]
    for match in TOOL.finditer(text):
        plugin, server, tool = match.groups()
        known = TOOLS.get((plugin, server))
        # Without a tool behind it, as in `__*`, the start of the name is all there is to check.
        if known is None or tool and tool not in known:
            if match[0] not in OLD_NAMES.get(path, ()):
                found.append(match[0])
    return found + [f"{name}@robertgontarski" for name in INSTALLED.findall(text) if name not in NAMES]


def named_files():
    """Return the files whose names users and Claude follow. The plans in docs/plans/ are no part of the book."""
    found = [ROOT / "README.md", ROOT / "CONTRIBUTING.md"]
    for folder in ("plugins", "docs", "site/src"):
        found += sorted(path for path in (ROOT / folder).rglob("*") if path.suffix in TEXT_FILES)
    return [path for path in found if not path.is_relative_to(ROOT / "docs/plans")]


class PluginNamesTest(unittest.TestCase):
    maxDiff = None

    def test_the_names_of_the_manifests(self):
        for plugin in PLUGINS:
            with self.subTest(plugin.name):
                wanted = "toolkit" if plugin.name == "toolkit" else f"toolkit-{plugin.name}"
                self.assertEqual(manifest(plugin)["name"], wanted)

    def test_every_name_exists_under_the_prefix_of_its_plugin(self):
        files = named_files()
        self.assertGreater(len(files), 100)
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            with self.subTest(name):
                self.assertEqual(wrong_names(name, path.read_text(encoding="utf-8")), [])

    def test_no_skill_of_another_plugin_needs_toolkit(self):
        # The header is left out: its description may say which skill of `toolkit` a request is better for.
        for plugin in PLUGINS:
            if plugin.name == "toolkit":
                continue
            for path in sorted(plugin.glob("skills/**/*.md")):
                text = path.read_text(encoding="utf-8")
                if path.name == "SKILL.md":
                    self.assertIn("description", frontmatter(path))
                    text = text.split("---\n", 2)[2]
                with self.subTest(path.relative_to(ROOT).as_posix()):
                    self.assertEqual([name for prefix, name in COMMAND.findall(text) if prefix == "toolkit"], [])


class WrongNameTest(unittest.TestCase):
    """The search above finds each way to write a name that no plugin has, shown with made-up texts."""

    def test_wrong_names(self):
        for wrong in (
            "toolkit:issues",
            "toolkit:jira",
            "toolkit-jira:pages",
            "jira:issues",
            "mcp__plugin_toolkit_jira__",
            "mcp__plugin_toolkit-confluence_jira__",
            "mcp__plugin_toolkit-jira_jira__delete_issue",
            "mcp__plugin_toolkit_models__ask_model",
            "jira@robertgontarski",
            "toolkit-models@robertgontarski",
        ):
            with self.subTest(wrong):
                self.assertEqual(wrong_names("README.md", f"Use `{wrong}*` here."), [wrong])

    def test_right_names(self):
        text = (
            "`/toolkit:plan`, `toolkit:reviewer`, `/toolkit-jira:issues`, `/toolkit-local-models:delegate`, "
            "`mcp__plugin_toolkit-jira_jira__*`, `mcp__plugin_toolkit-local-models_models__ask_model`, "
            "`toolkit@robertgontarski`, `toolkit-confluence@robertgontarski`, `toolkit: commit none` and "
            "`toolkit:${subject}-reviewer`, and `com.pyxis.greenhopper.jira:gh-sprint` of Jira."
        )
        self.assertEqual(wrong_names("README.md", text), [])

    def test_the_old_name_of_a_tool_only_where_it_is_still_known(self):
        old = "mcp__plugin_toolkit_models__ask_model"
        self.assertEqual(wrong_names("plugins/toolkit/scripts/ide_guard.py", old), [])
        self.assertEqual(wrong_names("plugins/toolkit/scripts/reviews.py", old), [old])
        other = "mcp__plugin_toolkit_models__list_models"
        self.assertEqual(wrong_names("plugins/toolkit/scripts/ide_guard.py", other), [other])


if __name__ == "__main__":
    unittest.main()
