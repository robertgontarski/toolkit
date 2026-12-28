#!/usr/bin/env python3
"""Keep the plugin version and the changelog in step.

    release.py check [--base REF]      verify the manifests and CHANGELOG.md
    release.py bump patch|minor|major  prepare a release in the working tree
    release.py publishable TAG         verify that plugins/ is the one of this release
    release.py part VERSION            name the bump that leads to VERSION, or "released"

The version is stored in .claude-plugin/marketplace.json and in the plugin.json of
every plugin listed there. `bump` changes all of them together, closes the
[Unreleased] section and prints the new version. It never commits or pushes: the
Release workflow does that.
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

MARKETPLACE = ".claude-plugin/marketplace.json"
CHANGELOG = "CHANGELOG.md"
UNRELEASED = re.compile(r"^## \[Unreleased\][ \t]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", re.M | re.S)
UNRELEASED_LINK = re.compile(r"^\[Unreleased\]: .*$", re.M)
RELEASED = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", re.M)
SEMVER = re.compile(r"\d+\.\d+\.\d+")


class ReleaseError(Exception):
    """A problem to report to the user without a traceback."""


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def plugin_manifests(root):
    entries = read_json(root / MARKETPLACE)["plugins"]
    return [root / entry["source"] / ".claude-plugin/plugin.json" for entry in entries]


def current_version(root):
    """Return the version shared by every manifest, or fail if they differ."""
    found = {}
    for entry in read_json(root / MARKETPLACE)["plugins"]:
        found[f"{MARKETPLACE} ({entry['name']})"] = entry.get("version")
    for path in plugin_manifests(root):
        found[str(path.relative_to(root))] = read_json(path).get("version")

    if len(set(found.values())) != 1:
        listing = "\n".join(f"  {place}: {version}" for place, version in found.items())
        raise ReleaseError(f"versions differ between manifests:\n{listing}")
    version = next(iter(found.values()))
    if not SEMVER.fullmatch(version or ""):
        raise ReleaseError(f"version {version!r} is not in the X.Y.Z form")
    return version


def unreleased_notes(changelog):
    section = UNRELEASED.search(changelog)
    if not section:
        raise ReleaseError(f"{CHANGELOG} has no '## [Unreleased]' section")
    return section.group(1).strip()


def has_entries(notes):
    return any(line.strip() and not line.startswith("#") for line in notes.splitlines())


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if result.returncode:
        raise ReleaseError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def check(root, base=None):
    version = current_version(root)
    changelog = (root / CHANGELOG).read_text(encoding="utf-8")
    notes = unreleased_notes(changelog)
    if not UNRELEASED_LINK.search(changelog):
        raise ReleaseError(f"{CHANGELOG} has no '[Unreleased]: <url>' link at the bottom")

    released = RELEASED.search(changelog)
    if released and released.group(1) != version:
        raise ReleaseError(
            f"the manifests say {version}, but the newest release in {CHANGELOG} is {released.group(1)}"
        )

    if base:
        base_plugins = json.loads(git(root, "show", f"{base}:{MARKETPLACE}"))["plugins"]
        base_version = base_plugins[0]["version"]
        if version != base_version:
            raise ReleaseError(
                f"the version changed from {base_version} to {version}; "
                "leave it alone, the Release workflow sets it"
            )
        if git(root, "diff", "--name-only", f"{base}...HEAD", "--", "plugins/") and not has_entries(notes):
            raise ReleaseError(f"plugins/ changed: describe it under '## [Unreleased]' in {CHANGELOG}")
    return version


def publishable(root, tag):
    """Fail when the site of HEAD would describe plugins that nobody can install yet."""
    if git(root, "diff", "--name-only", f"refs/tags/{tag}", "HEAD", "--", "plugins/"):
        raise ReleaseError(f"plugins/ changed since {tag}: release first, that publishes the site too")


def next_version(version, part):
    major, minor, patch = map(int, version.split("."))
    return {
        "major": f"{major + 1}.0.0",
        "minor": f"{major}.{minor + 1}.0",
        "patch": f"{major}.{minor}.{patch + 1}",
    }[part]


def part_for(root, version):
    """Return the bump that leads from the current version to this one, or "released"."""
    current = check(root)
    if version in RELEASED.findall((root / CHANGELOG).read_text(encoding="utf-8")):
        return "released"
    following = {next_version(current, part): part for part in ("patch", "minor", "major")}
    if version not in following:
        raise ReleaseError(f"{version!r} cannot follow {current}, only {', '.join(following)} can")
    return following[version]


def bump(root, part, date):
    """Write the new version everywhere. Return it with the release notes."""
    old = check(root)
    new = next_version(old, part)
    changelog = (root / CHANGELOG).read_text(encoding="utf-8")
    notes = unreleased_notes(changelog)
    if not has_entries(notes):
        raise ReleaseError(f"nothing to release: '## [Unreleased]' in {CHANGELOG} is empty")

    manifests = plugin_manifests(root)
    repository = read_json(manifests[0])["repository"]
    if RELEASED.search(changelog):
        link = f"{repository}/compare/v{old}...v{new}"
    else:
        link = f"{repository}/releases/tag/v{new}"

    section = f"## [Unreleased]\n\n## [{new}] - {date}\n\n{notes}\n\n"
    links = f"[Unreleased]: {repository}/compare/v{new}...HEAD\n[{new}]: {link}"
    changelog = UNRELEASED.sub(lambda _: section, changelog, count=1)
    changelog = UNRELEASED_LINK.sub(lambda _: links, changelog, count=1)

    marketplace = read_json(root / MARKETPLACE)
    for entry in marketplace["plugins"]:
        entry["version"] = new
    write_json(root / MARKETPLACE, marketplace)
    for path in manifests:
        write_json(path, {**read_json(path), "version": new})
    (root / CHANGELOG).write_text(changelog, encoding="utf-8")
    return new, notes


def main(argv=None):
    parser = argparse.ArgumentParser(description="Keep the plugin version and the changelog in step.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    commands = parser.add_subparsers(dest="command", required=True)

    check_parser = commands.add_parser("check", help="verify the manifests and the changelog")
    check_parser.add_argument("--base", help="also compare with this git ref, for pull requests")

    bump_parser = commands.add_parser("bump", help="prepare a release in the working tree")
    bump_parser.add_argument("part", choices=["patch", "minor", "major"])
    bump_parser.add_argument("--notes", type=Path, help="write the release notes to this file")

    publishable_parser = commands.add_parser("publishable", help="verify that plugins/ is the one of a release")
    publishable_parser.add_argument("tag", help="the tag of the newest release, such as v1.2.3")

    part_parser = commands.add_parser("part", help="name the bump that leads to a version")
    part_parser.add_argument("version", help="the version to reach, such as 1.2.3")

    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            print(f"OK: version {check(args.root, args.base)}")
        elif args.command == "publishable":
            publishable(args.root, args.tag)
            print(f"OK: plugins/ is the one of {args.tag}")
        elif args.command == "part":
            print(part_for(args.root, args.version))
        else:
            today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            version, notes = bump(args.root, args.part, today)
            if args.notes:
                args.notes.write_text(notes + "\n", encoding="utf-8")
            print(version)
    except ReleaseError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
