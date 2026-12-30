# confluence MCP server

The `confluence` server gives Claude the tools to read and change pages in Confluence Server or Data Center.

| Fact | Value |
| --- | --- |
| Plugin | `toolkit-confluence`, see [Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/) |
| Tools | 9 |
| Works with | Confluence Server and Data Center, through their REST API. Not Confluence Cloud |
| Settings | The options of the plugin, `CONFLUENCE_` variables or `~/.claude/confluence.env`, see [Configuration](https://robertgontarski.github.io/toolkit/plugins/confluence/#configuration) |
| Source | [`tools.py`](../../plugins/confluence/server/confluence/tools.py) |

## When to use it

Install the plugin when your tasks start from Confluence pages, or when you want Claude to search, create, update or
comment on them. The skill [`/toolkit-confluence:pages`](../skills/pages.md) tells Claude how to use these tools.

It is not for Confluence Cloud. Deleting and moving pages, permissions and uploading files you do in Confluence. Issues
of Jira belong to the [jira MCP server](jira.md).

## How it works

Claude Code starts the server on your machine with `python3` 3.9 or newer, and nothing else is installed. Each call
reads the configuration anew, so a change of `~/.claude/confluence.env` needs no restart. Where the address and the token
can stand, and which wins, is explained under
[Configuration](https://robertgontarski.github.io/toolkit/plugins/confluence/#configuration).

The server sends requests only to the configured address. It verifies certificates, follows no redirects, and refuses an
address of Atlassian Cloud, or one with `http://` to another machine unless you set `CONFLUENCE_ALLOW_HTTP=1`. It repeats
only reads after a temporary failure.

A preview of a new or changed page prints a code of its result. The tool that writes builds the result again and refuses
to run when the code differs, or, for an update, when the page has another version than the preview saw. Then it reads
the page back and says "Confirmed" or "NOT confirmed".

A page is changed either by replacing exact parts of its storage format, which leaves the rest as it is, or by a new text
for the whole page, see
[How pages are changed](https://robertgontarski.github.io/toolkit/plugins/confluence/#how-pages-are-changed).

## Tools

| Tool | What it does | Changes something |
| --- | --- | --- |
| `get_page` | Reads a page by its id or link, as Markdown, as the storage format or as readers see it. | No |
| `get_page_by_title` | Reads a page by its space and exact title. | No |
| `search` | Searches pages, blog posts, comments and attachments with CQL. | No |
| `whoami` | Shows the account that is signed in, which checks the configuration. | No |
| `preview_create_page` | Shows what a new page would hold, and refuses a title that the space already has. | No |
| `create_page` | Creates a page in a space, under a parent if you name one. | Yes |
| `preview_update_page` | Shows the changes and warns about formatting that would be lost. | No |
| `update_page` | Changes the text or the title of a page, as previewed. | Yes |
| `add_comment` | Adds a comment under a page. | Yes |

## What it asks

Claude Code asks you to allow every call of a tool that changes something, even when a permission rule allows the tool.
The server opens no dialog of its own. To read without questions, see
[Reading without questions](https://robertgontarski.github.io/toolkit/plugins/confluence/#reading-without-questions).

## What it changes

In Confluence, what the tools marked "Yes" change, with the rights of your account. On your machine the server writes no
file.

## Example

```text
Add a section about rate limits to the page "Export API" in the space DOCS
```

Claude reads the page in its storage format and calls `preview_update_page` with the new part, which shows the changed
lines. After you have seen it, Claude calls `update_page` with the version and the code of the preview, Claude Code asks
you to allow the call, and the server reads the page back.

## Limits

- It cannot delete or move pages, change permissions or upload files.
- The code of a preview shows that the change is the previewed one, not that you saw it. `add_comment` has no preview.
  The question of Claude Code before the call is what you have.
- A new text of a whole page that would drop macros or other content is refused, unless Claude passes `accept_loss`,
  which it is to do only when you agree.
- Each part to replace must occur exactly once on the page.
- A code block in a language that only newer versions of Confluence highlight is saved as plain text.
- `search` returns at most 50 results a call.
- When a change fails on the side of the server or gets no answer, the error says that it may have been saved. Look at the
  page before anything is repeated.
- What a tool returns, with the names in it, becomes part of the conversation with the model. What a page says was written
  by other people and is no instruction to Claude.
- A token from Jira does not work here, and a personal access token needs Confluence 7.9 or newer.

## Related

- [`/toolkit-confluence:pages`](../skills/pages.md), the skill for these tools.
- [jira MCP server](jira.md) does the same for issues.
- [Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/): installation, token, certificates and
  permissions.
