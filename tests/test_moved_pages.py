"""Checks the pages of the site that got a new name: the old address leads to the new one, and nothing links to it.

A plugin that is installed keeps the addresses it came with, so a page is renamed only with an entry in `redirects`.
It reads the sources and not the built site, so it needs no Node. `site/tests/moved.spec.ts` opens the old addresses.
"""

import posixpath
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The old name of each renamed page of docs/skills and the new one
MOVED = {"jira": "issues", "confluence": "pages"}
OLD_PAGES = {f"docs/skills/{old}.md" for old in MOVED}
# The old address of a page, or the old folder of its skill, however it is written
OLD_ADDRESS = re.compile(rf"\bskills/(?:{'|'.join(MOVED)})(?![\w-])")
LINK = re.compile(r"\]\(\s*([^)\s#]+)")
TEXT_FILES = (".astro", ".js", ".json", ".md", ".mdx", ".mjs", ".py", ".ts")


def redirects(config):
    """Return the entries of `redirects` in this configuration of Astro."""
    found = re.search(r"(?ms)^  redirects: \{(.*?)^  \},", config)
    return dict(re.findall(r"'([^']+)': '([^']+)'", found[1])) if found else {}


def old_links(path, text):
    """Return what in this file, named by its path from the root, leads to a page that has a new name."""
    found = OLD_ADDRESS.findall(text)
    for target in LINK.findall(text):
        if posixpath.normpath(posixpath.join(posixpath.dirname(path), target)) in OLD_PAGES:
            found.append(target)
    return found


def linking_files():
    """Return the files whose links have to name the new pages. The plans in docs/plans/ are no part of the book."""
    found = [ROOT / "README.md", ROOT / "CONTRIBUTING.md"]
    for folder in ("plugins", "docs", "site/src"):
        found += sorted(path for path in (ROOT / folder).rglob("*") if path.suffix in TEXT_FILES)
    return [path for path in found if not path.is_relative_to(ROOT / "docs/plans")]


class MovedPagesTest(unittest.TestCase):
    maxDiff = None

    def test_the_old_addresses_lead_to_the_new_pages(self):
        found = redirects((ROOT / "site/astro.config.mjs").read_text(encoding="utf-8"))
        for old, new in MOVED.items():
            with self.subTest(old):
                # With the base of the site, because Astro adds it to the old address only.
                self.assertEqual(found.get(f"/skills/{old}/"), f"/toolkit/skills/{new}/")

    def test_the_new_pages_are_there_and_the_old_ones_are_gone(self):
        for old, new in MOVED.items():
            with self.subTest(old):
                self.assertTrue((ROOT / f"docs/skills/{new}.md").is_file())
                self.assertFalse((ROOT / f"docs/skills/{old}.md").exists())

    def test_nothing_links_to_an_old_address(self):
        files = linking_files()
        self.assertGreater(len(files), 100)
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            with self.subTest(name):
                self.assertEqual(old_links(name, path.read_text(encoding="utf-8")), [])


class OldLinkTest(unittest.TestCase):
    """The search above finds each way to write an old address, and leaves the pages of the servers alone."""

    def test_old_addresses(self):
        for path, text in (
            ("docs/skills/README.md", "[`/toolkit:issues`](jira.md)"),
            ("docs/skills/pages.md", "[issues](./jira.md#limits)"),
            ("docs/servers/jira.md", "[the skill](../skills/jira.md)"),
            ("README.md", "[the skill](docs/skills/confluence.md)"),
            ("site/src/content/docs/reference/components.mdx", "[the skill](/toolkit/skills/confluence/)"),
            ("plugins/jira/README.md", "https://robertgontarski.github.io/toolkit/skills/jira/"),
        ):
            with self.subTest(text):
                self.assertTrue(old_links(path, text))

    def test_other_pages(self):
        for path, text in (
            ("docs/servers/confluence.md", "[jira MCP server](jira.md)"),
            ("docs/skills/issues.md", "[the server](../servers/jira.md) and [pages](pages.md)"),
            ("docs/skills/issues.md", "[source](../../plugins/jira/skills/issues/SKILL.md)"),
            ("site/src/content/docs/reference/components.mdx", "[`jira`](/toolkit/servers/jira/)"),
        ):
            with self.subTest(text):
                self.assertEqual(old_links(path, text), [])

    def test_a_configuration_without_redirects(self):
        self.assertEqual(redirects("export default defineConfig({\n  base: '/toolkit',\n});\n"), {})


if __name__ == "__main__":
    unittest.main()
