"""A Model Context Protocol server over stdio: newline-delimited JSON-RPC 2.0, tools only."""

import json
import re
import sys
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


@dataclass(frozen=True)
class Tool:
    """`handler(client, arguments)` returns Markdown. The arguments already match the schema."""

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
        entry = {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
            "annotations": {"readOnlyHint": not self.writes},
        }
        if self.writes:
            # Claude Code then asks the user before every call, in every permission mode.
            entry["_meta"] = {"anthropic/requiresUserInteraction": True}
        return entry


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
        """`connect()` returns the client for one call, so new credentials work without a restart."""
        self.info = {"name": name, "version": version}
        self.instructions = instructions
        self.tools = {tool.name: tool for tool in tools}
        self.connect = connect

    def call(self, name, arguments):
        """Run one tool. Return (text, is_error)."""
        tool = self.tools[name]
        try:
            return tool.handler(self.connect(), validate(tool.schema, arguments)), False
        except ToolError as error:
            return str(error), True
        except Exception as error:  # a bug in one tool must not stop the server
            # The message of the exception could quote the configuration, so only its place is shown.
            frame = traceback.extract_tb(error.__traceback__)[-1]
            place = f"{type(error).__name__} at {Path(frame.filename).name}:{frame.lineno}"
            print(f"{name} failed: {place}", file=sys.stderr, flush=True)
            text = f"Internal error in {name}: {place}."
            if tool.writes:
                text += " The change may have been saved. Check the current state before trying again."
            return text, True

    def answer(self, message):
        """The reply to one JSON-RPC message, or None for a notification."""
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            return _error(None, -32600, "Invalid request")
        if "id" not in message:
            return None
        method, request_id = message["method"], message["id"]
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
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
            if params.get("name") not in self.tools:
                return _error(request_id, -32602, "Unknown tool")
            text, failed = self.call(params["name"], params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": text}], "isError": failed}
        else:
            return _error(request_id, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def run(self):
        """Serve until stdin closes."""
        # Windows would otherwise use the ANSI code page and CRLF.
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                reply = self.answer(json.loads(line))
            except ValueError:
                reply = _error(None, -32700, "Parse error")
            if reply is not None:
                print(json.dumps(reply), flush=True)


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
