"""Checks that the parts of a plugin fit together: names, links between files, and the README."""

import ast
import json
import re
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGINS = sorted(path.parent.parent for path in ROOT.glob("plugins/*/.claude-plugin/plugin.json"))
README = (ROOT / "README.md").read_text(encoding="utf-8")
SKILL_LIMIT = 9_000  # bytes, a skill stays in the conversation once it is loaded
DESCRIPTION_LIMIT = 700  # characters, every session pays for all descriptions


def relative(path):
    return str(path.relative_to(ROOT))


def frontmatter(path):
    """Return the header as a dict. One line per key is all our files use."""
    _, header, _ = path.read_text(encoding="utf-8").split("---\n", 2)
    return dict(line.split(": ", 1) for line in header.splitlines())


def manifest(plugin):
    return json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))


def names(plugin):
    """Return what can be called as /<plugin>:name."""
    found = {path.parent.name for path in plugin.glob("skills/*/SKILL.md")}
    found |= {path.stem for path in plugin.glob("agents/*.md")}
    return found | {path.stem for path in plugin.glob("workflows/*.js")}


def files(*patterns):
    return [(plugin, path) for plugin in PLUGINS for pattern in patterns for path in sorted(plugin.glob(pattern))]


class PluginTest(unittest.TestCase):
    def test_skills_and_agents(self):
        for _, path in files("skills/*/SKILL.md", "agents/*.md"):
            with self.subTest(relative(path)):
                header = frontmatter(path)
                is_skill = path.name == "SKILL.md"
                self.assertEqual(header["name"], path.parent.name if is_skill else path.stem)
                self.assertLessEqual(len(header["description"]), DESCRIPTION_LIMIT)
                self.assertLessEqual(path.stat().st_size, SKILL_LIMIT)
                # allowed-tools made Claude Code ask before it even loaded the skill.
                known = {"argument-hint"} if is_skill else {"tools", "disallowedTools", "model", "effort"}
                self.assertLessEqual(header.keys(), known | {"name", "description"})

    def test_the_developer_runs_on_sonnet(self):
        header = frontmatter(ROOT / "plugins/toolkit/agents/developer.md")
        for key, value in (("model", "sonnet"), ("effort", "high")):
            with self.subTest(key):
                self.assertEqual(header.get(key), value, f"{key} of the agent toolkit:developer")

    def test_references(self):
        for _, path in files("skills/*/SKILL.md"):
            with self.subTest(relative(path)):
                folder = path.parent
                text = path.read_text(encoding="utf-8")
                linked = set(re.findall(r"references/([\w.-]+\.md)", text))
                existing = {file.name for file in folder.glob("references/*.md")}
                self.assertEqual(linked, existing, "SKILL.md has to name every reference, and only those")

    def test_paths_inside_the_plugin(self):
        for plugin, path in files("**/*.md", "hooks/hooks.json"):
            with self.subTest(relative(path)):
                text = path.read_text(encoding="utf-8")
                for name in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]*\w)", text):
                    self.assertTrue((plugin / name).exists(), name)

    def test_every_plugin_has_an_icon_file(self):
        for plugin in PLUGINS:
            with self.subTest(plugin.name):
                image = (plugin / "icon.png").read_bytes()
                self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
                width, height = struct.unpack(">II", image[16:24])  # the start of IHDR, always the first chunk
                self.assertEqual((width, height), (512, 512))

    def test_no_manifest_names_an_icon(self):
        # Only Anthropic's plugin directory reads the field, and these plugins are not submitted there. For a plugin of
        # another marketplace the Claude app strips it and warns about an unknown field.
        for plugin in PLUGINS:
            with self.subTest(plugin.name):
                self.assertNotIn("icon", manifest(plugin))

    def test_every_plugin_has_a_display_name_of_its_own(self):
        shown = [manifest(plugin).get("displayName") for plugin in PLUGINS]
        for plugin, name in zip(PLUGINS, shown):
            with self.subTest(plugin.name):
                self.assertTrue(name)
        self.assertEqual(len(set(shown)), len(shown), shown)

    def test_plugins_are_installed_separately(self):
        entries = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"]
        # Not one entry for each directory: a new plugin gets its entry from its first release, and a removed one keeps
        # its entry until the next.
        self.assertTrue(entries)
        version = manifest(ROOT / "plugins/toolkit")["version"]
        # Until the release an entry may still have the former name of its plugin, which is that of the directory.
        directories = {manifest(plugin)["name"]: plugin.name for plugin in PLUGINS}
        for entry in entries:
            with self.subTest(entry["name"]):
                self.assertEqual(entry["source"], {
                    "source": "git-subdir",
                    "url": "https://github.com/robertgontarski/toolkit.git",
                    "path": f"plugins/{directories.get(entry['name'], entry['name'].removeprefix('toolkit-'))}",
                    "ref": f"v{version}",
                })

    def test_no_name_is_used_by_two_plugins(self):
        for kind, found in (("component", names), ("server", lambda plugin: manifest(plugin).get("mcpServers", {}))):
            every = [name for plugin in PLUGINS for name in found(plugin)]
            with self.subTest(kind):
                self.assertEqual(sorted(every), sorted(set(every)))

    def test_only_toolkit_has_hooks(self):
        # The gates stay in one place, where test_gates.py guards them and TOOLKIT_HOOKS_OFF switches them off.
        for plugin in PLUGINS:
            with self.subTest(plugin.name):
                has_hooks = (plugin / "hooks").exists() or "hooks" in manifest(plugin)
                self.assertEqual(has_hooks, plugin.name == "toolkit")

    def test_readme_lists_every_component(self):
        section = README.split("\n## Components\n")[1].split("\n## ")[0]
        for plugin in PLUGINS:
            for name in names(plugin):
                with self.subTest(name):
                    self.assertRegex(section, rf"(?m)^\| \[?`/?{manifest(plugin)['name']}:{name}[ `]")

    def test_scripts_run_on_python_3_9(self):
        for _, path in files("**/*.py"):
            with self.subTest(relative(path)):
                ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_hooks_have_a_short_timeout(self):
        for _, path in files("hooks/hooks.json"):
            with self.subTest(relative(path)):
                for groups in json.loads(path.read_text(encoding="utf-8"))["hooks"].values():
                    for hook in (hook for group in groups for hook in group["hooks"]):
                        self.assertLessEqual(hook["timeout"], 10)


if __name__ == "__main__":
    unittest.main()
