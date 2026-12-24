"""Read and search pages."""

from urllib.parse import parse_qs, urlsplit

from atlassian.errors import ToolError

from .api import CONTENT, find, link, locate, myself, people_in, person, read
from .storage import Renderer, parse, parse_html
from .text import facts, fence, one_line, table

BY_REFERENCE = ("include", "excerpt-include", "children", "pagetree", "detailssummary", "contentbylabel")


def whoami(client, args):
    user = myself(client)
    return f"Signed in to {client.base_url} as {person(user)}, configured in {client.source}."


def get_page(client, args):
    return _show(client, locate(client, args["page"]), args.get("format", "markdown"))


def get_page_by_title(client, args):
    page = find(client, args["space"], args["title"].strip())
    return _show(client, page["id"], args.get("format", "markdown"))


def _show(client, page_id, form):
    expand = ["ancestors", "metadata.labels", *(["body.view"] if form == "rendered" else [])]
    page = read(client, page_id, *expand)
    space, version = page.get("space") or {}, page["version"]
    labels = ((page.get("metadata") or {}).get("labels") or {}).get("results") or []
    rows = [
        ("Id", page.get("id")),
        ("Space", f"{space.get('name')} ({space.get('key')})"),
        ("Path", " > ".join(str(parent.get("title")) for parent in page.get("ancestors") or [])),
        ("Version", f"{version['number']}, {str(version.get('when') or '-')[:10]}, {person(version.get('by'))}"),
        ("Labels", ", ".join(str(label.get("name")) for label in labels)),
    ]
    parts = [f"## {one_line(page.get('title'))}", link(client, page), facts([row for row in rows if row[1]])]
    if form == "storage":
        return "\n\n".join([*parts, "### Storage format", fence(page["storage"], "xml")])
    if form == "rendered":
        html = ((page.get("body") or {}).get("view") or {}).get("value") or ""
        text = Renderer(client.base_url, space.get("key", "")).render(parse_html(html))
        return "\n\n".join([*parts, "### Text as displayed, with the results of macros", text or "(empty)"])
    renderer = Renderer(client.base_url, space.get("key", ""), people_in(client, page["storage"]))
    try:
        text = renderer.render(parse(page["storage"]))
    except ToolError as error:
        raise ToolError(f"{error} Read this page with format=rendered.") from error
    parts += ["### Text", text or "(empty)"]
    if any(f"macro {name}" in renderer.special for name in BY_REFERENCE):
        parts.append("Some macros here show text from other places. Read it with format=rendered.")
    if renderer.special:
        parts.append(f"Not fully shown in Markdown: {counted(renderer.special)}.")
    return "\n\n".join(parts)


def counted(items):
    return ", ".join(f"{name} x{count}" if count > 1 else name for name, count in sorted(items.items()))


def search(client, args):
    query = {"cql": args["cql"], "limit": args.get("max_results", 25), "expand": "space,version"}
    if "next" in args:
        query["start" if args["next"].isdigit() else "cursor"] = args["next"]
    data = client.get(*CONTENT, "search", query=query)
    results = data.get("results") or []
    following = parse_qs(urlsplit((data.get("_links") or {}).get("next") or "").query)
    token = (following.get("cursor") or following.get("start") or [None])[0]
    if not results:
        text = "No results. The account may not see everything, and CQL is not JQL."
    else:
        rows = [("Id", "Type", "Space", "Title", "Changed", "Link")]
        for item in results:
            when = str((item.get("version") or {}).get("when") or "-")[:10]
            cells = (item.get("id"), item.get("type"), (item.get("space") or {}).get("key") or "-", item.get("title"))
            rows.append([one_line(cell).replace("|", "\\|") for cell in (*cells, when, link(client, item))])
        total = data.get("totalSize")
        text = f"{len(results)} results{f' of {total}' if total else ''}.\n\n{table(rows)}"
    if token:
        text += f'\n\nThere are more. For the next page, repeat the search and pass next="{token}".'
    return text
