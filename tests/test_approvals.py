"""Tests of the consent before commit, push and pull request, and of the refusal of texts that credit an AI.

The hook only reads the commands in these tables, nothing runs them.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
HOOK = PLUGIN / "scripts/hook.py"
HOOKS = ("git", "commands", "confirm", "attribution", "edit", "format", "ide", "review", "session", "context")
HOOKS += ("history", "loop", "answers")

# Built from parts, so that no guard takes this file for a credit.
AI = "Cla" + "ude"
ROBOT = chr(0x1F916)
TRAILER = "Co-Authored" + f"-By: {AI} Opus 5.6 <noreply@{'anthro' + 'pic'}.com>"
FOOTER = f"{ROBOT} Generated " + f"with [{AI} Code](https://claude.com/{AI.lower()}-code)"

CO_AUTHOR, ADDRESS = TRAILER.split(":")[0], f"noreply@{'anthro' + 'pic'}.com"

MESSAGE = "feat: limit requests per IP\n\nOne client could use up the whole pool.\nThe limit is 100 per minute."
SUBJECT = MESSAGE.split("\n")[0]

APPROVED = "Independent review: approved for this state"
REVISE = "Independent review: asked for changes in this state"
NONE = "Independent review: none for this state"


class HookCase(unittest.TestCase):
    """Runs the hook with an event. `repo` is a clone on the branch `feature`, two commits ahead of its origin."""

    only = ()  # the hooks that may answer

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.env = {
            name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "TOOLKIT_", "CLAUDE_"))
        }
        cls.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", CLAUDE_PLUGIN_DATA=str(cls.base / "data"))
        cls.env["TOOLKIT_HOOKS_OFF"] = ",".join(name for name in HOOKS if name not in cls.only)
        cls.repo = cls.new_clone("work")
        cls.env["CLAUDE_PROJECT_DIR"] = str(cls.repo)

    @classmethod
    def git(cls, *args, cwd=None):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=cwd or cls.repo, env=cls.env, check=True, capture_output=True)

    @classmethod
    def new_clone(cls, name):
        origin, repo = cls.base / f"{name}.git", cls.base / name
        cls.git("init", "--quiet", "--bare", "--initial-branch=main", str(origin), cwd=cls.base)
        cls.git("clone", "--quiet", str(origin), str(repo), cwd=cls.base)
        cls.git("commit", "--quiet", "--allow-empty", "--message", "first", cwd=repo)
        cls.git("push", "--quiet", "origin", "HEAD:main", cwd=repo)
        cls.git("remote", "set-head", "origin", "main", cwd=repo)
        # The address of the remote is a real one from here on, so that nobody takes the clone for a test repository.
        cls.git("remote", "set-url", "origin", "git@github.com:example/work.git", cwd=repo)
        cls.git("switch", "--quiet", "--create", "feature", cwd=repo)
        cls.git("commit", "--quiet", "--allow-empty", "--message", "add the counter", cwd=repo)
        message = f"add the limit\n\nWhy it is needed.\n\n{TRAILER}"
        cls.git("commit", "--quiet", "--allow-empty", "--message", message, cwd=repo)
        return repo

    @classmethod
    def second_clone(cls, name, repo):
        """Another clone on the same branch and the same commit as `repo`."""
        cls.git("clone", "--quiet", str(repo), str(cls.base / name), cwd=cls.base)
        cls.git("remote", "set-head", "origin", "main", cwd=cls.base / name)
        cls.git("remote", "set-url", "origin", "git@github.com:example/work.git", cwd=cls.base / name)
        return cls.base / name

    def slow_git(self, name, script):
        """Return a PATH whose git runs this script. `$GIT` is the real one."""
        fake = self.write(f"{name}/git", f"#!/bin/sh\nGIT='{shutil.which('git')}'\n{script}\n")
        fake.chmod(0o755)
        return f"{fake.parent}{os.pathsep}{os.environ['PATH']}"

    def setUp(self):
        self.session = self.id().replace(".", "-")[-90:]

    def write(self, name, text):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        past = time.time() - 5
        os.utime(path, (past, past))
        return path

    def run_hook(self, event, **env):
        event = {"session_id": self.session, "cwd": str(self.repo), **event}
        done = subprocess.run(
            [sys.executable, "-B", str(HOOK)],
            input=json.dumps(event), cwd=event["cwd"] if os.path.isdir(event["cwd"]) else self.base,
            env={**self.env, **env}, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""), event)
        return json.loads(done.stdout) if done.stdout else {}

    def judge(self, command, tool="Bash", cwd=None, given=None, agent=None, session=None, **env):
        """Return the decision ("deny", "ask", "allow" or None) and its reason."""
        event = {"hook_event_name": "PreToolUse", "tool_name": tool}
        event["tool_input"] = {"command": command, **(given or {})}
        event.update({"cwd": str(cwd)} if cwd else {}, **({"agent_type": agent, "agent_id": "a1"} if agent else {}))
        event.update({"session_id": session} if session else {})
        output = self.run_hook(event, **env).get("hookSpecificOutput", {})
        return output.get("permissionDecision"), output.get("permissionDecisionReason", "")

    def judge_all(self, commands, **options):
        """Yield (command, decision, reason). Several hooks run at a time, because each of them only reads."""
        with ThreadPoolExecutor(6) as pool:
            for command, found in zip(commands, pool.map(lambda command: self.judge(command, **options), commands)):
                yield (command, *found)

    def check(self, table, **options):
        for command, decision, reason in self.judge_all(table, **options):
            with self.subTest(command=command):
                self.assertEqual(decision, table[command], reason)

    def check_questions(self, table):
        """Every command has to lead to a question that contains the texts."""
        for command, decision, reason in self.judge_all(table):
            with self.subTest(command=command):
                self.assertEqual(decision, "ask")
                for text in table[command]:
                    self.assertIn(text, reason)

    def check_answers(self, rows):
        """Answer a dialog and judge a command, each (dialog, command, expected) in a session of its own."""

        def decide(numbered):
            number, (dialog, command, _) = numbered
            session = f"{self.session[:80]}-{number}"
            self.ask(**dialog, session=session)
            return self.judge(command, session=session)

        with ThreadPoolExecutor(6) as pool:
            for (dialog, command, expected), found in zip(rows, pool.map(decide, enumerate(rows))):
                with self.subTest(dialog, command=command):
                    self.assertEqual(found[0], expected, found[1])

    def ask(self, header, question, answer=0, options=("Yes", "Change it", "Talk it through"), cwd=None, **more):
        """Let the user answer a dialog: with the option of this number, or with a text of their own."""
        options = [option if isinstance(option, dict) else {"label": option, "description": ""} for option in options]
        label = options[answer]["label"] if isinstance(answer, int) else answer
        call = {"question": question, "header": header, "options": options, "multiSelect": more.pop("multi", False)}
        event = {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": {"questions": [call]}}
        event.update({"session_id": more.pop("session")} if "session" in more else {})
        event.update({"cwd": str(cwd)} if cwd else {})
        event["tool_response"] = {"answers": {question: label}, **more}
        self.assertEqual(self.run_hook(event), {})

    def ask_modules(self, calls):
        """Return what the functions for the other modules answer to each (name, *arguments)."""
        code = (
            "import json, sys; sys.path.insert(0, sys.argv[1]); import approvals\n"
            "print(json.dumps([getattr(approvals, name)(*args) for name, *args in json.loads(sys.argv[2])]))"
        )
        done = subprocess.run(
            [sys.executable, "-B", "-c", code, str(HOOK.parent), json.dumps(list(calls))],
            env=self.env, cwd=self.repo, capture_output=True, text=True, timeout=30, check=True,
        )
        return json.loads(done.stdout)

    def stored(self):
        path = self.base / "data/approvals" / f"{self.session}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


class CreditTest(HookCase):
    only = ("attribution",)

    def check_lines(self, lines, expected):
        """Judge every line as the last one of a message in a file, which is how the submit skill commits."""
        commands = {}
        for number, line in enumerate(lines):
            path = self.write(f"messages/{expected}{number}", f"fix: a bug\n\nWhy.\n\n{line}\n")
            commands[f"git commit -F {path}"] = line
        for command, decision, reason in self.judge_all(commands):
            line = commands[command]
            with self.subTest(line=line):
                self.assertEqual(decision, expected, reason)
                if expected:
                    self.assertIn(line.strip()[:100], reason)

    def test_lines_that_credit_an_ai(self):
        self.check_lines(
            (
                TRAILER,
                TRAILER.lower(),
                f"Co-authored-by: {AI}",
                f"  Co-Authored-By: {AI} <bot@example.com>",
                f"Text in front. Co-Authored-By: {AI} <noreply@example.com>",
                "Co-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>",
                "Co-authored-by: Cursor <cursoragent@cursor.com>",
                "Co-authored-by: ChatGPT <noreply@openai.com>",
                "Co-authored-by: gemini-code-assist[bot] <gemini@users.noreply.github.com>",
                f"Assisted-by: {AI}",
                f"Signed-off-by: {AI} Sonnet <noreply@example.com>",
                f"{AI}-Session: https://claude.ai/code/session_01ABC",
                f"{AI.lower()}-session: 01ABC",
                FOOTER,
                f"Generated with {AI} Code",
                f"Generated by {AI} Opus 5.6 (1M context)",
                f"*This commit was written by {AI}.*",
                f"Co-authored with {AI}",
                "Created with GitHub Copilot",
                f"The tests were partly written with {AI} {ROBOT}",
                f"Written with the help of {AI}: https://example.com/session/1",
                ROBOT,
                f"{ROBOT} {AI} Code",
                f"Author: {AI}",
                f"Reported-by: {AI} <{ADDRESS}>",
                f"{CO_AUTHOR}: Someone <{ADDRESS}>",
                f"Text in front. {CO_AUTHOR}: Someone <{ADDRESS}>",
                f"`{TRAILER}`",
                f"<!-- {TRAILER} -->",
                f"<!-- {ROBOT} --!>",
                f"<!-- {AI}-Session: 01ABC --!>",
                f"<!-- Text in front. {TRAILER} --!>",
                f"_Generated with {AI} Code_",
                f"<sub>Generated with {AI} Code</sub>",
                f"<p>Generated with {AI} Code</p>",
                f":robot: Generated with {AI} Code",
                f"{ROBOT} Generated with {AI} Code for the release",
                f"Generated with {AI} Code v2.1.360",
                f"Generated with {AI} Code on 2026-12-25",
                f"Generated with Anthropic's {AI}",
                f"Generated entirely by {AI}",
                f"Implemented by {AI} Code",
                f"The code in this PR was written by {AI} Code.",
                f"All of this was written by {AI}.",
                f"Fixes the limit. Generated with [{AI} Code](https://claude.com/{AI.lower()}-code)",
                "https://claude.ai/code/session_01ABCDEF",
                "Session: https://claude.ai/code/session_01ABCDEF",
            ),
            "deny",
        )

    def test_people_with_such_a_name(self):
        """They would disappear from the commit, because Claude takes the line out without asking."""
        self.check_lines(
            (
                f"{CO_AUTHOR}: Marie-{AI} Tremblay <mct@example.com>",
                f"{CO_AUTHOR}: {AI}tte Colbert <claudette@example.com>",
                f"{CO_AUTHOR}: {AI}-Henri Dupont <ch@example.com>",
                f"{CO_AUTHOR}: {AI} B. Martin <claude.martin@example.com>",
                f"{CO_AUTHOR}: Pierre {AI} <pierre@example.com>",
                f"{CO_AUTHOR}: Dupont, {AI} <dupont@example.com>",
                f"{CO_AUTHOR}: Jane Doe <jane@{'open' + 'ai'}.com>",
                f"{CO_AUTHOR}: Anna Nowak <anna@copilot-travel.example>",
                f"Reviewed-by: {AI}l Petit <c@example.com>",
                f"Written by {AI} Shannon",
                f"Written by Pierre {AI}.",
            ),
            None,
        )

    def test_lines_about_the_same_words(self):
        self.check_lines(
            (
                "Caused-by: OpenAI SDK 2.0, which dropped the old endpoint",
                "Blocked-by: copilot-service#12",
                "Superseded-by: cursor pagination",
                "- Sort-by: cursor, then id",
                "Order-by: cursor",
                "Required-by: openai>=1.0",
                "Reported-by: the Gemini team",
                f"{AI.lower()}-session: rename",
                f"{ROBOT} Show answers generated by OpenAI in the chat",
                f"{ROBOT} fix the bot",
                f"Built with {AI} Agent SDK 2.0",
                f"Skills created with {AI} Code are found, see https://claude.com/{AI.lower()}-code",
                f"The hook refuses `{TRAILER}` in a message",
                f"Do not add '{TRAILER}'",
                f"Is this text written by {AI}?",
                f"<!-- Is this written by {AI}? --!>",
                f"See https://claude.ai/code/session_01ABCDEF for how the hooks were measured",
                f"Document how {AI} Code loads skills",
                f"Explain why a line such as Co-Authored-By: {AI} is refused",
                f"Tell {AI} what to do when a hook refuses a command",
                f"The plugin manifest is read by {AI} Code when a session starts.",
                f"Created by {AI} Code when a session starts, the folder holds one file per session",
                "Embeddings are generated with OpenAI, see https://platform.openai.com/docs",
                "Pages are created with cursor pagination",
                "Move the cursor by one line",
                "Co-authored-by: Anna Nowak <anna@example.com>",
                "Co-authored-by: Jean-" + f"{AI} Martin <jc.martin@example.com>",
                f"Co-authored-by: {AI} Dupont <dupont@example.com>",
                "Reviewed-by: Anna Nowak",
                "Generated with protoc 25.1",
                "Written by hand",
            ),
            None,
        )

    def test_options_in_front_of_the_command(self):
        for options in ("--attr-source HEAD", "--config-env a.b=C", "--namespace x", "-c a.b=c", "--git-dir=.git -P"):
            with self.subTest(options):
                self.assertEqual(self.judge(f"git {options} commit -m x -m '{TRAILER}'")[0], "deny")
                self.assertEqual(self.judge(f"git {options} log --grep '{TRAILER}'")[0], None)

    def test_every_way_to_give_a_text(self):
        path = self.write("credit.txt", f"fix: a bug\n\n{TRAILER}\n")
        heredoc = f"<<'EOF'\nfix: a bug\n\n{TRAILER}\nEOF"
        self.check(
            {
                f"git commit -m 'fix: a bug\n\n{TRAILER}'": "deny",
                f"git commit -am 'fix: a bug' -m '{TRAILER}'": "deny",
                f'git commit -m "fix: a bug\\n\\n{TRAILER}"': "deny",
                f'git commit --message="$(cat {heredoc}\n)"': "deny",
                f"git commit -F - {heredoc}": "deny",
                f"cat {heredoc} | git commit --file=-": "deny",
                f"git commit -F - < {path}": "deny",
                f"cat {path} | git commit -F -": "deny",
                f'git commit -m "$(cat {path})"': "deny",
                f'git commit -m "$(cat -- {path})"': "deny",
                f'git commit -m "$(<{path})"': "deny",
                f'git commit -m "$(< "{path}")"': "deny",
                f'gh pr create -t x --body "$(<{path})"': "deny",
                f'gh pr comment 12 --body "$(<{path})"': "deny",
                f"git --literal-pathspecs commit -F {path} -- a.py": "deny",
                f"cd .. && git -C work commit -F ../{path.name}": "deny",
                f"git commit -m 'fix: a bug' --trailer '{TRAILER}'": "deny",
                "git commit --amend --no-edit": "deny",  # the last message of the clone
                "git commit -C HEAD": "deny",
                f"git commit -m x --author='{AI} <bot@example.com>'": "deny",
                f"git -c user.name={AI} commit -m x": "deny",
                f"GIT_AUTHOR_NAME='{AI} Code' git commit -m x": "deny",
                f"env GIT_COMMITTER_EMAIL=noreply@{'anthro' + 'pic'}.com git commit -m x": "deny",
                f"export GIT_AUTHOR_NAME={AI}; git commit -m x": "deny",
                f"git config user.name '{AI}'": "deny",
                f"git tag -a v1 -m 'v1\n\n{TRAILER}'": "deny",
                f"git merge topic -m 'Merge topic\n\n{TRAILER}'": "deny",
                f"git notes add -m '{FOOTER}'": "deny",
                f"bash -c \"git commit -m 'fix: a bug' -m '{TRAILER}'\"": "deny",
                # Files that do not exist yet
                f"cat > {self.base}/new.txt {heredoc}\ngit commit -F {self.base}/new.txt": "deny",
                f"python3 - <<'EOF'\nopen('{self.base}/new.txt', 'w').write('''fix\n\n{TRAILER}''')\nEOF\n"
                f"git commit -F {self.base}/new.txt": "deny",
                f'M="fix: a bug\n\n{TRAILER}"; git commit -m "$M"': "deny",
                # gh and glab
                f"gh pr create --title 'fix: a bug' --body 'Why.\n\n{FOOTER}'": "deny",
                f"gh pr create -t 'fix: a bug' -b \"$(cat <<'EOF'\nWhy.\n\n{FOOTER}\nEOF\n)\"": "deny",
                f"gh pr edit 7 --body-file {path}": "deny",
                f"gh pr comment 7 -b '{FOOTER}'": "deny",
                f"gh pr review 7 --approve --body-file {path}": "deny",
                f"gh pr merge 7 --squash -t 'fix: a bug' -b '{TRAILER}'": "deny",
                f"gh issue create -t 'A bug' -F {path}": "deny",
                f"gh release create v1 --notes '{FOOTER}'": "deny",
                f"gh release create v1 -F {path}": "deny",
                f"gh api repos/example/work/pulls/7/comments -f body='{FOOTER}'": "deny",
                f"glab mr create -t 'fix: a bug' -d '{FOOTER}' --yes": "deny",
                f"glab mr create --title 'fix: a bug' --description-file {path}": "deny",
                f"glab mr note 7 -m '{FOOTER}'": "deny",
                f"glab mr merge 7 --squash-message '{TRAILER}'": "deny",
                f"glab release create v1 -N '{FOOTER}'": "deny",
                f"git commit -m 'fix' -m '{TRAILER}' && git push && echo \"": "deny",  # does not end
                # `-R` in front of the verb, and the comment of a pull request that is closed
                f"gh pr -R o/r create -t x -b 'Why.\n\n{TRAILER}'": "deny",
                f"gh pr --repo=o/r comment 12 -b '{FOOTER}'": "deny",
                f"gh issue -R o/r comment 12 -b '{FOOTER}'": "deny",
                f"gh pr close 12 --comment '{FOOTER}'": "deny",
                f"gh issue close 12 -c '{FOOTER}'": "deny",
                f"gh discussion create -t x -b '{FOOTER}'": "deny",
                # A merge request that the push opens
                f"git push -o merge_request.create -o merge_request.description='{FOOTER}' origin feature": "deny",
                f"git push --push-option='merge_request.title=x {FOOTER}' origin feature": "deny",
                f"git commit -m x --trailer '{CO_AUTHOR}={AI} <{ADDRESS}>'": "deny",
                f"git commit -m \"$TITLE\" -m '{TRAILER}'": "deny",
                f"git commit -m \"fix\n\n${{CREDIT:-{TRAILER}}}\"": "deny",
                f"git config --global user.name '{AI} Code'": "deny",
                f"git config set user.email {ADDRESS}": "deny",
                f"git -c user.email={ADDRESS} rebase main": "deny",
            }
        )

    def test_similar_commands_pass(self):
        path = self.write("clean.txt", f"docs: say how {AI} Code loads skills\n\nOne sentence.\n")
        self.check(
            {
                f"git commit -F {path}": None,
                "git commit -m 'fix: a bug' --author='Anna Nowak <anna@example.com>'": None,
                f"git commit -m 'fix: a bug' --author='{AI} Dupont <dupont@example.com>'": None,
                "git -c user.name=Anna commit -m 'fix: a bug'": None,
                f"echo '{TRAILER}'": None,
                f"git log --grep '{TRAILER}'": None,
                f"git log --author={AI}": None,
                f"grep -rn '{TRAILER}' . && git status": None,
                f"git commit --dry-run -m '{TRAILER}'": None,
                f"cat > notes.md <<'EOF'\n{TRAILER}\nEOF\ngit commit -m 'docs: notes'": None,
                "gh pr list --author anna": None,
                f"gh api repos/a/b/issues/7/comments -f body='The hook tells {AI} what to do'": None,
                f"gh pr comment 7 -b 'The hook tells {AI} what to do'": None,
                f"gh repo edit --description 'Made with {AI}'": None,
                "git config --get user.name": None,
                f"git config --global --unset user.name {AI}": None,
                f"git config user.name 'Marie-{AI} Tremblay'": None,
                f"git config user.email 'jane@{'open' + 'ai'}.com'": None,
                f"git commit -m x --author='Marie-{AI} Tremblay <mct@example.com>'": None,
                f"git -c user.name={AI} log": None,
                f"export USER_NAME={AI.lower()}; git status": None,
                f"gh pr comment 12 -b 'Is this text written by {AI}?'": None,
                f"gh pr review 12 --comment -b 'The hook tells {AI} what to do'": None,
            }
        )
        self.assertEqual(self.judge(f"git commit -m x -m '{TRAILER}'", TOOLKIT_HOOKS_OFF="all"), (None, ""))

    def test_the_reason_says_what_to_do(self):
        _, reason = self.judge(f"git commit -m x -m '{TRAILER}'")
        self.assertIn(f'"{TRAILER}"', reason)
        for text in ("does not want AI credits", "Remove it and run the command again, correcting a file in a separate",
                     "no question to the user"):
            self.assertIn(text, reason)

    def test_a_dialog_with_such_a_text(self):
        def question(text="Commit with this message?", label="Commit it", description="", header="Commit"):
            options = [{"label": label, "description": description}, {"label": "Stop", "description": ""}]
            return {"questions": [{"question": text, "header": header, "options": options, "multiSelect": False}]}

        for given, expected in (
            (question(), None),
            (question(f"Commit with this message?\n\n{MESSAGE}"), None),
            (question(f"Should the hook refuse the line `Co-Authored-By: {AI}`?"), None),
            (question(f"Commit with this message?\n\n{MESSAGE}\n\n{TRAILER}"), "deny"),
            (question(label=f"fix: a bug\n{TRAILER}"), "deny"),
            (question(description=f"fix: a bug\n\n{FOOTER}"), "deny"),
            (question(description=f"Why.\n\n{FOOTER}", header="Pull request"), "deny"),
            (question(description=f"Why.\n\n{FOOTER}", header="MR"), "deny"),
            (question(description=f"v1\n\n{TRAILER}", header="Tag"), "deny"),
            (question(f"Post this comment?\n\nA bug.\n\n{FOOTER}", header="Comment"), "deny"),
            # The user decides about the credit itself
            (question(f"{AI} Code adds `{TRAILER}` to every commit. Switch it off?", header="Setup"), None),
            (question(description=f"Every commit then ends with\n{TRAILER}", header="Setup"), None),
            (question("Remove it from the last commits?", description=f'They end with "{FOOTER}"'), None),
            (question("Which badge should the footer show?", description=f"Built with {AI}", header="Badge"), None),
        ):
            with self.subTest(given):
                decision, reason = self.judge(None, tool="AskUserQuestion", given=given)
                self.assertEqual(decision, expected)
                self.assertIn("ask again" if expected else "", reason)

    def test_a_large_text_takes_no_time(self):
        filler = "lorem ipsum dolor sit amet\n" * 7500
        texts = {f"fix\n\n{TRAILER}\n{filler}": "deny", f"fix\n\n{filler}{TRAILER}": "deny", filler: None}
        for text, expected in texts.items():
            start = time.monotonic()
            self.assertEqual(self.judge(f"git commit -F - <<'EOF'\n{text}\nEOF")[0], expected)
            self.assertLess(time.monotonic() - start, 5)


class AnswerTest(HookCase):
    only = ("confirm",)

    def test_what_is_kept(self):
        option = {"label": "Commit it (Recommended)", "description": "On feature"}
        self.ask("Commit", f"Commit with this message? {SUBJECT}", options=(option, "Stop"))
        (answer,) = self.stored()
        self.assertLess(time.time() - answer.pop("time"), 60)
        self.assertRegex(answer.pop("head"), r"^[0-9a-f]{40}$")
        self.assertEqual(
            answer,
            {
                "root": str(self.repo),
                "branch": "feature",
                "shared": str(self.repo / ".git"),
                "cwd": str(self.repo),
                "header": "Commit",
                "question": f"Commit with this message? {SUBJECT}",
                "label": option["label"],
                "description": option["description"],
                "first": True,
                "files": {},
            },
        )

    def test_the_changed_files_are_kept_for_the_last_commit_only(self):
        repo = self.new_clone("recorded")
        self.write("recorded/new.txt", "new\n")
        for header, question in (("Commit", f"Commit? {SUBJECT}"), ("Commit", "Commit? fix: b"), ("Push", "Push it?")):
            self.ask(header, question, cwd=repo)
        first, last, push = self.stored()
        self.assertEqual((list(last["files"]), "files" in first, "files" in push), (["new.txt"], False, False))

    def test_a_dialog_without_a_choice(self):
        """It is kept without a label, only to take back an earlier yes."""
        for name, given in {
            "typed": {"answer": "yes, but shorter"},
            "timeout": {"afkTimeoutMs": 60000},
            "typed next to a choice": {"answer": "Yes, and more", "multi": True},
            "nothing": {"answer": ""},
        }.items():
            with self.subTest(name):
                self.ask("Commit", f"Commit? {SUBJECT}", **given)
                found = [(answer["label"], answer["description"], answer["first"]) for answer in self.stored()]
                self.assertEqual(found, [("", "", False)])
        calls = [("chosen", self.session, (SUBJECT,)), ("yes", self.session, "commit", (SUBJECT,))]
        self.assertEqual(self.ask_modules(calls), [False, False])

    def test_a_damaged_file(self):
        self.ask("Commit", f"Commit? {SUBJECT}")
        path, command = self.base / "data/approvals" / f"{self.session}.json", f"git commit -m '{SUBJECT}'"
        good = self.stored()[0]
        self.assertEqual(self.judge(command)[0], "allow")
        for name, entry in {
            "no entry": 1,
            "empty": {},
            "without a head": {key: value for key, value in good.items() if key != "head"},
            "without a question": {**good, "question": None},
            "without a label": {**good, "label": None},
        }.items():
            with self.subTest(name):
                path.write_text(json.dumps([entry]), encoding="utf-8")
                self.assertEqual(self.judge(command)[0], "ask")
                self.ask("Commit", f"Commit? {SUBJECT}")
                self.assertEqual(self.judge(command)[0], "allow")
                self.assertEqual(len(self.stored()), 1)

    def test_a_response_of_another_shape(self):
        asked = {"question": "Commit?", "header": "Commit", "options": [{"label": "Yes"}]}
        for name, questions, response in (
            ("a text", [asked], "Yes"),
            ("a list", [asked], {"answers": ["Yes"]}),
            ("no question", [{"header": "Commit"}, asked], {"answers": {"Commit?": "Yes"}}),
            ("no label", [{**asked, "options": [{}, 1, {"label": "Yes"}]}], {"answers": {"Commit?": "Yes"}}),
        ):
            with self.subTest(name):
                event = {"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_response": response}
                self.assertEqual(self.run_hook({**event, "tool_input": {"questions": questions}}), {})

    def test_many_answers_at_once(self):
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(lambda number: self.ask("Files", f"Keep file {number}?"), range(30)))
        self.assertEqual({answer["question"] for answer in self.stored()}, {f"Keep file {n}?" for n in range(30)})

    def test_several_choices(self):
        options = ("Build", "Lint, then test")
        self.ask("Steps", "Which ones?", answer="Lint, then test, Build", options=options, multi=True)
        self.ask("Steps", "And now?", answer="Build", options=options, multi=True)
        found = [(answer["label"], answer["first"]) for answer in self.stored()]
        self.assertEqual(found, [("Lint, then test, Build", False), ("Build", True)])

    def test_only_the_last_ones_are_kept(self):
        path = self.base / "data/approvals" / f"{self.session}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        old = dict.fromkeys(("root", "branch", "head", "shared", "cwd"), "")
        old.update(dict.fromkeys(("question", "label", "description", "header"), ""))
        old.update(first=True, time=1)
        path.write_text(json.dumps([{**old, "question": f"Old {number}?"} for number in range(80)]), encoding="utf-8")
        self.ask("Commit", "New?")
        self.assertEqual(len(self.stored()), 60)
        self.assertEqual(self.stored()[-1]["question"], "New?")

    def test_sessions_of_last_year_are_forgotten(self):
        folder = self.base / "data/approvals"
        folder.mkdir(parents=True, exist_ok=True)
        old = [folder / name for name in ("a-session-of-last-year.json", "one-that-was-stopped.json.4711")]
        for path in old:
            path.write_text("[]", encoding="utf-8")
            os.utime(path, (1, 1))
        self.ask("Commit", "New?")
        self.assertEqual([path.exists() for path in old], [False, False])

    def test_what_other_modules_ask(self):
        options = [{"label": "Accept them", "description": ""}, {"label": "In a loop", "description": "`--loop`"}]
        self.ask("Plan open", "Accept the blockers of docs/plans/limit.md?", options=options)
        self.ask("Mode", "How to work through docs/plans/limit.md?", answer=1, options=options)
        self.ask("Plan", "Is docs/plans/other.md right?", options=("No, change it", "Yes"))
        session, plan = self.session, ("plan", "blockers")
        calls = {
            ("yes", session, plan, ("limit.md",)): True,
            ("yes", session, "plan", ("docs/plans/limit.md",)): True,
            ("yes", session, plan, ("limit.md", "Accept")): True,
            ("yes", session, plan, ("mit.md",)): False,  # a part of a word
            ("yes", session, ("commit",), ("limit.md",)): False,
            ("yes", session, plan, ("other.md",)): False,  # the first option was a refusal
            ("yes", session, ("mode",), ("limit.md",)): False,  # not the first option
            ("yes", "another-session", plan, ("limit.md",)): False,
            ("yes", "../x", plan, ("limit.md",)): False,
            ("yes", session, plan, ("limit.md",), 1): True,
            ("yes", session, plan, ("limit.md",), time.time()): False,  # an earlier answer
            ("chosen", session, ("limit.md", "--loop")): True,
            ("chosen", session, ("limit.md", "--flow")): False,
            ("chosen", session, ("other.md", "--loop")): False,
        }
        for (call, expected), found in zip(calls.items(), self.ask_modules(calls)):
            with self.subTest(call):
                self.assertIs(found, expected)

    def test_answers_are_kept_for_the_others_when_confirm_is_off(self):
        self.env, env = {**self.env, "TOOLKIT_HOOKS_OFF": "confirm"}, self.env
        self.addCleanup(setattr, self, "env", env)
        self.ask("Mode", "How?")
        self.assertEqual(len(self.stored()), 1)
        self.assertEqual(self.judge("git commit -m x")[0], None)


class CommitTest(HookCase):
    only = ("confirm",)

    def test_nobody_was_asked(self):
        path = self.write("message.txt", MESSAGE)
        self.check(
            {
                "git commit -m 'fix: a bug'": "ask",
                f"git --literal-pathspecs commit -F {path} -- a.py": "ask",
                "git add a.py && git commit -m 'fix: a bug'": "ask",
                "git commit --amend --no-edit": "ask",
                "bash -c \"git commit -m 'fix: a bug'\"": "ask",
                "sudo git commit -m 'fix: a bug'": "ask",
                "git commit": "ask",
                "git commit -m 'fix: a bug": "ask",  # cannot be read
                # The same words without a commit
                "git commit --dry-run -m 'fix: a bug'": None,
                "git commit --help": None,
                "git log --grep 'git commit'": None,
                "echo 'git commit -m x'": None,
                "git status # then git commit": None,
                "git add a.py": None,
                "git commit-graph write": None,
                "ls": None,
            }
        )
        self.assertEqual(self.judge("git commit -m x", TOOLKIT_HOOKS_OFF="confirm")[0], None)

    def test_the_question_shows_the_message(self):
        path = self.write("message.txt", MESSAGE)
        self.check_questions(
            {
                f"git commit -F {path}": ("Commit on feature with this message?", MESSAGE),
                "git commit -m 'fix: a bug' -m 'Why it was one.'": ("fix: a bug\n\nWhy it was one.",),
                "git commit -m \"$(cat <<'EOF'\nfix: a bug\n\nWhy.\nEOF\n)\"": ("fix: a bug\n\nWhy.",),
                f"cat > new.txt <<'EOF'\n{MESSAGE}\nEOF\ngit commit -F new.txt": (MESSAGE,),
                f"echo done > new.txt; tee -a new.txt <<< more; git commit -F {self.repo}/new.txt": ("done\nmore",),
                "git commit --amend -m 'fix: a bug'": ("Amend the last commit on feature", "fix: a bug"),
                "git commit --amend --no-edit": ("add the limit\n\nWhy it is needed.",),
                "git commit --fixup HEAD~1": ("fixup! add the counter",),
                "git commit -m 'fix: a bug' --trailer 'Closes: #7'": ("fix: a bug\n\nCloses: #7",),
                "git commit -m 'fix: a bug' --trailer 'Closes=#7'": ("fix: a bug\n\nCloses: #7",),
                f"git commit -m '{'x' * 5000}'": ("[1000 more characters]",),
                # What cannot be read
                "git commit -F gone.txt": ("could not be read", "there is no file", "gone.txt yet"),
                "python3 write.py > new.txt; git commit -F new.txt": ("could not be read", "the same command writes"),
                f"sed -i '' s/a/b/ {path}; git commit -F {path}": ("could not be read", "the same command changes"),
                "git commit -m \"$TEXT\"": ("could not be read", "variable $TEXT"),
                "git commit -m \"$(python3 write.py)\"": ("could not be read",),
                "git commit -m \"`<message.txt`\"": ("could not be read", "from another command"),
                "git commit -m \"fix: $((1 + 2)) bugs\"": ("could not be read", "fix: $() bugs"),
                "git commit -m \"$(<gone.txt)\"": ("could not be read", "there is no file", "gone.txt yet"),
                f"git commit -m \"$(<{path})\"": ("Commit on feature with this message?", MESSAGE),
                "git commit": ("could not be read", "editor"),
                "cd \"$SOMEWHERE\" && git commit -m 'fix: a bug'": ("in a directory that the command does not name",),
                "cd /does/not/exist; git commit -m 'fix: a bug'": ("in a directory that the command does not name",),
                "git -C \"$SOMEWHERE\" commit -m 'fix: a bug'": ("in a directory that the command does not name",),
                "git --git-dir=\"$SOMEWHERE\" commit -m x": ("in a directory that the command does not name",),
                "for d in a b; do git -C \"$d\" commit -am x; done": ("in a directory that the command does not name",),
                "cd \"$SOMEWHERE\" && git commit -F message.txt": ("could not be read", "the directory of its file"),
                f"cd \"$SOMEWHERE\" && git commit -F {path}": (MESSAGE,),
            }
        )

    def test_a_yes_to_the_subject(self):
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        path = self.write("message.txt", MESSAGE)
        os.utime(path)  # written after the answer
        self.check(
            {
                f"git commit -m '{SUBJECT}'": "allow",
                f"git commit -m '{SUBJECT}' -- a.py": "allow",
                f"git commit -m \"$(cat <<'EOF'\n{SUBJECT}\nEOF\n)\"": "allow",
                # Nothing to ask, but the rest of the call needs the usual permission.
                f"git add a.py && git commit -m '{SUBJECT}'": None,
                f"git commit -m '{SUBJECT}' && make deploy": None,
                f"git commit -m '{SUBJECT}' > log.txt": None,
                f"git -c core.pager=less commit -m '{SUBJECT}'": None,
                f"GIT_EDITOR=vi git commit -m '{SUBJECT}'": None,
                f"/tmp/git commit -m '{SUBJECT}'": None,
                # Not what the user saw
                f"git commit -m '{SUBJECT}' -m 'More.'": "ask",
                f"git commit -m '{SUBJECT} and user'": "ask",
                "git commit -m 'feat: limit'": "allow",  # a part of the question, see `stands`
                f"git commit --amend -m '{SUBJECT}'": "ask",
                f"git commit -m '{SUBJECT}' --trailer 'Closes: #7'": "ask",
                f"git commit -F {path}": "ask",
                f'git commit -m "$(cat {path})"': "ask",
                f"git switch -c other && git commit -m '{SUBJECT}'": "ask",
                f"git commit -m '{SUBJECT}' && git commit -m '{SUBJECT}'": "ask",
                # The command does not say in which repository
                f"git -C \"$OTHER\" commit -m '{SUBJECT}'": "ask",
                f"git -C \"$(cat where)\" commit -m '{SUBJECT}'": "ask",
                f"git -C /does/not/exist commit -m '{SUBJECT}'": "ask",
                f"cd \"$OTHER\" && git commit -m '{SUBJECT}'": "ask",
                f"git -C . commit -m '{SUBJECT}'": "allow",
                # A variable that is set first is no command of its own, but it can replace the program
                f"PATH=/tmp/x:$PATH; git commit -m '{SUBJECT}'": None,
                f"PATH=/tmp/x:$PATH\ngit commit -m '{SUBJECT}'": None,
                f"GIT_EDITOR=x; git commit -m '{SUBJECT}'": None,
                f"# the first one\ngit commit -m '{SUBJECT}'": "allow",
            }
        )
        given = {"dangerouslyDisableSandbox": True}
        self.assertEqual(self.judge(f"git commit -m '{SUBJECT}'", given=given)[0], None)
        self.session = "another-session"
        self.assertEqual(self.judge(f"git commit -m '{SUBJECT}'")[0], "ask")

    def test_a_yes_to_a_message_in_a_file(self):
        path = self.write("message.txt", MESSAGE)
        command = f"git --literal-pathspecs commit -F {path} -- a.py"
        time.sleep(0.05)
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        self.assertEqual(self.judge(command)[0], "allow")
        self.assertEqual(self.judge(f"echo x >> {path}; {command}")[0], "ask")
        self.assertEqual(self.judge(f"sed -i '' s/a/b/ {path} && {command}")[0], "ask")
        self.check(
            {
                f'git commit -m "$(cat {path})"': None,
                f'git commit -m "$(cat -- {path})"': None,
                f'git commit -m "$(<{path})"': None,
                f'echo x > {path}; git commit -m "$(<{path})"': "ask",
                f'cat {path} && git commit -m "$(cat {path})"': None,
                f'git commit -m "$(cat {path})" -m "More."': "ask",
                f'git commit -m "$(cat {path}) and more"': "ask",
                f'echo x > {path}; git commit -m "$(cat {path})"': "ask",
                f'git commit -m "$(tail -5 {path})"': "ask",
            }
        )
        question = self.judge(f"cat > {path} <<'EOF'\nfix: another one\nEOF\ngit commit -m \"$(cat {path})\"")[1]
        self.assertIn("fix: another one", question, "not what the file says before the command")
        (self.repo / "a.py").touch()
        self.addCleanup((self.repo / "a.py").unlink)
        (self.repo / "gone.py").touch()
        self.git("add", "gone.py")
        self.addCleanup(self.git, "rm", "--quiet", "--cached", "gone.py")
        (self.repo / "gone.py").unlink()
        self.check(
            {
                # These touch files and no branch
                f"git reset a.py && {command}": None,
                f"git reset -q HEAD a.py && {command}": None,
                f"git reset && {command}": None,
                f"git reset HEAD && {command}": None,
                f"git checkout a.py && {command}": None,
                f"git checkout gone.py && {command}": None,
                f"git checkout HEAD~1 -- a.py && {command}": None,
                f"git restore --staged a.py && {command}": None,
                f"chmod 600 {path}; {command}": None,
                f"git reset HEAD~1 && {command}": "ask",
                f"git reset --soft HEAD~1 && {command}": "ask",
                f"git checkout main && {command}": "ask",
                f"git checkout a.py -- && {command}": "ask",  # a branch with this name
                f"git checkout -b a.py && {command}": "ask",
                f"git checkout --detach && {command}": "ask",
            }
        )
        other = self.write("other.txt", f"{SUBJECT}\n\nAnother body.")
        os.replace(other, path)  # its time of change is an old one
        self.assertEqual(self.judge(command)[0], "ask")
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        self.assertEqual(self.judge(command)[0], "allow")
        os.utime(path)
        self.assertEqual(self.judge(command)[0], "ask")

    def test_files_that_change_after_the_yes(self):
        repo, commit = self.new_clone("changing"), f"git commit -m '{SUBJECT}'"
        for name in ("a.txt", "b.txt", "gone.txt", "sub/c.txt"):
            self.write(f"changing/{name}", "one\n")
        self.git("add", "--all", cwd=repo)
        self.git("commit", "--quiet", "--message", "files", cwd=repo)
        self.write("changing/a.txt", "another size\n")  # git goes by size and time
        self.write("changing/new.txt", "new\n")
        (repo / "gone.txt").unlink()
        time.sleep(0.05)
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        self.git("add", "a.txt", cwd=repo)
        (repo / "a.txt").write_text("another size\n", encoding="utf-8")  # written again with the same content
        self.check({commit: "allow", f"{commit} --all": "allow", f"git add -A && {commit}": None}, cwd=repo)
        (repo / "b.txt").write_text("two\n", encoding="utf-8")
        (repo / "newer.txt").write_text("newer\n", encoding="utf-8")
        table = {
            commit: "",
            f"{commit} -- a.txt": "",
            f"git add a.txt new.txt && {commit}": "",
            f"git add sub && {commit}": "",
            f"cd sub && git add . && {commit}": "",
            f"{commit} -a": "b.txt",
            f"{commit} -- a.txt b.txt": "b.txt",
            f"{commit} --include b.txt": "b.txt",
            f'{commit} -- "$FILE"': "b.txt",
            f"git add -u && {commit}": "b.txt",
            f"git add newer.txt && {commit}": "newer.txt",
            f"git add -A && {commit}": "b.txt, newer.txt",
            f"cd sub && git add -A && {commit}": "b.txt, newer.txt",
            f'git add "$FILE" && {commit}': "b.txt, newer.txt",
        }
        for command, decision, reason in self.judge_all(table, cwd=repo):
            with self.subTest(command=command):
                self.assertEqual(decision == "ask", bool(table[command]), reason)
                if table[command]:
                    self.assertEqual(reason.partition("Changed since your yes: ")[2], table[command])
        self.git("add", "b.txt", cwd=repo)
        self.assertEqual(self.judge(commit, cwd=repo)[0], "ask", "what is staged goes in without a path too")
        self.assertEqual(self.judge(f"{commit} -- a.txt", cwd=repo)[0], "allow")
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        self.check({commit: "allow", f"git add -A && {commit}": None}, cwd=repo)
        (repo / "sub/c.txt").unlink()
        self.assertIn("Changed since your yes: sub/c.txt", self.judge(f"{commit} --all", cwd=repo)[1])
        self.assertEqual(self.judge(f"{commit} -- a.txt", cwd=repo)[0], "allow")

    def test_a_changed_plan_goes_by_its_time(self):
        """The record of the changed files leaves out docs/plans, because ticks do not void a review."""
        repo, commit = self.new_clone("planned"), f"git commit -m '{SUBJECT}' --all"
        plan = self.write("planned/docs/plans/a.md", "one\n")
        self.git("add", "--all", cwd=repo)
        self.git("commit", "--quiet", "--message", "plan", cwd=repo)
        plan.write_text("two\n", encoding="utf-8")
        time.sleep(0.05)
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        self.assertEqual(self.judge(commit, cwd=repo)[0], "allow")
        plan.write_text("three\n", encoding="utf-8")
        self.assertIn("Changed since your yes: docs/plans/a.md", self.judge(commit, cwd=repo)[1])

    def test_a_yes_to_a_message_that_cannot_be_read(self):
        self.ask("Commit", "Commit with `$MESSAGE`?")
        self.assertEqual(self.judge('git commit -m "$MESSAGE"')[0], "ask")

    def test_a_message_that_was_only_written_to_a_file(self):
        """The question names the subject. The rest counts as seen only when Claude printed it before the answer."""

        def row(text, minutes=0, **more):
            when = datetime.fromtimestamp(time.time() + 60 * minutes, timezone.utc).isoformat()
            content = [{"type": "text", "text": text}] if text else [{"type": "tool_use", "name": "Bash", "input": {}}]
            return {"type": "assistant", "timestamp": when, "message": {"content": content}, **more}

        path = self.write("message.txt", MESSAGE)
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        printed = f"This is the message:\n\n```\n{MESSAGE}\n```"
        event = {"hook_event_name": "PreToolUse", "tool_name": "Bash"}
        event["tool_input"] = {"command": f"git commit -F {path}"}
        for name, rows, expected in (
            ("printed", [row(printed, -1), row("", -1)], "allow"),
            ("not printed", [row("I commit it now.", -1), row("", -1)], "ask"),
            ("another text", [row(printed.replace("limit", "limits"), -1)], "ask"),
            ("printed after the answer", [row("", -1), row(printed, 1)], "ask"),
            ("by an agent", [row("", -1), row(printed, -1, isSidechain=True)], "ask"),
            ("no message in it", [{"type": "user"}, "damaged"], "allow"),
            ("no transcript", None, "allow"),
        ):
            with self.subTest(name):
                transcript = self.base / "talk.jsonl"
                lines = [entry if isinstance(entry, str) else json.dumps(entry) for entry in rows or ()]
                transcript.write_text("\n".join(lines), encoding="utf-8")
                seen = str(transcript) if rows else "/does/not/exist"
                output = self.run_hook({**event, "transcript_path": seen})["hookSpecificOutput"]
                self.assertEqual(output["permissionDecision"], expected)
                if expected == "ask":
                    self.assertIn(MESSAGE, output["permissionDecisionReason"])

    def test_a_yes_to_the_whole_message(self):
        option = {"label": "Commit it (Recommended)", "description": MESSAGE.replace("\n", "\n  ")}
        self.ask("Commit msg", "Commit with this message?", options=(option, "Stop"))
        self.assertEqual(self.judge(f"git commit -m \"$(cat <<'EOF'\n{MESSAGE}\nEOF\n)\"")[0], "allow")
        self.assertEqual(self.judge(f"git commit -m '{MESSAGE} Or 200.'")[0], "ask")

    def test_answers_that_are_no_yes(self):
        question = f"Commit with this message? {SUBJECT}"
        command = f"git commit -m '{SUBJECT}'"
        dialogs = (
            {"answer": 1},
            {"options": ("No, not yet", "Yes")},
            {"options": ("Pomiń", "Tak")},
            {"options": ("Change the message", "Yes")},
            {"options": ("No, not yet", "Commit it"), "answer": "ok"},
            {"options": ("No, not yet", "Commit it"), "answer": "yes, commit it"},
            {"afkTimeoutMs": 60000},
        )
        typed_wishes = ("yes, but shorter", "ok?? why this file", "ok?", "yes, without b.txt", "commit it as a fix")
        typed_wishes += ("don't commit", "go to the tests first", "looks", "please", "looks good, drop the body", "...")
        dialogs += tuple({"answer": typed} for typed in typed_wishes)
        rows = [({"header": "Commit", "question": question, **given}, command, "ask") for given in dialogs]
        for typed in ("yes", "ok", "Tak.", "yes please", "Yes, commit it", "go ahead", "tak, commituj", "LGTM!",
                      "looks good to me", "ok, commit and push"):
            rows.append(({"header": "Commit", "question": question, "answer": typed}, command, "allow"))
        for header in ("Commit", "COMMIT msg", "1. Commit"):
            rows.append(({"header": header, "question": question}, command, "allow"))
        for header in ("Push", "Committee", ""):
            rows.append(({"header": header, "question": question}, command, "ask"))
        self.check_answers(rows)

    def test_a_first_option_that_does_something_else(self):
        """The first option is the recommended one, and after a failed check that is often to wait."""
        goes_on = ("Commit it (Recommended)", "Yes", "Looks good, no changes", "Only commit", "Tak, zrób commit")
        goes_on += ("Go ahead", "Commit without the change", "1. Commit", "Correct, commit it", "fix: run without a lock")
        does_not = ("Fix the test first (Recommended)", "Repair first (Recommended)", "Keep it local (Recommended)")
        does_not += ("Hold off until the tests pass (Recommended)", "Keep it uncommitted", "Stage only, no commit")
        does_not += ("Abort", "Reject", "Nothing, thanks", "Only show the diff", "Commit after the review")
        does_not += ("Commit it later", "Yes, but shorter", "Split into two commits", "Correct the message")
        does_not += ("Stay on the branch, no commit", "Najpierw napraw test", "Przerwij", "Odrzuć", "Wstrzymaj")
        does_not += ("Zrób commit po testach", "Tak, ale krócej")
        labels = goes_on + does_not
        found = self.ask_modules([("agrees", {"first": True, "label": label}) for label in labels])
        for label, agrees in zip(labels, found):
            with self.subTest(label):
                self.assertIs(agrees, label in goes_on)
        question = f"Commit with this message? {SUBJECT}. One test fails."
        self.ask("Commit", question, options=("Fix the test first (Recommended)", "Commit it"))
        self.assertEqual(self.judge(f"git commit -m '{SUBJECT}'")[0], "ask")

    def test_a_subject_that_sounds_like_a_refusal(self):
        self.ask("Commit", "Which message?", options=("Stop the timer after the test", "Halt the timer"))
        self.assertEqual(self.judge("git commit -m 'Stop the timer after the test'")[0], "allow")
        self.assertEqual(self.judge("git commit -m 'the timer'")[0], "ask")

    def test_a_later_no_in_other_words(self):
        command, question = f"git commit -m '{SUBJECT}'", f"Commit with this message? {SUBJECT}"
        for name, given in {
            "typed text": {"question": f"Still commit `{SUBJECT}`?", "answer": "no, wait"},
            "closed by itself": {"question": f"Still commit `{SUBJECT}`?", "afkTimeoutMs": 60000},
            "the same with other options": {"question": question, "options": ("Commit it", "Stop"), "afkTimeoutMs": 1},
            "another option": {"question": f"Which files go into `{SUBJECT}`?", "answer": 1},
        }.items():
            with self.subTest(name):
                self.session = f"later-{name.replace(' ', '-')}"
                self.ask("Commit", question)
                self.assertEqual(self.judge(command)[0], "allow")
                self.ask("Commit", **given)
                self.assertEqual(self.judge(command)[0], "ask")
        self.session = "later-unrelated"
        self.ask("Commit", question)
        self.ask("Files", "Which files belong to it?", answer="all of them")
        self.assertEqual(self.judge(command)[0], "allow")

    def test_the_last_answer_counts(self):
        command, question = f"git commit -m '{SUBJECT}'", f"Commit with this message? {SUBJECT}"
        self.ask("Commit", question)
        self.assertEqual(self.judge(command)[0], "allow")
        self.ask("Commit", question, afkTimeoutMs=60000)
        self.assertEqual(self.judge(command)[0], "ask")
        self.ask("Commit", question)
        self.assertEqual(self.judge(command)[0], "allow")
        self.ask("Commit", f"Really commit `{SUBJECT}`?", answer=1)
        self.assertEqual(self.judge(command)[0], "ask")

    def test_a_yes_belongs_to_one_state_of_one_repository(self):
        repo = self.new_clone("moving")
        other = self.second_clone("standing", repo)
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        command = f"git commit -m '{SUBJECT}'"
        self.assertEqual(self.judge(command, cwd=repo)[0], "allow")
        self.assertEqual(self.judge(command, cwd=other)[0], "ask")
        self.assertEqual(self.judge(f"git -C {other} commit -m '{SUBJECT}'", cwd=repo)[0], "ask")
        self.assertEqual(self.judge(f"git -C {repo} commit -m '{SUBJECT}'", cwd=other)[0], "allow")
        self.git("switch", "--quiet", "--create", "other", cwd=repo)
        self.assertEqual(self.judge(command, cwd=repo)[0], "ask")
        self.git("switch", "--quiet", "feature", cwd=repo)
        self.assertEqual(self.judge(command, cwd=repo)[0], "allow")
        self.git("commit", "--quiet", "--allow-empty", "--message", SUBJECT, cwd=repo)
        self.assertEqual(self.judge(command, cwd=repo)[0], "ask")

    def test_a_dialog_in_the_directory_above(self):
        """The session was started in a folder that holds several repositories."""
        folder = self.base / "projects"
        folder.mkdir()
        api, web = (self.new_clone(f"projects/{name}") for name in ("api", "web"))
        env = {"CLAUDE_PROJECT_DIR": str(folder)}
        command = f"commit -m '{SUBJECT}'"
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=folder)
        self.assertEqual(self.judge(f"git -C {self.repo} {command}", cwd=folder, **env)[0], "ask", "it is elsewhere")
        self.assertEqual(self.judge(f"git -C api commit -m '{SUBJECT}' -m 'More.'", cwd=folder, **env)[0], "ask")
        self.assertEqual(self.judge(f"cd api && git {command}", cwd=folder, **env)[0], None)
        self.assertEqual(self.judge(f"git -C api {command}", cwd=folder, **env)[0], "allow")
        self.assertEqual(self.judge(f"git -C web {command}", cwd=folder, **env)[0], "ask", "one yes, one repository")
        self.ask("Push", "Push feature to origin?", cwd=folder)
        self.assertEqual(self.judge("git -C api push -u origin feature", cwd=folder, **env)[0], "allow")
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=folder)
        self.git("commit", "--quiet", "--allow-empty", "--message", "one more", cwd=web)
        self.assertEqual(self.judge(f"git -C web {command}", cwd=folder, **env)[0], "ask", "HEAD has moved since")
        self.assertEqual(self.judge(f"git -C api {command}", cwd=folder, **env)[0], "allow")
        self.ask("Commit", f"Still commit `{SUBJECT}`?", answer=1, cwd=folder)
        self.assertEqual(self.judge(f"git {command}", cwd=api, **env)[0], "ask", "a later no from above counts too")

    def test_a_dialog_in_another_worktree(self):
        repo, command = self.new_clone("with-trees"), f"git commit -m '{SUBJECT}'"
        trees = [self.base / name for name in ("tree-1", "tree-2")]
        for tree in trees:
            self.git("worktree", "add", "--quiet", str(tree), "-b", tree.name, cwd=repo)
        time.sleep(0.05)
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        self.assertEqual(self.judge(f"cd {trees[0]} && git add a.py && {command}", cwd=repo)[0], None)
        self.assertEqual(self.judge(command, cwd=trees[0])[0], "allow")
        self.assertEqual(self.judge(command, cwd=trees[1])[0], "ask")
        self.assertEqual(self.judge(command, cwd=repo)[0], "ask", "the yes belongs to the first worktree now")
        self.ask("Commit", f"Commit with this message? {SUBJECT}", cwd=repo)
        self.git("switch", "--quiet", "--create", "elsewhere", cwd=trees[1])
        self.assertEqual(self.judge(command, cwd=trees[1])[0], "ask", "another branch than at the time of the answer")

    def test_the_first_commit_of_a_repository(self):
        repo = self.repo / "nested"
        self.git("init", "--quiet", "--initial-branch=main", str(repo), cwd=self.base)
        self.ask("Commit", f"Commit? {SUBJECT}", cwd=repo)
        self.assertEqual(self.judge(f"git commit -m '{SUBJECT}'", cwd=repo)[0], "allow")
        self.assertIn("Commit on main with", self.judge("git commit -m 'x'", cwd=repo)[1])

    def test_a_merge_that_waits_for_its_commit(self):
        repo = self.new_clone("merging")
        self.git("switch", "--quiet", "--create", "side", "HEAD~1", cwd=repo)
        self.git("commit", "--quiet", "--allow-empty", "--message", "on the side", cwd=repo)
        self.git("merge", "--quiet", "--no-commit", "--no-ff", "feature", cwd=repo)
        decision, reason = self.judge("git commit --no-edit", cwd=repo)
        self.assertEqual(decision, "ask")
        self.assertIn("Merge branch 'feature' into side", reason)

    def test_repositories_of_a_test(self):
        fixture, remote = self.base / "fixture", self.new_clone("elsewhere")
        self.git("init", "--quiet", str(fixture), cwd=self.base)
        with tempfile.TemporaryDirectory() as folder:
            self.check(
                {
                    f"cd {fixture} && git commit -m x": None,
                    f"git -C {fixture} commit -m x": None,
                    f"cd {fixture} && git push {self.base}/work.git main": None,
                    f"mkdir {folder}/new && cd {folder}/new && git init && git commit -m x": None,
                    f"cd {folder} && git init --bare o.git && git clone o.git w && cd w && git commit -m x": None,
                    "D=$(mktemp -d); cd \"$D\"; git init -q; git commit -q --allow-empty -m x": None,
                    f"cd {fixture} && git push https://github.com/example/work.git main": "ask",
                    f"cd {folder} && git clone https://github.com/example/work.git w && cd w && git commit -m x": "ask",
                    f"cd {remote} && git commit -m x": "ask",
                    f"cd {folder}/missing; git commit -m x": "ask",  # stays where it was
                    "git init nested/new && cd nested/new && git commit -m x": "ask",  # in the project
                }
            )

    def test_repositories_that_look_like_a_test(self):
        """A bare one, the project itself by another way, and one with a remote that is no temporary directory."""
        bare, empty, served = self.base / "bare.git", self.base / "empty", self.base / "served"
        self.git("clone", "--quiet", "--bare", str(self.repo), str(bare), cwd=self.base)
        self.git("remote", "set-url", "origin", "git@github.com:example/work.git", cwd=bare)
        self.git("init", "--quiet", str(served), cwd=self.base)
        self.git("remote", "add", "origin", "/srv/git/work.git", cwd=served)
        empty.mkdir()
        project = f"{self.repo}/.git"
        self.check(
            {
                f"cd {bare} && git push origin feature": "ask",
                f"git -C {bare} push origin feature": "ask",
                f"cd {empty} && git --git-dir={bare} push origin feature": "ask",
                f"cd {empty} && git --git-dir {project} --work-tree {self.repo} commit -m x": "ask",
                f"cd {empty} && GIT_DIR={project} git push origin feature": "ask",
                f"cd {empty} && GIT_DIR={project} GIT_WORK_TREE={self.repo} git commit -m x": "ask",
                f"cd {empty} && export GIT_DIR={project} && git push origin feature": "ask",
                f"cd {served} && git commit -m x": "ask",
                f"cd {empty} && git commit -m x": None,  # there is no repository, so nothing happens
                f"cd {served} && git -C \"$OTHER\" commit -m x": "ask",
            }
        )
        fixture = self.base / "a-fixture"
        self.git("init", "--quiet", str(fixture), cwd=self.base)
        self.assertEqual(self.judge("git commit -m x", cwd=fixture)[0], None)
        self.assertEqual(self.judge("cd \"$OTHER\" && git commit -m x", cwd=fixture)[0], "ask")

    def test_the_repository_around_the_project(self):
        outer, project = self.base / "outer", self.base / "outer/app"
        for folder in (outer, project):
            self.git("init", "--quiet", str(folder), cwd=self.base)
        self.assertEqual(self.judge("git commit -m x", cwd=outer, CLAUDE_PROJECT_DIR=str(project))[0], "ask")

    def test_a_project_in_a_repository_without_a_remote(self):
        project = self.base / "Local"
        self.git("init", "--quiet", str(project), cwd=self.base)
        command = f"cd {self.base} && GIT_DIR={project}/.git git commit -m x"
        self.assertEqual(self.judge(command, CLAUDE_PROJECT_DIR=str(project))[0], "ask")

    def test_a_worktree_of_the_project_is_no_test(self):
        project, tree = self.base / "local", self.base / "local-tree"
        self.git("init", "--quiet", str(project), cwd=self.base)
        self.git("commit", "--quiet", "--allow-empty", "--message", "first", cwd=project)
        self.git("worktree", "add", "--quiet", str(tree), cwd=project)
        self.assertEqual(self.judge("git commit -m x", cwd=tree, CLAUDE_PROJECT_DIR=str(project))[0], "ask")


class PushTest(HookCase):
    only = ("confirm",)

    def test_the_question_lists_the_commits(self):
        self.git("tag", "--force", "v1")
        many = self.new_clone("many")
        for number in range(11):
            self.git("commit", "--quiet", "--allow-empty", "--message", f"change {number}", cwd=many)
        self.git("update-ref", "refs/remotes/origin/feature", "feature~1")
        self.addCleanup(self.git, "update-ref", "-d", "refs/remotes/origin/feature")
        self.check_questions(
            {
                "git push": ("Push 1 commit to origin/feature?\n\n- add the limit",),
                "git push -u origin feature": ("Push 1 commit to origin/feature?",),
                "git push origin HEAD": ("Push 1 commit to origin/feature?",),
                "git push origin HEAD:other": ("Push 1 commit to origin/other?", "This creates the branch there."),
                f"cd {many} && git push": ("Push 13 commits to origin/feature?", "- change 10\n", "- and 3 more"),
                "git push origin v1": ("Push the tag v1 to origin?",),
                "git push --tags": ("Push every tag to origin?",),
                "git push origin --delete other": ("Delete other on origin?",),
                "git push origin :other": ("Delete other on origin?",),
                "git push origin a b": ("Push a, b to origin?",),
                "git push origin gone": ("Push to origin/gone? The commits could not be listed.",),
                "git push https://me:pass@example.com/x.git feature": ("to https://example.com/x.git feature?",),
                "git pull --rebase && git push": ("An earlier part of the same command changes the branch",),
                "git push origin feature --tags": ("Push 1 commit to origin/feature? It also pushes every tag.\n",),
                "git push --follow-tags": ("It also pushes the tags of these commits.",),
                "git push --prune origin feature": ("It also deletes branches there that do not exist here.",),
                "git push --force-with-lease": ("Push 1 commit to origin/feature? It overwrites what is on the remote",),
                "git push --force-with-lease=feature:v1 origin feature": ("It overwrites what is on the remote",),
                "git tag -a v2 -m 'v2' && git push origin v2": ("Push the tag v2 to origin?",),
                "git push origin ${NAME:-feature}:other": ("Push to origin/other?",),
            }
        )
        elsewhere = "in a directory that the command does not name?"
        for command, expected in {
            "git -C \"$OTHER\" push": f"Push the current branch {elsewhere}",
            "git -C \"$OTHER\" push origin HEAD": f"Push the current branch to origin {elsewhere}",
            "git -C \"$OTHER\" push origin other": f"Push other to origin {elsewhere}",
            "for d in api web; do (cd \"$d\" && git push); done": f"Push the current branch {elsewhere}",
            "git -C \"$OTHER\" push origin --delete other": f"Delete other on origin {elsewhere}",
        }.items():
            with self.subTest(command):
                self.assertEqual(self.judge(command), ("ask", expected))

    def test_a_yes(self):
        self.ask("Push", "Push 2 commits to `origin/feature`?")
        self.check(
            {
                "git push": "allow",
                "git push -u origin feature": "allow",
                "git push origin HEAD:refs/heads/feature": "allow",
                "git push -u origin feature 2>&1": "allow",
                "git push -u origin feature 2>&1 | tail -3": None,
                "git fetch && git push": None,
                "git push --receive-pack=./x origin feature": None,
                "git push --dry-run": None,
                "git push -n origin other": None,
                "git push --help": None,
                "git push origin other": "ask",
                "git push origin feature other": "ask",
                "git push origin feature-2": "ask",
                "git push origin x/feature": "ask",
                "git push upstream feature": "ask",
                "git push git@example.com:other/work.git feature": "ask",
                "git push origin --delete feature": "ask",
                "git push origin :feature": "ask",
                "git push --all": "ask",
                "git push --tags": "ask",
                "git pull && git push": "ask",
                "git -C \"$OTHER\" push origin feature": "ask",
                "cd \"$OTHER\" && git push origin feature": "ask",
                "git push origin feature --tags": "ask",
                "git push --tags origin feature": "ask",
                "git push --follow-tags origin feature": "ask",
                "git push --prune origin feature": "ask",
                "git push --force-with-lease origin feature": "ask",
            }
        )

    def test_a_yes_belongs_to_one_remote(self):
        repo = self.new_clone("forked")
        for name in ("upstream", "fork"):
            self.git("remote", "add", name, f"git@github.com:{name}/work.git", cwd=repo)
        for question, table in {
            "Push feature to origin?": {
                "git push origin feature": "allow",
                "git push upstream feature": "ask",
                "git push git@example.com:other/work.git feature": "ask",
            },
            "Push feature to upstream?": {"git push upstream feature": "allow", "git push origin feature": "ask"},
            "Push feature?": {"git push origin feature": "allow", "git push fork feature": "ask"},
            "Push feature to git@example.com:other/work.git?": {
                "git push git@example.com:other/work.git feature": "allow",
                "git push origin feature": "ask",
            },
        }.items():
            self.session = f"remote-{len(question)}"
            self.ask("Push", question, cwd=repo)
            self.check(table, cwd=repo)
        self.git("config", "branch.feature.pushRemote", "fork", cwd=repo)
        self.session = "remote-usual"
        self.ask("Push", "Push feature?", cwd=repo)
        self.check({"git push fork feature": "allow", "git push origin feature": "ask"}, cwd=repo)

    def test_a_yes_belongs_to_one_commit(self):
        repo = self.new_clone("pushing")
        self.ask("Push?", "Push feature to origin?", cwd=repo)
        self.assertEqual(self.judge("git push", cwd=repo)[0], "allow")
        self.assertEqual(self.judge("git push origin feature", cwd=self.second_clone("pushing-too", repo))[0], "ask")
        self.git("commit", "--quiet", "--allow-empty", "--message", "one more", cwd=repo)
        self.assertEqual(self.judge("git push", cwd=repo)[0], "ask")

    def test_other_answers(self):
        lease = "git push --force-with-lease origin feature"
        rows = (
            ("Push", "Force-push feature to origin with --force-with-lease?", 0, lease, "allow"),
            ("Push", "Push feature to origin? It overwrites the 1 commit there.", 0, lease, "allow"),
            ("Push", "Wypchnąć feature do origin? To nadpisze 1 commit.", 0, lease, "allow"),
            ("Push", "Force-push feature to origin?", 1, lease, "ask"),
            ("Push", "Force-push other to origin?", 0, lease, "ask"),
            ("Push", "Push feature to origin and leave fix/force-logout and force-login?", 0, lease, "ask"),
            ("Push", "Push feature to origin? It sends: - add the counter - add the limit", 0, lease, "ask"),
            ("Push", "Push feature to origin without force?", 0, lease, "ask"),
            ("Push", "Force-push feature to origin? It sends: - add the counter - add the limit", 0, lease, "allow"),
            ("Push", "Push to origin/feature-2?", 0, "git push", "ask"),
            ("Push", "Push now?", 0, "git push", "ask"),  # names no branch
            ("Commit", "Commit on feature?", 0, "git push", "ask"),
            ("Push", "Push to origin/feature?", 1, "git push", "ask"),
            ("Push", "Push all tags to origin?", 0, "git push --tags", "allow"),
            ("Push", "Push feature with its tags to origin?", 0, "git push --follow-tags origin feature", "allow"),
            ("Push", "Push feature to origin and prune the rest?", 0, "git push --prune origin feature", "allow"),
            ("Push", "Push the branch feature/tags to origin?", 0, "git push --tags", "ask"),
            ("Push", "Delete origin/other?", 0, "git push origin --delete other", "allow"),
        )
        self.check_answers([({"header": row[0], "question": row[1], "answer": row[2]}, *row[3:]) for row in rows])


class PullRequestTest(HookCase):
    only = ("confirm",)

    def test_the_question_shows_the_text(self):
        path = self.write("body.md", "One client could use up the whole pool.\n")
        self.check_questions(
            {
                f"gh pr create --base main --title '{SUBJECT}' --body-file {path}": (
                    "Open a pull request into main?", f"Title: {SUBJECT}", "One client could use up the whole pool.",
                ),
                f"gh pr create -d -t '{SUBJECT}' -b 'Why.'": ("Open a draft pull request into main?", "Why."),
                "gh pr create --fill": ("come from the commits",),
                f"gh pr create -t '{SUBJECT}' -b '{'x' * 1600}'": ("x" * 1500 + "\n[100 more characters]",),
                f"gh pr create -t '{SUBJECT}' -F gone.md": ("The text could not be read: there is no file",),
                f"glab mr create -t '{SUBJECT}' -d 'Why.' -b dev --yes": ("Open a merge request into dev?", "Why."),
                f"gh pr edit 12 --body-file {path}": ("Update pull request #12?", "One client"),
                "gh pr edit --title 'New'": ("Update pull request of this branch?", "Title: New"),
                "gh pr edit 12 --add-reviewer dana --add-label 'needs work'": (
                    "Update pull request #12 with `--add-reviewer dana --add-label 'needs work'`?",
                ),
                "glab mr update 12 --ready": ("Update merge request !12 with `--ready`?",),
                "gh pr merge 12 --squash": ("Merge pull request #12?",),
                "gh pr ready 12": ("Mark pull request #12 as ready for review?",),
                "gh pr ready 12 --undo": ("Turn pull request #12 back into a draft?",),
                "gh pr merge https://github.com/example/work/pull/12": ("Merge pull request https://github.com/",),
                "gh pr merge 12 -R other/repo": ("The repository is other/repo.",),
                "gh pr -R other/repo merge 12": ("Merge pull request #12? The repository is other/repo.",),
                "gh pr --repo other/repo create -t x -b y": ("into the default branch?", "The repository is other/repo."),
                "gh pr --repo=other/repo merge 12": ("Merge pull request #12? The repository is other/repo.",),
                "GH_REPO=other/repo gh pr merge 12": ("The repository is other/repo.",),
                "glab mr -R other/repo merge 12": ("Merge merge request !12? The repository is other/repo.",),
                "gh pr merge --squash 12": ("Merge pull request #12?",),
                "glab mr merge 12 --squash --yes": ("Merge merge request !12?",),
                "gh pr merge 12 --admin": ("`--admin` bypasses the rules",),
                "gh pr create -t x -b y --dry-run=false": ("Open a pull request into main?",),
                "cd \"$OTHER\" && gh pr create -t x -b y": ("into the default branch?", "does not name the directory"),
                "glab mr for 12": ("Open a merge request into main?",),
                "glab mr update 12 --title 'New'": ("Update merge request !12?",),
                "glab mr merge 12 -y": ("Merge merge request !12?",),
                "glab mr approve 12": ("Approve merge request !12?",),
            }
        )

    def test_commands_that_change_no_pull_request(self):
        self.check(
            dict.fromkeys(
                ("gh pr view 12", "gh pr list", "gh pr checks 12", "gh pr diff 12", "gh pr create --help")
                + ("gh pr create --dry-run -t x -b y",)
                + ("glab mr list", "glab mr view 12", "glab mr create -h", "gh repo view", "echo gh pr create"),
            )
        )

    def test_a_yes_to_a_new_one(self):
        path = self.write("body.md", "Why.\n")
        time.sleep(0.05)
        self.ask("Pull request", f"Create the pull request `{SUBJECT}` into main?")
        self.check(
            {
                f"gh pr create --base main --head feature --title '{SUBJECT}' --body-file {path}": "allow",
                f"gh pr edit 12 --title '{SUBJECT}' --body-file {path}": "allow",
                f"gh pr create -t '{SUBJECT}' -F {path} && gh pr view": None,
                f"gh pr create -t '{SUBJECT} and user' -F {path}": "ask",
                f"gh pr create -t '{SUBJECT}' -b 'A text that nobody saw.'": "ask",
                f"gh pr create -t '{SUBJECT}' --fill": "ask",
                f"echo x > {path}; gh pr create -t '{SUBJECT}' -F {path}": "ask",
                "gh pr edit 12 --add-label bug": "ask",
                "gh pr merge 12": "ask",
                # Another base or another repository than the question named
                f"gh pr create --base production --title '{SUBJECT}' --body-file {path}": "ask",
                f"gh pr create --base origin -t '{SUBJECT}' -F {path}": "ask",
                f"gh pr create -R other/repo --base main -t '{SUBJECT}' -F {path}": "ask",
                f"GH_REPO=other/repo gh pr create --base main -t '{SUBJECT}' -F {path}": "ask",
                f"gh pr create -R example/work --base main -t '{SUBJECT}' -F {path}": "allow",
                f"gh pr create -R github.com/example/work --base main -t '{SUBJECT}' -F {path}": "allow",
                f"gh pr create --repo https://github.com/example/work -B main -t '{SUBJECT}' -F {path}": "allow",
                f"glab mr create -t '{SUBJECT}' --description-file {path} --target-branch main --yes": "allow",
                f"glab mr create -t '{SUBJECT}' --description-file {path} --target-branch dev --yes": "ask",
            }
        )
        os.utime(path)
        self.assertEqual(self.judge(f"gh pr create -t '{SUBJECT}' -F {path}")[0], "ask")

    def test_the_base_of_a_question(self):
        title = "Move the limit into config"
        rows = (
            (f"Create `{title}`?", "--base production", "allow"),  # names none
            (f"Create `{title}` into `origin/production`?", "--base production", "allow"),
            (f"Create `{title}` against the branch main.", "--base production", "ask"),  # a branch of origin
            (f"Create `{title}` into develop?", "", "ask"),  # it would go to main
            (f"Turn `{title}` into a pull request?", "", "allow"),
        )
        command = f"gh pr create -t '{title}'"
        self.check_answers([({"header": "PR", "question": row[0]}, f"{command} {row[1]}", row[2]) for row in rows])

    def test_a_draft_as_the_second_option(self):
        command, rows = f"gh pr create -t '{SUBJECT}' -b 'Why.'", []
        for label, options, expected in (
            ("Create a draft", "--draft", "allow"),
            ("Open it as a draft instead", "-d", "allow"),
            ("Draft PR", "--draft", "allow"),
            ("Create a draft", "", "ask"),
            ("Create a draft", "--draft --base production", "ask"),
            ("Create it, not as a draft", "--draft", "ask"),
            ("Write another draft of the text", "--draft", "ask"),
            ("Change the title", "--draft", "ask"),
        ):
            dialog = {"options": ("Create it (Recommended)", label), "answer": 1}
            dialog.update(header="Pull request", question=f"Create `{SUBJECT}` into main?\n\nWhy.")
            rows.append((dialog, f"{command} {options}", expected))
        self.check_answers(rows)

    def test_a_yes_belongs_to_one_state_of_one_repository(self):
        repo = self.new_clone("requesting")
        self.ask("Pull request", f"Create the pull request `{SUBJECT}` into main?", cwd=repo)
        command = f"gh pr create -t '{SUBJECT}'"
        self.assertEqual(self.judge(command, cwd=repo)[0], "allow")
        self.assertEqual(self.judge(command, cwd=self.second_clone("requesting-too", repo))[0], "ask")
        self.git("commit", "--quiet", "--allow-empty", "--message", "one more", cwd=repo)
        self.assertEqual(self.judge(command, cwd=repo)[0], "ask")

    def test_a_yes_to_an_existing_one(self):
        merge = "Merge pull request #12?"
        rows = (
            ("Update", "Update pull request #12 with this text?", "gh pr edit 12 --add-label bug", "allow"),
            ("PR", "Update https://github.com/a/b/pull/12?", "gh pr edit 12 --base main", "allow"),
            ("MR", "Update !12?", "glab mr update 12 --label bug", "allow"),
            ("PR", "Update #120?", "gh pr edit 12 --add-label bug", "ask"),
            ("PR", "Update the 12 labels of #7?", "gh pr edit 12 --add-label bug", "ask"),
            ("PR", "Update the pull request?", "gh pr edit --add-label bug", "ask"),
            ("Project", "Update pull request #12?", "gh pr edit 12 --add-label bug", "ask"),
            ("Merge", merge, "gh pr merge 12 --squash", "allow"),
            ("Merge", merge, "gh pr merge --squash 12", "allow"),
            ("Merge", merge, "gh pr merge --delete-branch --squash 12", "allow"),
            ("MR", "Merge merge request !12?", "glab mr merge 12", "allow"),
            ("MR", "Merge merge request !12?", "glab mr merge 12 --squash --yes", "allow"),
            ("PR", "Mark #12 as ready for review?", "gh pr ready 12", "allow"),
            ("MR", "Approve !12?", "glab mr approve 12", "allow"),
            # Another number or another action
            ("Merge", "Merge pull request #7?", "gh pr merge 12", "ask"),
            ("PR", "Mark #7 as ready for review?", "gh pr ready 12", "ask"),
            ("MR", "Approve !7?", "glab mr approve 12", "ask"),
            ("MR", "Update merge request !12?", "glab mr merge 12", "ask"),
            ("MR", "Update merge request !12?", "glab mr approve 12", "ask"),
            ("Merge", merge, "gh pr merge 12 --admin", "ask"),
            ("Merge", "Merge pull request #12 with admin rights?", "gh pr merge 12 --admin", "allow"),
            # Another repository
            ("Merge", merge, "gh pr merge 12 -R other/repo", "ask"),
            ("Merge", merge, "gh pr -R other/repo merge 12", "ask"),
            ("Merge", merge, "gh pr merge https://github.com/other/repo/pull/12", "ask"),
            ("Merge", merge, "gh pr merge https://github.com/example/work/pull/12", "allow"),
            ("Merge", "Merge pull request #12 of Other/Repo?", "gh pr merge 12 -R github.com/other/repo", "allow"),
        )
        self.check_answers([({"header": row[0], "question": row[1]}, *row[2:]) for row in rows])

    def test_an_approval_is_a_word_of_the_user(self):
        path = self.write("review.md", "It works.\n")
        time.sleep(0.05)
        self.check(
            {
                "gh pr review 12 --approve": "ask",
                f"gh pr review 12 -a -F {path}": "ask",
                "gh pr review 12 --comment -b 'Not --approve yet'": "ask",
                "gh pr review 12 --request-changes -b 'A bug'": "ask",
                "gh pr review 12 --approve && echo 'open": "ask",
            }
        )
        self.assertEqual(self.judge("gh pr review 12 -a -b 'Fine.'")[1], "Approve pull request #12?\n\nFine.")
        self.ask("Approve", "Approve pull request #12 with this text?")
        table = {f"gh pr review 12 --approve -F {path}": "allow", "gh pr review 12 --approve": "allow"}
        table.update({"gh pr review 12 --approve -b 'Another text'": "ask", "gh pr review 7 --approve": "ask"})
        self.check(table)


class PublicTest(HookCase):
    """Comments, issues, releases, runs and writes with the API."""

    only = ("confirm",)

    def test_the_question_shows_what_goes_out(self):
        body, notes = self.write("body.md", "Two clients.\n"), self.write("notes.md", "## Fixed\n- the limit\n")
        review = {"commit_id": "abc", "event": "COMMENT", "body": "One blocker."}
        review["comments"] = [{"path": "a.py", "line": 3, "side": "RIGHT", "body": "It can be empty."}]
        review = self.write("review.json", json.dumps(review))
        self.check_questions(
            {
                "gh pr close 12 --comment 'Not needed' --delete-branch": (
                    "Close pull request #12 with `--delete-branch`?", "Not needed",
                ),
                "gh pr close 12 -d": ("Close pull request #12 with `-d`?",),
                "gh pr reopen 12": ("Reopen pull request #12?",),
                f"gh pr comment 12 --body-file {body}": ("Comment on pull request #12?", "Two clients."),
                "gh pr comment -b 'Done'": ("Comment on pull request of this branch?", "Done"),
                "gh pr comment 12 --edit-last -b 'Done'": ("with `--edit-last`?", "Done"),
                "gh pr comment 12 --delete-last --yes": ("Delete your last comment on pull request #12",),
                "gh pr comment 12 -F gone.md": ("The text could not be read: there is no file",),
                "gh pr review 12 --request-changes -b 'A bug'": ("Request changes on pull request #12?", "A bug"),
                "gh pr review 12 -c -b 'A bug'": ("Comment on pull request #12?", "A bug"),
                "gh issue create --title 'Limit' --body 'Two clients.' --label bug": (
                    "Create issue with `--label bug`?", "Title: Limit", "Two clients.",
                ),
                "gh issue new -t Limit -b x": ("Create issue?",),
                "gh issue edit 3 4 --add-label bug": ("Update issue #3, #4 with `--add-label bug`?",),
                "gh issue close 3 -r 'not planned' -R other/repo": (
                    "Close issue #3 with `-r 'not planned'`?", "The repository is other/repo.",
                ),
                "gh issue reopen 3": ("Reopen issue #3?",),
                "gh issue comment 3 -b 'Done'": ("Comment on issue #3?", "Done"),
                "for n in 3 4; do gh issue close $n; done": ("Close issue #3?", "Close issue #4?"),
                f"gh release create v1.2 app.zip -F {notes} -t 'One' --draft": (
                    "Create release v1.2 with `app.zip --draft`?", "Title: One", "- the limit",
                ),
                "gh release edit v1.2 --latest": ("Update release v1.2 with `--latest`?",),
                "gh release edit v1.2 --draft=false": ("Update release v1.2 with `--draft=false`?",),
                "gh release upload v1.2 app.zip": ("Update release v1.2 with `app.zip`?",),
                "gh workflow run release.yml -f bump=minor": ("Run the workflow release.yml with `-f bump=minor`?",),
                "gh run rerun 17 --failed": ("Rerun the run 17 with `--failed`?",),
                "gh -R other/repo workflow run release.yml": ("The repository is other/repo.",),
                "gh api repos/a/b/labels -f name=bug -f color=red": (
                    "Send to GitHub: POST repos/a/b/labels?", "Name: bug", "Color: red",
                ),
                "gh api -X PATCH repos/a/b": ("PATCH repos/a/b?",),
                "gh api -XDELETE repos/a/b/issues/1/labels/x": ("DELETE repos/a/b/issues/1/labels/x?",),
                "gh api -X \"$METHOD\" repos/a/b": ("repos/a/b?",),
                f"gh api repos/a/b/x --input {body}": ("POST repos/a/b/x?", "Two clients."),
                "gh api repos/a/b/pulls -f title=x -f head=y -f base=main": ("POST repos/a/b/pulls?", "Title: x"),
                "gh api graphql -f query='mutation { closeIssue(input: {issueId: \"x\"}) { clientMutationId } }'": (
                    "POST graphql?", "closeIssue",
                ),
                "gh api graphql -F query=@gone.graphql": ("POST graphql?", "could not be read"),
                f"gh api --method POST repos/a/b/pulls/12/reviews --input {review}": (
                    "Comment on pull request #12?", "The repository is a/b.", "One blocker.", "On a line: It can be empty.",
                ),
                "gh api repos/a/b/pulls/12/reviews -f event=APPROVE -f body=Fine": ("Approve pull request #12?", "Fine"),
                "glab mr close 12": ("Close merge request !12?",),
                "glab mr reopen 12": ("Reopen merge request !12?",),
                "glab mr note 12 -m 'Done'": ("Comment on merge request !12?", "Done"),
                "glab mr note create 12 -m 'Done'": ("Comment on merge request !12?", "Done"),
                "glab mr comment 12 -m 'Done'": ("Comment on merge request !12?", "Done"),
                "glab mr note resolve abc123 12": ("Update a comment on a merge request with `resolve abc123 12`",),
                "glab issue create -t Limit -d 'Two clients.'": ("Create issue?", "Title: Limit", "Two clients."),
                "glab issue update 3 -w 2": ("Update issue #3 with `-w 2`?",),
                "glab issue close 3": ("Close issue #3?",),
                "glab issue open 3": ("Reopen issue #3?",),
                "glab issue note 3 -m 'Done'": ("Comment on issue #3?", "Done"),
                "glab release create v1.2 -N 'The limit'": ("Create release v1.2?", "The limit"),
                "glab ci run -b main": ("Run a pipeline with `-b main`?",),
                "glab pipeline run": ("Run a pipeline?",),
                "glab ci retry 17": ("Rerun the job 17?",),
                "glab ci trigger deploy": ("Run the job deploy?",),
                "glab schedule run 4": ("Run the schedule 4?",),
                f"glab api --method POST projects/7/merge_requests/12/notes --field body=@{body}": (
                    "Comment on merge request !12?", "Two clients.",
                ),
                "glab api projects/7/issues/3 -X PUT -f state_event=close": (
                    "Send to GitLab: PUT projects/7/issues/3?", "State_event: close",
                ),
            }
        )

    def test_a_token_is_not_shown(self):
        reason = self.judge("glab ci run-trig -t abc-secret -b main")[1]
        self.assertIn("Run a pipeline with `-b main`?", reason)
        self.assertNotIn("abc-secret", reason)

    def test_many_at_once(self):
        reason = self.judge("for n in 1 2 3 4 5 6 7 8; do gh issue close $n; done")[1]
        self.assertIn("Close issue #5?", reason)
        self.assertNotIn("Close issue #6?", reason)
        self.assertIn("And 3 more changes of this kind.", reason)

    def test_reading_passes(self):
        query = self.write("query.graphql", "query($n: Int!) { repository { mutation: issue(number: $n) { title } } }")
        self.check(
            dict.fromkeys(
                (
                    "gh issue list", "gh issue view 3 --comments", "gh issue status", "gh pr status", "gh release list",
                    "gh release view v1.2", "gh release download v1.2", "gh workflow list", "gh workflow view x.yml",
                    "gh run list", "gh run view 17 --log-failed", "gh run watch 17", "gh issue create --help",
                    "gh issue create --web -t x", "gh pr comment 12 --web", "gh search issues close",
                    "gh api repos/a/b", "gh api --paginate repos/a/b/pulls/12/comments", "gh api user --jq .login",
                    "gh api -X GET search/issues -f q='repo:a/b is:open'", "gh api --method=get repos/a/b -F per_page=5",
                    "gh api -H 'Accept: application/json' repos/a/b", "gh api markdown -f text='# x'",
                    "gh api graphql -f query='query { viewer { login } }'",
                    "gh api graphql -f query='{ viewer { login } }' -F n=3",
                    "gh api graphql -f query='query { search(query: \"mutation { x }\") { issueCount } }'",
                    f"gh api graphql -F query=@{query} -F n=3",
                    "glab mr view 12 --comments", "glab mr note list 12", "glab mr diff 12", "glab issue list",
                    "glab issue view 3", "glab release list", "glab ci status", "glab ci get --merge-request 12",
                    "glab ci lint", "glab ci list", "glab ci trace 17", "glab schedule list", "glab api projects/7/issues",
                    "glab api graphql -f query='query { currentUser { username } }'",
                    "glab api projects/7/ci/lint -f content=x", "echo gh issue close 3", "grep -rn 'gh issue close' .",
                    "git log --grep 'gh pr comment'",
                )
            )
        )

    def test_a_comment_of_a_review_needs_no_second_yes(self):
        """The commands of the skill pr-review, after its dialog with the header `Comment`."""
        text = "Verdict: one blocker.\n\n1. [blocker] a.py:3 - it can be empty. Compare #7.\n2. [nit] b.py:9 - a name."
        file = self.write("comment.md", f"{text}\n")
        review = {"event": "COMMENT", "body": text}
        review["comments"] = [{"path": "a.py", "line": 3, "body": "it can be empty."}]
        lines = self.write("lines.json", json.dumps(review))
        review["comments"][0]["body"] = "Something nobody has read."
        others = self.write("others.json", json.dumps(review))
        review.update(event="APPROVE", comments=[])
        approval = self.write("approval.json", json.dumps(review))
        time.sleep(0.05)
        post, api = f"gh pr comment 12 --body-file {file}", "gh api --method POST repos/example/work/pulls/12/reviews"
        note = f'glab api --method POST projects/7/merge_requests/12/notes --field "body=@{file}"'
        options = ("Post it (Recommended)", "Post it, also on the lines", "Change it", "Leave it", "Talk it through")

        def dialog(question, answer=0):
            return {"header": "Comment", "question": f"{question}\n\n{text}", "options": options, "answer": answer}

        plain, named, other = "Post this comment?", "Post this on #12?", "Post this on #13?"
        rows = [
            (dialog(plain), post, "allow"),
            (dialog(named), post, "allow"),
            (dialog(plain), note, "allow"),
            (dialog("Post this on !12?"), note, "allow"),
            (dialog(named, 1), f"{api} --input {lines}", "allow"),
            (dialog(named), f"gh issue comment 12 --body-file {file}", "allow"),
            # Another place, another text, or something else than a comment
            (dialog(other), post, "ask"),
            (dialog(named), f"gh pr comment 12 -R other/repo --body-file {file}", "ask"),
            (dialog(named), "gh pr comment 12 --body 'Another text'", "ask"),
            (dialog(named), f"{api} --input {lines}", "ask"),
            (dialog(named, 1), f"{api} --input {others}", "ask"),
            (dialog(named, 1), f"{api} --input {approval}", "ask"),
            (dialog(named), f"gh pr review 12 --request-changes --body-file {file}", "ask"),
            (dialog(named), f"gh pr close 12 --comment '{text}'", "ask"),
            (dialog(named, 2), post, "ask"),
            (dialog(named, 3), post, "ask"),
            (dialog(named, 4), post, "ask"),
        ]
        self.check_answers(rows)

    def test_one_yes_is_for_one_place(self):
        self.ask("Comment", "Post this comment?\n\nDone.")
        self.assertEqual(self.judge("gh pr comment 12 -b 'Done.'")[0], "allow")
        self.assertEqual(self.judge("gh pr comment 13 -b 'Done.'")[0], "ask")
        self.assertEqual(self.judge("gh pr comment 12 -b 'Done.'")[0], "ask", "it would be there twice")

    def test_one_yes_is_for_one_time(self):
        rows = (
            ("Workflow", "Run the workflow deploy.yml on main with env=staging?", (
                "gh workflow run deploy.yml --ref main -f env=staging", "gh workflow run deploy.yml -f env=staging",
            )),
            ("Issue", "Create this issue with the label bug?\n\nLimit\n\nTwo clients.", (
                "gh issue create -t Limit -b 'Two clients.' -l bug", "gh issue create -t Limit -b 'Two clients.'",
                "gh issue create -t Limit -R example/work",
            )),
            ("Comment", "Request changes on #12?\n\nA bug", ("gh pr review 12 -r -b 'A bug'", "gh pr review 12 -r -b 'A bug'")),
            ("Workflow", "Run the workflow Deploy (deploy.yml)?", ("gh workflow run deploy.yml", "gh workflow run Deploy")),
            ("Comment", "Comment on #12?\n\nTwo findings.\n\nOff by one.", (
                "gh pr comment 12 -b 'Two findings.\n\nOff by one.'", "gh pr comment 12 -b 'Off by one.'",
            )),
            ("API", "Send POST repos/a/b/labels with name=bug and color=red?", (
                "gh api repos/a/b/labels -f name=bug -f color=red", "gh api repos/a/b/labels -f color=red -f name=bug",
            )),
        )
        for header, question, (first, *others) in rows:
            with self.subTest(question):
                self.ask(header, question)
                self.assertIn(self.judge(first)[0], ("allow", None))
                self.check(dict.fromkeys(others, "ask"))
                self.ask(header, question)
                self.assertEqual(self.judge(first)[0], "allow", "a new yes")
        self.ask("Close", "Close issue #3?")
        for _ in range(2):  # it is closed only once
            self.assertEqual(self.judge("gh issue close 3")[0], "allow")
        self.ask("Issue", "Create two issues?\n\nLimit\n\nCounter")
        self.assertEqual([self.judge(f"gh issue create -t {name}")[0] for name in ("Limit", "Counter")], ["allow"] * 2)

    def test_a_yes_comes_back_when_the_command_failed(self):
        run, failed = "gh workflow run deploy.yml", "Exit code 1\nHTTP 502"

        def again(error, command=run, call="t1", by="t1", **more):
            self.ask("Workflow", "Run the workflow deploy.yml?")
            before = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
            first = self.run_hook({**before, "tool_use_id": call}).get("hookSpecificOutput", {})
            self.assertNotEqual(first.get("permissionDecision"), "ask")
            after = {**before, "hook_event_name": "PostToolUseFailure", "tool_use_id": by, "error": error, **more}
            self.assertEqual(self.run_hook(after), {})
            return self.judge(run)[0]

        self.assertEqual(again(failed), "allow")
        self.assertEqual(self.judge(run)[0], "ask", "the second try used it up")
        self.assertEqual(again("Exit code 1"), "allow")
        self.assertEqual(again(failed, by="t2"), "ask", "another call failed")
        self.assertEqual(again(failed, command=f"{run} && false"), "ask", "the run may have started")
        self.assertEqual(again("Exit code 143\nCommand timed out after 2m 0s"), "ask")
        self.assertEqual(again("Exit code 1\nCommand timed out after 2m 0s"), "ask")
        self.assertEqual(again(failed, is_interrupt=True), "ask")
        for error in (None, 7, "", "Something else"):
            self.assertEqual(again(error), "ask", error)

    def test_a_call_that_another_hook_refuses_uses_nothing_up(self):
        self.ask("Comment", "Comment on #12?\n\nDone.")
        comment = "gh pr comment 12 -b Done."
        refused = f"{comment} && git push --force origin feature"
        self.assertEqual(self.judge(refused, TOOLKIT_HOOKS_OFF="")[0], "deny")
        self.assertEqual(self.judge(comment)[0], "allow")

    def test_two_calls_at_the_same_time(self):
        self.ask("Workflow", "Run the workflow deploy.yml?")
        decisions = [decision for _, decision, _ in self.judge_all(["gh workflow run deploy.yml"] * 6)]
        self.assertEqual(sorted(decisions), ["allow"] + ["ask"] * 5)

    def test_a_place_with_a_number_as_its_name(self):
        """The dialog cannot say which project the id 77 is, so the first one is the only one."""
        self.ask("Comment", "Post this on !12?\n\nDone.")
        note = "glab api --method POST projects/{}/merge_requests/12/notes -f body=Done."
        self.assertEqual(self.judge(note.format(77))[0], "allow")
        decision, reason = self.judge(note.format(78))
        self.assertEqual(decision, "ask")
        self.assertIn("The project has the id 78.", reason)

    def test_only_the_option_tells_about_comments_on_lines(self):
        text = "Two findings, see the lines below. Off by one here."
        review = {"event": "COMMENT", "body": "Two findings, see the lines below."}
        review["comments"] = [{"path": "a.txt", "line": 1, "body": "Off by one here."}]
        command = f"gh api -X POST repos/example/work/pulls/12/reviews --input {self.write('r.json', json.dumps(review))}"
        time.sleep(0.05)
        options = ("Post it (Recommended)", "Post it, also on the lines", "Post it, not on the lines")
        dialog = {"header": "Comment", "question": f"Comment on #12? {text}", "options": options}
        self.check_answers([({**dialog, "answer": n}, command, "allow" if n == 1 else "ask") for n in range(3)])

    def test_a_denial_is_no_yes(self):
        dialogs = (
            ("Issue", "Comment on issue #5 and do not close it?", "gh issue close 5", "ask"),
            ("Issue", "Update issue #5 without closing it?", "gh issue close 5", "ask"),
            ("Issue", "Close issue #5, not #6?", "gh issue close 6", "ask"),
            ("Issue", "Close issue #5, not #6?", "gh issue close 5", "allow"),
            ("Issue", 'Close issue "Does not start on macOS" (#5)?', "gh issue close 5", "allow"),
            ("Issue", "Close issue #5 as not planned?", "gh issue close 5 -r 'not planned'", "allow"),
            ("Comment", "Comment on #12 without requesting changes? A bug", "gh pr review 12 --request-changes -b 'A bug'", "ask"),
            ("Pull request", "Update pull request #12 and do not merge it?", "gh pr merge 12", "ask"),
            ("Pull request", "Merge pull request #12 and keep the branch?", "gh pr merge 12", "allow"),
            ("Issue", "Comment on issue #5 instead of closing it?", "gh issue close 5", "ask"),
            ("Issue", "Reopen issue #5, which was closed by mistake?", "gh issue close 5", "ask"),
            ("Issue", "Comment on issue #5 and do not\nclose it?", "gh issue close 5", "ask"),
            # The denial is about something else
            ("Merge", "Checks: green\nReview: not started\n\nMerge #12 into main?", "gh pr merge 12", "allow"),
            ("Merge", "Nie ma konfliktów - scalić #12 do main?", "gh pr merge 12", "allow"),
            ("Merge", 'Use "squash" to merge #12 into "main"?', "gh pr merge 12", "allow"),
            ("Approve", "No open findings - approve #12?", "gh pr review 12 --approve", "allow"),
            ("Issue", "Błąd nie występuje na main – zamknąć zgłoszenie #5?", "gh issue close 5", "allow"),
        )
        self.check_answers([({"header": header, "question": text}, *rest) for header, text, *rest in dialogs])
        self.ask("Issue", "Close issue #5?")
        self.ask("Issue", "Comment on issue #5 and do not close it?")
        self.assertEqual(self.judge("gh issue close 5")[0], "ask", "the later answer counts")
        text = "We should not request changes here; the changes requested last week are done."
        self.ask("Comment", f"Comment on #12 without requesting changes?\n\n{text}")
        self.assertEqual(self.judge(f"gh pr review 12 --request-changes -b '{text}'")[0], "ask", "a text is no consent")
        later = {"label": "Comment", "description": "The issue stays open, you can close it later"}
        self.ask("Issue", "Comment on issue #7 and do not close it?", options=(later, "No"))
        self.assertEqual(self.judge("gh issue close 7")[0], "ask", "a description tells about later")

    def test_issues_and_merge_requests_of_gitlab(self):
        dialogs = (
            ("Issue", "Close issue #5?", "glab issue close 5", "allow"),
            ("Issue", "Close issue 5?", "glab issue close 5", "allow"),
            ("Close", "Close issue #5?", "glab mr close 5", "ask"),
            ("Close", "Close merge request !5?", "glab mr close 5", "allow"),
            ("Close", "Close merge request #5?", "glab mr close 5", "allow"),
            ("Close", "Close MR 5?", "glab mr close 5", "allow"),
            ("Close", "Close merge request !5?", "glab issue close 5", "ask"),
            ("Close", "Close merge request #5?", "glab issue close 5", "ask"),
            ("Close", "Close MRs #5 and #6?", "glab issue close 6", "ask"),
            ("Close", "Close MRs #5 and #6?", "glab mr close 6", "allow"),
            ("MR", "Close #5?", "glab mr close 5", "allow"),
            ("Comment", "Comment on !12? Done.", "glab api projects/7/issues/12/notes -f body=Done.", "ask"),
            ("Comment", "Comment on #12? Done.", "glab api projects/7/issues/12/notes -f body=Done.", "allow"),
        )
        self.check_answers([({"header": header, "question": text}, *rest) for header, text, *rest in dialogs])
        self.ask("Close", "Close !12?")
        self.ask("Close", "Really close #12?", answer=1)
        self.assertEqual(self.judge("glab mr close 12")[0], "ask", "a later no counts with either sign")

    def test_the_same_several_times_in_one_command(self):
        self.ask("Issue", "Create this issue?\n\nLimit\n\nTwo clients.")
        create = "gh issue create -t Limit -b 'Two clients.'"
        self.assertEqual(self.judge(f"{create}; {create}")[0], "ask")
        self.ask("Issue", "Create this issue?\n\nLimit\n\nTwo clients.")
        self.assertEqual(self.judge(f"{create}; {create} -R example/work")[0], "ask")
        self.ask("Issue", "Create this issue?\n\nLimit\n\nTwo clients.")
        loops = (
            "for i in 1 2 3", "for i in {1..3}", "for i in $(seq 3)", "for f in *.md", "while true", "until false",
            "for ((i=0; i<3; i++))", "repeat 3",
        )
        quoted = shlex.quote(create)
        bodies = (create, f"({create})", f"eval {quoted}", f"bash -c {quoted}")
        self.check({f"{loop}; do {body}; done": "ask" for loop in loops for body in bodies})
        self.ask("Issue", "Create this issue?\n\nLimit\n\nTwo clients.")
        others = (
            f"f() {{ {create}; }}; while true; do f; done", f"repeat 3 {create}", f"seq 3 | xargs -I{{}} bash -c {quoted}",
            f"find . -name '*.md' -exec {create} \\;",
        )
        self.check(dict.fromkeys(others, "ask"))
        self.assertEqual(self.judge(f"seq 3 | xargs -n1 {create}")[0], "ask")
        self.ask("Issue", "Create this issue?\n\nLimit\n\nTwo clients.")
        self.assertEqual(self.judge(f"for i in 1; do {create}; done")[0], None)

    def test_a_loop_that_is_over_does_not_matter(self):
        create = "gh issue create -t Limit -b 'Two clients.'"
        dialog = {"header": "Issue", "question": "Create this issue?\n\nLimit\n\nTwo clients."}
        commands = (
            f"while read -r l; do echo $l; done < a.txt; {create}", f"for i in $(seq 3); do echo $i; done; {create}",
            f"for ((i=0; i<3; i++)); do echo $i; done; {create}", f"ls | xargs echo; {create}", f"repeat 3 ls; {create}",
            f"if true; then {create}; fi", f"{create} | while read -r u; do echo $u; done",
            f"x=$(while true; do echo; done); {create}", f"f() {{ while true; do ls; done; {create}; }}; f",
        )
        self.check_answers([(dialog, command, None) for command in commands])

    def test_a_loop_over_things_that_the_dialog_named(self):
        self.ask("Close", "Close issues #3 and #4?")
        self.check({"for n in 3 4; do gh issue close $n; done": None, "for n in 3 5; do gh issue close $n; done": "ask"})

    def test_a_request_with_thousands_of_fields(self):
        fields = {f"field{number}": f"value {number}" for number in range(4000)}
        file = self.write("many.json", json.dumps(fields))
        self.ask("API", "Send POST repos/a/b/x? " + " ".join(fields.values()))
        start = time.monotonic()
        self.assertEqual(self.judge(f"gh api repos/a/b/x --input {file}")[0], "ask")
        self.assertLess(time.monotonic() - start, 4)

    def test_a_yes_in_a_dialog(self):
        rows = (
            ("Issue", "Create this issue?\n\nLimit\n\nTwo clients.", "gh issue create -t Limit -b 'Two clients.'", "allow"),
            ("Issue", "Create this issue?\n\nLimit", "gh issue create -t Limit -b 'Two clients.'", "ask"),
            ("Issue", "Close issue #3?", "gh issue close 3", "allow"),
            ("Close", "Close issues #3 and #4?", "gh issue close 3 && gh issue close 4", None),
            ("Issue", "Close issue #3?", "gh issue close 4", "ask"),
            ("Issue", "Close issue #3?", "gh issue reopen 3", "ask"),
            ("Issue", "Close issue #3?", "gh issue close 3 -c 'Done'", "ask"),
            ("Issue", "Add the label bug to #3?", "gh issue edit 3 --add-label bug", "allow"),
            ("Pull request", "Close pull request #12?", "gh pr close 12", "allow"),
            ("Pull request", "Merge pull request #12?", "gh pr close 12", "ask"),
            ("Release", "Create the release v1.2?\n\nThe limit", "gh release create v1.2 -n 'The limit'", "allow"),
            ("Release", "Create the draft release v1.2?\n\nThe limit", "gh release create v1.2 -n 'The limit'", "ask"),
            ("Release", "Create the draft release v1.2?\n\nThe limit", "gh release create v1.2 -d -n 'The limit'", "allow"),
            ("Release", "Create the release v1.3?\n\nThe limit", "gh release create v1.2 -n 'The limit'", "ask"),
            ("Workflow", "Run the workflow release.yml?", "gh workflow run release.yml", "allow"),
            ("Workflow", "Run the workflow tests.yml?", "gh workflow run release.yml", "ask"),
            ("API", "Send `PATCH repos/a/b/issues/3` with state closed?", "gh api -X PATCH repos/a/b/issues/3 -f state=closed",
             "allow"),
            ("API", "Send `PATCH repos/a/b/issues/3`?", "gh api -X PATCH repos/a/b/issues/3 -f state=closed", "ask"),
            ("API", "Send `PATCH repos/a/b/issues/3`?", "gh api -X DELETE repos/a/b/issues/3", "ask"),
        )
        rows = [({"header": row[0], "question": row[1]}, *row[2:]) for row in rows]
        run = {"header": "Workflow", "question": "Run the workflow release.yml?", "options": ("Run it", "Talk it through")}
        rows.append((run, "gh workflow run release.yml", "allow"))
        rows.append(({**run, "options": ("Run the tests first", "Run it")}, "gh workflow run release.yml", "ask"))
        self.check_answers(rows)

    def test_a_yes_covers_only_what_the_dialog_named(self):
        """Every option, input and field with its value has to stand there, and nothing that the command leaves out."""
        run, protect = "gh workflow run release.yml", "gh api -X PUT repos/a/b/branches/main/protection"
        dialogs = (
            ("Workflow", "Run the workflow release.yml on main with bump=minor and dry_run=true?", {
                f"{run} --ref main -f bump=minor -f dry_run=true": "allow",
                f"{run} --ref hotfix -f bump=minor -f dry_run=true": "ask",
                f"{run} --ref main -f bump=major -f dry_run=true": "ask",
                f"{run} --ref main -f bump=minor -f dry_run=false": "ask",
                f"{run} --ref main -f bump=minor": "ask",
                f"{run} --ref main -f bump=minor -f dry_run=true -f force=true": "ask",
            }),
            ("API", "Send PUT repos/a/b/branches/main/protection with enforce_admins=true?", {
                f"{protect} -F enforce_admins=true": "allow",
                f"{protect} -F enforce_admins=true -F allow_force_pushes=true": "ask",
                f"{protect} -F allow_force_pushes=true": "ask",
            }),
            ("Pipeline", "Run a pipeline on dev?", {
                "glab ci run -b dev": "allow",
                "glab ci run -b main": "ask",
                "glab ci run -b dev --variables DEPLOY:prod": "ask",
            }),
            ("Pipeline", "Run a pipeline on dev with DEPLOY: prod?", {
                "glab ci run -b dev --variables DEPLOY:prod": "allow",
                "glab ci run -b dev --variables DEPLOY:live": "ask",
            }),
            ("Issue", "Update issue #3: add the label bug?", {
                "gh issue edit 3 --add-label bug": "allow",
                "gh issue edit 3 --remove-label bug": "ask",
                "gh issue edit 3 --add-label wontfix": "ask",
                "gh issue edit 3 --add-label bug,wontfix": "ask",
                "gh issue edit 3 --add-label bug --remove-assignee bob": "ask",
            }),
            ("Issue", "Update issue #3: remove the label bug and add the label ui?", {
                "gh issue edit 3 --remove-label bug --add-label ui": "allow",
                "gh issue edit 3 --remove-label ui --add-label bug": "ask",
            }),
            ("Issue", "Close issue #3 as not planned?", {
                "gh issue close 3 -r 'not planned'": "allow",
                "gh issue close 3 -r completed": "ask",
            }),
            ("Release", "Create release v2 with dist/app.zip? The limit", {
                "gh release create v2 dist/app.zip -n 'The limit'": "allow",
                "gh release create v2 dist/secret.zip -n 'The limit'": "ask",
                "gh release create v2 -n 'The limit' --generate-notes": "ask",
                "gh release create v2 -n 'The limit' --latest": "ask",
            }),
            ("Pull request", "Close pull request #12?", {
                "gh pr close 12": "allow",
                "gh pr close 12 --delete-branch": "ask",
                "gh pr close 12 -d": "ask",
            }),
            ("Pull request", "Close pull request #12 and delete its branch?", {
                "gh pr close 12 --delete-branch": "allow",
                "gh pr close 12 -d": "allow",
            }),
            ("Pull request", "Close pull request #12 without deleting the branch?", {"gh pr close 12 -d": "ask"}),
            ("Pull request", "Close #12? The branch isn't deleted.", {"gh pr close 12 -d": "ask"}),
            ("Pull request", "Close #12? Deleting the branch is left to you.", {"gh pr close 12 -d": "ask"}),
            # What the command leaves out
            ("Workflow", "Run release.yml with bump: minor and dry_run: true?", {
                f"{run} -f bump=minor": "ask",
                f"{run} -f bump=minor -f dry_run=true": "allow",
            }),
            ("Workflow", "Uruchomić release.yml na próbę (dry_run: true)?", {
                run: "ask", f"{run} -f dry_run=true": "allow",
            }),
            ("Workflow", "Run release.yml as a dry run?", {run: "ask", f"{run} -f dry_run=false": "ask"}),
            ("Workflow", "Run release.yml on feature?", {run: "ask", f"{run} --ref feature": "allow"}),
            ("Workflow", "Run release.yml? Note: the tests are green.", {run: "allow"}),
            ("API", "Send PATCH repos/a/b/issues/3 with state: closed and locked: true?", {
                "gh api -X PATCH repos/a/b/issues/3 -f state=closed": "ask",
                "gh api -X PATCH repos/a/b/issues/3 -f state=closed -F locked=true": "allow",
            }),
            # A word that means something else
            ("Workflow", "Run release.yml? main is green, deploy is on hold.", {f"{run} --ref deploy": "ask"}),
            ("Workflow", "Run release.yml with env=staging, prod stays as it is?", {
                f"{run} --ref prod -f env=staging": "ask", f"{run} -f env=staging": "allow",
            }),
            ("Issue", "Update issue #3: add the label bug? bob reported it.", {
                "gh issue edit 3 --add-label bug --add-assignee bob": "ask",
            }),
            ("Issue", "Update issue #3: set milestone v2, label bug?", {
                "gh issue edit 3 --milestone bug --add-label v2": "ask",
                "gh issue edit 3 --milestone v2 --add-label bug": "allow",
            }),
            ("Issue", "Update issue #3: assign it to bob?", {"gh issue edit 3 --add-assignee bob": "allow"}),
            ("Issue", "Update issue #3 with state closed?", {"gh issue edit 3 --body closed": "ask"}),
            ("Issue", "Change the title of issue #3 to Limit?", {"gh issue edit 3 --title Limit": "allow"}),
            ("API", "Send PATCH repos/a/b/issues/3 with state closed?", {
                "gh api -X PATCH repos/a/b/issues/3 -f body=closed -f state=closed": "ask",
            }),
            ("API", "Send PATCH repos/a/b/issues/3 without state=closed?", {
                "gh api -X PATCH repos/a/b/issues/3 -f state=closed": "ask",
            }),
            # Other ways to write the same
            ("Workflow", "Run `release.yml` with `bump` = `minor`?", {f"{run} -f bump=minor": "allow"}),
            ("Workflow", "Run release.yml with **bump**: `minor`?", {f"{run} -f bump=minor": "allow"}),
            ("Workflow", "Run release.yml with bump set to minor?", {f"{run} -f bump=minor": "allow"}),
            ("Workflow", "Run release.yml with --ref=main?", {f"{run} --ref main": "allow"}),
            ("Pipeline", "Run a pipeline on dev with DEPLOY=staging?", {
                "glab ci run -b dev --variables DEPLOY:staging": "allow",
            }),
            ("API", "Send POST repos/a/b/issues/3/labels with labels: bug, ui?", {
                "gh api repos/a/b/issues/3/labels -f 'labels[]=bug' -f 'labels[]=ui'": "allow",
                "gh api repos/a/b/issues/3/labels -f 'labels[]=bug' -f 'labels[]=docs'": "ask",
            }),
            ("Workflow", "Run release.yml of the agent, the current one, with bump=minor?", {f"{run} -f bump=minor": "allow"}),
            ("Workflow", "Rerun run 5?", {"gh run rerun 5": "allow", "gh run rerun 6": "ask"}),
            ("Job", "Ponowić job 55?", {"glab ci retry 55": "allow"}),
            ("Schedule", "Run the schedule 3?", {"glab schedule run 3": "allow"}),
            ("Release", "Publish the draft release v2?", {
                "gh release edit v2 --draft=false": "allow", "gh release edit v2 --draft=false --latest": "ask",
            }),
            ("Release", "Update the draft release v2?", {"gh release edit v2 --draft=false": "ask"}),
            ("Pull request", "Zamknąć pull request #12 i usunąć gałąź?", {"gh pr close 12 -d": "allow"}),
        )
        self.check_answers(
            [
                ({"header": header, "question": question}, command, expected)
                for header, question, commands in dialogs
                for command, expected in commands.items()
            ]
        )

    def test_next_to_a_commit(self):
        """It is no reason to refuse the call, because every part gets its own question."""
        self.ask("Commit", "Commit? fix: a bug")
        decision, reason = self.judge("git commit -m 'fix: a bug' && gh issue close 3")
        self.assertEqual((decision, reason), ("ask", "Close issue #3?"))

    def test_outside_a_repository(self):
        self.assertEqual(self.judge("gh issue close 3 -R a/b", cwd=self.base)[0], "ask")

    def test_what_cannot_be_read(self):
        for command in ("gh issue close 3; echo 'open", "gh api -X POST repos/a/b/x; echo 'open"):
            with self.subTest(command=command):
                self.assertIn("could not be read", " ".join(self.judge(command)))
        self.check(dict.fromkeys(("gh issue view 3; echo 'open", "gh api repos/a/b; echo 'open")))

    def test_a_long_text_that_cannot_be_read(self):
        start = time.monotonic()
        self.judge("gh api x " * 20_000 + "'")
        self.ask("Workflow", "Run the workflow release.yml? " + "on the " * 5000)
        self.judge("gh workflow run release.yml")
        self.assertLess(time.monotonic() - start, 8)

    def test_switched_off(self):
        self.check({"gh issue close 3": None}, TOOLKIT_HOOKS_OFF="all")


class TogetherTest(HookCase):
    only = ("confirm", "attribution")

    def test_two_actions_in_one_call(self):
        for command in (
            "git commit -m x && git push",
            "git push -u origin feature; gh pr create -t x -b y",
            "git commit -m x && glab mr create -t x -d y",
            "bash -c 'git commit -m x && git push'",
        ):
            with self.subTest(command=command):
                decision, reason = self.judge(command)
                self.assertEqual(decision, "deny")
                self.assertIn("Run them as separate commands", reason)

    def test_one_command_that_does_two_of_them(self):
        self.ask("Push", "Push 2 commits to `origin/feature`?")
        self.ask("MR", f"Create the merge request `{SUBJECT}`?")
        for command, option in {
            "git push -o merge_request.create -o merge_request.target=main -u origin feature": "merge_request.create",
            "git push --push-option=merge_request.create origin feature": "merge_request.create",
            f"glab mr create --push --title '{SUBJECT}' --yes": "--push",
            f"glab mr create --fill --title '{SUBJECT}'": "--fill",
        }.items():
            with self.subTest(command=command):
                decision, reason = self.judge(command)
                self.assertEqual(decision, "deny")
                self.assertIn(f"{option}` does two of them at once", reason)
        self.check({"git push -o ci.skip origin feature": "allow", f"glab mr create --title '{SUBJECT}' --yes": "allow"})

    def test_one_question_for_a_force_push(self):
        """The hook "git" leaves it to this one, and still refuses what nobody may do."""
        off = {"TOOLKIT_HOOKS_OFF": ",".join(name for name in HOOKS if name not in ("git", "confirm"))}
        self.ask("Push", "Force-push feature to origin with --force-with-lease?")
        for command, expected in {
            "git push --force-with-lease origin feature": "allow",
            "git push --force origin feature": "deny",
            "git push --force-with-lease origin feature:main": "deny",
        }.items():
            with self.subTest(command=command):
                self.assertEqual(self.judge(command, **off)[0], expected)

    def test_credits_come_before_the_question(self):
        self.assertEqual(self.judge(f"git commit -m x -m '{TRAILER}'")[0], "deny")
        self.assertEqual(self.judge(f"git commit -m x -m '{TRAILER}'", TOOLKIT_HOOKS_OFF="confirm")[0], "deny")
        self.assertEqual(self.judge(f"git commit -m x -m '{TRAILER}'", TOOLKIT_HOOKS_OFF="attribution")[0], "ask")

    def test_a_text_without_its_credit_needs_no_second_yes(self):
        """Claude Code adds such a line by default, so the refusal comes often."""
        path = self.write("message.txt", f"{MESSAGE}\n\n{TRAILER}\n")
        body = self.write("body.md", f"Why.\n\n{FOOTER}\n")
        commit, create = f"git commit -F {path}", f"gh pr create -t '{SUBJECT}' -F {body}"
        time.sleep(0.05)
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        self.ask("Pull request", f"Create the pull request `{SUBJECT}` into main?")
        for command, file, text in ((commit, path, MESSAGE), (create, body, "Why.")):
            with self.subTest(command=command):
                file.write_text(f"{text}\n", encoding="utf-8")
                self.assertEqual(self.judge(command)[0], "ask", "nobody has refused it yet, so the file is a new text")
        self.write("message.txt", f"{MESSAGE}\n\n{TRAILER}\n")
        self.write("body.md", f"Why.\n\n{FOOTER}\n")
        self.ask("Commit", f"Commit with this message? {SUBJECT}")
        self.ask("Pull request", f"Create the pull request `{SUBJECT}` into main?")
        for command, file, text in ((commit, path, MESSAGE), (create, body, "Why.")):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command)[0], "deny")
                file.write_text(f"{text} And more.\n", encoding="utf-8")
                self.assertEqual(self.judge(command)[0], "ask")
                file.write_text(f"{text}\n", encoding="utf-8")
                self.assertEqual(self.judge(command)[0], "allow")

    def test_a_refused_text_that_nobody_approved(self):
        path = self.write("message.txt", f"{MESSAGE}\n\n{TRAILER}\n")
        self.ask("Commit", f"Commit with this message? {SUBJECT}", answer=1)
        self.assertEqual(self.judge(f"git commit -F {path}")[0], "deny")
        path.write_text(MESSAGE, encoding="utf-8")
        self.assertEqual(self.judge(f"git commit -F {path}")[0], "ask")

    def test_a_command_of_the_monitor_tool(self):
        self.ask("Commit", "Commit? fix: a bug")
        for command, expected in (
            ("git push", "ask"), (f"git commit -m x -m '{TRAILER}'", "deny"), ("tail -f app.log", None),
            ("git commit -m 'fix: a bug'", None),  # nothing to ask, and no permission for a tool that runs on
        ):
            with self.subTest(command=command):
                self.assertEqual(self.judge(command, tool="Monitor")[0], expected)

    def test_runs_that_never_commit(self):
        commands = ("git commit -m x", "git push", "gh pr create -t x -b y", "gh issue close 3", "gh pr comment 3 -b x")
        for command in commands:
            with self.subTest(command=command):
                decision, reason = self.judge(command, agent="toolkit:developer")
                self.assertEqual(decision, "deny")
                self.assertIn("Report that the work is ready.", reason)
                self.assertTrue(reason.endswith("and let them decide."), reason)
                self.assertEqual(self.judge(command, agent="general-purpose")[0], "ask")
        self.assertEqual(self.judge("git commit --dry-run -m x", agent="toolkit:developer")[0], None)
        fixture = f"cd {self.base} && git init t && git -C t commit -m x"
        self.assertEqual(self.judge(fixture, agent="toolkit:developer")[0], None)

    def test_a_running_loop(self):
        state = self.base / "data/loops" / f"{self.session}.json"
        state.parent.mkdir(parents=True, exist_ok=True)
        self.ask("Commit", "Commit? fix: a bug")
        off = ",".join(name for name in HOOKS if name not in (*self.only, "loop"))
        for content, expected in (({"paused": False}, "deny"), ({"paused": True}, "allow")):
            state.write_text(json.dumps(content), encoding="utf-8")
            self.assertEqual(self.judge("git commit -m 'fix: a bug'", TOOLKIT_HOOKS_OFF=off)[0], expected)

    def test_events_of_another_shape(self):
        for name, event in {
            "directory": {"cwd": 7, "tool_input": {"command": f"git -C {self.repo} commit -m x"}},
            "session": {"session_id": 5, "tool_input": {"command": "git commit -m x"}},
            "agent": {"agent_type": 3, "tool_input": {"command": "git commit -m x"}},
            "half of an emoji": {"tool_input": {"command": "git push origin \ud83e"}},
        }.items():
            with self.subTest(name):
                event = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.repo), **event}
                done = subprocess.run(
                    [sys.executable, "-B", str(HOOK)], input=json.dumps(event), cwd=self.repo, env=self.env,
                    capture_output=True, text=True, timeout=30,
                )
                self.assertEqual((done.returncode, done.stderr), (0, ""))
                self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_an_error_leads_to_a_question(self):
        path = str(self.write("without-git/readme", "").parent)
        self.assertEqual(self.judge("git status", PATH=path), (None, ""))
        for command in ("git commit -m x", "git push", "gh pr -R o/r merge 12"):
            with self.subTest(command=command):
                decision, reason = self.judge(command, PATH=path)
                self.assertEqual(decision, "ask")
                self.assertIn("could not be checked, because of an error: FileNotFoundError", reason)
        self.assertEqual(self.judge(f"git commit --amend -m x && git push -o title='{FOOTER}'", PATH=path)[0], "deny")
        self.assertEqual(self.judge("git commit -m x", agent="toolkit:developer", PATH=path)[0], "deny")

    def test_a_slow_git(self):
        """Claude Code waits ten seconds for all hooks together, and then runs the command without an answer."""
        paths = [self.slow_git("hangs", "exec sleep 30"), self.slow_git("slow", 'sleep 1.2; exec "$GIT" "$@"')]
        commands = ("git commit -m x", "git push -u origin feature")
        calls = [(command, path) for command in commands for path in paths]

        def judge(call):
            start = time.monotonic()
            return self.judge(call[0], PATH=call[1]), time.monotonic() - start

        with ThreadPoolExecutor(4) as pool:
            for (command, path), ((decision, reason), seconds) in zip(calls, pool.map(judge, calls)):
                with self.subTest(command=command, path=path.partition(os.pathsep)[0]):
                    self.assertEqual(decision, "ask")
                    self.assertLess(seconds, 9.5)
                    if path == paths[0]:
                        self.assertIn("git did not answer in time", reason)

    def test_without_a_place_to_keep_answers(self):
        env = {name: value for name, value in self.env.items() if name != "CLAUDE_PLUGIN_DATA"}
        self.env, before = env, self.env
        self.addCleanup(setattr, self, "env", before)
        self.ask("Commit", "Commit? fix: a bug")
        self.assertEqual(self.judge("git commit -m 'fix: a bug'")[0], "ask")


class ReviewLineTest(HookCase):
    only = ("confirm", "review")

    def test_the_question_says_whether_the_work_was_reviewed(self):
        self.assertIn("Independent review: none for this state", self.judge("git commit -m x")[1])
        report = {"hook_event_name": "SubagentStop", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        self.run_hook({**report, "last_assistant_message": "Fine.\n\nVERDICT: approve"})
        self.assertIn("Independent review: approved for this state", self.judge("git commit -m x")[1])
        self.run_hook({**report, "last_assistant_message": "A bug.\n\nVERDICT: revise"})
        self.assertIn("Independent review: asked for changes in this state", self.judge("git commit -m x")[1])
        self.assertNotIn("Independent review", self.judge("git commit -m x", TOOLKIT_HOOKS_OFF="review")[1])

    # The tests below use a repository of their own, because a verdict also counts in the other sessions.

    def report(self, verdict, repo, session=None):
        event = {"hook_event_name": "SubagentStop", "agent_type": "toolkit:reviewer", "agent_id": "a1"}
        event.update(cwd=str(repo), session_id=session or self.session)
        self.run_hook({**event, "last_assistant_message": f"VERDICT: {verdict}"})

    def dialog(self, *questions, header="Commit", description="", source=None, **more):
        """Return what the hook says before the user sees these questions."""
        options = [{"label": "Commit it", "description": description}, {"label": "Stop", "description": ""}]
        asked = [{"question": text, "header": header, "options": options, "multiSelect": False} for text in questions]
        given = {"questions": asked, **({"metadata": {"source": source}} if source else {})}
        return self.judge(None, tool="AskUserQuestion", given=given, **more)

    def test_a_dialog_says_it_truly(self):
        repo = self.new_clone("dialog")
        for verdict, word, line in (("", "none", NONE), ("approve", "approved", APPROVED), ("revise", "changes", REVISE)):
            if verdict:
                self.report(verdict, repo)
            others = [other for other in (APPROVED, REVISE, NONE) if other != line]
            wrapped, right = line.replace(" ", "\n  "), f"toolkit: commit {word}"
            wrong = next(f"toolkit: commit {other}" for other in ("approved", "none") if other != word)
            polish = {"header": "Zapisać?"}
            rows = [
                (True, [f"Commit? {SUBJECT}\n{line}\nSecrets: none"], {}),
                (True, [f"Commit? {SUBJECT}\n- {wrapped}."], {}),
                (True, [f"Zapisać zmiany? {SUBJECT}"], {**polish, "source": right}),
                (True, [f"Zapisać zmiany? {SUBJECT}\n{line}"], {"source": right}),
                (False, [f"Zapisać zmiany? {SUBJECT}"], {**polish, "source": wrong}),
                (False, [f"Zapisać zmiany? {SUBJECT}"], {**polish, "source": "toolkit: commit"}),
                (False, [f"Zapisać zmiany? {SUBJECT}\n{line}"], {**polish, "source": wrong}),
                (False, [f"Zapisać zmiany? {SUBJECT}\n{others[0]}"], {**polish, "source": right}),
                (False, [f"Commit? {SUBJECT}"], {}),
                (False, [f"Commit? {SUBJECT}\nIndependent review: approved"], {}),
                (False, [f"Commit? {SUBJECT}"], {"description": line}),
                (False, [f"Commit? {SUBJECT}"], {"header": "1. Commit"}),
                (False, [f"Commit? {SUBJECT}\n{line}", "Commit the docs too?"], {}),
                (True, [f"Push? {SUBJECT}"], {"header": "Push"}),
                (False, [f"{line}\n{others[0]}\n{others[1]}"], {}),
                (False, [f"Commit?\n{others[0]}"], {}),
                (False, [f"Commit?\n{others[1]}"], {}),
            ]
            for passes, questions, more in rows:
                with self.subTest(verdict, questions=questions, **more):
                    decision, reason = self.dialog(*questions, **more, cwd=repo)
                    self.assertEqual(decision, None if passes else "deny", reason)
                    for text in () if passes else (f"`{right}", f'the line "{line}", on a line of its own', "ask again"):
                        self.assertIn(text, reason)

    def test_a_header_that_only_begins_with_commit(self):
        repo = self.new_clone("style")
        for header in ("Commit style", "Commits", "Commit hook"):
            with self.subTest(header):
                self.assertEqual(self.dialog("Which one?", header=header, cwd=repo), (None, ""))

    def test_the_correction_fits_a_call_with_several_questions(self):
        repo = self.new_clone("several")
        options = [{"label": "Yes", "description": ""}, {"label": "No", "description": ""}]
        call = {"questions": [
            {"question": "Zapisać?", "header": "Commit", "options": options},
            {"question": "Wysłać?", "header": "Push", "options": options},
            {"question": "Jaki styl?", "header": "Commit style", "options": options},
        ]}
        reason = self.judge(None, tool="AskUserQuestion", given=call, cwd=repo)[1]
        self.assertIn("`toolkit: commit none, push, other`", reason)
        call["metadata"] = {"source": "toolkit: commit none, push, other"}
        self.assertEqual(self.judge(None, tool="AskUserQuestion", given=call, cwd=repo), (None, ""))

    def test_a_message_that_quotes_a_line_of_the_hook(self):
        repo = self.new_clone("quotes")
        message = f'Commit? docs: explain "{APPROVED}" in the README'
        self.assertEqual(self.dialog(message, source="toolkit: commit none", cwd=repo), (None, ""))
        self.assertEqual(self.dialog(f"{message}\n{APPROVED}", source="toolkit: commit none", cwd=repo)[0], "deny")

    def test_a_commit_in_another_worktree(self):
        repo, side = self.new_clone("main-tree"), self.base / "side-tree"
        self.git("worktree", "add", "--quiet", str(side), "-b", "side", cwd=repo)
        (side / "app.txt").write_text("one\n", encoding="utf-8")
        self.report("approve", side)
        for word, expected in (("approved", None), ("none", None), ("changes", "deny")):
            with self.subTest(word):
                found = self.dialog("Commit in side?", source=f"toolkit: commit {word}", cwd=repo)
                self.assertEqual(found[0], expected)

    def test_something_else_first_in_another_language(self):
        repo, commit = self.new_clone("first"), "git commit -m 'fix: a bug'"
        for label, expected in (
            ("Commit erstellen (Empfohlen)", "allow"), ("Zuerst den Test reparieren", "ask"),
            ("Primero arreglar la prueba", "ask"), ("D'abord corriger le test", "ask"), ("Omówmy to", "ask"),
            ("Спочатку виправити тест", "ask"), ("Nicht jetzt", "ask"), ("Noch nicht committen", "ask"),
        ):
            with self.subTest(label):
                self.ask("Commit", f"Commit? fix: a bug\n{NONE}", options=(label, "x"), cwd=repo)
                self.assertEqual(self.judge(commit, cwd=repo)[0], expected)

    def test_a_yes_in_another_language(self):
        repo, commit = self.new_clone("polish"), "git commit -m 'fix: a bug'"
        self.write("polish/app.txt", "one\n")
        self.git("add", "app.txt", cwd=repo)
        options = [{"label": "Zapisz (Zalecane)", "description": ""}, {"label": "Zostaw", "description": ""}]
        question = "Zapisać zmiany?\n\nfix: a bug\n\nNikt niezależny nie ocenił tego stanu."
        for source, expected in (("toolkit: commit none", "allow"), ("toolkit: commit approved", "ask"), ("", "ask")):
            with self.subTest(source):
                call = {"questions": [{"question": question, "header": "Zapisać?", "options": options}]}
                call["metadata"] = {"source": source}
                self.run_hook({
                    "hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion", "tool_input": call, "cwd": str(repo),
                    "tool_response": {"answers": {question: "Zapisz (Zalecane)"}},
                })
                self.assertEqual(self.judge(commit, cwd=repo)[0], expected)

    def test_when_nobody_can_tell_what_is_true(self):
        repo, hangs = self.new_clone("silent"), 'case "$*" in *status*) exec sleep 30;; esac; exec "$GIT" "$@"'
        self.report("revise", repo)
        self.assertEqual(self.dialog("Commit?", cwd=repo)[0], "deny")
        for name, more in {
            "review off": {"cwd": repo, "TOOLKIT_HOOKS_OFF": "review"},
            "confirm off": {"cwd": repo, "TOOLKIT_HOOKS_OFF": "confirm"},
            "outside of a repository": {"cwd": self.base},
            "git fails": {"cwd": repo, "PATH": self.slow_git("fails", "exit 1")},
            "git hangs": {"cwd": repo, "PATH": self.slow_git("hangs", hangs)},
        }.items():
            with self.subTest(name):
                self.assertEqual(self.dialog("Commit?", **more), (None, ""))

    def test_next_to_the_check_for_credits(self):
        repo = self.new_clone("credits")
        credited, broken = f"Commit?\n\nfix: a bug\n\n{TRAILER}", self.slow_git("broken", "exit 1")
        for name, question, more, texts in (
            ("both", credited, {"TOOLKIT_HOOKS_OFF": ""}, ("credits an AI", NONE)),
            ("only the credit", f"{credited}\n{NONE}", {"TOOLKIT_HOOKS_OFF": ""}, ("credits an AI",)),
            ("only the review", "Commit?", {"TOOLKIT_HOOKS_OFF": ""}, (NONE,)),
            ("attribution off", credited, {"TOOLKIT_HOOKS_OFF": "attribution"}, (NONE,)),
            ("confirm off", credited, {"TOOLKIT_HOOKS_OFF": "confirm"}, ("credits an AI",)),
            ("review off", credited, {"TOOLKIT_HOOKS_OFF": "review"}, ("credits an AI",)),
            ("no git", credited, {"TOOLKIT_HOOKS_OFF": "", "PATH": broken}, ("credits an AI",)),
        ):
            with self.subTest(name):
                decision, reason = self.dialog(question, cwd=repo, **more)
                self.assertEqual(decision, "deny")
                for text in ("credits an AI", NONE):
                    self.assertEqual(text in reason, text in texts, reason)

    def test_a_verdict_that_changes_after_the_yes(self):
        repo, commit = self.new_clone("changing"), "git commit -m 'fix: a bug'"
        self.write("changing/app.txt", "one\n")
        self.git("add", "app.txt", cwd=repo)
        for verdict, said, expected, line in (
            ("", NONE, "allow", ""),
            ("", APPROVED, "ask", NONE),
            ("", "", "allow", ""),  # an older version asked, or it was outside of the repository
            ("revise", NONE, "ask", REVISE),
            ("revise", "", "ask", REVISE),
            ("revise", REVISE, "allow", ""),
            ("approve", REVISE, "ask", APPROVED),
            ("approve", NONE, "ask", APPROVED),
            ("approve", f"{APPROVED}\n{NONE}", "ask", APPROVED),
            ("approve", "", "allow", ""),
            ("approve", APPROVED, "allow", ""),
        ):
            with self.subTest(verdict, said=said):
                self.ask("Commit", f"Commit? fix: a bug\n{said}", cwd=repo)
                if verdict:
                    self.report(verdict, repo)
                decision, reason = self.judge(commit, cwd=repo)
                self.assertEqual(decision, expected, reason)
                self.assertIn(line, reason)
        self.ask("Commit", f"Commit? fix: a bug\n{NONE}", cwd=repo)
        self.assertEqual(self.judge(commit, cwd=repo, TOOLKIT_HOOKS_OFF="review")[0], "allow")

    def test_a_verdict_of_an_earlier_session(self):
        repo, commit = self.new_clone("earlier"), "git commit -m 'fix: a bug'"
        self.write("earlier/app.txt", "one\n")
        self.git("add", "app.txt", cwd=repo)
        self.report("approve", repo, session="before-the-clear")
        self.assertIn(APPROVED, self.dialog(f"Commit? fix: a bug\n{NONE}", cwd=repo)[1])
        self.assertEqual(self.dialog(f"Commit? fix: a bug\n{APPROVED}", cwd=repo)[0], None)
        self.ask("Commit", f"Commit? fix: a bug\n{APPROVED}", cwd=repo)
        self.assertEqual(self.judge(commit, cwd=repo)[0], "allow")
        self.write("earlier/other.txt", "not in this commit, but nobody has judged this state\n")
        decision, reason = self.judge(commit, cwd=repo)
        self.assertEqual(decision, "ask")
        self.assertIn(NONE, reason)
        self.assertNotIn("Changed since your yes", reason)
        decision, reason = self.dialog(f"Commit? fix: a bug\n{APPROVED}", cwd=repo)
        self.assertEqual(decision, "deny")
        self.assertIn("`toolkit: commit none`", reason)


if __name__ == "__main__":
    unittest.main()
