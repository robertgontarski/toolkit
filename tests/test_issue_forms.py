"""The forms GitHub shows for a new issue."""

import re
import unittest
from pathlib import Path

from test_publishing import parse

ROOT = Path(__file__).resolve().parent.parent
FORMS = ROOT / ".github/ISSUE_TEMPLATE"
CHOOSE = "https://github.com/robertgontarski/toolkit/issues/new/choose"
LABELS = {"idea.yml": "enhancement", "bug.yml": "bug"}
FIELD_TYPES = {"checkboxes", "dropdown", "input", "textarea"}
TEXT = re.compile(r"\s*(?:- )?(?:name|description|about|label|placeholder|url):(.*)")
SWITCH = re.compile(r"\s*(?:required|blank_issues_enabled):(.*)")


def read(name):
    return (FORMS / name).read_text(encoding="utf-8")


def fields(form):
    """Return what people fill in, by id. Markdown is only shown."""
    return {field["id"]: field for field in form["body"] if field["type"] != "markdown"}


def wrongly_quoted(text):
    """Return the lines whose value `parse` accepts, but GitHub may refuse or read as another type."""
    wrong = []
    for line in text.splitlines():
        words, switch = TEXT.fullmatch(line), SWITCH.fullmatch(line)
        if words and not re.fullmatch(r' (?:"[^"\\]+"|\|)', words.group(1)):
            wrong.append(line)
        if switch and switch.group(1) not in (" true", " false"):
            wrong.append(line)
    return wrong


class FormsTest(unittest.TestCase):
    def test_there_are_two_forms_and_the_settings(self):
        self.assertEqual({path.name for path in FORMS.iterdir()}, {*LABELS, "config.yml"})

    def test_each_form_has_a_name_a_description_and_its_label(self):
        for name, label in LABELS.items():
            with self.subTest(form=name):
                form = parse(read(name))
                self.assertEqual(set(form), {"name", "description", "labels", "body"})
                self.assertTrue(form["name"])
                self.assertTrue(form["description"])
                self.assertEqual(form["labels"], [label])

    def test_every_field_can_be_shown(self):
        for name in LABELS:
            with self.subTest(form=name):
                body = [field for field in parse(read(name))["body"] if field["type"] != "markdown"]
                self.assertTrue(body)
                for field in body:
                    self.assertIn(field["type"], FIELD_TYPES)
                    self.assertLessEqual(set(field), {"type", "id", "attributes", "validations"})
                    self.assertLessEqual(set(field["attributes"]), {"label", "description", "placeholder"})
                    self.assertTrue(field["attributes"]["label"])
                for values in ([field["id"] for field in body], [field["attributes"]["label"] for field in body]):
                    self.assertEqual(len(values), len(set(values)))

    def test_what_has_to_be_filled_in(self):
        expected = {
            "idea.yml": {"problem": "true", "outcome": "true", "today": "false"},
            "bug.yml": {"description": "true", "steps": "true", "setup": "true"},
        }
        for name, required in expected.items():
            with self.subTest(form=name):
                found = fields(parse(read(name)))
                self.assertEqual({key: field["validations"]["required"] for key, field in found.items()}, required)

    def test_the_bug_form_asks_for_the_setup_and_to_remove_what_is_private(self):
        text = read("bug.yml")
        for wanted in ("/toolkit:doctor", "claude --version", "claude plugin list", "paths, host names and secrets"):
            self.assertIn(wanted, text)

    def test_there_is_no_blank_issue(self):
        self.assertEqual(parse(read("config.yml"))["blank_issues_enabled"], "false")

    def test_the_only_link_leads_to_the_private_report(self):
        links = parse(read("config.yml"))["contact_links"]
        self.assertEqual(len(links), 1)
        self.assertEqual(set(links[0]), {"name", "url", "about"})
        self.assertTrue(links[0]["name"])
        self.assertTrue(links[0]["about"])
        security = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\((https://[^)]+/advisories/new)\)", security), [links[0]["url"]])

    def test_the_values_are_quoted(self):
        for name in (*LABELS, "config.yml"):
            with self.subTest(file=name):
                self.assertEqual(wrongly_quoted(read(name)), [])

    def test_a_wrongly_quoted_value_is_found(self):
        for line in (
            "name: Idea",
            "  - name: Idea",
            "about: `x` first",
            "label: 'one'",
            'label: "a "b" c"',
            'description: "a \\d"',
            'placeholder: ""',
            "url:",
            'required: "true"',
            "blank_issues_enabled: no",
        ):
            with self.subTest(line=line):
                self.assertEqual(wrongly_quoted(line), [line])
        self.assertEqual(wrongly_quoted('- name: "a: `b`"\ndescription: |\nrequired: true\nid: x'), [])


def first_section(text):
    """Return the heading and the text of the first `##` section, with every line break as a space."""
    heading, _, body = re.split(r"^## ", text, flags=re.MULTILINE)[1].partition("\n")
    return heading, " ".join(body.split())


class GuideTest(unittest.TestCase):
    def setUp(self):
        self.guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    def test_the_first_section_leads_to_the_forms_and_the_private_report(self):
        heading, body = first_section(self.guide)
        self.assertEqual(heading, "Ideas and bugs")
        self.assertIn(f"]({CHOOSE})", body)
        self.assertIn("](SECURITY.md)", body)

    def test_the_first_section_says_who_changes_the_code(self):
        _, body = first_section(self.guide)
        for sentence in ("Pull requests from outside are not accepted.", "Only the maintainer merges into `main`."):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, body)

    def test_a_sentence_is_found_across_a_line_break_and_only_in_the_first_section(self):
        text = "# Guide\n\n## One\n\nOnly the\nmaintainer merges.\n\n### More\n\nx\n\n## Two\n\nLater.\n"
        self.assertEqual(first_section(text), ("One", "Only the maintainer merges. ### More x"))

    def test_the_readme_leads_to_the_forms(self):
        self.assertIn(f"]({CHOOSE})", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
