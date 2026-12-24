"""Create and update pages, and comment.

A preview and its write build the same change from the same arguments. The preview prints a code
of the result; the write refuses to run when its own result has another code. So nothing can be
written that was not previewed, and the preview need not repeat a long text.
"""

import hashlib
import json
import re
from dataclasses import dataclass

from atlassian.errors import ToolError

from .api import API, CONTENT, link, people_in, read, with_title
from .markdown import to_storage
from .pages import counted
from .storage import Renderer, parse, readable_entities
from .text import clip, diff, facts, fence, one_line

BLOCK_END = re.compile(
    r"(<!\[CDATA\[.*?\]\]>)|(</(?:p|h[1-6]|li|ul|ol|tr|table|blockquote|ac:structured-macro|ac:layout-cell)>"
    r"|<(?:hr|ac:structured-macro)\b[^>]*/>)(?=.)",
    re.S,
)


def _storage(args):
    """The new text of a page or comment in storage format, checked."""
    if args.get("format", "markdown") == "storage":
        storage = readable_entities(args["body"])
    else:
        storage = to_storage(args["body"])
    parse(storage)
    if not storage.strip():
        raise ToolError("The text is empty.")
    return storage


def _code(client, *parts):
    text = json.dumps([client.base_url, *parts])
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _check_code(args, code, preview):
    if args["preview_code"].strip() != code:
        raise ToolError(
            f"This is not the change that was previewed, so nothing was sent. Call {preview} with these "
            "arguments and show the user the new preview."
        )


def _next_step(tool, extra):
    return (
        f"### Next step\nNothing is written yet. Show this preview to the user, then call {tool} with the same "
        f"arguments and also:\n{fence(json.dumps(extra, indent=2), 'json')}"
    )


def _show(client, space, storage, people=None):
    renderer = Renderer(client.base_url, space, people)
    return renderer.render(parse(storage)), renderer


def _confirmed(client, tool, page_id, done, title, storage, version):
    """The report of a write that Confluence accepted, after reading the page again.

    A failed read must not look like a failed write, because that would invite a second one.
    """
    warning = f"Do not call {tool} again; ask the user to look at the page in Confluence."
    try:
        page = read(client, page_id)
        space = (page.get("space") or {}).get("key", "")
        same = _show(client, space, page["storage"])[0] == _show(client, space, storage)[0]
    except ToolError as error:
        address = link(client, {"id": page_id})
        return f"{done}\n{address}\n\nConfluence accepted it, but reading it back failed: {error}\n{warning}"
    now = page["version"]["number"]
    problems = []
    if now != version:
        problems.append(f"the page is at version {now}, expected {version}")
    if one_line(page.get("title")) != one_line(title):
        problems.append(f"the title is {page.get('title')!r}")
    if not same:
        problems.append("the saved text differs from the one that was sent")
    head = f"{done}\n{link(client, page)}\n\n"
    if problems:
        return f"{head}NOT confirmed: {'; '.join(problems)}.\n{warning}"
    return f"{head}Confirmed: version {now} holds the new title and text."


# Create


@dataclass
class _NewPage:
    space: str
    title: str
    storage: str
    parent: dict
    code: str


def _plan_create(client, args):
    space, title = args["space"], one_line(args["title"])
    storage = _storage(args)
    taken = with_title(client, space, title)
    if taken:
        raise ToolError(
            f"The space {space} already has a page titled {title!r} (id {taken.get('id')}). Titles are unique in a "
            "space. Ask the user whether to update that page or to use another title."
        )
    parent = None
    if "parent_id" in args:
        parent = read(client, args["parent_id"])
        home = (parent.get("space") or {}).get("key", "")
        if parent["type"] != "page" or home.casefold() != space.casefold():
            raise ToolError(f"The parent {args['parent_id']} is not a page of the space {space}, but of {home}.")
    return _NewPage(space, title, storage, parent, _code(client, space, title, args.get("parent_id"), storage))


def preview_create_page(client, args):
    new = _plan_create(client, args)
    space = client.get(*API, "space", new.space)
    text, renderer = _show(client, new.space, new.storage, people_in(client, new.storage))
    rows = [
        ("Space", f"{space.get('name')} ({space.get('key')})"),
        ("Title", new.title),
        ("Parent", new.parent["title"] if new.parent else "none: the page goes to the top level of the space"),
    ]
    parts = [f"## New page: {new.title}", facts(rows), "### Text, read back from what would be saved", text]
    if renderer.special:
        parts.append(f"Not fully shown above: {counted(renderer.special)}.")
    return "\n\n".join([*parts, _next_step("create_page", {"preview_code": new.code})])


def create_page(client, args):
    new = _plan_create(client, args)
    _check_code(args, new.code, "preview_create_page")
    body = {
        "type": "page",
        "title": new.title,
        "space": {"key": new.space},
        "body": {"storage": {"value": new.storage, "representation": "storage"}},
    }
    if new.parent:
        body["ancestors"] = [{"id": args["parent_id"]}]
    page_id = client.post(*CONTENT, body=body).get("id")
    if not page_id:
        raise ToolError(
            f"Confluence did not return the id of the new page. Look for {new.title!r} in {new.space} before "
            "trying again."
        )
    done = f"Created {new.title!r} in {new.space} (id {page_id})."
    return _confirmed(client, "create_page", page_id, done, new.title, new.storage, 1)


# Update


@dataclass
class _Update:
    page: dict
    title: str
    storage: str
    code: str

    @property
    def version(self):
        return self.page["version"]["number"]

    @property
    def space(self):
        return (self.page.get("space") or {}).get("key", "")

    @property
    def nothing(self):
        return self.storage == self.page["storage"] and self.title == self.page.get("title")


def _apply(storage, edits):
    for number, edit in enumerate(edits, 1):
        old, new = readable_entities(edit["old_text"]), readable_entities(edit["new_text"])
        count = storage.count(old)
        if count != 1:
            problem = "is not on the page" if not count else f"is on the page {count} times"
            advice = (
                "Copy it exactly from get_page with format=storage."
                if not count
                else "Add more of the text around it."
            )
            raise ToolError(f"old_text of edit {number} {problem}: {clip(old)!r}. {advice}")
        storage = storage.replace(old, new)
    parse(storage)
    return storage


def _plan_update(client, args):
    if "body" in args and "edits" in args:
        raise ToolError("Pass either body, which replaces the whole text, or edits, not both.")
    if not ("body" in args or args.get("edits") or "title" in args):
        raise ToolError("Nothing to change. Pass edits, body or title.")
    page = read(client, args["id"])
    before = page["storage"]
    if "body" in args:
        after = _storage(args)
    else:
        after = _apply(before, args.get("edits") or [])
    title = one_line(args["title"]) if "title" in args else page.get("title")
    code = _code(client, args["id"], page["version"]["number"], title, args.get("message", ""), after)
    return _Update(page, title, after, code)


def _compare(client, update, people=None):
    """(text before, text after, content that would disappear, styles that would disappear)"""
    try:
        before, old = _show(client, update.space, update.page["storage"], people)
    except ToolError as error:
        raise ToolError(f"Cannot check what the change would remove from the current page. {error}") from error
    after, new = _show(client, update.space, update.storage, people)
    return before, after, old.special - new.special, old.styles - new.styles


def _refuse_loss(args, lost):
    if lost and "body" in args and not args.get("accept_loss"):
        raise ToolError(
            f"The new text would remove from the page: {counted(lost)}. Change only the parts that differ: read the "
            "page with format=storage and pass edits. If the user wants these things gone, pass accept_loss=true."
        )


def _lines(storage):
    """Storage format with one block per line, to compare it."""
    return BLOCK_END.sub(lambda m: m[1] or f"{m[2]}\n", storage)


def preview_update_page(client, args):
    update = _plan_update(client, args)
    page = update.page
    if update.nothing:
        return f"No change: {page.get('title')!r} already has this title and text. There is nothing to write."
    before, after, lost, styles = _compare(client, update, people_in(client, page["storage"], update.storage))
    _refuse_loss(args, lost)
    if before == after and not lost and args.get("format") != "storage" and "body" in args and "title" not in args:
        return f"No change: {page.get('title')!r} already has this text. There is nothing to write."
    rows = [("Id", page["id"]), ("Space", update.space), ("Version", f"{update.version} -> {update.version + 1}")]
    if update.title != page.get("title"):
        rows.append(("Title", f"{page.get('title')} -> {update.title}"))
    if args.get("message"):
        rows.append(("Version comment", args["message"]))
    parts = [f"## Update page: {one_line(page.get('title'))}", link(client, page), facts(rows)]
    if lost:
        parts.append(f"WARNING: this removes from the page: {counted(lost)}.")
    if styles:
        parts.append(f"WARNING: this removes formatting from the page: {', '.join(sorted(styles))}.")
    if "body" in args and before != after:
        parts += ["### Changes in the text", diff(before, after)]
    elif update.storage != page["storage"]:
        parts += ["### Changes in the storage format", diff(_lines(page["storage"]), _lines(update.storage))]
    extra = {"expected_version": update.version, "preview_code": update.code}
    return "\n\n".join([*parts, _next_step("update_page", extra)])


def update_page(client, args):
    update = _plan_update(client, args)
    if update.version != args["expected_version"]:
        raise ToolError(
            f"The page is at version {update.version} and the preview saw {args['expected_version']}, so nothing was "
            "sent. Read the page again, call preview_update_page and show the user the new preview."
        )
    _check_code(args, update.code, "preview_update_page")
    if update.nothing:
        return "No change: the page already has this title and text. Nothing was sent."
    if "body" in args:
        _refuse_loss(args, _compare(client, update)[2])
    version = update.version + 1
    body = {
        "type": update.page["type"],
        "title": update.title,
        "version": {"number": version, "message": args.get("message", "")},
        "body": {"storage": {"value": update.storage, "representation": "storage"}},
    }
    client.put(*CONTENT, args["id"], body=body)
    done = f"Updated {update.title!r} (id {args['id']})."
    return _confirmed(client, "update_page", args["id"], done, update.title, update.storage, version)


# Comment


def add_comment(client, args):
    storage = _storage(args)
    page = read(client, args["id"])
    body = {
        "type": "comment",
        "container": {"id": args["id"], "type": page["type"]},
        "body": {"storage": {"value": storage, "representation": "storage"}},
    }
    comment = client.post(*CONTENT, body=body)
    if not comment.get("id"):
        raise ToolError("Confluence did not return the id of the comment. Look at the page before trying again.")
    return f"Commented on {page.get('title')!r} (comment {comment['id']}).\n{link(client, page)}"
