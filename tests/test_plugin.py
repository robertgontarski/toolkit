"""Checks that the parts of a plugin fit together: names, links between files, and the README."""

import ast
import json
import re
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


def names(plugin):
    """Return what can be called as plugin:name."""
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

    def test_names_of_components(self):
        known = {plugin.name: names(plugin) for plugin in PLUGINS}
        texts = [ROOT / "README.md"] + [path for plugin in PLUGINS for path in plugin.glob("**/*.md")]
        for path in texts:
            text = path.read_text(encoding="utf-8")
            for plugin, name in re.findall(r"\b(toolkit|jira|confluence):([a-z][a-z0-9-]*)", text):
                with self.subTest(relative(path), name=name):
                    self.assertIn(name, known[plugin])

    def test_readme_lists_every_component(self):
        section = README.split("\n## Components\n")[1].split("\n## ")[0]
        for plugin in PLUGINS:
            for name in names(plugin):
                with self.subTest(name):
                    self.assertRegex(section, rf"(?m)^\| `/?{plugin.name}:{name}[ `]")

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
