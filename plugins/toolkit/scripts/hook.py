#!/usr/bin/env python3
"""The one entry point of all hooks of this plugin: it reads an event from stdin and asks the modules it concerns.

A module offers one or both of these. Each returns None when it has nothing to say.
  judge(event)  for PreToolUse: a list of (decision, reason) with "deny", "ask" or "allow"
  react(event)  for every other event: {"context": what Claude reads, "message": what the user sees,
                "output": what replaces the result of a tool after PostToolUse}

The strongest decision wins, deny before ask before allow, with the reasons of that decision. An error in one module
does not silence the others, but it takes back an allow, because something was not checked. If nothing else was decided,
the hook then exits with 1, which Claude Code reports without blocking anything. The hooks protect against mistakes and
are not a security boundary.

After an answered dialog such an error also reaches the user when another module has something to say: with something to
print the hook ends with 0, and the user would be asked about the same again without knowing why.

Needs Python 3.9 and only the standard library.
"""

import importlib
import json
import os
import sys
import time

EDITS = ("Edit", "Write", "NotebookEdit")
SHELLS = ("Bash", "Monitor")
KEEPS_NOTES = ("loop", "reviews")  # what they write down before a command matters only when it can run


def concerned(event):
    """Return the names of the modules that look at this event. What a session rarely needs is not even imported."""
    name, tool = event.get("hook_event_name"), event.get("tool_name") or ""
    if name == "PreToolUse":
        if tool in SHELLS:
            return ["git_guard", "command_guard", "approvals", "loop"]
        if tool in EDITS:
            path = (event.get("tool_input") or {}).get("file_path")
            return ["edit_guard", "reviews"] if isinstance(path, str) and path.endswith(".md") else ["edit_guard"]
        if tool == "AskUserQuestion":
            return ["approvals"]
        if tool in ("Workflow", "Skill", "Agent"):
            return ["reviews"]
        return ["ide_guard", "loop"] if tool.startswith("mcp__") else []  # `loop` asks `reviews`
    if name == "PostToolUse":
        if tool == "AskUserQuestion":
            return ["approvals", "answered"]
        if tool in EDITS:
            return ["reviews", "format_check"]
        return ["reviews"] if tool == "SubagentHandback" or tool.startswith("mcp__") else []
    if name == "PostToolUseFailure":
        return ["approvals"] if tool == "Bash" else []
    return {
        "UserPromptExpansion": ["reviews"],
        "UserPromptSubmit": ["context_watch"],
        "SubagentStop": ["loop", "reviews"],
        "Stop": ["loop", "reviews", "context_watch", "history"],
        "SessionStart": ["session", "loop", "reviews", "history"],
        "SessionEnd": ["reviews", "history"],
        "Interrupt": ["loop"],
    }.get(name, [])


def answer(event):
    """Return what to print, or None, and the errors of the modules."""
    before = event.get("hook_event_name") == "PreToolUse"
    given, errors = [], []
    for name in concerned(event):
        if before and name in KEEPS_NOTES and any(decision == "deny" for decision, _ in given):
            continue
        if before:  # nothing runs then, so a yes is not used up
            event["denied"] = any(decision == "deny" for decision, _ in given)
        try:
            module = importlib.import_module(name)
            result = module.judge(event) if before else module.react(event)
        except Exception as error:  # a hook must never stop the work because of its own fault
            errors.append(f"{name}: {type(error).__name__}: {error}")
            continue
        if result:
            given += result if before else [result]
    if before and errors:
        given = [(decision, reason) for decision, reason in given if decision != "allow"]
    elif given and (event.get("hook_event_name"), event.get("tool_name")) == ("PostToolUse", "AskUserQuestion"):
        given += [{"message": f"toolkit hook: {error}"} for error in errors]
    return (decide(given) if before else tell(event, given)), errors


def decide(decisions):
    for strongest in ("deny", "ask", "allow"):
        reasons = [reason for decision, reason in decisions if decision == strongest]
        if reasons:
            output = {"hookEventName": "PreToolUse", "permissionDecision": strongest}
            text = " ".join(dict.fromkeys(reason for reason in reasons if reason))
            return {"hookSpecificOutput": {**output, "permissionDecisionReason": text} if text else output}
    return None


def tell(event, results):
    output, specific = {}, {}
    context = "\n\n".join(result["context"] for result in results if result.get("context"))
    if context:
        specific["additionalContext"] = context
    for result in results:
        if "output" in result:  # only one module changes the result of a tool
            specific["updatedToolOutput"] = result["output"]
    if specific:
        output["hookSpecificOutput"] = {"hookEventName": event["hook_event_name"], **specific}
    message = "\n".join(result["message"] for result in results if result.get("message"))
    if message:
        output["systemMessage"] = message
    return output or None


def main():
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    if data:
        # To compile the modules takes longer than most checks, so Python keeps the result. `-B` in hooks.json protects
        # the directory of the plugin from that.
        sys.dont_write_bytecode, sys.pycache_prefix = False, os.path.join(data, "pycache")
    try:
        import common

        common.until = time.monotonic() + common.TIME_LIMIT
        event = json.load(sys.stdin.buffer)  # as bytes, because the locale may not be UTF-8
        output, errors = answer(event)
        if data and event.get("hook_event_name") == "SessionStart":
            common.remove_old(sys.pycache_prefix, ".pyc", 30)  # every version of the plugin has its own
    except Exception as error:
        output, errors = None, [f"{type(error).__name__}: {error}"]
    if output:
        print(json.dumps(output))
    for error in errors:
        print(f"toolkit hook: {error}", file=sys.stderr)
    return 1 if errors and not output else 0


if __name__ == "__main__":
    sys.exit(main())
