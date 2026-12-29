# The history hook

The hook `history` keeps a short digest of every session on your machine, and points Claude to a recap after `/clear`.

| Fact | Value |
| --- | --- |
| Events | `SessionStart`, `Stop`, `SessionEnd` |
| Answers | Tells Claude after `/clear`, and is silent otherwise |
| Settings | [`TOOLKIT_HOOKS_OFF=history`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_HISTORY_DAYS` sets after how many days digests are deleted |
| Source | [`history.py`](../../plugins/toolkit/scripts/history.py) |

## When it runs

At the end of every turn, at the end of a session, and after `/clear`.

It does not write a digest for agents. To write down a session with its goal and open points, use
[`/toolkit:recap`](../skills/recap.md).

## What it does

At the end of every turn it writes the digest of the session again: your decisions from dialogs, the first line of each
prompt, the names of changed files, `git`, `gh` and `glab` commands, agents, skills and the recap.
[The digest of every session](https://robertgontarski.github.io/toolkit/guides/long-sessions/#the-digest-of-every-session)
says what is left out and what is masked.

After `/clear` it tells the new conversation where the recap of this repository lies, when one was written in the last 24
hours and no later conversation here ended without one.

## What it lets through

Everything. It refuses and asks nothing.

## What it asks

Nothing.

## What it changes

Nothing in your project. It writes into the data directory of the plugin, readable only by your user. When a new digest
is made, it deletes digests and recaps older than 365 days, or than `TOOLKIT_HISTORY_DAYS`. `0` keeps them.

## Example

You save a recap with `/toolkit:recap` and then run `/clear`. The new conversation is told where the recap is, to read it
if you want to go on with that work.

## Limits

- It holds no content of files and no output of commands.
- Secrets are masked only in known forms.
- Switched off, no digest is written, and `/clear` points to no recap.

## Related

- [`/toolkit:history`](../skills/history.md) searches the digests.
- [`/toolkit:recap`](../skills/recap.md) writes the recap.
- [History](https://robertgontarski.github.io/toolkit/hooks/#history) on the page of the hooks.
