"""Tests of the warning about a very long conversation, with transcripts that hold only what the hook reads."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOK = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts/hook.py"
sys.path.insert(0, str(HOOK.parent))
import context_watch  # noqa: E402

OTHERS = "loop,review,history"  # the other hooks that answer these events


def request(size, **keys):
    """A row of the transcript with an answer of Claude. The size is spread over the three counts that matter."""
    usage = {"input_tokens": 3, "cache_read_input_tokens": size - 1003, "cache_creation_input_tokens": 1000}
    return {"type": "assistant", "isSidechain": False, "message": {"usage": {**usage, "output_tokens": 77_000}}, **keys}


def compacted(size):
    return {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"postTokens": size}}


class WatchCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.data = self.base / "data"
        self.transcript = self.base / "talk.jsonl"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("TOOLKIT_", "CLAUDE"))}
        self.env.update(CLAUDE_PLUGIN_DATA=str(self.data), CLAUDE_CONFIG_DIR=str(self.base), TOOLKIT_HOOKS_OFF=OTHERS)

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content), encoding="utf-8")

    def talk(self, *rows):
        lines = [row if isinstance(row, str) else json.dumps(row, separators=(",", ":")) for row in rows]
        self.transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def answer(self, name="Stop", window=1_000_000, session="s1", env=(), model="claude-opus-5-6", **keys):
        event = {"hook_event_name": name, "session_id": session, "transcript_path": str(self.transcript), **keys}
        if name == "Stop":  # the event of a new prompt has neither
            event.update(model=model, context_window={"context_window_size": window})
        command = [sys.executable, "-B", str(HOOK)]
        env = {**self.env, **dict(env)}
        done = subprocess.run(command, input=json.dumps(event).encode(), env=env, capture_output=True, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        return json.loads(done.stdout) if done.stdout else {}

    def assert_warns(self, thousands, **options):
        self.assertIn(f" {thousands}k tokens", self.answer(**options).get("systemMessage", "nothing"))

    def assert_silent(self, **options):
        self.assertEqual(self.answer(**options), {})


class LimitTest(WatchCase):
    """What counts as very long. Every case has a size below the limit, which is silent, and one above it."""

    def check(self, below, above, **options):
        shutil.rmtree(self.data, ignore_errors=True)
        self.talk(request(below * 1000))
        self.assert_silent(**options)
        self.talk(request(above * 1000))
        self.assert_warns(above, **options)

    def test_window_of_the_model(self):
        self.check(239, 241)  # Claude Code compacts these models near 400k, long before the window is full
        self.check(119, 121, window=200_000)
        self.check(599, 601, window=None)

    def test_size_that_the_user_chose_for_compaction(self):
        settings = self.base / "settings.json"
        self.write(settings, {"autoCompactWindow": 500_000})
        self.check(299, 301)
        for size, below, above in ((1_000_000, 599, 601), ("auto", 239, 241)):
            of_the_model = {"claude-opus-5-6": {"autoCompactWindow": size}, "another": {"autoCompactWindow": 200_000}}
            self.write(settings, {"autoCompactWindow": 500_000, "modelSettings": of_the_model})
            self.check(below, above)
        self.write(settings, {"modelSettings": {"claude-opus-5-6": {"autoCompactWindow": 500_000}}})
        self.check(299, 301, model="claude-opus-5-6[1m]")
        self.check(179, 181, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "300k"})
        settings.write_text("{", encoding="utf-8")
        self.check(239, 241)

    def test_own_limit(self):
        self.check(99, 101, env={"TOOLKIT_CONTEXT_LIMIT": "100000"})
        self.check(699, 701, env={"TOOLKIT_CONTEXT_LIMIT": "700k"})
        self.check(239, 241, env={"TOOLKIT_CONTEXT_LIMIT": "a lot"})


class SizeTest(WatchCase):
    """Which row of the transcript gives the size."""

    def test_rows(self):
        big = request(300_000)
        text = {"type": "user", "message": {"content": 'the word "usage" and "compact_boundary"'}}
        blob = {"type": "attachment", "attachment": {"text": "x" * 3_000_000}}
        loud = {
            "last request": [request(1_000), big],
            "text after it": [big, text],
            "an agent after it": [big, request(2_000, isSidechain=True)],
            "a message of Claude Code itself after it": [big, request(0, message={"usage": {"input_tokens": 0}})],
            "half a row after it": [big, '{"type":"assistant","message":{"usage":{"input'],
            "a row that is no object after it": [big, '["usage"]'],
            "very long rows after it": [request(1_000), big, blob, blob],
            "compacted before it": [compacted(5_000), big],
        }
        silent = {
            "a smaller request after it": [big, request(1_000)],
            "compacted after it": [big, compacted(30_000)],
            "compacted without a size after it": [big, {**compacted(0), "compactMetadata": None}],
            "only an agent": [request(300_000, isSidechain=True)],
            "nothing": [text],
        }
        for name, rows in loud.items():
            with self.subTest(name):
                self.talk(*rows)
                self.assert_warns(300, session=name.replace(" ", "-"))
        for name, rows in silent.items():
            with self.subTest(name):
                self.talk(*rows)
                self.assert_silent(session=name.replace(" ", "-"))

    def test_only_the_end_is_read(self):
        """Counted in this process, because the time that reading takes says little on a busy machine."""
        read = []

        class Counted(io.FileIO):
            def read(self, size=-1):
                part = super().read(size)
                read.append(len(part))
                return part

        self.talk(request(300_000))
        row = self.transcript.read_bytes()
        for rows, size, most in ((row, 300_000, 1_000_000), (b"", None, 16_000_000)):
            with open(self.transcript, "wb") as file:
                file.seek(100_000_000)  # a hole, which takes no space
                file.write(b"\n" + rows)
            read.clear()
            with self.subTest(size), mock.patch.object(context_watch, "open", Counted, create=True):
                self.assertEqual(context_watch.size_of(str(self.transcript)), size)
                self.assertLess(sum(read), most)

    def test_no_transcript(self):
        self.assert_silent()


class OnceTest(WatchCase):
    def test_again_after_50000_tokens(self):
        steps = ((241, True), (242, False), (289, False), (291, True), (339, False), (450, True), (451, False))
        for size, warns in steps:
            with self.subTest(size):
                self.talk(request(size * 1000))
                self.assertEqual(bool(self.answer()), warns)

    def test_not_again_when_the_size_swings(self):
        for size, warns in ((241, True), (239, False), (241, False), (291, True), (289, False), (291, False)):
            with self.subTest(size):
                self.talk(request(size * 1000))
                self.assertEqual(bool(self.answer()), warns)

    def test_not_again_when_the_model_changes(self):
        self.talk(request(250_000))
        self.assert_warns(250)
        for window in (200_000, 1_000_000, 200_000):
            self.assert_silent(window=window)
        self.talk(request(300_000))
        self.assert_warns(300)

    def test_damaged_state(self):
        self.talk(request(300_000))
        states = ({"warned": None}, {"warned": "x"}, {"window": "abc", "warned": 0}, {"window": [1]}, [], None)
        for number, state in enumerate(states):
            with self.subTest(state):
                self.write(self.data / f"context/s{number}.json", state)
                self.assert_silent(name="UserPromptSubmit", session=f"s{number}")  # takes the window from the state
                self.assert_warns(300, session=f"s{number}")
                self.assert_silent(session=f"s{number}")

    def test_again_after_a_compaction(self):
        self.talk(request(300_000))
        self.assert_warns(300)
        self.talk(request(300_000), compacted(30_000))
        self.assert_silent()
        self.talk(request(250_000))
        self.assert_warns(250)

    def test_each_session(self):
        self.talk(request(300_000))
        self.assert_warns(300, session="one")
        self.assert_warns(300, session="two")
        self.assert_silent(session="one")

    def test_old_files_are_removed(self):
        old, new = self.data / "context/old.json", self.data / "context/new.json"
        for file in (old, new):
            self.write(file, {"warned": 1})
        os.utime(old, (0, 0))
        self.talk(request(1_000))
        self.assert_silent()
        self.assertEqual(sorted(file.name for file in old.parent.iterdir()), ["new.json", "s1.json"])


class WordsTest(WatchCase):
    def test_end_of_a_turn(self):
        """Context for Claude would start another turn here, and every turn of such a conversation is expensive."""
        self.talk(request(300_000))
        answer = self.answer()
        self.assertEqual(list(answer), ["systemMessage"])
        self.assertIn("/toolkit:recap and /clear", answer["systemMessage"])

    def test_new_prompt(self):
        self.talk(request(1_000))
        self.assert_silent()
        self.talk(request(300_000))
        answer = self.answer("UserPromptSubmit")  # knows the window from the turn before
        self.assertIn("300k tokens", answer["systemMessage"])
        self.assertIn("then do what they asked for", answer["hookSpecificOutput"]["additionalContext"])
        self.assert_silent(name="UserPromptSubmit")
        self.assert_silent()

    def test_new_prompt_in_an_unknown_window(self):
        self.talk(request(300_000))
        self.assert_silent(name="UserPromptSubmit")
        self.assert_warns(300)


class SilentTest(WatchCase):
    def setUp(self):
        super().setUp()
        self.talk(request(300_000))

    def test_agents(self):
        self.assert_silent(agent_id="a1", agent_type="toolkit:reviewer")
        self.assert_warns(300)

    def test_loop(self):
        loop = self.data / "loops/s1.json"
        # A new prompt, because at the end of a turn the loop itself would answer too
        on = {"name": "UserPromptSubmit", "env": {"TOOLKIT_HOOKS_OFF": "review", "TOOLKIT_CONTEXT_LIMIT": "200000"}}
        self.write(loop, {"plan": "p.md", "paused": False})
        self.assert_silent(**on)
        self.assert_warns(300, session="another", **on)
        self.write(loop, {"plan": "p.md", "paused": True})
        self.assert_warns(300, **on)

    def test_a_loop_that_is_switched_off(self):
        self.write(self.data / "loops/s1.json", {"plan": "p.md", "paused": False})
        self.assert_warns(300)

    def test_off(self):
        self.assert_silent(env={"TOOLKIT_HOOKS_OFF": f"{OTHERS},context"})
        self.assert_silent(env={"CLAUDE_PLUGIN_DATA": ""})
        self.assert_silent(session="../s1")
        self.assertFalse((self.data / "context").exists())


if __name__ == "__main__":
    unittest.main()
