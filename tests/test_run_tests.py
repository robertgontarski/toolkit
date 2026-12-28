"""The script that runs the test files in CI, several at a time."""

import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from test_publishing import position, workflow

ROOT = Path(__file__).resolve().parent.parent

PASSES = """
    import unittest
    class Some(unittest.TestCase):
        def test_good(self):
            pass
"""
FAILS = """
    import unittest
    class Some(unittest.TestCase):
        def test_bad(self):
            self.fail("on purpose")
"""
SKIPPED = """
    import unittest
    class Some(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            raise unittest.SkipTest("no Node.js")
        def test_good(self):
            pass
"""
# Each half meets the other one, so this passes only when both files run at the same time.
MEETS = """
    import time, unittest
    from pathlib import Path
    class Some(unittest.TestCase):
        def test_meets_the_other(self):
            here = Path(__file__).parent
            (here / "{me}.here").touch()
            end = time.monotonic() + 20
            while not (here / "{other}.here").exists():
                self.assertLess(time.monotonic(), end, "the other file did not start")
                time.sleep(0.01)
"""
# Writes slowly, so that the lines of two files would mix if they went straight to the output.
SPEAKS = """
    import sys, time, unittest
    class Some(unittest.TestCase):
        def test_speaks(self):
            for _ in range(20):
                print("line of {me}", file=sys.stderr, flush=True)
                time.sleep(0.01)
"""


class RunTestsTest(unittest.TestCase):
    def run_files(self, files, *arguments):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                (Path(folder) / name).write_text(textwrap.dedent(text), encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-B", str(ROOT / "scripts/run_tests.py"), "--tests", folder, *arguments],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", timeout=60,
            )

    def test_all_files_pass(self):
        done = self.run_files({"test_a.py": PASSES, "test_b.py": PASSES, "helper.py": "raise SystemExit(9)"})
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("2 files passed", done.stdout)

    def test_one_failure_is_enough_and_is_named_at_the_end(self):
        done = self.run_files({"test_a.py": PASSES, "test_b.py": FAILS, "test_c.py": PASSES})
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("on purpose", done.stdout)
        self.assertEqual(done.stdout.splitlines()[-1], "1 of 3 files failed: test_b.py")

    def test_a_file_that_cannot_be_loaded_fails(self):
        done = self.run_files({"test_a.py": "import no_such_module"})
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("no_such_module", done.stdout)

    def test_a_process_that_dies_fails(self):
        done = self.run_files({"test_a.py": "import os\nos.kill(os.getpid(), 9)"})
        self.assertEqual(done.returncode, 1, done.stdout)

    def test_no_files_is_a_failure(self):
        done = self.run_files({"helper.py": PASSES})
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("no test files", done.stdout)

    def test_a_file_without_tests_is_a_failure(self):
        # Python 3.9 itself calls this a success.
        done = self.run_files({"test_a.py": "", "test_b.py": PASSES})
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("1 of 2 files failed: test_a.py", done.stdout)

    def test_a_file_that_skips_everything_passes(self):
        done = self.run_files({"test_a.py": SKIPPED})
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_files_run_at_the_same_time(self):
        done = self.run_files({"test_a.py": MEETS.format(me="a", other="b"),
                               "test_b.py": MEETS.format(me="b", other="a")}, "--jobs", "2")
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_the_output_of_a_file_stays_together(self):
        done = self.run_files({f"test_{me}.py": SPEAKS.format(me=me) for me in "abc"}, "--jobs", "3")
        self.assertEqual(done.returncode, 0, done.stdout)
        said = "".join(re.findall(r"line of (\w)", done.stdout))
        self.assertEqual(len(said), 60)
        self.assertRegex(said, r"^(?:(\w)\1{19}){3}$")

    def test_less_than_one_job_is_refused(self):
        for jobs in ("0", "-1", "x"):
            done = self.run_files({"test_a.py": PASSES}, "--jobs", jobs)
            self.assertEqual(done.returncode, 2, done.stdout)


class CiJobTest(unittest.TestCase):
    def test_both_versions_run_every_file_through_the_script(self):
        job = workflow("ci.yml")["jobs"]["test"]
        self.assertEqual(job["strategy"]["matrix"], {"python": ["3.9", "3.12"]})
        self.assertNotIn("if", job)
        step = job["steps"][position(job["steps"], "scripts/run_tests.py")]
        self.assertEqual(step["run"], "python3 scripts/run_tests.py --jobs 4 --verbose")
        self.assertNotIn("if", step)
        self.assertNotIn("continue-on-error", step)


if __name__ == "__main__":
    unittest.main()
