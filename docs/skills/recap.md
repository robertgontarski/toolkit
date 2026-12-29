# /toolkit:recap

`/toolkit:recap` writes down what the session was about, so that a fresh one can go on with the work.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:recap [what matters most]` |
| Loads by itself | Yes, when you ask to summarise or save the session, or before `/clear` |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/recap/SKILL.md) |

## When to use it

Use it before `/clear`, or when you stop for the day and want the next session to know where you are.

It is not for a summary of code, a pull request or a document. For an earlier session, use
[`/toolkit:history`](history.md).

## How it works

`[what matters most]` is optional and names what the recap should put weight on. A call without it covers the session as
a whole.

Claude looks at `git status`, the branch, the commits of this session and the open steps of a plan. It writes at most
about 60 lines: the goal, the decisions with their reasons, what is done and how it was checked, what is open, and the
next step. After `/clear` the plugin points the new session to a saved recap.
[Long sessions](https://robertgontarski.github.io/toolkit/guides/long-sessions/#what-a-recap-holds) says when that
happens.

## What it asks

A question is a dialog, see [When it asks](../how-it-works/questions.md).

- `Recap`: save it for the next session, only show it here, or talk it through. When this session has a recap already, the
  first option says that it gets replaced.

## What it changes

When you choose to save it, it writes one file in the data directory of the plugin, and nowhere else. It changes nothing
in your repository and commits nothing.

## Example

```text
/toolkit:recap the open questions about the limit
```

Claude asks whether to save the recap, writes it, and tells you its path, the next step, and that you can now use
`/clear`. `claude --resume` with the id of the session brings the whole conversation back instead.

## Limits

- Secrets, tokens and personal data are left out, with the place where they are kept named instead.
- What Claude is not sure of is marked as unsure.
- Without the dialog tool, as in `claude -p`, it only shows the recap.

## Related

- [`/toolkit:history`](history.md) searches recaps of earlier sessions.
- [Long sessions](https://robertgontarski.github.io/toolkit/guides/long-sessions/).
