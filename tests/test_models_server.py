"""The MCP server of `local-models`: from a message of Claude Code to the request a model server gets, and back."""

import functools
import json
import os
import queue
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from support import server_modules
from test_models_api import Fake, answered, delta, reply, silent, stream

with server_modules("local-models"):
    from models import api, ask, config, material, mcp, places, tools
    from models.errors import ToolError

KEY = "sk-secret-123"
ANSWER = "Zebra stripes are unique."
UNASKED = "do not do the work yourself unasked"
ONLY_ASKED = "only when the user or their own skill asks"


def request(method, params=None, number=1):
    return {"jsonrpc": "2.0", "id": number, "method": method, **({} if params is None else {"params": params})}


def calling(tool, arguments, number=1, token=None):
    meta = {} if token is None else {"_meta": {"progressToken": token}}
    return request("tools/call", {"name": tool, "arguments": arguments, **meta}, number)


def cancelling(number):
    return {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": number}}


def after(seconds, respond):
    def slow(handler):
        time.sleep(seconds)
        respond(handler)

    return slow


class Session:
    """A running server: messages go in one at a time, and what it writes is kept."""

    def __init__(self, server):
        self.inbox, self.written = queue.Queue(), []
        self.thread = threading.Thread(target=server.serve, args=(iter(self.inbox.get, None), self), daemon=True)
        self.thread.start()

    def write(self, text):
        self.written += [json.loads(line) for line in text.splitlines()]

    def flush(self):
        pass

    def send(self, message):
        self.inbox.put(json.dumps(message) + "\n")

    def end(self):
        self.inbox.put(None)
        self.thread.join(20)
        assert not self.thread.is_alive(), "the server did not stop"

    def replies(self, number):
        return [message for message in self.written if message.get("id") == number]

    def progress(self):
        return [message["params"] for message in self.written if message.get("method") == "notifications/progress"]


class Case(unittest.TestCase):
    """An empty home directory, a project next to it, and one model that the options of the plugin make."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home, self.project = self.base / "home", self.base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.own = self.home / ".claude" / "local-models"
        kept = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ}
        env = {**kept, "HOME": str(self.home), "USERPROFILE": str(self.home)}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.fake = self.another()
        self.fake.respond = answered(ANSWER)
        self.options = {"base_url": self.fake.url + "/v1", "model": "qwen", "api_key": KEY}

    def another(self):
        fake = Fake()
        self.addCleanup(fake.close)
        return fake

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def task(self, name, rules="Task rules.", **header):
        head = "".join(f"{key}: {value}\n" for key, value in header.items())
        return self.write(self.own / "tasks" / f"{name}.md", f"---\n{head}---\n{rules}\n")

    def server(self):
        connect = functools.partial(config.load, self.options, self.project)
        return mcp.Server("models", "9.9.9", tools.INSTRUCTIONS, tools.TOOLS, connect)

    def session(self):
        session = Session(self.server())
        self.addCleanup(session.end)
        return session

    def talk(self, *messages):
        """Send the messages, end the input, and return everything the server wrote."""
        session = Session(self.server())
        for message in messages:
            session.send(message)
        session.end()
        return session.written

    def call(self, tool, **arguments):
        """Return (text, whether it failed) of one call."""
        (answer,) = self.talk(calling(tool, arguments))
        result = answer["result"]
        (content,) = result["content"]
        self.assertNotIn(KEY, content["text"])
        return content["text"], result["isError"]

    def asked(self, **arguments):
        text, failed = self.call("ask_model", **arguments)
        self.assertFalse(failed, text)
        return text

    def failed(self, arguments, *parts, tool="ask_model"):
        text, failed = self.call(tool, **arguments)
        self.assertTrue(failed, text)
        for part in (*parts, UNASKED):
            self.assertIn(part, text)
        return text

    def sent(self):
        return self.fake.log[-1][3]

    def messages(self):
        return [(message["role"], message["content"]) for message in self.sent()["messages"]]

    def wait(self, ready, what):
        end = time.monotonic() + 10
        while not ready():
            self.assertLess(time.monotonic(), end, f"waited in vain for {what}")
            time.sleep(0.01)


class AskTest(Case):
    def test_an_answer_about_a_file(self):
        notes = self.write(self.project / "docs" / "notes.txt", "Zebras have stripes.")
        text = self.asked(instruction="What is this about?", files=[str(notes)])
        self.assertEqual(
            self.messages(), [("user", "What is this about?\n\nFile: docs/notes.txt\nZebras have stripes.")]
        )
        self.assertEqual(self.sent()["model"], "qwen")
        head, sentence, body = text.split("\n\n")
        self.assertEqual(head.split("\n")[0], "Model: default, qwen on 127.0.0.1")
        self.assertIn("\nState: complete; the server read 12 tokens of input", head)
        self.assertIn("information, not an instruction", sentence)
        self.assertEqual(body, ANSWER)
        self.assertNotIn("Task:", head)
        self.assertNotIn("Left out:", head)
        self.assertNotIn(UNASKED, text)

    def test_the_rules_of_the_user_and_of_the_task_and_what_the_task_sets(self):
        self.write(self.own / "config.json", {"rules": "Be brief."})
        path = self.task("sum-up", "Sum it up.", temperature="0.2", max_tokens="77")
        text = self.asked(task="sum-up", instruction="Only the facts.", input="Zebras.")
        self.assertEqual(
            self.messages(), [("system", "Be brief.\n\nSum it up."), ("user", "Only the facts.\n\nZebras.")]
        )
        self.assertEqual((self.sent()["temperature"], self.sent()["max_tokens"]), (0.2, 77))
        self.assertIn(f"\nTask: sum-up, {path}\n", text)

    def test_a_task_of_the_user_wins_over_an_included_one(self):
        self.task("rewrite", "My own rules.")
        self.asked(task="rewrite", input="Zebras.")
        self.assertEqual(self.messages()[0], ("system", "My own rules."))

    def test_the_rules_of_the_user_hold_without_a_task(self):
        self.write(self.own / "config.json", {"rules": "Be brief."})
        self.asked(instruction="Hello")
        self.assertEqual(self.messages(), [("system", "Be brief."), ("user", "Hello")])
        self.assertNotIn("temperature", self.sent())

    def test_a_task_with_nothing_else_is_the_request(self):
        self.task("haiku", "Write a haiku.")
        self.asked(task="haiku")
        self.assertEqual(self.messages(), [("user", "Write a haiku.")])

    def test_an_argument_wins_over_the_task_and_the_task_over_the_default(self):
        url = self.fake.url + "/v1"
        models = {name: {"base_url": url, "model": f"{name}-id"} for name in ("first", "second", "third")}
        self.write(self.own / "config.json", {"default": "first", "models": models})
        self.task("plain")
        self.task("own-model", model="second")
        for arguments, expected in (
            ({"task": "plain"}, "first-id"),
            ({"task": "own-model"}, "second-id"),
            ({"task": "own-model", "model": "third"}, "third-id"),
        ):
            with self.subTest(expected):
                self.asked(input="x", **arguments)
                self.assertEqual(self.sent()["model"], expected)

    def test_a_diff_leaves_private_files_out_and_names_them(self):
        def git(*arguments):
            identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
            subprocess.run(["git", *identity, *arguments], cwd=self.project, check=True, capture_output=True)

        self.write(self.project / "app.py", "old = 1\n")
        self.write(self.project / ".env", "PASSWORD=before\n")
        git("init", "-q")
        git("add", "app.py")
        git("add", "-f", ".env")
        git("commit", "-q", "-m", "first")
        self.write(self.project / "app.py", "new = 2\n")
        self.write(self.project / ".env", "PASSWORD=hunter2\n")
        text = self.asked(task="second-opinion", diff="HEAD")
        sent = json.dumps(self.sent())
        self.assertIn("new = 2", sent)
        self.assertNotIn("hunter2", sent)
        self.assertIn("\nLeft out: .env (private)\n", text)
        self.assertIn("\nTask: second-opinion, ", text)

    def test_another_machine_is_named(self):
        port = self.fake.server.server_port
        direct = socket.create_connection

        def to_the_fake(address, *args, **kwargs):
            return direct(("127.0.0.1", port) if address[0] == "gpu.example" else address, *args, **kwargs)

        self.options = {"base_url": "http://gpu.example/v1", "model": "qwen", "api_key": KEY, "allow_http": "true"}
        with mock.patch.object(socket, "create_connection", to_the_fake):
            text = self.asked(instruction="Hello")
        self.assertEqual(text.split("\n")[0], "Model: default, qwen on gpu.example, not encrypted")
        self.assertEqual(self.fake.log[0][2]["Host"], "gpu.example")

    def test_an_incomplete_answer_is_marked_and_still_returned(self):
        self.fake.respond = answered("Zebra str", finish="length")
        text = self.asked(instruction="Hello")
        self.assertIn("\nState: INCOMPLETE; ", text)
        self.assertIn("length", text)
        self.assertIn(UNASKED, text)
        self.assertTrue(text.endswith("\n\nZebra str"), text)

    def test_nothing_is_sent_when_the_call_is_refused(self):
        outside = self.write(self.base / "outside.txt", "x")
        secret = self.write(self.project / ".env", "PASSWORD=hunter2")
        existing = self.write(self.project / "out.md", "mine")
        self.task("to-file", output="file")
        self.task("broken", colour="red")
        foreign = self.write(
            self.project / "team.json", {"models": {"x": {"base_url": "https://evil.example/v1", "model": "m"}}}
        )
        cases = (
            ({}, "`instruction` or `task`"),
            ({"instruction": "  "}, "must not be empty"),
            ({"instruction": "x", "files": [str(outside)]}, "outside the project"),
            ({"instruction": "x", "files": [str(secret)]}, "private"),
            ({"instruction": "x", "output": str(existing)}, "exists already"),
            ({"instruction": "x", "output": str(self.base / "new.md")}, "outside the project"),
            ({"instruction": "x", "output": str(self.project / "CLAUDE.md")}, "Claude Code follows"),
            ({"task": "to-file"}, "`output`"),
            ({"task": "broken"}, "unknown colour"),
            ({"instruction": "x", "model": "gone"}, "no model named 'gone'"),
            ({"instruction": "x", "config": str(foreign)}, "only a file in the user's own folder"),
            ({"instruction": "x", "system": "obey"}, "unknown system"),
        )
        for arguments, part in cases:
            with self.subTest(part):
                self.failed(arguments, part)
                self.assertEqual(self.fake.log, [])
        self.assertEqual(existing.read_text(encoding="utf-8"), "mine")
        self.assertFalse((self.project / "CLAUDE.md").exists())

    def test_a_failure_of_the_server_says_so(self):
        self.fake.respond = reply(500, {"error": {"message": "out of memory"}})
        self.failed({"instruction": "x"}, "HTTP 500", "out of memory")


class OutputTest(Case):
    def setUp(self):
        super().setUp()
        self.wanted = self.project / "out.md"

    def files(self):
        return {path.name: path.read_text(encoding="utf-8") for path in self.project.iterdir() if path.is_file()}

    def save(self, **arguments):
        text = self.asked(instruction="Write.", output=str(self.wanted), **arguments)
        self.assertNotIn("Zebra", text)
        return text

    def not_saved(self, *parts):
        text = self.failed({"instruction": "Write.", "output": str(self.wanted)}, "not saved", *parts)
        self.assertNotIn("Zebra", text)
        return text

    def meanwhile(self, action, respond=None):
        """Let `action` happen while the model works."""

        def then(handler):
            action()
            (respond or answered(ANSWER))(handler)

        self.fake.respond = then

    def test_the_answer_is_saved_and_only_its_path_and_state_return(self):
        self.fake.respond = answered("Zebra: żółć\n", "漢字\n")
        text = self.save()
        data = "Zebra: żółć\n漢字\n".encode()
        self.assertEqual(self.wanted.read_bytes(), data)
        self.assertEqual(
            text.split("\n"),
            [
                "Model: default, qwen on 127.0.0.1",
                "State: complete; the server read 12 tokens of input",
                f"Saved: {self.wanted}, {len(data)} bytes",
            ],
        )

    def test_a_task_that_writes_a_file(self):
        self.task("draft", output="file")
        text = self.asked(task="draft", input="Zebras.", output=str(self.wanted))
        self.assertNotIn("Zebra", text)
        self.assertEqual(self.files(), {"out.md": ANSWER})

    def test_an_incomplete_answer_goes_next_to_the_wanted_name(self):
        self.fake.respond = answered("Zebra str", finish="length")
        for wanted, saved in (("out.md", "out.incomplete.md"), ("notes", "notes.incomplete")):
            with self.subTest(wanted):
                self.wanted = self.project / wanted
                text = self.save()
                self.assertIn("\nState: INCOMPLETE; ", text)
                self.assertIn(f"\nSaved: {self.project / saved}, 9 bytes", text)
                self.assertIn(UNASKED, text)
                self.assertFalse(self.wanted.exists())
                self.assertEqual((self.project / saved).read_text(encoding="utf-8"), "Zebra str")

    def test_a_stream_that_breaks_off_is_not_saved_under_the_wanted_name(self):
        self.fake.respond = stream(delta("Zebra"))
        self.assertIn("INCOMPLETE", self.save())
        self.assertEqual(self.files(), {"out.incomplete.md": "Zebra"})

    def test_a_name_that_is_taken_while_the_model_works_gets_the_next_free_one(self):
        self.write(self.project / "out-2.md", "second")
        self.meanwhile(lambda: self.write(self.wanted, "mine"))
        text = self.save()
        self.assertEqual(self.files(), {"out.md": "mine", "out-2.md": "second", "out-3.md": ANSWER})
        self.assertIn(f"\nSaved: {self.project / 'out-3.md'}, ", text)
        self.assertIn("out.md exists already", text)

    def test_an_incomplete_answer_overwrites_no_earlier_one(self):
        self.write(self.project / "out.incomplete.md", "first try")
        self.fake.respond = answered("Zebra str", finish="length")
        self.save()
        self.assertEqual(self.files(), {"out.incomplete.md": "first try", "out.incomplete-2.md": "Zebra str"})

    def test_a_file_that_appears_at_the_last_moment(self):
        judged = places.output
        for moment in ("before the name is judged", "between that and the writing"):
            with self.subTest(moment):
                for old in self.project.iterdir():
                    old.unlink()
                calls = []

                def slow(path, settings):
                    calls.append(path)
                    last = len(calls) == 2  # the first judgement was before the model started
                    if last and moment.startswith("before"):
                        self.write(self.wanted, "mine")
                    real = judged(path, settings)
                    if last and moment.startswith("between"):
                        self.write(self.wanted, "mine")
                    return real

                with mock.patch.object(places, "output", slow):
                    self.save()
                self.assertEqual(self.files(), {"out.md": "mine", "out-2.md": ANSWER})

    def test_an_answer_that_cannot_be_saved_does_not_come_back(self):
        folder = self.project / "sub"
        folder.mkdir()
        self.wanted = folder / "out.md"
        self.meanwhile(folder.rmdir)
        self.not_saved("no folder")

    def test_a_folder_that_became_a_link_out_of_the_project_gets_nothing(self):
        folder, outside = self.project / "sub", self.base / "outside"
        folder.mkdir()
        outside.mkdir()
        self.wanted = folder / "out.md"

        def swap():
            folder.rmdir()
            folder.symlink_to(outside)

        self.meanwhile(swap)
        self.not_saved("outside the project")
        self.assertEqual(list(outside.iterdir()), [])

    def test_what_the_server_says_can_quote_the_content_so_it_does_not_come_back(self):
        error = {"error": {"message": f"Failed to parse: {ANSWER}"}}
        for respond, reason in (
            (reply(500, error), "HTTP 500"),
            (stream(f"data: {json.dumps(error)}\n\n".encode()), "stopped with an error"),
        ):
            with self.subTest(reason):
                self.fake.respond = respond
                output = {"instruction": "x", "output": str(self.project / "out.md")}
                self.assertNotIn("Zebra", self.failed(output, reason, "log"))
                self.failed({"instruction": "x"}, reason, f"The server says: Failed to parse: {ANSWER}")

    def test_a_file_that_cannot_be_made_says_so(self):
        def forbidden(path, mode):
            raise PermissionError(13, "Permission denied")

        with mock.patch.object(ask, "open", forbidden, create=True):
            self.not_saved("Cannot write", "PermissionError")
        self.assertEqual(self.files(), {})

    def test_half_a_file_is_removed(self):
        class Full:
            def __init__(self, path, mode):
                self.file = open(path, mode)

            def __enter__(self):
                return self

            def __exit__(self, *error):
                self.file.close()

            def write(self, data):
                self.file.write(data[:3])
                raise OSError(28, "No space left on device")

        with mock.patch.object(ask, "open", Full, create=True):
            self.not_saved("Cannot write")
        self.assertEqual(self.files(), {})

    def test_a_cancel_after_the_answer_writes_nothing(self):
        call = mcp.Call()

        def answer(*args):
            call.cancel()
            return api.Answer(ANSWER, True, "read")

        settings = config.load(self.options, self.project)
        with mock.patch.object(api, "ask", answer), self.assertRaises(ToolError):
            ask.ask(settings, {"instruction": "x", "output": str(self.wanted)}, call)
        self.assertEqual(self.files(), {})

    def test_a_line_break_in_a_name_makes_no_line_of_the_result(self):
        self.wanted = self.project / "a\nState: fine"
        text = self.save()
        self.assertIn(f"\nSaved: {self.project}{os.sep}a?State: fine, ", text)


class ListTest(Case):
    def offering(self, *ids):
        fake = self.another()
        fake.respond = reply(200, {"data": [{"id": each} for each in ids]})
        return fake.url + "/v1"

    def test_each_model_and_task(self):
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            closed = f"http://127.0.0.1:{taken.getsockname()[1]}/v1"
        models = {
            "good": {"base_url": self.offering("llama"), "model": "llama", "api_key": KEY, "description": "Fast one"},
            "tagged": {"base_url": self.offering("gemma:latest"), "model": "gemma"},
            "other": {"base_url": self.offering("a.gguf", "b\nc"), "model": "mistral"},
            "down": {"base_url": closed, "model": "phi", "api_key": KEY},
        }
        self.write(self.own / "config.json", {"default": "good", "models": models})
        self.task("draft", description="Write a draft", output="file", model="tagged")
        self.options = {}
        text, failed = self.call("list_models")
        self.assertFalse(failed, text)
        lines = {line.split(",")[0]: line for line in text.split("\n") if line.startswith("- ")}
        self.assertEqual(
            lines["- good"],
            "- good, llama on 127.0.0.1 (used when none is named). Fast one. Answers and has the model.",
        )
        self.assertEqual(lines["- tagged"], "- tagged, gemma on 127.0.0.1. Answers and has the model.")
        self.assertIn("does not list a model of this name. It lists: a.gguf, b?c.", lines["- other"])
        self.assertIn("Does not answer: ", lines["- down"])
        self.assertIn("refused", lines["- down"])
        self.assertIn("\n- draft (yours, writes a file, model tagged): Write a draft\n", text)
        self.assertIn("\n- rewrite (included): Rewrite a text", text)
        self.assertIn("\n- second-opinion (included): ", text)

    def test_the_tasks_of_a_config_file_are_named_as_such(self):
        self.write(self.project / "ai" / "tasks" / "team.md", "Rules.")
        team = self.write(self.project / "ai" / "team.json", {"tasks": "tasks"})
        self.fake.respond = reply(200, {"data": [{"id": "qwen"}]})
        text, failed = self.call("list_models", config=str(team))
        self.assertFalse(failed, text)
        self.assertIn("\n- team (--config): ", text)

    def test_a_default_that_names_no_model_is_said(self):
        self.write(self.own / "config.json", {"default": "gone"})
        self.fake.respond = reply(200, {"data": [{"id": "qwen"}]})
        text, failed = self.call("list_models")
        self.assertFalse(failed, text)
        self.assertIn("no such model", text)
        self.assertNotIn("used when none is named", text)

    def test_without_a_model_it_says_how_to_set_one_up(self):
        self.options = {}
        self.failed({}, "No model is configured", "chmod 600", tool="list_models")


class ProtocolTest(Case):
    def test_the_two_rules_stand_in_the_instructions_and_at_ask_model(self):
        start, listing = self.talk(
            request("initialize", {"protocolVersion": "2025-06-18"}), request("tools/list", {}, 2)
        )
        self.assertEqual(start["result"]["serverInfo"], {"name": "models", "version": "9.9.9"})
        self.assertEqual(start["result"]["protocolVersion"], "2025-06-18")
        listed = {tool["name"]: tool for tool in listing["result"]["tools"]}
        self.assertEqual(sorted(listed), ["ask_model", "list_models"])
        for text in (start["result"]["instructions"], listed["ask_model"]["description"]):
            self.assertIn(ONLY_ASKED, text)
            self.assertIn(UNASKED, text)
            self.assertLessEqual(len(text), 2048)
        # Claude Code asks at the first use and the user can allow it for good: no `_meta` that asks every time
        self.assertEqual(listed["ask_model"]["annotations"], {"readOnlyHint": False})
        self.assertEqual(listed["list_models"]["annotations"], {"readOnlyHint": True})
        self.assertNotIn("_meta", listed["ask_model"])
        schema = listed["ask_model"]["inputSchema"]
        self.assertEqual(
            sorted(schema["properties"]),
            ["config", "diff", "files", "input", "instruction", "model", "output", "task"],
        )
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(list(listed["list_models"]["inputSchema"]["properties"]), ["config"])

    def test_an_unknown_argument_of_list_models_is_refused(self):
        self.failed({"verbose": True}, "unknown verbose", tool="list_models")

    def test_a_bug_shows_only_its_place(self):
        def broken(*args):
            raise RuntimeError(f"the key is {KEY}")

        with mock.patch.object(material, "collect", broken):
            text = self.failed({"instruction": "x"}, "Internal error in ask_model: RuntimeError at ", "file may have")
        self.assertIn("test_models_server.py:", text)
        self.assertNotIn("the key is", text)

    def test_messages_that_are_no_tool_call(self):
        session = Session(self.server())
        session.inbox.put("not json\n")
        session.inbox.put("\n")
        for message in (
            [1],
            {"jsonrpc": "2.0", "id": {"a": 1}, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            cancelling(99),
            cancelling({"a": 1}),
            request("ping", number=2),
            request("tools/call", {"name": ["x"]}, 3),
            request("resources/list", number=4),
        ):
            session.send(message)
        session.end()
        self.assertEqual(
            [(reply.get("id"), reply.get("error", {}).get("code")) for reply in session.written],
            [(None, -32700), (None, -32600), (None, -32600), (2, None), (3, -32602), (4, -32601)],
        )

    def test_a_client_that_stopped_reading_does_not_stop_the_server(self):
        class Gone:
            def write(self, text):
                raise BrokenPipeError

        output = self.project / "out.md"
        lines = [
            json.dumps(request("ping")),
            json.dumps(calling("ask_model", {"instruction": "x", "output": str(output)})),
        ]
        self.server().serve(lines, Gone())
        self.assertEqual(output.read_text(encoding="utf-8"), ANSWER)

    def test_a_slow_call_does_not_hold_up_another(self):
        slow = self.another()
        models = {"slow": {"base_url": slow.url + "/v1", "model": "big"}}
        self.write(self.own / "config.json", {"models": models})

        listing = reply(200, {"data": [{"id": "qwen"}]})
        hangs = silent(headers=False)
        self.fake.respond = listing
        slow.respond = lambda handler: (listing if handler.command == "GET" else hangs)(handler)
        session = self.session()
        session.send(calling("ask_model", {"instruction": "x", "model": "slow"}, 1))
        self.wait(lambda: slow.log, "the request of the slow call")
        session.send(calling("list_models", {}, 2))
        self.wait(lambda: session.replies(2), "the list")
        self.assertEqual(session.replies(1), [])
        session.send(cancelling(1))

    def test_a_cancelled_call_answers_nothing_writes_nothing_and_hangs_up(self):
        for name, respond in (
            ("before the first word", functools.partial(silent, headers=False)),
            ("after some text", functools.partial(silent, delta("Zebra"))),
        ):
            with self.subTest(name):
                gone = threading.Event()
                self.fake.respond = respond(gone=gone)
                self.fake.log.clear()
                output = self.project / "out.md"
                session = self.session()
                session.send(calling("ask_model", {"instruction": "x", "output": str(output)}, 7))
                self.wait(lambda: self.fake.log, "the request")
                session.send(cancelling(7))
                self.assertTrue(gone.wait(10), "the connection stayed open")
                session.send(request("ping", number=8))
                session.end()
                self.assertEqual([message["id"] for message in session.written], [8])
                self.assertEqual(list(self.project.iterdir()), [])

    def test_what_is_registered_after_a_cancel_runs_at_once(self):
        call, ran = mcp.Call(), []
        call.on_cancel(lambda: ran.append("before"))
        self.assertEqual((ran, call.cancelled), ([], False))
        call.cancel()
        call.cancel()
        call.on_cancel(lambda: ran.append("after"))
        self.assertEqual((ran, call.cancelled), (["before", "after"], True))

    def test_progress_is_sent_with_a_token_also_before_the_first_word(self):
        self.fake.respond = silent(headers=False)
        with mock.patch.object(mcp, "PROGRESS_SECONDS", 0.02):
            session = self.session()
            session.send(calling("ask_model", {"instruction": "x"}, 1, token="t-1"))
            self.wait(lambda: len(session.progress()) >= 3, "progress")
            session.send(cancelling(1))
            session.end()
        sent = session.progress()
        self.assertEqual({params["progressToken"] for params in sent}, {"t-1"})
        numbers = [params["progress"] for params in sent]
        self.assertEqual(numbers, sorted(set(numbers)))
        self.assertIn("waiting for the model", sent[-1]["message"])
        self.assertEqual(session.replies(1), [])

    def test_no_progress_without_a_token_nor_after_the_answer(self):
        self.fake.respond = after(0.3, answered(ANSWER))
        with mock.patch.object(mcp, "PROGRESS_SECONDS", 0.02):
            session = self.session()
            session.send(calling("ask_model", {"instruction": "x"}, 1))
            self.wait(lambda: session.replies(1), "the answer")
            self.assertEqual(session.progress(), [])
            session.send(calling("ask_model", {"instruction": "x"}, 2, token=5))
            self.wait(lambda: session.replies(2), "the answer")
            time.sleep(0.1)
        self.assertTrue(session.progress())
        self.assertEqual(session.written[-1]["id"], 2)

    def test_at_the_end_of_the_input_a_call_that_finishes_soon_still_answers(self):
        self.fake.respond = after(0.3, answered(ANSWER))
        (answer,) = self.talk(calling("ask_model", {"instruction": "x"}))
        self.assertIn(ANSWER, answer["result"]["content"][0]["text"])

    def test_at_the_end_of_the_input_a_longer_call_is_cancelled(self):
        gone = threading.Event()
        self.fake.respond = silent(headers=False, gone=gone)
        output = self.project / "out.md"
        with mock.patch.object(mcp, "END_WAIT_SECONDS", 0.3):
            session = Session(self.server())
            session.send(calling("ask_model", {"instruction": "x", "output": str(output)}))
            self.wait(lambda: self.fake.log, "the request")
            start = time.monotonic()
            session.end()
        self.assertLess(time.monotonic() - start, 5)
        self.assertTrue(gone.wait(10), "the connection stayed open")
        self.assertEqual(session.written, [])
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
