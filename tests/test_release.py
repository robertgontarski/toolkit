import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import release  # noqa: E402

REPO = "https://github.com/example/demo"
HEADER = "# Changelog\n\n"
ENTRY = "### Added\n- A new thing.\n"


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write_versions("1.2.3", "1.2.3")
        self.write_changelog(ENTRY)

    def write_versions(self, marketplace, plugin):
        (self.root / ".claude-plugin").mkdir(exist_ok=True)
        (self.root / "plugins/demo/.claude-plugin").mkdir(parents=True, exist_ok=True)
        release.write_json(
            self.root / release.MARKETPLACE,
            {"name": "m", "plugins": [{"name": "demo", "source": "./plugins/demo", "version": marketplace}]},
        )
        release.write_json(
            self.root / "plugins/demo/.claude-plugin/plugin.json",
            {"name": "demo", "version": plugin, "repository": REPO},
        )

    def write_changelog(self, unreleased, released="1.2.3"):
        text = f"{HEADER}## [Unreleased]\n\n{unreleased}\n"
        links = f"[Unreleased]: {REPO}/compare/v{released}...HEAD\n"
        if released:
            text += f"## [{released}] - 2026-01-01\n\n### Fixed\n- An old thing.\n\n"
            links += f"[{released}]: {REPO}/releases/tag/v{released}\n"
        (self.root / release.CHANGELOG).write_text(text + links, encoding="utf-8")

    def changelog(self):
        return (self.root / release.CHANGELOG).read_text(encoding="utf-8")

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", str(self.root), *identity, *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", "--all")
        self.git("commit", "--message", "change")

    def test_next_version(self):
        self.assertEqual(release.next_version("1.2.3", "patch"), "1.2.4")
        self.assertEqual(release.next_version("1.2.3", "minor"), "1.3.0")
        self.assertEqual(release.next_version("1.2.3", "major"), "2.0.0")

    def test_bump_updates_both_manifests(self):
        version, notes = release.bump(self.root, "minor", "2026-02-03")

        self.assertEqual(version, "1.3.0")
        self.assertEqual(notes, ENTRY.strip())
        marketplace = json.loads((self.root / release.MARKETPLACE).read_text())
        plugin = json.loads((self.root / "plugins/demo/.claude-plugin/plugin.json").read_text())
        self.assertEqual(marketplace["plugins"][0]["version"], "1.3.0")
        self.assertEqual(plugin["version"], "1.3.0")

    def test_bump_closes_the_unreleased_section(self):
        release.bump(self.root, "minor", "2026-02-03")

        self.assertEqual(
            self.changelog(),
            f"{HEADER}## [Unreleased]\n\n"
            f"## [1.3.0] - 2026-02-03\n\n{ENTRY}\n"
            "## [1.2.3] - 2026-01-01\n\n### Fixed\n- An old thing.\n\n"
            f"[Unreleased]: {REPO}/compare/v1.3.0...HEAD\n"
            f"[1.3.0]: {REPO}/compare/v1.2.3...v1.3.0\n"
            f"[1.2.3]: {REPO}/releases/tag/v1.2.3\n",
        )
        self.assertEqual(release.check(self.root), "1.3.0")

    def test_first_release_links_to_its_tag(self):
        self.write_versions("0.0.0", "0.0.0")
        self.write_changelog(ENTRY, released=None)

        release.bump(self.root, "minor", "2026-02-03")

        self.assertIn(f"[0.1.0]: {REPO}/releases/tag/v0.1.0\n", self.changelog())

    def test_bump_refuses_an_empty_section_and_changes_nothing(self):
        self.write_changelog("### Added\n")
        before = self.changelog()

        with self.assertRaisesRegex(release.ReleaseError, "nothing to release"):
            release.bump(self.root, "patch", "2026-02-03")

        self.assertEqual(self.changelog(), before)
        self.assertEqual(release.current_version(self.root), "1.2.3")

    def test_check_refuses_different_versions(self):
        self.write_versions("1.2.3", "1.2.4")
        with self.assertRaisesRegex(release.ReleaseError, "versions differ"):
            release.check(self.root)

    def test_check_refuses_a_version_missing_from_the_changelog(self):
        self.write_versions("1.3.0", "1.3.0")
        with self.assertRaisesRegex(release.ReleaseError, "newest release"):
            release.check(self.root)

    def test_check_against_base(self):
        self.write_changelog("")
        self.git("init", "--initial-branch=main")
        self.commit()
        self.git("checkout", "-b", "feature")

        (self.root / "docs.md").write_text("docs only\n")
        self.commit()
        self.assertEqual(release.check(self.root, "main"), "1.2.3")

        (self.root / "plugins/demo/new.md").write_text("plugin change\n")
        self.commit()
        with self.assertRaisesRegex(release.ReleaseError, "plugins/ changed"):
            release.check(self.root, "main")

        self.write_changelog(ENTRY)
        self.commit()
        self.assertEqual(release.check(self.root, "main"), "1.2.3")

    def test_check_against_base_refuses_a_manual_bump(self):
        self.git("init", "--initial-branch=main")
        self.commit()
        self.write_versions("1.3.0", "1.3.0")
        self.write_changelog(ENTRY, released="1.3.0")

        with self.assertRaisesRegex(release.ReleaseError, "leave it alone"):
            release.check(self.root, "main")

    def files(self):
        return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = release.main(["--root", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()

    def test_part_names_the_bump_that_leads_to_a_version(self):
        for version, part in (("1.2.4", "patch"), ("1.3.0", "minor"), ("2.0.0", "major")):
            with self.subTest(version):
                self.assertEqual(release.part_for(self.root, version), part)

    def test_part_compares_numbers_and_not_text(self):
        self.write_versions("0.9.0", "0.9.0")
        self.write_changelog(ENTRY, released="0.9.0")

        self.assertEqual(release.part_for(self.root, "0.10.0"), "minor")

    def test_part_knows_every_released_version(self):
        release.bump(self.root, "minor", "2026-02-03")

        for version in ("1.3.0", "1.2.3"):
            with self.subTest(version):
                self.assertEqual(release.part_for(self.root, version), "released")

    def test_part_refuses_a_version_that_cannot_come_next(self):
        skipped = ("1.2.5", "1.3.1", "1.4.0", "2.0.1", "2.1.0", "3.0.0")
        older = ("1.2.2", "1.1.0", "0.9.0")
        malformed = (
            "", "v1.3.0", "1.3", "1.3.0.0", "1.3.0\n", " 1.3.0", "1.03.0", "1.3.0-rc1", "v1.2.3", "1.2.3\n", "Ideas",
        )
        for version in skipped + older + malformed:
            with self.subTest(version):
                with self.assertRaises(release.ReleaseError) as caught:
                    release.part_for(self.root, version)
                for named in (repr(version), "1.2.3", "1.2.4", "1.3.0", "2.0.0"):
                    self.assertIn(named, str(caught.exception))

    def test_part_refuses_different_versions(self):
        self.write_versions("1.2.3", "1.2.4")
        with self.assertRaisesRegex(release.ReleaseError, "versions differ"):
            release.part_for(self.root, "1.3.0")

    def test_part_command_prints_one_word_and_changes_no_file(self):
        before = self.files()

        self.assertEqual(self.run_main("part", "1.3.0"), (0, "minor\n", ""))
        self.assertEqual(self.run_main("part", "1.2.3"), (0, "released\n", ""))
        self.assertEqual(self.files(), before)

    def test_part_command_reports_an_error_only_on_stderr(self):
        before = self.files()

        code, out, err = self.run_main("part", "1.4.0")

        self.assertEqual((code, out), (1, ""))
        self.assertRegex(err, r"\Aerror: '1\.4\.0' ")
        self.assertEqual(self.files(), before)


if __name__ == "__main__":
    unittest.main()
