"""Read and add your own worklogs."""

from collections import defaultdict
from datetime import datetime, timedelta

from atlassian.errors import ToolError

from .api import API, link, myself, same_user
from .text import clip, table

MAX_ISSUES = 200


def _date(text, name):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as error:
        raise ToolError(f"{name} is not a real date: {text}.") from error


def _duration(minutes):
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _own_entries(client, key, login, first, last):
    """My worklogs on one issue between two days, in the time zone of this computer."""
    entries = []
    for entry in client.get(*API, "issue", key, "worklog").get("worklogs") or []:
        if not same_user(entry.get("author"), login):
            continue
        started = datetime.strptime(entry["started"], "%Y-%m-%dT%H:%M:%S.%f%z").astimezone()
        if first <= started.date() <= last:
            minutes = round((entry.get("timeSpentSeconds") or 0) / 60)
            entries.append((started, key, minutes, entry.get("id"), entry.get("comment") or ""))
    return entries


def get_worklogs(client, args):
    first = _date(args["from"], "from")
    last = _date(args.get("to", args["from"]), "to")
    if last < first:
        raise ToolError("The range ends before it starts.")
    login = myself(client)["name"]
    # Jira compares days in the time zone of the account, so the search is one day wider on each side.
    since, until = first - timedelta(days=1), last + timedelta(days=1)
    jql = f'worklogAuthor = currentUser() AND worklogDate >= "{since}" AND worklogDate <= "{until}"'
    try:
        data = client.get(*API, "search", query={"jql": jql, "fields": "key", "maxResults": MAX_ISSUES})
    except ToolError as error:
        if error.status == 400:
            raise ToolError(
                "Jira does not let this account search worklogs. Time tracking may be turned off, or the "
                f"account may lack the permission to work on issues. {error}",
                400,
            ) from error
        raise
    issues, entries = data.get("issues") or [], []
    for issue in issues:
        entries += _own_entries(client, issue["key"], login, first, last)
    if not entries:
        text = f"Nothing logged from {first} to {last}."
    else:
        per_day = defaultdict(int)
        for started, _, minutes, _, _ in entries:
            per_day[started.date()] += minutes
        days = [(day, _duration(minutes)) for day, minutes in sorted(per_day.items())]
        rows = [
            (f"{started:%Y-%m-%d %H:%M}", key, _duration(minutes), entry_id, clip(comment) or "-")
            for started, key, minutes, entry_id, comment in sorted(entries, key=lambda e: e[:2])
        ]
        text = "\n\n".join(
            [
                f"Logged from {first} to {last}: {_duration(sum(per_day.values()))}.",
                table(["Day", "Time"], days),
                table(["Start", "Issue", "Time", "Id", "Comment"], rows),
            ]
        )
    if data.get("total", 0) > len(issues):
        text += f"\n\nINCOMPLETE: only {len(issues)} of {data['total']} issues were read. Use a shorter range."
    return text


def add_worklog(client, args):
    key, minutes = args["key"], args["minutes"]
    day = _date(args["date"], "date")
    hour, minute = map(int, args["start_time"].split(":"))
    start = datetime(day.year, day.month, day.day, hour, minute)
    if start + timedelta(minutes=minutes) > datetime.now():
        raise ToolError("This entry ends in the future. Only time that has passed can be logged.")
    if not args.get("allow_duplicate"):
        entries = _own_entries(client, key, myself(client)["name"], day, day)
        same = next((entry for entry in entries if entry[2] == minutes), None)
        if same:
            raise ToolError(
                f"You already logged {_duration(minutes)} on {key} on {day} (worklog {same[3]}). Nothing was "
                "sent. If this is separate work, ask the user and pass allow_duplicate=true."
            )
    body = {
        "started": start.astimezone().strftime("%Y-%m-%dT%H:%M:%S.000%z"),
        "timeSpentSeconds": minutes * 60,
        "comment": args.get("comment", ""),
    }
    entry = client.post(*API, "issue", key, "worklog", body=body)
    if not entry.get("id"):
        raise ToolError(f"Jira did not return the id of the worklog. Check {key} before trying again.")
    return f"Logged {_duration(minutes)} on {key}, {start:%Y-%m-%d %H:%M} (worklog {entry['id']}).\n{link(client, key)}"
