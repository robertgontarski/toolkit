# /toolkit-jira:issues

`/toolkit-jira:issues` tells Claude how to read an issue of Jira Server or Data Center and how to change one safely.

| Fact | Value |
| --- | --- |
| Call | `/toolkit-jira:issues` |
| Loads by itself | Yes, when a task names an issue key or a Jira link, or you want to search or change issues |
| Agents | None |
| Needs | The plugin `toolkit-jira` with `python3` 3.9 or newer, a Jira Server or Data Center and a token or a password, see [Jira](https://robertgontarski.github.io/toolkit/plugins/jira/) |
| Source | [`SKILL.md`](../../plugins/jira/skills/issues/SKILL.md) |

## When to use it

Use it when a task names an issue, also when the issue is only the input for a plan, code, an estimate or a review, and to
search, create, edit, comment on, assign, move or close an issue, or to log time.

It is not for Jira Cloud. Pages of Confluence are for [`/toolkit-confluence:pages`](pages.md).

## How it works

The skill takes no argument, you say what you want. Claude reaches Jira only through the tools of the plugin, never with
`curl` or a script.

To read an issue as input, it reads all comments, because decisions there can contradict the description, and the linked
issues, parent and sub-tasks when they can change the scope. It tells you where the issue is unclear or contradicts the
code and does not fill the gap itself. A search uses JQL, and when it shows only a part of the matches, it says so or
reads the next page.

To change something, it first reads with a tool that changes nothing, such as the preview of the change or the list of
transitions, shows you what will be written, and then calls the tool with exactly those arguments. It writes the text in
the markup of Jira, not in Markdown.

Setup, token and certificates are on [Jira](https://robertgontarski.github.io/toolkit/plugins/jira/).

## What it asks

- Claude Code asks you to allow every call that writes, after Claude showed the preview or the exact text. When you
  refuse, it stops and looks for no other way.
- A required field without a value, several people with a similar name or several boards: it asks you and does not
  choose.

## What it changes

Only what you asked for. Finished code is not a request to close the issue or to comment on it. It can create and edit
issues, change their status and assignee, comment, move them to a sprint and log time. It cannot delete, close a sprint or
move an issue to the backlog.

## Example

```text
Move PROJ-123 to In Review and log two hours on it
```

Claude lists the possible status changes and reads the worklogs of the day, shows you both changes, and Claude Code asks
you to allow each one.

## Limits

- Attachments are listed by name only. It asks you for one that matters.
- An edit replaces the whole description. For a long one with tables or macros it suggests editing in Jira.
- It does not edit an issue that somebody changed after the preview, it makes a new preview.
- After "NOT confirmed" or "may have been saved" it reads the issue before anything is repeated.
- Without a configuration it passes on the instructions and stops. It never asks for the token in the conversation and
  never reads the file that holds it.
- An agent that it starts may not have these tools, so it gives the agent the content of the issue, not its key.

## Related

- [Jira](https://robertgontarski.github.io/toolkit/plugins/jira/): setup and settings of the plugin.
- [`/toolkit-confluence:pages`](pages.md) does the same for pages.
- [`/toolkit:plan`](plan.md) and [`/toolkit:develop`](develop.md) read a ticket that the task names.
