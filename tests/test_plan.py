"""Tests of the plan parser: what it reads, what it accepts from hands other than ours, and what it reports."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"
sys.path.insert(0, str(SCRIPTS))
import plan as plans  # noqa: E402

PLAN = """\
# Plan: Limit requests per IP
Branch: feature/rate-limit
Base: 1a2b3c4

## Goal
One client can no longer slow the API down for the others.

## Acceptance criteria
- A1: The 101st request from one IP within a minute gets 429.
- A2: Another IP still gets an answer.

## Out of scope
- A limit shared by several instances

## Steps
- [x] 1. Count requests per IP
  - files: `src/limit.js` (new), `test/limit.test.js` (new)
  - check: `node --test test/limit.test.js`
  - covers: A2
  - Follow the shape of `src/users.js`.
- [ ] 2. Answer 429 before routing
  - files: `src/server.js`, `src/limit.js`
  - check: `node --test test/server.test.js`
  - check: `npm run lint`
  - covers: A1
- [ ] 3. Raise the limit for the monitoring
  - manual: needs access to the production proxy
- [ ] 4. Describe the limit
  - files: `docs/`
  - check: `npm run docs`

## Checks
- `npm test`

## Notes
"""


class PlanCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for name in ("src/server.js", "docs/index.md", "pages/[id].tsx"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def parse(self, *changes, text=PLAN):
        for old, new in changes:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        return plans.parse(text, self.root)

    def problems(self, *changes):
        return [f"{line}: {problem}" for line, problem in self.parse(*changes).problems]

    def steps(self, body):
        """Parse a plan with only these steps, and one criterion that nobody has to cover."""
        head = PLAN.replace("Base: 1a2b3c4\n", "").partition("## Steps\n")[0]
        plan = self.parse(text=head + "## Steps\n" + body + "\n\n## Checks\n- `npm test`\n")
        plan.problems = [text for _, text in plan.problems if not text.startswith("no step covers")]
        return plan


class ReadingTest(PlanCase):
    def test_example(self):
        plan = self.parse()
        self.assertEqual(plan.problems, [])
        self.assertEqual(plan.title, "Limit requests per IP")
        self.assertEqual((plan.branch, plan.base), ("feature/rate-limit", "1a2b3c4"))
        plan = self.parse(("Branch: feature/rate-limit", "**Branch:** `x/y.z`"), ("1a2b3c4", "(set later on)"))
        self.assertEqual((plan.branch, plan.base), ("x/y.z", ""))
        self.assertEqual(list(plan.criteria), ["A1", "A2"])
        self.assertEqual([step.id for step in plan.steps if step.done], ["1"])
        self.assertEqual([step.id for step in plan.steps if not step.done], ["2", "3", "4"])
        self.assertEqual(plan.steps[0].files, [("src/limit.js", True), ("test/limit.test.js", True)])
        self.assertEqual(plan.steps[1].checks, ["node --test test/server.test.js", "npm run lint"])
        self.assertEqual(plan.steps[2].manual, "needs access to the production proxy")
        self.assertEqual(plan.checks, ["npm test"])

    def test_example_in_the_docstring(self):
        example = plans.__doc__.split("\n\n  # Plan:")[1].split("\n\nOther sections")[0]
        lines = ["# Plan:" + example.split("\n")[0]] + [line[2:].split("     ")[0] for line in example.split("\n")[1:]]
        plan = self.parse(text="\n".join(lines))
        self.assertEqual(plan.problems, [])
        self.assertEqual(plan.steps[0].files, [("src/limit.js", True), ("src/server.js", False)])

    def test_order_of_work(self):
        plan = self.parse()
        self.assertEqual(plan.next().id, "2")
        self.assertEqual([step.id for step in plan.unattended()], ["2"])
        plan = self.parse(("- [ ] 2.", "- [x] 2."))
        self.assertEqual((plan.next().id, plan.unattended()), ("3", []))
        plan = self.parse(("- [ ] 2.", "- [X] 2."), ("- [ ] 3.", "- [x] 3."))
        self.assertEqual([step.id for step in plan.unattended()], ["4"])
        self.assertIsNone(self.parse(text=PLAN.replace("[ ]", "[x]")).next())

    def test_other_ways_to_write_the_same(self):
        same = self.parse()
        for change in (
            [("\n", "\r\n")],
            [("- ", "* ")],
            [("  - ", "    - ")],
            [("  - ", "\t- ")],
            [("files:", "**files:**"), ("check:", "**check**:"), ("covers:", "*Covers:*"), ("manual:", "Manual:")],
            [("## Goal", "## goal"), ("## Steps", "## Steps ##")],
            [("an answer.", "an answer.\n  - also under load")],
            [("- A1:", "- **A1**:"), ("- A2:", "- [ ] A2 -")],
            [("1. Count requests per IP", "**1. Count requests per IP**"), ("2. Answer", "**2.** Answer")],
            [("`src/server.js`, `src/limit.js`", "`src/server.js`,\n    `src/limit.js`")],
            [("files: `src/server.js`, `src/limit.js`", "files:\n    - `src/server.js`\n    - `src/limit.js:12`")],
            [("`src/server.js`, `src/limit.js`", "src/server.js, src/limit.js")],
            [("`src/limit.js` (new)", "`src/limit.js (new)`"), ("test.js` (new)", "test.js` (new file)")],
            [("manual: needs", "manual:\n    - needs")],
            [("## Notes\n", "## Notes\n````\n```\n## Steps\n- [ ] 9. Not a step\n````\n")],
        ):
            text = PLAN
            for old, new in change:
                text = text.replace(old, new)
            with self.subTest(change):
                plan = self.parse(text=text)
                self.assertEqual(plan.problems, [])
                self.assertEqual((plan.title, plan.criteria.keys()), (same.title, same.criteria.keys()))
                self.assertEqual(plan.checks, same.checks)
                for step, expected in zip(plan.steps, same.steps):
                    step.line = expected.line
                    self.assertEqual(step, expected)

    def test_details_are_not_keys(self):
        plan = self.steps(
            "- [ ] 1. Title\n"
            "  - files: `src/server.js`\n"
            "  - check: `npm test`\n"
            "    - prints `3 passed`, not `0 passed`\n"
            "  - manual: no\n"
            "  - Two parts:\n"
            "    - [ ] 1. a part\n"
            "    ```\n"
            "    - [ ] 7. in a code block\n"
            "    ```\n"
        )
        self.assertEqual(plan.problems, [])
        self.assertEqual([(step.id, step.manual) for step in plan.steps], [("1", "")])

    def test_criteria_of_a_step(self):
        for text, expected in (("A1, A2", 2), ("A1-A2", 2), ("`A1` to `A2`", 2), ("A1 – A9", 9), ("A1-2024", 1)):
            with self.subTest(text):
                self.assertEqual(len(self.parse(("covers: A1", f"covers: {text}")).steps[1].covers), expected)

    def test_command_on_two_lines(self):
        plan = self.steps("- [ ] 1. Title\n  - files: `docs/`\n  - check: `npm run docs \\\n    --strict`")
        self.assertEqual((plan.problems, plan.steps[0].checks), ([], ["npm run docs --strict"]))

    def test_code_block_in_a_numbered_detail(self):
        step = "- [ ] {}. Title\n  - files: `docs/`\n  - check: `npm test`\n    1. ```\n       npm start\n       ```\n"
        self.assertEqual([step.id for step in self.steps(step.format(1) + step.format(2)).steps], ["1", "2"])

    def test_command_with_backticks(self):
        plan = self.steps("- [ ] 1. Title\n  - files: `docs/`\n  - check: ``make year-`date +%Y` ``")
        self.assertEqual((plan.problems, plan.steps[0].checks), ([], ["make year-`date +%Y`"]))


class ProblemsTest(PlanCase):
    def test_commands_that_hide_their_exit_code(self):
        for command, hidden in (
            ("grep -q TEN README.md", True),
            ("cat a.txt | grep -E 'a|b' -", True),
            ("npm test && test -f dist/a.js", True),
            ("[ -f dist/a.js ]", True),
            ("LC_ALL=C diff a b", True),
            ("git diff --exit-code", True),
            ("git -C sub grep -q x", True),
            ("grep -q TEN README.md || exit 0", True),
            ('test "$(grep -c "a b" f)" = 3', True),
            ("npm test", False),
            ("npx jest -t 'limit (test 1)'", False),
            ('pytest -k "a or (find and b)"', False),
            ("go test ./...", False),
            ("node --test test/find.js", False),
            ("git status --short", False),
            ("grep -q TEN README.md || false", False),
            ("grep -q TEN README.md || exit 1", False),
        ):
            for old in ("`npm run lint`", "`npm test`"):  # in a step and under Checks
                with self.subTest(command, instead_of=old):
                    problems = self.problems((old, f"`{command}`"))
                    self.assertEqual(["with `|| false`" in problem for problem in problems], [True] * hidden)

    def test_each_problem(self):
        for change, expected in (
            (("## Goal\n", "## Aim\n"), "0: the section '## Goal' is missing"),
            (("- A limit shared by several instances\n", ""), "0: the section '## Out of scope' is empty"),
            (("- A2: Another", "- Another"), "10: the criterion has no id"),
            (("- A2: Another", "- A1: Another"), "10: the criterion A1 appears twice"),
            (("  - covers: A2\n", ""), "0: no step covers A2"),
            (("covers: A1", "covers: A1, A7"), "21: step 2 covers A7, which is not a criterion"),
            (("- [ ] 4. Describe", "- Describe"), "28: this is not a step"),
            (("- [ ] 4. Describe", "- [ ] Describe"), "28: this is not a step"),
            (("- [ ] 4. Describe", "4. Describe"), "28: this is not a step"),
            (("- [ ] 4. Describe", "- [ ] 2. Describe"), "28: step 2 appears twice"),
            (("  - files: `docs/`\n", ""), "28: step 4 names no file"),
            (("  - check: `npm run docs`\n", ""), "28: step 4 has no 'check:'"),
            (("  - manual: needs access to the production proxy\n", ""), "26: step 3 names no file"),
            (("check: `npm run docs`", "check: the pages look right"), "30: write one command in backticks"),
            (("check: `npm run docs`", "check: `npm run docs`, `npm test`"), "30: write one command in backticks"),
            (("check: `npm run docs`", "check: `grep -r old src` prints nothing"), "30: write one command"),
            (("- `npm test`\n", "- `npm test`\n- Manually: `npm start`\n"), "34: write one command in backticks"),
            (("- `npm test`\n", "- `npm test`\n- ~~`npm run e2e`~~\n"), "34: write one command in backticks"),
            (("- [ ] 4. Describe", "-[ ] 4. Describe"), "28: this line is not a bullet"),
            (("- [ ] 4. Describe", "[ ] 4. Describe"), "28: this line is not a bullet"),
            (("  - check: `npm run docs`", "  check: `npm run docs`"), "30: this line is not a bullet"),
            (("  - covers: A1\n", "  -manual: open the page\n"), "25: this line is not a bullet"),
            (("- A2: Another", "A2: Another"), "10: this line is not a bullet"),
            (("4. Describe the limit", "4. Describe the limit (manual)"), "28: step 4 sounds manual"),
            (("4. Describe the limit", "4. Manual: describe the limit"), "28: step 4 sounds manual"),
            (("- A limit", "- [ ] A limit"), "13: nobody works on a step outside"),
            (("- `npm test`\n", "Everything passes.\n"), "0: Checks has no command"),
            (("- `npm test`\n", "```\nnpm test\n```\n"), "0: Checks has no command"),
            (("check: `npm run docs`", "check:\n    ```\n    npm run docs\n    ```"), "30: write the command in"),
            (("  - covers: A1\n", "  - Manual check: look at the page\n"), "25: only a detail so far"),
            (("  - covers: A1\n", "  - **Manual step:** open the page\n"), "25: only a detail so far"),
            (("  - covers: A1\n", "  - check (e2e): `npm run e2e`\n"), "25: only a detail so far"),
            (("- [ ] 4. Describe the limit", "- [ ] ~~4. Describe the limit~~"), "28: step 4 is struck out"),
            (("- [ ] 4. Describe", "## Phase 2\n- [ ] 4. Describe"), "29: nobody works on a step outside"),
            (("- [ ] 4. Describe", "  - [ ] 4. Describe"), "29: this belongs to a step inside a step"),
            (("- [ ] 4. Describe the limit\n ", "  - [ ] 4. Describe the limit\n   "), "29: this belongs to a step"),
            (("## Notes\n", "## Open questions\n- Which status?\n"), "36: an open question is left"),
            (("## Notes\n", "## Open question for the team\n- Which status?\n"), "36: an open question is left"),
            (("## Checks\n", "### Open questions\n- Which status?\n\n## Checks\n"), "33: an open question is left"),
            (("## Notes\n", "## Open questions\n### Which status?\n"), "36: an open question is left"),
            (("## Out of scope\n", "## Goal\n"), "12: there is a second section 'Goal'"),
            (("`docs/`", "`doc/`"), "28: step 4: `doc/` does not exist"),
            (("`docs/`", "`docs/*.rst`"), "28: step 4: `docs/*.rst` does not exist"),
            (("`docs/`", "`../docs/`"), "28: step 4: `../docs/` is not a path relative"),
            (("`docs/`", "`~/docs/`"), "28: step 4: `~/docs/` is not a path relative"),
            (("`docs/`", "`/etc/hosts`"), "28: step 4: `/etc/hosts` is not a path relative"),
            (("`docs/`", "`docs/**x`"), "28: step 4: `docs/**x` does not exist"),
        ):
            with self.subTest(change):
                self.assertIn(expected, "\n".join(self.problems(change)))

    def test_criteria_without_a_bullet(self):
        for text in ("The 101st request gets 429.\n", "| A1 | 429 |\n", "### A1: 429\n"):
            with self.subTest(text):
                head, rest = PLAN.split("- A1", 1)
                plan = self.parse(text=head + text + "\n## Out" + rest.split("## Out", 1)[1])
                self.assertIn("Acceptance criteria", plan.problems[0][1])

    def test_nothing_to_report(self):
        for change in (
            ("## Notes\n", "## Open questions\n- None so far, all are in Decisions.\n"),
            ("## Notes\n", "## Notes\n- [ ] 9. Later, in another plan\n"),
            ("## Notes\n", "<!--\n## Goal\n- [ ] 9. Dropped\n-->\n"),
            ("## Notes\n", "The server has to run: `npm start`, see `README`.\n"),
            ("- [ ] 4. Describe", "### Later\nAbout `express`, A7 and more.\n\n- [ ] 4. Describe"),
            ("access to the production proxy", "root\n  - files: `/etc/nginx.conf`\n  - check: it answers"),
            ("check: `npm run docs`", "check: `npm run docs`\n  - Cases:\n    - Check: the header\n    - manual: yes"),
            ("`docs/`", "`docs/` (the `index` page)"),
            ("`docs/`", "`docs/` (call `limit()` first)"),
            ("`docs/`", "`handbook/` (new: calls `limit()`)"),
            ("`npm run docs`", "`npm run docs` (takes a minute)."),
            ("- `npm test`\n", "- `npm test`\n  - needs `docker`\n  - takes a minute\n"),
            ("4. Describe the limit", "4. Describe the limit in the manual"),
            ("`docs/`", "`handbook/` *(new)*"),
            ("`docs/`", "`pages/[id]*`"),
            ("`docs/`", "`.`"),
            ("## Notes\n", "## Open questions\nNone.\n"),
            ("## Notes\n", "## Open questions\n\n## Risks\n- Is this one?\n"),
            ("- A limit shared by several instances", "None"),
            ("`docs/`", "`docs/*.md`"),
            ("`docs/`", "`pages/[id].tsx`"),
            ("`docs/`", "`handbook/` (new)"),
        ):
            with self.subTest(change):
                self.assertEqual(self.problems(change), [])

    def test_files_of_earlier_steps(self):
        create = "- [ ] 1. Create\n  - files: `lib/` (new)\n  - check: `npm test`\n"
        change = "- [ ] 2. Change\n  - files: `lib/a.js`\n  - check: `npm test`\n"
        self.assertEqual(self.steps(create + change).problems, [])
        self.assertIn("`lib/a.js` does not exist", self.steps(change + create).problems[0])
        self.assertEqual(self.steps(change.replace("[ ]", "[x]")).problems, [])

    def test_open_questions_are_one_problem(self):
        self.assertEqual(len(self.problems(("## Notes\n", "## Open questions\n- Which status?\n- Which limit?\n"))), 1)

    def test_step_in_progress_may_have_moved_its_files(self):
        gone = ("`src/server.js`", "`src/old.js`")
        self.assertEqual(self.problems(gone), [])
        self.assertEqual(len(self.problems(gone, ("Base: 1a2b3c4\n", ""))), 1)
        self.assertEqual(len(self.problems(("`docs/`", "`doc/`"))), 1)

    def test_empty_file(self):
        self.assertEqual(len(self.parse(text="").problems), 5)


class ContractTest(PlanCase):
    def test_progress_leaves_the_contract_alone(self):
        contract = self.parse().contract
        for change in (
            ("- [ ] 2.", "- [x] 2."),
            ("Branch: feature/rate-limit\nBase: 1a2b3c4\n", ""),
            ("## Notes\n", "## Notes\n- Step 2 needed a retry.\n"),
            ("## Notes\n", ""),
            ("## Notes\n", "## Notes\n- one\n\n## Retry of step 2\nfailed\n\n## Notes\n- two\n"),
            ("Branch: feature/rate-limit\nBase: 1a2b3c4\n", "Branch:\nBase: -\n"),
            ("Base: 1a2b3c4\n", "Base: (written when the work starts)\n"),
            ("\n", "\r\n"),
        ):
            with self.subTest(change):
                self.assertEqual(self.parse(text=PLAN.replace(*change)).contract, contract)

    def test_any_other_change_shows(self):
        contract = self.parse().contract
        for change in (
            ("101st", "1001st"),
            ("npm run lint", "true"),
            ("  - manual: needs access", "  - Needs access"),
            ("- A limit", "- The limit"),
            ("- [ ] 3. Raise", "<!-- - [ ] 3. Raise -->"),
        ):
            with self.subTest(change):
                self.assertNotEqual(self.parse(change).contract, contract)


class CommandLineTest(PlanCase):
    def run_script(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        done = subprocess.run(
            [sys.executable, "-B", str(SCRIPTS / "plan.py"), *args],
            cwd=self.root / "src", env=env, capture_output=True, text=True, timeout=30,
        )
        return done.returncode, done.stdout, done.stderr

    def test_check(self):
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True, capture_output=True)
        path = self.root / "plan.md"
        path.write_text("\ufeff" + PLAN, encoding="utf-8")
        self.assertEqual(plans.read(path, self.root).title, "Limit requests per IP")
        self.assertEqual(
            self.run_script("check", "../plan.md"),
            (0, "OK: 1 of 4 steps done\nNext: 2. Answer 429 before routing\nCan run unattended: 2\n"
                f"Contract: {plans.contract(PLAN)}\n", ""),
        )
        path.write_text(PLAN.replace("[ ] 2.", "[x] 2."), encoding="utf-8")
        out = self.run_script("check", "../plan.md")[1]
        self.assertIn("Next: 3. Raise the limit for the monitoring (manual: needs access", out)
        path.write_text(PLAN.replace("[ ]", "[x]"), encoding="utf-8")
        out = self.run_script("check", "../plan.md")[1]
        self.assertIn("4 of 4 steps done\nNext: the commands under Checks\nContract: ", out)
        self.assertTrue(out.endswith(f"Contract: {plans.contract(PLAN)}\n"), "ticks do not change the contract")
        path.write_text(PLAN.replace("## Goal", "## Aim").replace("- `npm test`", "- npm test"), encoding="utf-8")
        code, out, _ = self.run_script("check", "../plan.md")
        self.assertEqual((code, out.count("\n")), (1, 2))
        self.assertIn("../plan.md:33: write one command", out)

    def test_not_readable(self):
        (self.root / "latin.md").write_bytes("# Plan: zażółć".encode("iso8859-2"))
        unreadable = [["check", name] for name in ("missing.md", "..", "../latin.md")]
        for args in (*unreadable, ["check"], ["tick", "plan.md"], []):
            with self.subTest(args):
                code, out, err = self.run_script(*args)
                self.assertEqual((code, out), (2, ""))
                self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
