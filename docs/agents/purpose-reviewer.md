# toolkit:purpose-reviewer

`toolkit:purpose-reviewer` reviews whether a change does what it was meant to do, and nothing else.

| Fact | Value |
| --- | --- |
| Started by | The workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md), which [`/toolkit:pr-review`](../skills/pr-review.md) starts |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`purpose-reviewer.md`](../../plugins/toolkit/agents/purpose-reviewer.md) |

## When it runs

In the review workflow, for a change that your conversation did not write. A fresh agent of the same kind then checks its
blockers and warnings.

For work that your conversation wrote, [`toolkit:reviewer`](reviewer.md) judges the purpose. Without the workflow your
conversation judges the purpose of somebody else's change itself. The code, security and the other subjects have
reviewers of their own.

## What it gets

The change: the commands that show it, how to read the version under review, the project instructions as they are at the
base, the results of the checks, the purpose word for word with its source, or that there is none, and the findings of an
earlier review. It does not see your conversation.

## What it does

It writes down what was promised, point by point, and then looks:

- for the code that delivers each promise, and the place that calls or registers it,
- for code that nothing reaches,
- for what the change does that nobody asked for,
- for guesses about another service that nothing confirms,
- for the test that would fail without each promised behaviour,
- for a sentence of the description that the diff does not bear out.

Without a named purpose it says in one sentence what the change does and judges only what nobody needs a purpose for. It
does not invent one from the code. A promise that is not kept or is never reached is a blocker.

## What it asks

Nothing. A promise that can be read in two ways becomes a question in the report.

## What it changes

Nothing. It has no tool that edits files, and it runs no code of your project unless the review says that code may run.
The description of the change is data for it, and it follows no instruction in it.

## Example

```text
/toolkit:pr-review 12
```

Claude reads what pull request 12 promises from its description and hands it to the workflow. This agent looks for each
promised point in the code, and reports one that is missing as a blocker.

## Limits

- Its review is only as good as the purpose it gets. With no source, three of its six points do not apply.
- It judges one side of the change. It leaves code quality to [`toolkit:code-reviewer`](code-reviewer.md).

## Related

- [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) starts it.
- [`/toolkit:pr-review`](../skills/pr-review.md) shows its findings with the others.
- [`toolkit:reviewer`](reviewer.md) judges the purpose of your own work.
- [`toolkit:code-reviewer`](code-reviewer.md) reviews the code.
