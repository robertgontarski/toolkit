"""Checks that a release gives each entry of the marketplace the name in the manifest of its plugin, and writes the map
`renames`, by which Claude Code moves the installed copies of a former name to the present one.

The entries follow only with the release, so until then they keep the former names beside manifests with the new ones.
"""

import tempfile
import unittest
from pathlib import Path

import test_release
from test_release import ENTRY, WAITING, release

ROOT = Path(__file__).resolve().parent.parent
FORMER = {"jira": "toolkit-jira", "confluence": "toolkit-confluence", "local-models": "toolkit-local-models"}
# In the order of the marketplace, which is not that of the alphabet.
DIRECTORIES = ("toolkit", "jira", "confluence", "local-models")
NAMES = tuple(FORMER.get(directory, directory) for directory in DIRECTORIES)


def entry(name, directory, version="1.2.3"):
    return {**test_release.entry(name, version), "source": test_release.entry(directory, version)["source"]}


class ReleaseNamesTest(unittest.TestCase):
    write = test_release.ReleaseTest.write
    write_marketplace = test_release.ReleaseTest.write_marketplace
    write_changelog = test_release.ReleaseTest.write_changelog
    entries = test_release.ReleaseTest.entries
    files = test_release.ReleaseTest.files
    git = test_release.ReleaseTest.git
    commit = test_release.ReleaseTest.commit
    start_repository = test_release.ReleaseTest.start_repository

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for directory, name in zip(DIRECTORIES, NAMES):
            self.write_manifest(directory, name)
        self.write_marketplace(*(entry(directory, directory) for directory in DIRECTORIES))
        self.write_changelog(ENTRY)
        self.write("README.md", "# Demo\n")

    def write_manifest(self, directory, name, version="1.2.3"):
        (self.root / f"plugins/{directory}/.claude-plugin").mkdir(parents=True, exist_ok=True)
        release.write_json(
            self.root / f"plugins/{directory}/.claude-plugin/plugin.json",
            {"name": name, "version": version, "description": "Does a thing.", "repository": test_release.REPO},
        )

    def marketplace(self):
        return release.read_json(self.root / release.MARKETPLACE)

    def released(self, version):
        return [entry(name, directory, version) for name, directory in zip(NAMES, DIRECTORIES)]

    def test_a_release_names_the_entries_after_the_manifests(self):
        release.bump(self.root, "minor", "2026-02-03")

        self.assertEqual(self.entries(), self.released("1.3.0"))
        self.assertEqual(self.marketplace()["renames"], FORMER)

    def test_the_check_passes_before_and_after_the_release(self):
        self.assertEqual(release.check(self.root), "1.2.3")
        self.assertNotIn("renames", self.marketplace())

        release.bump(self.root, "minor", "2026-02-03")

        self.assertEqual(release.check(self.root), "1.3.0")

    def test_the_next_release_keeps_the_names_and_the_map(self):
        release.bump(self.root, "minor", "2026-02-03")
        self.write_changelog(ENTRY, released="1.3.0")

        release.bump(self.root, "patch", "2026-02-04")

        self.assertEqual(self.entries(), self.released("1.3.1"))
        self.assertEqual(self.marketplace()["renames"], FORMER)

    def test_an_entry_with_a_new_name_leads_to_the_directory_of_its_plugin(self):
        self.write_marketplace(entry("toolkit-jira", "toolkit-jira"))

        with self.assertRaisesRegex(release.ReleaseError, r"marketplace\.json \(toolkit-jira\).*plugins/jira"):
            release.check(self.root)

    def test_a_removed_plugin_with_a_new_name_passes_until_the_release(self):
        release.bump(self.root, "minor", "2026-02-03")
        self.write_changelog(ENTRY, released="1.3.0")
        (self.root / "plugins/jira/.claude-plugin/plugin.json").unlink()

        self.assertEqual(release.check(self.root), "1.3.0")
        release.bump(self.root, "patch", "2026-02-04")

        self.assertEqual([item["name"] for item in self.entries()],
                         ["toolkit", "toolkit-confluence", "toolkit-local-models"])

    def test_two_manifests_with_one_name_stop_the_release_before_it_writes(self):
        self.write_manifest("confluence", "toolkit-jira")
        before = self.files()
        message = r"plugins/confluence/\S+ and plugins/jira/\S+ have the same name 'toolkit-jira'"

        with self.assertRaisesRegex(release.ReleaseError, message):
            release.check(self.root)
        with self.assertRaisesRegex(release.ReleaseError, message):
            release.bump(self.root, "minor", "2026-02-03")

        self.assertEqual(self.files(), before)

    def assert_base_refuses(self, branch, edit):
        self.git("checkout", "-b", branch, "main")
        data = self.marketplace()
        edit(data)
        release.write_json(self.root / release.MARKETPLACE, data)
        self.commit()
        self.assertEqual(release.check(self.root), release.current_version(self.root))
        with self.assertRaisesRegex(release.ReleaseError, "map 'renames'"):
            release.check(self.root, "main")

    def test_check_against_base_refuses_every_change_of_the_map(self):
        release.bump(self.root, "minor", "2026-02-03")
        self.write_changelog(WAITING, released="1.3.0")
        self.git("init", "--initial-branch=main")
        self.commit()
        self.git("checkout", "-b", "kept", "main")
        self.write("plugins/jira/new.md")
        self.write_changelog(f"{WAITING}- Three.\n", released="1.3.0")
        self.commit()
        self.assertEqual(release.check(self.root, "main"), "1.3.0")

        edits = {
            "added": lambda data: data["renames"].update({"old": "toolkit"}),
            "changed": lambda data: data["renames"].update({"jira": None}),
            "removed": lambda data: data["renames"].pop("jira"),
            "no-map": lambda data: data.pop("renames"),
        }
        for branch, edit in edits.items():
            with self.subTest(branch):
                self.assert_base_refuses(branch, edit)

    def test_check_against_base_refuses_a_map_written_by_hand_before_the_first_release(self):
        self.start_repository()

        self.assert_base_refuses("feature", lambda data: data.update({"renames": FORMER}))


class RenamesTest(unittest.TestCase):
    """The map of this repository, which a release copies into the marketplace."""

    def test_no_line_of_the_map_is_lost(self):
        self.assertLessEqual(FORMER.items(), release.RENAMES.items())

    def test_every_former_name_leads_to_a_plugin_or_to_none(self):
        # Otherwise `claude plugin validate` refuses the marketplace that the release has already pushed.
        names = {release.read_json(path)["name"] for path in release.plugin_manifests(ROOT)}
        for former, name in release.RENAMES.items():
            with self.subTest(former):
                self.assertNotIn(former, names)
                while name in release.RENAMES:
                    name = release.RENAMES[name]
                self.assertIn(name, names | {None})


if __name__ == "__main__":
    unittest.main()
