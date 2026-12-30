# toolkit:develop-flow

`toolkit:develop-flow` works through the steps of a plan outside of your conversation, with one agent for each step.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:develop`](../skills/develop.md) |
| Agents | [`toolkit:developer`](../agents/developer.md), [`toolkit:check-runner`](../agents/check-runner.md) and [`toolkit:reviewer`](../agents/reviewer.md) |
| Arguments | `root`, `plan`, `copies`, `steps`, `final` |
| Source | [`develop-flow.js`](../../plugins/toolkit/workflows/develop-flow.js) |

## When it runs

When you choose the workflow in [`/toolkit:develop`](../skills/develop.md), in the question about the mode or with
`--flow`. It is for a run that should stay outside of your conversation and can do without a check of each diff before
the next step.

Otherwise a loop, `--loop`, is the better choice, however long the plan is: another agent reads each diff before the next
step, and a decision does not end the run. Do not start the workflow yourself.

## What it gets

`/toolkit:develop` prepares the arguments. The agents see neither the skill nor your conversation.

| Argument | What it is |
| --- | --- |
| `root` | the absolute path of the repository |
| `plan` | the path of the plan file |
| `copies` | optional: a new directory outside the repository, where each step puts a copy of a file before it changes it |
| `steps` | the steps to run, each with its number, title, check commands and, if its kind has them, the files with its rules |
| `final` | only when no step is left after this run: the checks of the whole plan, the base commit, the branch, the files changed before the work, and optionally your request and language |

## What it does

For each step, in order:

1. A [`toolkit:developer`](../agents/developer.md) agent does the step.
2. [`toolkit:check-runner`](../agents/check-runner.md) runs its checks.
3. A red check gets one repair by a new developer agent, and the checks run again.

The run stops at a step that needs a decision of yours, is blocked, or is still red after the repair. When every step is
done and `final` was given, the checks of the whole plan run, and then [`toolkit:reviewer`](../agents/reviewer.md) judges
the work. With a red final check there is no review.

Your conversation then reads what each step changed, ticks the steps and finishes the work. Nobody in the workflow ticks
the plan. The guide [Loop and flow](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/#the-workflow) shows
the run.

## What it asks

It has no dialog. For a decision the run ends, and your conversation asks you and can start a new run with the open steps.

The hook [`review`](../hooks/review.md) refuses a plan that was not reviewed, and asks before a run that you did not choose
with `--flow`. Claude Code asks for permissions as it does otherwise: a question from one of the agents stops the run
until you answer, see [Let it work alone](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/#let-it-work-alone).

## What it changes

The code and tests of the steps in your working tree, and with `copies` the copies of the files in a directory outside the
repository, which toolkit does not delete. It does not edit the plan file, commit or push.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md --flow
```

After both plan reviewers have approved and you have said yes to the start, the workflow runs step by step. `/workflows`
lists every step from the start, with the final checks and review last.

## Limits

- It goes only as far as the next step for a person.
- Every agent reads the plan and the code again, so a small plan costs more this way.
- After an interruption the old run is not resumed, because finished agents could change the same files twice. A new run
  takes the open steps.
- It needs the Workflow tool.

## Related

- [`/toolkit:develop`](../skills/develop.md) starts it and finishes the work.
- [`toolkit:developer`](../agents/developer.md), [`toolkit:check-runner`](../agents/check-runner.md) and
  [`toolkit:reviewer`](../agents/reviewer.md) do the work in it.
- The hooks [`review`](../hooks/review.md) and [`loop`](../hooks/loop.md).
- [`/toolkit:plan`](../skills/plan.md) writes the plan.
