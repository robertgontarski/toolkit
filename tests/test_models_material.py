"""What the server of `local-models` reads and writes: files and diffs that go to a model, and where an answer goes."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import PLUGINS, server_modules

with server_modules("local-models"):
    from models import config, material, places
    from models.errors import ToolError

HOOKS = PLUGINS / "toolkit" / "scripts"
sys.path.insert(0, str(HOOKS))
try:
    import edit_guard
finally:
    sys.path.remove(str(HOOKS))

KEY = "sk-secret-123"
MEGABYTES = 8 * 1024 * 1024
# Files that nobody sends to a model and that no model writes, whatever folder they lie in
PRIVATE = (
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.test",
    ".env.example.local",
    "id_rsa",
    "id_ed25519",
    "server.key",
    "server.pem",
    "store.p12",
    "cert.pfx",
    "upload.jks",
    "my.keystore",
    "putty.ppk",
    "credentials",
    "credentials.json",
    ".credentials.json",
    "secrets.yml",
    "secrets.env",
    "client_secret_1.json",
    "service-account-prod.json",
    ".htpasswd",
    ".netrc",
    ".pgpass",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    ".git",
    ".git/config",
    ".ssh/config",
    ".aws/config",
    ".gnupg/pubring.kbx",
    ".secrets/notes.txt",
    "secrets/notes.txt",
    "config/secrets/prod/prod.list.php",
)
HARMLESS = (
    ".env.example",
    ".env.dist",
    ".env.sample",
    ".env.template",
    ".env.tpl",
    ".env.production.example",
    "env.py",
    "id_rsa.pub",
    "keys.py",
    "src/secrets.py",
    "src/credentials_form.tsx",
    "docs/secrets.md",
    ".gitignore",
    ".github/workflows/ci.yml",
    "src/git/client.py",
)


class Case(unittest.TestCase):
    """An empty home directory, a project next to it, and no setting of this machine but where git is."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home, self.project = self.base / "home", self.base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.own = self.home / ".claude" / "local-models"
        kept = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
        patch = mock.patch.dict(os.environ, {**kept, "HOME": str(self.home), "USERPROFILE": str(self.home)}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, path, content="text\n"):
        """A relative path counts from the project."""
        path = self.project / path
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def settings(self, *folders, project=None):
        if folders:
            content = {"folders": [str(folder) for folder in folders]}
            self.write(self.own / "config.json", json.dumps(content))
        return config.load({}, project or self.project)

    def refused(self, action, *parts):
        with self.assertRaises(ToolError) as caught:
            action()
        message = str(caught.exception)
        for part in parts:
            self.assertIn(part, message)
        self.assertNotIn(KEY, message)
        return message

    def read(self, *paths, settings=None):
        return material.collect(settings or self.settings(), files=[str(path) for path in paths])

    def not_read(self, path, *parts, settings=None):
        return self.refused(lambda: self.read(path, settings=settings), *parts)

    def not_written(self, path, *parts, settings=None):
        settings = settings or self.settings()
        return self.refused(lambda: places.output(str(path), settings), *parts)


class FilesTest(Case):
    def test_a_file_of_the_project_stands_behind_its_path(self):
        first = self.write("src/app.py", "print(1)\n")
        second = self.write("notes.txt", "\ufeffZażółć\n")
        found = self.read(first, second)
        self.assertEqual(found.text, "File: src/app.py\nprint(1)\n\n\nFile: notes.txt\nZażółć\n")
        self.assertEqual(found.left_out, ())

    def test_the_text_comes_before_the_files(self):
        path = self.write("a.txt", "A")
        found = material.collect(self.settings(), files=[str(path)], text="Look at this.")
        self.assertEqual(found.text, "Look at this.\n\nFile: a.txt\nA")

    def test_nothing_to_collect_is_empty(self):
        for arguments in ({}, {"files": [], "text": "", "diff": ""}, {"files": None, "text": None, "diff": None}):
            with self.subTest(arguments):
                self.assertEqual(material.collect(self.settings(), **arguments), material.Material("", ()))

    def test_a_file_outside_is_refused_by_every_way(self):
        outside = self.write(self.base / "notes" / "n.txt", "Elsewhere.")
        (self.project / "file.txt").symlink_to(outside)
        (self.project / "folder").symlink_to(outside.parent)
        ways = (
            outside,
            f"{self.project}/../notes/n.txt",
            self.project / "file.txt",
            self.project / "folder" / "n.txt",
        )
        for way in ways:
            with self.subTest(way=str(way)):
                self.not_read(way, "outside the project", "folders", "config.json")
        for way in ways:
            with self.subTest(listed=str(way)):
                found = self.read(way, settings=self.settings(outside.parent))
                self.assertEqual(found.text, "File: ../notes/n.txt\nElsewhere.")

    def test_a_folder_that_only_starts_like_a_listed_one_is_outside(self):
        other = self.write(self.base / "project-old" / "n.txt")
        self.not_read(other, "outside the project")

    def test_a_path_has_to_be_absolute(self):
        self.write("a.txt")
        for path in ("a.txt", "./a.txt", "~/a.txt", ""):
            with self.subTest(path):
                self.not_read(path, "absolute")

    def test_private_files_are_refused_in_the_project_and_in_listed_folders(self):
        listed = self.base / "listed"
        listed.mkdir()
        settings = self.settings(listed)
        for name in PRIVATE:
            for root in (self.project, listed):
                with self.subTest(name, root=root.name):
                    self.not_read(f"{root}/{name}", "private", settings=settings)

    def test_names_are_compared_without_the_case_of_letters(self):
        for name in (".ENV", ".Env.Local", "ID_RSA", "Server.PEM", "Secrets/a.txt", ".SSH/config", ".env.", "ID_RSA "):
            with self.subTest(name):
                self.not_read(f"{self.project}/{name}", "private")

    def test_harmless_names_pass(self):
        for name in HARMLESS:
            with self.subTest(name):
                path = self.write(name, f"{name}\n")
                self.assertIn(f"File: {name}\n", self.read(path).text)

    def test_a_link_with_a_harmless_name_to_a_private_file_is_refused(self):
        secret = self.write(".env", KEY)
        self.write("secrets/a.txt", KEY)
        (self.project / "notes.txt").symlink_to(secret)
        (self.project / "docs").symlink_to(self.project / "secrets")
        for path in (self.project / "notes.txt", self.project / "docs" / "a.txt"):
            with self.subTest(path.name):
                self.not_read(path, "private")

    def test_a_link_with_a_private_name_to_a_harmless_file_is_refused(self):
        plain = self.write("plain.txt", KEY)
        (self.project / ".env").symlink_to(plain)
        (self.project / "secrets").mkdir()
        (self.project / "secrets" / "a.txt").symlink_to(plain)
        (self.base / "way").symlink_to(self.project)
        for path in (
            self.project / ".env",
            self.project / "secrets" / "a.txt",
            self.base / "way" / "secrets" / "a.txt",
        ):
            with self.subTest(str(path)):
                self.not_read(path, "private")

    def test_folder_names_count_only_below_the_project_or_the_listed_folder(self):
        for above in (".claude/worktrees/x", "secrets/app", ".git/x", ".ssh/x"):
            with self.subTest(above):
                project = self.base / "repo" / above
                path = self.write(project / "src" / "a.txt", "A")
                for folders in ((), (self.base,)):
                    settings = self.settings(*folders, project=project)
                    self.assertEqual(self.read(path, settings=settings).text, "File: src/a.txt\nA")
                    self.assertEqual(places.output(str(project / "new.md"), settings), project / "new.md")
                self.not_written(project / ".claude" / "new.md", "Claude Code", settings=settings)
                self.not_read(project / "secrets" / "b.txt", "private", settings=settings)

    def test_nothing_that_the_edit_hook_refuses_passes(self):
        names = PRIVATE + HARMLESS + tuple(f".env.{name}" for name in edit_guard.LIVE)
        folders = ("", "src/", "tests/fixtures/", "locales/", "bin/", "certs/", ".github/", "config/secrets/prod/")
        folders += ("secrets/", ".secrets/", ".git/", "SRC/Secrets/")
        settings, refused = self.settings(), 0
        for folder in folders:
            for name in names:
                for spelled in (f"{folder}{name}", f"{folder}{name}".upper()):
                    path = str(self.project / spelled)
                    file = edit_guard.File(path, str(self.project))
                    if edit_guard.private(file) or edit_guard.looks_private(file):
                        refused += 1
                        with self.subTest(spelled):
                            self.refused(lambda: places.source(path, settings), "private")
        self.assertGreater(refused, 500)

    def test_a_missing_file_a_folder_and_a_pipe_are_refused(self):
        self.not_read(self.project / "no.txt", "no file", "no.txt")
        (self.project / "folder").mkdir()
        self.not_read(self.project / "folder", "not a file")
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.project / "pipe")
            # Whoever opens the pipe after all gets this text, and the test fails instead of waiting forever
            threading.Thread(target=(self.project / "pipe").write_text, args=("x",), daemon=True).start()
            self.not_read(self.project / "pipe", "not a file")

    def test_a_path_that_the_system_refuses_is_an_error(self):
        for name in ("a\0b", "x" * 5000):
            with self.subTest(name[:5]):
                self.not_read(f"{self.project}/{name}", "file")

    def test_a_file_that_is_not_text_is_refused(self):
        self.not_read(self.write("a.bin", b"abc\0def"), "a.bin", "UTF-8")
        self.not_read(self.write("b.txt", "ż".encode("cp1250")), "b.txt", "UTF-8")

    def test_at_most_50_files(self):
        paths = [self.write(f"{number}.txt") for number in range(51)]
        self.assertEqual(self.read(*paths[:50]).text.count("File: "), 50)
        self.refused(lambda: self.read(*paths), "50")

    def test_at_most_8_mb_in_all_files_together(self):
        half = self.write("half.txt", b"a" * (MEGABYTES // 2))
        rest = self.write("rest.txt", b"b" * (MEGABYTES - MEGABYTES // 2))
        self.assertGreater(len(self.read(half, rest).text), MEGABYTES)
        self.refused(lambda: self.read(half, rest, self.write("one.txt", "c")), "8 MB")
        self.refused(lambda: self.read(self.write("big.txt", b"a" * (MEGABYTES + 1))), "8 MB")

    def test_the_configuration_of_the_user_is_never_read(self):
        config_file = self.write(self.own / "config.json", "{}")
        self.write(self.own / "tasks" / "mine.md", "Rules.")
        for project in (self.project, self.home, self.own):
            settings = self.settings(project=project) if project != self.project else self.settings()
            for path in (config_file, self.own / "tasks" / "mine.md", f"{self.home}/.claude/Local-Models/CONFIG.json"):
                with self.subTest(str(path), project=project.name):
                    self.not_read(path, "configuration", settings=settings)
        self.not_read(config_file, "configuration", settings=self.settings(self.home))

    def test_what_a_link_of_the_configuration_points_to_is_never_read(self):
        dotfiles = self.base / "dotfiles"
        linked = self.write(dotfiles / "models.json", "{}")
        task = self.write(dotfiles / "tasks" / "mine.md", "Rules.")
        other = self.write(dotfiles / "other.txt", "O")
        self.own.mkdir(parents=True)
        (self.own / "config.json").symlink_to(linked)
        (self.own / "tasks").symlink_to(dotfiles / "tasks")
        settings = self.settings(project=dotfiles)
        for path in (linked, task, self.own / "config.json"):
            with self.subTest(str(path)):
                self.not_read(path, "configuration", settings=settings)
        self.assertEqual(self.read(other, settings=settings).text, "File: other.txt\nO")

    def test_the_configuration_of_claude_code_can_be_elsewhere(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.project / "claude")
        path = self.write("claude/local-models/config.json", "{}")
        self.not_read(path, "configuration")


class DiffTest(Case):
    def git(self, *args, cwd=None):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run(["git", *identity, *args], cwd=cwd or self.project, env=env, check=True, capture_output=True)

    def commit(self, message="next", cwd=None):
        self.git("add", "--all", "--force", cwd=cwd)
        self.git("commit", "--quiet", "--message", message, cwd=cwd)

    def repository(self, root=None, **files):
        root = root or self.project
        self.git("init", "--quiet", "--initial-branch=main", cwd=root)
        for name, content in {"app.txt": "one\n", **files}.items():
            self.write(root / name, content)
        self.commit("first", cwd=root)

    def diff(self, revision="HEAD", settings=None):
        return material.collect(settings or self.settings(), diff=revision)

    def test_uncommitted_changes_staged_and_not(self):
        self.repository(**{"other.txt": "a\n"})
        self.write("app.txt", "two\n")
        self.git("add", "app.txt")
        self.write("other.txt", "b\n")
        found = self.diff()
        self.assertTrue(found.text.startswith("git diff against HEAD:\ndiff --git"), found.text[:80])
        for line in ("-one", "+two", "-a", "+b"):
            self.assertIn(f"\n{line}\n", found.text)
        self.assertEqual(found.left_out, ())

    def test_against_a_branch_everything_since_the_merge_base(self):
        self.repository()
        self.git("switch", "--quiet", "--create", "feature")
        self.write("app.txt", "committed\n")
        self.commit()
        self.git("switch", "--quiet", "main")
        self.write("main.txt", "only on main\n")
        self.commit()
        self.git("switch", "--quiet", "feature")
        self.write("new.txt", "not committed\n")
        self.git("add", "new.txt")
        text = self.diff("main").text
        for part in ("-one", "+committed", "+not committed"):
            self.assertIn(part, text)
        self.assertNotIn("main.txt", text)
        self.assertNotIn("-one", self.diff().text)

    def test_private_files_are_left_out_and_named_and_untracked_ones_are_named(self):
        self.repository(
            **{
                ".env": "A=old\n",
                ".ENV.local": "B=old\n",
                "id_rsa": f"{KEY}\n",
                "secrets/[ab].txt": "old\n",
                "docs/key.pem": "old\n",
            }
        )
        self.write("app.txt", "two\n")
        for name in (".env", ".ENV.local", "secrets/[ab].txt", "docs/key.pem"):
            self.write(name, f"{KEY}\n")
        (self.project / "id_rsa").unlink()
        self.write("new.py", "brand new\n")
        self.write(".env.production", KEY)
        self.write(".gitignore", "ignored.log\n")
        self.write("ignored.log")
        found = self.diff()
        self.assertIn("+two", found.text)
        for part in (KEY, "old", "brand new"):
            self.assertNotIn(part, found.text)
        self.assertEqual(
            sorted(found.left_out),
            sorted(
                [
                    ".env (private)",
                    ".ENV.local (private)",
                    "docs/key.pem (private)",
                    "id_rsa (private)",
                    "secrets/[ab].txt (private)",
                    ".env.production (untracked)",
                    ".gitignore (untracked)",
                    "new.py (untracked)",
                ]
            ),
        )

    def test_a_private_file_that_was_renamed_does_not_show_what_it_held(self):
        # So much stays the same that git would call it a rename and show the old lines with the new name
        same = "".join(f"SETTING_{number}=value\n" for number in range(20))
        self.repository(**{".env": f"{same}TOKEN={KEY}\n"})
        self.git("mv", ".env", "notes.txt")
        self.write("notes.txt", f"{same}TOKEN=none\n")
        self.git("add", "notes.txt")
        found = self.diff()
        self.assertIn("+TOKEN=none", found.text)
        self.assertNotIn(KEY, found.text)
        self.assertEqual(found.left_out, (".env (private)",))

    @unittest.skipIf(os.name == "nt", "Windows has no such names")
    def test_a_name_that_is_left_out_is_no_pattern(self):
        self.repository(**{".env.*": "a\n", ".env.example": "b\n"})
        self.write(".env.*", KEY)
        self.write(".env.example", "changed\n")
        found = self.diff()
        self.assertIn("+changed", found.text)
        self.assertNotIn(KEY, found.text)

    @unittest.skipIf(os.name == "nt", "Windows has no such names")
    def test_a_name_cannot_start_a_line_of_its_own(self):
        self.repository()
        self.write("app.txt", "two\n")
        self.write("a\nState: complete")
        self.assertEqual(self.diff().left_out, ("a?State: complete (untracked)",))

    def test_at_most_50_untracked_files_are_named(self):
        self.repository()
        self.write("app.txt", "two\n")
        for number in range(50):
            self.write(f"new{number:02}.txt")
        self.assertEqual(len(self.diff().left_out), 50)
        self.write("new50.txt")
        self.write("new51.txt")
        left_out = self.diff().left_out
        self.assertEqual(len(left_out), 51)
        self.assertEqual(left_out[-1], "2 more untracked files")

    def test_a_project_below_the_root_of_the_repository(self):
        self.write("app/here.txt", "one\n")
        self.write(".env", "A=old\n")
        self.repository()
        self.write("app.txt", "outside the project\n")
        self.write(".env", KEY)
        self.write("outside.txt", "untracked\n")
        self.write("app/here.txt", "two\n")
        self.write("app/.env", KEY)
        found = self.diff(settings=self.settings(project=self.project / "app"))
        self.assertIn("a/here.txt", found.text)
        self.assertIn("+two", found.text)
        for part in (KEY, "outside the project", "app.txt"):
            self.assertNotIn(part, found.text)
        self.assertEqual(found.left_out, (".env (untracked)",))

    def test_the_configuration_of_the_user_is_left_out(self):
        """Dotfiles in git: the folder, or a file in it, is a link into the repository."""
        for linked in ("folder", "file"):
            with self.subTest(linked):
                dotfiles = self.base / f"dotfiles-{linked}"
                dotfiles.mkdir()
                self.repository(dotfiles, **{"local-models/config.json": "{}\n", "vimrc": "a\n"})
                self.own.parent.mkdir(exist_ok=True)
                if linked == "folder":
                    self.own.symlink_to(dotfiles / "local-models")
                else:
                    self.own.mkdir()
                    (self.own / "config.json").symlink_to(dotfiles / "local-models" / "config.json")
                self.write(dotfiles / "local-models" / "config.json", json.dumps({"rules": KEY}))
                self.write(dotfiles / "vimrc", "b\n")
                found = self.diff(settings=self.settings(project=dotfiles))
                self.assertIn("+b", found.text)
                self.assertNotIn(KEY, found.text)
                self.assertEqual(found.left_out, ("local-models/config.json (private)",))
                if linked == "folder":
                    self.own.unlink()

    def test_the_configuration_below_the_project_is_left_out(self):
        self.repository(self.home, **{".claude/local-models/config.json": "{}\n"})
        self.write(self.home / "app.txt", "two\n")
        self.write(self.own / "config.json", json.dumps({"rules": KEY}))
        found = self.diff(settings=self.settings(project=self.home))
        self.assertNotIn(KEY, found.text)
        self.assertEqual(found.left_out, (".claude/local-models/config.json (private)",))

    def test_what_a_submodule_holds_is_not_shown(self):
        library = self.base / "library"
        library.mkdir()
        self.repository(library, **{".env": "A=old\n"})
        self.repository()
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "--quiet", str(library), "library")
        self.commit()
        self.git("config", "diff.submodule", "diff")
        self.write("library/.env", KEY)
        self.write("app.txt", "two\n")
        found = self.diff()
        self.assertIn("+two", found.text)
        self.assertNotIn(KEY, found.text)

    def test_no_external_diff_textconv_or_file_monitor_is_started(self):
        self.repository()
        marker = self.base / "started"
        script = self.write(self.base / "program.sh", f"#!/bin/sh\necho x >> '{marker.as_posix()}'\necho changed\n")
        script.chmod(0o755)
        for name in ("diff.external", "diff.x.command", "diff.x.textconv", "core.fsmonitor"):
            self.git("config", name, script.as_posix())
        self.write(".gitattributes", "*.txt diff=x\n")
        self.write("app.txt", "two\n")
        os.environ["GIT_EXTERNAL_DIFF"] = script.as_posix()
        self.assertIn("+two", self.diff().text)
        self.assertFalse(marker.exists())

    def test_the_environment_cannot_point_git_elsewhere(self):
        self.repository()
        self.write("app.txt", "two\n")
        other = self.base / "other"
        other.mkdir()
        self.repository(other, **{"theirs.txt": "a\n"})
        self.write(other / "theirs.txt", KEY)
        os.environ.update(GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
        found = self.diff()
        self.assertIn("+two", found.text)
        self.assertNotIn(KEY, found.text)

    def test_a_revision_that_looks_like_an_option_is_refused(self):
        self.repository()
        self.write("app.txt", "two\n")
        for revision in (f"--output={self.project}/x", "--output=x", "-p", "nothing", "HEAD..main", "HEAD:app.txt"):
            with self.subTest(revision):
                self.refused(lambda: self.diff(revision), "no commit")
        self.assertFalse((self.project / "x").exists())

    def test_a_branch_without_a_common_commit_is_refused(self):
        self.repository()
        self.git("switch", "--quiet", "--orphan", "alone")
        self.write("alone.txt")
        self.commit()
        self.refused(lambda: self.diff("main"), "main", "common")

    def test_an_empty_diff_is_an_error_that_names_what_was_left_out(self):
        self.repository(**{".env": "A=old\n"})
        self.refused(self.diff, "empty")
        self.write(".env", KEY)
        self.refused(self.diff, "empty", ".env (private)")
        self.write("new.py")
        self.refused(self.diff, "empty", "new.py (untracked)", "files")

    def test_without_a_repository_or_a_commit_there_is_no_diff(self):
        self.refused(self.diff, "not a git repository")
        self.git("init", "--quiet", "--initial-branch=main")
        self.refused(self.diff, "no commit")

    def test_without_git_it_is_an_error(self):
        self.repository()
        os.environ["PATH"] = str(self.base)
        self.refused(self.diff, "git")

    def test_at_most_8_mb_of_diff(self):
        self.repository()
        self.write("app.txt", "a" * 1000 + "\n")
        length = len(self.diff().text) - len("git diff against HEAD:\n")
        longest = 1000 + MEGABYTES - length
        self.write("app.txt", "a" * longest + "\n")
        self.assertGreater(len(self.diff().text), MEGABYTES)
        self.write("app.txt", "a" * (longest + 1) + "\n")
        self.refused(self.diff, "8 MB")


class OutputTest(Case):
    def test_a_new_file_of_the_project_passes_and_is_not_created(self):
        (self.project / "out").mkdir()
        for name in ("new.md", "out/new.py", "out/.env.example"):
            with self.subTest(name):
                self.assertEqual(places.output(f"{self.project}/{name}", self.settings()), self.project / name)
                self.assertFalse((self.project / name).exists())

    def test_a_file_outside_is_refused_until_its_folder_is_listed(self):
        outside = self.base / "notes"
        outside.mkdir()
        (self.project / "folder").symlink_to(outside)
        ways = (outside / "new.md", f"{self.project}/../notes/new.md", self.project / "folder" / "new.md")
        for way in ways:
            with self.subTest(way=str(way)):
                self.not_written(way, "outside the project", "folders")
        for way in ways:
            with self.subTest(listed=str(way)):
                self.assertEqual(places.output(str(way), self.settings(outside)), outside / "new.md")

    def test_an_existing_file_is_refused(self):
        self.write("there.md")
        (self.project / "folder").mkdir()
        (self.project / "dangling.md").symlink_to(self.project / "nothing.md")
        (self.project / "link.md").symlink_to(self.project / "there.md")
        for name in ("there.md", "folder", "dangling.md", "link.md", "."):
            with self.subTest(name):
                self.not_written(f"{self.project}/{name}", "already")

    def test_the_path_has_to_be_absolute_and_its_folder_there(self):
        self.write("there.md")
        for path in ("new.md", "~/new.md", ""):
            with self.subTest(path):
                self.not_written(path, "absolute")
        for name in ("no/new.md", "there.md/new.md"):
            with self.subTest(name):
                self.not_written(f"{self.project}/{name}", "folder")

    def test_private_names_and_those_that_claude_code_follows_are_refused(self):
        followed = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json", "claude.md", "Agents.MD", ".MCP.json")
        followed += ("sub/CLAUDE.md", ".claude/settings.json", ".Claude/settings.json", ".claude/commands/x.md")
        followed += (".claude", "sub/.claude/skills/x.md", "CLAUDE.md.")
        private = PRIVATE + (".ENV", "Secrets/new.md", ".GIT/hooks/pre-commit")
        for name in followed + private:
            path = self.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with self.subTest(name):
                self.not_written(path, "Claude Code" if name in followed else "private")
        for name in ("claude.md.txt", "my-CLAUDE.md", "claude/notes.md", "mcp.json"):
            with self.subTest(name):
                (self.project / name).parent.mkdir(parents=True, exist_ok=True)
                places.output(f"{self.project}/{name}", self.settings())

    def test_a_link_cannot_hide_where_the_file_goes(self):
        for name in (".claude", "docs", "secrets", "plain"):
            (self.project / name).mkdir()
        (self.project / "a").symlink_to(self.project / ".claude")
        self.not_written(self.project / "a" / "new.md", "Claude Code")
        (self.project / ".claude" / "out").symlink_to(self.project / "docs")
        self.not_written(self.project / ".claude" / "out" / "new.md", "Claude Code")
        (self.project / "secrets" / "out").symlink_to(self.project / "plain")
        self.not_written(self.project / "secrets" / "out" / "new.md", "private")

    def test_nothing_is_written_into_the_configuration_of_the_user(self):
        (self.own / "tasks").mkdir(parents=True)
        for settings in (self.settings(project=self.home), self.settings(self.home)):
            for path in (self.own / "new.json", self.own / "tasks" / "new.md", f"{self.home}/.claude/LOCAL-MODELS/a"):
                with self.subTest(str(path), project=settings.project.name):
                    self.not_written(path, "configuration", settings=settings)

    def test_nothing_is_written_into_the_configuration_of_claude_code(self):
        """Also when it is the project or a listed folder, so that no name `.claude` lies below."""
        for claude in (self.home / ".claude", self.base / "claude-work"):
            (claude / "commands").mkdir(parents=True)
            os.environ["CLAUDE_CONFIG_DIR"] = str(claude)
            for project in (claude, self.base):
                with self.subTest(claude=claude.name, project=project.name):
                    path = claude / "commands" / "new.md"
                    self.not_written(path, "Claude Code", settings=self.settings(project=project))
            below = claude / "worktrees" / "x"
            below.mkdir(parents=True)
            self.assertEqual(places.output(str(below / "new.md"), self.settings(project=below)), below / "new.md")


if __name__ == "__main__":
    unittest.main()
