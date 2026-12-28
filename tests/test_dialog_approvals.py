"""Proves that a yes counts in a dialog whose parts stand under lines with labels, and only for what it showed.

The texts go out with `-m` and `--body`: without a transcript the hook accepts an unchanged file that nobody was shown.
"""

import shlex
import unittest

from test_approvals import APPROVED, NONE, HookCase
from test_dialog_layout import WIDTH

MESSAGE = """feat: limit requests per IP

One client could use up the whole pool.
- The limit is 100 per minute.
- A request above it gets 429."""
TITLE = "Limit requests per IP"
DESCRIPTION = """## Why

One client could use up the **whole** pool.

* `RATE_LIMIT` sets the limit, see [the guide](https://example.com/limits)
* the answer names `Retry-After`

```
RATE_LIMIT=100
```"""
COMMENT = """**One blocker**

1. `a.py:3` - it can be empty."""


def laid_out(question, *parts):
    """Return a question as the skills ask it: every (label, text) under its line, after an empty line."""
    return "\n\n".join([question, *(f"── {label} ".ljust(WIDTH, "─") + f"\n{text}" for label, text in parts)])


def commit(message):
    return f"git commit -m {shlex.quote(message)}"


def request(body=DESCRIPTION, title=TITLE, base="main"):
    return f"gh pr create --base {base} --title {shlex.quote(title)} --body {shlex.quote(body)}"


def comment(number, body=COMMENT):
    return f"gh pr comment {number} --body {shlex.quote(body)}"


ENGLISH_COMMIT = laid_out(
    "Commit this on `feature`?",
    ("Message", MESSAGE),
    ("Files", "• app/limit.py\n• tests/test_limit.py"),
    ("Checks", f"• tests: green\n• secrets: none\n• {NONE}"),
)
# (header, source, options, question) of each dialog, in both languages
COMMITS = {
    "English": ("Commit", "toolkit: commit none", ("Commit it (Recommended)", "Leave it"), ENGLISH_COMMIT),
    "Polish": ("Zapisać?", "toolkit: commit none", ("Zapisz (Zalecane)", "Zostaw"), laid_out(
        "Zapisać to na gałęzi `feature`?",
        ("Wiadomość", MESSAGE),
        ("Pliki", "• app/limit.py\n• tests/test_limit.py"),
        ("Sprawdzenia", "• testy: zielone\n• sekrety: brak\n• Nikt niezależny nie ocenił tego stanu."),
    )),
}
PUSHES = {
    "English": ("Push", "toolkit: push", ("Push it (Recommended)", "Keep it local"), laid_out(
        "Push 2 commits to `origin/feature`?", ("Commits", "• add the counter\n• add the limit"),
    )),
    "Polish": ("Wysłać?", "toolkit: push", ("Wyślij (Zalecane)", "Zostaw lokalnie"), laid_out(
        "Wysłać 2 commity do `origin/feature`?", ("Commity", "• add the counter\n• add the limit"),
    )),
}
REQUESTS = {
    "English": ("Pull request", "toolkit: pull request", ("Create it (Recommended)", "Leave it"), laid_out(
        "Create this pull request into `main`?",
        ("Title and text", f"{TITLE}\n\n{DESCRIPTION}"),
        ("Branch", "feature, new"),
        ("Open points", "• no independent review"),
    )),
    "Polish": ("Nowy PR", "toolkit: pull request", ("Utwórz (Zalecane)", "Zostaw"), laid_out(
        "Utworzyć ten pull request do `main`?",
        ("Tytuł i opis", f"{TITLE}\n\n{DESCRIPTION}"),
        ("Gałąź", "feature, nowy"),
        ("Otwarte punkty", "• brak niezależnej oceny"),
    )),
}
COMMENTS = {
    "English": ("Comment", "toolkit: comment", ("Post it (Recommended)", "Leave it"), laid_out(
        "Post this on #12?", ("Comment", COMMENT), ("Left out", "• two nits"),
    )),
    "Polish": ("Komentarz", "toolkit: comment", ("Opublikuj (Zalecane)", "Zostaw"), laid_out(
        "Opublikować to w #12?", ("Komentarz", COMMENT), ("Pominięte", "• dwie drobne uwagi"),
    )),
}
RUNS = {
    "English": ("Workflow", "toolkit: workflow", ("Run it (Recommended)", "Leave it"), laid_out(
        "Run the workflow release.yml?", ("Inputs", "• bump: minor"),
    )),
    "Polish": ("Workflow", "toolkit: workflow", ("Uruchom (Zalecane)", "Zostaw"), laid_out(
        "Uruchomić workflow release.yml?", ("Dane wejściowe", "• bump: minor"),
    )),
}


class LayoutApprovalTest(HookCase):
    only = ("confirm", "review", "attribution")

    def show(self, header, source, options, question):
        """Return the call of a dialog and what the hook decides before the user sees it."""
        options = [{"label": label, "description": ""} for label in options]
        asked = {"question": question, "header": header, "options": options, "multiSelect": False}
        call = {"questions": [asked], "metadata": {"source": source}}
        return call, self.judge(None, tool="AskUserQuestion", given=call)

    def check_yes(self, dialogs, commands):
        """Judge each command after a yes to each dialog, in a session of its own, because a yes can be used up."""
        test = self.session[-60:]
        for language, dialog in dialogs.items():
            self.session = f"{test}-{language}"
            call, before = self.show(*dialog)
            with self.subTest(language):
                self.assertEqual(before, (None, ""), "the dialog itself was refused")
                self.assertEqual(self.judge(next(iter(commands)))[0], "ask", "nobody has answered yet")
            for number, (command, expected) in enumerate(commands.items()):
                with self.subTest(language, command=command):
                    self.session = f"{test}-{language}-{number}"
                    self.run_hook({
                        "hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": call,
                        "tool_response": {"answers": {dialog[3]: dialog[2][0]}},
                    })
                    decision, reason = self.judge(command)
                    self.assertEqual(decision, expected, reason)

    def test_commit(self):
        self.check_yes(COMMITS, {
            commit(MESSAGE): "allow",
            commit(MESSAGE.replace("100", "200")): "ask",
            commit(f"{MESSAGE}\n- Nobody has seen this line."): "ask",
            commit("fix: another one"): "ask",
        })

    def test_the_line_about_the_review(self):
        """Without a name in the metadata only the line under `Checks` tells what the review says."""
        header, _, options, question = COMMITS["English"]
        self.check_yes({"English": (header, "", options, question)}, {commit(MESSAGE): "allow"})
        for other in (question.replace(NONE, APPROVED), question.replace(f"\n• {NONE}", "")):
            with self.subTest(other):
                self.assertEqual(self.show(header, "", options, other)[1][0], "deny")

    def test_push(self):
        self.check_yes(PUSHES, {
            "git push -u origin feature": "allow",
            "git push -u origin other": "ask",
            "git push --force-with-lease origin feature": "ask",
        })

    def test_pull_request(self):
        self.check_yes(REQUESTS, {
            request(): "allow",
            request(body=DESCRIPTION.replace("100", "200")): "ask",
            request(title="Limit requests per user"): "ask",
        })

    def test_another_base(self):
        """Only behind "into": the hook does not find the base in a Polish question."""
        self.check_yes({"English": REQUESTS["English"]}, {request(base="production"): "ask"})

    def test_comment(self):
        self.check_yes(COMMENTS, {
            comment(12): "allow",
            comment(13): "ask",
            comment(12, COMMENT.replace("a.py:3", "a.py:4")): "ask",
        })

    def test_input_of_a_workflow(self):
        self.check_yes(RUNS, {
            "gh workflow run release.yml -f bump=minor": "allow",
            "gh workflow run release.yml -f bump=major": "ask",
        })


if __name__ == "__main__":
    unittest.main()
