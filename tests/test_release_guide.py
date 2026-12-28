"""Keeps what the guides say about workflows and releases in step with the workflow files."""

import re
import shlex
import unittest
from pathlib import Path

from test_publishing import WORKFLOWS, parse, workflow

ROOT = Path(__file__).resolve().parent.parent
GUIDES = ("CONTRIBUTING.md", "README.md", "CLAUDE.md")
# A workflow by its path, also in an address of GitHub, or by its bare name. A file of another folder is none.
NAMED = re.compile(r"(?:workflows/([\w.-]+\.ya?ml)|(?<![\w./-])([\w.-]+\.yml))\b")
CODE = re.compile(r"(^[ \t]*```.*?^[ \t]*```)|(`[^`]+`)", re.M | re.S)
COMMAND = re.compile(r"\bgh[ \t]+workflow[ \t]+run(?![\w-])([^`\n]*)")
INPUT_FLAGS = ("-f", "-F", "--field", "--raw-field")
VALUE_FLAGS = (*INPUT_FLAGS, "-r", "--ref", "-R", "--repo")
# The rights with which a workflow changes what people outside see: commits, tags and releases, the site, packages.
PUBLISHING = ("contents", "packages", "pages")


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def words(text):
    return " ".join(text.split())


def section(text, heading):
    """The text below a `##` heading, with its subsections, empty when it is not there."""
    return text.partition(f"\n## {heading}\n")[2].partition("\n## ")[0]


def workflows():
    return {path.name: workflow(path.name) for path in sorted(WORKFLOWS.glob("*.y*ml"))}


def named(text):
    return {path or bare for path, bare in NAMED.findall(text)}


def commands(text):
    """Return what follows each `gh workflow run`, also of a command that is written over two lines."""
    text = re.sub(r"\\\r?\n", " ", text)
    text = CODE.sub(lambda found: found[1] or found[2].replace("\n", " "), text)
    return COMMAND.findall(text)


def arguments(rest):
    """Return the workflow and the names of the inputs that a `gh workflow run` gives."""
    lexer = shlex.shlex(rest, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokens, given, inputs = iter(list(lexer)), None, []
    for token in tokens:
        if set(token) <= set(lexer.punctuation_chars):  # such as && or |, where the command ends
            break
        if not token.startswith("-"):
            given = given or token
            continue
        if token.startswith("--"):
            flag, _, value = token.partition("=")
        else:
            flag, value = token[:2], token[2:]
        if flag in VALUE_FLAGS:
            value = value or next(tokens, "")
            if flag in INPUT_FLAGS:
                inputs.append(value.partition("=")[0])
    return given, inputs


def triggers(flow):
    on = flow["on"]
    return on if isinstance(on, dict) else dict.fromkeys([on] if isinstance(on, str) else on)


def wrong_commands(text, flows):
    """Return what GitHub would refuse of the `gh workflow run` commands of a text."""
    by_name = {flow["name"]: file for file, flow in flows.items() if "name" in flow}
    wrong = []
    for rest in commands(text):
        given, inputs = arguments(rest)
        if given is None and not inputs:  # the command is only mentioned
            continue
        file = by_name.get(given, given)
        if file not in flows:
            wrong.append(f"there is no workflow {given}")
        elif "workflow_dispatch" not in triggers(flows[file]):
            wrong.append(f"{file} cannot be started by hand")
        else:
            known = (triggers(flows[file])["workflow_dispatch"] or {}).get("inputs") or {}
            wrong += [f"{file} has no input {name}" for name in inputs if name not in known]
    return wrong


def can_publish(flow):
    for job in flow["jobs"].values():
        rights = job.get("permissions", flow.get("permissions"))
        # Without any permissions the setting of the repository decides, which may let the job write.
        if rights is None or rights == "write-all":
            return True
        if isinstance(rights, dict) and any(rights.get(name) == "write" for name in PUBLISHING):
            return True
    return False


def unnamed_publishers(guide, flows):
    found = named(section(guide, "Releasing"))
    return sorted(file for file, flow in flows.items() if can_publish(flow) and file not in found)


class GuidesTest(unittest.TestCase):
    def setUp(self):
        self.flows = workflows()

    def test_every_workflow_that_a_guide_names_exists(self):
        self.assertIn("release.yml", named(read("CONTRIBUTING.md")))
        for guide in GUIDES:
            with self.subTest(guide):
                self.assertEqual(sorted(named(read(guide)) - set(self.flows)), [])

    def test_every_start_by_hand_fits_its_workflow(self):
        started = {arguments(rest)[0] for rest in commands(read("CONTRIBUTING.md"))}
        self.assertLessEqual({"release.yml", "pages.yml", "daily.yml"}, started)
        for guide in GUIDES:
            with self.subTest(guide):
                self.assertEqual(wrong_commands(read(guide), self.flows), [])

    def test_releasing_names_every_workflow_that_can_publish(self):
        for file, publishes in (("release.yml", True), ("pages.yml", True), ("ci.yml", False), ("labels.yml", False)):
            with self.subTest(file):
                self.assertEqual(can_publish(self.flows[file]), publishes)
        self.assertEqual(unnamed_publishers(read("CONTRIBUTING.md"), self.flows), [])


class WhatGoesOutTest(unittest.TestCase):
    def setUp(self):
        self.guide = read("CONTRIBUTING.md")
        self.releasing = section(self.guide, "Releasing")

    def test_releasing_begins_with_a_table_of_the_three(self):
        table = self.releasing.strip().partition("\n\n")[0].splitlines()
        self.assertEqual([line.split("|")[1].strip() for line in table[2:]], ["Site", "README on GitHub", "Plugins"])

    def test_it_says_once_that_a_merge_alone_changes_none(self):
        sentence = "A merge into `main` alone changes none of the three."
        self.assertIn(sentence, words(self.releasing))
        self.assertEqual(words(self.guide).count(sentence), 1)

    def test_an_urgent_correction_is_a_patch(self):
        self.assertIn("An urgent correction is a release with `patch`", words(self.releasing))

    def test_labels_count_the_site_and_the_readme(self):
        labels = words(section(self.guide, "Labels"))
        for wanted in ("in a plugin, on the site or in the README", "of only the site or the README is a `patch`"):
            with self.subTest(wanted=wanted):
                self.assertIn(wanted, labels)


class ReaderTest(unittest.TestCase):
    """The tests above are worth nothing when the reader misses what a guide says."""

    FLOWS = {
        "release.yml": parse(
            "name: Release\non:\n  workflow_dispatch:\n    inputs:\n      bump:\n        type: choice\n"
            "permissions:\n  contents: read\njobs:\n  release:\n    permissions:\n      contents: write\n"),
        "site.yml": parse(
            "name: Site\non:\n  workflow_dispatch:\npermissions:\n  pages: write\njobs:\n  deploy:\n    steps:\n"),
        "ci.yml": parse("name: CI\non: [push]\npermissions:\n  contents: read\njobs:\n  test:\n    steps:\n"),
    }

    def test_a_workflow_that_does_not_exist_is_found(self):
        text = (
            "`.github/workflows/gone.yml`, old.yml. [badge](https://github.com/o/r/actions/workflows/lost.yaml) "
            "`.github/dependabot.yml`, `site/compose.yml` and `release.yml`"
        )
        self.assertEqual(named(text), {"gone.yml", "old.yml", "lost.yaml", "release.yml"})
        self.assertEqual(wrong_commands("`gh workflow run gone.yml`", self.FLOWS), ["there is no workflow gone.yml"])

    def test_an_input_that_the_workflow_does_not_have_is_found(self):
        for flag in ("-f ", "-F ", "--field ", "--raw-field ", "--field=", "--raw-field=", "-f", "-F"):
            with self.subTest(flag=flag):
                command = f"```bash\ngh workflow run release.yml {flag}bump=minor {flag}dry=true\n```"
                self.assertEqual(wrong_commands(command, self.FLOWS), ["release.yml has no input dry"])
        self.assertEqual(wrong_commands("`gh workflow run site.yml -f from=main`", self.FLOWS),
                         ["site.yml has no input from"])

    def test_a_command_over_two_lines_is_read_as_one(self):
        for text in (
            "```bash\ngh workflow run release.yml -f bump=minor \\\n  -f dry=true\n```",
            "```bash\ngh workflow run \\\n  release.yml -f dry=true\n```",
            "Start it with `gh workflow run release.yml -f bump=minor\n-f dry=true` by hand.",
            "Start it with `gh workflow\n  run release.yml -f dry=true` by hand.",
        ):
            with self.subTest(text=text):
                self.assertEqual(wrong_commands(text, self.FLOWS), ["release.yml has no input dry"])

    def test_only_the_command_and_its_inputs_are_judged(self):
        for command in (
            "gh workflow run Release -f bump=minor",
            "gh workflow run release.yml --ref main -r main --repo o/r -R o/r --json",
            'gh workflow run -f bump="a minor" release.yml # -f dry=true',
            "gh workflow run site.yml && gh run list -f dry=true",
            "gh workflow run",
        ):
            with self.subTest(command=command):
                self.assertEqual(wrong_commands(f"```bash\n{command}\n```", self.FLOWS), [])

    def test_a_workflow_that_cannot_be_started_by_hand_is_found(self):
        self.assertEqual(wrong_commands("`gh workflow run ci.yml`", self.FLOWS), ["ci.yml cannot be started by hand"])

    def test_the_rights_say_what_can_publish(self):
        for rights, publishes in (
            ("contents: write", True), ("pages: write", True), ("packages: write", True),
            ("contents: read", False), ("issues: write", False), ("pull-requests: write", False),
        ):
            for text in (f"permissions:\n  {rights}\njobs:\n  a:\n    steps:\n",
                         f"permissions:\n  contents: read\njobs:\n  a:\n    permissions:\n      {rights}\n"):
                with self.subTest(text=text):
                    self.assertEqual(can_publish(parse(text)), publishes)
        for text, publishes in (
            ("permissions: write-all\njobs:\n  a:\n    steps:\n", True),
            ("permissions: read-all\njobs:\n  a:\n    steps:\n", False),
            ("jobs:\n  a:\n    steps:\n", True),
            # A job with rights of its own does not get those of the workflow.
            ("permissions:\n  contents: write\njobs:\n  a:\n    permissions:\n      contents: read\n", False),
        ):
            with self.subTest(text=text):
                self.assertEqual(can_publish(parse(text)), publishes)

    def test_a_publishing_workflow_that_releasing_leaves_out_is_found(self):
        guide = "# Guide\n\n## Releasing\n\n`release.yml`\n\n### The site\n\n`ci.yml`\n\n## Other\n\n`site.yml`\n"
        self.assertEqual(unnamed_publishers(guide, self.FLOWS), ["site.yml"])
        self.assertEqual(unnamed_publishers(guide.replace("`ci.yml`", "`site.yml`"), self.FLOWS), [])
        self.assertEqual(unnamed_publishers("# Guide\n", self.FLOWS), ["release.yml", "site.yml"])


if __name__ == "__main__":
    unittest.main()
