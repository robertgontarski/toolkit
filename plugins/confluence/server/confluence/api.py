"""Requests that more than one tool needs."""

import base64
import re
from urllib.parse import parse_qs, unquote, unquote_plus, urlsplit

from atlassian.errors import ToolError

from .storage import readable_entities

API = ("rest", "api")
CONTENT = (*API, "content")
KINDS = ("page", "blogpost")
MAX_PEOPLE = 20
NOT_A_PAGE = "This link does not name a page. Ask the user for the link from Share, or search for the page."


def myself(client):
    user = client.get(*API, "user", "current")
    if user.get("type") == "anonymous" or not (user.get("username") or user.get("userKey")):
        raise ToolError(
            "Confluence answered, but did not accept the token: it sees an anonymous visitor. The token must come "
            "from Confluence itself; one from Jira does not work here."
        )
    return user


def person(user):
    if not isinstance(user, dict):
        return "unknown"
    name, login = user.get("displayName"), user.get("username")
    return f"{name} ({login})" if name and login else name or login or "unknown"


def link(client, content):
    web = (content.get("_links") or {}).get("webui")
    return f"{client.base_url}{web}" if web else f"{client.base_url}/pages/viewpage.action?pageId={content.get('id')}"


def _from_tiny(code):
    """The page id in a /x/ link: a little-endian number in base64, without the zeros at its end."""
    raw = code.replace("-", "/").replace("_", "+").ljust(11, "A")
    try:
        return str(int.from_bytes(base64.b64decode(f"{raw}=", validate=True), "little"))
    except ValueError as error:
        raise ToolError(NOT_A_PAGE) from error


def locate(client, page):
    """The id of a page given as an id or as a link to it."""
    if re.fullmatch("[0-9]+", page, re.ASCII):
        return page
    base = urlsplit(client.base_url)
    try:
        url = urlsplit(page)
        same = (url.hostname, url.port) == (base.hostname, base.port)
    except ValueError:
        same = False
    if not same or not f"{url.path}/".startswith(f"{base.path}/"):
        raise ToolError(f"Give the id of a page or a link that starts with {client.base_url}/.")
    ids = parse_qs(url.query).get("pageId")
    if ids and re.fullmatch("[0-9]+", ids[0], re.ASCII):
        return ids[0]
    parts = url.path[len(base.path) :].strip("/").split("/")
    if len(parts) >= 4 and parts[0] == "spaces" and parts[2] == "pages" and parts[3].isdigit():
        return parts[3]
    if len(parts) == 2 and parts[0] == "x":
        return _from_tiny(unquote(parts[1]))
    if len(parts) == 3 and parts[0] == "display":
        return find(client, unquote(parts[1]), unquote_plus(parts[2]))["id"]
    raise ToolError(NOT_A_PAGE)


def with_title(client, space, title):
    """The page with this exact title in the space, or None."""
    data = client.get(*CONTENT, query={"spaceKey": space, "title": title, "type": "page"})
    return next(iter(data.get("results") or []), None)


def find(client, space, title):
    page = with_title(client, space, title)
    if not page:
        raise ToolError(
            f"No page titled {title!r} in the space {space}, or the account cannot see it. The title must be "
            f'exact. To look for it, search with CQL: space = "{space}" AND title ~ "part of the title".'
        )
    return page


def read(client, page_id, *expand):
    """A page or blog post with its storage format, version and space."""
    fields = ("body.storage", "version", "space", *expand)
    page = client.get(*CONTENT, page_id, query={"expand": ",".join(fields)})
    if page.get("type") not in KINDS:
        raise ToolError(f"{page_id} is not a page but: {page.get('type') or 'unknown'}.")
    storage = ((page.get("body") or {}).get("storage") or {}).get("value")
    if storage is None or not (page.get("version") or {}).get("number"):
        raise ToolError(f"Confluence returned the page {page_id} without its text or version.")
    page["storage"] = readable_entities(storage)
    return page


def people_in(client, *storages):
    """{user key: name} of the people mentioned in the texts. A name that cannot be read is left out."""
    keys = dict.fromkeys(key for text in storages for key in re.findall(r'ri:userkey="([^"]+)"', text))
    names = {}
    for key in list(keys)[:MAX_PEOPLE]:
        try:
            names[key] = person(client.get(*API, "user", query={"key": key}))
        except ToolError:
            continue
    return names
