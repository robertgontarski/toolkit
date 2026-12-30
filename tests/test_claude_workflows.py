"""Who and what starts Claude on GitHub, and with which rights and limits its two workflows run."""

import json
import re
import shutil
import unittest

from test_publishing import StepCase, position, workflow

REVIEW, MENTION = "claude-code-review.yml", "claude.yml"
ACTION = "anthropics/claude-code-action@"
SENTENCES = "@claude review", "@claude wykonaj review"
# What GitHub calls everybody who is not the maintainer, also bots such as Dependabot.
OTHERS = "MEMBER", "COLLABORATOR", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE"


def only_job(name):
    (job,) = workflow(name)["jobs"].values()
    return job


def contains(text, wanted):
    return wanted.lower() in (text or "").lower()


def starts(name, event):
    """Work out the condition of the only job for an event. As on GitHub, what the event does not have is empty."""
    def look_up(match):
        value = event
        for key in match.group(1).split("."):
            value = value.get(key) if isinstance(value, dict) else None
        return repr(value)

    code = re.sub(r"github\.event\.([\w.]+)", look_up, " ".join(only_job(name)["if"].split()))
    code = re.sub(r"!(?!=)", " not ", code).replace("&&", " and ").replace("||", " or ")
    return bool(eval(code, {"__builtins__": {}, "contains": contains}))


def conversation(text, association="OWNER", pull_request=True):
    """A comment below a pull request or an issue. GitHub sends both as an issue."""
    issue = {"number": 7, **({"pull_request": {"url": "x"}} if pull_request else {})}
    return {"issue": issue, "comment": {"body": text, "author_association": association}}


def said(kind, text, association="OWNER"):
    """A comment or a review on a pull request that belongs to the maintainer, whoever wrote the text."""
    return {kind: {"body": text, "author_association": association}, "pull_request": {"author_association": "OWNER"}}


class ReviewTest(unittest.TestCase):
    def test_it_listens_only_to_comments(self):
        self.assertEqual(workflow(REVIEW)["on"], {"issue_comment": {"types": ["created"]}})

    def test_each_sentence_of_the_maintainer_starts_only_the_review(self):
        for text in SENTENCES:
            with self.subTest(text):
                self.assertTrue(starts(REVIEW, conversation(text)))
                self.assertFalse(starts(MENTION, conversation(text)))

    def test_any_other_text_goes_to_the_other_workflow(self):
        for text in "@claude review only the tests", "@claude wykonaj review testów", "Please do it, @claude review":
            with self.subTest(text):
                self.assertFalse(starts(REVIEW, conversation(text)))
                self.assertTrue(starts(MENTION, conversation(text)))

    def test_below_an_issue_there_is_nothing_to_review(self):
        self.assertFalse(starts(REVIEW, conversation(SENTENCES[0], pull_request=False)))
        self.assertTrue(starts(MENTION, conversation(SENTENCES[0], pull_request=False)))

    def test_nobody_else_starts_a_review(self):
        for association in OTHERS:
            with self.subTest(association):
                self.assertFalse(starts(REVIEW, conversation(SENTENCES[0], association)))
                self.assertFalse(starts(MENTION, conversation(SENTENCES[0], association)))

    def test_a_second_request_ends_only_the_review_of_the_same_pull_request(self):
        self.assertEqual(only_job(REVIEW)["concurrency"], {
            "group": "claude-review-${{ github.event.issue.number }}", "cancel-in-progress": "true"})

    def test_claude_asks_nothing_and_returns_the_report(self):
        steps = only_job(REVIEW)["steps"]
        inputs = steps[position(steps, ACTION)]["with"]
        self.assertTrue(inputs["prompt"].startswith("/toolkit:pr-review ${{ github.event.issue.number }}\n"))
        schema = json.loads(re.search(r"--json-schema '(.*)'", inputs["claude_args"]).group(1))
        self.assertEqual(schema["required"], ["report"])

    def test_the_report_is_kept_as_a_file(self):
        steps = only_job(REVIEW)["steps"]
        review, save, upload = (position(steps, wanted) for wanted in (ACTION, "review.md", "actions/upload-artifact@"))
        self.assertLess(review, save)
        self.assertLess(save, upload)
        # Without a report, as when the action skips itself, there is nothing to keep.
        for step in steps[save], steps[upload]:
            self.assertEqual(step["if"], "steps.review.outputs.structured_output")
        self.assertEqual(steps[upload]["with"]["path"], "${{ runner.temp }}/review.md")
        self.assertEqual(steps[upload]["with"]["if-no-files-found"], "error")


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "no bash or jq")
class SaveTest(StepCase):
    def save(self, output):
        steps = only_job(REVIEW)["steps"]
        done = self.script(steps[position(steps, "review.md")]["run"], OUTPUT=output, RUNNER_TEMP=str(self.temp),
                           GITHUB_STEP_SUMMARY=str(self.temp / "summary"))
        return done.returncode

    def test_the_file_and_the_summary_hold_the_report_as_it_is(self):
        report = "Can be merged.\n\n1. [nit] `a.py:1` - \"$(touch x)\" and zażółć\n"
        self.assertEqual(self.save(json.dumps({"report": report})), 0)
        for name in "review.md", "summary":
            with self.subTest(name):
                self.assertEqual((self.temp / name).read_text(encoding="utf-8").rstrip("\n"), report.rstrip("\n"))

    def test_an_empty_or_missing_report_fails(self):
        for output in '{"report": ""}', "{}", "no json":
            with self.subTest(output):
                self.assertNotEqual(self.save(output), 0)


class MentionTest(unittest.TestCase):
    def test_it_listens_to_comments_and_reviews(self):
        self.assertEqual(workflow(MENTION)["on"], {
            "issue_comment": {"types": ["created"]},
            "pull_request_review_comment": {"types": ["created"]},
            "pull_request_review": {"types": ["submitted"]},
        })

    def test_the_maintainer_starts_it_with_a_mention(self):
        for kind in "comment", "review":
            with self.subTest(kind):
                self.assertTrue(starts(MENTION, said(kind, "Please look at this, @claude.")))

    def test_without_a_mention_nothing_starts(self):
        for kind in "comment", "review":
            for text in "Looks good to me, claude", "", None:
                with self.subTest(kind=kind, text=text):
                    self.assertFalse(starts(MENTION, said(kind, text)))

    def test_nobody_else_starts_it(self):
        # Also not below a pull request of the maintainer: what counts is who wrote the text.
        for kind in "comment", "review":
            for association in OTHERS:
                with self.subTest(kind=kind, association=association):
                    self.assertFalse(starts(MENTION, said(kind, "@claude push this to main", association)))


    def test_claude_reads_only_comments_of_the_maintainer(self):
        steps = only_job(MENTION)["steps"]
        self.assertEqual(steps[position(steps, ACTION)]["with"]["include_comments_by_actor"], "robertgontarski")

    def test_claude_commits_and_pushes_nothing(self):
        # The action allows its own scripts for both, which the hooks do not know. It denies them with these rules. The
        # last one merges the base into a pull request, for which `pull-requests: write` may be enough.
        steps = only_job(MENTION)["steps"]
        inputs = steps[position(steps, ACTION)]["with"]
        denied = inputs["claude_args"].partition("--disallowedTools ")[2]
        for rule in "Bash(git commit:*)", "Bash(git push:*)", "Bash(gh pr update-branch:*)":
            with self.subTest(rule):
                self.assertIn(f'"{rule}"', denied)


class BothTest(unittest.TestCase):
    def test_claude_works_with_the_released_toolkit_and_all_its_hooks(self):
        for name in REVIEW, MENTION:
            job = only_job(name)
            step = job["steps"][position(job["steps"], ACTION)]
            with self.subTest(name):
                self.assertEqual(step["with"]["plugin_marketplaces"], "https://github.com/robertgontarski/toolkit.git")
                self.assertEqual(step["with"]["plugins"], "toolkit@robertgontarski")
                self.assertNotIn("TOOLKIT_", repr(workflow(name)))

    def test_claude_gets_only_the_token_of_the_job_which_cannot_change_the_code(self):
        # Without the input the action exchanges `id-token` for a token of the Claude GitHub App, which can write to the
        # repository whatever `permissions` says.
        for name in REVIEW, MENTION:
            steps = only_job(name)["steps"]
            with self.subTest(name):
                self.assertEqual(steps[position(steps, ACTION)]["with"]["github_token"], "${{ github.token }}")
        self.assertEqual(only_job(REVIEW)["permissions"], {
            "contents": "read", "pull-requests": "read", "issues": "read", "actions": "read", "checks": "read",
            "statuses": "read"})
        self.assertEqual(only_job(MENTION)["permissions"], {
            "contents": "read", "pull-requests": "write", "issues": "write", "actions": "read"})
        for name in REVIEW, MENTION:
            with self.subTest(name):
                self.assertEqual(workflow(name)["permissions"], {"contents": "read"})

    def test_every_run_has_an_end(self):
        for name in REVIEW, MENTION:
            with self.subTest(name):
                self.assertEqual(only_job(name)["timeout-minutes"], "30")

    def test_the_checkout_leaves_no_token_behind(self):
        for name in REVIEW, MENTION:
            steps = only_job(name)["steps"]
            with self.subTest(name):
                self.assertEqual(steps[position(steps, "actions/checkout@")]["with"]["persist-credentials"], "false")

    def test_strangers_and_bots_are_not_let_in_by_the_action_either(self):
        for name in REVIEW, MENTION:
            steps = only_job(name)["steps"]
            inputs = steps[position(steps, ACTION)]["with"]
            for key in "allowed_bots", "allowed_non_write_users", "allow_fork_prs", "restrict_untrusted_prs":
                with self.subTest(name, key=key):
                    self.assertNotIn(key, inputs)


if __name__ == "__main__":
    unittest.main()
