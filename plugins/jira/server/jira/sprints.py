"""Find sprints and move an issue to one."""

import re

from atlassian.errors import ToolError

from .api import AGILE, API, SPRINT, confirmed, issue_fields, pages
from .text import arguments_block, clip, table

OPEN = ("active", "future")
# Older versions return a sprint as the text "...Sprint@1f[id=7,state=ACTIVE,name=Sprint 7,startDate=...]".
# A name can contain commas and brackets, so it ends only at the next known property.
SPRINT_NAME = re.compile(
    r"[\[,]name=(.*?)(?:,(?:id|rapidViewId|state|goal|startDate|endDate|completeDate|activatedDate|sequence"
    r"|synced|autoStartStop|incompleteIssuesDestinationId)=|\]$)",
    re.S,
)
_sprint_fields = {}


def parse_sprint(value):
    """{id, name, state} of one value of the Sprint field, or None."""
    if isinstance(value, str):
        number, state = re.search(r"[\[,]id=(\d+)", value), re.search(r"[\[,]state=(\w+)", value)
        name = SPRINT_NAME.search(value)
        value = {"id": number and number[1], "state": state and state[1], "name": name and name[1]}
    if not isinstance(value, dict) or not value.get("id") or not value.get("state"):
        return None
    sprint_id = int(value["id"])
    return {**value, "id": sprint_id, "state": value["state"].lower(), "name": value.get("name") or f"{sprint_id}"}


def describe(sprint):
    return f"{sprint['name']} (id {sprint['id']}, {sprint['state']})"


def _describe_all(sprints):
    return ", ".join(describe(sprint) for sprint in sprints) or "(none)"


def _sprint_field(client):
    """The id of the Sprint field. It differs between servers and never changes on one."""
    if client.base_url not in _sprint_fields:
        for field in client.get(*API, "field"):
            if (field.get("schema") or {}).get("custom") == SPRINT:
                _sprint_fields[client.base_url] = field["id"]
                break
        else:
            raise ToolError("This Jira has no Sprint field.")
    return _sprint_fields[client.base_url]


def _open_sprints(client, key):
    """(summary, active and future sprints) of an issue."""
    field = _sprint_field(client)
    fields = issue_fields(client, key, field)
    sprints = [parse_sprint(value) for value in fields.get(field) or []]
    return fields.get("summary"), [s for s in sprints if s and s["state"] in OPEN]


def _sprint(client, sprint_id):
    sprint = parse_sprint(client.get(*AGILE, "sprint", sprint_id))
    if not sprint or sprint["id"] != sprint_id:
        raise ToolError(f"Jira did not return sprint {sprint_id}.")
    if sprint["state"] not in OPEN:
        raise ToolError(f"{describe(sprint)} is closed. Only active and future sprints can take issues.")
    return sprint


def list_sprints(client, args):
    project = args["project"]
    if "board_id" in args:  # possibly a board of another project, which can hold these issues too
        boards = [client.get(*AGILE, "board", args["board_id"])]
        if boards[0].get("type") != "scrum":
            raise ToolError(f"Board {args['board_id']} is not a Scrum board, so it has no sprints.")
    else:
        boards = pages(client, *AGILE, "board", query={"projectKeyOrId": project, "type": "scrum"})
    if not boards:
        return (
            f"This account sees no Scrum board of {project}. Its issues can still be in sprints of another "
            "board. Ask the user for the id of the board or of the sprint, if there should be one."
        )
    if len(boards) > 1:
        rows = [(board.get("id"), board.get("name")) for board in boards]
        return (
            f"{project} has several Scrum boards. Ask the user which one, then pass its board_id.\n\n"
            + table(["Board id", "Name"], rows)
        )
    board = boards[0]
    found = pages(client, *AGILE, "board", board["id"], "sprint", query={"state": ",".join(OPEN)})
    sprints = sorted(filter(None, map(parse_sprint, found)), key=lambda s: s["state"] != "active")
    if not sprints:
        return f"Board {board.get('name')} has no active or future sprint."
    rows = [
        (s["id"], s["name"], s["state"], *(str(s.get(day) or "-")[:10] for day in ("startDate", "endDate")))
        for s in sprints
    ]
    return f"Board {board.get('name')} ({board['id']}):\n\n" + table(
        ["Sprint id", "Name", "State", "Start", "End"], rows
    )


def preview_move_to_sprint(client, args):
    key = args["key"]
    target = _sprint(client, args["sprint_id"])
    summary, current = _open_sprints(client, key)
    head = f"## Move {key}: {clip(summary)}\n\n"
    if any(sprint["id"] == target["id"] for sprint in current):
        return f"{head}No change: it is already in {describe(target)}. There is nothing to write."
    text = head + table(["Field", "Before", "After"], [("Sprint", _describe_all(current), describe(target))])
    if target["state"] == "active":
        text += "\n\nWARNING: this sprint has already started. Moving the issue changes work in progress."
    return f"{text}\n\n{arguments_block('move_to_sprint', {'key': key, 'sprint_id': target['id']})}"


def move_to_sprint(client, args):
    key = args["key"]
    target = _sprint(client, args["sprint_id"])
    _, before = _open_sprints(client, key)
    if any(sprint["id"] == target["id"] for sprint in before):
        return f"No change: {key} is already in {describe(target)}. Nothing was sent."
    try:
        client.post(*AGILE, "sprint", target["id"], "issue", body={"issues": [key]})
    except ToolError as error:
        if error.status == 403:
            raise ToolError(f"{error} Moving needs the Schedule Issues permission.", 403) from error
        raise

    def checks(after):
        ok = any(sprint["id"] == target["id"] for sprint in after[1])
        return [("Sprint", _describe_all(before), _describe_all(after[1]), describe(target), ok)]

    return confirmed(
        client, key, f"Moved {key}.", "move_to_sprint", lambda: _open_sprints(client, key), checks
    )
