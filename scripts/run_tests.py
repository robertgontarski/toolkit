#!/usr/bin/env python3
"""Run the test files, several at a time.

    run_tests.py [--jobs 4] [--verbose] [--tests tests]

Every test_*.py runs in a process of its own, the largest first. The output of a file appears in one piece when the file
is done. Exits with 1 when a file fails or holds no test, or when there is no file at all.

Needs Python 3.9 and only the standard library.
"""

import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(path, verbose):
    """Run one file. Return whether it passed, its output and the seconds it took."""
    command = [sys.executable, "-m", "unittest", "discover", "-s", str(path.parent), "-p", path.name]
    start = time.monotonic()
    done = subprocess.run(command + ["-v"] * verbose, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    # Before 3.12 Python calls a file without tests a success. One that skips all of its tests is fine.
    empty = re.search(rb"^Ran 0 tests", done.stdout, re.MULTILINE) and b"skipped=" not in done.stdout
    return done.returncode == 0 and not empty, done.stdout, time.monotonic() - start


def at_least_one(text):
    number = int(text)
    if number < 1:
        raise ValueError(text)
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=at_least_one, default=4, help="how many files run at a time (default: 4)")
    parser.add_argument("--verbose", action="store_true", help="name every test")
    parser.add_argument("--tests", type=Path, default=ROOT / "tests", help="the directory with the test files")
    options = parser.parse_args()

    # The largest take longest, more or less. Started last, one of them would keep everybody waiting.
    paths = sorted(options.tests.resolve().glob("test_*.py"), key=lambda path: path.stat().st_size, reverse=True)
    if not paths:
        print(f"no test files in {options.tests}")
        return 1

    failed = []
    with ThreadPoolExecutor(options.jobs) as pool:
        started = {pool.submit(run, path, options.verbose): path.name for path in paths}
        for future in as_completed(started):
            passed, output, seconds = future.result()
            name = started[future]
            if not passed:
                failed.append(name)
            print(f"=== {name}: {'passed' if passed else 'FAILED'} in {seconds:.1f} s", flush=True)
            sys.stdout.buffer.write(output + b"\n")
            sys.stdout.buffer.flush()

    if failed:
        print(f"{len(failed)} of {len(paths)} files failed: {', '.join(sorted(failed))}")
        return 1
    print(f"{len(paths)} files passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
