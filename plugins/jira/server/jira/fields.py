"""Turn values given by name into what Jira accepts, using the screen Jira describes.

Nothing is guessed: an unknown field, a value outside the allowed ones or a field type that is
not supported is an error that lists what is possible.
"""

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from atlassian.errors import ToolError

from .api import SPRINT
from .text import clip, label

EPIC_LINK = "com.pyxis.greenhopper.jira:gh-epic-link"
CHOICES = ("option", "priority", "component", "version", "securitylevel")
SHOWN = 25
OTHER_TOOLS = {"assignee": "assign_issue", "status": "transition_issue", "sprint": "move_to_sprint"}


def same_name(a, b):
    return " ".join(str(a).split()).casefold() == " ".join(str(b).split()).casefold()


@dataclass(frozen=True)
class Value:
    """`plain` goes into a preview and can be resolved again; `payload` is what Jira takes."""

    plain: Any
    payload: Any
    label: str


@dataclass(frozen=True)
class Field:
    id: str
    name: str
    schema: dict
    required: bool
    has_default: bool
    operations: tuple
    allowed: tuple

    @classmethod
    def parse(cls, field_id, meta):
        allowed = [v for v in meta.get("allowedValues") or [] if v.get("id") and not v.get("disabled")]
        return cls(
            id=field_id,
            name=meta.get("name") or field_id,
            schema=meta.get("schema") or {},
            required=bool(meta.get("required")),
            has_default=bool(meta.get("hasDefaultValue")),
            operations=tuple(meta.get("operations") or ()),
            allowed=tuple(allowed),
        )

    @property
    def title(self):
        return self.name if self.name == self.id else f"{self.name} ({self.id})"

    @property
    def kind(self):
        """The type of one value: for a list, the type of its items."""
        if self.schema.get("custom") == EPIC_LINK:
            return "issuelink"
        return self.schema.get("items") if self.is_list else self.schema.get("type")

    @property
    def is_list(self):
        return self.schema.get("type") == "array"

    @property
    def type_text(self):
        return f"list of {self.kind}" if self.is_list else str(self.kind)

    @property
    def problem(self):
        """Why this field cannot be set here, or None."""
        if self.schema.get("custom") == SPRINT:
            return "use move_to_sprint"
        if "set" not in self.operations:
            return "Jira does not allow setting it on this screen"
        if self.kind not in (*CHOICES, "string", "number", "date", "user", "issuelink"):
            return f"the type {self.type_text} is not supported; set it in Jira"
        if any(option.get("children") for option in self.allowed):
            return "it has dependent options, which are not supported; set it in Jira"
        return None

    def options_text(self):
        shown = ", ".join(f"{label(option)} ({option['id']})" for option in self.allowed[:SHOWN])
        more = len(self.allowed) - SHOWN
        return f"{shown} and {more} more" if more > 0 else shown

    def resolve(self, value, clearable):
        if self.problem:
            raise ToolError(f"{self.title}: {self.problem}.")
        if value is None or value in ("", []):
            if not clearable:
                raise ToolError(f"{self.title} needs a value.")
            if self.required:
                raise ToolError(f"{self.title} is required and cannot be cleared.")
            return Value(None, [] if self.is_list else None, "(empty)")
        if not self.is_list:
            return self._one(value)
        found = {}
        for item in value if isinstance(value, list) else [value]:
            one = self._one(item)
            found.setdefault(one.plain, one)
        return Value(
            list(found), [one.payload for one in found.values()], ", ".join(one.label for one in found.values())
        )

    def _one(self, value):
        kind = self.kind
        if kind in CHOICES:
            return self._choice(value)
        if kind == "number":
            return self._number(value)
        if not isinstance(value, str) or not value.strip():
            raise ToolError(f"{self.title} takes text, not {clip(repr(value))}.")
        if kind == "string":
            if self._is_labels and any(char.isspace() for char in value):
                raise ToolError(f"{self.title}: a label cannot contain spaces ({clip(repr(value))}).")
            return Value(value, value, value)
        value = value.strip()
        if kind == "date":
            try:
                datetime.strptime(value, "%Y-%m-%d")
            except ValueError as error:
                raise ToolError(f"{self.title} takes a date as YYYY-MM-DD, not {clip(repr(value))}.") from error
            return Value(value, value, value)
        if kind == "issuelink" and self.schema.get("custom") != EPIC_LINK:
            return Value(value, {"key": value}, value)
        if kind == "user":
            return Value(value, {"name": value}, value)
        return Value(value, value, value)

    @property
    def _is_labels(self):
        return self.schema.get("system") == "labels" or str(self.schema.get("custom")).endswith(":labels")

    def _choice(self, value):
        found = [option for option in self.allowed if option["id"] == str(value)]
        found = found or [option for option in self.allowed if same_name(label(option), value)]
        if len(found) == 1:
            option = found[0]
            return Value(option["id"], {"id": option["id"]}, label(option))
        problem = "matches several values, so use the id" if found else "is not an allowed value"
        raise ToolError(
            f"{self.title}: {clip(repr(value))} {problem}. Allowed: {self.options_text() or 'none'}."
        )

    def _number(self, value):
        try:
            number = float("nan") if isinstance(value, bool) else float(value)
        except (TypeError, ValueError):
            number = float("nan")
        if not math.isfinite(number):
            raise ToolError(f"{self.title} takes a number, not {clip(repr(value))}.")
        number = int(number) if number.is_integer() else number
        return Value(number, number, str(number))

    def plain(self, current):
        """The value of this field in an issue, in a form equal to Value.plain when it is the same."""
        if current is None or current in ("", []):
            return None
        if self.is_list:
            return frozenset(self._plain_one(item) for item in current)
        return self._plain_one(current)

    def _plain_one(self, item):
        if isinstance(item, dict):
            key = {"user": "name", "issuelink": "key"}.get(self.kind, "id")
            item = item.get(key)
            return item.casefold() if self.kind == "user" and item else item
        return item.replace("\r\n", "\n") if isinstance(item, str) else item

    def holds(self, current, value):
        """Whether `current`, as Jira returns it, is the resolved `value`."""
        wanted = value.plain
        if self.is_list:
            wanted = None if wanted is None else frozenset(wanted)
        elif isinstance(wanted, str):
            wanted = wanted.replace("\r\n", "\n")
            wanted = wanted.casefold() if self.kind == "user" else wanted
        return self.plain(current) == wanted


class Screen:
    """The fields of a create or edit screen."""

    def __init__(self, fields, fixed=()):
        self.fields = [field for field in fields if field.id not in fixed]

    def find(self, name):
        """The field with this id or name, or None. An id wins over a name."""
        by_id = [field for field in self.fields if field.id.casefold() == str(name).strip().casefold()]
        found = by_id or [field for field in self.fields if same_name(field.name, name)]
        if len(found) > 1:
            ids = ", ".join(field.id for field in found)
            raise ToolError(f"Several fields are called {name!r}: {ids}. Use the id.")
        return found[0] if found else None

    def resolve(self, values, editing=False):
        """[(Field, Value)] in the order of the screen."""
        chosen = {}
        for name, raw in values.items():
            field = self.find(name)
            tool = OTHER_TOOLS.get((field.id if field else str(name)).strip().casefold())
            if editing and tool:
                raise ToolError(f"{name} is not changed by an edit: use {tool}.")
            if not field:
                known = ", ".join(field.title for field in self.fields if not field.problem)
                raise ToolError(f"There is no field {name!r} on this screen. Fields: {known}.")
            if field.id in chosen:
                raise ToolError(f"{field.title} is given twice.")
            chosen[field.id] = field.resolve(raw, clearable=editing)
        return [(field, chosen[field.id]) for field in self.fields if field.id in chosen]
