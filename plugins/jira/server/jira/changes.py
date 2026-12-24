"""Create and edit issues. A preview and its write resolve the same arguments in the same way."""

from atlassian.config import config_dir, read_json_file
from atlassian.errors import ToolError

from .api import API, confirmed, issue_fields, link, myself, pages
from .fields import Field, Screen, same_name
from .text import arguments_block, clip, fence, is_long, label, table

DEFAULTS = "jira-defaults.json"


# Create


def _issue_types(client, project):
    try:
        return pages(client, *API, "issue", "createmeta", project, "issuetypes")
    except ToolError as error:
        if error.status == 404:
            raise ToolError(
                f"Cannot read the issue types of {project}. The project does not exist, the account cannot "
                "create issues in it, or this Jira is older than 8.4.",
                404,
            ) from error
        raise


def _create_screen(client, project, wanted):
    """(issue type, Screen)"""
    types = _issue_types(client, project)
    found = [t for t in types if str(t.get("id")) == wanted] or [
        t for t in types if same_name(t.get("name"), wanted)
    ]
    if len(found) != 1:
        known = ", ".join(f"{t.get('name')} ({t.get('id')})" for t in types)
        raise ToolError(f"{wanted!r} does not name one issue type of {project}. Available: {known}.")
    metas = pages(client, *API, "issue", "createmeta", project, "issuetypes", found[0]["id"])
    fields = [Field.parse(meta["fieldId"], meta) for meta in metas if meta.get("fieldId")]
    return found[0], Screen(fields, fixed=("project", "issuetype"))


def get_create_fields(client, args):
    project = args["project"]
    if "issue_type" not in args:
        types = _issue_types(client, project)
        rows = [(t.get("name"), t.get("id"), "yes" if t.get("subtask") else "no") for t in types]
        return f"Issue types of {project}:\n\n" + table(["Name", "Id", "Sub-task"], rows)
    kind, screen = _create_screen(client, project, args["issue_type"])

    def need(field):
        if not field.required:
            return "no"
        return "Jira has a default" if field.has_default else "yes"

    fields = sorted(screen.fields, key=lambda field: not field.required)
    rows = [(f.title, need(f), f.type_text, f.options_text() or "-", f.problem or "-") for f in fields]
    header = ["Field", "Required", "Type", "Allowed values", "Cannot be set because"]
    return f"Fields of {kind.get('name')} in {project}:\n\n" + table(header, rows)


def _with_defaults(client, project, screen, given):
    """Add the saved defaults and the reporter. Return (values, {field id: source}, unused defaults)."""
    path = config_dir() / DEFAULTS
    saved = read_json_file(path).get(project) or {}
    if not isinstance(saved, dict):
        raise ToolError(f"{path}: the entry of {project} must be an object of field names and values.")
    values, sources, unused = dict(given), {}, []
    taken = {field.id for field in map(screen.find, given) if field}
    for name, value in saved.items():
        field = screen.find(name)
        if not field or field.problem:
            unused.append(name)
        elif field.id not in taken:
            values[field.id], sources[field.id] = value, "saved default"
            taken.add(field.id)
    reporter = screen.find("reporter")
    if reporter and reporter.required and not reporter.has_default and "reporter" not in taken:
        values["reporter"], sources["reporter"] = myself(client)["name"], "your account"
    return values, sources, unused


def _check_required(screen, resolved):
    chosen = {field.id for field, _ in resolved}
    missing = [f for f in screen.fields if f.required and not f.has_default and f.id not in chosen]
    if missing:
        lines = [f"- {f.title}" + (f": {f.options_text()}" if f.allowed else "") for f in missing]
        raise ToolError("Required fields without a value. Ask the user for them:\n" + "\n".join(lines))


def _resolve_links(client, links):
    """Check the links before anything is written. "phrase" reads from the new issue to the other one."""
    if not links:
        return []
    types = client.get(*API, "issueLinkType").get("issueLinkTypes") or []
    resolved = []
    for item in links:
        sides = [
            (kind["name"], side)
            for kind in types
            for side in ("outward", "inward")
            if same_name(kind.get(side), item["phrase"])
            and same_name(kind["name"], item.get("type", kind["name"]))
        ]
        # A symmetric type ("relates to") has the same phrase on both sides.
        names = {name for name, _ in sides}
        if len(names) != 1:
            known = ", ".join(sorted({kind[side] for kind in types for side in ("outward", "inward")}))
            if names:
                raise ToolError(
                    f"{item['phrase']!r} belongs to several link types: {', '.join(sorted(names))}. Pass type too."
                )
            raise ToolError(f"{item['phrase']!r} is not a link phrase. Phrases of this Jira: {known}.")
        name, side = sides[0]
        summary = issue_fields(client, item["key"]).get("summary")
        resolved.append({**item, "type": name, "side": side, "summary": summary})
    return resolved


def preview_create_issue(client, args):
    project = args["project"]
    kind, screen = _create_screen(client, project, args["issue_type"])
    values, sources, unused = _with_defaults(client, project, screen, args["fields"])
    resolved = screen.resolve(values)
    _check_required(screen, resolved)
    links = _resolve_links(client, args.get("links"))

    rows, texts = [], []
    for field, value in resolved:
        long = is_long(value.label)
        rows.append((field.title, "see below" if long else value.label, sources.get(field.id, "given")))
        if long:
            texts.append(f"### {field.name}\n{fence(value.label)}")
    parts = [f"## New {kind.get('name')} in {project}", table(["Field", "Value", "Source"], rows), *texts]
    if links:
        lines = [f"- the new issue {item['phrase']} {item['key']}: {item['summary']}" for item in links]
        parts.append("### Links\n" + "\n".join(lines))
    if unused:
        parts.append(f"Saved defaults that this screen cannot take: {', '.join(unused)}.")
    arguments = {
        "project": project,
        "issue_type": str(kind["id"]),
        "fields": {field.id: value.plain for field, value in resolved},
    }
    if links:
        arguments["links"] = args["links"]
    return "\n\n".join([*parts, arguments_block("create_issue", arguments)])


def create_issue(client, args):
    project = args["project"]
    kind, screen = _create_screen(client, project, args["issue_type"])
    resolved = screen.resolve(args["fields"])
    _check_required(screen, resolved)
    links = _resolve_links(client, args.get("links"))
    payload = {field.id: value.payload for field, value in resolved}
    payload.update(project={"key": project}, issuetype={"id": str(kind["id"])})

    key = client.post(*API, "issue", body={"fields": payload}).get("key")
    if not key:
        raise ToolError(f"Jira did not return the key of the new issue. Search {project} before trying again.")
    lines = [f"Created {key}.", link(client, key)]
    for item in links:
        near, far = ("inwardIssue", "outwardIssue") if item["side"] == "outward" else ("outwardIssue", "inwardIssue")
        body = {"type": {"name": item["type"]}, near: {"key": key}, far: {"key": item["key"]}}
        sentence = f"{key} {item['phrase']} {item['key']}"
        try:
            client.post(*API, "issueLink", body=body)
            lines.append(f"- Linked: {sentence}.")
        except ToolError as error:
            lines.append(f"- NOT linked: {sentence}. {error}")
            lines.append("  The issue exists: do not create it again. The link can be added in Jira.")
    return "\n".join(lines)


# Edit


def _plan_edit(client, args):
    """(state of the issue, fields that differ, fields that already have the value)"""
    key = args["key"]
    metas = client.get(*API, "issue", key, "editmeta").get("fields") or {}
    if not metas:
        raise ToolError(f"This account cannot edit {key}.")
    screen = Screen([Field.parse(field_id, meta) for field_id, meta in metas.items()])
    resolved = screen.resolve(args["fields"], editing=True)
    if not resolved:
        raise ToolError("Give at least one field to change.")
    state = issue_fields(client, key, "updated", *(field.id for field, _ in resolved))
    changed, same = [], []
    for field, value in resolved:
        (same if field.holds(state.get(field.id), value) else changed).append((field, value))
    return state, changed, same


def preview_edit_issue(client, args):
    key = args["key"]
    state, changed, same = _plan_edit(client, args)
    parts = [f"## Change {key}: {clip(state.get('summary'))}"]
    if not changed:
        return f"{parts[0]}\n\nNo change: the issue already has these values. There is nothing to write."
    rows, texts = [], []
    for field, value in changed:
        before = label(state.get(field.id))
        long = is_long(before) or is_long(value.label)
        rows.append((field.title, *(("see below", "see below") if long else (before, value.label))))
        if long:
            texts.append(f"### {field.name}, before\n{fence(before)}")
            texts.append(f"### {field.name}, after\n{fence(value.label)}")
    parts += [table(["Field", "Before", "After"], rows), *texts]
    if same:
        parts.append(f"Already set, so left out: {', '.join(field.title for field, _ in same)}.")
    arguments = {
        "key": key,
        "fields": {field.id: value.plain for field, value in changed},
        "expected_updated": state.get("updated"),
    }
    return "\n\n".join([*parts, arguments_block("edit_issue", arguments)])


def edit_issue(client, args):
    key = args["key"]
    before, changed, _ = _plan_edit(client, args)
    if before.get("updated") != args["expected_updated"]:
        raise ToolError(
            f"{key} changed after the preview, so nothing was sent. Call preview_edit_issue again and show "
            "the user the new preview."
        )
    if not changed:
        return f"No change: {key} already has these values. Nothing was sent."
    client.put(*API, "issue", key, body={"fields": {field.id: value.payload for field, value in changed}})

    def checks(after):
        return [
            (
                field.title,
                clip(label(before.get(field.id))),
                clip(label(after.get(field.id))),
                clip(value.label),
                field.holds(after.get(field.id), value),
            )
            for field, value in changed
        ]

    ids = [field.id for field, _ in changed]
    return confirmed(
        client, key, f"Changed {key}.", "edit_issue", lambda: issue_fields(client, key, *ids), checks
    )
