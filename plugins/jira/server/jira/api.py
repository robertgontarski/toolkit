"""Requests that more than one tool needs."""

from atlassian.errors import ToolError

API = ("rest", "api", "2")
AGILE = ("rest", "agile", "1.0")
SPRINT = "com.pyxis.greenhopper.jira:gh-sprint"
PAGE = 50
MAX_PAGES = 20


def link(client, key):
    return f"{client.base_url}/browse/{key}"


def myself(client):
    user = client.get(*API, "myself")
    if not user.get("name"):
        raise ToolError("Jira did not say which account this token belongs to.")
    return user


def same_user(user, login):
    return isinstance(user, dict) and str(user.get("name", "")).casefold() == login.casefold()


def issue_fields(client, key, *names):
    """Some fields of an issue, always with its summary."""
    query = {"fields": ",".join(dict.fromkeys(["summary", *names]))}
    fields = client.get(*API, "issue", key, query=query).get("fields")
    if not isinstance(fields, dict):
        raise ToolError(f"Jira returned {key} without its fields.")
    return fields


def pages(client, *segments, query=None):
    """All values of a paginated list. A list that does not end is an error, not a partial answer."""
    values = []
    for _ in range(MAX_PAGES):
        page = client.get(*segments, query={**(query or {}), "startAt": len(values), "maxResults": PAGE})
        batch = page.get("values")
        if not isinstance(batch, list):
            raise ToolError("Jira returned a list in an unexpected form.")
        values += batch
        if not batch or page.get("isLast") or len(values) >= page.get("total", float("inf")):
            return values
    raise ToolError(f"Jira has more than {PAGE * MAX_PAGES} entries here, too many to work with.")


def confirmed(client, key, done, tool, read, checks):
    """The report of a write that Jira accepted, after reading the issue again.

    `read()` returns the new state and `checks(state)` a list of (name, before, now, expected, ok).
    A failed read must not look like a failed write, because that would invite a second one.
    """
    head = f"{done}\n{link(client, key)}\n"
    warning = f"Do not call {tool} again; ask the user to check the issue in Jira."
    try:
        results = checks(read())
    except ToolError as error:
        return f"{head}\nJira accepted the change, but reading it back failed: {error}\n{warning}"
    lines = [
        f"- {name}: {before} -> {now} (confirmed)"
        if ok
        else f"- {name}: NOT confirmed. Jira shows {now}, expected {expected}."
        for name, before, now, expected, ok in results
    ]
    if not all(result[-1] for result in results):
        lines += ["", warning]
    return "\n".join([head, *lines])
