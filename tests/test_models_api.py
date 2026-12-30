"""Asking a model: what the server of `local-models` sends, what it reads, and when an answer is not whole."""

import json
import os
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from support import server_modules

with server_modules("local-models"):
    from models import api, config
    from models.errors import ToolError

KEY = "sk-secret-123"
MESSAGES = [{"role": "system", "content": "Rules."}, {"role": "user", "content": "Say hello."}]


class Fake:
    """A server that records each request and lets `respond(handler)` write what it wants, piece by piece."""

    def __init__(self, tls=None):
        self.log = []
        self.respond = reply(404, {"error": {"message": "nothing is registered"}})
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.log.append((self.command, self.path, dict(self.headers), json.loads(body) if body else None))
                try:
                    fake.respond(self)
                except OSError:
                    pass  # the client hung up, which some tests want

            do_GET = do_POST = handle_any

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *args: None
        if tls:
            self.server.socket = tls.wrap_socket(self.server.socket, server_side=True)
        self.url = f"{'https' if tls else 'http'}://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def reply(status, content, kind="application/json", **headers):
    """A whole response at once."""
    if isinstance(content, str):
        content = content.encode()
    data = content if isinstance(content, bytes) else json.dumps(content).encode()

    def respond(handler):
        handler.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(data)), **headers}.items():
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(data)

    return respond


def event(chunk):
    return b"data: " + json.dumps(chunk, ensure_ascii=False).encode("utf-8", "surrogatepass") + b"\n\n"


def escaped(chunk):
    """An event in ASCII, so that half of a surrogate pair can stand in it."""
    return b"data: " + json.dumps(chunk).encode() + b"\n\n"


def delta(content=None, finish=None, **more):
    fields = {**({} if content is None else {"content": content}), **more}
    return {"choices": [{"index": 0, "delta": fields, "finish_reason": finish}]}


def usage(tokens):
    return {"choices": [], "usage": {"prompt_tokens": tokens, "completion_tokens": 5}}


DONE = b"data: [DONE]\n\n"


def start(handler):
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.end_headers()


def stream(*pieces):
    """A stream that ends with the connection. A dict is one event, bytes are written as they are."""

    def respond(handler):
        start(handler)
        for piece in pieces:
            handler.wfile.write(piece if isinstance(piece, bytes) else event(piece))
            handler.wfile.flush()

    return respond


def answered(*texts, finish="stop", tokens=12):
    """A whole stream as the servers send it."""
    return stream(*(delta(text) for text in texts), delta(finish=finish), usage(tokens), DONE)


def chunked(*pieces, end=True):
    """The same with `Transfer-Encoding: chunked`. Without `end` the connection closes in the middle."""

    def respond(handler):
        handler.protocol_version = "HTTP/1.1"
        handler.close_connection = True
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.send_header("Transfer-Encoding", "chunked")
        handler.end_headers()
        for piece in pieces:
            data = piece if isinstance(piece, bytes) else event(piece)
            handler.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            handler.wfile.flush()
        if end:
            handler.wfile.write(b"0\r\n\r\n")

    return respond


def silent(*pieces, gone=None, headers=True):
    """Send these pieces and then nothing. `gone` is set when the client closes the connection."""

    def respond(handler):
        if headers:
            stream(*pieces)(handler)
        handler.connection.settimeout(20)
        try:
            closed = handler.connection.recv(1) == b""
        except ConnectionError:
            closed = True
        except OSError:
            closed = False
        if closed and gone:
            gone.set()

    return respond


class Call:
    """What `mcp.py` gives to a call: it keeps the last progress and runs what was registered when it is cancelled."""

    def __init__(self, cancelled=False):
        self.texts, self.functions, self.cancelled = [], [], cancelled

    def progress(self, text):
        self.texts.append(text)

    def on_cancel(self, function):
        self.functions.append(function)
        if self.cancelled:
            function()

    def cancel(self):
        self.cancelled = True
        for function in self.functions:
            function()


class Case(unittest.TestCase):
    def setUp(self):
        self.fake = self.another()

    def another(self, **kwargs):
        fake = Fake(**kwargs)
        self.addCleanup(fake.close)
        return fake

    def model(self, url=None, **more):
        more.setdefault("api_key", KEY)
        more.setdefault("timeout", 10)
        return config.Model("local", url or self.fake.url + "/v1", "llama", **more)

    def ask(self, respond=None, messages=MESSAGES, options=None, call=None, **model):
        if respond:
            self.fake.respond = respond
        return api.ask(self.model(**model), messages, options or {}, call or Call())

    def said(self, text):
        return [{"role": "user", "content": text}]

    def sent(self):
        return self.fake.log[-1][3]

    def refused(self, action, *parts):
        with self.assertRaises(ToolError) as caught:
            action()
        message = str(caught.exception)
        for part in parts:
            self.assertIn(part, message)
        self.assertNotIn(KEY, message)
        return message

    def assertComplete(self, answer, text=None):
        self.assertTrue(answer.complete, answer.reason)
        if text is not None:
            self.assertEqual(answer.text, text)

    def assertIncomplete(self, answer, text, *parts):
        self.assertFalse(answer.complete, answer.reason)
        self.assertEqual(answer.text, text)
        for part in parts:
            self.assertIn(part, answer.reason)
        self.assertNotIn(KEY, answer.reason)


class AnswerTest(Case):
    def test_a_stream_in_pieces_is_one_answer(self):
        answer = self.ask(answered("Hel", "lo", "\n  there", tokens=12))
        self.assertComplete(answer, "Hello\n  there")
        self.assertIn("12 tokens", answer.reason)
        method, path, headers, body = self.fake.log[0]
        self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
        self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(
            body, {"model": "llama", "messages": MESSAGES, "stream": True, "stream_options": {"include_usage": True}}
        )

    def test_no_key_no_authorization(self):
        self.ask(answered("Hi"), api_key="")
        self.assertNotIn("Authorization", self.fake.log[0][2])

    def test_pieces_cut_inside_a_character(self):
        data = event(delta("żółć 漢字 🎉")) + event(delta(finish="stop")) + DONE
        self.assertComplete(self.ask(stream(*(data[i : i + 1] for i in range(len(data))))), "żółć 漢字 🎉")

    def test_a_character_of_two_halves_in_two_events_is_one(self):
        answer = self.ask(stream(escaped(delta("a \ud83c")), escaped(delta("\udf89 b")), delta(finish="stop"), DONE))
        self.assertComplete(answer, "a 🎉 b")
        answer.text.encode("utf-8")  # it can be saved

    def test_half_a_character_alone_can_still_be_saved(self):
        answer = self.ask(stream(escaped(delta("a \ud83c b")), delta(finish="stop"), DONE))
        answer.text.encode("utf-8")

    def test_a_chunked_stream_with_comments_and_windows_lines(self):
        pieces = (b": keep-alive\n\n", b"data:\n\n", b"event: message\r\n", event(delta("Hi")).replace(b"\n", b"\r\n"))
        self.assertComplete(self.ask(chunked(*pieces, delta(finish="stop"), usage(7), DONE)), "Hi")

    def test_one_json_object_in_place_of_a_stream(self):
        whole = {
            "choices": [{"message": {"content": "Hello", "reasoning_content": "hm"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 9},
        }
        for content in (whole, json.dumps(whole, indent=2)):
            answer = self.ask(reply(200, content))
            self.assertComplete(answer, "Hello")
            self.assertIn("9 tokens", answer.reason)

    def test_one_json_object_that_was_cut(self):
        whole = {"choices": [{"message": {"content": "Hel"}, "finish_reason": "length"}]}
        self.assertIncomplete(self.ask(reply(200, whole)), "Hel", "length")

    def test_progress_tells_the_state_before_the_first_word(self):
        call = Call()
        opening = delta(role="assistant")  # the first event of llama.cpp: nothing is thought yet
        self.ask(stream(opening, delta(reasoning="hm"), delta("Hello"), delta(finish="stop"), DONE), call=call)
        self.assertIn("waiting", call.texts[0])
        self.assertIn("thinking", call.texts[1])
        self.assertEqual(sum("thinking" in text for text in call.texts), 1)
        self.assertIn("5 characters", call.texts[-1])


class OptionsTest(Case):
    PARAMS = {"temperature": 0.1, "max_tokens": 5, "reasoning_effort": "high"}

    def test_task_over_model_over_params(self):
        self.ask(answered("Hi"), options={"temperature": 0.7, "max_tokens": 50}, max_tokens=100, params=self.PARAMS)
        body = self.sent()
        self.assertEqual((body["temperature"], body["max_tokens"], body["reasoning_effort"]), (0.7, 50, "high"))

    def test_what_a_task_leaves_open_stays_the_models(self):
        self.ask(answered("Hi"), options={"temperature": None, "max_tokens": None}, max_tokens=100, params=self.PARAMS)
        self.assertEqual((self.sent()["temperature"], self.sent()["max_tokens"]), (0.1, 100))
        self.ask(answered("Hi"), params=self.PARAMS)
        self.assertEqual(self.sent()["max_tokens"], 5)

    def test_a_temperature_of_zero_is_sent(self):
        self.ask(answered("Hi"), options={"temperature": 0.0})
        self.assertEqual(self.sent()["temperature"], 0.0)


class ThinkingTest(Case):
    def test_thinking_fields_are_dropped(self):
        respond = stream(
            delta(reasoning="let me see"), delta(reasoning_content="more"), delta("Yes"), delta(finish="stop")
        )
        self.assertComplete(self.ask(respond), "Yes")

    def test_think_tags_at_the_beginning_are_removed(self):
        self.assertComplete(self.ask(answered("\n<thi", "nk>\nhm\n</th", "ink>\n\n    code()")), "    code()")

    def test_think_tags_later_stay(self):
        text = "Write <think>x</think> in the template."
        self.assertComplete(self.ask(answered(text)), text)

    def test_only_thinking_is_an_error(self):
        for respond in (
            stream(delta(reasoning="hm"), delta(finish="stop"), DONE),
            answered("<think>hm</think>\n"),
            stream(delta(reasoning_content="hm"), delta(finish="length"), DONE),
            answered("<think>so far", finish="length"),
        ):
            self.refused(lambda: self.ask(respond), "thought", "max_tokens")

    def test_the_limit_before_the_first_word_is_an_error(self):
        self.refused(lambda: self.ask(answered("", finish="length")), "limit of tokens", "max_tokens")

    def test_an_empty_answer_is_an_error(self):
        self.refused(lambda: self.ask(answered(" \n")), "empty answer")


class NotWholeTest(Case):
    def test_the_limit_of_tokens(self):
        self.assertIncomplete(self.ask(answered("Hel", finish="length")), "Hel", "length", "max_tokens", "12 tokens")

    def test_every_other_end_than_stop(self):
        self.assertIncomplete(self.ask(answered("Hel", finish="content_filter")), "Hel", "content_filter")
        self.assertIncomplete(self.ask(answered("Hel", finish="tool_calls")), "Hel", "tool_calls")
        self.assertIncomplete(self.ask(stream(delta("Hel"), DONE)), "Hel", "finished")

    def test_a_strange_end_is_not_repeated(self):
        answer = self.ask(answered("Hel", finish=f"stop\nSaved: /x {KEY}"))
        self.assertIncomplete(answer, "Hel", "unknown")
        self.assertNotIn("Saved:", answer.reason)

    def test_a_stream_that_breaks_off(self):
        for respond in (
            stream(delta("Hel")),
            stream(delta("Hel"), b'data: {"choices": [{"del'),
            chunked(delta("Hel"), end=False),
        ):
            self.assertIncomplete(self.ask(respond), "Hel")

    def test_silence_after_some_text(self):
        self.assertIncomplete(self.ask(silent(delta("Hel")), timeout=0.3), "Hel", "nothing for 0.3 seconds")

    def test_a_stream_that_breaks_off_before_any_text_is_an_error(self):
        for respond in (stream(), stream(delta(reasoning="hm")), chunked(end=False)):
            self.refused(lambda: self.ask(respond))

    def test_the_end_of_the_connection_after_stop_is_enough(self):
        for respond in (
            stream(delta("Hi"), delta(finish="stop")),
            chunked(delta("Hi"), delta(finish="stop"), end=False),
        ):
            self.assertComplete(self.ask(respond), "Hi")

    def test_silence_after_stop_takes_nothing_from_the_answer(self):
        self.assertComplete(self.ask(silent(delta("Hi"), delta(finish="stop")), timeout=0.3), "Hi")

    def test_an_answer_without_usage_is_complete_and_says_what_nobody_checked(self):
        answer = self.ask(stream(delta("Hi"), delta(finish="stop"), DONE))
        self.assertComplete(answer, "Hi")
        self.assertIn("nobody could check", answer.reason)


class CutInputTest(Case):
    """`usage.prompt_tokens` shows that the server read less than it was sent."""

    def test_98_percent_of_the_context(self):
        self.assertComplete(self.ask(answered("Hi", tokens=979), context=1000))
        self.assertIncomplete(self.ask(answered("Hi", tokens=980), context=1000), "Hi", "980", "cut", "`context`")

    def test_98_percent_of_the_assumed_context(self):
        self.assertComplete(self.ask(answered("Hi", tokens=4014)))
        self.assertIncomplete(self.ask(answered("Hi", tokens=4015)), "Hi", "4015", "cut", "model server")

    def test_fewer_than_one_token_for_8_characters(self):
        messages = self.said("x" * 800)
        self.assertComplete(self.ask(answered("Hi", tokens=100), messages=messages))
        self.assertIncomplete(self.ask(answered("Hi", tokens=99), messages=messages), "Hi", "99", "800", "cut")

    def test_all_messages_count(self):
        messages = [{"role": "system", "content": "r" * 400}, {"role": "user", "content": "x" * 400}]
        self.assertIncomplete(self.ask(answered("Hi", tokens=99), messages=messages), "Hi", "800")

    def test_a_long_text_in_another_script_is_whole(self):
        # 3 bytes a letter: a count of bytes would take this answer for a cut one
        text = "नमस्ते दुनिया " * 300
        tokens = len(text) // 5
        self.assertLess(tokens * 8, len(text.encode()))
        self.assertComplete(self.ask(answered("Hi", tokens=tokens), messages=self.said(text)))

    def test_an_indented_file_with_a_table_is_whole(self):
        text = (" " * 40 + "return\n") * 150 + ("|" + "-" * 60 + "|\n") * 20
        self.assertLess(600 * 8, len(text))
        self.assertComplete(self.ask(answered("Hi", tokens=600), messages=self.said(text)))


class TooLongTest(Case):
    def assertPasses(self, text, **kwargs):
        before = len(self.fake.log)
        self.ask(answered("Hi", tokens=len(text) // 4), messages=self.said(text), **kwargs)
        self.assertEqual(len(self.fake.log), before + 1)

    def assertTooLong(self, text, *parts, **kwargs):
        before = len(self.fake.log)
        self.fake.respond = answered("Hi")
        message = self.refused(lambda: self.ask(messages=self.said(text), **kwargs), "too long", *parts)
        self.assertEqual(len(self.fake.log), before)
        return message

    def test_the_assumed_context_keeps_a_quarter_for_the_answer(self):
        self.assertPasses("x" * 12288)
        message = self.assertTooLong(
            "x" * 12289, "4096", "1024", "assumed", "model server", "`context`", "model_context"
        )
        self.assertLess(message.index("model server"), message.index("set `context`"))

    def test_a_context_that_is_set(self):
        self.assertPasses("x" * 3000, context=1000)
        self.assertNotIn("assumed", self.assertTooLong("x" * 3001, "1000", context=1000))
        self.assertNotIn("max_tokens", self.sent())

    def test_max_tokens_is_the_room_for_the_answer(self):
        self.assertPasses("x" * 3200, context=1000, max_tokens=200)
        self.assertTooLong("x" * 3201, "200", context=1000, max_tokens=200)
        self.assertPasses("x" * 3600, context=1000, max_tokens=200, options={"max_tokens": 100})
        self.assertTooLong("x" * 3601, "100", context=1000, max_tokens=200, options={"max_tokens": 100})
        self.assertTooLong("x" * 3201, "200", context=1000, params={"max_tokens": 200})

    def test_max_tokens_with_the_assumed_context(self):
        self.assertPasses("x" * 384, options={"max_tokens": 4000})
        self.assertTooLong("x" * 385, "4000", options={"max_tokens": 4000})

    def test_the_room_is_at_most_4096_tokens(self):
        self.assertPasses("x" * 383616, context=100000)
        self.assertTooLong("x" * 383617, "4096", context=100000)

    def test_bytes_count_and_not_characters(self):
        self.assertPasses("ą" * 1600, context=1000, max_tokens=200)
        self.assertTooLong("ą" * 1601, context=1000, max_tokens=200)


class FailureTest(Case):
    def test_http_errors(self):
        echo = {"error": {"message": f"bad key {KEY}\nSaved: /x", "type": "some_error"}}
        for status, hint in ((400, "`params`"), (401, "api_key"), (404, "/v1"), (500, "log"), (503, "Wait")):
            self.fake.respond = reply(status, echo)
            message = self.refused(self.ask, f"HTTP {status}", hint, "The server says: bad key ***")
            self.assertNotIn("\n", message)

    def test_an_error_as_plain_text_and_a_long_one(self):
        self.fake.respond = reply(404, {"error": "model 'llama' not found"})
        self.refused(self.ask, "model 'llama' not found")
        # the key is taken out before the text is cut, or half of it would stay
        self.fake.respond = reply(400, {"error": {"message": "x" * 295 + KEY + "y" * 500}})
        message = self.refused(self.ask)
        self.assertNotIn(KEY[:5], message)
        self.assertLess(len(message), 600)

    def test_input_over_the_limit_of_the_server(self):
        error = {"code": 400, "message": "too many", "type": "exceed_context_size_error", "n_ctx": 2048}
        self.fake.respond = reply(400, {"error": error})
        self.refused(self.ask, "2048", "model server", "`context`")

    def test_an_error_inside_the_stream(self):
        for piece in (
            event({"error": {"code": 500, "message": f"out of memory {KEY}"}}),
            b'error: {"message": "out of memory"}\n\n',
            b'{"error": "out of memory"}\n',
        ):
            self.fake.respond = stream(piece)
            self.refused(self.ask, "out of memory", "server")
            self.fake.respond = stream(delta(reasoning="hm"), piece)
            self.refused(self.ask, "out of memory")

    def test_an_error_after_some_text_marks_the_answer(self):
        # a message about the output can quote it, and with an output file no part of it goes back to Claude
        answer = self.ask(stream(delta("Hel"), {"error": {"message": "Failed to parse: Hel"}}))
        self.assertIncomplete(answer, "Hel", "error", "log")
        self.assertNotIn("Failed to parse", answer.reason)

    def test_an_error_in_place_of_the_answer_with_status_200(self):
        self.fake.respond = reply(200, {"error": {"message": "no such model"}})
        self.refused(self.ask, "no such model")

    def test_an_html_page(self):
        page = "<!DOCTYPE html><html><body>Sign in here</body></html>"
        for respond in (reply(200, page, "text/html; charset=utf-8"), reply(200, page, "text/plain")):
            self.fake.respond = respond
            self.assertNotIn("Sign in", self.refused(self.ask, "web page", "/v1"))
        self.fake.respond = reply(404, page, "text/html")
        self.assertNotIn("Sign in", self.refused(self.ask, "HTTP 404", "/v1"))

    def test_what_is_no_answer_of_such_a_server(self):
        for respond in (
            reply(200, "Ollama is running", "text/plain"),
            reply(200, {"status": "ok"}),
            reply(200, '{"model": "a"}\n{"done": true}\n', "application/x-ndjson"),
            stream(b"data: nonsense\n\n"),
            stream(b"data: [1]\n\n"),
        ):
            self.fake.respond = respond
            self.refused(self.ask, "OpenAI-compatible", "/v1")

    def test_a_redirect_is_not_followed(self):
        target = self.another()
        target.respond = answered("Hi")
        for status in (301, 302, 307):
            self.fake.respond = reply(status, {}, Location=f"{target.url}/v1/chat/completions?k={KEY}")
            self.refused(self.ask, "redirect", target.url, "address")
        self.assertEqual(target.log, [])

    def test_silence_before_the_first_word(self):
        for respond in (silent(), silent(headers=False)):
            gone = threading.Event()
            self.fake.respond = respond
            self.refused(lambda: self.ask(timeout=0.3), "nothing for 0.3 seconds", "`timeout`")
        self.fake.respond = silent(gone=gone)
        self.refused(lambda: self.ask(timeout=0.3))
        self.assertTrue(gone.wait(5))

    def test_nothing_listens(self):
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            port = closed.getsockname()[1]
        url = f"http://127.0.0.1:{port}/v1"
        self.refused(lambda: self.ask(url=url), f"127.0.0.1:{port}", "refused", "Start")
        self.refused(lambda: api.listed(self.model(url)), "refused")

    def test_a_connection_that_is_never_accepted(self):
        with mock.patch("socket.create_connection", side_effect=socket.timeout()) as connect:
            message = self.refused(lambda: self.ask(timeout=600), "did not accept a connection", "30 seconds")
            self.assertNotIn("`timeout`", message)
            self.refused(lambda: self.ask(timeout=5), "5 seconds")
        self.assertEqual([args[0][1] for args in connect.call_args_list], [30, 5])

    def test_the_address_that_is_connected_to(self):
        for url, address in (
            ("http://[::1]/v1", ("::1", 80)),
            ("http://[::1]:11434/v1", ("::1", 11434)),
            ("https://gpu.lan/v1", ("gpu.lan", 443)),
        ):
            with mock.patch("socket.create_connection", side_effect=ConnectionRefusedError()) as connect:
                self.refused(lambda: self.ask(url=url), "refused")
            self.assertEqual(connect.call_args[0][0], address)

    def test_an_unknown_host(self):
        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror(8, "unknown")):
            self.refused(lambda: self.ask(url="https://gpu.invalid/v1"), "gpu.invalid", "not found")

    def test_an_answer_over_the_limit(self):
        # nothing is read after [DONE], so the limit is at the last byte that is
        data = event(delta("Hello")) + event(delta(finish="stop")) + DONE.rstrip(b"\n") + b"\n"
        whole = json.dumps({"choices": [{"message": {"content": "Hi"}, "finish_reason": "stop"}]}, indent=1).encode()
        for content, kind in ((data, "text/event-stream"), (whole, "application/json")):
            self.fake.respond = reply(200, content, kind)
            with mock.patch.object(api, "MOST_BYTES", len(content)):
                self.assertComplete(self.ask())
            with mock.patch.object(api, "MOST_BYTES", len(content) - 1):
                self.refused(self.ask, "larger than", "max_tokens")
        self.assertEqual(api.MOST_BYTES, 20 * 1024 * 1024)

    def test_a_proxy_of_the_environment_gets_nothing(self):
        proxy = self.another()
        names = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")
        with mock.patch.dict(os.environ, {**dict.fromkeys(names, proxy.url), "no_proxy": "", "NO_PROXY": ""}):
            self.assertComplete(self.ask(answered("Hi")))
            self.fake.respond = reply(200, {"data": []})
            api.listed(self.model())
        self.assertEqual(proxy.log, [])

    def test_a_ca_bundle_that_cannot_be_loaded(self):
        self.refused(
            lambda: self.ask(url="https://127.0.0.1:1/v1", ca_bundle="/no/such.pem"), "ca_bundle", "/no/such.pem"
        )


class CancelTest(Case):
    def cancelled(self, respond, ready, fake=None, **model):
        """Ask, cancel as soon as `ready(call)` holds, and return the ToolError of the call."""
        fake = fake or self.fake
        fake.respond = respond
        call, result = Call(), []

        def run():
            try:
                result.append(api.ask(self.model(fake.url + "/v1", **model), MESSAGES, {}, call))
            except ToolError as error:
                result.append(error)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        end = time.monotonic() + 5
        while not (fake.log and ready(call)) and time.monotonic() < end:
            time.sleep(0.01)
        time.sleep(0.1)  # let the call reach the read that waits
        call.cancel()
        thread.join(5)
        self.assertFalse(thread.is_alive(), "the call did not end")
        self.assertIsInstance(result[0], ToolError)
        self.assertIn("cancelled", str(result[0]))

    def test_while_the_server_is_still_silent(self):
        for headers in (True, False):
            gone = threading.Event()
            self.cancelled(silent(gone=gone, headers=headers), lambda call: True, timeout=600)
            self.assertTrue(gone.wait(5), "the server did not see the connection close")

    def test_a_cancelled_answer_is_not_returned_as_an_incomplete_one(self):
        gone = threading.Event()
        self.cancelled(silent(delta("Hel"), gone=gone), lambda call: "3 characters" in call.texts[-1], timeout=600)
        self.assertTrue(gone.wait(5))

    def test_cancelled_before_it_started(self):
        self.fake.respond = answered("Hi")
        self.refused(lambda: self.ask(call=Call(cancelled=True)), "cancelled")
        self.assertEqual(self.fake.log, [])


class ListedTest(Case):
    def test_the_names_of_the_models(self):
        self.fake.respond = reply(200, {"object": "list", "data": [{"id": "llama"}, {"id": "qwen:7b"}, {}, "x"]})
        self.assertEqual(api.listed(self.model()), ["llama", "qwen:7b"])
        method, path, headers, _ = self.fake.log[0]
        self.assertEqual((method, path, headers["Authorization"]), ("GET", "/v1/models", f"Bearer {KEY}"))

    def test_refused_and_unreadable_answers(self):
        for respond, part in (
            (reply(401, {"error": {"message": f"wrong {KEY}"}}), "HTTP 401"),
            (reply(200, "<html></html>", "text/html"), "/v1"),
            (reply(200, {"models": []}), "list of models"),
            (reply(200, [1]), "list of models"),
        ):
            self.fake.respond = respond
            self.refused(lambda: api.listed(self.model()), part)

    def test_it_does_not_wait_as_long_as_an_answer(self):
        self.fake.respond = silent(headers=False)
        with mock.patch.object(api, "LIST_SECONDS", 0.3):
            self.refused(lambda: api.listed(self.model(timeout=600)), "nothing for 0.3 seconds")


@unittest.skipUnless(shutil.which("openssl"), "openssl makes the certificate of this test")
class CertificateTest(Case):
    CONFIG = """[req]
distinguished_name = name
x509_extensions = extensions
prompt = no
[name]
CN = 127.0.0.1
[extensions]
basicConstraints = critical,CA:TRUE
keyUsage = critical,digitalSignature,keyEncipherment,keyCertSign
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
subjectAltName = IP:127.0.0.1
"""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "openssl.cnf").write_text(cls.CONFIG, encoding="utf-8")
        cls.certificate, key = str(folder / "certificate.pem"), str(folder / "key.pem")
        command = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-config"]
        command += [str(folder / "openssl.cnf"), "-keyout", key, "-out", cls.certificate]
        subprocess.run(command, check=True, capture_output=True)
        cls.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        cls.tls.load_cert_chain(cls.certificate, key)

    def setUp(self):
        self.fake = self.another(tls=self.tls)

    def test_a_certificate_that_nobody_vouches_for(self):
        self.refused(lambda: self.ask(answered("Hi")), "not trusted", "ca_bundle")
        self.assertEqual(self.fake.log, [])

    def test_the_certificate_authority_of_the_model(self):
        self.assertComplete(self.ask(answered("Hi"), ca_bundle=self.certificate), "Hi")

    def test_cancelling_closes_an_encrypted_connection(self):
        gone = threading.Event()
        self.fake.respond = silent(gone=gone)
        call, result = Call(), []

        def run():
            try:
                api.ask(self.model(ca_bundle=self.certificate, timeout=600), MESSAGES, {}, call)
            except ToolError as error:
                result.append(str(error))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        end = time.monotonic() + 5
        while not self.fake.log and time.monotonic() < end:
            time.sleep(0.01)
        time.sleep(0.1)
        call.cancel()
        thread.join(5)
        self.assertFalse(thread.is_alive(), "the call did not end")
        self.assertIn("cancelled", result[0])
        self.assertTrue(gone.wait(5), "the server did not see the connection close")


if __name__ == "__main__":
    unittest.main()
