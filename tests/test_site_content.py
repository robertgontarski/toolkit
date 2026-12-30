"""Checks that the pages of the website name what the plugins really have: components, hooks, settings.

It reads the sources of the site and not the built one, so it needs no Node.
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins/toolkit/scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import common  # noqa: E402
from test_plugin import manifest, names  # noqa: E402

PLUGINS = sorted(path.parent.parent for path in ROOT.glob("plugins/*/.claude-plugin/plugin.json"))
SITE = ROOT / "site/src"
PAGES = SITE / "content/docs"
# The plugin in front of each skill, agent and workflow, as in /toolkit:plan and /toolkit-jira:issues
PREFIXES = {name: manifest(plugin)["name"] for plugin in PLUGINS for name in names(plugin)}
CALL = re.compile(r"\btoolkit(?:-[a-z]+)*:[a-z][a-z0-9-]*")
NAME = re.compile(r"\btoolkit(?:-[a-z]+)*:([a-z][a-z0-9-]*)")
SETTING = re.compile(r"\bTOOLKIT_[A-Z_]*[A-Z]\b")


def page(name):
    return (PAGES / name).read_text(encoding="utf-8")


def first_cells(text):
    """Return the code that each row of the Markdown tables in this text begins with, also when it is a link."""
    return re.findall(r"(?m)^\| \[?`([^`]+)`", text)


def section(text, heading):
    return text.split(f"\n## {heading}\n")[1].split("\n## ")[0]


def hint(skill):
    """Return what Claude Code shows behind the name of a skill, or an empty string."""
    header = skill.read_text(encoding="utf-8").split("---\n", 2)[1]
    found = re.search(r"(?m)^argument-hint: (.+)$", header)
    if not found:
        return ""
    return json.loads(found[1]) if found[1].startswith('"') else found[1]


def real_components():
    """Return each component as the page has to name it: skills with their hint, then agents, workflows and servers."""
    skills = [path for plugin in PLUGINS for path in plugin.glob("skills/*/SKILL.md")]
    found = [f"/{PREFIXES[path.parent.name]}:{path.parent.name} {hint(path)}".strip() for path in skills]
    found += [f"{PREFIXES[path.stem]}:{path.stem}" for plugin in PLUGINS for path in plugin.glob("agents/*.md")]
    found += [f"{PREFIXES[path.stem]}:{path.stem}" for plugin in PLUGINS for path in plugin.glob("workflows/*.js")]
    for plugin in PLUGINS:
        manifest = json.loads((plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        found += manifest.get("mcpServers", {})
    return sorted(found)


def listed_components(text):
    return sorted(first_cells(text))


def listed_hooks(text):
    return sorted(first_cells(text))


def real_settings():
    scripts = (path.read_text(encoding="utf-8") for path in ROOT.glob("plugins/toolkit/**/*.py"))
    return sorted({name for text in scripts for name in SETTING.findall(text)})


def listed_settings(text):
    return sorted(first_cells(section(text, "Environment variables")))


def unknown_names(text):
    """Return each `<plugin>:<name>` of a toolkit plugin that no skill, agent or workflow is called by."""
    known = {match for component in real_components() for match in CALL.findall(component)}
    return sorted(set(CALL.findall(text)) - known)


class SiteContentTest(unittest.TestCase):
    maxDiff = None

    def test_components_with_their_hints(self):
        self.assertEqual(listed_components(page("reference/components.mdx")), real_components())

    def test_hooks(self):
        listing = (ROOT / "docs/hooks/README.md").read_text(encoding="utf-8")
        self.assertEqual(listed_hooks(listing), sorted(common.HOOKS))
        # The page of the hooks shows that list as its tiles.
        self.assertIn('\n<Tiles chapter="hooks"', section(page("hooks/index.mdx"), "All hooks"))

    def test_settings(self):
        self.assertEqual(listed_settings(page("reference/settings.mdx")), real_settings())

    def test_number_of_tools(self):
        rows = page("reference/components.mdx").split("\n")
        for plugin, server in (("jira", "jira"), ("confluence", "confluence"), ("local-models", "models")):
            with self.subTest(server):
                tools = (ROOT / f"plugins/{plugin}/server/{server}/tools.py").read_text(encoding="utf-8")
                count = len(re.findall(r"(?m)^    Tool\(", tools))
                row = next(row for row in rows if re.match(rf"\| \[?`{server}`", row))
                self.assertIn(f" {count} tools ", row)

    def test_the_model_of_the_developer(self):
        text = " ".join(page("reference/components.mdx").split())
        self.assertIn("`developer` runs on Sonnet with high effort", text)
        self.assertNotIn("model of your conversation", text)

    def test_every_name_exists(self):
        files = [path for path in SITE.rglob("*") if path.suffix in (".astro", ".md", ".mdx", ".ts")]
        self.assertGreater(len(files), 20)
        for path in files:
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertEqual(unknown_names(path.read_text(encoding="utf-8")), [])


class DifferenceTest(unittest.TestCase):
    """The comparisons above find a missing and a stale entry, shown with texts made up from the real names."""

    def assert_finds_differences(self, listed, real, before=""):
        head = f"{before}\n| Name | What it does |\n| --- | --- |\n"
        for cell, stale in (("`{}`", "`gone`"), ("[`{}`](/toolkit/a/)", "[`gone`](/toolkit/gone/)")):
            with self.subTest(cell):
                rows = [f"| {cell.format(name)} | What it is |" for name in real]
                self.assertEqual(listed(head + "\n".join(rows)), sorted(real))
                self.assertNotEqual(listed(head + "\n".join(rows[1:])), sorted(real), "a missing entry")
                extra = listed(head + "\n".join([*rows, f"| {stale} | Old |"]))
                self.assertNotEqual(extra, sorted(real), "a stale entry")

    def test_components(self):
        self.assert_finds_differences(listed_components, real_components())

    def test_a_wrong_hint(self):
        text = "\n".join(f"| `{name}` | What it is |" for name in real_components())
        for right, wrong in (("/toolkit:adr <the decision>", "/toolkit:adr <decision>"), ("adr <the decision>", "adr")):
            with self.subTest(wrong):
                self.assertIn(right, text)
                self.assertNotEqual(listed_components(text.replace(right, wrong)), real_components())

    def test_hooks(self):
        self.assert_finds_differences(listed_hooks, common.HOOKS)

    def test_settings(self):
        self.assert_finds_differences(listed_settings, real_settings(), "\n## Environment variables\n")

    def test_names(self):
        self.assertEqual(unknown_names("Use `/toolkit:plan`, then `toolkit:reviewer` and `/toolkit-jira:issues`."), [])
        self.assertEqual(unknown_names("Use `/toolkit:plan`, then `/toolkit:ship-it`."), ["toolkit:ship-it"])
        # A real skill behind the prefix of another plugin is no name either.
        self.assertEqual(
            unknown_names("`/toolkit:issues`, `/toolkit-jira:plan`"), ["toolkit-jira:plan", "toolkit:issues"]
        )


if __name__ == "__main__":
    unittest.main()
