"""When the site is refreshed on its own: by which events, with which rights, and what pages.yml is asked for."""

import re
import types
import unittest

from test_publishing import workflow

ISSUE_TYPES = ["opened", "edited", "deleted", "transferred", "closed", "reopened", "milestoned", "demilestoned",
               "typed", "untyped"]
MILESTONE_TYPES = ["created", "edited", "opened", "closed", "deleted"]


class Nothing:
    """The null of an expression of GitHub: a property of it is null too."""

    def __getattr__(self, name):
        return self

    def __bool__(self):
        return False


class Context(types.SimpleNamespace):
    """A context of GitHub, in which what an event does not have is null."""

    def __getattr__(self, name):
        return Nothing()


class EventsTest(unittest.TestCase):
    def setUp(self):
        self.on = workflow("timeline.yml")["on"]

    def test_issues_milestones_and_a_schedule_start_it(self):
        self.assertEqual(sorted(self.on), ["issues", "milestone", "schedule"])
        for event, wanted in (("issues", ISSUE_TYPES), ("milestone", MILESTONE_TYPES)):
            with self.subTest(event):
                self.assertEqual(list(self.on[event]), ["types"])
                self.assertEqual(sorted(self.on[event]["types"]), sorted(wanted))

    def test_the_schedule_is_once_a_day(self):
        found, = self.on["schedule"]
        self.assertEqual(list(found), ["cron"])
        self.assertRegex(found["cron"], r"\A([1-5]?\d) (1?\d|2[0-3]) \* \* \*\Z")


class JobTest(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow("timeline.yml")
        self.job, = self.workflow["jobs"].values()

    def test_it_asks_pages_for_what_is_online(self):
        self.assertEqual(self.job["uses"], "./.github/workflows/pages.yml")
        self.assertEqual(self.job["with"], {"from": "what is online"})
        # pages.yml would take a value it does not know for main, which can hold what is not published yet.
        ways = workflow("pages.yml")["on"]
        self.assertIn("from", ways["workflow_call"]["inputs"])
        self.assertIn(self.job["with"]["from"], ways["workflow_dispatch"]["inputs"]["from"]["options"])

    def test_the_job_may_read_and_publish_and_nothing_else(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.job["permissions"],
                         {"contents": "read", "issues": "read", "pages": "write", "id-token": "write"})

    def test_the_job_grants_all_that_pages_asks_for(self):
        pages = workflow("pages.yml")
        asked = [pages["permissions"], *(job["permissions"] for job in pages["jobs"].values())]
        for permissions in asked:
            for name, level in permissions.items():
                with self.subTest(name):
                    self.assertIn(self.job["permissions"].get(name), [level, "write"])

    def test_refreshes_wait_for_each_other_at_the_job_and_not_at_the_workflow(self):
        self.assertNotIn("concurrency", self.workflow)
        self.assertEqual(self.job["concurrency"], {"group": "timeline", "cancel-in-progress": "false"})

    def test_it_has_no_secret_no_script_and_nothing_of_the_event_to_hand_on(self):
        # Without steps, env and secrets there is no place for any of them.
        self.assertEqual(sorted(self.workflow), ["jobs", "name", "on", "permissions"])
        self.assertEqual(sorted(self.job), ["concurrency", "if", "permissions", "uses", "with"])
        self.assertNotIn("${{", repr(self.job["with"]))


class ConditionTest(unittest.TestCase):
    """Anybody can open an issue, and that alone must publish nothing."""

    def setUp(self):
        job, = workflow("timeline.yml")["jobs"].values()
        expression = re.sub(r"^\$\{\{(.*)\}\}$", r"\1", job["if"]).strip()
        self.code = re.sub(r"!(?!=)", " not ", expression).replace("&&", " and ").replace("||", " or ")

    def runs(self, event_name, **event):
        github = Context(event_name=event_name, event=Context(**event))
        return bool(eval(self.code, {"__builtins__": {}}, {"github": github, "null": None}))

    def test_a_change_of_a_milestone_starts_it(self):
        for action in MILESTONE_TYPES:
            with self.subTest(action):
                self.assertTrue(self.runs("milestone", action=action, milestone=Context(number=1)))

    def test_the_daily_run_starts_it(self):
        self.assertTrue(self.runs("schedule", schedule="17 4 * * *"))

    def test_an_issue_in_a_milestone_starts_it(self):
        for action in ISSUE_TYPES:
            with self.subTest(action):
                issue = Context(number=2, milestone=Context(number=1))
                self.assertTrue(self.runs("issues", action=action, issue=issue))

    def test_an_issue_just_taken_out_of_a_milestone_starts_it(self):
        issue = Context(number=2, milestone=None)
        self.assertTrue(self.runs("issues", action="demilestoned", issue=issue, milestone=Context(number=1)))

    def test_an_issue_without_a_milestone_does_not(self):
        for action in ISSUE_TYPES:
            if action in ("milestoned", "demilestoned"):
                continue
            with self.subTest(action):
                self.assertFalse(self.runs("issues", action=action, issue=Context(number=2, milestone=None)))


if __name__ == "__main__":
    unittest.main()
