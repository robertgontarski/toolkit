import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import release  # noqa: E402
from test_publishing import workflow  # noqa: E402

REPO = "https://github.com/example/demo"
HEADER = "# Changelog\n\n"
ENTRY = "### Added\n- A new thing.\n"
WAITING = "### Added\n- One.\n- Two.\n"
COPY = ".github/README.md"
NOTICE = "<!-- The README of the newest release. The release writes this file from README.md: edit that one. -->"


def entry(name="demo", version="1.2.3"):
    """Return an entry of the marketplace as a release writes it."""
    source = {"source": "git-subdir", "url": f"{REPO}.git", "path": f"plugins/{name}", "ref": f"v{version}"}
    return {
        "name": name, "source": source, "description": "Does a thing.", "version": version,
        "repository": REPO, "category": "development",
    }


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write_versions("1.2.3", "1.2.3")
        self.write_changelog(ENTRY)
        self.write("README.md", "# Demo\n")

    def write_versions(self, marketplace, plugin):
        self.write_marketplace(entry(version=marketplace))
        self.write_plugin("demo", plugin)

    def write_marketplace(self, *entries):
        (self.root / ".claude-plugin").mkdir(exist_ok=True)
        release.write_json(self.root / release.MARKETPLACE, {"name": "m", "plugins": list(entries)})

    def write_plugin(self, directory, version="1.2.3", description="Does a thing."):
        (self.root / f"plugins/{directory}/.claude-plugin").mkdir(parents=True, exist_ok=True)
        release.write_json(
            self.root / f"plugins/{directory}/.claude-plugin/plugin.json",
            # The name in a manifest is the prefix of the skills, not the directory.
            {"name": "toolkit", "version": version, "description": description, "repository": REPO},
        )

    def entries(self):
        return release.read_json(self.root / release.MARKETPLACE)["plugins"]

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

    def write(self, path, text="changed\n"):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text, encoding="utf-8")

    def start_repository(self, unreleased=WAITING):
        self.write_changelog(unreleased)
        self.git("init", "--initial-branch=main")
        self.commit()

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

    def test_bump_gives_an_entry_the_details_of_its_plugin(self):
        self.write_plugin("other")
        path = self.root / "plugins/demo/.claude-plugin/plugin.json"
        details = {
            "displayName": "Demo",
            "author": {"name": "Ann", "url": "https://example.com/ann"},
            "homepage": "https://example.com/demo/",
            "repository": REPO,
            "license": "MIT",
            "keywords": ["demo", "thing"],
        }
        # Backwards, so that the order of an entry cannot come from the manifest.
        release.write_json(path, {**dict(reversed(details.items())), **release.read_json(path)})

        release.bump(self.root, "minor", "2026-02-03")

        demo, other = self.entries()
        self.assertEqual(demo, {**entry(version="1.3.0"), **details})
        self.assertEqual(list(demo), ["name", "source", "description", "version", *details, "category"])
        self.assertEqual(other, entry("other", "1.3.0"))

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
        with self.assertRaisesRegex(release.ReleaseError, "plugins/demo/new.md"):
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

    def test_a_change_needs_an_entry_of_its_own(self):
        self.write("plugins/demo/old.md")
        self.start_repository()  # two entries already wait on main
        needing = (
            "plugins/demo/new.md", "README.md", "assets/banner-animated.svg",
            "site/src/content/docs/index.mdx", "site/public/favicon.svg", "site/astro.config.mjs", "LICENSE",
            "scripts/hook_examples.py", "docs/README.md",
        )
        for number, path in enumerate(needing):
            with self.subTest(path):
                self.git("checkout", "-b", f"needs-{number}", "main")
                self.write(path)
                self.commit()
                with self.assertRaisesRegex(release.ReleaseError, re.escape(path)):
                    release.check(self.root, "main")
                self.write_changelog(f"{WAITING}- Three.\n")
                self.commit()
                self.assertEqual(release.check(self.root, "main"), "1.2.3")

        free = (
            "site/package.json", "site/package-lock.json", "site/tests/a.spec.ts", "site/playwright.config.ts",
            "assets/banner.svg", "docs/plans/a.md", "CONTRIBUTING.md", "scripts/release.py",
        )
        for number, path in enumerate(free):
            with self.subTest(path):
                self.git("checkout", "-b", f"free-{number}", "main")
                self.write(path)
                self.commit()
                self.assertEqual(release.check(self.root, "main"), "1.2.3")

        with self.subTest("moved out of plugins/"):
            self.git("checkout", "-b", "moved", "main")
            (self.root / "docs").mkdir(exist_ok=True)
            self.git("mv", "plugins/demo/old.md", "docs/old.md")
            self.commit()
            with self.assertRaisesRegex(release.ReleaseError, "plugins/demo/old.md"):
                release.check(self.root, "main")

    def test_a_new_a_changed_and_a_removed_entry_count(self):
        self.start_repository()
        own = {
            "new": f"{WAITING}- Three.\n",
            "changed": "### Added\n- One.\n- Two, and more.\n",
            "removed": "### Added\n- One.\n",
            "all-removed": "",
        }
        for name, unreleased in own.items():
            with self.subTest(name):
                self.git("checkout", "-b", name, "main")
                self.write("plugins/demo/new.md")
                self.write_changelog(unreleased)
                self.commit()
                self.assertEqual(release.check(self.root, "main"), "1.2.3")

    def test_headings_empty_lines_and_order_are_no_entry(self):
        self.start_repository()
        others = {
            "heading": f"{WAITING}\n### Removed\n",
            "empty-lines": "### Added\n\n- One.\n\n- Two.\n",
            "order": "### Added\n- Two.\n- One.\n",
        }
        for name, unreleased in others.items():
            with self.subTest(name):
                self.git("checkout", "-b", name, "main")
                self.write("plugins/demo/new.md")
                self.write_changelog(unreleased)
                self.commit()
                with self.assertRaisesRegex(release.ReleaseError, "entry of its own"):
                    release.check(self.root, "main")

    def test_an_entry_in_a_released_section_does_not_count(self):
        self.start_repository()
        self.git("checkout", "-b", "feature")
        self.write("plugins/demo/new.md")
        self.write(release.CHANGELOG, self.changelog().replace("- An old thing.\n", "- An old thing.\n- Mine.\n"))
        self.commit()

        with self.assertRaisesRegex(release.ReleaseError, "entry of its own"):
            release.check(self.root, "main")

    def test_an_entry_that_came_to_main_after_the_branch_began_does_not_count(self):
        self.start_repository("### Added\n- One.\n\n### Fixed\n- Two.\n")
        self.git("checkout", "-b", "feature")
        self.write("plugins/demo/new.md")
        self.commit()
        self.git("checkout", "main")
        self.write_changelog("### Added\n- One.\n- From main.\n\n### Fixed\n- Two.\n")
        self.commit()

        self.git("checkout", "feature")
        with self.assertRaisesRegex(release.ReleaseError, "entry of its own"):
            release.check(self.root, "main")

        # CI gets the branch merged into main, with main as the first parent.
        self.git("checkout", "-b", "pull", "main")
        self.git("merge", "--no-ff", "--message", "merge", "feature")
        with self.assertRaisesRegex(release.ReleaseError, "entry of its own"):
            release.check(self.root, "HEAD^1")

        self.git("checkout", "feature")
        self.write_changelog("### Added\n- One.\n\n### Fixed\n- Two.\n- Mine.\n")
        self.commit()
        self.git("checkout", "-B", "pull", "main")
        self.git("merge", "--no-ff", "--message", "merge", "feature")
        self.assertEqual(release.check(self.root, "HEAD^1"), "1.2.3")

    def test_ci_compares_a_pull_request_with_the_main_it_was_merged_with(self):
        steps = workflow("ci.yml")["jobs"]["manifests"]["steps"]
        (step,) = [step for step in steps if "--base" in step.get("run", "")]

        self.assertEqual(step["run"], "python3 scripts/release.py check --base HEAD^1")
        self.assertEqual(step["if"], "github.event_name == 'pull_request'")
        self.assertNotIn("continue-on-error", step)
        # Without the history there is no first parent to compare with.
        self.assertEqual(steps[0]["with"], {"fetch-depth": "0"})

    def test_a_release_ties_every_plugin_to_its_tag(self):
        self.write_marketplace(entry("zeta"), entry("gone"), entry("demo"))
        for directory in ("zeta", "demo", "alpha"):
            self.write_plugin(directory, description=f"The new text of {directory}.")
        # Until the release the list may lag behind the directories and their manifests.
        self.assertEqual(release.check(self.root), "1.2.3")

        release.bump(self.root, "minor", "2026-02-03")

        # The order stays, a new plugin comes last and one without a directory is gone.
        self.assertEqual(
            self.entries(),
            [{**entry(name, "1.3.0"), "description": f"The new text of {name}."} for name in ("zeta", "demo", "alpha")],
        )
        self.assertEqual(release.check(self.root), "1.3.0")

    def test_a_new_and_a_removed_plugin_pass_until_the_release(self):
        self.write_marketplace(entry(), entry("gone"))
        self.write_plugin("gone")
        self.start_repository()
        self.git("checkout", "-b", "feature")
        shutil.rmtree(self.root / "plugins/gone")
        self.write_plugin("new")
        self.write_changelog(f"{WAITING}- Three.\n")
        self.commit()

        self.assertEqual(release.check(self.root), "1.2.3")
        self.assertEqual(release.check(self.root, "main"), "1.2.3")

    def test_check_refuses_another_version_of_a_plugin_without_an_entry(self):
        self.write_plugin("new", "1.2.4")

        with self.assertRaisesRegex(release.ReleaseError, r"(?s)versions differ.*plugins/new/.*1\.2\.4"):
            release.check(self.root)

    def test_check_refuses_a_source_that_is_not_the_tag_of_the_version(self):
        good = entry()["source"]
        wrong = {
            "the tag before": {**good, "ref": "v1.2.2"},
            "the tag after": {**good, "ref": "v1.2.4"},
            "the version without v": {**good, "ref": "1.2.3"},
            "a branch": {**good, "ref": "main"},
            "no ref": {key: value for key, value in good.items() if key != "ref"},
            "a commit beside the tag": {**good, "sha": "0" * 40},
            "another repository": {**good, "url": "https://github.com/example/other.git"},
            "an address without .git": {**good, "url": REPO},
            "the short form": {**good, "url": "example/demo"},
            "another directory": {**good, "path": "plugins/other"},
            "another kind of source": {**good, "source": "git"},
            "a plain path": "./plugins/demo",
            "none": None,
        }
        for name, source in wrong.items():
            with self.subTest(name):
                self.write_marketplace({**entry(), "source": source})
                with self.assertRaisesRegex(release.ReleaseError, r"marketplace\.json \(demo\)"):
                    release.check(self.root)

    def test_a_wrong_source_of_a_removed_plugin_stops_the_release_before_it_writes(self):
        self.write_marketplace(entry(), {**entry("gone"), "source": "./plugins/gone"})
        before = self.files()

        with self.assertRaisesRegex(release.ReleaseError, r"marketplace\.json \(gone\)"):
            release.bump(self.root, "patch", "2026-02-03")

        self.assertEqual(self.files(), before)

    def test_check_refuses_a_manifest_without_what_its_entry_needs(self):
        path = self.root / "plugins/new/.claude-plugin/plugin.json"
        for key in ("description", "repository"):
            with self.subTest(key):
                self.write_plugin("new")
                release.write_json(path, {name: value for name, value in release.read_json(path).items() if name != key})
                message = rf"plugins/new/\.claude-plugin/plugin\.json has no '{key}'"
                with self.assertRaisesRegex(release.ReleaseError, message):
                    release.check(self.root)

    def test_check_against_base_refuses_every_change_of_the_list(self):
        self.write_plugin("other")
        self.write_marketplace(entry(), entry("other"))
        self.start_repository()
        changed = {
            "added": (entry(), entry("other"), entry("new")),
            "removed": (entry(),),
            "order": (entry("other"), entry()),
            "description": ({**entry(), "description": "Another."}, entry("other")),
            "key": ({**entry(), "category": "tools"}, entry("other")),
        }
        for number, (name, entries) in enumerate(changed.items()):
            with self.subTest(name):
                self.git("checkout", "-b", f"list-{number}", "main")
                self.write_plugin("new")
                self.write_marketplace(*entries)
                self.write_changelog(f"{WAITING}- Three.\n")
                self.commit()
                self.assertEqual(release.check(self.root), "1.2.3")
                with self.assertRaisesRegex(release.ReleaseError, "list 'plugins'"):
                    release.check(self.root, "main")

    def test_check_against_base_passes_while_the_base_still_has_plain_paths(self):
        self.write_marketplace({**entry(), "source": "./plugins/demo"})
        self.start_repository()
        self.git("checkout", "-b", "feature")
        self.write_marketplace(entry())
        self.commit()

        self.assertEqual(release.check(self.root, "main"), "1.2.3")

        self.write_marketplace({**entry(), "source": {**entry()["source"], "ref": "main"}})
        self.commit()
        with self.assertRaisesRegex(release.ReleaseError, r"marketplace\.json \(demo\)"):
            release.check(self.root, "main")

    def test_a_release_writes_the_readme_that_github_shows(self):
        readme = (
            "# Demo\n\n"
            "![The banner: a demo](assets/banner.png)\n\n"
            "[![Changelog](https://img.shields.io/badge/changelog-md-blue.svg)](CHANGELOG.md)\n"
            "[![A logo](assets/logo.png)](https://example.com/)\n\n"
            "See [the\nguide](CONTRIBUTING.md#releasing), [`a.py`](scripts/a.py), [above](#demo) and\n"
            "[the site](https://example.com/#top).\n\n"
            "Not `[code](a.md)` nor ``a ` and ![code](b.png)``.\n\n"
            "```bash\n[code](c.md)\n```\n\n"
            "~~~\n```\n![code](d.png)\n~~~\n\n"
            "A lone ` and [a file](LICENSE).\n"
        )
        raw = "https://raw.githubusercontent.com/example/demo/v1.3.0"
        blob = f"{REPO}/blob/v1.3.0"
        self.write("README.md", readme)
        self.write(COPY, "the copy of the release before\n")

        release.bump(self.root, "minor", "2026-02-03")

        expected = readme
        for target, tagged in (
            ("(assets/banner.png)", f"({raw}/assets/banner.png)"),
            ("(assets/logo.png)", f"({raw}/assets/logo.png)"),
            ("(CHANGELOG.md)", f"({blob}/CHANGELOG.md)"),
            ("(CONTRIBUTING.md#releasing)", f"({blob}/CONTRIBUTING.md#releasing)"),
            ("(scripts/a.py)", f"({blob}/scripts/a.py)"),
            ("(LICENSE)", f"({blob}/LICENSE)"),
        ):
            expected = expected.replace(target, tagged)
        self.assertEqual((self.root / COPY).read_text(encoding="utf-8"), f"{NOTICE}\n\n{expected}")
        self.assertEqual((self.root / "README.md").read_text(encoding="utf-8"), readme)

    def test_check_against_base_refuses_a_changed_or_deleted_readme_copy(self):
        self.write(COPY, "released\n")
        self.start_repository()
        self.git("checkout", "-b", "kept", "main")
        self.write("README.md", "# Demo, and more\n")
        self.write_changelog(f"{WAITING}- Three.\n")
        self.commit()
        self.assertEqual(release.check(self.root, "main"), "1.2.3")

        for name, edit in (
            ("changed", lambda: self.write(COPY, "edited by hand\n")),
            ("deleted", lambda: (self.root / COPY).unlink()),
        ):
            with self.subTest(name):
                self.git("checkout", "-b", name, "main")
                edit()
                self.commit()
                self.assertEqual(release.check(self.root), "1.2.3")
                with self.assertRaisesRegex(release.ReleaseError, r"\.github/README\.md changed"):
                    release.check(self.root, "main")

    def test_check_against_base_passes_while_the_base_has_no_readme_copy(self):
        self.start_repository()
        self.git("checkout", "-b", "feature")
        self.write(COPY, "the first copy\n")
        self.commit()

        self.assertEqual(release.check(self.root, "main"), "1.2.3")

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
