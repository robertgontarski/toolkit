"""Keeps the section about creating an issue complete, and its example one that the hook lets through after a yes."""

import re
import shlex
import unittest
from pathlib import Path

from test_approvals import HookCase

ROOT = Path(__file__).resolve().parent.parent
HEADING = "Creating an issue"
REQUEST = "gh api repos/robertgontarski/toolkit/issues -f "
QUESTION = "Send POST repos/robertgontarski/toolkit/issues?"
CHECK = "gh api repos/robertgontarski/toolkit/issues/<number> --jq "
MILESTONES = (
    "gh api 'repos/robertgontarski/toolkit/milestones?state=open' --jq '.[] | [.number, .title, .due_on] | @tsv'"
)
IDS = "gh api graphql -f query="


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def section():
    """The text of the section in CONTRIBUTING.md, empty when it is not there."""
    found = re.search(rf"^## {HEADING}\n(.*?)(?=^## |\Z)", read("CONTRIBUTING.md"), re.MULTILINE | re.DOTALL)
    return found[1] if found else ""


def words(text):
    return " ".join(text.split())


def block(start):
    """The only command or text in a code block of the section that begins like this."""
    blocks = re.findall(r"^```\w*\n(.*?)^```$", section(), re.MULTILINE | re.DOTALL)
    found = [one for one in blocks if one.startswith(start)]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} code blocks of the section begin with {start!r}")
    return found[0].rstrip("\n")


class SectionTest(unittest.TestCase):
    def says(self, *sentences):
        text = words(section())
        for sentence in sentences:
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, text)

    def test_it_is_for_the_maintainer(self):
        self.says(
            "This section is for the maintainer. Everybody else uses the "
            "[forms](https://github.com/robertgontarski/toolkit/issues/new/choose)."
        )

    def test_the_title(self):
        self.says("The title is a short sentence in the imperative without a prefix such as `feat:`")

    def test_the_text_begins_with_the_problem_and_says_what_should_happen(self):
        self.says(
            "The text begins with the problem in one or two sentences, without a heading.",
            "Then comes `**What should happen**` with a list of results somebody can see, not of steps or files.",
        )

    def test_questions_to_find_out_are_optional(self):
        self.says("`**To find out first**` with questions is optional")

    def test_the_text_is_english_and_holds_nothing_private(self):
        self.says("Write in English and put nothing private in it, because everybody can read the issue.")

    def test_the_four_kinds_of_label(self):
        self.says(
            "The label says the kind of change: `enhancement`, `bug`, `documentation` or `maintenance`, as the table "
            "under [Labels](#labels) says."
        )

    def test_an_issue_gets_no_label_for_a_version(self):
        self.says("An issue gets no `patch`, `minor` or `major`.")

    def test_what_each_type_means(self):
        self.says(
            "The type says what it is for users",
            "| `Bug` | something does not work as described |",
            "| `Feature` | something new they can use or read |",
            "| `Task` | everything else, such as small adjustments, upkeep and internal documentation |",
        )

    def test_what_each_priority_means(self):
        self.says(
            "Priority goes by the effect on users",
            "| `Urgent` | a released plugin is broken, unsafe or lets something past a gate, so it goes before "
            "everything else |",
            "| `High` | the main reason for its milestone |",
            "| `Medium` | the normal case |",
            "| `Low` | nice to have, the first to move to a later milestone |",
        )

    def test_what_each_effort_means(self):
        self.says(
            "Effort goes by the size of the change, never in hours",
            "| `Low` | one place, one pull request, no open question |",
            "| `Medium` | several files or components, still one pull request |",
            "| `High` | a new component, something to find out first, or several pull requests |",
        )

    def test_when_the_dates_are_set(self):
        self.says(
            "Start date is the day work begins, so a new issue has one only when work starts at once.",
            "Target date only with a real deadline or when the milestone has a due date.",
            "Otherwise both stay empty.",
        )

    def test_the_milestone(self):
        self.says("The milestone is the version the issue is meant for, and none when that is undecided.")

    def test_the_assignee(self):
        self.says("The assignee is always the maintainer, `robertgontarski`.")

    def test_text_and_settings_stand_in_one_question(self):
        self.says(
            "Show the text and all settings in one question before you send the request.",
            "The first option creates the issue, the last one talks it through.",
            "After a yes the hook `confirm` lets the request through without a second question.",
            "A text too long for a dialog is printed whole before the question",
            "and the hook may then ask once more.",
        )

    def test_the_header_and_the_names_of_the_settings_stay_in_english(self):
        self.says(
            "The header, the first line and the names of the settings, such as `Type`, `field_id` and `value`, stay in "
            "English in every language.",
            "Translate the header or a name, or leave `POST` or the address out of the first line, and the hook asks a "
            "second time.",
        )

    def test_the_four_ids(self):
        self.says(
            "| Priority | `52061394` |",
            "| Start date | `52061395` |",
            "| Target date | `52061396` |",
            "| Effort | `52061397` |",
        )

    def test_both_look_ups(self):
        self.says("GitHub takes the milestone by its number, not its title, and each field by its id")
        self.says(
            MILESTONES,
            IDS + "'{repository(owner:\"robertgontarski\",name:\"toolkit\"){issueFields(first:20){nodes{ "
            "... on IssueFieldSingleSelect{name fullDatabaseId} ... on IssueFieldDate{name fullDatabaseId}}}}}'",
        )

    def test_the_request_has_every_setting(self):
        args = shlex.split(block(REQUEST).replace("\\\n", " "))
        given = [(flag, value) for flag, value in zip(args, args[1:]) if flag in ("-f", "-F")]
        self.assertEqual([value.partition("=")[0] for _, value in given[:2]], ["title", "body"])
        # `-F` sends a number, which GitHub asks for in `milestone` and `field_id`.
        self.assertEqual(
            given[2:],
            [
                ("-f", "type=Task"),
                ("-f", "labels[]=documentation"),
                ("-f", "assignees[]=robertgontarski"),
                ("-F", "milestone=2"),
                ("-F", "issue_field_values[][field_id]=52061394"),
                ("-f", "issue_field_values[][value]=Medium"),
                ("-F", "issue_field_values[][field_id]=52061397"),
                ("-f", "issue_field_values[][value]=Low"),
                ("-F", "issue_field_values[][field_id]=52061396"),
                ("-f", "issue_field_values[][value]=2026-12-29"),
            ],
        )

    def test_the_text_of_the_request_is_in_a_file_outside_the_repository(self):
        self.says("Write the text to a file outside the repository")

    def test_the_pairs_keep_their_order_and_what_is_empty_is_left_out(self):
        self.says(
            "The example has a Target date because milestone 2, 0.11.0, is due on that day.",
            "a field without one has no pair",
            "The pairs must keep their order.",
            "Without a milestone leave `-F milestone=2` out.",
        )

    def test_the_check_of_the_result(self):
        self.says(
            CHECK + "'{title, type: .type.name, labels: [.labels[].name], milestone: .milestone.title, "
            "assignees: [.assignees[].login], fields: (.issue_field_values | map({(.issue_field_name): "
            "(.single_select_option.name // .value)}) | add)}'",
            "Compare every line with the approved value.",
            "The hook misses a setting that the request leaves out, two field values that are swapped and a value that "
            "was approved for another field",
            "GitHub drops a setting without an error when the rights are missing.",
        )

    def test_after_an_unclear_error(self):
        self.says(
            "After a timeout or an answer that cannot be read the issue may exist.",
            "Look for its title with `gh issue list --state all --limit 5` before you send the request again.",
        )

    def test_the_correction_of_a_setting(self):
        self.says(
            "Ask about a correction in a question of its own.",
            "`gh issue edit <number>` takes `--type`, `--add-label`, `--milestone` with the title and "
            "`--add-assignee`.",
            "gh api -X POST repos/robertgontarski/toolkit/issues/<number>/issue-field-values",
            "adds or overwrites a field and keeps the others",
        )

    def test_how_a_setting_is_taken_off(self):
        self.says(
            "`--remove-label`, `--remove-milestone` and `--remove-assignee` take off a label, the milestone and an "
            "assignee.",
            "gh api -X DELETE repos/robertgontarski/toolkit/issues/<number>/issue-field-values/52061395",
        )

    def test_what_replaces_or_clears_all_fields(self):
        self.says(
            "`PUT` at that address replaces all fields with the ones it gets, and a `POST` with an empty list clears "
            "them all."
        )

    def test_claude_md_leads_to_the_section(self):
        self.assertIn(
            f'Create an issue as "{HEADING}" in `CONTRIBUTING.md` says, with text and all settings in one question.',
            words(read("CLAUDE.md")),
        )
        self.assertIn(f"\n## {HEADING}\n", read("CONTRIBUTING.md"))


class ExampleTest(HookCase):
    """The example dialog and request of the section, judged by the real hook."""

    only = ("confirm",)

    def example(self):
        """Return the dialog and the request, which gets the text of the dialog in a file."""
        said, question = words(section()), block(QUESTION)
        header = re.search(r"The header is `([^`]+)`", said)
        options = re.search(r"the options are `([^`]+)`, `([^`]+)` and `([^`]+)`", said)
        text = re.search(r"^── Text ─+\n(.*?)\n\n── ", question, re.MULTILINE | re.DOTALL)
        self.assertTrue(header and options and text, "the section lacks the header, the options or the part `Text`")
        path = self.write("issue.md", f"{text[1]}\n")
        request = block(REQUEST).replace("<file>", shlex.quote(str(path)))
        return {"header": header[1], "question": question, "options": options.groups()}, request

    def test_after_the_dialog_the_request_passes(self):
        dialog, request = self.example()
        self.check_answers([(dialog, request, "allow")])

    def test_without_the_dialog_the_hook_asks(self):
        _, request = self.example()
        self.check({request: "ask"})

    def test_a_value_that_is_not_in_the_dialog_is_asked_about(self):
        dialog, request = self.example()
        changes = [
            ("[value]=Low", "[value]=High"),
            ("type=Task", "type=Bug"),
            ("labels[]=documentation", "labels[]=bug"),
            ("milestone=2", "milestone=3"),
            ("[value]=2026-12-29", "[value]=2026-12-30"),
        ]
        for old, new in changes:
            self.assertEqual(request.count(old), 1, old)
        self.check_answers([(dialog, request.replace(old, new), "ask") for old, new in changes])

    def test_a_translated_header_or_name_or_a_first_line_without_post_is_asked_about(self):
        dialog, request = self.example()
        rows = [({**dialog, "header": "Wysłać?"}, request, "ask")]
        for old, new in (("• Type:", "• Typ:"), (", value Low", ", wartość Low"), ("Send POST ", "Send ")):
            self.assertEqual(dialog["question"].count(old), 1, old)
            rows.append(({**dialog, "question": dialog["question"].replace(old, new)}, request, "ask"))
        self.check_answers(rows)

    def test_the_look_ups_and_the_check_only_read(self):
        self.check({block(MILESTONES): None, block(CHECK): None})


if __name__ == "__main__":
    unittest.main()
