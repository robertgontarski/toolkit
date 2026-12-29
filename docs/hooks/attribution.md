# The attribution hook

The hook `attribution` refuses a commit, tag, pull request, issue, release or comment that credits an AI.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse` |
| Answers | Refuses |
| Settings | [`TOOLKIT_HOOKS_OFF=attribution`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`approvals.py`](../../plugins/toolkit/scripts/approvals.py) |

## When it runs

Before a command with `git`, `gh` or `glab` in the `Bash` or `Monitor` tool or in the terminal of a JetBrains IDE, and
before a dialog about a commit, a tag, a pull request, an issue, a release or a comment, so that you do not approve a
text that is refused afterwards.

It does not check what Claude writes into your files, and it does not stop a sentence that only talks about such a
tool.

## What it does

It looks for a line that credits Claude, Copilot, ChatGPT or another AI in a message, a title, a description or an author.
That is a line such as `Co-Authored-By` with the name of a tool, a line such as "Generated with Claude Code", a link to a
session, or an AI set as the author of a commit.

The refusal quotes the line. Claude removes it and runs the command again, without a question to you. When you approved
a text that was refused only for its credit, the corrected text needs no second yes.

## What it lets through

- A person who is called Claude, such as Claude Dupont.
- A sentence about an AI tool, such as `fix: the chatgpt client retries on a timeout`.

## What it asks

Nothing.

## What it changes

Nothing in your project. Next to your answer it keeps a fingerprint of what a refused text says without its credit.

## Example

Claude wants to commit with this trailer:

```text
Co-Authored-By: Claude <noreply@anthropic.com>
```

The hook refuses the command and quotes the line. Claude takes the line out and runs the commit again. To save that round,
[switch the credit off in Claude Code](https://robertgontarski.github.io/toolkit/reference/settings/#commit-messages-without-an-ai-credit).

## Limits

- A script, a git alias and a text that you write in an editor get past it.
- It reads what the command and the files it names say.

## Related

- [`confirm`](confirm.md) asks before the same texts go out.
- [`/toolkit:submit`](../skills/submit.md) writes no such credit.
- [No line credits an AI](https://robertgontarski.github.io/toolkit/guides/submit/#no-line-credits-an-ai).
