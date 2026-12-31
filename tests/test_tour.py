"""Keeps two promises of the skill tour that test_gates.py cannot see: a short description, because Claude Code cuts
a long list of skills, and no tool that writes, because a tour changes nothing.
"""

import re
import unittest
from pathlib import Path

from test_plugin import frontmatter

TOUR = Path(__file__).resolve().parent.parent / "plugins/toolkit/skills/tour"
DESCRIPTION_LIMIT = 350  # characters, stricter than the limit of the other skills


class TourTest(unittest.TestCase):
    def test_the_description_is_short(self):
        self.assertLessEqual(len(frontmatter(TOUR / "SKILL.md")["description"]), DESCRIPTION_LIMIT)

    def test_the_description_leads_to_the_skills_next_to_it(self):
        description = frontmatter(TOUR / "SKILL.md")["description"]
        for part in ("Use when", "Not for", "/toolkit:explain", "/toolkit:pr-review"):
            with self.subTest(part):
                self.assertIn(part, description)

    def test_the_skill_names_no_tool_that_writes(self):
        files = sorted(TOUR.rglob("*.md"))
        self.assertEqual([path.name for path in files], ["SKILL.md", "place.md"])
        for path in files:
            with self.subTest(path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), re.compile(r"\b(Edit|Write|NotebookEdit)\b"))


if __name__ == "__main__":
    unittest.main()
