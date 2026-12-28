"""Tests of the verdicts: who counts as a judge, how long a verdict holds, and who is told when one is missing."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
HOOK = PLUGIN / "scripts/hook.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import common  # noqa: E402
import hook as hooks  # noqa: E402
import plan as plans  # noqa: E402
import reviews  # noqa: E402

REPO_REVIEWER, REQUEST_REVIEWER = reviews.PLAN_REVIEWERS
WORK_MESSAGE = reviews.WORK_MESSAGE
OTHERS = ",".join(name for name in common.HOOKS if name not in ("review", "confirm", "loop"))
PLAN = """\
# Plan: Greetings

## Goal
People are greeted.
## Acceptance criteria
- A1: The file says hello.
## Out of scope
- Other languages
## Steps
- [ ] 1. Say hello
  - files: `one.txt` (new)
  - check: `test -f one.txt || false`
  - covers: A1
- [ ] 2. Say goodbye
  - files: `two.txt` (new)
  - check: `npm test`
## Checks
- `make check`
## Notes
"""


class ReviewCase(unittest.TestCase):
    in_process = False  # the long tables call the same code without starting Python for every event

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.data, self.session = self.base / "data", "first"
        self.repo = self.new_repo("work")
        self.plan = self.repo / "docs/plans/greet.md"

    def new_repo(self, name):
        path = self.base / name
        path.mkdir()
        self.git("init", "--quiet", "--initial-branch=feature", cwd=path)
        with open(path / ".git/config", "a", encoding="utf-8") as config:  # faster than git
            config.write("[user]\n\tname = Test\n\temail = test@example.com\n[commit]\n\tgpgsign = false\n")
        (path / "app.txt").write_text("one\n", encoding="utf-8")
        self.commit(cwd=path)
        return path

    def git(self, *args, cwd=None, check=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", *args], cwd=cwd or self.repo, env=env, check=check, capture_output=True)

    def commit(self, *paths, cwd=None):
        self.git("add", *(paths or ["--all"]), cwd=cwd)
        self.git("commit", "--quiet", "--message", "Change", cwd=cwd)

    def worktree(self, name):
        """Add a linked worktree on a branch of its own."""
        path = self.base / name
        self.git("worktree", "add", "--quiet", str(path), "-b", path.name)
        return path.resolve()

    def write(self, name, text, cwd=None):
        path = (cwd or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def hook(self, name, off=OTHERS, **event):
        event = {"hook_event_name": name, "session_id": self.session, "cwd": str(self.repo), **event}
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "TOOLKIT_", "CLAUDE"))}
        env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_PROJECT_DIR=str(self.repo), TOOLKIT_HOOKS_OFF=off)
        if self.in_process:
            with mock.patch.dict(os.environ, env, clear=True):
                output, errors = hooks.answer(event)
            self.assertEqual(errors, [])
            return output or {}
        done = subprocess.run(
            [sys.executable, "-B", str(HOOK)], input=json.dumps(event), env=env, cwd=self.base,
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout) if done.stdout else {}

    def edited(self, name, text=None, **event):
        """Claude writes a file with a tool. Without a text it is already there."""
        path = self.write(name, text) if text is not None else self.repo / name
        self.assertEqual(self.hook("PostToolUse", tool_name="Write", tool_input={"file_path": str(path)}, **event), {})

    def bash(self, command, **event):
        """Claude is about to run a command. Nobody here runs it."""
        self.assertEqual(self.hook("PreToolUse", tool_name="Bash", tool_input={"command": command}, **event), {})

    def verdict(self, agent, verdict="approve", plan="docs/plans/greet.md", **event):
        line = f"PLAN: {plan}\n" if agent in reviews.PLAN_REVIEWERS else ""
        report = f"VERDICT: {verdict}\n{line}No findings.\nNot checked: nothing"
        event = {"agent_type": agent, "agent_id": f"id-{agent}", "last_assistant_message": report, **event}
        self.assertEqual(self.hook("SubagentStop", **event), {})

    def judge_plan(self, *verdicts, **event):
        for agent, verdict in zip(reviews.PLAN_REVIEWERS, verdicts):
            self.verdict(agent, verdict, **event)

    def develop(self, skill="toolkit:develop", **event):
        self.assertEqual(self.hook("UserPromptExpansion", command_name=skill, command_args="x", **event), {})

    def stop(self, message="Done.", again=False, **event):
        """Return what Claude reads and what the user sees at the end of a turn, or when a hook had sent it on."""
        output = self.hook("Stop", last_assistant_message=message, stop_hook_active=again, **event)
        return output.get("hookSpecificOutput", {}).get("additionalContext", ""), output.get("systemMessage", "")

    def kept(self):
        """Return the files that the hooks keep, without the compiled modules."""
        return [path.name for path in self.data.rglob("*") if path.is_file() and path.suffix != ".pyc"]

    def state(self, name=None):
        path = self.data / f"reviews/{name or self.session}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def ask_user(self, header, question, label, description="", first=True, source=None):
        """The user picks an option, as a rule the first one."""
        options = [{"label": label, "description": description}, {"label": "Talk it through"}]
        asked = {"header": header, "question": question, "options": options if first else options[::-1]}
        call = {"questions": [asked], **({"metadata": {"source": source}} if source else {})}
        self.hook(
            "PostToolUse", tool_name="AskUserQuestion", tool_input=call, tool_response={"answers": {question: label}},
        )

    def call(self, function, *args):
        """Call an exported function in this process, the way other modules do."""
        with mock.patch.dict(os.environ, CLAUDE_PLUGIN_DATA=str(self.data), TOOLKIT_HOOKS_OFF=""):
            return function(*args)

    def work_verdict(self, session=None):
        return self.call(reviews.work_verdict, session or self.session, str(self.repo))


class VerdictTest(ReviewCase):
    def test_how_a_verdict_may_look(self):
        for report, verdict in (
            ("VERDICT: approve", "approve"),
            ("VERDICT: revise\n1. [blocker] x", "revise"),
            ("**VERDICT: approve**\n", "approve"),
            ("**VERDICT:** revise", "revise"),
            ("## Verdict: Approve", "approve"),
            ("I read the diff.\n\n> VERDICT: approve\nVERDICT: revise is what round one said", "approve"),
            ("VERDICT: approve | revise", None),
            ("VERDICT: approve/revise", None),
            ("The VERDICT: approve", None),
            ("VERDICT: approval", None),
            ("I approve.", None),
            ("", None),
        ):
            with self.subTest(report):
                found = reviews.VERDICT.search(report)
                self.assertEqual(found and found[1].lower(), verdict)

    def test_who_judges_the_work(self):
        self.write("app.txt", "two\n")
        for event in (
            {"agent": "toolkit:code-reviewer"}, {"agent": "reviewer"}, {"agent": "general-purpose"}, {"agent": ""},
            {"agent": "toolkit:reviewer", "last_assistant_message": "Looks good."},
            {"agent": "toolkit:reviewer", "last_assistant_message": None},
        ):
            with self.subTest(event):
                self.verdict(event.pop("agent"), **event)
                self.assertIsNone(self.work_verdict())
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.work_verdict(), "approve")
        self.verdict("toolkit:reviewer", "revise")
        self.assertEqual(self.work_verdict(), "revise")
        self.assertIsNone(self.work_verdict("second"))

    def test_a_report_that_is_handed_over_with_a_tool(self):
        self.write("app.txt", "two\n")
        self.develop()
        event = {"tool_name": "SubagentHandback", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.hook("PostToolUse", tool_input={"message": "VERDICT: revise\n1. [blocker] x"}, **event)
        self.assertEqual(self.work_verdict(), "revise")
        self.verdict("toolkit:reviewer", agent_id="a1", last_assistant_message="I have handed the report over.")
        self.assertEqual(self.work_verdict(), "revise")
        self.verdict("toolkit:reviewer", "revise", agent_id="a1")
        self.assertEqual(self.state()["run"]["revised"], 1, "one report, although it came twice")

    def test_a_verdict_holds_for_exactly_this_state(self):
        self.write(".gitignore", "ignored.txt\n")
        self.write("gone.txt", "x")
        self.write("sub/tool.sh", "x")
        self.commit()
        self.write("app.txt", "two\n")
        self.write("new file.txt", "new")
        self.verdict("toolkit:reviewer")
        tool, app = self.repo / "sub/tool.sh", self.repo / "app.txt"
        same = (
            ("staged", lambda: self.git("add", "--all")),
            ("unstaged", lambda: self.git("reset", "--quiet")),
            ("ignored file", lambda: self.write("ignored.txt", "x")),
            ("plan", lambda: self.write("docs/plans/greet.md", PLAN)),
            ("ticked plan", lambda: self.write("docs/plans/greet.md", PLAN.replace("[ ]", "[x]"))),
            ("same content again", lambda: self.write("app.txt", "two\n")),
        )
        for name, change in same:
            with self.subTest(name):
                change()
                self.assertEqual(self.work_verdict(), "approve")
        other = (
            ("tracked file", lambda: self.write("app.txt", "three\n"), lambda: self.write("app.txt", "two\n")),
            ("new file", lambda: self.write("new file.txt", "newer"), lambda: self.write("new file.txt", "new")),
            ("another file", lambda: self.write("żółć.txt", "x"), lambda: (self.repo / "żółć.txt").unlink()),
            ("deleted", lambda: (self.repo / "gone.txt").unlink(), lambda: self.write("gone.txt", "x")),
            ("mode", lambda: tool.chmod(0o755), lambda: tool.chmod(0o644)),
            ("mode of a changed file", lambda: app.chmod(0o755), lambda: app.chmod(0o644)),
        )
        for name, change, undo in other:
            with self.subTest(name):
                change()
                self.assertIsNone(self.work_verdict())
                undo()
                self.assertEqual(self.work_verdict(), "approve")

    def test_a_verdict_survives_the_commit_of_these_files(self):
        self.write("gone.txt", "x")
        self.commit()
        self.write("mine.txt", "the user's own")
        self.write("app.txt", "two\n")
        self.write("new.txt", "new")
        (self.repo / "gone.txt").unlink()
        self.verdict("toolkit:reviewer")
        self.commit("app.txt", "gone.txt")
        self.assertEqual(self.work_verdict(), "approve")
        self.write("app.txt", "three\n")
        self.assertIsNone(self.work_verdict(), "a committed file was changed again")
        self.write("app.txt", "two\n")
        self.commit("new.txt")
        self.assertEqual(self.work_verdict(), "approve", "the work in two commits")
        self.write("docs/plans/greet.md", PLAN)
        self.commit("docs/plans/greet.md")
        self.assertEqual(self.work_verdict(), "approve")
        self.write("other.txt", "x")
        self.commit("other.txt")
        self.assertIsNone(self.work_verdict(), "a commit with a file that nobody judged")

    def test_a_verdict_does_not_survive_an_undone_change(self):
        self.write("app.txt", "two\n")
        self.write("new.txt", "new")
        self.verdict("toolkit:reviewer")
        self.write("app.txt", "one\n")
        self.assertIsNone(self.work_verdict())

    def test_the_first_commit_of_a_repository(self):
        self.repo = self.base / "empty"
        self.git("init", "--quiet", str(self.repo), cwd=self.base)
        self.write("app.txt", "one\n")
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.work_verdict(), "approve")
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false")
        self.git("add", "--all")
        self.git(*identity, "commit", "--quiet", "--message", "First")
        self.assertEqual(self.work_verdict(), "approve")

    def test_files_in_a_conflict(self):
        self.git("switch", "--quiet", "--create", "side")
        self.write("app.txt", "side\n")
        self.commit()
        self.git("switch", "--quiet", "feature")
        self.write("app.txt", "ours\n")
        self.commit()
        self.git("merge", "side", check=False)
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.work_verdict(), "approve")
        self.write("app.txt", "both\n")
        self.assertIsNone(self.work_verdict())

    def test_repositories_inside_this_one(self):
        library = self.new_repo("library")
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "--quiet", str(library), "sub")
        for key, value in (("user.name", "Test"), ("user.email", "test@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value, cwd=self.repo / "sub")
        self.commit()
        self.new_repo("work/inner")
        for name in ("sub", "inner"):
            inside = self.repo / name
            self.write(f"{name}/app.txt", "two\n")
            self.verdict("toolkit:reviewer")
            self.assertEqual(self.work_verdict(), "approve")
            for change in (lambda: self.write(f"{name}/app.txt", "three\n"), lambda: self.commit(cwd=inside)):
                with self.subTest(name, change=change):
                    change()
                    self.assertIsNone(self.work_verdict())
                    self.verdict("toolkit:reviewer")
        self.commit("sub")
        self.assertEqual(self.work_verdict(), "approve", "the submodule was judged as it is now")

    def test_a_worktree_below_this_one_is_no_part_of_it(self):
        self.write("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        inside = self.worktree("work/.worktrees/other")
        self.write("app.txt", "somebody else is at work here\n", cwd=inside)
        self.assertEqual(self.work_verdict(), "approve")

    def test_looking_changes_nothing(self):
        os.utime(self.repo / "app.txt", (1, 1))  # git would write the new time into its index
        index = self.repo / ".git/index"
        before = index.read_bytes()
        self.assertEqual(reviews.look(str(self.repo))["files"], {})
        self.assertEqual(index.read_bytes(), before)

    def test_a_plan_kept_elsewhere_counts_without_its_progress(self):
        self.write("plans/greet.md", PLAN)
        self.verdict("toolkit:reviewer")
        self.write("plans/greet.md", PLAN.replace("[ ]", "[x]") + "- done\n")
        self.assertEqual(self.work_verdict(), "approve")
        self.write("plans/greet.md", PLAN.replace("hello", "goodbye"))
        self.assertIsNone(self.work_verdict())

    def test_large_and_strange_files(self):
        with mock.patch.object(reviews, "LARGE", 3):
            path = self.write("big.bin", "12345")
            before = reviews.look(self.repo)
            self.assertIn("big.bin", before["files"])
            path.write_text("54321", encoding="utf-8")
            os.utime(path, (1, 1))
            self.assertNotEqual(reviews.look(self.repo), before)
        (self.repo / "link").symlink_to("nowhere")
        self.git("init", "--quiet", "inner")
        before = reviews.look(self.repo)
        self.assertEqual(before["files"].keys(), {"big.bin", "link", "inner/"})
        (self.repo / "link").unlink()
        (self.repo / "link").symlink_to("elsewhere")
        self.assertNotEqual(reviews.look(self.repo), before)

    def test_outside_of_a_repository(self):
        self.assertIsNone(reviews.look(str(self.base)))
        self.assertEqual(reviews.toplevel(str(self.base)), "")
        self.assertEqual(reviews.toplevel(str(self.base / "missing")), "")
        self.verdict("toolkit:reviewer", cwd=str(self.base))
        self.assertIsNone(self.call(reviews.work_verdict, "first", ""))
        self.develop(cwd=str(self.base))
        self.assertEqual(self.stop(cwd=str(self.base)), ("", ""))
        empty = self.base / "empty"
        self.git("init", "--quiet", str(empty))
        self.assertEqual(reviews.look(str(empty)), {"head": "(initial)", "files": {}})


class PlanGapTest(ReviewCase):
    def setUp(self):
        super().setUp()
        self.write("docs/plans/greet.md", PLAN)

    def gap(self, session="first"):
        contract = plans.contract(self.plan.read_text(encoding="utf-8"))
        return self.call(reviews.plan_gap, contract, session, "docs/plans/greet.md")

    def test_both_have_to_approve_this_version(self):
        self.assertIn(f"{REPO_REVIEWER} and {REQUEST_REVIEWER}", self.gap())
        self.verdict(REPO_REVIEWER)
        self.assertNotIn(REPO_REVIEWER, self.gap())
        self.assertIn(REQUEST_REVIEWER, self.gap())
        self.verdict(REQUEST_REVIEWER, "revise")
        self.assertIn(f"open blockers: {REQUEST_REVIEWER}", self.gap())
        self.verdict(REQUEST_REVIEWER)
        self.assertEqual(self.gap(), "")
        self.assertEqual(self.gap("second"), "", "a verdict on a plan holds in every session")
        self.write("docs/plans/greet.md", "Branch: feature\nBase: 1\n" + PLAN.replace("[ ]", "[x]") + "- a note\n")
        self.assertEqual(self.gap(), "")
        self.write("docs/plans/greet.md", PLAN.replace("npm test", "true"))
        self.assertIn("was not judged in its current version", self.gap())

    def test_how_the_plan_may_be_named(self):
        self.in_process = True
        inside = {"cwd": str(self.repo / "docs")}
        for number, (line, event) in enumerate((
            (str(self.plan), {}), ("`docs/plans/greet.md`", {}), ("./docs/plans/greet.md (version 2)", {}),
            ("docs/plans/greet.md.", inside), ("plans/greet.md", inside), ("\"docs/plans/greet.md\"", {}),
            ("[the plan](docs/plans/greet.md)", {}), ("[docs/plans/greet.md](docs/plans/greet.md)", {}),
            ("@docs/plans/greet.md", {}), (f"file://{self.plan}", {}),
        )):
            with self.subTest(line):
                self.write("docs/plans/greet.md", PLAN.replace("People", f"{number} people"))
                self.assertNotEqual(self.gap(), "")
                self.judge_plan("approve", "approve", plan=line, **event)
                self.assertEqual(self.gap(), "")
        for number, line in enumerate(("Plan: {}", "**plan:** `{}`", "Plan: old.md is another one.\nPLAN: {}")):
            with self.subTest(line):
                self.write("old.md", PLAN)
                self.write("docs/plans/greet.md", PLAN.replace("People", f"{number} friends"))
                report = f"VERDICT: approve\n{line.format('docs/plans/greet.md')}\nNo findings."
                self.judge_plan("approve", "approve", last_assistant_message=report)
                self.assertEqual(self.gap(), "")
        self.write("docs/plans/greet.md", PLAN.replace("People", "Nobody"))
        for line in ("docs/plans/other.md", "", "the plan"):
            with self.subTest(line):
                self.judge_plan("approve", "approve", plan=line)
                self.assertIn("was not judged", self.gap())

    def test_unusual_file_names(self):
        self.in_process = True
        for name in ("fix-readme.md-loading.md", "żółta łódź.md", "a (b) [c].md", "it's.md", ".md.md"):
            with self.subTest(name):
                self.plan = self.write(f"docs/plans/{name}", PLAN.replace("People", name))
                self.assertNotEqual(self.gap(), "")
                self.judge_plan("approve", "approve", plan=f"docs/plans/{name}")
                self.assertEqual(self.gap(), "")

    def test_which_answer_accepts_the_blockers(self):
        self.in_process = True
        question = "docs/plans/greet.md has two open blockers. How should it go on?"
        for header, label, accepts in (
            ("Plan open", "Accept them", True),
            ("Plan open", "Accept the blockers (Recommended)", True),
            ("Plan", "Yes, take it as it is", True),
            ("Plan open", "Akceptuję je", True),
            ("Plan open", "Tak, przyjmij", True),
            ("Blockers", "I accept them", True),
            ("Plan open", "Fix the blockers (Recommended)", False),
            ("Plan", "Correct them (Recommended)", False),
            ("Plan open", "Accept the findings and correct the plan", False),
            ("Plan open", "Change the plan", False),
            ("Plan open", "Do not accept them", False),
            ("Plan ready?", "Review it again", False),
            ("Blockers", "I take it from here (Recommended)", False),
            ("Next?", "Accept them", False),
        ):
            with self.subTest(header, label=label):
                self.session = "s" + str(time.time_ns())
                self.write("docs/plans/greet.md", PLAN.replace("People", self.session))
                self.judge_plan("revise", "revise")
                self.ask_user(header, question, label)
                self.assertEqual(self.gap(self.session) == "", accepts)

    def test_only_a_later_answer_accepts_the_blockers(self):
        answer = ("Plan open", "Two blockers are open in docs/plans/greet.md. Accept them?", "Accept them")
        self.judge_plan("approve", "revise")
        self.ask_user(answer[0], answer[1].replace("greet", "other"), answer[2])
        self.ask_user(answer[0], answer[1], answer[2], first=False)
        self.assertIn("open blockers", self.gap())
        self.ask_user(*answer)
        self.assertEqual(self.gap(), "")
        self.assertEqual(self.gap("second"), "", "the answer is about the plan, not about the session")
        self.judge_plan("approve", "revise")
        self.assertIn("open blockers", self.gap(), "the new verdict came after the answer")

    def test_only_the_two_reviewers_of_plans(self):
        report = "VERDICT: approve\nPLAN: docs/plans/greet.md"
        for agent in ("toolkit:reviewer", "toolkit:developer", "plan-repo-reviewer", None):
            self.hook("SubagentStop", agent_type=agent, last_assistant_message=report)
        self.assertIn(f"{REPO_REVIEWER} and {REQUEST_REVIEWER}", self.gap())

    @unittest.skipIf(os.name == "nt", "without a lock on Windows")
    def test_two_reviewers_that_finish_at_the_same_time(self):
        for number in range(5):
            self.write("docs/plans/greet.md", PLAN.replace("People", f"{number} people"))
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(self.verdict, reviews.PLAN_REVIEWERS))
            self.assertEqual(self.gap(), "")

    @unittest.skipIf(os.name == "nt", "without a lock on Windows")
    def test_two_hooks_that_write_at_the_same_time(self):
        def add(name):
            with reviews.ledger("plans") as content:
                time.sleep(0.05)
                content[name] = {}

        with mock.patch.dict(os.environ, CLAUDE_PLUGIN_DATA=str(self.data)), ThreadPoolExecutor(4) as pool:
            list(pool.map(add, "abcd"))
        self.assertEqual(self.state("plans").keys(), set("abcd"))

    def test_damaged_entries(self):
        self.in_process = True
        contract = plans.contract(PLAN)
        texts = {agent: "approve" for agent in reviews.PLAN_REVIEWERS}
        for content in ("", "{", "[]", {contract: None}, {contract: texts}, {contract: dict.fromkeys(texts, {})}):
            with self.subTest(content):
                text = content if isinstance(content, str) else json.dumps(content)
                self.write("reviews/plans.json", text, cwd=self.data)
                self.assertIn("was not judged", self.gap())
                self.judge_plan("approve", "approve")
                self.assertEqual(self.gap(), "")

    def test_the_ledger_does_not_grow_for_ever(self):
        self.judge_plan("approve", "approve")
        path = self.data / "reviews/plans.json"
        first = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps({**{str(n): {} for n in range(300)}, **first}), encoding="utf-8")
        self.write("docs/plans/greet.md", PLAN.replace("People", "They"))
        self.verdict(REPO_REVIEWER)
        found = self.state("plans")
        self.assertEqual(len(found), reviews.KEPT)
        self.assertIn(next(iter(first)), found)

    def test_switched_off(self):
        with mock.patch.dict(os.environ, CLAUDE_PLUGIN_DATA=str(self.data), TOOLKIT_HOOKS_OFF="review"):
            self.assertEqual(reviews.plan_gap("x", "first", "x.md"), "")
        with mock.patch.dict(os.environ, CLAUDE_PLUGIN_DATA="", TOOLKIT_HOOKS_OFF=""):
            self.assertEqual(reviews.plan_gap("x", "first", "x.md"), "", "nothing can be recorded")
        self.verdict(REPO_REVIEWER, off="all")
        self.assertEqual(self.kept(), [])


class PlanAtTheEndOfATurnTest(ReviewCase):
    def test_told_once_to_claude_and_once_to_the_user(self):
        self.edited("docs/plans/greet.md", PLAN)
        context, message = self.stop()
        self.assertIn("docs/plans/greet.md has changed and this version has not been judged.", context)
        self.assertIn(f"Start {REPO_REVIEWER} and {REQUEST_REVIEWER} in one message now", context)
        self.assertEqual(message, "")
        self.assertEqual(self.stop(), ("", "The plan docs/plans/greet.md was not reviewed in its current version."))
        self.assertEqual(self.stop(), ("", ""))
        self.edited("docs/plans/greet.md", PLAN.replace("[ ] 1", "[x] 1"))
        self.assertEqual(self.stop(), ("", ""))
        self.edited("docs/plans/greet.md", PLAN.replace("npm test", "true"))
        self.assertIn("has not been judged", self.stop()[0])

    def test_silent_with_verdicts(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.verdict(REPO_REVIEWER)
        self.assertIn(f"Start {REQUEST_REVIEWER} now", self.stop()[0])
        self.verdict(REQUEST_REVIEWER)
        self.assertEqual(self.stop(), ("", ""))

    def test_open_blockers(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.stop()
        self.judge_plan("revise", "approve")
        context = self.stop()[0]
        self.assertIn(f"has open blockers from {REPO_REVIEWER}", context)
        self.assertIn("`Plan open`", context)
        self.assertIn("still open", self.stop()[1])
        self.assertEqual(self.stop(), ("", ""))

    def test_blockers_the_user_accepted(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.judge_plan("revise", "approve")
        self.ask_user("Plan open", "One blocker is open in docs/plans/greet.md. Accept it?", "Accept it")
        self.assertEqual(self.stop(), ("", ""))
        self.assertIn("accepted", next(iter(self.state("plans").values())))

    def test_a_verdict_without_a_plan(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.verdict(REPO_REVIEWER, plan="the one you gave me")
        context, message = self.stop()
        self.assertIn(f"{REPO_REVIEWER} gave a verdict that was not kept", context)
        self.assertIn("has not been judged", context)
        self.assertNotIn("was not kept", " ".join(self.stop()))

    def test_one_turn_is_not_sent_on_for_ever(self):
        sent = 0
        for number in range(6):
            self.edited("docs/plans/greet.md", PLAN.replace("People", f"{number} people"))
            context, message = self.stop(again=number > 0)
            self.assertNotEqual(bool(context), bool(message))
            sent += bool(context)
        self.assertEqual(sent, reviews.SENT)

    def test_what_was_said_is_not_kept_for_ever(self):
        self.edited("docs/plans/greet.md", PLAN)
        old = {**self.state(), "told": [str(number) for number in range(300)]}
        self.write("reviews/first.json", json.dumps(old), cwd=self.data)
        self.assertIn("has not been judged", self.stop()[0])
        told = self.state()["told"]
        self.assertEqual((len(told), told[-2]), (reviews.KEPT, "299"))
        self.assertNotIn("has not been judged", self.stop()[0])

    def test_what_is_a_plan(self):
        for name, text, reminded in (
            ("docs/plans/a.md", PLAN, True),
            ("elsewhere/b.md", PLAN, True),
            ("../plan-mode.md", PLAN.replace("`one.txt` (new)", "`app.txt`"), True),
            ("docs/plans/draft.md", PLAN.replace("- `make check`", "- make check"), False),
            ("docs/plans/questions.md", PLAN.replace("## Notes", "## Open questions\n- Which one?\n## Notes"), False),
            ("docs/plans/done.md", PLAN.replace("[ ]", "[x]"), False),
            ("docs/plans/README.md", "# Plans\nOne file each.\n", False),
            ("docs/steps.md", "## Steps\n1. Do it.\n", False),
            ("docs/plans/c.txt", PLAN, False),
        ):
            with self.subTest(name):
                self.session = re.sub(r"\W", "-", name)
                self.edited(name, text)
                self.assertEqual(bool(self.stop()[0]), reminded)

    def test_a_plan_written_in_an_ide(self):
        self.write("docs/plans/greet.md", PLAN)
        call = {"pathInProject": "docs/plans/greet.md", "text": PLAN}
        self.hook("PostToolUse", tool_name="mcp__phpstorm__create_new_file", tool_input=call)
        self.assertIn("docs/plans/greet.md has changed", self.stop()[0])

    def test_a_plan_that_is_gone(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.plan.unlink()
        self.assertEqual(self.stop(), ("", ""))

    def test_silent_while_something_else_is_at_work(self):
        self.edited("docs/plans/greet.md", PLAN)
        for kind in ("subagent", "workflow"):
            self.assertEqual(self.stop(background_tasks=[{"id": "1", "type": kind, "status": "running"}]), ("", ""))
        self.assertEqual(self.stop(agent_id="a1"), ("", ""))
        state = {**dict.fromkeys(("turns", "limit", "reviews", "stall", "agent"), 0), "limit": 9, "paused": False}
        state.update(session="first", plan=str(self.plan), root=str(self.repo), contract="", told="", seen=[])
        loop = self.write("loops/first.json", json.dumps(state), cwd=self.data)
        context = self.stop()[0]
        self.assertIn("toolkit loop, turn 1 of 9", context)
        self.assertNotIn("has not been judged", context)
        tasks = [{"type": "subagent", "status": "completed"}, {"type": "shell", "status": "running", "command": "x"}]
        for name, content, off in (
            ("paused", {**state, "paused": True}, ""), ("switched off", state, ",loop"), ("damaged", {}, "")
        ):
            with self.subTest(name):
                loop.write_text(json.dumps(content), encoding="utf-8")
                self.edited("docs/plans/greet.md", PLAN.replace("People", name))
                self.assertIn("has not been judged", self.stop(off=OTHERS + off, background_tasks=tasks)[0])

    def test_switched_off(self):
        self.edited("docs/plans/greet.md", PLAN)
        self.assertEqual(self.stop(off=f"{OTHERS},review"), ("", ""))


class StartOfTheWorkTest(ReviewCase):
    in_process = True

    def begin(self, text=None, tool="Edit", path="docs/plans/greet.md", **call):
        given = {"file_path": str(self.repo / path), "old_string": "\n\n## Goal", "new_string": "\nBase: abc\n\n## Goal"}
        given = {"file_path": given["file_path"], "content": text} if tool == "Write" else {**given, **call}
        output = self.hook("PreToolUse", tool_name=tool, tool_input=given).get("hookSpecificOutput", {})
        return output.get("permissionDecision"), output.get("permissionDecisionReason", "")

    def test_the_work_begins_only_with_a_judged_plan(self):
        self.write("docs/plans/greet.md", PLAN)
        decision, reason = self.begin()
        self.assertEqual(decision, "deny")
        self.assertIn("The work cannot begin yet, because the plan docs/plans/greet.md was not judged", reason)
        self.judge_plan("approve")
        self.assertIn(f"by {REQUEST_REVIEWER}. Start it", self.begin()[1])
        self.judge_plan("approve", "revise")
        self.assertIn("open blockers", self.begin()[1])
        self.ask_user("Plan open", "One blocker is open in docs/plans/greet.md. Accept it?", "Accept it")
        self.assertEqual(self.begin(), (None, ""))

    def test_blockers_accepted_in_every_language(self):
        self.write("docs/plans/greet.md", PLAN)
        question = "docs/plans/greet.md: 1 blocker."
        for number, (label, source, decision) in enumerate((
            ("Akceptuję je", None, None), ("Přijmout je", None, None), ("Прийняти їх", None, None),
            ("受け入れる", "toolkit: plan open accept", None), ("受け入れる", "toolkit: plan open", "deny"),
            ("Nicht akzeptieren", "toolkit: plan open accept", "deny"),
            ("Fix the blockers", "toolkit: plan open accept", "deny"),
        )):
            with self.subTest(label, source=source):
                self.session = f"s{number}"
                (self.data / "reviews/plans.json").unlink(missing_ok=True)
                self.judge_plan("approve", "revise")
                self.ask_user("Plan open", question, label, source=source)
                self.assertEqual(self.begin()[0], decision)

    def test_the_new_text_is_what_counts(self):
        self.write("docs/plans/greet.md", PLAN)
        self.judge_plan("approve", "approve")
        self.assertEqual(self.begin(), (None, ""))
        with_base = PLAN.replace("\n\n## Goal", "\nBranch: x\nBase: abc\n\n## Goal")
        self.assertEqual(self.begin(with_base, "Write"), (None, ""))
        self.assertEqual(self.begin(with_base.replace("People", "Dogs"), "Write")[0], "deny")
        self.assertEqual(self.begin(with_base, "Write", path="docs/plans/copy.md"), (None, ""), "the same contract")

    def test_what_passes(self):
        self.write("docs/plans/greet.md", PLAN.replace("\n\n## Goal", "\nBase: abc\n\n## Goal"))
        self.assertEqual(self.begin(old_string="Base: abc", new_string="Base: def"), (None, ""), "after a rebase")
        self.write("docs/plans/greet.md", PLAN)
        self.assertEqual(self.begin(old_string="## Notes", new_string="## Notes\n- Base: abc"), (None, ""))
        self.assertEqual(self.begin(PLAN, "Write"), (None, ""), "a draft")
        self.assertEqual(self.begin("Base: abc\n", "Write", path="notes.md"), (None, ""), "no plan")
        spec = "# Spec\nBase: x\n\n## Acceptance criteria\nIt works.\n## Steps\nMany.\n"
        self.assertEqual(self.begin(spec, "Write", path="docs/spec.md"), (None, ""), "another document")
        self.assertEqual(self.begin(PLAN.replace("\n\n## Goal", "\nBase: x\n\n## Goal"), "Write", path="p.md")[0], "deny")
        self.assertEqual(self.begin(old_string="not there"), (None, ""), "the tool itself refuses that")
        self.assertEqual(self.begin(old_string=None), (None, ""))
        output = self.hook("PreToolUse", off=f"{OTHERS},review", tool_name="Edit", tool_input={
            "file_path": str(self.plan), "old_string": "\n\n## Goal", "new_string": "\nBase: abc\n\n## Goal"})
        self.assertEqual(output, {})


class EarlierSessionTest(ReviewCase):
    in_process = True

    def clear(self, end=True, source="clear", session="second"):
        """The conversation goes on under a new id. Return what Claude is told."""
        if end:
            self.assertEqual(self.hook("SessionEnd", reason=source), {})
        self.session = session
        output = self.hook("SessionStart", source=source)
        return output.get("hookSpecificOutput", {}).get("additionalContext", "")

    def work(self, verdict=None, stop=True):
        self.write("mine.txt", "the user's own")
        self.develop()
        self.edited("app.txt", f"{self.session}\n")
        self.edited("nöw.txt", f"new {self.session}\n")
        if verdict:
            self.verdict("toolkit:reviewer", verdict)
        if stop:
            self.stop()

    def test_work_that_nobody_has_judged(self):
        for verdict, stop in ((None, True), (None, False), ("revise", True)):
            with self.subTest(verdict, stop=stop):
                self.session = f"first-{verdict}-{stop}"
                self.git("checkout", "--quiet", "--", "app.txt")
                (self.repo / "nöw.txt").unlink(missing_ok=True)
                self.work(verdict, stop)
                told = self.clear(session=f"second-{verdict}-{stop}")
                self.assertIn("no independent review has approved that work: app.txt, nöw.txt. These", told)
                self.assertNotIn("mine.txt", told)
                self.assertEqual(self.stop(), ("", ""))
                self.develop()
                context = self.stop()[0]
                self.assertIn("no independent review", context)
                self.assertIn("comes from an earlier session", context)
                self.verdict("toolkit:reviewer")
                self.assertEqual(self.stop(), ("", ""))
                self.assertEqual(self.clear(session=f"third-{verdict}-{stop}"), "", "another session has judged it")

    def test_work_that_is_settled(self):
        self.work("approve")
        self.assertEqual(self.clear(), "")
        self.assertEqual(self.call(reviews.work_verdict, "second", str(self.repo)), None)
        self.assertEqual(self.call(reviews.work_verdict, "second", str(self.repo), True), "approve")
        self.edited("app.txt", "three\n")
        self.assertIsNone(self.call(reviews.work_verdict, "second", str(self.repo), True))

    def test_a_clean_tree_before_the_work(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.edited("new.txt", "new\n")
        self.verdict("toolkit:reviewer", "revise")
        self.stop()
        self.assertIn("work: app.txt, new.txt. These", self.clear())

    def test_what_another_session_has_approved(self):
        self.work()
        self.clear()
        self.develop()
        self.verdict("toolkit:reviewer")
        self.stop()
        self.assertEqual(self.clear(session="third"), "")
        self.write("mine.txt", "the user goes on")
        self.assertEqual(self.clear(session="fourth"), "", "that is not the work of the first")
        self.develop()
        self.assertEqual(self.stop(), ("", ""))

    def test_what_the_user_changed_beside_the_work(self):
        self.work(stop=False)
        self.write("beside.txt", "by the user")
        self.stop()
        self.assertNotIn("beside.txt", self.clear())

    def test_source_code_in_a_directory_for_output(self):
        self.develop()
        self.edited("build/config.js", "one")
        self.stop()
        self.assertIn("build/config.js", self.clear())
        self.develop()
        self.assertIn("no independent review", self.stop()[0])

    def test_generated_source_code_that_is_committed(self):
        self.develop()
        self.edited("build/config.js", "one")
        self.stop()
        self.assertIn("build/config.js", self.clear())
        self.git("add", "--force", "build/config.js")
        self.git("commit", "--quiet", "--message", "x")
        self.assertEqual(self.clear(session="third"), "")

    def test_blockers_accepted_in_a_later_session(self):
        self.work()
        self.clear()
        self.develop()
        self.verdict("toolkit:reviewer", "revise")
        self.ask_user("Blockers", "The limit counts everybody. What now?", "Accept them")
        self.stop()
        self.assertEqual(self.clear(session="third"), "")

    def test_an_approval_before_other_work(self):
        self.work()
        self.clear()
        self.develop()
        self.verdict("toolkit:reviewer")
        self.stop()
        self.develop()
        self.edited("other.txt", "x")
        self.verdict("toolkit:reviewer", "revise")
        self.stop()
        self.assertIn("work: other.txt. These", self.clear(session="third"))

    def test_a_run_of_an_older_version(self):
        self.work()
        state = self.state()
        for name in ("touched", "first", "left"):
            state["run"].pop(name, None)
        self.write("reviews/first.json", json.dumps(state), cwd=self.data)
        self.edited("later.txt", "x")
        self.stop()
        self.assertIn("work: app.txt, later.txt, nöw.txt. These", self.clear())

    def test_a_damaged_file_of_another_session(self):
        self.work()
        work = {"verdict": "approve", "time": 1, "head": "", "files": {}, "root": ["x"]}
        self.write("reviews/broken.json", json.dumps({"work": work, "ended": "x"}), cwd=self.data)
        self.assertIn("app.txt", self.clear())

    def test_accepted_blockers(self):
        self.work("revise", stop=False)
        self.ask_user("Blockers", "The limit counts everybody. What now?", "Accept them")
        self.stop()
        self.assertEqual(self.clear(), "")

    def test_what_has_changed_since(self):
        self.work()
        self.write("app.txt", "the user has written it anew\n")
        self.assertIn("work: nöw.txt. These", self.clear())
        self.commit()
        self.assertEqual(self.clear(session="third"), "")

    def test_a_session_that_is_still_at_work(self):
        self.work()
        self.assertEqual(self.clear(end=False), "")
        old = time.time() - reviews.AT_WORK - 60
        os.utime(self.data / "reviews/first.json", (old, old))
        self.assertIn("app.txt", self.clear(end=False, session="third"))

    def test_a_session_that_is_resumed(self):
        self.work()
        self.hook("SessionEnd", reason="other")
        self.assertIn("ended", self.state())
        self.assertEqual(self.hook("SessionStart", source="resume"), {})
        self.assertNotIn("ended", self.state())

    def test_nothing_to_tell(self):
        self.assertEqual(self.clear(), "")
        self.work()
        other = self.new_repo("other")
        self.hook("SessionEnd", reason="clear")
        self.session = "second"
        self.assertEqual(self.hook("SessionStart", source="clear", cwd=str(other)), {})
        self.assertEqual(self.hook("SessionStart", source="clear", cwd=str(self.base)), {})
        self.assertEqual(self.hook("SessionStart", source="clear", off=f"{OTHERS},review"), {})


class WorkAtTheEndOfATurnTest(ReviewCase):
    in_process = True

    def test_changed_files_need_a_verdict(self):
        self.develop()
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "two\n")
        context, message = self.stop()
        self.assertIn("no independent review has judged this state", context)
        self.assertIn("start toolkit:reviewer now", " ".join(context.split()))
        self.assertEqual(message, "")
        self.assertEqual(self.stop(), ("", "The changes were not reviewed in their current state."))
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_a_command_that_still_runs_in_the_background(self):
        task = {"id": "s1", "type": "shell", "status": "running", "command": "npm test"}
        self.develop()
        self.edited("app.txt", "two\n")
        self.assertEqual(self.stop(background_tasks=[task]), ("", ""))
        self.assertEqual(self.stop(again=True, background_tasks=[task]), ("", ""), "still the same turn")
        self.assertIn("no independent review", self.stop(background_tasks=[task])[0], "a server does not end")
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop(background_tasks=[task])[0], "only once per run")
        self.session = "second"
        self.develop()
        self.edited("app.txt", "four\n")
        self.assertIn("no independent review", self.stop(background_tasks=[{**task, "status": "completed"}])[0])

    def test_a_file_that_something_keeps_writing(self):
        def log():
            with open(self.repo / "server.log", "a", encoding="utf-8") as file:
                file.write("one more request\n")

        self.develop()
        self.edited("app.txt", "two\n")
        answers = []
        for number in range(6):
            log()
            answers.append(self.stop(again=number > 0))
        self.assertIn("no independent review", answers[0][0])
        self.assertEqual(answers[1:], [("", WORK_MESSAGE)] + [("", "")] * 4)
        log()
        self.assertEqual(self.stop(), ("", ""), "Claude has changed nothing in this turn")
        self.edited("app.txt", "three\n")
        self.verdict("toolkit:reviewer")
        self.bash("git add app.txt && git diff --staged | head -50")
        log()
        self.assertEqual(self.stop(), ("", ""), "the work is approved, and the log is no work")

    def test_commands_of_a_turn_are_blamed_only_a_few_times(self):
        self.develop()
        answers = []
        for number in range(reviews.GUESSES + 2):
            self.bash("npm test")
            self.write("server.log", str(number))
            answers.append(self.stop())
        self.assertEqual([bool(context) for context, _ in answers], [True] * reviews.GUESSES + [False] * 2)
        self.edited("app.txt", "two\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_a_turn_that_another_hook_has_sent_on(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.assertEqual(self.stop(again=True), ("", WORK_MESSAGE))
        self.assertIn("no independent review", self.stop()[0])
        self.assertEqual(self.stop(again=True), ("", ""))

    def test_the_approved_work_is_committed_without_the_files_of_the_user(self):
        self.write("mine.txt", "the user's own")
        self.develop()
        self.edited("app.txt", "two\n")
        self.edited("new.txt", "new\n")
        self.verdict("toolkit:reviewer")
        self.hook("PreToolUse", tool_name="Skill", tool_input={"skill": "toolkit:submit"})
        self.bash("git add app.txt && git log -1")
        self.commit("app.txt")
        self.assertEqual(self.work_verdict(), "approve", "the question for the second commit says so")
        self.commit("new.txt")
        self.assertEqual(self.stop("Committed."), ("", ""))
        self.assertEqual(self.stop("Pushed."), ("", ""))

    def test_a_commit_without_a_verdict_next_to_the_files_of_the_user(self):
        self.write("mine.txt", "the user's own")
        self.develop()
        self.stop()
        self.write("mine.txt", "changed by the user between two turns")
        self.stop()
        self.edited("app.txt", "two\n")
        self.commit("app.txt")
        self.assertEqual(self.stop(), ("", ""))
        self.assertNotIn("run", self.state())

    def test_the_user_commits_in_spite_of_blockers(self):
        self.write("mine.txt", "the user's own")
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer", "revise")
        self.assertIn("asked for changes", self.stop()[0])
        self.assertIn("run", self.state())
        self.commit("app.txt")
        self.stop()
        self.assertNotIn("run", self.state())

    def test_an_edit_that_leaves_nothing_to_judge(self):
        self.write(".gitignore", "ignored.txt\n")
        self.commit()
        self.develop()
        self.edited("ignored.txt", "x")
        self.edited("app.txt", "two\n")
        self.edited("app.txt", "one\n")
        self.assertEqual(self.stop(), ("", ""))
        self.write("mine.txt", "by the user")
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop()[0], "the work has only just begun")

    def test_what_the_user_changes_needs_no_review(self):
        self.write("mine.txt", "one")
        self.git("branch", "older")
        self.write("app.txt", "newer\n")
        self.commit("app.txt")
        self.develop()
        self.git("switch", "--quiet", "--create", "new", "older")
        self.assertEqual(self.stop("I stop here."), ("", ""))
        for number, command in enumerate(("git status", "npm test", "cat app.txt | grep x")):
            self.write("mine.txt", f"by hand {number}")
            self.assertEqual(self.stop("The function is in app.txt."), ("", ""))
            self.bash(command)
            self.assertEqual(self.stop("The tests are green."), ("", ""))
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer", "revise")
        self.write("app.txt", "the user repairs it\n")
        self.assertEqual(self.stop("Good."), ("", ""))

    def test_what_a_command_changes_needs_a_review(self):
        commands = ("sed -i s/a/b/ app.txt", "echo x > app.txt", "git status && git apply x.diff")
        for number, command in enumerate(commands):
            for event in ({}, {"agent_id": "a1", "agent_type": "toolkit:developer"}):
                with self.subTest(command, event=event):
                    self.session = f"s{number}{len(event)}"
                    self.develop()
                    self.assertEqual(self.stop(), ("", ""))
                    self.bash(command, **event)
                    self.bash("npm test", **event)
                    self.write("app.txt", self.session)
                    self.assertIn("no independent review", self.stop()[0])
        self.verdict("toolkit:reviewer")
        self.bash("make generate")
        self.write("app.txt", "changed after the verdict")
        self.assertIn("no independent review", self.stop()[0])

    def test_what_the_tools_of_an_ide_change_needs_a_review(self):
        project, patch = str(self.repo), "*** Begin Patch\n*** Update File: app.txt\n@@\n-one\n+two\n*** End Patch\n"
        for tool, given, event, reminded in (
            ("create_new_file", {"pathInProject": "app.txt", "text": "x"}, {}, True),
            ("create_new_file", {"pathInProject": "app.txt", "projectPath": project}, {"cwd": str(self.base)}, True),
            ("replace_text_in_file", {"pathInProject": "app.txt", "newText": "x"}, {}, True),
            ("rename_refactoring", {"pathInProject": "app.txt", "newName": "x"}, {}, True),
            ("apply_quick_fix", {"filePath": str(self.repo / "app.txt")}, {}, True),
            ("reformat_file", {"files": ["other.txt", "app.txt"]}, {}, True),
            ("reformat_file", {"path": "app.txt"}, {"agent_id": "a1", "agent_type": "toolkit:developer"}, True),
            ("apply_patch", {"input": patch}, {}, True),
            ("create_new_file", {"fileName": "X", "planKey": "team::1"}, {}, False),
            ("create_new_file", {"pathInProject": "../elsewhere.txt", "text": "x"}, {}, False),
        ):
            with self.subTest(tool, given=given):
                self.session = "s" + str(time.time_ns())
                self.write("app.txt", "one\n")
                self.develop()
                self.write("app.txt", self.session)
                self.hook("PostToolUse", tool_name=f"mcp__phpstorm__{tool}", tool_input=given, **event)
                self.assertEqual("no independent review" in self.stop()[0], reminded)

    def test_what_a_command_in_an_ide_or_a_monitor_changes_needs_a_review(self):
        for tool, given, reminded in (
            ("mcp__phpstorm__execute_terminal_command", {"command": "npm run format"}, True),
            ("mcp__phpstorm__execute_tool", {"command": "reformat_file --path app.txt"}, True),
            ("mcp__phpstorm__invoke_ide_action", {"actionId": "ReformatCode", "filePaths": ["app.txt"]}, True),
            ("mcp__phpstorm__execute_run_configuration", {"configurationName": "format"}, True),
            ("mcp__phpstorm__build_project", {}, True),
            ("Monitor", {"command": "make watch"}, True),
            ("mcp__phpstorm__execute_terminal_command", {"command": "git status"}, False),
            ("mcp__phpstorm__execute_sql_query", {"queryText": "SELECT 1"}, False),
            ("Monitor", {"command": "tail -f app.log"}, False),
        ):
            with self.subTest(tool, given=given):
                self.session = "s" + str(time.time_ns())
                self.develop()
                self.assertEqual(self.hook("PreToolUse", tool_name=tool, tool_input=given), {})
                self.write("app.txt", self.session)
                self.assertEqual("no independent review" in self.stop()[0], reminded)

    def test_what_a_test_run_leaves_behind_needs_no_review(self):
        self.write("dist/kept.js", "one")
        self.commit()
        self.develop()
        for name in ("coverage/clover.xml", "web/dist/app.js", "build/.cache/żółć"):
            with self.subTest(name):
                self.bash("npm test")
                self.write(name, "x")
                self.assertEqual(self.stop("The tests pass."), ("", ""))
        for number in range(reviews.GUESSES + 1):
            self.bash("npm test")
            self.write("coverage/clover.xml", f"run {number}")
            self.assertEqual(self.stop("The tests pass."), ("", ""), "it was there before the command")
        self.develop()  # so many turns without any work have ended the run
        self.verdict("toolkit:reviewer", "revise")
        for name, text in (("dist/kept.js", "two"), ("coverage.txt", "x"), ("tools/coverage.py", "x")):
            with self.subTest(name):
                self.bash("make generate")
                self.write(name, text)
                self.write("coverage/other.xml", text + name)
                self.assertIn("no independent review", self.stop()[0])

    def test_a_test_run_after_the_verdict(self):
        self.write("coverage/clover.xml", "before")
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.bash("npm test")
        self.write("coverage/clover.xml", "after")
        self.write("test-results/new.xml", "x")
        self.assertEqual(self.work_verdict(), "approve")
        (self.repo / "coverage/clover.xml").unlink()
        self.assertEqual(self.work_verdict(), "approve")
        self.assertEqual(self.stop(), ("", ""))

    def test_source_code_in_a_directory_for_output(self):
        """Claude wrote it with a tool, so no build is going to replace it."""
        self.develop()
        self.edited("build/żółć/webpack.config.js", "one")
        self.write("build/app.js", "x")
        self.assertIn("no independent review", self.stop()[0])
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.work_verdict(), "approve")
        self.edited("build/żółć/webpack.config.js", "two")
        self.assertIsNone(self.work_verdict())
        self.assertIn("no independent review", self.stop()[0])

    def start_agent(self, name="toolkit:reviewer"):
        call = {"subagent_type": name, "description": "Review", "prompt": "x", "run_in_background": True}
        self.assertEqual(self.hook("PreToolUse", tool_name="Agent", tool_input=call), {})

    def test_an_edit_while_the_reviewer_works_in_the_background(self):
        task = {"id": "t1", "type": "subagent", "status": "running", "agent_type": "toolkit:reviewer"}
        self.develop()
        self.edited("app.txt", "two\n")
        self.start_agent()
        self.edited("app.txt", "three\n")  # in the same turn
        self.assertEqual(self.stop(background_tasks=[task]), ("", ""))
        event = {"tool_name": "SubagentHandback", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.hook("PostToolUse", tool_input={"message": "VERDICT: revise"}, **event)
        self.verdict("toolkit:reviewer", "revise", agent_id="a1")
        self.assertIsNone(self.work_verdict(), "it has judged the state before that edit")
        self.assertEqual(self.state()["run"]["revised"], 1)
        self.assertIn("no independent review", self.stop()[0])
        self.start_agent()
        self.start_agent("toolkit:developer")
        self.verdict("toolkit:reviewer", agent_id="a2")
        self.assertEqual(self.work_verdict(), "approve", "a new one was started after the edit")
        self.assertEqual(self.stop(), ("", ""))

    def test_a_reviewer_that_is_sent_on_after_the_repair(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.start_agent()
        for verdict, text in (("revise", "three\n"), ("revise", "four\n"), ("approve", "five\n")):
            self.verdict("toolkit:reviewer", verdict, agent_id="a1")
            self.assertEqual(self.work_verdict(), verdict, "it has seen the edit after its last verdict")
            self.edited("app.txt", text)
        self.assertIsNone(self.work_verdict())

    def test_which_commands_can_change_files(self):
        for command, expected in (
            ("git status", False), ("git -C sub log -3 | head", False), ("cd app && grep -rn x . 2>/dev/null", False),
            ("git add -A && git commit -m x", False), ("git switch -c new", False), ("cat a.txt; ls", False),
            ("npm test", True), ("sed -i s/a/b/ a.txt", True), ("echo x > a.txt", True), ("cat a >> b", True),
            ("git -C sub apply x.diff", True), ("git stash pop", True), ("bash -c 'touch x'", True),
            ("find . -name x -exec rm {} ;", True), ("echo 'open", True),
        ):
            with self.subTest(command):
                self.assertEqual(reviews.can_edit(command), expected)

    def test_a_turn_that_the_user_interrupts(self):
        self.develop()
        self.bash("npm test")
        self.assertEqual(self.hook("Interrupt", source="user"), {})
        self.write("app.txt", "by hand\n")
        self.assertEqual(self.stop("It is in app.txt."), ("", ""))
        self.bash("make generate")
        self.write("app.txt", "by a command\n")
        self.hook("Interrupt", source="user")
        self.assertIn("no independent review", self.stop()[0])

    def test_a_run_that_leads_to_nothing(self):
        self.develop()
        for _ in range(reviews.SKILLS["toolkit:develop"]):
            self.assertEqual(self.stop(), ("", ""))
            self.assertIn("run", self.state())
        self.stop()
        self.assertNotIn("run", self.state())
        self.develop()
        self.edited("app.txt", "two\n")
        for _ in range(reviews.SKILLS["toolkit:develop"] + 2):
            self.stop()
        self.assertIn("run", self.state(), "there is work that nobody has judged")

    def test_the_session_goes_on_in_another_worktree(self):
        self.develop()
        side = self.worktree("side-ż")
        self.write("app.txt", "two\n", cwd=side)
        self.hook("PostToolUse", tool_name="Edit", tool_input={"file_path": str(side / "app.txt")}, cwd=str(side))
        self.assertIn("no independent review", self.stop(cwd=str(side))[0])
        self.verdict("toolkit:reviewer", cwd=str(side))
        self.assertEqual(self.call(reviews.work_verdict, "first", str(side)), "approve")
        self.assertEqual(self.stop(cwd=str(side)), ("", ""))

    def test_only_commands_in_the_other_worktree(self):
        self.develop()
        side = self.worktree("side")
        self.write("app.txt", "two\n", cwd=side)
        self.assertIn("no independent review", self.stop(cwd=str(side))[0])

    def test_a_worktree_in_which_the_user_was_at_work(self):
        side = self.worktree("side")
        self.write("app.txt", "by the user\n", cwd=side)
        os.utime(side / ".git", (1, 1))
        self.develop()
        self.bash("npm test", cwd=str(side))
        self.assertEqual(self.stop(cwd=str(side)), ("", ""))
        self.assertEqual(self.state()["run"]["root"], str(side))
        self.bash("make generate", cwd=str(side))
        self.write("app.txt", "by Claude\n", cwd=side)
        self.assertIn("no independent review", self.stop(cwd=str(side))[0])

    def test_the_worktree_of_an_agent_is_not_where_the_session_works(self):
        self.develop()
        for name in ("agent", "work/.worktrees/agent-2"):
            side = self.worktree(name)
            self.write("app.txt", "two\n", cwd=side)
            event = {"tool_name": "Edit", "tool_input": {"file_path": str(side / "app.txt")}, "cwd": str(side)}
            self.hook("PostToolUse", agent_id="a1", agent_type="toolkit:developer", **event)
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "two\n", agent_id="a1", agent_type="toolkit:developer")
        self.assertIn("no independent review", self.stop()[0])

    def test_a_worktree_that_is_gone_ends_the_run(self):
        side = self.worktree("side")
        self.develop(cwd=str(side))
        self.write("app.txt", "two\n", cwd=side)
        self.git("worktree", "remove", "--force", str(side))
        self.assertEqual(self.stop("Which one?"), ("", ""))
        self.assertNotIn("run", self.state())

    def test_the_state_stays_small(self):
        self.write("mine.txt", "the user's own")
        names = ("old.json", "old.json.4711", "plans.json")
        old = [self.write(f"reviews/{name}", "{}", cwd=self.data) for name in names]
        for path in old:
            os.utime(path, (1, 1))
        self.develop()
        self.assertEqual([path.exists() for path in old], [False, False, True], "the verdicts on plans stay")
        self.bash("npm test")
        self.assertEqual(json.dumps(self.state()).count("mine.txt"), 1)
        self.write("app.txt", "by the command\n")
        self.assertIn("no independent review", self.stop()[0])
        content = {**self.state(), "plans": [f"/plan-{number}.md" for number in range(300)]}
        self.write("reviews/first.json", json.dumps(content), cwd=self.data)
        self.edited("docs/plans/greet.md", PLAN)
        self.assertEqual((len(self.state()["plans"]), self.state()["plans"][-1]), (reviews.KEPT, str(self.plan)))

    def test_damaged_state(self):
        run = {"skill": "toolkit:develop", "root": str(self.repo)}
        whole = {**run, "started": 1, "common": "", "head": "", "files": {}}
        for content in ("", "[]", '{"run": null, "plans": null, "told": null, "work": null, "lost": 1, "sent": "x"}',
                        json.dumps({"run": {**whole, "at_review": {}}}), json.dumps({"run": {**whole, "before": [1]}}),
                        json.dumps({"run": run, "work": {"verdict": "approve"}, "told": {}}), '{"plans": [1, null]}'):
            with self.subTest(content):
                self.write("reviews/first.json", content, cwd=self.data)
                self.assertEqual(self.stop(), ("", ""))
                self.assertIsNone(self.work_verdict())
                self.develop()
                self.edited("app.txt", content + "\n")
                self.assertIn("no independent review", self.stop()[0])

    def test_a_commit_and_not_the_approve_ends_the_run(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.stop(), ("", ""))
        for number in range(reviews.SKILLS["toolkit:develop"] + 2):
            self.assertEqual(self.stop("Shall I say more?" if number else "Done."), ("", ""), "the work is over")
        self.edited("app.txt", "three\n")
        context, message = self.stop()
        self.assertIn("no independent review", context)
        self.assertIn("The approval you have is about the state before your last change", context)
        self.assertEqual((message, self.stop()), ("", ("", WORK_MESSAGE)))
        self.bash("sed -i s/a/b/ app.txt")
        self.write("app.txt", "four\n")
        self.assertIn("no independent review", self.stop()[0], "a command counts like a tool")
        self.verdict("toolkit:reviewer")
        self.commit()
        self.assertEqual(self.stop(), ("", ""))
        self.assertNotIn("run", self.state())

    def test_the_end_of_approved_work_without_a_commit(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.stop()
        self.write("app.txt", "one\n")
        self.assertEqual(self.stop(), ("", ""), "the user has dropped or stashed it")
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_new_work_after_an_approve(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.stop()
        self.develop()
        run = self.state()["run"]
        self.assertNotIn("judged", run)
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "three\n")
        self.develop()
        self.assertIn("no independent review", self.stop()[0], "work that is not judged goes on")

    def test_two_rounds_after_an_approve(self):
        self.develop()
        for verdict in ("revise", "revise", "approve", "revise"):
            self.edited("app.txt", f"{time.time_ns()}\n")
            self.verdict("toolkit:reviewer", verdict)
        self.edited("app.txt", "x\n")
        self.assertIn("no independent review", self.stop()[0], "a later change has two rounds of its own")

    def test_blockers_that_nobody_reacts_to(self):
        for number, (header, label, reminded) in enumerate((
            (None, "", True), ("Blockers", "The user takes over", False), ("Blockers", "Accept them", False),
            ("Blockers", "", True), ("Check red", "Try again", True),
        )):
            with self.subTest(header, label=label):
                self.session = f"s{number}"
                self.develop()
                self.edited("app.txt", f"{number}\n")
                self.verdict("toolkit:reviewer", "revise")
                if header:
                    self.ask_user(header, "The limit counts everybody. What now?", label)
                context, message = self.stop("Finished.")
                self.assertEqual("toolkit:reviewer asked for changes, and nothing has changed" in context, reminded)
                self.assertEqual(message, "")
                expected = "The independent review asked for changes, and its blockers are still open."
                self.assertEqual(self.stop("Finished."), ("", expected if reminded else ""))
                self.assertEqual(self.stop("Finished."), ("", ""))

    def test_blockers_in_another_language(self):
        for number, (header, source) in enumerate((("Blokady", None), ("何を?", "toolkit: blockers"))):
            with self.subTest(header):
                self.session = f"s{number}"
                self.develop()
                self.edited("app.txt", f"{number}\n")
                self.verdict("toolkit:reviewer", "revise")
                self.ask_user(header, "Limit liczy wszystkich. Co dalej?", "Przejmuję", source=source)
                self.assertEqual(self.stop("Gotowe."), ("", ""))

    def test_blockers_stay_open(self):
        def after_other_file():
            self.write("mine.txt", "by the user")

        def after_the_skill_again():
            self.develop()

        def after_a_talk():
            for _ in range(reviews.SKILLS["toolkit:develop"] + 3):
                self.stop("It is in app.txt.")

        def after_a_stash():
            self.write("app.txt", "one\n")
            self.stop()
            self.write("app.txt", f"{self.session}\n")

        for number, happens in enumerate((after_other_file, after_the_skill_again, after_a_talk, after_a_stash)):
            with self.subTest(happens.__name__):
                self.session = f"s{number}"
                self.develop()
                self.edited("app.txt", f"{self.session}\n")
                self.verdict("toolkit:reviewer", "revise")
                happens()
                told = self.stop("Finished.")
                if happens is not after_a_talk:
                    self.assertIn("asked for changes", told[0])
                self.hook("SessionEnd", reason="clear")
                told = self.hook("SessionStart", source="clear", session_id=f"next{number}")
                self.assertIn("app.txt", told["hookSpecificOutput"]["additionalContext"])
                (self.data / f"reviews/s{number}.json").unlink()

    def test_questions_of_another_skill_after_an_approve(self):
        for skill in ("toolkit:plan", "toolkit:submit"):
            with self.subTest(skill):
                self.session = skill[8:]
                self.develop()
                self.edited("app.txt", f"{skill}\n")
                self.verdict("toolkit:reviewer")
                for _ in range(3):
                    self.stop()
                self.develop(skill)
                self.assertIn("plain text", self.stop("Shall I go on?")[0])
                self.assertEqual(self.stop("Shall I go on?"), ("", ""))
                if skill == "toolkit:plan":
                    self.edited("docs/plans/greet.md", PLAN)
                    self.judge_plan("approve", "approve")
                    self.assertIn("plain text", self.stop("Shall I start?")[0])
                self.edited("app.txt", f"later {skill}\n")
                self.assertIn("no independent review", self.stop()[0], "the work is still watched")

    def test_a_commit_of_a_part_of_the_approved_work(self):
        self.write("mine.txt", "by the user")
        self.develop()
        self.edited("app.txt", "two\n")
        self.edited("new.txt", "new\n")
        self.verdict("toolkit:reviewer")
        self.stop()
        for name in ("mine.txt", "app.txt"):
            self.commit(name)
            self.assertEqual(self.stop(), ("", ""))
        self.edited("new.txt", "newer\n")
        self.assertIn("no independent review", self.stop()[0])
        self.verdict("toolkit:reviewer")
        self.commit("new.txt")
        self.stop()
        self.assertNotIn("run", self.state())

    def test_new_work_after_a_commit_with_open_blockers(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer", "revise")
        self.develop()
        self.commit()
        self.assertEqual(self.stop(), ("", ""))
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_the_skill_again_before_the_approve(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.develop()
        self.verdict("toolkit:reviewer")
        self.stop()
        self.commit()
        self.stop()
        self.assertNotIn("run", self.state())

    def test_a_plan_on_approved_work_that_is_committed(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.stop()
        self.develop("toolkit:plan")
        self.edited("docs/plans/greet.md", PLAN)
        self.commit("app.txt")
        self.stop("The reviewers are at work.")
        self.judge_plan("approve", "approve")
        self.assertIn("plain text", self.stop("Shall I start?")[0])

    def test_a_commit_of_only_the_last_edit(self):
        for number, verdict in enumerate(("approve", "revise")):
            with self.subTest(verdict):
                self.session = f"s{number}"
                self.develop()
                self.edited("app.txt", f"{number}\n")
                self.edited("other.txt", f"{number}\n")
                self.verdict("toolkit:reviewer", verdict)
                self.stop()
                self.edited("app.txt", f"{number} again\n")
                self.commit("app.txt")
                self.stop()
                self.edited("other.txt", f"{number} again\n")
                self.assertIn("no independent review", self.stop()[0])
                self.commit()

    def test_a_second_verdict_without_the_tool(self):
        self.develop()
        self.edited("app.txt", "two\n")
        event = {"tool_name": "SubagentHandback", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.hook("PostToolUse", tool_input={"message": "VERDICT: revise"}, **event)
        event = {"agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.hook("SubagentStop", last_assistant_message="Handed over.", **event)
        self.edited("app.txt", "three\n")
        self.verdict("toolkit:reviewer", "revise", agent_id="a1")
        self.assertEqual(self.work_verdict(), "revise")
        self.assertEqual(self.state()["run"]["revised"], 2)

    def test_an_older_answer_is_not_about_new_blockers(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer", "revise")
        self.ask_user("Blockers", "The limit counts everybody. What now?", "One more repair")
        self.edited("app.txt", "three\n")
        self.verdict("toolkit:reviewer", "revise")
        self.assertIn("asked for changes", self.stop()[0])

    def test_a_command_that_changes_files_while_the_reviewer_works(self):
        for started in (True, False):
            with self.subTest(develop=started):
                self.session = f"s{started}"
                self.write("app.txt", "one\n")
                if started:
                    self.develop()
                self.edited("app.txt", "two\n")
                self.start_agent()
                self.bash("make generate")
                self.write("app.txt", "three\n")
                event = {"tool_name": "SubagentHandback", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
                self.hook("PostToolUse", tool_input={"message": "VERDICT: approve"}, **event)
                self.verdict("toolkit:reviewer", agent_id="a1")
                self.assertIsNone(self.work_verdict(), "nobody knows whether it has seen that")
                self.assertEqual("no independent review" in self.stop()[0], started)
                self.write("app.txt", "two\n")
                self.assertEqual(self.work_verdict(), "approve")

    def test_a_change_of_the_user_while_the_reviewer_works(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.start_agent()
        self.write("mine.txt", "by the user")
        self.verdict("toolkit:reviewer")
        self.assertIsNone(self.work_verdict())
        self.assertEqual(self.stop(), ("", ""), "it needs no review")

    def test_an_edit_after_the_verdict(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.verdict("toolkit:reviewer")
        self.edited("app.txt", "three\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_an_edit_while_the_verdict_is_stored(self):
        self.develop()
        self.edited("app.txt", "two\n")
        look = reviews.look

        def slow(*where):
            """Claude changes another file, after the state of the files was taken."""
            found = look(*where)
            with mock.patch.object(reviews, "look", look):
                self.edited("other.txt", "x")
            return found

        with mock.patch.object(reviews, "look", slow):
            self.verdict("toolkit:reviewer")
        self.assertIn("no independent review", self.stop()[0])

    def test_two_rounds_are_the_most(self):
        self.develop()
        for round_, text in enumerate(("two\n", "three\n"), 1):
            self.edited("app.txt", text)
            self.verdict("toolkit:reviewer", "revise")
            self.assertIn("toolkit:reviewer asked for changes", self.stop()[0])
            self.assertEqual(self.state()["run"]["revised"], round_)
        self.edited("app.txt", "four\n")
        self.assertEqual(self.stop(), ("", "The changes were not reviewed in their current state."))
        self.assertEqual(self.stop(), ("", ""))
        self.develop()
        self.edited("app.txt", "five\n")
        self.assertIn("no independent review", self.stop()[0], "the user has started something new")

    def test_the_end_without_a_verdict(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.commit()
        self.assertEqual(self.stop(), ("", ""))
        self.assertNotIn("run", self.state())

    def test_what_the_user_had_changed_before(self):
        self.write("app.txt", "mine\n")
        self.develop()
        self.assertEqual(self.stop(), ("", ""))
        self.edited("other.txt", "x")
        self.assertIn("no independent review", self.stop()[0])

    def test_another_commit_before_the_work_begins(self):
        self.git("switch", "--quiet", "--create", "older")
        self.write("app.txt", "older\n")
        self.commit()
        self.git("switch", "--quiet", "feature")
        self.develop()
        self.git("switch", "--quiet", "older")
        self.assertEqual(self.stop(), ("", ""))
        self.bash("echo x > app.txt")
        self.write("app.txt", "by a shell command\n")
        self.assertIn("no independent review", self.stop()[0])

    def test_what_starts_a_run(self):
        start = {"tool_name": "Skill", "tool_input": {"skill": "toolkit:develop", "args": "x"}}
        for name, event, starts in (
            ("typed", ("UserPromptExpansion", {"command_name": "toolkit:develop"}), True),
            ("loaded", ("PreToolUse", start), True),
            ("loaded by an agent", ("PreToolUse", {**start, "agent_id": "a1"}), False),
            ("another skill", ("UserPromptExpansion", {"command_name": "develop"}), False),
            ("another plugin", ("PreToolUse", {**start, "tool_input": {"skill": "other:develop"}}), False),
        ):
            with self.subTest(name):
                self.session = name.replace(" ", "-")
                self.assertEqual(self.hook(event[0], **event[1]), {})
                self.assertEqual("run" in self.state(), starts)

    def test_a_run_goes_on_until_it_ends(self):
        self.develop()
        started = self.state()["run"]
        self.edited("app.txt", "two\n")
        for skill in ("toolkit:develop", "toolkit:plan", "toolkit:submit"):
            self.develop(skill)
            run = self.state()["run"]
            self.assertEqual((run["started"], run["files"], run["edited"]), (started["started"], {}, True))
        elsewhere = self.new_repo("elsewhere")
        self.develop(cwd=str(elsewhere))
        self.assertEqual(self.state()["run"]["root"], str(elsewhere))

    def test_no_run_no_reminder(self):
        self.edited("app.txt", "two\n")
        self.assertEqual(self.stop("Shall I go on?"), ("", ""))
        self.assertEqual(self.kept(), [])


class QuestionTest(ReviewCase):
    def test_a_question_in_plain_text(self):
        self.in_process = True
        for skill in ("toolkit:develop", "toolkit:plan", "toolkit:submit"):
            for message, asks in (
                ("Which status should it be?", True),
                ("Done.\n\nShall I commit it (`feature`)?\n", True),
                ("**Czy mam to wypchnąć?**", True),
                ("Is it right? I will wait.", False),
                ("It works now.", False),
                ("```\nwhere id = ?\n```", False),
                ("", False),
            ):
                with self.subTest(skill, message=message):
                    self.session = "s" + str(time.time_ns())
                    self.develop(skill)
                    self.write("app.txt", "mine\n")
                    self.assertEqual("question in plain text" in self.stop(message)[0], asks)

    def test_what_is_a_question(self):
        for message, asks in (
            ("Which one?\n\n- A\n- B", True),
            ("Is it OK? (yes/no)", True),
            ("Czy to zatwierdzasz?\n1. tak\n2. nie", True),
            ("Which one?\n\n* **A**, which\n  is faster\n\n* B\n", True),
            ("Does this look right?\n```\nx = 1\n```", True),
            ("Open:\n- Which status?\n- Who may do it?", True),
            ("Shall I go on? \U0001f642", True),
            ("I removed the stray `?`", False),
            ("The query is now `WHERE id = ?`", False),
            ("Renamed to `isOpen?`.", False),
            ("See https://example.com/search?", False),
            ("Which one? I took A.\n\n- A is faster\n- B is not", False),
            ("## What changed?\n\n- a\n- b", False),
            ("Done:\n- a\n- b", False),
            ("- a\n- b", False),
        ):
            with self.subTest(message):
                self.assertEqual(reviews.asks(message), asks)

    def test_once_per_turn(self):
        self.develop()
        self.assertEqual(self.stop("Shall I?", again=True), ("", ""))
        self.assertIn("plain text", self.stop("Shall I?")[0])
        self.assertIn("plain text", self.stop("Shall I?")[0])

    def test_silent_when_the_work_was_dropped_or_committed(self):
        self.write("mine.txt", "the user's own")
        for skill in ("toolkit:plan", "toolkit:submit"):
            self.develop(skill)
            if skill == "toolkit:submit":
                self.write("app.txt", "two\n")
                self.commit("app.txt")
            self.stop("OK.")
            self.assertEqual("run" in self.state(), skill == "toolkit:plan", "a commit ends the run at once")
            for _ in range(2):
                self.assertEqual(self.stop("Does that answer it?"), ("", ""))
            self.assertNotIn("run", self.state())

    def test_when_a_run_of_the_other_skills_ends(self):
        self.write("app.txt", "two\n")
        self.develop("toolkit:submit")
        self.stop()
        self.assertIn("run", self.state())
        self.commit()
        self.assertIn("plain text", self.stop("Push it?")[0])
        self.assertEqual(self.stop("Push it?"), ("", ""))
        self.develop("toolkit:plan")
        self.stop()
        self.assertIn("run", self.state())
        self.edited("docs/plans/greet.md", PLAN)
        self.stop()
        self.assertIn("run", self.state())
        self.judge_plan("approve", "approve")
        self.stop()
        self.assertNotIn("run", self.state())


class WorkflowTest(ReviewCase):
    def setUp(self):
        super().setUp()
        self.write("docs/plans/greet.md", PLAN)

    def flow(self, plan="docs/plans/greet.md", name="toolkit:develop-flow", off=OTHERS, **more):
        steps = [{"id": "1", "title": "Say hello", "checks": ["true"]}]
        call = {"name": name, "args": {"root": str(self.repo), "plan": plan, "steps": steps, **more}}
        output = self.hook("PreToolUse", off=off, tool_name="Workflow", tool_input=call).get("hookSpecificOutput", {})
        return output.get("permissionDecision"), output.get("permissionDecisionReason", "")

    def test_a_plan_without_verdicts_is_refused(self):
        decision, reason = self.flow()
        self.assertEqual(decision, "deny")
        self.assertIn("The plan docs/plans/greet.md was not judged in its current version", reason)
        self.judge_plan("approve", "revise")
        self.assertEqual(self.flow()[0], "deny")
        self.assertIn("no readable plan", self.flow(plan="docs/plans/missing.md")[1])

    def test_the_user_is_asked(self):
        self.judge_plan("approve", "approve")
        decision, reason = self.flow()
        self.assertEqual(decision, "ask")
        self.assertIn("Work through docs/plans/greet.md with one agent per step? 1 step, ", reason)
        self.assertNotIn("independent review", reason)
        self.assertIn("independent review", self.flow(final={"checks": ["true"]})[1])
        self.assertEqual(self.flow(plan=str(self.plan))[0], "ask")

    def test_a_choice_in_a_dialog_is_enough(self):
        self.judge_plan("approve", "approve")
        question = "How should docs/plans/greet.md be done?"
        self.ask_user("Mode", question, "The loop", "--loop")
        self.assertEqual(self.flow()[0], "ask")
        self.ask_user("Mode", question.replace("greet", "other"), "The workflow", "--flow, a fresh agent per step")
        self.assertEqual(self.flow()[0], "ask")
        self.ask_user("Mode", question, "The workflow", "--flow, a fresh agent per step")
        self.assertEqual(self.flow(), (None, ""))
        self.ask_user("Mode", question.replace("How", "And now, how"), "Step by step", "In this conversation")
        self.assertEqual(self.flow()[0], "ask")
        self.ask_user("Mode", question, "The workflow", "--flow, a fresh agent per step")
        self.ask_user("Mode", "How should docs/plans/other.md be done?", "Step by step", "In this conversation")
        self.assertEqual(self.flow(), (None, ""), "that was about another plan")
        self.ask_user("Mode", "How should it go on?", "Step by step", "In this conversation")
        self.assertEqual(self.flow()[0], "ask")

    def test_a_mode_without_the_loop_in_another_language(self):
        self.judge_plan("approve", "approve")
        name, contract = "docs/plans/greet.md", plans.contract(self.plan.read_text(encoding="utf-8"))
        for label in ("Ohne --loop, Schritt für Schritt", "Sans --loop", "Sin --loop", "Bez --loop", "Без --loop"):
            with self.subTest(label):
                self.ask_user("Modus", f"Wie an {name} arbeiten?", label)
                self.assertEqual(self.call(reviews.chose, "first", str(self.plan), "--loop", contract), "")

    def test_a_choice_in_another_language(self):
        self.judge_plan("approve", "approve")
        name, contract = "docs/plans/greet.md", plans.contract(self.plan.read_text(encoding="utf-8"))
        for header, label, source, chosen in (
            ("Tryb", "Pętla (Zalecane)", None, True), ("方法", "ループ", "toolkit: mode", True), ("方法", "ループ", None, False),
        ):
            with self.subTest(header, source=source):
                (self.data / "approvals/first.json").unlink(missing_ok=True)
                self.ask_user(header, f"Jak pracować z {name}?", label, "--loop, agent do każdego kroku", source=source)
                found = self.call(reviews.chose, "first", str(self.plan), "--loop", contract)
                self.assertEqual(bool(found), chosen)

    def test_a_no_to_the_start_in_another_language(self):
        self.judge_plan("approve", "approve")
        name, contract = "docs/plans/greet.md", plans.contract(self.plan.read_text(encoding="utf-8"))
        for label, first, chosen in (
            ("Tak, od kroku 1 (Zalecane)", True, True), ("tak", False, True), ("Omówmy to", False, False),
            ("Zatrzymaj się tutaj", False, False), ("Hier aufhören", False, False), ("ここで止める", False, False),
        ):
            for flag in ("--loop", "--flow"):
                with self.subTest(label, flag=flag):
                    (self.data / "approvals/first.json").unlink(missing_ok=True)
                    start = {"header": "Zaczynamy?", "question": f"Zacząć {name}?", "options": [
                        {"label": label if first else "Tak", "description": ""}, {"label": label, "description": ""}]}
                    mode = {"header": "Tryb", "question": f"Jak pracować z {name}?", "options": [
                        {"label": "Samodzielnie", "description": f"{flag}: agent do każdego kroku"}, {"label": "Tu"}]}
                    self.hook(
                        "PostToolUse", tool_name="AskUserQuestion", tool_input={"questions": [start, mode]},
                        tool_response={"answers": {start["question"]: label, mode["question"]: "Samodzielnie"}},
                    )
                    self.assertEqual(bool(self.call(reviews.chose, "first", str(self.plan), flag, contract)), chosen)

    def test_which_answer_chooses_the_mode(self):
        self.in_process = True
        self.judge_plan("approve", "approve")
        contract = plans.contract(PLAN)
        for question, label, description, chooses in (
            ("How should {} be done?", "The workflow", "--flow, a fresh agent per step", True),
            ("How should {} be done?", "Workflow (Recommended)", "Every step in a fresh agent, `--flow`", True),
            ("How should {} be done?", "Fresh agents", "`--flow`: one per step", True),
            ("How should {} be done?", "Świeże agenty", "Każdy krok osobno (`--flow`)", True),
            ("Start {} with --flow?", "Yes, with --flow", "", True),
            ("Start {} with --flow?", "Yes, start", "", False),
            ("Start {} with --flow?", "Stop here", "nothing happens", False),
            ("Start {} with --flow?", "Talk it through", "", False),
            ("How should {} be done?", "Stop here", "--flow, later", False),
            ("How should {} be done?", "Step by step", "Unlike --flow it stops after every step", False),
            ("How should {} be done?", "Step by step", "--flow would cost more", False),
            ("How should {} be done?", "No workflow", "Without --flow", False),
            ("How should {} be done?", "Step by step, not --flow", "", False),
            ("How should {} be done?", "The loop", "--loop, goes on by itself", False),
            ("How should the plan be done?", "The workflow", "--flow, a fresh agent per step", False),
        ):
            with self.subTest(question, label=label, description=description):
                self.session = "s" + str(time.time_ns())
                self.ask_user("Mode", question.format("docs/plans/greet.md"), label, description)
                self.assertEqual(
                    bool(self.call(reviews.chose, self.session, str(self.plan), "--flow", contract)), chooses
                )

    def dialog(self, *questions):
        """One dialog with (header, question, chosen label, description) each, where the choice is the first option."""
        asked = [
            {"header": header, "question": question,
             "options": [{"label": label, "description": text}, {"label": "Talk it through"}]}
            for header, question, label, text in questions
        ]
        self.hook(
            "PostToolUse", tool_name="AskUserQuestion", tool_input={"questions": asked},
            tool_response={"answers": {question: label for _, question, label, _ in questions}},
        )

    def test_a_yes_to_the_start_after_the_plan_was_changed(self):
        """The user chose the mode, had the plan changed, and is then asked only whether it starts now."""
        self.in_process = True
        mode = ("Mode", "How should docs/plans/greet.md be done?", "The workflow", "--flow, a fresh agent per step")
        for name, first, later, chooses in (
            ("as asked", mode, [("Start?", "Start with step 1?", "Yes, with step 1", "")], True),
            ("with the plan", mode, [("Start?", "Start docs/plans/greet.md?", "Yes", "")], True),
            ("another plan", mode, [("Start?", "Start docs/plans/other.md?", "Yes", "")], False),
            ("no yes", mode, [("Start?", "Start with step 1?", "Stop here", "")], False),
            ("another change", mode, [("Start?", "Start with step 1?", "Change something", "")], False),
            ("nothing yet", mode, [], False),
            ("something else", mode, [("Branch", "Which branch for docs/plans/greet.md?", "feature/greet", "")], False),
            ("another mode", mode, [("Mode", "How?", "Step by step", ""), ("Start?", "Start?", "Yes", "")], False),
            ("the loop before", ("Mode", mode[1], "The loop", "--loop"), [("Start?", "Start?", "Yes", "")], False),
            ("of another plan", ("Mode", "How should docs/plans/other.md be done?", *mode[2:]),
             [("Start?", "Start?", "Yes", "")], False),
        ):
            with self.subTest(name):
                self.session = "s-" + name.replace(" ", "-")
                self.write("docs/plans/greet.md", PLAN)
                self.judge_plan("approve", "approve")
                self.dialog(("Start?", "Start with step 1?", "Change something", ""), first)
                self.write("docs/plans/greet.md", PLAN.replace("People", f"{name} people"))
                self.judge_plan("approve", "approve")
                for question in later:
                    self.dialog(question)
                self.assertEqual(self.flow()[0], None if chooses else "ask")

    def test_a_question_about_something_else_does_not_take_back_the_mode(self):
        self.in_process = True
        self.judge_plan("approve", "approve")
        mode = ("Mode", "How should docs/plans/greet.md be done?", "The workflow", "--flow, a fresh agent per step")
        for header, question, label, stays in (
            ("Checks", "`npm test` is red before the work. Go on with docs/plans/greet.md?", "Go on", True),
            ("Decision", "Step 2 of docs/plans/greet.md: 429 or 503?", "429", True),
            ("Step 3", "Step 3 of docs/plans/greet.md is for you. Done?", "Skip it", True),
            ("Step 3", "Step 3 of docs/plans/greet.md is for you. Done?", "Later", False),
            ("Checks", "`npm test` is red before the work. Go on with docs/plans/greet.md?", "Stop here", False),
            ("Check red", "`npm test` of docs/plans/greet.md is red.", "I take over (Recommended)", False),
            ("Next?", "docs/plans/greet.md is ready. What now?", "Not yet", False),
            ("Decision", "429 or 503?", "No, neither", True),
            ("Decision", "Step 1 of docs/plans/greet.md: also send a header?", "No, only the status", True),
            ("README", "Update the README for docs/plans/greet.md too?", "Leave it as it is", True),
            ("Decision", "Step 1 of docs/plans/greet.md: also send a header?", "Talk it through", False),
            ("Checks", "`npm test` is red before the work. Go on?", "Stop here", False),
        ):
            with self.subTest(header, label=label):
                self.session = "s" + str(time.time_ns())
                self.dialog(mode)
                self.assertEqual(self.flow()[0], None)
                self.dialog((header, question, label, ""))
                self.assertEqual(self.flow()[0], None if stays else "ask")

    def test_a_refusal_in_the_same_dialog(self):
        self.judge_plan("approve", "approve")
        asked, given = [], {}
        for header, question, label, description in (
            ("Start?", "Shall the work start?", "Stop here", ""),
            ("Mode", "How should docs/plans/greet.md be done?", "The workflow", "--flow, a fresh agent per step"),
        ):
            options = [{"label": label, "description": description}, {"label": "Talk it through"}]
            asked.append({"header": header, "question": question, "options": options})
            given[question] = label
        call = {"tool_name": "AskUserQuestion", "tool_input": {"questions": asked}}
        self.hook("PostToolUse", tool_response={"answers": given}, **call)
        self.assertEqual(self.flow()[0], "ask")
        asked[0]["options"].insert(0, {"label": "Yes, start", "description": ""})
        given[asked[0]["question"]] = "Yes, start"
        self.hook("PostToolUse", tool_response={"answers": given}, **call)
        self.assertEqual(self.flow(), (None, ""))

    def test_another_question_in_the_same_dialog(self):
        self.in_process = True
        self.judge_plan("approve", "approve")
        mode = "How should docs/plans/greet.md be done?"
        flow = {"label": "The workflow", "description": "--flow, a fresh agent per step"}
        options = [{"label": label} for label in ("feature/greet", "No, a constant", "Leave it as it is", "Stop here")]
        for header, question, answer, stays in (
            ("Branch", "Which branch?", "feature/SHOP-12-greet", True),  # typed
            ("Branch", "Which branch?", "Stop here", False),
            ("Setting", "Add a setting for the limit?", "No, a constant", True),
            ("README", "Update the README too?", "Leave it as it is", True),
            ("Name", "What is the setting called?", "greeting.limit", True),  # typed
            ("Start?", "Start with step 1?", "First tell me what it costs", False),  # typed
        ):
            with self.subTest(header, answer=answer):
                self.session = "s" + str(time.time_ns())
                asked = [
                    {"header": "Mode", "question": mode, "options": [flow, {"label": "Step by step"}]},
                    {"header": header, "question": question, "options": options},
                ]
                call = {"tool_name": "AskUserQuestion", "tool_input": {"questions": asked}}
                self.hook("PostToolUse", tool_response={"answers": {mode: flow["label"], question: answer}}, **call)
                self.assertEqual(self.flow()[0], None if stays else "ask")

    def test_a_later_answer_that_is_no_option(self):
        self.judge_plan("approve", "approve")
        for name, answers, more in (("typed", "What does it cost?", {}), ("closed", None, {"afkTimeoutMs": 60_000})):
            with self.subTest(name):
                self.ask_user("Mode", "How should docs/plans/greet.md be done?", "The workflow", "--flow, one by one")
                self.assertEqual(self.flow(), (None, ""))
                question = f"Sure about docs/plans/greet.md? ({name})"
                asked = {"header": "Mode", "question": question, "options": [{"label": "Yes"}, {"label": "No"}]}
                self.hook(
                    "PostToolUse", tool_name="AskUserQuestion", tool_input={"questions": [asked]},
                    tool_response={"answers": {question: answers} if answers else {}, **more},
                )
                self.assertEqual(self.flow()[0], "ask")

    def test_accepted_blockers(self):
        self.judge_plan("approve", "revise")
        self.ask_user("Plan open", "One blocker is open in docs/plans/greet.md. Accept it?", "Accept it")
        self.assertEqual(self.flow()[0], "ask")

    def test_everything_else_passes(self):
        self.assertEqual(self.flow(name="other"), (None, ""))
        self.assertEqual(self.flow(off=f"{OTHERS},review"), (None, ""))
        args = {"root": str(self.repo), "plan": "docs/plans/greet.md"}
        for call in ({}, {"name": "toolkit:develop-flow"}, {"name": "toolkit:develop-flow", "args": "text"},
                     {"script": "export const meta = {}", "args": args}, {"name": "develop-flow", "args": {"plan": 1}},
                     {"name": "other:develop-flow", "args": args},
                     {"scriptPath": "/x/my-develop-flow.js", "args": args},
                     {"script": "export const meta = {name: 'develop-flowers'}", "args": args}):
            with self.subTest(call):
                self.assertEqual(self.hook("PreToolUse", tool_name="Workflow", tool_input=call), {})

    def test_other_ways_to_start_it(self):
        script = PLUGIN / "workflows/develop-flow.js"
        for call in (
            {"name": "develop-flow"},
            {"scriptPath": str(script)},
            {"scriptPath": "/home/x/.claude/projects/p/s/workflows/scripts/develop-flow-wf_8d151241-0c2.js"},
            {"script": script.read_text(encoding="utf-8")},
        ):
            with self.subTest(str(call)[:80]):
                call["args"] = {"root": ".", "plan": "docs/plans/greet.md"}
                output = self.hook("PreToolUse", tool_name="Workflow", tool_input=call)["hookSpecificOutput"]
                self.assertEqual(output["permissionDecision"], "deny")
                self.assertIn("was not judged", output["permissionDecisionReason"])


class ReviewRunTest(ReviewCase):
    """The review of a change in a workflow. All its verdicts are about the state in which the run started."""

    in_process = True

    def start(self, own=True, answer=None, **call):
        args = {"root": str(self.repo), "folder": str(self.base), "own": own, "ui": False, "head": "work tree"}
        call = {"name": "toolkit:pr-review-flow", "args": args, **call}
        self.assertEqual(self.hook("PreToolUse", tool_name="Workflow", tool_input=call), answer or {})

    def test_an_edit_during_the_run_is_not_reviewed(self):
        for name, develop in (("with", True), ("without", False)):
            with self.subTest(develop=develop):
                self.session = name
                self.write("app.txt", "one\n")
                if develop:
                    self.develop()
                self.edited("app.txt", "two\n")
                self.start()
                self.edited("app.txt", "three\n")
                self.verdict("toolkit:reviewer", agent_id="a1")
                self.assertIsNone(self.work_verdict())
                self.verdict("toolkit:reviewer", agent_id="a2")
                self.assertIsNone(self.work_verdict(), "the second one belongs to the same start")
                self.assertEqual("no independent review" in self.stop()[0], develop)
                self.write("app.txt", "two\n")
                self.assertEqual(self.work_verdict(), "approve")

    def test_a_command_during_the_run(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.start()
        self.bash("make generate")
        self.write("other.txt", "generated\n")
        for agent in ("a1", "a2"):
            self.verdict("toolkit:reviewer", agent_id=agent)
        self.assertIsNone(self.work_verdict())
        self.assertIn("no independent review", self.stop()[0], "the second verdict does not hide the change")

    def test_a_run_without_an_edit(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.start()
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.work_verdict(), "approve")
        self.assertEqual(self.stop(), ("", ""))

    def test_the_second_verdict_replaces_the_first(self):
        for number, (first, second, rounds) in enumerate(
            (("revise", "revise", 2), ("revise", "approve", 0), ("approve", "revise", 2), ("approve", "approve", 0))
        ):
            with self.subTest(first=first, second=second):
                self.session = f"s{number}"
                self.write("app.txt", "one\n")
                self.develop()
                self.edited("app.txt", "two\n")
                self.verdict("toolkit:reviewer", "revise", agent_id="a0")
                self.edited("app.txt", f"three {number}\n")
                self.start()
                self.verdict("toolkit:reviewer", first, agent_id="a1")
                self.verdict("toolkit:reviewer", second, agent_id="a2")
                self.assertEqual(self.work_verdict(), second)
                self.assertEqual(self.state()["run"]["revised"], rounds, "the run is one round, after an earlier one")
                self.assertEqual(self.state().get("approved", {}), {}, "a verdict that was replaced approves nothing")

    def test_a_report_that_is_handed_over_with_a_tool(self):
        self.develop()
        self.edited("app.txt", "two\n")
        self.start()
        event = {"tool_name": "SubagentHandback", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.hook("PostToolUse", tool_input={"message": "VERDICT: revise"}, **event)
        self.verdict("toolkit:reviewer", "revise", agent_id="a1")
        self.assertEqual((self.work_verdict(), self.state()["run"]["revised"]), ("revise", 1))

    def test_a_change_of_somebody_else(self):
        self.write("app.txt", "local\n")
        for own in (False, None, "true", 1):
            with self.subTest(own=own):
                self.start(own=own)
                self.verdict("toolkit:purpose-reviewer")
                self.assertEqual(self.state(), {})
        self.start()
        self.verdict("toolkit:purpose-reviewer")
        self.assertNotIn("work", self.state(), "it never judges the local work")

    def test_the_repository_that_the_run_names(self):
        tree = self.worktree("tree")
        self.write("app.txt", "two\n", cwd=tree)
        self.write("app.txt", "not judged\n")
        self.start(args={"root": str(tree), "own": True, "head": "work tree"})
        self.verdict("toolkit:reviewer")
        self.assertEqual(self.call(reviews.work_verdict, self.session, str(tree)), "approve")
        self.assertIsNone(self.work_verdict())

    def test_a_commit_is_reviewed(self):
        def start(head, session):
            self.session = session
            self.develop()
            self.start(args={"root": str(self.repo), "own": True, "head": head})
            self.verdict("toolkit:reviewer")
            return self.work_verdict()

        self.edited("app.txt", "two\n")
        self.git("commit", "-qam", "two")
        head = self.call(reviews.look, str(self.repo))["head"]
        for number, name in enumerate((head, head[:9], "HEAD")):
            with self.subTest(name):
                self.assertEqual(start(name, f"same{number}"), "approve", "the files are the commit")
        for number, name in enumerate((f"{head}~1", "0" * 40, "--all", "")):
            with self.subTest(name):
                self.assertIsNone(start(name, f"other{number}"), "another version than the files")
        self.edited("app.txt", "three\n")
        self.assertIsNone(start(head, "edited"), "the reviewers have not seen what is not committed")
        self.assertNotIn("work", self.state())
        call = {"subagent_type": "toolkit:reviewer", "description": "Review", "prompt": "x"}
        self.hook("PreToolUse", tool_name="Agent", tool_input=call)
        self.verdict("toolkit:reviewer", agent_id="a9")
        self.assertEqual(self.work_verdict(), "approve", "a later review of the files counts")

    def test_a_later_start_does_not_use_the_old_state(self):
        def agent():
            call = {"subagent_type": "toolkit:reviewer", "description": "Review", "prompt": "x"}
            self.assertEqual(self.hook("PreToolUse", tool_name="Agent", tool_input=call), {})

        def develop_flow():
            self.write("docs/plans/greet.md", PLAN)
            self.judge_plan("approve", "approve")
            args = {"root": str(self.repo), "plan": "docs/plans/greet.md", "steps": []}
            call = {"name": "toolkit:develop-flow", "args": args}
            output = self.hook("PreToolUse", tool_name="Workflow", tool_input=call)
            self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "ask")

        for later in (agent, develop_flow, self.start, lambda: self.start(name="other")):
            with self.subTest(later):
                self.session = f"s{id(later)}"
                self.edited("app.txt", "two\n")
                self.start()
                self.verdict("toolkit:reviewer", agent_id="a1")
                self.edited("app.txt", "three\n")
                later()
                self.verdict("toolkit:reviewer", agent_id="a2")
                self.assertEqual(self.work_verdict(), "approve")

    def test_a_refused_start_of_other_work_keeps_the_state(self):
        self.write("docs/plans/greet.md", PLAN)
        self.edited("app.txt", "two\n")
        self.start()
        self.edited("app.txt", "three\n")
        call = {"name": "toolkit:develop-flow", "args": {"root": str(self.repo), "plan": "docs/plans/greet.md"}}
        output = self.hook("PreToolUse", tool_name="Workflow", tool_input=call)
        self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "deny")
        self.verdict("toolkit:reviewer")
        self.assertIsNone(self.work_verdict(), "the review still runs")

    def test_how_it_may_be_started(self):
        copy = "/home/x/.claude/projects/p/s/workflows/scripts/pr-review-flow-wf_8d151241-0c2.js"
        for number, (call, ours) in enumerate((
            ({"name": "pr-review-flow"}, True),
            ({"name": None, "scriptPath": str(PLUGIN / "workflows/pr-review-flow.js")}, True),
            ({"name": None, "scriptPath": copy}, True),
            ({"name": None, "script": "export const meta = {\n  name: 'pr-review-flow',\n}"}, True),
            ({"name": "other:pr-review-flow"}, False),
            ({"name": None, "scriptPath": "/x/my-pr-review-flow.js"}, False),
            ({"name": None, "script": "export const meta = {name: 'pr-review-flows'}"}, False),
            ({"args": None}, False),
            ({"args": "text"}, False),
            ({"args": {"own": True}}, False),
            ({"args": {"own": True, "root": "."}}, False),
            ({"args": {"own": True, "root": str(self.repo)}}, False),
            ({"args": {"own": True, "root": str(self.base / "missing")}}, False),
        )):
            with self.subTest(call):
                self.session = f"s{number}"
                self.start(**call)
                self.assertEqual("at_review" in self.state(), ours)

    def test_switched_off(self):
        call = {"name": "toolkit:pr-review-flow", "args": {"root": str(self.repo), "own": True}}
        self.hook("PreToolUse", off=f"{OTHERS},review", tool_name="Workflow", tool_input=call)
        self.assertEqual(self.state(), {})


if __name__ == "__main__":
    unittest.main()
