#!/usr/bin/env python3
"""Give every open issue of an open milestone with a due date that day as its "Target date".

    target_dates.py

The repository is in GH_REPO, as owner/name. Each run reads the present state from GitHub, so a repeated or late one ends
with the right date. It also writes over a date that was set by hand. It never removes one, because it could not tell
whether somebody set it by hand. Exits with 1 when a call failed.

Needs Python 3.9, only the standard library, and gh.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

# The issue field "Target date". Its id, because a lookup by name needs GraphQL, which may not show a field of
# restricted visibility to the token of a workflow. A field that is made anew gets another id, and then every write
# fails.
FIELD = 52061396
TIMEOUT = 30
PAUSE = 1  # GitHub asks for a second between two requests that write.


class GhError(Exception):
    """A call to GitHub that failed, in words for the log."""


def gh(*arguments, body=None):
    """Run `gh api` and return what it prints."""
    call = f"gh api {' '.join(arguments)}"
    if body is not None:
        arguments = (*arguments, "--input", "-")
    started = time.monotonic()
    try:
        done = subprocess.run(["gh", "api", *arguments], input=None if body is None else json.dumps(body),
                              capture_output=True, encoding="utf-8", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise GhError(f"{call}: no answer within {TIMEOUT} s") from None
    if done.returncode:
        detail = done.stderr.strip() or done.stdout.strip() or f"exit code {done.returncode}"
        raise GhError(f"{call} failed after {time.monotonic() - started:.1f} s: {detail}")
    return done.stdout


def read(path, *options):
    answer = gh(*options, path)
    try:
        return json.loads(answer)
    except ValueError:
        raise GhError(f"gh api {path} gave an answer that is not JSON") from None


def read_list(path):
    return [item for page in read(path, "--paginate", "--slurp") for item in page]


def day_of(milestone):
    """Return the due date as YYYY-MM-DD, or None."""
    due = milestone["due_on"]
    # The text before the time is the day that the milestone shows. A conversion to a time zone could give another one.
    return due.split("T")[0] if due else None


class Run:
    def __init__(self, repository):
        self.repository = f"repos/{repository}"
        self.written = self.changed = self.failed = 0

    def fail(self, subject, error):
        self.failed += 1
        # An annotation ends with its line.
        message = "%0A".join(str(error).splitlines())
        print(f"::error::{subject}: {message}")

    def set_date(self, issue, day):
        """Write the day. A failure is recorded and does not stop the run."""
        number = issue["number"]
        values = {value["issue_field_id"]: value["value"] for value in issue["issue_field_values"]}
        if values.get(FIELD) == day:
            return
        if self.written:
            time.sleep(PAUSE)
        self.written += 1
        try:
            # Never PUT, and never an empty list: both remove the other fields of the issue.
            gh("--method", "POST", f"{self.repository}/issues/{number}/issue-field-values",
               body={"issue_field_values": [{"field_id": FIELD, "value": day}]})
        except GhError as error:
            self.fail(f"Issue {number}", error)
            return
        self.changed += 1
        print(f"Issue {number}: Target date set to {day}.")

    def open_issues(self, milestone, day):
        path = f"{self.repository}/issues?milestone={milestone}&state=open&per_page=100"
        for issue in read_list(path):
            if "pull_request" not in issue:
                self.set_date(issue, day)

    def all(self):
        for milestone in read_list(f"{self.repository}/milestones?state=open&per_page=100"):
            day = day_of(milestone)
            if not day:
                continue
            try:
                self.open_issues(milestone["number"], day)
            except GhError as error:
                self.fail(f"Milestone {milestone['number']}", error)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # It takes none, so that a call with a command of before is refused and does not do something else.
    parser.parse_args(arguments)

    repository = os.environ.get("GH_REPO", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        parser.error("GH_REPO must name the repository as owner/name")

    run = Run(repository)
    try:
        run.all()
    except GhError as error:
        run.fail("Nothing more was done", error)
    print(f"Issues changed: {run.changed}. Failures: {run.failed}.")
    return 1 if run.failed else 0


if __name__ == "__main__":
    sys.exit(main())
