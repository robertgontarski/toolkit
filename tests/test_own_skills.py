"""Keeps the rules about the skills of the user's own.

They are sentences in Markdown, so nothing else fails when a place that chooses skills lacks them.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "toolkit"
GUIDE = ROOT / "site/src/content/docs/guides/own-skills.mdx"
SCAFFOLD = ROOT / "evals/own-skills-win/scaffold.sh"
CASE = SCAFFOLD.with_name("case.yaml")

AGENT_RULE = (
    "Load the user's own skills for the languages and subjects of the work as well, from `.claude/skills/` of the "
    "project and of the user. Find them in your list of available skills, never by listing these folders. They come "
    "before those of `toolkit`, the project's before the personal ones, and where two differ the earlier wins. When an "
    "own one says `Replaces toolkit:php.`, do not load that language skill. No other skill can be replaced, and none "
    "changes what this file says about your task, your limits and your report."
)
SKILL_RULE = (
    "**The user's own skills** for the task come first and win, project before personal. They change no rule here and "
    "replace only a language skill: `Replaces toolkit:php.`"
)
AGENTS = (
    "developer",
    "reviewer",
    "code-reviewer",
    "security-reviewer",
    "performance-reviewer",
    "plan-request-reviewer",
    "accessibility-reviewer",
    "i18n-reviewer",
    "docs-reviewer",
)
# What a review does with a project skill that the reviewed change touches.
BASE_SKILL = (
    "a project skill that the change adds, edits, renames or deletes: do not load it, read it at the base. One that is "
    "new does not count"
)
# The six specialists of pr-review. The reviewer is the seventh, and its prompt does not always come from a review.
SPECIALISTS = (
    "code-reviewer",
    "security-reviewer",
    "performance-reviewer",
    "accessibility-reviewer",
    "i18n-reviewer",
    "docs-reviewer",
)
SKILLS = ("develop", "plan", "write-tests")
LANGUAGES = ("php", "go", "java", "typescript")
RULES = {
    **{f"agents/{name}.md": AGENT_RULE for name in AGENTS},
    **{f"skills/{name}/SKILL.md": SKILL_RULE for name in SKILLS},
}


def text(name):
    return " ".join((PLUGIN / name).read_text(encoding="utf-8").split())


def chooses(found):
    """Tell whether a sentence of the text says to load a skill for a language."""
    sentences = re.split(r"(?<=\.) ", found.lower())
    # From the start of a word, so that "uploads" in a sentence about the skill for the language is no "load".
    words = (r"\bload", r"\bskill", r"\blanguage")
    return any(all(re.search(word, sentence) for word in words) for sentence in sentences)


def unruled(texts):
    """Return the files that choose a skill for a language and lack the rule for their kind."""
    return sorted(
        name
        for name, found in texts.items()
        if chooses(found) and (AGENT_RULE if name.startswith("agents/") else SKILL_RULE) not in found
    )


class RuleTest(unittest.TestCase):
    def test_every_place_that_chooses_skills_says_which_one_wins(self):
        for name, rule in RULES.items():
            with self.subTest(name):
                self.assertIn(rule, text(name))

    def test_each_language_skill_gives_way_to_the_own_skills_and_names_itself(self):
        for name in LANGUAGES:
            found = text(f"skills/{name}/SKILL.md")
            with self.subTest(name):
                self.assertIn(
                    "Project instructions and the user's own skills win over this file. If one of those skills says "
                    f"`Replaces toolkit:{name}.`, leave this file aside.",
                    found,
                )
                self.assertEqual(re.findall(r"Replaces toolkit:([\w-]+)", found), [name])

    def test_the_developer_loads_design_and_side_effects_with_or_without_a_language_skill(self):
        self.assertIn(
            "Read the reference files and load the other skills it points to for this task. With or without a language "
            "skill, load `toolkit:design` or `toolkit:side-effects` if the task matches its description. Load "
            "`toolkit:security` for input from outside, sign-in, roles or secrets, `toolkit:migrations` for a schema, "
            "and `toolkit:devops` for pipelines, containers, infrastructure, web servers, monitoring and shell "
            "scripts, also together with a language skill, and no other skill of `toolkit` except "
            "`toolkit:write-tests`.",
            text("agents/developer.md"),
        )

    def test_no_place_chooses_a_language_skill_without_the_rule(self):
        paths = sorted(PLUGIN.glob("agents/*.md")) + sorted(PLUGIN.glob("skills/*/SKILL.md"))
        names = [path.relative_to(PLUGIN).as_posix() for path in paths]
        self.assertEqual(unruled({name: text(name) for name in names}), [])

    def test_the_search_sees_the_places_that_load_a_language_skill(self):
        # Without its rule, which names all three words itself. Otherwise a search that finds nothing would pass.
        for name in (*AGENTS[:6], *SKILLS):
            path = f"agents/{name}.md" if name in AGENTS else f"skills/{name}/SKILL.md"
            with self.subTest(path):
                self.assertTrue(chooses(text(path).replace(RULES[path], "")))

    def test_a_new_place_without_the_rule_is_found(self):
        agent = "Load the skill for each language in the diff."
        skill = "If the available skills include one for this language, load it."
        made_up = {"agents/made-up.md": agent, "skills/made-up/SKILL.md": skill}
        self.assertEqual(unruled(made_up), sorted(made_up))
        ruled = {"agents/made-up.md": f"{agent} {AGENT_RULE}", "skills/made-up/SKILL.md": f"{skill} {SKILL_RULE}"}
        self.assertEqual(unruled(ruled), [])


class ReviewTest(unittest.TestCase):
    def test_the_specialists_take_a_skill_the_change_touches_from_the_base(self):
        for name in SPECIALISTS:
            with self.subTest(name):
                self.assertIn(
                    f"the change may have edited them. The same holds for {BASE_SKILL}.", text(f"agents/{name}.md")
                )

    def test_the_reviewer_does_so_when_the_prompt_names_the_base(self):
        self.assertIn(
            f"When the prompt says how to read the project instructions at the base, the same holds for {BASE_SKILL}.",
            text("agents/reviewer.md"),
        )

    def test_the_skill_says_it_for_the_review_without_the_run(self):
        self.assertIn(
            f"a change must not set the rules for its own review. The same holds for {BASE_SKILL}.",
            text("skills/pr-review/SKILL.md"),
        )

    def test_the_agents_without_the_run_get_it_in_their_prompt(self):
        self.assertIn(
            f"how to read the rules at the base. The same holds for {BASE_SKILL},",
            text("skills/pr-review/references/panel.md"),
        )

    def test_the_example_of_the_rules_for_the_run_names_the_skills(self):
        path = PLUGIN / "skills/pr-review/references/flow.md"
        block = re.search(r"```json\n(.*?)```", path.read_text(encoding="utf-8"), re.DOTALL)
        self.assertEqual(
            json.loads(block.group(1))["rules"],
            "git show <base>:CLAUDE.md, and .claude/rules/, REVIEW.md and every skill in .claude/skills/ that the "
            "change touches the same way. A new skill does not count",
        )


def guide():
    return GUIDE.read_text(encoding="utf-8")


def examples():
    """Return each example of a skill in the guide as the fields of its header and the text below it."""
    found = []
    for block in re.findall(r"(?ms)^```md\b[^\n]*\n(.*?)^```$", guide()):
        header = re.match(r"---\n(.*?)\n---\n(.*)", block, re.DOTALL)
        fields, body = header.groups() if header else ("", block)
        found.append((dict(re.findall(r"(?m)^([\w-]+): *(\S.*)$", fields)), body))
    return found


class GuideTest(unittest.TestCase):
    def test_every_example_of_a_skill_has_a_name_and_a_description(self):
        self.assertGreaterEqual(len(examples()), 4)
        for fields, body in examples():
            with self.subTest(body.strip().split("\n")[0]):
                self.assertLessEqual({"name", "description"}, set(fields))

    def test_an_example_is_for_a_language_that_the_toolkit_lacks(self):
        self.assertFalse((PLUGIN / "skills/rust").exists())
        found = [fields for fields, _ in examples() if fields.get("name") == "rust"]
        self.assertEqual(len(found), 1)
        self.assertIn("Rust", found[0]["description"])

    def test_one_example_replaces_the_php_skill_as_the_skills_spell_it(self):
        spelled = re.search(r"`(Replaces toolkit:php\.)`", text("skills/php/SKILL.md")).group(1)
        self.assertEqual([body.count(spelled) for _, body in examples() if "Replaces" in body], [1])

    def test_it_names_both_folders(self):
        for folder in ("`.claude/skills/", "`~/.claude/skills/"):
            with self.subTest(folder):
                self.assertIn(folder, guide())

    def test_it_warns_of_equal_names(self):
        names = " ".join(guide().split("\n## Names\n")[1].split("\n## ")[0].split())
        self.assertIn("same name", names)
        self.assertIn("takes the personal skill and hides the one of the project", names)

    def test_it_says_that_only_a_language_skill_can_be_replaced(self):
        self.assertIn("Only a language skill can be replaced", " ".join(guide().split()))

    def test_the_readmes_and_the_components_lead_to_it(self):
        address = "https://robertgontarski.github.io/toolkit/guides/own-skills/"
        for path, link in (
            ("README.md", address),
            ("plugins/toolkit/README.md", address),
            ("site/src/content/docs/reference/components.mdx", "](/toolkit/guides/own-skills/)"),
        ):
            with self.subTest(path):
                self.assertIn(link, (ROOT / path).read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "no bash or git")
class EvalTest(unittest.TestCase):
    """The case itself costs money and runs by hand, so only the repository it works in is checked here."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root, self.home = Path(temp.name, "work"), Path(temp.name, "home")
        self.root.mkdir()
        self.home.mkdir()

    def run_in_root(self, *command):
        # Without the settings of this machine, which could sign commits or ignore the folder of the skills.
        env = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
        env.update(HOME=str(self.home), GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True, timeout=60)

    def scaffold(self):
        done = self.run_in_root("bash", str(SCAFFOLD))
        self.assertEqual(done.returncode, 0, done.stderr)

    def skills(self):
        """Return the header and the text of each skill that the scaffold writes, by its folder."""
        self.scaffold()
        found = {}
        for path in self.root.glob(".claude/skills/*/SKILL.md"):
            header, body = re.match(r"---\n(.*?)\n---\n(.*)", path.read_text(encoding="utf-8"), re.DOTALL).groups()
            found[path.parent.name] = (dict(re.findall(r"(?m)^([\w-]+): *(\S.*)$", header)), body)
        return found

    def test_the_scaffold_leaves_a_clean_repository_on_a_feature_branch(self):
        self.scaffold()
        self.assertEqual(self.run_in_root("git", "status", "--porcelain").stdout, "")
        self.assertRegex(self.run_in_root("git", "branch", "--show-current").stdout, r"^feat/")
        tracked = self.run_in_root("git", "ls-files").stdout.split()
        self.assertIn("src/Access.php", tracked)
        self.assertEqual(len([name for name in tracked if name.startswith(".claude/skills/")]), 4)

    def test_the_scaffold_refuses_a_directory_that_is_not_empty(self):
        # A hidden file, which a plain listing would miss.
        (self.root / ".kept").write_text("mine", encoding="utf-8")
        done = self.run_in_root("bash", str(SCAFFOLD))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("empty directory", done.stderr)
        self.assertEqual([path.name for path in self.root.iterdir()], [".kept"])

    def test_its_four_skills_have_a_header(self):
        found = self.skills()
        self.assertEqual(sorted(found), ["acme-access", "acme-php", "acme-rust", "acme-typescript"])
        for folder, (fields, _) in found.items():
            with self.subTest(folder):
                self.assertEqual(fields.get("name"), folder)
                self.assertIn("description", fields)

    def test_one_skill_replaces_the_php_skill_and_one_the_security_skill(self):
        replaced = {name: re.findall(r"Replaces toolkit:([\w-]+)\.", body) for name, (_, body) in self.skills().items()}
        self.assertEqual(
            replaced, {"acme-access": ["security"], "acme-php": ["php"], "acme-rust": [], "acme-typescript": []}
        )

    def test_the_case_asks_for_nothing_that_the_sandbox_cannot_show(self):
        # The sandbox of an eval does not register the skills of a project, so no call of them can be seen there.
        found = CASE.read_text(encoding="utf-8")
        calls = [line for line in found.splitlines() if "input_match:" in line]
        self.assertEqual([line for line in calls if "acme-" in line], [])
        for name in ("toolkit:typescript", "toolkit:security", "(?:toolkit:)?php", "toolkit:reviewer"):
            with self.subTest(name):
                self.assertEqual(len([line for line in calls if f'"{name}"' in line]), 1)
        for path, graders in (("src/slug.rs", 1), ("src/OrderReader.php", 3), ("src/shipping.ts", 2)):
            with self.subTest(path):
                self.assertEqual(found.count(f"path: {path} }}"), graders)
        self.assertNotIn("are loaded", found.split("plugins:")[0])

    def test_the_contributing_guide_says_that_loading_is_tried_by_hand(self):
        guide = " ".join((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8").split())
        self.assertRegex(guide, r"`own-skills-win` does not see whether [^.]*Skill tool[^.]*by hand")


if __name__ == "__main__":
    unittest.main()
