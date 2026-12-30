# The review hook

The hook `review` has plans and finished work judged by an agent that did not write them, and keeps the verdicts.

| Fact | Value |
| --- | --- |
| Events | `SessionStart`, `UserPromptExpansion`, `PreToolUse`, `PostToolUse`, `SubagentStop`, `Stop`, `SessionEnd`, `Interrupt` |
| Answers | Refuses, asks, or tells Claude and you |
| Settings | [`TOOLKIT_HOOKS_OFF=review`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`reviews.py`](../../plugins/toolkit/scripts/reviews.py) |

## When it runs

At the start of a run of `develop`, `plan` or `submit`, when Claude edits files, runs commands or starts a reviewer or a
workflow, when a file tool of a JetBrains IDE or a local model with an `output` has run, when a reviewer reports, at the
end of a turn, when you press Esc, and at the beginning and the end of a session.

It does not start a reviewer itself, which the skills do, and it does not refuse a commit of work that nobody reviewed.
For a review of a pull request or a branch, use [`/toolkit:pr-review`](../skills/pr-review.md).

## What it does

It reads the verdict line of the two plan reviewers and of `toolkit:reviewer`, and keeps for which version of a plan or
of the files it holds. Then:

- When a plan was changed or the work of `/toolkit:develop` was, and a verdict is missing or its blockers are open, it
  reminds Claude once at the end of a turn, and tells you when that did not help.
- It refuses to write the `Base:` line, with which the work begins, into a plan that has no review, and to start the
  workflow `toolkit:develop-flow` from such a plan.
- When Claude ends a turn of `plan`, `develop` or `submit` with a question in plain text, it has Claude ask it as a
  dialog.
- After `/clear` or in a new session it names the files that `/toolkit:develop` changed in an earlier session and no
  reviewer approved.

[Reviews](https://robertgontarski.github.io/toolkit/hooks/#reviews) on the page of the hooks and
[Who reviews](../how-it-works/reviews.md) say more.

## What it lets through

- Changes that you or a server made. The file tools of a JetBrains IDE and the `output` file of a local model of the
  plugin `toolkit-local-models` count as changes of Claude, so they end an approval.
- Ticks and Notes of a plan, which leave its approval valid.
- A commit of the approved files.
- The workflow of a pull request review.

## What it asks

Before a run of `toolkit:develop-flow` that you did not choose with `--flow` in a dialog, it asks whether to work through
the plan with one agent per step, and says that this costs more and never commits or pushes.

## What it changes

Nothing in your project. It keeps the verdicts on plans, for at most 200 versions of plans, and the state of each session,
for 30 days, in the data directory of the plugin.

## Example

`/toolkit:develop` changes a file, and Claude ends its turn without a review. The hook tells Claude to start
`toolkit:reviewer`. If Claude still ends without it, you see "The changes were not reviewed in their current state."

## Limits

- Changes that Claude makes without `/toolkit:develop` are not asked about.
- A reviewer whose report has no line `VERDICT:` counts for nothing.
- Any later edit of the judged files ends the verdict.
- Switched off, nothing is refused or reminded, also the loop and the workflow start from any plan, and the rule is not
  told at the start of a session.

## Related

- [`/toolkit:plan`](../skills/plan.md) and [`/toolkit:develop`](../skills/develop.md) start the reviewers.
- [`loop`](loop.md) needs the same verdicts.
- [`confirm`](confirm.md) checks that a question about a commit tells the truth about the review.
