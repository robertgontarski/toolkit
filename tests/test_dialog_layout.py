"""Keeps the layout of the dialogs: every part of a question stands under a line with its label.

A dialog shows plain text, so the lines are the only thing that sets one part apart from the next.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"))
import session  # noqa: E402
from test_gates import ASKING, GATES, PLUGIN, text  # noqa: E402

WIDTH = 26  # characters
RULE = (
    "Several parts in a question: each under `── Label ──`, filled with `─` to 26 characters, after an empty line, "
    "items with `•`, no Markdown outside exact texts. One or two sentences stay plain."
)
BOLD_RULE = RULE.replace("Several parts in a question:", "**Several parts in a question:**")
TEMPLATES = {
    "skills/plan/references/brief.md": ("Goal", "For whom", "In scope", "Out of scope", "Criteria", "Assumptions"),
    "skills/develop/references/start.md": (
        "Kind",
        "Will change",
        "Interfaces",
        "Not mine",
        "Tests",
        "Checks",
        "Assumptions",
    ),
    "skills/tour/references/place.md": ("Where", "What it does", "If it is wrong", "Why so"),
}


def block(name):
    """The lines of the only code block that holds labels."""
    raw = (PLUGIN / name).read_text(encoding="utf-8")
    found = [part for part in re.findall(r"^ *```\n(.*?)^ *```$", raw, re.M | re.S) if "── " in part]
    if len(found) != 1:
        raise AssertionError(f"{name}: {len(found)} blocks with labels")
    return [line.strip() for line in found[0].splitlines()]


def labels(lines):
    return tuple(re.sub(r"^── | ─+$", "", line) for line in lines if line.startswith("──"))


class RuleTest(unittest.TestCase):
    def test_every_asking_skill_holds_it_before_the_way_without_dialogs(self):
        for skill in (*ASKING, "agents-md"):
            with self.subTest(skill):
                found = text(f"skills/{skill}/SKILL.md")
                self.assertRegex(found, re.escape(BOLD_RULE) + " (Without the tool|Where the tool does not exist)")

    def test_the_session_holds_it_without_bold_signs(self):
        gates = [gate for _, gate in session.GATES]
        self.assertTrue(gates[1].endswith("`toolkit: start, mode`. " + RULE), gates[1])
        self.assertNotIn("**", " ".join(gates))

    def test_a_long_text_is_still_printed_before_the_question(self):
        self.assertIn("(over 1,800 characters: before it)", text("skills/pr-review/SKILL.md"))
        self.assertIn("or printed whole before it when it is over 1,800 characters", session.GATES[0][1])


class TemplateTest(unittest.TestCase):
    def test_every_part_has_its_line(self):
        for name, expected in TEMPLATES.items():
            with self.subTest(name):
                lines = block(name)
                self.assertEqual(labels(lines), expected)
                self.assertNotIn("**", "\n".join(lines))
                for number, line in enumerate(lines):
                    if line.startswith("──"):
                        self.assertEqual(len(line), WIDTH, line)
                        self.assertRegex(line, r"^── \S.* ─+$")
                        self.assertGreater(number, 0, line)
                        self.assertEqual(lines[number - 1], "", line)

    def test_the_skill_names_every_part_and_the_file(self):
        # So no part is lost when the file is not read.
        for name, expected in TEMPLATES.items():
            skill = name.split("/references/")[0] + "/SKILL.md"
            with self.subTest(skill):
                found = text(skill)
                self.assertIn("${CLAUDE_SKILL_DIR}/references/" + Path(name).name, found)
                self.assertIn(", ".join(f"`{label}`" for label in expected), found)
                self.assertIn(name, GATES)

    def test_migration(self):
        lines = block("skills/migrations/SKILL.md")
        self.assertEqual(labels(lines), ("Change", "Releases", "Table", "Locks", "Back"))
        self.assertNotIn("**", "\n".join(lines))
        for number, line in enumerate(lines):
            if number and line.startswith("──"):
                self.assertEqual(lines[number - 1], "", line)
        self.assertIn("lines filled with `─` to 26 characters:", text("skills/migrations/SKILL.md"))

    def test_the_cause_of_a_bug_is_a_part(self):
        self.assertIn("as a part `Cause`", text("skills/develop/references/bug.md"))


if __name__ == "__main__":
    unittest.main()
