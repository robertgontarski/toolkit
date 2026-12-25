"""Says when the conversation has become so long that a fresh one would do better.

A long conversation costs more with every request, and when Claude Code compacts it, details get lost. A recap that is
written before that point keeps them. The warning comes once, and again after every further 50,000 tokens.

Needs Python 3.9 and only the standard library.
"""

import json
import os
import re

import common

STEP = 50_000  # tokens between two warnings
SHARE = 60  # percent of the size at which Claude Code compacts the conversation
DEFAULT = 600_000  # tokens, when the window is not known
AUTO = 400_000  # where Claude Code compacts models with a window of 1M tokens, unless the user chose another size
FIRST, MOST = 1 << 19, 1 << 23  # bytes to read from the end of the transcript


def react(event):
    session, folder = common.session_of(event), common.data_folder("context")
    if common.is_off("context") or event.get("agent_id") or not session or not folder:
        return None
    size = size_of(event.get("transcript_path") or "")
    if size is None:
        return None
    file = os.path.join(folder, f"{session}.json")
    before = common.load(file, {})
    window, warned = (before[name] if isinstance(before.get(name), int) else 0 for name in ("window", "warned"))
    window = window_of(event) or window  # the event of a new prompt does not name it
    limit = tokens(os.environ.get("TOOLKIT_CONTEXT_LIMIT")) or window * SHARE // 100 or DEFAULT
    if size < warned - STEP:  # compacted since then
        warned = 0
    # Measured from the last warning and not from the limit, which moves when the user changes the model
    warns = size >= max(limit, warned + STEP if warned else 0)
    if warns and loop_runs(session):  # a /clear would end it, so the warning waits until then
        return None
    now = {"window": window, "warned": size if warns else warned}
    if now != before:
        common.save(file, now)
    if not before:
        common.remove_old(folder, ".json", 30)
    if not warns:
        return None
    said = {
        "message": f"This conversation holds {size // 1000}k tokens. Finish the current step, then use /toolkit:recap "
        "and /clear to go on in a fresh one."
    }
    if event.get("hook_event_name") == "UserPromptSubmit":  # at the end of a turn it would start another one
        said["context"] = (
            f"This conversation holds {size // 1000}k tokens. Say in one line that /toolkit:recap and then /clear "
            "would let the user go on in a fresh one, then do what they asked for. When to stop is their decision."
        )
    return said


def loop_runs(session):
    import loop  # late, because hardly any turn needs it

    return loop.running(session)


def size_of(path):
    """Return the tokens of the last request of the main conversation, or None. Reads only the end of the file."""
    if not os.path.isfile(path):
        return None
    with open(path, "rb") as file:
        length, part = file.seek(0, os.SEEK_END), FIRST
        while True:
            file.seek(max(0, length - part))
            lines = file.read(part).split(b"\n")
            if part < length:
                del lines[0]  # most likely not a whole line
            for line in reversed(lines):
                size = size_in(line)
                if size is not None:
                    return size
            if part >= min(length, MOST):
                return None
            part *= 4


def size_in(line):
    if b'"usage"' not in line and b'"compact_boundary"' not in line:
        return None
    try:
        row = json.loads(line)
    except ValueError:  # the last line can be half written
        return None
    if not isinstance(row, dict) or row.get("isSidechain"):
        return None
    if row.get("type") == "system" and row.get("subtype") == "compact_boundary":
        return (row.get("compactMetadata") or {}).get("postTokens") or 0
    usage = (row.get("message") or {}).get("usage") if row.get("type") == "assistant" else None
    names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum((usage or {}).get(name) or 0 for name in names) or None  # a message of Claude Code itself has none


def window_of(event):
    """Return at how many tokens Claude Code compacts this conversation, or 0 if the event does not name the window."""
    whole = (event.get("context_window") or {}).get("context_window_size")
    if not whole:
        return 0
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    settings = common.load(os.path.join(config, "settings.json"), {})
    models, model = settings.get("modelSettings"), (event.get("model") or "").partition("[")[0]
    own = models.get(model) if isinstance(models, dict) else None
    chosen = (
        os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"),
        own.get("autoCompactWindow") if isinstance(own, dict) else None,
        settings.get("autoCompactWindow"),
    )
    return min(whole, next(filter(None, map(tokens, chosen)), AUTO))


def tokens(value):
    """Read 300000, "300k", "1M" or "auto". Anything else is 0."""
    if value == "auto":
        return AUTO
    found = re.fullmatch(r"([0-9]{1,9})([km]?)", str(value).strip().lower())
    return int(found[1]) * {"": 1, "k": 1000, "m": 1_000_000}[found[2]] if found else 0
