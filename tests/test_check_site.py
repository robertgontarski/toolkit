"""Tests of the link check: a dead link in the built site has to stop the build, and a good one must not."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_site  # noqa: E402

INSTALL = "start/install/index.html"


class CheckSiteTest(unittest.TestCase):
    """A small site with the layout of an Astro build. Each test puts some HTML on its start page."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dist = Path(temp.name, "dist")
        self.write(INSTALL, '<h1 id="_top">Install</h1><h2 id="update">Update</h2><h2 id="zażółć">Z</h2>')
        self.write("404.html", '<a href="/toolkit/">Start</a>')
        self.write("_astro/logo.svg", "<svg/>")
        self.write("_astro/logo 2x.png", "")
        self.write("pagefind/pagefind.js", "")

    def write(self, name, text):
        file = self.dist / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def run_check(self, *options):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_site.main([str(self.dist), *options])
        return code, err.getvalue().splitlines()

    def assert_passes(self, html, page="index.html"):
        self.write(page, html)
        with self.subTest(html):
            self.assertEqual(self.run_check(), (0, []))

    def assert_dead(self, html, target, reason, page="index.html"):
        self.write(page, html)
        with self.subTest(html):
            code, lines = self.run_check()
            self.assertEqual(code, 1)
            self.assertEqual(len(lines), 1, lines)
            self.assertTrue(lines[0].startswith(f"{page}: {target}: "), lines[0])
            self.assertIn(reason, lines[0])

    def test_links_to_pages(self):
        for target in (
            "/toolkit/",
            "/toolkit",
            "/toolkit/start/install/",
            "/toolkit/start/install",
            "/toolkit/start/install/index.html",
            "/toolkit/404.html",
            "/toolkit/start/install/?from=home",
            "/toolkit/%73tart/install/",
            "/toolkit/start/../start/install/",
            " /toolkit/start/install/\n",
            "start/install/",
            "./start/install/#update",
            "?from=home",
            "",
        ):
            self.assert_passes(f'<a href="{target}">x</a>')

    def test_dead_links_to_pages(self):
        for target in (
            "/toolkit/start/path/",
            "/toolkit/start/path/?from=home#update",
            "/toolkit/start/",
            "/toolkit/Start/Install/",
            "/toolkit/404.html/",
            "/toolkit//start/install/",
            "start/path/",
        ):
            self.assert_dead(f'<a href="{target}">x</a>', target, "no such page or file")

    def test_links_outside_the_base(self):
        for target in ("/start/install/", "/", "/toolkit-old/", "../start/install/", "../../../etc/hosts"):
            self.assert_dead(f'<a href="{target}">x</a>', target, "outside /toolkit/")

    def test_a_link_never_leads_out_of_dist(self):
        secret = self.dist.parent / "secret.html"
        secret.write_text("", encoding="utf-8")
        target = "/toolkit/%2e%2e/secret.html"
        self.assert_dead(f'<a href="{target}">x</a>', target, "no such page or file")

    def test_relative_links_start_at_their_page(self):
        self.write("index.html", "")
        self.assert_passes('<a href="../../">x</a><img src="../../_astro/logo.svg">', page=INSTALL)
        self.assert_dead('<a href="start/install/">x</a>', "start/install/", "no such page or file", page=INSTALL)

    def test_anchors(self):
        for target in (
            "#", "#top", "#TOP", "#here", "#old", "#caf%C3%A9", "#café", "#100%", "?a=b#here",
            "/toolkit/#here", "/toolkit/start/install/#update", "/toolkit/start/install/#za%C5%BC%C3%B3%C5%82%C4%87",
            "/toolkit/start/install/#top", "/toolkit/start/install/#_top", "#:~:text=here", "#here:~:text=x",
        ):
            self.assert_passes(
                f'<p id="here">x</p><p id="café">x</p><p id="100%">x</p><a name="old"></a><a href="{target}">x</a>'
            )

    def test_dead_anchors(self):
        for target in ("#gone", "#Here", "/toolkit/#gone", "/toolkit/start/install/#here", "#field", "#caf%C3%A9"):
            self.assert_dead(
                f'<p id="here">x</p><input name="field"><a href="{target}">x</a>', target, "no such anchor"
            )

    def test_images_and_other_files(self):
        self.assert_passes(
            '<link rel="icon" href="/toolkit/_astro/logo.svg"><script src="/toolkit/pagefind/pagefind.js"></script>'
            '<img src="/toolkit/_astro/logo%202x.png?v=1"/><svg><use href="/toolkit/_astro/logo.svg#mark"/></svg>'
        )
        gone = "/toolkit/_astro/gone.png"
        self.assert_dead(f'<img src="{gone}">', gone, "no such page or file")
        self.assert_dead(f'<script src="{gone}"></script>', gone, "no such page or file")
        self.assert_dead('<img src="">', "src", "empty")

    def test_srcset(self):
        logo, retina, gone = "/toolkit/_astro/logo.svg", "/toolkit/_astro/logo%202x.png", "/toolkit/_astro/gone.png"
        for srcset in (
            logo,
            f"{logo} 1x, {retina} 2x",
            f"{logo} 1x,{retina} 2x",
            f"{logo}, {retina} 2x,",
            f"\n  {logo} 320w,\n  {retina} 640w\n",
            f"data:image/png;base64,AAAA 1x, {retina} 2x",
            f"https://example.com/a,b.png 1x, {retina} 2x",
        ):
            self.assert_passes(f'<img srcset="{srcset}">')
        for srcset in (f"{gone} 1x, {logo} 2x", f"{logo} 1x, {gone} 2x", f"{logo}, {gone}", f"{logo} 1x,{gone} 2x"):
            self.assert_dead(f'<picture><source srcset="{srcset}"></picture>', gone, "no such page or file")

    def test_external_links_are_not_checked(self):
        for target in (
            "https://example.com/gone/#x",
            "HTTP://example.com",
            "//example.com/x.js",
            "https://robertgontarski.github.io/toolkit/gone/",
            "mailto:me@example.com",
            "tel:+48123",
            "javascript:void(0)",
            "data:image/svg+xml,%3Csvg/%3E",
        ):
            self.assert_passes(f'<a href="{target}">x</a><img src="{target}">')

    def test_an_address_that_cannot_be_read(self):
        self.assert_dead('<a href="http://[broken">x</a>', "http://[broken", "not a valid address")

    def test_only_markup_counts(self):
        self.assert_passes(
            '<!-- <a href="/gone/">x</a> --><script>const a = \'<a href="/gone/">x</a>\';</script>'
            "<code>&lt;a href=&quot;/gone/&quot;&gt;</code>"
        )
        self.assert_dead('<a href="/toolkit/gone/?a=1&amp;b=2">x</a>', "/toolkit/gone/?a=1&b=2", "no such page")

    def test_every_page_is_checked_and_a_target_named_once_for_each(self):
        gone = '<a href="/toolkit/gone/">x</a>'
        self.write("index.html", gone + gone + '<img src="/logo.svg">')
        self.write(INSTALL, gone)
        self.write("404.html", gone)
        code, lines = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(
            [line.rsplit(": ", 1)[0] for line in lines],
            ["404.html: /toolkit/gone/", "index.html: /toolkit/gone/", "index.html: /logo.svg",
             f"{INSTALL}: /toolkit/gone/"],
        )

    def test_a_problem_stays_on_one_line(self):
        self.assert_dead('<a href="/toolkit/go\nne/">x</a>', "/toolkit/gone/", "no such page or file")

    def test_another_base(self):
        self.write("404.html", "")
        self.write("index.html", '<a href="/docs/start/install/">x</a>')
        for base in ("/docs", "/docs/", "docs"):
            with self.subTest(base):
                self.assertEqual(self.run_check("--base", base), (0, []))
        self.assertEqual(self.run_check()[0], 1)
        self.write("index.html", '<a href="/start/install/">x</a>')
        self.assertEqual(self.run_check("--base", "/"), (0, []))

    def test_no_site_to_check(self):
        empty = self.dist / "empty"
        empty.mkdir()
        (empty / "robots.txt").write_text("", encoding="utf-8")
        for folder, reason in ((empty, "no page"), (self.dist / "missing", "no such directory"),
                               (self.dist / "404.html", "no such directory")):
            with self.subTest(folder.name):
                self.dist = folder
                code, lines = self.run_check()
                self.assertEqual(code, 1)
                self.assertEqual(len(lines), 1)
                self.assertIn(str(folder), lines[0])
                self.assertIn(reason, lines[0])

    def test_as_a_command(self):
        command = [sys.executable, "-B", str(ROOT / "scripts/check_site.py"), str(self.dist)]
        self.write("index.html", '<a href="/toolkit/start/install/">x</a>')
        good = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual((good.returncode, good.stderr), (0, ""))
        self.write("index.html", '<a href="/start/install/">x</a>')
        bad = subprocess.run(command, capture_output=True, text=True, timeout=30)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("index.html: /start/install/: ", bad.stderr)


if __name__ == "__main__":
    unittest.main()
