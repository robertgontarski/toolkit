# /toolkit-confluence:pages

`/toolkit-confluence:pages` tells Claude how to read a page of Confluence Server or Data Center and how to change one
safely.

| Fact | Value |
| --- | --- |
| Call | `/toolkit-confluence:pages` |
| Loads by itself | Yes, when a task names a Confluence page or a link to one, or you want to search or change pages |
| Agents | None |
| Needs | The plugin `toolkit-confluence` with `python3` 3.9 or newer, a Confluence Server or Data Center and a token or a password, see [Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/) |
| Source | [`SKILL.md`](../../plugins/confluence/skills/pages/SKILL.md) |

## When to use it

Use it when a task names a page, also when the page is only the input for a plan, code or a review, and to search
Confluence, or create, update or comment on a page.

It is not for Confluence Cloud. Issues of Jira are for [`/toolkit-jira:issues`](issues.md).

## How it works

The skill takes no argument, you say what you want. Claude reaches Confluence only through the tools of the plugin, never
with `curl` or a script.

To read a page as input, it takes the id, the link or the title, reads again in another form when macros hide content,
follows links and child pages when they can change the scope, and checks the date of the last change. A page that
contradicts the code or another page is named to you, and it does not choose. A search uses CQL, which is not JQL.

To change a part of a page, it edits the storage format, which keeps macros, mentions and layout. A whole new text is
refused when content would disappear. For a new page it searches first and asks for the space and the parent when they
are not clear. Every change of a page is shown as a preview, a comment as its exact text, before the tool that writes is
called.

Setup, token and certificates are on [Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/).

## What it asks

- Claude Code asks you to allow every call that writes, after Claude showed the preview with its warnings or the exact
  comment. When you refuse, it stops and looks for no other way.
- The space and the parent of a new page, when they are not clear.
- Whether it may lose content, when the new text of a whole page would drop some: you agree, or it uses single edits.

## What it changes

Only what you asked for. Finished code is not a request to update its page. It can create and update pages and comment on
them. It cannot delete or move pages, change permissions or upload files.

## Example

```text
Add the new export endpoint to the Confluence page about our API
```

Claude finds the page, reads it in storage format, shows you a preview of the edit, and Claude Code asks you to allow the
change.

## Limits

- Images and files are shown by name only. It asks you for one that matters.
- An image in a new text has to be on the web or already attached to the page.
- When the page changed after the preview, it reads the page again and makes a new preview.
- After "NOT confirmed" or "may have been saved" it looks at the page before anything is repeated.
- Without a configuration it passes on the instructions and stops. It never asks for the token in the conversation and
  never reads the file that holds it.
- An agent that it starts may not have these tools, so it gives the agent the content of the page, not its link.

## Related

- [Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/): setup and settings of the plugin.
- [`/toolkit-jira:issues`](issues.md) does the same for issues.
- [`/toolkit:plan`](plan.md) and [`/toolkit:develop`](develop.md) read a ticket or a design that the task names.
