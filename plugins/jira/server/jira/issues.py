"""Read issues, search, comment and change the status."""

import re

from atlassian.errors import ToolError

from .api import API, SPRINT, confirmed, issue_fields, link, myself, same_user
from .sprints import parse_sprint
from .text import clip, label, person, table, to_markdown

RECENT_COMMENTS = 5
AGILE_NAME = re.compile(r"story\s*points?|flagged|\bteam\b", re.I)
AGILE_TYPE = "com.pyxis.greenhopper.jira:"
RANK_TYPE = "com.pyxis.greenhopper.jira:gh-lexo-rank"


def whoami(client, args):
    user = myself(client)
    return f"Signed in to {client.base_url} as {person(user)}, configured in {client.source}."


def get_issue(client, args):
    key = args["key"]
    data = client.get(*API, "issue", key, query={"fields": "*all", "expand": "names,schema"})
    fields = data.get("fields") or {}
    key = data.get("key") or key  # a moved issue answers under its new key

    def names(field):
        return ", ".join(label(item) for item in fields.get(field) or []) or "-"

    facts = [
        ("Type", label(fields.get("issuetype"))),
        ("Status", label(fields.get("status"))),
        ("Resolution", label(fields.get("resolution"))),
        ("Priority", label(fields.get("priority"))),
        ("Assignee", person(fields.get("assignee"))),
        ("Reporter", person(fields.get("reporter"))),
        ("Labels", names("labels")),
        ("Components", names("components")),
        ("Fix versions", names("fixVersions")),
        ("Due", fields.get("duedate") or "-"),
        ("Updated", str(fields.get("updated") or "-")[:16].replace("T", " ")),
        *_agile_facts(data),
    ]
    parts = [
        f"## {key}: {fields.get('summary') or '-'}",
        link(client, key),
        table(["Field", "Value"], [fact for fact in facts if fact[1] not in ("-", "(empty)")]),
    ]
    links = _links(fields)
    if links:
        parts += ["### Links", "\n".join(links)]
    parts += ["### Description", to_markdown(fields.get("description")) or "(empty)"]
    attachments = fields.get("attachment") or []
    if attachments:
        rows = [
            (a.get("filename"), f"{(a.get('size') or 0) / 1024:.0f} KB", str(a.get("created"))[:10])
            for a in attachments
        ]
        parts += [f"### Attachments ({len(rows)})", table(["File", "Size", "Added"], rows)]
    parts += _comments(fields, args.get("comments", "recent"))
    return "\n\n".join(parts)


def _agile_facts(data):
    """Sprint, epic, story points and the like. They are custom fields, found by type or name."""
    names, schema = data.get("names") or {}, data.get("schema") or {}
    facts = []
    for field_id, value in (data.get("fields") or {}).items():
        name = names.get(field_id, field_id)
        kind = (schema.get(field_id) or {}).get("custom") or ""
        wanted = kind.startswith(AGILE_TYPE) and kind != RANK_TYPE
        if not field_id.startswith("customfield_") or not (wanted or AGILE_NAME.search(name)):
            continue
        if kind == SPRINT:
            sprints = [parse_sprint(item) for item in value or []]
            value = [f"{sprint['name']} ({sprint['state']})" for sprint in sprints if sprint]
        facts.append((name, clip(label(value), 200)))
    return sorted(facts)


def _links(fields):
    def line(relation, issue):
        inner = issue.get("fields") or {}
        return f"- {relation} **{issue.get('key')}**: {inner.get('summary') or '-'} ({label(inner.get('status'))})"

    lines = []
    if fields.get("parent"):
        lines.append(line("parent", fields["parent"]))
    lines += [line("sub-task", issue) for issue in fields.get("subtasks") or []]
    for item in fields.get("issuelinks") or []:
        for side in ("outward", "inward"):
            if item.get(f"{side}Issue"):
                lines.append(line((item.get("type") or {}).get(side) or "linked to", item[f"{side}Issue"]))
    return lines


def _comments(fields, mode):
    comments = (fields.get("comment") or {}).get("comments") or []
    if not comments:
        return ["### Comments", "None."]
    shown = comments if mode == "all" else comments[-RECENT_COMMENTS:]
    parts = [f"### Comments ({len(comments)})"]
    if len(shown) < len(comments):
        parts.append(f"The last {len(shown)} are shown. Pass comments=all to read the earlier ones too.")
    for comment in shown:
        when = str(comment.get("created") or "")[:16].replace("T", " ")
        parts.append(f"**{person(comment.get('author'))}**, {when}, id {comment.get('id')}:")
        parts.append(to_markdown(comment.get("body")) or "(empty)")
    return parts


def search(client, args):
    start, limit = args.get("start_at", 0), args.get("max_results", 25)
    query = {
        "jql": args["jql"],
        "startAt": start,
        "maxResults": limit,
        "fields": "summary,status,assignee,issuetype,priority,updated",
    }
    data = client.get(*API, "search", query=query)
    issues, total = data.get("issues") or [], data.get("total", 0)
    if not issues:
        return f"No issues. The search matches {total} in total."
    rows = []
    for issue in issues:
        fields = issue.get("fields") or {}
        rows.append(
            [
                issue.get("key"),
                label(fields.get("issuetype")),
                label(fields.get("status")),
                label(fields.get("priority")),
                person(fields.get("assignee")),
                str(fields.get("updated"))[:10],
                fields.get("summary") or "-",
            ]
        )
    end = start + len(issues)
    text = f"Issues {start + 1} to {end} of {total}.\n\n"
    text += table(["Key", "Type", "Status", "Priority", "Assignee", "Updated", "Summary"], rows)
    if end < total:
        text += f"\n\n{total - end} more: narrow the query, or pass start_at={end}."
    return text


def _transitions(client, key):
    data = client.get(*API, "issue", key, "transitions", query={"expand": "transitions.fields"})
    return data.get("transitions") or []


def _needed_fields(transition):
    """Required fields of the transition screen that Jira does not fill itself."""
    fields = (transition.get("fields") or {}).items()
    return [f.get("name") or i for i, f in fields if f.get("required") and not f.get("hasDefaultValue")]


def list_transitions(client, args):
    found = _transitions(client, args["key"])
    if not found:
        return f"This account cannot change the status of {args['key']}."
    rows = [
        (t.get("id"), t.get("name"), label(t.get("to")), ", ".join(_needed_fields(t)) or "-") for t in found
    ]
    return table(["Id", "Transition", "New status", "Required fields"], rows)


def transition_issue(client, args):
    key, wanted = args["key"], args["transition_id"]
    before = issue_fields(client, key, "status")
    found = _transitions(client, key)
    transition = next((t for t in found if str(t.get("id")) == wanted), None)
    if not transition:
        known = ", ".join(f"{t.get('id')} ({t.get('name')})" for t in found) or "none"
        raise ToolError(f"{key} has no transition {wanted} now. Available: {known}.")
    needed = _needed_fields(transition)
    if needed:
        raise ToolError(
            f"The transition {transition.get('name')} needs {', '.join(needed)}, which this tool cannot set. "
            "Ask the user to make it in Jira. Nothing was changed."
        )
    body = {"transition": {"id": wanted}}
    if args.get("comment"):
        body["update"] = {"comment": [{"add": {"body": args["comment"]}}]}
    client.post(*API, "issue", key, "transitions", body=body)
    target = transition.get("to") or {}

    def checks(after):
        now = after.get("status") or {}
        ok = now.get("id") == target.get("id") and now.get("name") == target.get("name")
        return [("Status", label(before.get("status")), label(now), label(target), ok)]

    return confirmed(
        client, key, f"Changed the status of {key}.", "transition_issue",
        lambda: issue_fields(client, key, "status"), checks,
    )


def add_comment(client, args):
    key = args["key"]
    comment = client.post(*API, "issue", key, "comment", body={"body": args["body"]})
    if not comment.get("id"):
        raise ToolError(f"Jira did not return the id of the comment. Check {key} before trying again.")
    return f"Added comment {comment['id']} to {key}.\n{link(client, key)}"


def edit_comment(client, args):
    key, comment_id, body = args["key"], args["comment_id"], args["body"].strip()
    where = (*API, "issue", key, "comment", comment_id)
    current, me = client.get(*where), myself(client)

    def plain(text):
        return str(text or "").replace("\r\n", "\n").strip()

    if not same_user(current.get("author"), me["name"]):
        raise ToolError(
            f"Comment {comment_id} was written by {person(current.get('author'))}, not by {person(me)}. "
            "Only your own comments can be changed. Nothing was sent."
        )
    if plain(current.get("body")) == plain(body):
        return f"No change: comment {comment_id} already has this text. Nothing was sent."
    client.put(*where, body={"body": body})

    def checks(after):
        now = after.get("body")
        return [(f"Comment {comment_id}", clip(current.get("body")), clip(now), clip(body), plain(now) == plain(body))]

    return confirmed(
        client, key, f"Changed a comment on {key}.", "edit_comment", lambda: client.get(*where), checks
    )
