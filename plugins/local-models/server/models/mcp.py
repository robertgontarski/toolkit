"""A Model Context Protocol server over stdio: newline-delimited JSON-RPC 2.0, tools only.

It started as a copy of `atlassian/mcp.py` of `jira`. A call here can take an hour, so each one runs in a thread of its
own, can be cancelled and reports progress. A fix of the protocol has to be made in both.
"""

import itertools
import json
import re
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .errors import ToolError

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
TYPES = {
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "array": list,
    "object": dict,
}
PROGRESS_SECONDS = 30  # Claude Code gives a call up after 30 minutes without a sign of life
END_WAIT_SECONDS = 5  # for running calls when the input ends
STOP_SECONDS = 1  # for cancelled calls to remove what they made
UNASKED = "do not do the work yourself unasked"
AFTER_FAILURE = f"Tell the user, and {UNASKED}."


class Call:
    """One running tool call: what it last said it does, and whether the client has cancelled it."""

    def __init__(self):
        self.latest = "working"
        self._cancelled = threading.Event()
        self._functions = []
        self._lock = threading.Lock()

    @property
    def cancelled(self):
        return self._cancelled.is_set()

    def progress(self, text):
        """Note the state. It is sent from time to time, so this may be called as often as wanted."""
        self.latest = text

    def on_cancel(self, function):
        """Run `function` when the call is cancelled, or now when it is cancelled already."""
        with self._lock:
            if not self.cancelled:
                self._functions.append(function)
                return
        function()

    def cancel(self):
        with self._lock:
            if self.cancelled:
                return
            self._cancelled.set()
            functions, self._functions = self._functions, []
        for function in functions:
            function()


@dataclass(frozen=True)
class Tool:
    """`handler(connect, arguments, call)` returns Markdown. The arguments already match the schema."""

    name: str
    description: str
    handler: Callable
    properties: dict = field(default_factory=dict)
    required: tuple = ()
    writes: bool = False

    @property
    def schema(self):
        return {
            "type": "object",
            "properties": self.properties,
            "required": list(self.required),
            "additionalProperties": False,
        }

    def listing(self):
        # Without `anthropic/requiresUserInteraction`: the usual permission rules of Claude Code apply, so the user can
        # allow a tool for good and a skill of their own is not stopped at every call
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {"readOnlyHint": not self.writes},
        }


def validate(schema, value, name="arguments"):
    """Check `value` against the part of JSON Schema the tools use. Return it normalised:
    text that has a pattern is trimmed, and digits given as text become an integer."""
    kind = schema.get("type")
    about = f" {schema['description']}" if "description" in schema else ""
    if kind == "integer" and isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,15}", value.strip()):
        value = int(value)
    if kind:
        wrong_bool = isinstance(value, bool) and kind != "boolean"
        if wrong_bool or not isinstance(value, TYPES[kind]):
            raise ToolError(f"{name} must be of type {kind}.{about}")
    if kind == "string":
        if "pattern" in schema:
            value = value.strip()
            if not re.fullmatch(schema["pattern"], value, re.ASCII):
                raise ToolError(f"{name} has the wrong form: {value[:80]!r}.{about}")
        if schema.get("minLength") and not value.strip():
            raise ToolError(f"{name} must not be empty.{about}")
        if len(value) > schema.get("maxLength", len(value)):
            raise ToolError(f"{name} is longer than {schema['maxLength']} characters.")
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError(f"{name} must be one of: {', '.join(map(str, schema['enum']))}.")
    if kind in ("integer", "number"):
        low, high = schema.get("minimum", value), schema.get("maximum", value)
        if not low <= value <= high:
            raise ToolError(f"{name} is out of range: {value}.{about}")
    if kind == "array":
        if len(value) > schema.get("maxItems", len(value)):
            raise ToolError(f"{name} takes at most {schema['maxItems']} items.")
        items = schema.get("items", {})
        value = [validate(items, item, f"{name}[{i}]") for i, item in enumerate(value)]
    if kind == "object":
        known = schema.get("properties", {})
        extra = sorted(set(value) - set(known))
        if extra and schema.get("additionalProperties") is False:
            raise ToolError(f"{name}: unknown {', '.join(extra)}. Known: {', '.join(known) or 'none'}.")
        lacking = [key for key in schema.get("required", []) if value.get(key) is None]
        if lacking:
            raise ToolError(f"{name}: missing {', '.join(lacking)}.")
        value = {
            key: validate(known[key], item, key) if key in known else item
            for key, item in value.items()
            if not (key in known and item is None)
        }
    return value


class Server:
    def __init__(self, name, version, instructions, tools, connect):
        """`connect(config_file)` returns the settings for one call, so a changed file works without a restart."""
        self.info = {"name": name, "version": version}
        self.instructions = instructions
        self.tools = {tool.name: tool for tool in tools}
        self.connect = connect
        self._running = {}  # id of the request -> (Call, its thread)
        self._lock = threading.Lock()  # one line at a time on the output
        self._out = None

    def call(self, name, arguments, call):
        """Run one tool. Return (text, is_error)."""
        tool = self.tools[name]
        try:
            return tool.handler(self.connect, validate(tool.schema, arguments), call), False
        except ToolError as error:
            return f"{error}\n\n{AFTER_FAILURE}", True
        except Exception as error:  # a bug in one tool must not stop the server
            # The message of the exception could quote the configuration, so only its place is shown.
            frame = traceback.extract_tb(error.__traceback__)[-1]
            place = f"{type(error).__name__} at {Path(frame.filename).name}:{frame.lineno}"
            print(f"{name} failed: {place}", file=sys.stderr, flush=True)
            text = f"Internal error in {name}: {place}."
            if tool.writes:
                text += " A file may have been written. Check before trying again."
            return f"{text}\n\n{AFTER_FAILURE}", True

    def answer(self, method, request_id, params):
        """The reply to a request that needs no thread of its own."""
        if method == "initialize":
            wanted = params.get("protocolVersion")
            result = {
                "protocolVersion": wanted if wanted in VERSIONS else VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": self.info,
                "instructions": self.instructions,
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [tool.listing() for tool in self.tools.values()]}
        elif method == "tools/call":
            return _error(request_id, -32602, "Unknown tool")
        else:
            return _error(request_id, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def serve(self, lines, out):
        """Serve until the lines end. Then give running calls a moment, and cancel those that are still not done."""
        self._out = out
        for line in lines:
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except ValueError:
                self._send(_error(None, -32700, "Parse error"))
            else:
                self._take(message)
        self._finish()

    def run(self):
        """Serve until stdin closes."""
        # Windows would otherwise use the ANSI code page and CRLF.
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        self.serve(sys.stdin, sys.stdout)

    def _take(self, message):
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            self._send(_error(None, -32600, "Invalid request"))
            return
        method = message["method"]
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if "id" not in message:
            if method == "notifications/cancelled":
                self._cancel(params.get("requestId"))
        elif not _is_id(message["id"]):
            self._send(_error(None, -32600, "Invalid request"))
        elif method == "tools/call" and isinstance(params.get("name"), str) and params["name"] in self.tools:
            self._start(message["id"], params)
        else:
            self._send(self.answer(method, message["id"], params))

    def _start(self, request_id, params):
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        call = Call()
        arguments = (request_id, params["name"], params.get("arguments") or {}, meta.get("progressToken"), call)
        thread = threading.Thread(target=self._work, args=arguments, daemon=True)
        with self._lock:
            self._running[request_id] = (call, thread)
        thread.start()

    def _work(self, request_id, name, arguments, token, call):
        done = threading.Event()
        if token is not None:
            threading.Thread(target=self._report, args=(token, call, done), daemon=True).start()
        text, failed = self.call(name, arguments, call)
        result = {"content": [{"type": "text", "text": text}], "isError": failed}
        with self._lock:
            done.set()
            if self._running.get(request_id, (None,))[0] is call:
                del self._running[request_id]
            if not call.cancelled:  # the client no longer waits for an answer
                self._write({"jsonrpc": "2.0", "id": request_id, "result": result})

    def _report(self, token, call, done):
        for number in itertools.count(1):
            if done.wait(PROGRESS_SECONDS):
                return
            with self._lock:
                if done.is_set() or call.cancelled:
                    return
                params = {"progressToken": token, "progress": number, "message": call.latest}
                self._write({"jsonrpc": "2.0", "method": "notifications/progress", "params": params})

    def _cancel(self, request_id):
        with self._lock:
            entry = self._running.get(request_id) if _is_id(request_id) else None
        if entry:
            entry[0].cancel()

    def _finish(self):
        with self._lock:
            running = list(self._running.values())
        _join(running, END_WAIT_SECONDS)
        for call, thread in running:
            if thread.is_alive():
                call.cancel()
        _join(running, STOP_SECONDS)

    def _send(self, message):
        with self._lock:
            self._write(message)

    def _write(self, message):
        """Only with the lock held."""
        try:
            self._out.write(json.dumps(message) + "\n")
            self._out.flush()
        except (OSError, ValueError):
            pass  # nobody reads any more


def _is_id(value):
    return value is None or isinstance(value, (str, int, float))


def _join(running, seconds):
    end = time.monotonic() + seconds
    for _, thread in running:
        thread.join(max(0, end - time.monotonic()))


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
