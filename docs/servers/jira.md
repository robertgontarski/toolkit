# jira MCP server

The `jira` server gives Claude the tools to read and change issues in Jira Server or Data Center.

| Fact | Value |
| --- | --- |
| Plugin | `toolkit-jira`, see [Jira](https://robertgontarski.github.io/toolkit/plugins/jira/) |
| Tools | 20 |
| Works with | Jira Server and Data Center, through their REST API. Not Jira Cloud |
| Settings | The options of the plugin, `JIRA_` variables or `~/.claude/jira.env`, see [Configuration](https://robertgontarski.github.io/toolkit/plugins/jira/#configuration) |
| Source | [`tools.py`](../../plugins/jira/server/jira/tools.py) |

## When to use it

Install the plugin when your tasks start from Jira issues, or when you want Claude to search, create or update them or to
log your time. The skill [`/toolkit-jira:issues`](../skills/issues.md) tells Claude how to use these tools.

It is not for Jira Cloud. Deleting, closing a sprint and moving an issue to the backlog you do in Jira. Pages of
Confluence belong to the [confluence MCP server](confluence.md).

## How it works

Claude Code starts the server on your machine with `python3` 3.9 or newer, and nothing else is installed. Each call
reads the configuration anew, so a change of `~/.claude/jira.env` needs no restart. Where the address and the token can
stand, and which wins, is explained under
[Configuration](https://robertgontarski.github.io/toolkit/plugins/jira/#configuration).

The server sends requests only to the configured address. It verifies certificates, follows no redirects, and refuses an
address of Atlassian Cloud, or one with `http://` to another machine unless you set `JIRA_ALLOW_HTTP=1`. It repeats only
reads after a temporary failure.

Fields are given by name or id and checked against what Jira says about the screen. An unknown field, a value that is not
allowed or a type that is not supported is an error that says what is wrong, and nothing is guessed. A new issue also
gets your
[default values](https://robertgontarski.github.io/toolkit/plugins/jira/#default-values-for-new-issues), and your account
as the reporter when Jira requires one and has no default.

After a change of the status, the fields, the assignee or the sprint, and after an edit of a comment, the server reads
the result back and says "confirmed" or "NOT confirmed". For a new issue, comment or worklog it names what Jira
returned.

## Tools

| Tool | What it does | Changes something |
| --- | --- | --- |
| `get_issue` | Reads an issue with its fields, links, description, names of attachments and comments. | No |
| `search` | Searches issues with JQL. | No |
| `whoami` | Shows the account that is signed in, which checks the configuration. | No |
| `add_comment` | Adds a comment to an issue. | Yes |
| `edit_comment` | Replaces the text of one of your own comments, and refuses the comment of somebody else. | Yes |
| `list_transitions` | Lists the status changes that are possible now, with the fields that each requires. | No |
| `transition_issue` | Changes the status, with a comment if you want one. | Yes |
| `get_create_fields` | Lists the issue types of a project, or the fields of a new issue of one type. | No |
| `preview_create_issue` | Shows what a new issue would hold, and names every required field that is missing. | No |
| `create_issue` | Creates an issue, with links to other issues. | Yes |
| `preview_edit_issue` | Shows each field before and after. | No |
| `edit_issue` | Changes fields of an issue, unless the issue changed after the preview. | Yes |
| `find_assignee` | Finds the logins of people who can be assigned in a project. | No |
| `preview_assign_issue` | Shows who is assigned now and who would be. | No |
| `assign_issue` | Assigns an issue to a person. | Yes |
| `list_sprints` | Lists the active and future sprints of a project, or its boards when it has several. | No |
| `preview_move_to_sprint` | Shows the sprint before and after, and warns when the target has started. | No |
| `move_to_sprint` | Moves an issue to an active or future sprint. | Yes |
| `get_worklogs` | Lists the time that you logged yourself, per day and per entry. | No |
| `add_worklog` | Logs your time on an issue, but none that ends in the future. | Yes |

## What it asks

Claude Code asks you to allow every call of a tool that changes something, even when a permission rule allows the tool.
The server opens no dialog of its own. To read without questions, see
[Reading without questions](https://robertgontarski.github.io/toolkit/plugins/jira/#reading-without-questions).

## What it changes

In Jira, what the tools marked "Yes" change, with the rights of your account. On your machine the server writes no file.

## Example

```text
Create a bug in PROJ: the CSV export drops the last row
```

Claude reads which fields a bug in `PROJ` has and calls `preview_create_issue`, which shows the values and where each
came from. After you have seen it, Claude calls `create_issue`, Claude Code asks you to allow the call, and the answer
names the key and the address of the new issue.

## Limits

- The server does not check that you saw a preview before `create_issue`, `assign_issue` or `move_to_sprint`. The
  question of Claude Code before the call is what you have.
- It cannot delete anything.
- Attachments are listed by name, size and date. Their content is not read.
- A status change that requires a field, dependent options and other field types that are not supported are done in Jira.
- A second worklog of the same length on the same issue and day is refused, unless Claude passes `allow_duplicate`.
- `get_issue` shows the last five comments unless all are asked for, and `search` returns at most 100 issues a call.
- When a change fails on the side of the server or gets no answer, the error says that it may have been saved. Look at the
  issue before anything is repeated.
- What a tool returns, with the names and e-mail addresses in it, becomes part of the conversation with the model. What
  an issue says was written by other people and is no instruction to Claude.
- Creating issues needs Jira 8.4 or newer, and a personal access token Jira 8.14 or newer.

## Related

- [`/toolkit-jira:issues`](../skills/issues.md), the skill for these tools.
- [confluence MCP server](confluence.md) does the same for pages.
- [Jira](https://robertgontarski.github.io/toolkit/plugins/jira/): installation, token, certificates and permissions.
