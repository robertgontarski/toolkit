"""Checks that links from the repository to the website lead somewhere, and that old links to the README still do.

It reads the sources of the site and not the built one, so it needs no Node. Links inside the site are the work of
`scripts/check_site.py`.
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins/toolkit/scripts"))

import common  # noqa: E402

SITE = ROOT / "site/src"
DOCS = SITE / "content/docs"
README = (ROOT / "README.md").read_text(encoding="utf-8")
ADDRESS = re.compile(r"robertgontarski\.github\.io/toolkit([\w./#-]*)")
# The headings of the README before most of it moved to the site. Links from elsewhere still use them.
OLD_ANCHORS = (
    "toolkit",
    "contents",
    "installation",
    "updating-and-removing",
    "from-a-task-to-a-pull-request",
    "components",
    "skills",
    "agents",
    "workflows",
    "hooks",
    "commit-push-and-pull-request",
    "git",
    "other-commands",
    "edits",
    "reviews",
    "loop",
    "history",
    "the-jira-plugin",
    "the-confluence-plugin",
    "configuration",
    "environment-variables",
    "commit-messages-without-an-ai-credit",
    "rules-of-your-own",
    "keep-claude-from-reading-secrets",
    "permission-to-read-the-files-of-skills",
    "troubleshooting",
    "development",
    "versioning-and-releases",
    "license",
)


def slug(heading):
    """Return the anchor of a heading as GitHub and Starlight build it (github-slugger)."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w -]", "", text.lower()).replace(" ", "-")


def anchors(markdown):
    """Return the anchors of all headings. A repeated heading gets a number, a line in a code block is none."""
    found, in_code = set(), False
    for line in markdown.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        heading = None if in_code else re.match(r"#{1,6} +(.+?)[ #]*$", line)
        if heading:
            base = name = slug(heading[1])
            count = 0
            while name in found:
                count += 1
                name = f"{base}-{count}"
            found.add(name)
    return found


def site_pages():
    """Return each page as its address below /toolkit/, without slashes at the ends, with the anchors of its headings."""
    found = {}
    for path in [*DOCS.rglob("*.md"), *DOCS.rglob("*.mdx")]:
        address = re.sub(r"(^|/)index$", "", path.relative_to(DOCS).with_suffix("").as_posix())
        found[address] = anchors(path.read_text(encoding="utf-8").split("---\n", 2)[2])
    del found["404"]  # shown for every address that does not exist, and has none itself
    loader = (SITE / "content.config.ts").read_text(encoding="utf-8")
    for plugin in re.findall(r"'([\w-]+)'", re.search(r"loader: readmes\((.*)\)", loader)[1]):
        text = (ROOT / f"plugins/{plugin}/README.md").read_text(encoding="utf-8")
        found[f"plugins/{plugin}"] = anchors(text.split("\n", 1)[1])  # the first line becomes the title
    book = (SITE / "lib/book.ts").read_text(encoding="utf-8")
    for chapter in re.findall(r"'([\w-]+)'", re.search(r"chapters = \[(.*?)\]", book, re.DOTALL)[1]):
        for path in (ROOT / "docs" / chapter).glob("*.md"):
            if path.name != "README.md":  # the list of a chapter is for GitHub only
                found[f"{chapter}/{path.stem}"] = anchors(path.read_text(encoding="utf-8").split("\n", 1)[1])
    for hub in re.findall(r"'([\w-]+)'", re.search(r"hubs = \[(.*?)\]", book, re.DOTALL)[1]):
        if hub != "hooks":  # its page is hooks/index.mdx, the others get theirs from the list of the chapter
            found[hub] = anchors((ROOT / "docs" / hub / "README.md").read_text(encoding="utf-8").split("\n", 1)[1])
    return found


PAGES = site_pages()


def book_files(root):
    """Return the Markdown files of the book below docs/, without the plans."""
    docs = root / "docs"
    return sorted(path for path in docs.rglob("*.md") if path.relative_to(docs).parts[0] != "plans")


def addresses(text):
    """Return what follows /toolkit in every address of the site in this text."""
    return [found.rstrip(".") for found in ADDRESS.findall(text)]


def dead_addresses(text):
    """Return the addresses that name no page of the site, or a heading that the page does not have."""

    def is_dead(address):
        path, _, anchor = address.partition("#")
        if path and not path.startswith("/"):
            return True
        page = path.strip("/")
        return page not in PAGES or bool(anchor) and anchor not in PAGES[page]

    return [address for address in addresses(text) if is_dead(address)]


def lost_anchors(readme):
    kept = anchors(readme) | set(re.findall(r'<a name="([^"]+)"></a>', readme))
    return [anchor for anchor in OLD_ANCHORS if anchor not in kept]


def hooks_with_a_row(readme):
    section = re.split(r"\n#+ ", readme.split("\n### Hooks\n")[1])[0]
    return sorted(re.findall(r"(?m)^\| \[?`([^`]+)`", section))


class SiteLinksTest(unittest.TestCase):
    maxDiff = None

    def test_every_address_leads_to_a_page(self):
        plugins = [path for path in ROOT.glob("plugins/**/*") if path.is_file() and path.suffix != ".pyc"]
        self.assertGreater(len(plugins), 50)
        for path in [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *book_files(ROOT), *plugins]:
            with self.subTest(str(path.relative_to(ROOT))):
                self.assertEqual(dead_addresses(path.read_text(encoding="utf-8", errors="replace")), [])

    def test_the_readme_leads_to_the_site(self):
        self.assertIn("/", addresses(README))

    def test_old_addresses_of_the_readme(self):
        self.assertEqual(lost_anchors(README), [])

    def test_the_readme_lists_every_hook(self):
        self.assertEqual(hooks_with_a_row(README), sorted(common.HOOKS))


class PluginLinksTest(unittest.TestCase):
    """The addresses that Claude Code shows for each plugin."""

    def setUp(self):
        found = ROOT.glob("plugins/*/.claude-plugin/plugin.json")
        self.manifests = {path.parts[-3]: json.loads(path.read_text(encoding="utf-8")) for path in found}
        self.assertLessEqual({"toolkit", "jira", "confluence"}, set(self.manifests))

    def test_the_homepage_is_a_page_of_the_site(self):
        for plugin, manifest in self.manifests.items():
            with self.subTest(plugin):
                address = "/" if plugin == "toolkit" else f"/plugins/{plugin}/"
                self.assertEqual(manifest["homepage"], f"https://robertgontarski.github.io/toolkit{address}")
                self.assertEqual(dead_addresses(manifest["homepage"]), [])

    def test_the_repository_stays(self):
        # scripts/release.py builds the links of the changelog from it.
        for plugin, manifest in self.manifests.items():
            with self.subTest(plugin):
                self.assertEqual(manifest["repository"], "https://github.com/robertgontarski/toolkit")


class DifferenceTest(unittest.TestCase):
    """The checks above find what is wrong, shown with made-up texts."""

    def assert_dead(self, address, dead=True):
        with self.subTest(address):
            text = f"See [this page](https://robertgontarski.github.io/toolkit{address}) for more."
            self.assertEqual(dead_addresses(text), [address] if dead else [])

    def test_a_right_address(self):
        for address in ("", "/", "/hooks/", "/hooks", "/hooks/#git", "/start/install/#from-a-shell"):
            self.assert_dead(address, dead=False)
        for address in ("/plugins/jira/", "/plugins/confluence/#configuration"):
            self.assert_dead(address, dead=False)
        for address in ("/how-it-works/parts/", "/how-it-works/limits/#what-it-never-does"):
            self.assert_dead(address, dead=False)
        for address in ("/skills/", "/skills/#optional-plugins", "/agents/", "/agents/#reviewing-a-change"):
            self.assert_dead(address, dead=False)

    def test_a_wrong_page(self):
        for address in ("/hook/", "/guides/", "/hooks/index", "/404/", "/plugins/toolkit/", "-site/", "hooks/"):
            self.assert_dead(address)

    def test_a_page_that_the_book_does_not_have(self):
        # The list of a chapter and the contents are no pages of the site.
        for address in ("/how-it-works/", "/how-it-works/README/", "/how-it-works/gone/", "/plans/component-book/"):
            self.assert_dead(address)

    def test_a_wrong_heading(self):
        # The third exists, but on another page. The last one is the title of its page, which has no such anchor.
        for address in ("/hooks/#gti", "/#git", "/reference/settings/#git", "/hooks/#Git", "/plugins/jira/#jira"):
            self.assert_dead(address)
        # The title of the list is that of the page, and the other chapter has this heading.
        for address in ("/skills/#skills", "/agents/#optional-plugins"):
            self.assert_dead(address)

    def test_addresses_in_a_text(self):
        site = "https://robertgontarski.github.io/toolkit"
        text = f'It is at {site}/gone/. Or "{site}/lost/#here", <{site}/hooks/> and `{site}/away`.'
        self.assertEqual(dead_addresses(text), ["/gone/", "/lost/#here", "/away"])

    def test_a_lost_anchor(self):
        text = "\n".join(f"# {anchor}" for anchor in OLD_ANCHORS)
        self.assertEqual(lost_anchors(text), [])
        self.assertEqual(lost_anchors(text.replace("# loop", '| <a name="loop"></a>[Loop](x) | How it goes |')), [])
        self.assertEqual(lost_anchors(text.replace("# loop", "The loop")), ["loop"])
        self.assertEqual(lost_anchors(text.replace("# loop", "```\n# loop\n```")), ["loop"])

    def test_hooks_with_a_row(self):
        def text(cell, *names):
            rows = "\n".join(f"| {cell.format(name)} | What it does |" for name in names)
            return f"\n### Hooks\n\n| Name | What it does |\n| --- | --- |\n{rows}\n\n## Next\n\n| `other` | No hook |\n"

        for cell in ("`{}`", "[`{}`](docs/hooks/a.md)"):
            with self.subTest(cell):
                self.assertEqual(hooks_with_a_row(text(cell, *common.HOOKS)), sorted(common.HOOKS))
                missing = hooks_with_a_row(text(cell, *common.HOOKS[1:]))
                self.assertNotEqual(missing, sorted(common.HOOKS), "a missing row")
                stale = hooks_with_a_row(text(cell, *common.HOOKS, "gone"))
                self.assertNotEqual(stale, sorted(common.HOOKS), "a stale row")

    def test_anchors(self):
        text = "# A `git push`, or two?\n## [Loop](x) & flow\n### Same ###\n### Same\n```bash\n# no heading\n```\n#none\n"
        self.assertEqual(anchors(text), {"a-git-push-or-two", "loop--flow", "same", "same-1"})


if __name__ == "__main__":
    unittest.main()
