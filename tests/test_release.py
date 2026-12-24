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


if __name__ == "__main__":
    unittest.main()
