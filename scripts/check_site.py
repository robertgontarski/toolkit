#!/usr/bin/env python3
"""Find dead links in the built website.

    check_site.py DIST [--base /toolkit]    check every page below this directory

Checks every href, src and srcset of every .html file: the target has to be a page or a file of the site, and an anchor
has to exist on its page. Prints one line for each problem, with the page and the target, and exits with 1. Links to
other servers are not checked, and an absolute address of the site itself counts as one.

Needs Python 3.9 and only the standard library.
"""

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

# An address in a srcset may hold commas, as in data:image/png;base64,... Only one at its end separates.
CANDIDATE = re.compile(r"[\s,]*(\S*[^\s,])[^,]*")


class Page(HTMLParser):
    """The anchors and the links of one page."""

    def __init__(self, html):
        super().__init__()
        self.anchors = set()
        self.links = {}  # used as an ordered set of (attribute, target)
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            value = value or ""
            if name == "id" or (name == "name" and tag == "a"):
                self.anchors.add(value)
            elif name in ("href", "src"):
                # Browsers drop these characters too
                self.links[name, re.sub(r"[\t\r\n]", "", value).strip()] = None
            elif name == "srcset":
                for target in CANDIDATE.findall(value):
                    self.links[name, target] = None


class Site:
    def __init__(self, dist, base):
        self.base = "/" + base.strip("/") + "/" if base.strip("/") else "/"
        # Names are compared with this list and not looked up on the disk: macOS ignores case, GitHub Pages does not.
        self.files = {file.relative_to(dist).as_posix() for file in dist.rglob("*") if file.is_file()}
        self.pages = {
            name: Page((dist / name).read_text(encoding="utf-8", errors="replace"))
            for name in sorted(self.files)
            if name.endswith(".html")
        }

    def problems(self):
        """Yield page, target and reason of every dead link."""
        for name, page in self.pages.items():
            for attribute, target in page.links:
                if attribute == "src" and not target:
                    yield name, attribute, "is empty"
                    continue
                reason = self.problem(name, target)
                if reason:
                    yield name, target, reason

    def problem(self, name, target):
        """Say why this target of a page is dead, or return None."""
        try:
            parts = urlsplit(target)
            if parts.scheme or parts.netloc:
                return None
            parts = urlsplit(urljoin(self.base + quote(name), target))
        except ValueError:
            return "not a valid address"
        if parts.path + "/" != self.base and not parts.path.startswith(self.base):
            return f"outside {self.base}"
        file = self.file_at(unquote(parts.path[len(self.base):]))
        if file is None:
            return "no such page or file"
        if file in self.pages and not self.has_anchor(file, parts.fragment):
            return f"no such anchor in {file}"
        return None

    def file_at(self, path):
        """Return the file that the server sends for a path below the base."""
        if not path or path.endswith("/"):
            names = [f"{path}index.html"]
        else:
            names = [path, f"{path}/index.html"]
        return next((name for name in names if name in self.files), None)

    def has_anchor(self, file, fragment):
        fragment = fragment.split(":~:")[0]  # what follows is a text to search for
        if not fragment or fragment.lower() == "top":
            return True
        return not self.pages[file].anchors.isdisjoint({fragment, unquote(fragment)})


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find dead links in the built website.")
    parser.add_argument("dist", type=Path, help="the directory with the built site")
    parser.add_argument("--base", default="/toolkit", help="the path the site is served at (default: %(default)s)")
    args = parser.parse_args(argv)
    if not args.dist.is_dir():
        print(f"{args.dist}: no such directory", file=sys.stderr)
        return 1
    site = Site(args.dist, args.base)
    if not site.pages:
        print(f"{args.dist}: no page to check", file=sys.stderr)
        return 1
    problems = list(site.problems())
    for page, target, reason in problems:
        print(f"{page}: {target}: {reason}", file=sys.stderr)
    if problems:
        return 1
    print(f"No dead links on {len(site.pages)} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
