# The session hook

The hook `session` tells Claude at the start of a session which hooks are on, the branch and the rules that always hold.

| Fact | Value |
| --- | --- |
| Events | `SessionStart` |
| Answers | Tells Claude |
| Settings | [`TOOLKIT_HOOKS_OFF=session`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`session.py`](../../plugins/toolkit/scripts/session.py) |

## When it runs

When a session starts, and again after `/clear`, a resume and a compaction, when the first text may be gone.

It does not run at each prompt. Rules for a language or a subject come from [the skills](../skills/README.md), which
Claude loads when the work needs them.

## What it does

It tells Claude the version of toolkit, the hooks that you switched off and the branch. On a protected branch, while the
hook [`edit`](edit.md) is on, Claude is also told to ask you for a new one before the first edit. Then come the rules,
which [Which rules apply](../how-it-works/rules.md) lists. A rule that belongs to a switched-off hook is left out.

## What it lets through

Everything. It refuses and asks nothing.

## What it asks

Nothing.

## What it changes

Nothing.

## Example

You start a session on `main` in a repository that has commits. Claude is told that the branch `main` is protected, and to
ask you for the name of a new one before the first edit.

## Limits

- Its rules are instructions to Claude. Only those with a hook behind them are also enforced.
- Without Python 3.9 or later as `python3` no hook runs. A separate line at the start of a session tells Claude so, also
  when this hook is off.

## Related

- [`edit`](edit.md) refuses the edit on a protected branch.
- [`confirm`](confirm.md), [`attribution`](attribution.md) and [`review`](review.md) hold some of the rules.
- [Which rules apply](../how-it-works/rules.md).
