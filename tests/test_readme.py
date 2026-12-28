"""Checks that a release can tie every link of README.md to its tag, and that GitHub shows a copy tied to one.

`.github/README.md` is that copy. It is the README of the newest release, so its text may differ from README.md.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import release  # noqa: E402

README = (ROOT / "README.md").read_text(encoding="utf-8")
COPY = ROOT / ".github/README.md"
NOTICE = "<!-- The README of the newest release. The release writes this file from README.md: edit that one. -->"
REPOSITORY = "https://github.com/robertgontarski/toolkit"
RAW = "https://raw.githubusercontent.com/robertgontarski/toolkit"
CODE = re.compile(r"^[ \t]*```.*?^[ \t]*```[ \t]*$|`[^`]+`", re.M | re.S)
# The end of a link or a picture, so that one inside another is found too.
LINK = re.compile(r"(!\[[^\[\]]*)?\]\(([^)]*)\)")
# Links that the release does not change: a definition of a reference, and HTML.
OTHER_LINKS = (
    re.compile(r"^ {0,3}\[[^\]]+\]:[ \t]*(\S+)", re.M),
    re.compile(r"""\b(?:href|src|srcset)[ \t]*=[ \t]*["']?([^"'\s>]+)""", re.I),
)


def prose(text):
    """Return the text without its code, where a link is none."""
    return CODE.sub("", text)


def links(text):
    """Return each link and picture of the form [text](target) in order, as (whether a picture, target)."""
    return [(bool(picture), target) for picture, target in LINK.findall(prose(text))]


def other_links(text):
    return [target for pattern in OTHER_LINKS for target in pattern.findall(prose(text))]


def relative(target):
    return not target.startswith(("https://", "#"))


def unfit_links(text):
    """Return the relative links that the release cannot change, or that lead to no file of the repository."""

    def fits(target):
        path = target.partition("#")[0]
        if not re.fullmatch(r"""[^\s<>"'()]+""", target) or path.startswith("/") or ".." in path.split("/"):
            return False
        return (ROOT / path).is_file()

    unfit = [target for _, target in links(text) if relative(target) and not fits(target)]
    return unfit + [target for target in other_links(text) if relative(target)]


def relative_links(text):
    return [target for target in [each for _, each in links(text)] + other_links(text) if relative(target)]


def version_tags(text):
    """Return what the links to files of the repository name in the place of the tag."""
    found = rf"(?:{re.escape(REPOSITORY)}/blob|{re.escape(RAW)})/([^/)\s\"']+)"
    return sorted(set(re.findall(found, prose(text))))


class ReadmeTest(unittest.TestCase):
    maxDiff = None

    def test_every_relative_link_is_one_that_the_release_can_change(self):
        self.assertEqual(unfit_links(README), [])

    def test_the_release_ties_every_relative_link_to_its_tag(self):
        released = release.released_readme(README, REPOSITORY, "9.8.7")

        def tagged(picture, target):
            if not relative(target):
                return target
            return f"{RAW}/v9.8.7/{target}" if picture else f"{REPOSITORY}/blob/v9.8.7/{target}"

        # The banner, the changelog, the licence and the guide at least.
        self.assertGreaterEqual(len(relative_links(README)), 4)
        self.assertEqual(links(released), [(picture, tagged(picture, target)) for picture, target in links(README)])
        # Nothing but these addresses changed, also not in the code.
        restored = released.replace(f"{RAW}/v9.8.7/", "").replace(f"{REPOSITORY}/blob/v9.8.7/", "")
        self.assertEqual(restored, f"{NOTICE}\n\n{README}")

    def test_a_picture_of_the_readme_needs_an_entry_like_its_text(self):
        pictures = [target for picture, target in links(README) if picture and relative(target)]
        self.assertTrue(pictures)
        for target in pictures:
            with self.subTest(target):
                self.assertIn(target, release.NEEDS_ENTRY)

    def test_the_copy_begins_with_its_notice(self):
        self.assertTrue(COPY.read_text(encoding="utf-8").startswith(f"{NOTICE}\n\n# toolkit\n"))

    def test_the_copy_has_no_link_that_follows_main(self):
        copy = COPY.read_text(encoding="utf-8")
        self.assertEqual(relative_links(copy), [])
        tags = version_tags(copy)
        self.assertEqual(len(tags), 1, tags)
        self.assertRegex(tags[0], r"\Av\d+\.\d+\.\d+\Z")


class DifferenceTest(unittest.TestCase):
    """The checks above find what is wrong, shown with made-up texts."""

    def test_links_that_fit(self):
        text = (
            "![A: b](assets/banner.png) [c](CONTRIBUTING.md#releasing) [d](https://example.com/) [e](#f)\n"
            "[![g](https://example.com/h.svg)](LICENSE) [two\nlines](CHANGELOG.md) <a name=\"i\"></a>\n"
            "`[j](gone.md)`\n```\n[k](gone.md) <img src=\"gone.png\">\n```\n[l]: https://example.com/\n"
        )
        self.assertEqual(unfit_links(text), [])
        self.assertEqual(len(relative_links(text)), 4)

    def test_links_that_do_not_fit(self):
        for text, target in (
            ("[a](gone.md)", "gone.md"),
            ("![a](assets/gone.png)", "assets/gone.png"),
            ("[a](docs)", "docs"),
            ('[a](LICENSE "Title")', 'LICENSE "Title"'),
            ("[a](<LICENSE>)", "<LICENSE>"),
            ("[a](/LICENSE)", "/LICENSE"),
            ("[a](tests/../LICENSE)", "tests/../LICENSE"),
            ("[a](http://example.com/)", "http://example.com/"),
            ("[a]: LICENSE", "LICENSE"),
            ('<a href="LICENSE">a</a>', "LICENSE"),
            ("<img src='assets/banner.png'>", "assets/banner.png"),
        ):
            with self.subTest(text):
                self.assertEqual(unfit_links(text), [target])

    def test_the_tags_of_a_copy(self):
        one = f"[a]({REPOSITORY}/blob/v1.0.0/b) ![c]({RAW}/v1.0.0/d) [e]({REPOSITORY}/releases/latest)"
        self.assertEqual(version_tags(one), ["v1.0.0"])
        self.assertEqual(version_tags(f"{one} [f]({REPOSITORY}/blob/main/g)"), ["main", "v1.0.0"])
        self.assertEqual(version_tags(f"{one} ![f]({RAW}/v0.9.0/g)"), ["v0.9.0", "v1.0.0"])


if __name__ == "__main__":
    unittest.main()
