# The loop hook

The hook `loop` keeps `/toolkit:develop --loop` working through a plan until it is done or needs you.

| Fact | Value |
| --- | --- |
| Events | `SessionStart`, `PreToolUse`, `SubagentStop`, `Stop`, `Interrupt` |
| Answers | Allows, asks, refuses, or tells Claude and you |
| Settings | [`TOOLKIT_HOOKS_OFF=loop`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches off the loop and the permission for its commands |
| Source | [`loop.py`](../../plugins/toolkit/scripts/loop.py) |

## When it runs

While a loop runs: at the end of a turn, when an agent finishes, when you press Esc and when a session starts. Before a
command, it looks for the two commands of the plugin.

Without a loop it sends nobody on. For a run that should stay outside of the conversation and can do without a check of
each diff before the next step, use `--flow`, see
[Loop and flow](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/).

## What it does

When Claude ends its turn although steps are open, it sends Claude back to the next one, and reminds it that a step takes
[`toolkit:developer`](../agents/developer.md), then [`toolkit:step-checker`](../agents/step-checker.md), and a tick only
after `ok`, unless you asked for the loop without agents. It waits while agents or checks
of the plan still run. It ends the loop, and says why, when a step needs a person, when three turns in a row finish no
step, at the limit of turns or when the plan cannot be read.

- Esc and a resumed session pause the loop.
- After a compaction it tells Claude what to read again.
- After `/clear` or a fork it points to a loop that an earlier session left in this repository.

It allows two commands of the plugin without a question, `loop.py` and `plan.py check`, when they have exactly the form of
the skill. It refuses a command of the loop with a `TOOLKIT_` setting in it.
[How the loop goes round](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/#how-the-loop-goes-round) says
when it pauses, asks and ends.

## What it lets through

- Every turn while no loop runs or while it is paused.
- Other commands, such as your tests, which your permission mode decides.

## What it asks

Before a loop that you did not choose in a dialog starts, it asks whether to work through the plan without stopping, with
the number of steps and turns. It says that the loop never commits or pushes. It also asks before a start command that is
not in the form it can check.

## What it changes

It keeps one state file per session in the data directory of the plugin while the loop runs, and a note after it ends,
which a later loop deletes after 30 days. How far the work is stands in the plan.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md --loop
```

You choose the loop in the dialog. Each time Claude ends a turn with an open step, the hook sends it on. You press Esc to
ask about something else, and the loop goes on when you tell Claude to go on with the plan.

## Limits

- The limit of turns is twice the number of open steps before the next one for a person, at least 6 and at most 50,
  unless you name another.
- A loop needs a plan that both reviewers approved, or whose blockers you accepted, and it does not start on a protected
  branch.
- While it runs, the hook [`confirm`](confirm.md) refuses commits and pushes.

## Related

- [`/toolkit:develop`](../skills/develop.md) starts the loop.
- [`toolkit:step-checker`](../agents/step-checker.md) checks each step of it.
- [`review`](review.md) keeps the verdicts that it needs.
- [`context`](context.md) waits while it runs.
- [Loop](https://robertgontarski.github.io/toolkit/hooks/#loop) on the page of the hooks.
