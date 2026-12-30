#!/usr/bin/env python3
"""Keep the plugin version and the changelog in step.

    release.py check [--base REF]      verify the manifests and CHANGELOG.md
    release.py bump patch|minor|major  prepare a release in the working tree
    release.py part VERSION            name the bump that leads to VERSION, or "released"

The version is stored in the plugin.json of every plugin below plugins/ and in
.claude-plugin/marketplace.json. Claude Code reads that file from main, so its list
of plugins ties each one to the tag of a release, and only `bump` writes the list. An entry has the name in the
manifest of its plugin, and `bump` writes the map `renames` too, which moves installed copies from a former name.
GitHub shows .github/README.md, the README of the newest release, which only `bump`
writes too: README.md with each link to a file of the repository tied to the tag.
`bump` changes the version everywhere, closes the [Unreleased] section and prints
the new version. It never commits or pushes: the Release workflow does that.
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

MARKETPLACE = ".claude-plugin/marketplace.json"
CHANGELOG = "CHANGELOG.md"
README = "README.md"
README_COPY = ".github/README.md"
README_NOTICE = "<!-- The README of the newest release. The release writes this file from README.md: edit that one. -->"
# What an entry takes over from the manifest, because before the installation only the entry of a git-subdir source can
# be read.
ENTRY_FIELDS = ("displayName", "author", "homepage", "repository", "license", "keywords")
# For the entries only: the validator refuses a category in plugin.json.
CATEGORY = "development"
# Former names of entries and the present one, or None for a plugin that is gone. Claude Code moves an installed copy by
# this map, also one that skipped releases, so it only grows: `claude plugin validate` wants every chain to end at an
# entry or at None.
RENAMES = {"jira": "toolkit-jira", "confluence": "toolkit-confluence", "local-models": "toolkit-local-models"}
# Code comes first and stays as it is. Of a link only the end, "](", is matched, which also holds one that wraps over
# two lines or has a picture as its text. A picture needs its start too, because it gets another address.
CODE_OR_LINK = re.compile(
    r"(?P<code>^[ \t]*(?P<fence>```+|~~~+).*?(?:^[ \t]*(?P=fence)[ \t]*$|\Z)"
    r"|(?<!`)(?P<ticks>`+)(?!`)(?:(?!\n[ \t]*\n).)+?(?<!`)(?P=ticks)(?!`))"
    r"|(?P<picture>!\[(?:[^\[\]]|\[[^\[\]]*\])*)?\]\(\s*(?![A-Za-z][\w+.-]*:|[#)\s])",
    re.M | re.S,
)
UNRELEASED = re.compile(r"^## \[Unreleased\][ \t]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", re.M | re.S)
UNRELEASED_LINK = re.compile(r"^\[Unreleased\]: .*$", re.M)
RELEASED = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", re.M)
SEMVER = re.compile(r"\d+\.\d+\.\d+")
# What users and readers get. The packages and tests of the site are not among them: Dependabot updates the packages
# and cannot write an entry.
NEEDS_ENTRY = (
    "plugins/", "README.md", "assets/banner-animated.svg", "site/src/", "site/public/", "site/astro.config.mjs",
    "LICENSE", "scripts/hook_examples.py", "docs/", ":(exclude)docs/plans/",
)


class ReleaseError(Exception):
    """A problem to report to the user without a traceback."""


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def plugin_manifests(root):
    """Find the manifests by their files: a new plugin has no entry in the marketplace before its first release."""
    return sorted(root.glob("plugins/*/.claude-plugin/plugin.json"))


def read_plugins(root):
    """Return the repository of the plugins and the manifest of each by the name of its directory."""
    plugins, named = {}, {}
    for path in plugin_manifests(root):
        manifest = read_json(path)
        for key in ("name", "description", "repository"):
            if not manifest.get(key):
                raise ReleaseError(f"{path.relative_to(root)} has no {key!r}, which the marketplace needs")
        other = named.setdefault(manifest["name"], path)
        if other != path:
            raise ReleaseError(
                f"{other.relative_to(root)} and {path.relative_to(root)} have the same name {manifest['name']!r}"
            )
        plugins[path.parent.parent.name] = manifest
    return next(iter(plugins.values()))["repository"], plugins


def directory_of(name, plugins):
    """Return the directory below plugins/ for the entry of this name.

    An entry has the name of its manifest, and that of its directory when it is from before the plugin got a name of its
    own. Of a plugin that is gone only the name is left: toolkit-<directory>, or the directory.
    """
    for directory, manifest in plugins.items():
        if manifest["name"] == name:
            return directory
    return name.removeprefix("toolkit-")


def tagged_source(repository, directory, version):
    """Return the `source` of an entry, which installs the plugin as the release has it and not as main does."""
    return {"source": "git-subdir", "url": f"{repository}.git", "path": f"plugins/{directory}", "ref": f"v{version}"}


def check_sources(root, version):
    repository, plugins = read_plugins(root)
    # Also the entry of a plugin whose directory is gone: it can be installed from the tag until the next release.
    for entry in read_json(root / MARKETPLACE)["plugins"]:
        wanted = tagged_source(repository, directory_of(entry["name"], plugins), version)
        if entry.get("source") != wanted:
            raise ReleaseError(
                f"{MARKETPLACE} ({entry['name']}): the source is {json.dumps(entry.get('source'))} and not "
                f"{json.dumps(wanted)}; only the Release workflow writes the list 'plugins'"
            )


def released_readme(text, repository, version):
    """Return the copy of the README that GitHub shows, which leads to the files of this release and not of main."""
    raw = repository.replace("https://github.com/", "https://raw.githubusercontent.com/", 1)

    def tie(match):
        if match["code"]:
            return match[0]
        base = raw if match["picture"] else f"{repository}/blob"
        return f"{match[0]}{base}/v{version}/"

    return f"{README_NOTICE}\n\n{CODE_OR_LINK.sub(tie, text)}"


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


def entry_lines(notes):
    return [line.strip() for line in notes.splitlines() if line.strip() and not line.startswith("#")]


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, encoding="utf-8")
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
        base_marketplace = json.loads(git(root, "show", f"{base}:{MARKETPLACE}"))
        base_plugins = base_marketplace["plugins"]
        base_version = base_plugins[0]["version"]
        if version != base_version:
            raise ReleaseError(
                f"the version changed from {base_version} to {version}; "
                "leave it alone, the Release workflow sets it"
            )
        # A base with plain paths is from before the entries named a tag, so the list has to change once.
        plain = all(isinstance(entry["source"], str) for entry in base_plugins)
        if not plain and read_json(root / MARKETPLACE)["plugins"] != base_plugins:
            raise ReleaseError(
                f"the list 'plugins' in {MARKETPLACE} changed; leave it alone, the Release workflow writes it"
            )
        if read_json(root / MARKETPLACE).get("renames") != base_marketplace.get("renames"):
            raise ReleaseError(
                f"the map 'renames' in {MARKETPLACE} changed; leave it alone, the Release workflow writes it from "
                "RENAMES in scripts/release.py"
            )
        # A base from before the first copy has nothing to keep it equal to.
        if git(root, "ls-tree", base, "--", README_COPY):
            copy = root / README_COPY
            if not copy.is_file() or copy.read_text(encoding="utf-8") != git(root, "show", f"{base}:{README_COPY}"):
                raise ReleaseError(
                    f"{README_COPY} changed; leave it alone, the Release workflow writes it from {README}"
                )
        check_own_entry(root, base, notes)
    check_sources(root, version)
    return version


def check_own_entry(root, base, notes):
    """Fail when a change that needs an entry only has the ones that already waited for a release."""
    start = git(root, "merge-base", base, "HEAD").strip()
    # Without --no-renames a file that moved into docs/ would show only its new path.
    changed = git(root, "diff", "--name-only", "--no-renames", start, "HEAD", "--", *NEEDS_ENTRY).splitlines()
    if not changed:
        return
    waiting = unreleased_notes(git(root, "show", f"{start}:{CHANGELOG}"))
    # Counted and not as a list: entries that only changed places are no new ones.
    if Counter(entry_lines(notes)) == Counter(entry_lines(waiting)):
        listing = "\n".join(f"  {path}" for path in changed)
        raise ReleaseError(
            f"this change needs an entry of its own under '## [Unreleased]' in {CHANGELOG}, "
            f"because it changes:\n{listing}"
        )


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
    if not entry_lines(notes):
        raise ReleaseError(f"nothing to release: '## [Unreleased]' in {CHANGELOG} is empty")

    repository, plugins = read_plugins(root)
    if RELEASED.search(changelog):
        link = f"{repository}/compare/v{old}...v{new}"
    else:
        link = f"{repository}/releases/tag/v{new}"

    section = f"## [Unreleased]\n\n## [{new}] - {date}\n\n{notes}\n\n"
    links = f"[Unreleased]: {repository}/compare/v{new}...HEAD\n[{new}]: {link}"
    changelog = UNRELEASED.sub(lambda _: section, changelog, count=1)
    changelog = UNRELEASED_LINK.sub(lambda _: links, changelog, count=1)
    readme = released_readme((root / README).read_text(encoding="utf-8"), repository, new)

    marketplace = read_json(root / MARKETPLACE)
    # The entries keep their order, a new plugin comes last and one without a directory leaves the list.
    listed = [directory_of(entry["name"], plugins) for entry in marketplace["plugins"]]
    directories = [directory for directory in dict.fromkeys([*listed, *plugins]) if directory in plugins]
    marketplace["plugins"] = [
        {
            "name": plugins[directory]["name"],
            "source": tagged_source(repository, directory, new),
            "description": plugins[directory]["description"],
            "version": new,
            **{key: plugins[directory][key] for key in ENTRY_FIELDS if key in plugins[directory]},
            "category": CATEGORY,
        }
        for directory in directories
    ]
    marketplace["renames"] = RENAMES
    write_json(root / MARKETPLACE, marketplace)
    for path in plugin_manifests(root):
        write_json(path, {**read_json(path), "version": new})
    (root / CHANGELOG).write_text(changelog, encoding="utf-8")
    (root / README_COPY).parent.mkdir(exist_ok=True)
    (root / README_COPY).write_text(readme, encoding="utf-8")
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

    part_parser = commands.add_parser("part", help="name the bump that leads to a version")
    part_parser.add_argument("version", help="the version to reach, such as 1.2.3")

    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            print(f"OK: version {check(args.root, args.base)}")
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
