"""Find who can take an issue, and assign it."""

from .api import API, confirmed, issue_fields, myself, same_user
from .text import arguments_block, clip, person, table

SHOWN = 20


def find_assignee(client, args):
    """People who can be assigned in a project. "me" is the account of the token."""
    query, project = args["query"].strip(), args["project"]
    if query.casefold() == "me":
        query = myself(client)["name"]
    users = client.get(
        *API, "user", "assignable", "search",
        query={"project": project, "username": query, "maxResults": SHOWN + 1},
    )
    exact = [user for user in users if same_user(user, query)]
    users = exact or users
    if not users:
        return f"Nobody who can be assigned in {project} matches {query!r}. Try a shorter part of the name."
    rows = [(user.get("name"), user.get("displayName"), user.get("emailAddress") or "-") for user in users[:SHOWN]]
    text = table(["Login", "Name", "E-mail"], rows)
    if len(users) > SHOWN:
        text += f"\n\nOnly the first {SHOWN} are shown. Narrow the query."
    if len(users) > 1:
        text += "\n\nSeveral people match. Ask the user which one."
    return text


def preview_assign_issue(client, args):
    key, login = args["key"], args["login"]
    fields = issue_fields(client, key, "assignee")
    current = fields.get("assignee")
    head = f"## Assign {key}: {clip(fields.get('summary'))}\n\n"
    if same_user(current, login):
        return f"{head}No change: it is already assigned to {person(current)}. There is nothing to write."
    users = client.get(*API, "user", "assignable", "search", query={"issueKey": key, "username": login})
    user = next((user for user in users if same_user(user, login)), None)
    if not user:
        return f"{head}{login!r} is not the login of anyone who can take this issue. Use find_assignee."
    change = table(["Field", "Before", "After"], [("Assignee", person(current), person(user))])
    return f"{head}{change}\n\n{arguments_block('assign_issue', {'key': key, 'login': user['name']})}"


def assign_issue(client, args):
    key, login = args["key"], args["login"]
    before = issue_fields(client, key, "assignee").get("assignee")
    if same_user(before, login):
        return f"No change: {key} is already assigned to {person(before)}. Nothing was sent."
    client.put(*API, "issue", key, "assignee", body={"name": login})

    def checks(after):
        now = after.get("assignee")
        return [("Assignee", person(before), person(now), login, same_user(now, login))]

    return confirmed(
        client, key, f"Assigned {key}.", "assign_issue", lambda: issue_fields(client, key, "assignee"), checks
    )
