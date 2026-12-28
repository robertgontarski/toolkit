#!/usr/bin/env python3
"""Write the versions of toolkit, as GitHub has them, to one JSON file for the timeline of the site.

    timeline.py fetch FILE

A version is a published release, or a milestone named like one, such as 0.12.0. The repository comes from
GITHUB_REPOSITORY, robertgontarski/toolkit without it. GITHUB_TOKEN is optional and raises the rate limit of GitHub.
When GitHub does not answer, or answers with something unreadable, the script exits with 1 and leaves FILE as it was.

Needs Python 3.9 and only the standard library.
"""

import argparse
import datetime
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
WEB = "https://github.com"
REPOSITORY = "robertgontarski/toolkit"
TIMEOUT = 30  # seconds without an answer
ATTEMPTS = 3
MAX_WAIT = 10  # the longest Retry-After that is waited for
MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 100
TITLE_LENGTH = 120
DESCRIPTION_LENGTH = 500

NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}")
NAME = re.compile(r"[A-Za-z0-9-]+/(?!\.{1,2}$)[A-Za-z0-9_.-]+")
TOKEN = re.compile(r"[!-~]*")
TIME = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
NEXT = re.compile(r'<([^<>]*)>;\s*rel="next"')
# They reorder the text around them, so that a title can look like something else than it is.
BIDI = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
NONE = type(None)


class TimelineError(Exception):
    """A problem to report without a traceback. Its message never holds text from GitHub."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # urllib would send the token on to the new address.
    def redirect_request(self, *args):
        return None


def pause(seconds):
    time.sleep(seconds)


def request(opener, label, url, headers):
    """Return the headers and the body of one answer. Only what may pass by itself is tried again."""
    for attempt in range(1, ATTEMPTS + 1):
        start = time.monotonic()
        wait = 2 ** (attempt - 1)
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as response:
                body = response.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise TimelineError(f"{label}: the answer is larger than {MAX_BYTES} bytes")
                # A read with a limit does not complain about a connection that broke before the end.
                if response.length:
                    raise http.client.IncompleteRead(body)
                return response.headers, body
        except urllib.error.HTTPError as error:
            error.close()
            problem = f"HTTP {error.code}"
            temporary = error.code == 429 or error.code >= 500
            after = error.headers.get("Retry-After", "")
            if re.fullmatch("[0-9]+", after):
                wait = int(after)
        except (OSError, ValueError, http.client.HTTPException) as error:
            problem = type(getattr(error, "reason", error)).__name__
            temporary = True
        failure = f"{label}: {problem} after {time.monotonic() - start:.1f} s, attempt {attempt} of {ATTEMPTS}"
        if not temporary or attempt == ATTEMPTS or wait > MAX_WAIT:
            raise TimelineError(failure)
        print(f"warning: {failure}, trying again in {wait} s", file=sys.stderr)
        pause(wait)


def pages(opener, endpoint, url, headers):
    """Return the items of every page. GitHub names the next one in the Link header."""
    items = []
    for page in range(1, MAX_PAGES + 1):
        label = f"{endpoint}, page {page}"
        answer, body = request(opener, label, url, headers)
        try:
            found = json.loads(body)
        except (ValueError, RecursionError):
            raise TimelineError(f"{label}: the answer is not JSON") from None
        if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
            raise TimelineError(f"{label}: the answer is not a list of objects")
        items += found
        following = NEXT.search(answer.get("Link", ""))
        if not following:
            return items
        url = following.group(1)
        # The address comes from the answer, and the token goes with the request.
        if not url.startswith(f"{API}/"):
            raise TimelineError(f"{label}: the next page is not on {API}")
    raise TimelineError(f"{endpoint}: more than {MAX_PAGES} pages")


def unreadable(endpoint, name):
    return TimelineError(f"{endpoint}: the field {name!r} is missing or unreadable")


def field(endpoint, item, name, *kinds):
    """The value of a field that has to be there, with exactly one of these types."""
    value = item.get(name, ...)
    if type(value) not in kinds:
        raise unreadable(endpoint, name)
    return value


def date_of(endpoint, name, value):
    """The date of a UTC time such as 2026-12-31T08:00:00Z."""
    match = TIME.fullmatch(value)
    try:
        return datetime.date.fromisoformat(match.group(1) if match else "").isoformat()
    except ValueError:
        raise unreadable(endpoint, name) from None


def clean(text, limit):
    """One line without control and bidirectional characters, cut after limit characters."""
    # A lone surrogate (Cs) cannot be written as UTF-8. White space stays for now: it still separates words.
    kept = "".join(
        character for character in text
        if character.isspace() or character not in BIDI and unicodedata.category(character) not in ("Cc", "Cs")
    )
    line = " ".join(kept.split())
    return line if len(line) <= limit else line[:limit].rstrip() + "…"


def order(version):
    return tuple(map(int, version.split(".")))


def release_days(items):
    """The day of every published release with a tag such as v1.2.3."""
    found = {}
    for item in items:
        if field("releases", item, "draft", bool) or field("releases", item, "prerelease", bool):
            continue
        tag = field("releases", item, "tag_name", str)
        if tag.startswith("v") and VERSION.fullmatch(tag[1:]):
            published = field("releases", item, "published_at", str)
            found[tag[1:]] = date_of("releases", "published_at", published)
    if not found:
        raise TimelineError("releases: GitHub lists no published release")
    return found


def version_milestones(items):
    """Number, description and due date of every milestone that is named like a version."""
    found = {}
    for item in items:
        title = field("milestones", item, "title", str)
        if not VERSION.fullmatch(title):
            continue
        number = field("milestones", item, "number", int)
        description = field("milestones", item, "description", str, NONE)
        due = field("milestones", item, "due_on", str, NONE)
        found[title] = (
            number,
            clean(description or "", DESCRIPTION_LENGTH) or None,
            None if due is None else date_of("milestones", "due_on", due),
        )
    return found


def milestone_issues(web, items):
    """The issues of every milestone by their number, so that one that stands on two pages counts once."""
    found = {}
    for item in items:
        if "pull_request" in item:
            continue
        milestone = field("issues", item, "milestone", dict, NONE)
        if milestone is None:
            continue
        number = field("issues", item, "number", int)
        state = field("issues", item, "state", str)
        reason = field("issues", item, "state_reason", str, NONE)
        if state not in ("open", "closed"):
            raise unreadable("issues", "state")
        if state == "closed" and reason in ("not_planned", "duplicate"):
            state = "not planned"
        kind = None
        # The schema of GitHub does not promise this field.
        if item.get("type") is not None:
            kind = field("issues", field("issues", item, "type", dict), "name", str)
            kind = clean(kind, TITLE_LENGTH) or None
        found.setdefault(field("issues", milestone, "number", int), {})[number] = {
            "number": number,
            "title": clean(field("issues", item, "title", str), TITLE_LENGTH),
            "type": kind,
            "state": state,
            "url": f"{web}/issues/{number}",
        }
    return found


def timeline(repository, milestones, issues, releases):
    """Sort the answers of GitHub into the versions of the timeline. Addresses are built here, none is taken over."""
    web = f"{WEB}/{repository}"
    released = release_days(releases)
    known = version_milestones(milestones)
    grouped = milestone_issues(web, issues)

    def version(name):
        changelog = f"{web}/releases/tag/v{name}" if name in released else None
        url, description, due, found = changelog, None, None, []
        if name in known:
            number, description, due = known[name]
            url = f"{web}/milestone/{number}"
            found = [issue for _, issue in sorted(grouped.get(number, {}).items())]
        counted = [issue["state"] for issue in found if issue["state"] != "not planned"]
        return {
            "version": name,
            "description": description,
            "due": due,
            "released": released.get(name),
            "url": url,
            "changelog": changelog,
            "progress": {"closed": counted.count("closed"), "total": len(counted)} if counted else None,
            "issues": found,
        }

    newest = max(map(order, released))
    # A milestone below the newest release cannot be released any more.
    coming = sorted((name for name in known if name not in released and order(name) > newest), key=order)
    return {
        "sample": False,
        "inWork": version(coming[0]) if coming else None,
        "planned": [version(name) for name in coming[1:]],
        "released": [version(name) for name in sorted(released, key=order, reverse=True)],
    }


def fetch(repository, token):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "toolkit-timeline"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    opener = urllib.request.build_opener(_NoRedirect)

    def read(endpoint, query):
        return pages(opener, endpoint, f"{API}/repos/{repository}/{endpoint}?{query}per_page=100", headers)

    return timeline(
        repository,
        read("milestones", "state=all&"),
        read("issues", "state=all&milestone=*&"),
        read("releases", ""),
    )


def write(path, data):
    """Replace the file at once, so that a build never reads half of it and a failure leaves the older one."""
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    try:
        os.replace(temporary, path)
    except OSError as error:
        raise TimelineError(f"cannot write {path} ({type(error).__name__}), the data is in {temporary}") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write the data of the timeline of the site.")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_parser = commands.add_parser("fetch", help="read GitHub and write one file")
    fetch_parser.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    repository = os.environ.get("GITHUB_REPOSITORY") or REPOSITORY
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    try:
        # Checked before they go into an address and a header: the error of a library would print the token.
        if not NAME.fullmatch(repository):
            raise TimelineError("GITHUB_REPOSITORY is not in the owner/name form")
        if not TOKEN.fullmatch(token):
            raise TimelineError("GITHUB_TOKEN holds a character that no token has")
        data = fetch(repository, token)
        write(args.file, data)
    except TimelineError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: cannot write {args.file} ({type(error).__name__})", file=sys.stderr)
        return 1
    print(f"OK: {len(data['released'])} released, {int(data['inWork'] is not None)} in work, "
          f"{len(data['planned'])} planned, written to {args.file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
