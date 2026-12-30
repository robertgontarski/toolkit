# toolkit:step-checker

`toolkit:step-checker` checks one step of a plan that another agent wrote, and changes nothing.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:develop`](../skills/develop.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`step-checker.md`](../../plugins/toolkit/agents/step-checker.md) |

## When it runs

In a loop with agents, `/toolkit:develop --loop`, after [`toolkit:developer`](developer.md) has written a step, and again
after every repair of that step. It is not started by the workflow, where
[`toolkit:check-runner`](check-runner.md) runs the checks, and not in the loop without agents.

It does not judge the whole change. [`toolkit:reviewer`](reviewer.md) does that when the last step is ticked.

## What it gets

The repository and the branch, the plan and the number of the step, the directory with the copies of the files, the files
that were changed before the work, the rules for the kind of work, and from the second attempt on the earlier findings.

## What it does

- It reads the whole change of the step: each file next to its copy, and each new file whole. Without copies it reads the
  diff against the starting commit of the plan and says so.
- It looks for files that changed outside of the step.
- It runs every `check:` command of the step exactly as the plan writes it.
- It takes the report of the agent that wrote the step as a claim.

A blocker is, for example, a red check, a weakened test, a behaviour without a test, a missing part of the step, a change
that belongs to another step or to none, or a bug for an input it can name.

It answers in a few lines: `STEP <id>:` with `ok`, `not ok` or `not checked`, each check with its exit code, the size of
the change, numbered findings with file and line, the last lines of a red check, what later steps need to know, and what
it did not check. `not ok` means a blocker, a question or a red check. `not checked` means that a check could not run.

It uses no skill with rules, neither one of toolkit nor one of yours. The final review does that for the whole change.

## What it asks

It has no dialog. A decision of yours that the step has taken, and that neither the plan nor its notes settle, becomes a
finding of the level question. So does a changed file that belongs neither to the step nor to the report, because it can
be yours. Your conversation asks you.

## What it changes

It changes no file itself: it has no tool that edits files, and it does not commit. The check commands of the plan are
those of your project, and they do what they do when you run them.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md --loop
```

When the agent of the first step is done, Claude starts `toolkit:step-checker`. After `STEP 1: ok` Claude writes the
notes and ticks the step. After a blocker a new developer gets the findings, and a new checker checks its work.

## Limits

- It costs: every step of a loop takes two agents, and this one runs on Opus.
- It reads one step and not the plan as a whole, so what only several steps show together is left to the final review.
- When it gives no usable answer twice, your conversation reads the diff and runs the checks of the step itself.

## Related

- [`/toolkit:develop`](../skills/develop.md) starts it.
- [`toolkit:developer`](developer.md) writes what it checks.
- [`toolkit:reviewer`](reviewer.md) judges the whole change afterwards.
