# The context hook

The hook `context` tells you when a conversation gets so long that a fresh one would do better.

| Fact | Value |
| --- | --- |
| Events | `UserPromptSubmit`, `Stop` |
| Answers | Tells you, and Claude at a new prompt |
| Settings | [`TOOLKIT_HOOKS_OFF=context`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_CONTEXT_LIMIT` sets the size at which it warns |
| Source | [`context_watch.py`](../../plugins/toolkit/scripts/context_watch.py) |

## When it runs

At a new prompt and at the end of a turn.

It does not run for agents, and while a loop runs it waits, because `/clear` would end it. To write down the session at
any other time, call [`/toolkit:recap`](../skills/recap.md).

## What it does

It reads how many tokens the last request held. The limit is `TOOLKIT_CONTEXT_LIMIT`, or else 60 percent of the size at
which Claude Code compacts the conversation, or 600,000 tokens while that size is not known. At the limit it warns once,
and again after every further 50,000 tokens. The warning names `/toolkit:recap` and `/clear`.
[When it is time](https://robertgontarski.github.io/toolkit/guides/long-sessions/#when-it-is-time) says more.

## What it lets through

Everything. It stops and refuses nothing, and when to stop is your decision.

## What it asks

Nothing.

## What it changes

Nothing in your project. It keeps one small file per session in the data directory of the plugin, for 30 days.

## Example

With `TOOLKIT_CONTEXT_LIMIT=300k`, you see a line once the conversation holds 300k tokens. It asks you to finish the
current step and then use `/toolkit:recap` and `/clear`. At a new prompt Claude is told to say so in one line and then do
what you asked.

## Limits

- It reads only the end of the transcript. When it finds no size there, it says nothing.
- After a compaction it starts over.

## Related

- [`/toolkit:recap`](../skills/recap.md) writes down the session before `/clear`.
- [`history`](history.md) points the new session to that recap.
- [`loop`](loop.md), during which the warning waits.
