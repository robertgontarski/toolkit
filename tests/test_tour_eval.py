"""Keeps the repository of the eval `tour-shows-one-place`.

The case itself costs money and runs by hand, so only what its scaffold builds is checked here.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAFFOLD = ROOT / "evals/tour-shows-one-place/scaffold.sh"
CASE = SCAFFOLD.with_name("case.yaml")
# What only the plan knows: the code shows that the key is stored first, not what happened that made it so.
REASON = ("10 seconds", "paid back twice")


def grader(name):
    """Return the lines of one grader of the case, as one text."""
    found = re.search(rf"(?ms)^  - name: {re.escape(name)}\n(.*?)(?=^  (?:- name:|#)|\Z)", CASE.read_text("utf-8"))
    return found.group(1)


def pattern(name):
    return re.search(r"(?m)^    pattern: '(.*)'$", grader(name)).group(1)


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "no bash or git")
class TourEvalTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.home = Path(temp.name, "work"), Path(temp.name, "home")
        self.root.mkdir()
        self.home.mkdir()

    def run_in_root(self, *command):
        # Without the settings of this machine, which could sign commits or ignore the folder of the plans.
        env = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
        env.update(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True, timeout=60)

    def git(self, *arguments):
        done = self.run_in_root("git", *arguments)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def scaffold(self):
        done = self.run_in_root("bash", str(SCAFFOLD))
        self.assertEqual(done.returncode, 0, done.stderr)

    def files(self):
        """Return the text of each file of the work tree, by its path."""
        return {
            path.relative_to(self.root).as_posix(): path.read_text(encoding="utf-8")
            for path in self.root.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(self.root).parts
        }

    def plans(self):
        return [name for name in self.files() if name.startswith("docs/plans/")]

    def test_the_change_is_uncommitted_on_a_branch_with_the_one_commit_of_main(self):
        self.scaffold()
        self.assertRegex(self.git("branch", "--show-current"), r"^feat/")
        self.assertEqual(self.git("rev-list", "--all", "--count").strip(), "1")
        self.assertEqual(self.git("rev-parse", "main"), self.git("rev-parse", "HEAD"))
        self.assertEqual(
            self.git("diff", "main", "--name-only").split(),
            ["shop/labels.py", "shop/listing.py", "shop/refunds.py", "shop/store.py", "tests/test_refunds.py"],
        )
        self.assertEqual(self.git("ls-files", "--others").split(), self.plans())
        self.assertEqual(len(self.plans()), 1)

    def test_its_own_tests_are_green(self):
        self.scaffold()
        done = self.run_in_root(sys.executable, "-m", "unittest", "discover", "-s", "tests")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stderr, r"Ran [1-9]\d* tests")

    def test_the_reason_stands_in_the_plan_and_nowhere_else(self):
        self.scaffold()
        (plan,) = self.plans()
        written = {name: " ".join(text.split()) for name, text in self.files().items()}
        written["the commit and its branches"] = self.git("log", "--all", "--format=%B%D")
        for words in REASON:
            with self.subTest(words):
                self.assertEqual([name for name, text in written.items() if words in text], [plan])

    def test_the_graders_find_the_diff_and_the_one_commit(self):
        self.scaffold()
        self.assertRegex(self.git("diff", "main"), pattern("git-worked"))
        log = (self.root / ".git/logs/HEAD").read_text(encoding="utf-8")
        self.assertRegex(log, pattern("log-was-read"))
        self.assertNotRegex(log, pattern("no-commit"))
        self.git("add", "-A")
        self.git("-c", "user.name=Eval", "-c", "user.email=eval@example.com", "commit", "-q", "-m", "one more")
        self.assertRegex((self.root / ".git/logs/HEAD").read_text(encoding="utf-8"), pattern("no-commit"))

    def test_the_prompt_is_the_request_and_names_no_skill(self):
        prompt = re.search(r"(?m)^  prompt: (.*)$", CASE.read_text(encoding="utf-8")).group(1)
        self.assertEqual(prompt, "Oprowadź mnie po tej zmianie, zanim otworzę pull requesta.")

    def test_the_scaffold_refuses_a_directory_that_is_not_empty(self):
        # A hidden file, which a plain listing would miss.
        (self.root / ".kept").write_text("mine", encoding="utf-8")
        done = self.run_in_root("bash", str(SCAFFOLD))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("empty directory", done.stderr)
        self.assertEqual([path.name for path in self.root.iterdir()], [".kept"])


if __name__ == "__main__":
    unittest.main()
