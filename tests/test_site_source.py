"""Which commit a refresh of the site has to build, and what makes it publish nothing."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import FakeServer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import site_source  # noqa: E402

PATH = "/toolkit/build.json"
NEWEST = "refs/tags/v0.10.0"
# In a log of a workflow such a line is a command, and in $GITHUB_OUTPUT a line sets an output.
MARKER = "::error::from-the-site"


class SourceCase(unittest.TestCase):
    """A repository with two releases, a correction on main after them, and a commit that main does not have."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # No setting of this machine: neither its configuration of git nor its proxy.
        self.patch(mock.patch.dict(
            os.environ, {"PATH": os.environ["PATH"], "HOME": temp.name, "GIT_CONFIG_NOSYSTEM": "1"}, clear=True))

        self.git("init", "--initial-branch=main")
        # 0.10.0 comes after 0.9.0 as a number and before it as a text.
        self.old = self.commit("0.9.0")
        self.git("tag", "--annotate", "v0.9.0", "--message", "v0.9.0")
        self.released = self.commit("0.10.0")
        self.git("tag", "--annotate", "v0.10.0", "--message", "v0.10.0")
        self.correction = self.commit("correction")
        self.git("update-ref", "refs/remotes/origin/main", self.correction)
        self.git("checkout", "-b", "other")
        # HEAD stays here: what counts is origin/main, not what is checked out.
        self.outside = self.commit("not merged")

        self.site = FakeServer()
        self.addCleanup(self.site.close)
        self.address = self.site.url + PATH

    def patch(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)

    def git(self, *args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        signing = ["-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
        done = subprocess.run(["git", "-C", str(self.root), *identity, *signing, *args], check=True,
                              capture_output=True, text=True)
        return done.stdout.strip()

    def commit(self, message):
        self.git("commit", "--allow-empty", "--message", message)
        return self.git("rev-parse", "HEAD")

    def answer(self, answer):
        self.site.on("GET", PATH, answer)

    def online(self, commit, version="0.10.0"):
        self.answer({"commit": commit, "version": version})

    def run_script(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = site_source.main([self.address, "--root", str(self.root)])
        self.assertNotIn(MARKER, out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()

    def chosen(self):
        code, out, err = self.run_script()
        self.assertEqual(code, 0, err)
        return out

    def refused(self):
        """Nothing may reach $GITHUB_OUTPUT. Return what the log says."""
        code, out, err = self.run_script()
        self.assertEqual((code, out), (1, ""), err)
        self.assertRegex(err, r"\Aerror: [^\n]+\n\Z")
        return err


class ChosenTest(SourceCase):
    def test_a_correction_online_is_kept(self):
        self.online(self.correction)
        self.assertEqual(self.chosen(), f"ref={self.correction}\nonline={self.correction}\n")

    def test_an_older_version_online_gives_the_newest_tag(self):
        self.online(self.old, "0.9.0")
        self.assertEqual(self.chosen(), f"ref={NEWEST}\nonline={self.old}\n")

    def test_without_build_json_the_newest_tag_is_built(self):
        self.answer((404, f"<html>{MARKER}</html>"))
        self.assertEqual(self.chosen(), f"ref={NEWEST}\nonline=\n")

    def test_the_log_says_what_is_online_and_what_is_built(self):
        self.online(self.old, "0.9.0")
        _, _, err = self.run_script()
        self.assertIn(self.old, err)
        self.assertIn(NEWEST, err)

    def test_each_request_has_a_new_query_string(self):
        self.online(self.correction)
        self.chosen()
        self.chosen()
        first, second = [query for _, _, query, _, _ in self.site.log]
        self.assertTrue(first and second)
        self.assertNotEqual(first, second)

    def test_the_script_prints_the_two_lines(self):
        self.online(self.correction)
        done = subprocess.run(
            [sys.executable, str(ROOT / "scripts/site_source.py"), self.address, "--root", str(self.root)],
            capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, f"ref={self.correction}\nonline={self.correction}\n"),
                         done.stderr)


class AnswerTest(SourceCase):
    def test_an_error_of_the_server(self):
        for status in (403, 429, 500, 503):
            with self.subTest(status):
                self.site.log.clear()
                self.answer((status, {"message": MARKER}))
                self.assertIn(f"HTTP {status}", self.refused())
                self.assertEqual(len(self.site.log), 1)

    def test_no_answer_in_time(self):
        never = threading.Event()
        self.addCleanup(never.set)
        # The server answers after the client has left and would print the broken pipe.
        self.site.server.handle_error = lambda request, address: None
        self.answer(lambda query, body: never.wait(0.3) or (200, {"commit": self.correction, "version": "0.10.0"}))
        self.patch(mock.patch.object(site_source, "TIMEOUT", 0.05))
        self.assertIn("timeout", self.refused().lower())

    def test_no_server(self):
        closed = FakeServer()
        closed.close()
        self.address = closed.url + PATH
        self.refused()

    def test_something_that_is_no_address(self):
        self.address = "build.json"
        self.refused()

    def test_an_answer_that_is_no_json_object(self):
        for answer in (f"<html>{MARKER}</html>", "", "[" * 5000, "null", "[]", f'"{MARKER}"'):
            with self.subTest(answer[:30]):
                self.answer((200, answer))
                self.refused()

    def test_an_answer_that_is_too_large(self):
        self.online(self.correction)
        size = len(json.dumps({"commit": self.correction, "version": "0.10.0"}))
        self.patch(mock.patch.object(site_source, "MAX_BYTES", size))
        self.chosen()
        self.patch(mock.patch.object(site_source, "MAX_BYTES", size - 1))
        self.assertIn("larger", self.refused())

    def test_a_commit_that_is_not_40_hex_digits(self):
        for commit in (None, 5, "", "--help", "refs/heads/main", "main", self.correction[:12], self.correction[:39],
                       self.correction + "0", "g" * 40, self.correction + "\n", MARKER):
            with self.subTest(commit=commit):
                self.online(commit)
                self.assertIn("40 hex", self.refused())

    def test_a_version_that_is_none(self):
        for version in (None, 10, "", "v0.10.0", "0.10", "0.10.0\n", MARKER):
            with self.subTest(version=version):
                self.online(self.correction, version)
                self.assertIn("version", self.refused())

    def test_a_field_that_is_missing(self):
        for answer in ({"version": "0.10.0"}, {"commit": self.correction}, {}):
            with self.subTest(answer=answer):
                self.answer(answer)
                self.refused()


class RepositoryTest(SourceCase):
    def test_a_commit_that_git_does_not_have(self):
        self.online("0" * 40)
        self.assertIn("no commit", self.refused())

    def test_the_id_of_an_annotated_tag_is_no_commit(self):
        self.online(self.git("rev-parse", NEWEST))
        self.assertIn("no commit", self.refused())

    def test_a_commit_outside_origin_main(self):
        # Also when its version is old and the newest tag would be built: nothing about that answer can be trusted.
        for version in ("0.10.0", "0.9.0"):
            with self.subTest(version=version):
                self.online(self.outside, version)
                self.assertIn("not on origin/main", self.refused())

    def test_a_repository_without_a_release_tag(self):
        self.git("tag", "--delete", "v0.9.0", "v0.10.0")
        for answer in ((404, ""), {"commit": self.correction, "version": "0.10.0"}):
            with self.subTest(answer=answer):
                self.answer(answer)
                self.assertIn("tag", self.refused())


if __name__ == "__main__":
    unittest.main()
