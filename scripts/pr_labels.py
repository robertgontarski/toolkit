#!/usr/bin/env python3
"""Print the labels that a pull request still needs, one per line.

    pr_labels.py TITLE < LABELS

TITLE is a Conventional Commit. LABELS are the ones the pull request has, one per line. One label says what kind of
change it is, one which part of the version it increases. A label that is there already was chosen by somebody, so no
second one of the same group is added.
"""

import re
import sys

KINDS = {"feat": "enhancement", "fix": "bug", "docs": "documentation"}
OTHER_KIND = "maintenance"
VERSIONS = {"feat": "minor", "fix": "patch"}
BREAKING = "major"
TITLE = re.compile(r"(\w+)(?:\([^()]*\))?(!?): ")


def missing(title, present):
    match = TITLE.match(title)
    word, breaking = match.groups() if match else ("", "")
    kind = KINDS.get(word, OTHER_KIND)
    version = BREAKING if breaking else VERSIONS.get(word)

    labels = []
    if not {*KINDS.values(), OTHER_KIND} & set(present):
        labels.append(kind)
    if version and not {*VERSIONS.values(), BREAKING} & set(present):
        labels.append(version)
    return labels


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for name in missing(sys.argv[1], sys.stdin.read().splitlines()):
        print(name)
