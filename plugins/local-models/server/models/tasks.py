"""Tasks: Markdown files with the rules for one kind of work, the included ones and those of the user.

Nothing is found in a project by itself, because a cloned repository could then replace a task of the user without a
word. A team names its folder in a file of `--config`.
"""

import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import within
from .errors import ToolError

INCLUDED = Path(__file__).resolve().parent.parent / "tasks"
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FIELDS = ("description", "model", "temperature", "max_tokens", "output")


@dataclass(frozen=True)
class Task:
    """`temperature` and `max_tokens` are None and `model` is empty when the task leaves them to the model."""

    name: str
    path: Path
    source: str  # "--config", "yours" or "included"
    rules: str
    description: str = ""
    model: str = ""
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    output: str = "answer"  # or "file"


def find(name, settings):
    """The task of this name from the first folder that has one."""
    if not NAME.fullmatch(name):
        raise ToolError(f"A task name is in kebab case, such as second-opinion, not {name[:80]!r}.")
    for source, folder, bound in _places(settings):
        path = folder / f"{name}.md"
        if os.path.lexists(path):
            real = Path(os.path.realpath(path))
            if bound and not within(real, folder):
                raise ToolError(f"The task {path} is a link that leaves its folder, so it is not read.")
            if bound and real.suffix != ".md":  # such as the .env that lies in the same folder
                raise ToolError(f"The task {path} is a link to what is not a Markdown file, so it is not read.")
            return _parse(name, path, real, source)
    raise ToolError(f"There is no task named {name!r}. Tasks: {', '.join(_names(settings))}.")


def listed(settings):
    """Every task by name, each from the folder that wins."""
    return [find(name, settings) for name in _names(settings)]


def _places(settings):
    """(source, folder, whether a file has to stay in it) in the order of the search."""
    places = []
    if settings.task_folder:
        # A folder of a project can hold a link to any file of the user
        places.append(("--config", settings.task_folder, not within(settings.task_folder, settings.user_folder)))
    return places + [("yours", settings.user_folder / "tasks", False), ("included", INCLUDED, False)]


def _names(settings):
    found = {path.stem for _, folder, _ in _places(settings) for path in folder.glob("*.md")}
    return sorted(name for name in found if NAME.fullmatch(name))


def _parse(name, path, real, source):
    try:
        lines = real.read_text(encoding="utf-8-sig").split("\n")
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"Cannot read the task {path}: {type(error).__name__}.") from None
    header = {}
    if lines[0].rstrip() == "---":
        end = next((number for number, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), None)
        if end is None:
            raise ToolError(f"{path}: the header starts with --- and needs a second --- line at its end.")
        header = _header(lines[1:end], path)
        lines = lines[end + 1 :]
    return Task(name=name, path=path, source=source, rules="\n".join(lines).strip(), **header)


def _header(lines, path):
    """The fields of the `key: value` lines. An empty value counts as not set."""
    fields = {}
    for line in filter(str.strip, lines):
        key, colon, value = (part.strip() for part in line.partition(":"))
        if not colon:
            raise ToolError(f"{path}: a line of the header must read `key: value`, not {line.strip()[:80]!r}.")
        if key not in FIELDS:
            raise ToolError(f"{path}: unknown {key[:80]}. Known: {', '.join(FIELDS)}.")
        if key in fields:
            raise ToolError(f"{path}: {key} stands there twice.")
        fields[key] = value
    fields = {key: value for key, value in fields.items() if value}
    if "temperature" in fields:
        try:
            fields["temperature"] = float(fields["temperature"])
        except ValueError:
            fields["temperature"] = -1.0
        if not (math.isfinite(fields["temperature"]) and fields["temperature"] >= 0):
            raise ToolError(f"{path}: temperature must be a number of 0 or more.")
    if "max_tokens" in fields:
        if not re.fullmatch(r"[1-9][0-9]{0,8}", fields["max_tokens"]):
            raise ToolError(f"{path}: max_tokens must be a whole number above 0.")
        fields["max_tokens"] = int(fields["max_tokens"])
    if fields.get("output", "answer") not in ("answer", "file"):
        raise ToolError(f"{path}: output must be answer or file.")
    return fields
