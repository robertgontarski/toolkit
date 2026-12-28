#!/usr/bin/env python3
"""Find out which commit a refresh of the site has to build.

    site_source.py ADDRESS [--root DIRECTORY]

ADDRESS is build.json of the site online. Prints two lines for $GITHUB_OUTPUT:

    ref=...     what to check out
    online=...  the commit that is online, empty when the site has no build.json

A refresh keeps what is online, so that it also keeps a correction that was published between two releases. When that is
not of the newest release, or the site has no build.json yet, it builds the tag of the newest release. On any doubt the
script exits with 1 and prints no line, so that nothing is published.

Needs Python 3.9 and only the standard library.
"""

import argparse
import http.client
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 30  # seconds without an answer
MAX_BYTES = 10_000
COMMIT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")


class SourceError(Exception):
    """A problem to report without a traceback. Its message never holds text from the site."""


def read_online(address):
    """Return the commit and the version of the site online, or None when it has no build.json."""
    start = time.monotonic()
    try:
        # GitHub Pages lets answers be cached: an address that was never asked for is not in a cache.
        request = urllib.request.Request(f"{address}?t={secrets.token_hex(8)}",
                                         headers={"User-Agent": "toolkit-site-source"})
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:
            return None
        raise SourceError(f"build.json: HTTP {error.code} after {time.monotonic() - start:.1f} s") from None
    except (OSError, ValueError, http.client.HTTPException) as error:
        problem = type(getattr(error, "reason", error)).__name__
        raise SourceError(f"build.json: {problem} after {time.monotonic() - start:.1f} s") from None
    if len(body) > MAX_BYTES:
        raise SourceError(f"build.json: the answer is larger than {MAX_BYTES} bytes")
    try:
        found = json.loads(body)
    except (ValueError, RecursionError):
        raise SourceError("build.json: the answer is not JSON") from None
    if not isinstance(found, dict):
        raise SourceError("build.json: the answer is not an object")
    commit, version = found.get("commit"), found.get("version")
    if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        raise SourceError("build.json: 'commit' is not 40 hex digits")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise SourceError("build.json: 'version' is not in the X.Y.Z form")
    return commit, version


def git(root, *args):
    """Return the exit code and the output of git."""
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return done.returncode, done.stdout.strip()


def newest_tag(root):
    code, tags = git(root, "tag", "--list", "v*", "--sort=-v:refname")
    if code or not tags:
        raise SourceError("git lists no release tag v*")
    return tags.splitlines()[0]


def require_of_main(root, commit):
    """Refuse a commit that is not on origin/main: it would be built and published with the rights of this workflow."""
    # merge-base takes the id of an annotated tag too, so the kind is asked first.
    code, kind = git(root, "cat-file", "-t", commit)
    if code or kind != "commit":
        raise SourceError(f"build.json: {commit} is no commit of this repository")
    code, _ = git(root, "merge-base", "--is-ancestor", commit, "refs/remotes/origin/main")
    if code:
        raise SourceError(f"build.json: {commit} is not on origin/main")


def choose(root, address):
    """Return what to check out and the commit that is online."""
    online = read_online(address)
    tag = newest_tag(root)
    if online is None:
        return f"refs/tags/{tag}", ""
    commit, version = online
    require_of_main(root, commit)
    return commit if f"v{version}" == tag else f"refs/tags/{tag}", commit


def main(argv=None):
    parser = argparse.ArgumentParser(description="Find out which commit a refresh of the site has to build.")
    parser.add_argument("address", help="the address of build.json of the site online")
    parser.add_argument("--root", type=Path, default=ROOT, help="the repository")
    args = parser.parse_args(argv)
    try:
        ref, online = choose(args.root, args.address)
    except SourceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot run git ({type(error).__name__})", file=sys.stderr)
        return 1
    # The output goes to $GITHUB_OUTPUT, so what a person reads in the log goes to stderr.
    print(f"online: {online or 'no build.json'}, building {ref}", file=sys.stderr)
    print(f"ref={ref}\nonline={online}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
