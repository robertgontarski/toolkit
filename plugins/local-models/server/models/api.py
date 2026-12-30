"""Ask a model over HTTP, with the API of OpenAI as Ollama, llama.cpp and LM Studio speak it.

The connection is direct, because a proxy of the environment would take the content to a machine that nobody named. No
redirect is followed, certificates are always checked, and no message holds the key. An answer that may not be whole
is marked, so that nobody saves it as the finished one.
"""

import http.client
import json
import math
import re
import socket
import ssl
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urljoin, urlsplit

from .errors import ToolError

ASSUMED_CONTEXT = 4096  # tokens, the smallest default of Ollama, for a model without `context`
MOST_ROOM = 4096  # tokens kept for the answer when nothing sets max_tokens
MOST_BYTES = 20 * 1024 * 1024  # of one response
CONNECT_SECONDS = 30
LIST_SECONDS = 10
# A model reads a run of spaces or dashes as a token or two, however long it is
RUNS = re.compile(r"\s+|-+")
HINTS = {
    400: "the server rejected the request. Check the name of the model, `params` and how long the input is",
    401: "the key is missing or wrong. Set `api_key` of the model in config.json, or the plugin option model_key",
    403: "this key may not use the model",
    404: "the server does not know this address or this model. Most addresses end with /v1: check `base_url` and `model`",
    429: "too many requests. Wait a moment before the next call",
    500: "the model server failed. Look at its log: a model that does not fit into memory often ends here",
    502: "the server is not ready. Wait a moment, and look at its log",
    503: "the server is not ready. Wait a moment, and look at its log",
    504: "a server on the way gave up. Wait a moment, and look at the log of the model server",
}
OTHER_STATUS = "the server reported an error. Look at its log"


@dataclass(frozen=True)
class Answer:
    """`reason` reads on after `complete` or `INCOMPLETE`: how much of the input was read, and what is wrong."""

    text: str
    complete: bool
    reason: str


class _Cancel:
    """Ends a call from another thread. Shutting the socket down wakes a read that waits, and the server sees that
    nobody listens any more, so the model stops."""

    def __init__(self):
        self.asked = threading.Event()
        self.socket = None

    def __call__(self):
        self.asked.set()
        if self.socket is not None:
            try:
                # Not the method of SSLSocket, which drops its TLS state under a read of the other thread
                socket.socket.shutdown(self.socket, socket.SHUT_RDWR)
            except OSError:
                pass  # closed already

    def check(self):
        if self.asked.is_set():
            raise ToolError("The call was cancelled.")


class _Received:
    """What has arrived of one answer."""

    def __init__(self):
        self.parts, self.length = [], 0
        self.chunks = 0  # events or objects that could be read
        self.thought = False
        self.finish: Optional[str] = None
        self.tokens: Optional[int] = None  # of the input, as the server counts them
        self.error = None  # what the server sent as `error`
        self.broken = ""  # why the answer ended early

    def take(self, chunk, key):
        """Add one object of the answer. `key` is `delta` in a stream and `message` in a whole answer."""
        self.chunks += 1
        if chunk.get("error"):
            self.error = chunk["error"]
        usage = chunk.get("usage")
        if isinstance(usage, dict) and type(usage.get("prompt_tokens")) is int:
            self.tokens = usage["prompt_tokens"]
        choices = chunk.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return
        if isinstance(choices[0].get("finish_reason"), str):
            self.finish = choices[0]["finish_reason"]
        fields = choices[0].get(key)
        if not isinstance(fields, dict):
            return
        if fields.get("reasoning") or fields.get("reasoning_content"):
            self.thought = True
        if isinstance(fields.get("content"), str):
            self.parts.append(fields["content"])
            self.length += len(fields["content"])


def ask(model, messages, options, call):
    """Return the Answer of the model. `options` are what the task sets, `temperature` and `max_tokens`, or None.

    `call.on_cancel(function)` has to run the function at once when the call was cancelled already, and
    `call.progress(text)` only notes the latest state, because it is called for every piece of the answer.
    """
    body = _body(model, messages, options)
    _check_length(model, messages, body.get("max_tokens"))
    cancel = _Cancel()
    call.on_cancel(cancel)
    call.progress("waiting for the model")
    received = _Received()
    try:
        with _response(model, "chat/completions", body, model.timeout, cancel) as response:
            _read(model, response, received, call)
    except ToolError:
        cancel.check()
        raise
    cancel.check()  # a connection that was shut down ends like one that broke off
    return _answer(model, messages, received)


def listed(model):
    """The names of the models that the server offers."""
    seconds = min(model.timeout, LIST_SECONDS)
    with _response(model, "models", None, seconds, _Cancel()) as response:
        try:
            raw = response.read(MOST_BYTES + 1)
        except (OSError, http.client.HTTPException) as error:
            raise ToolError(_no_answer(model, error, seconds)) from None
    data = _object(raw) if len(raw) <= MOST_BYTES else None
    entries = data.get("data") if data else None
    if not isinstance(entries, list):
        raise ToolError(f"{_where(model)} did not answer with a list of models. Most addresses end with /v1.")
    return [entry["id"] for entry in entries if isinstance(entry, dict) and isinstance(entry.get("id"), str)]


def _body(model, messages, options):
    """`params`, then what the model sets, then what the task sets."""
    body = dict(model.params)
    if model.max_tokens:
        body["max_tokens"] = model.max_tokens
    body.update({key: value for key, value in (options or {}).items() if value is not None})
    body.update(model=model.model, messages=messages, stream=True, stream_options={"include_usage": True})
    return body


def _check_length(model, messages, max_tokens):
    context = model.context or ASSUMED_CONTEXT
    room = max_tokens if type(max_tokens) is int and max_tokens > 0 else min(context // 4, MOST_ROOM)
    size = sum(len(message["content"].encode("utf-8", "surrogatepass")) for message in messages)
    if size / 4 + room <= context:
        return
    assumed = "" if model.context else ", which is assumed because `context` is not set"
    raise ToolError(
        f"The input is too long: about {math.ceil(size / 4)} tokens and {room} for the answer are more than the "
        f"context of {context} tokens{assumed}. Nothing was sent. {_raise_context()} Or give less."
    )


def _raise_context():
    return (
        "First raise the limit of the model server, then set `context` of the model to the same number (in "
        "config.json, or the plugin option model_context): a `context` above the real limit hides that the server "
        "cuts the input."
    )


@contextmanager
def _response(model, name, body, seconds, cancel):
    """One request and its response with status 200. Everything else is a ToolError."""
    parts = urlsplit(model.base_url)
    secure = parts.scheme == "https"
    # Always with a port: http.client would read one out of an IPv6 address
    port = parts.port or (443 if secure else 80)
    wait = min(seconds, CONNECT_SECONDS)
    if secure:
        connection = http.client.HTTPSConnection(parts.hostname, port, timeout=wait, context=_tls(model.ca_bundle))
    else:
        connection = http.client.HTTPConnection(parts.hostname, port, timeout=wait)
    headers = {"Accept": "text/event-stream, application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if model.api_key:
        headers["Authorization"] = f"Bearer {model.api_key}"
    try:
        cancel.check()
        try:
            connection.connect()
            cancel.socket = connection.sock
            cancel.check()  # a cancel before the line above found no socket to shut down
            wait = seconds
            connection.sock.settimeout(wait)
            method = "GET" if body is None else "POST"
            connection.request(method, f"{parts.path}/{name}", body=data, headers=headers)
            response = connection.getresponse()
        except (OSError, http.client.HTTPException, ValueError) as error:
            if cancel.socket is None and isinstance(error, socket.timeout):
                raise ToolError(
                    f"{_where(model)} did not accept a connection within {wait:g} seconds. Check the address, the "
                    "network or VPN, and that the model server is running."
                ) from None
            raise ToolError(_no_answer(model, error, wait)) from None
        with response:
            if response.status != 200:
                raise _refusal(model, response)
            yield response
    finally:
        connection.close()


def _tls(bundle):
    context = ssl.create_default_context()
    if bundle:
        try:
            context.load_verify_locations(bundle)
        except (OSError, ssl.SSLError) as error:
            raise ToolError(f"Cannot load `ca_bundle` {bundle}: {type(error).__name__}.") from None
    return context


def _where(model):
    """The machine and port of a model, for a message. The address holds no user and no password."""
    return urlsplit(model.base_url).netloc


def _no_answer(model, error, seconds):
    """Why there is no response. An exception is never quoted, because it can hold what was sent or received."""
    where = _where(model)
    if isinstance(error, ssl.SSLCertVerificationError):
        return (
            f"The certificate of {where} is not trusted ({error.verify_message}). For an internal certificate "
            "authority, set `ca_bundle` of the model in config.json. Verification is never turned off."
        )
    if isinstance(error, ConnectionRefusedError):
        return f"Nothing answers at {where}: the connection was refused. Start the model server or correct the address."
    if isinstance(error, socket.gaierror):
        return f"The host of {where} was not found. Correct the address, or check the network or VPN."
    if isinstance(error, socket.timeout):
        return (
            f"{where} sent nothing for {seconds:g} seconds. A large model can take long to load: raise `timeout` of "
            "the model in config.json, or check the address."
        )
    return (
        f"The connection to {where} failed ({type(error).__name__}). Check the address and the log of the model server."
    )


def _refusal(model, response):
    """The ToolError for a status other than 200."""
    status, where = response.status, _where(model)
    if 300 <= status < 400:
        try:
            target = urlsplit(urljoin(model.base_url, response.headers.get("Location") or ""))
            port = f":{target.port}" if target.port else ""
            place = f"{target.scheme}://{target.hostname}{port}"
        except ValueError:
            place = "an unknown address"
        return ToolError(
            f"{where} redirected (HTTP {status}) to {place}. Redirects are not followed, because that would send the "
            "content there. If that is the right server, correct the address.",
            status,
        )
    try:
        error = (_object(response.read(64 * 1024)) or {}).get("error")
    except (OSError, http.client.HTTPException):
        error = None
    if isinstance(error, dict) and error.get("type") == "exceed_context_size_error":
        limit = f" of {error['n_ctx']} tokens" if type(error.get("n_ctx")) is int else ""
        return ToolError(
            f"The input is longer than the context{limit} of the model server. {_raise_context()} Or give less.", status
        )
    return ToolError(f"HTTP {status} from {where}: {HINTS.get(status, OTHER_STATUS)}.", status, _said(model, error))


def _said(model, error):
    """What the server says went wrong, as one short line without the key. Only JSON is repeated, never a page."""
    if isinstance(error, dict):
        error = error.get("message")
    if not isinstance(error, str):
        return ""
    if model.api_key:
        error = error.replace(model.api_key, "***")  # before it is cut, or a part of the key could stay
    line = " ".join("".join(character if character.isprintable() else " " for character in error).split())
    return f" The server says: {line[:300]}" if line else ""


def _object(data):
    """The JSON object that these bytes hold, or None."""
    try:
        value = json.loads(data.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _read(model, response, received, call):
    """Fill `received` from the stream, or from the one object that a server sends in place of it."""
    left = MOST_BYTES
    try:
        while True:
            line = response.readline(left + 1)
            left -= len(line)
            _check_size(left)
            if not line:
                return
            whole_line = line.endswith(b"\n")
            line = line.strip()
            if line.startswith((b"data:", b"error:")):
                payload = line.partition(b":")[2].strip()
                if payload == b"[DONE]":
                    return
                if not payload:
                    continue  # a line that only keeps the connection open
            elif line.startswith(b"{") and not received.chunks:
                rest = response.read(left + 1)
                _check_size(left - len(rest))
                whole = _object(line + b"\n" + rest)
                if whole is None or not ("error" in whole or isinstance(whole.get("choices"), list)):
                    raise ToolError(_no_model(model, "something else"))
                received.take(whole, "message")
                return
            elif line.startswith(b"{"):
                payload = line  # Ollama can report an error as a line of its own
            elif line.startswith(b"<") and not received.chunks:
                raise ToolError(_no_model(model, "a web page"))
            else:
                continue  # an empty line, a comment or another field of an event
            chunk = _object(payload)
            if chunk is None:
                if whole_line and not received.chunks:
                    raise ToolError(_no_model(model, "something else"))
                received.broken = "the stream held something that is not JSON"
                return
            if line.startswith(b"error:"):
                chunk = {"error": chunk.get("error", chunk)}  # the line holds the error itself
            received.take(chunk, "delta")
            if received.error is not None:
                return
            if received.length:
                call.progress(f"{received.length} characters so far")
            elif received.thought:
                call.progress("the model is thinking")
    except socket.timeout:
        received.broken = f"the model sent nothing for {model.timeout:g} seconds"
    except (OSError, http.client.HTTPException):
        received.broken = "the connection broke before the model had finished"


def _check_size(left):
    if left < 0:
        raise ToolError(
            f"The answer is larger than {MOST_BYTES // 1024 // 1024} MB, so it was dropped. Limit it with `max_tokens`, "
            "or split the work."
        )


def _no_model(model, what):
    return (
        f"{_where(model)} answered with {what}, not as an OpenAI-compatible server does. Check `base_url`: most "
        "addresses end with /v1."
    )


def _answer(model, messages, received):
    # A character can arrive as two halves in two events, and half of one alone could not be saved
    text = "".join(received.parts).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    thought = received.thought
    if text.lstrip().startswith("<think>"):
        thought = True
        text = text.partition("</think>")[2].lstrip("\r\n")
    if not text.strip():
        if received.error is not None:
            said = _said(model, received.error)
            raise ToolError("The model server stopped with an error. Look at its log.", said=said)
        if received.broken:
            raise ToolError(f"No answer: {received.broken}. Look at the log of the model server, or raise `timeout`.")
        if not received.chunks:
            raise ToolError(_no_model(model, "nothing that can be read"))
        if thought or received.finish == "length":
            why = "only thought" if thought else "reached the limit of tokens"
            raise ToolError(
                f"The model {why} and gave no answer. Raise `max_tokens`, or let it think less through `params` of the "
                "model."
            )
        raise ToolError("The model gave an empty answer. Say more clearly what to do, or name another model.")

    problems = []
    if received.error is not None:
        # Its message can quote the answer, and of an answer that goes to a file nothing may come back
        problems.append("the server stopped with an error: look at its log")
    elif received.finish is None:
        problems.append(received.broken or "the stream ended before the model said that it had finished")
    elif received.finish == "length":
        problems.append("the answer stopped at the limit of tokens (length). Raise `max_tokens`, or split the work")
    elif received.finish != "stop":
        # It is the text of the server, so only a plain word is repeated
        word = received.finish if re.fullmatch(r"[a-z_]{1,30}", received.finish) else "an unknown reason"
        problems.append(f"the model ended with {word} and not with stop")

    if received.tokens is None:
        read = "the server did not say how much it read, so nobody could check whether the input was cut"
    else:
        read = f"the server read {received.tokens} tokens of input"
        cut = _cut(model, messages, received.tokens)
        if cut:
            problems.append(cut)
    return Answer(text, not problems, "; ".join([read, *problems]))


def _cut(model, messages, tokens):
    """Why the server probably cut the input, or an empty string."""
    context = model.context or ASSUMED_CONTEXT
    characters = sum(len(RUNS.sub(" ", message["content"])) for message in messages)
    if tokens * 100 >= context * 98:
        assumed = "" if model.context else " (assumed, as `context` is not set)"
        why = f"that fills the context of {context} tokens{assumed}"
    elif tokens * 8 < characters:
        why = f"that is too little for {characters} characters"
    else:
        return ""
    return f"{why}, so the input was probably cut. {_raise_context()}"
