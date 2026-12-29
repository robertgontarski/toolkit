# toolkit:code-reviewer

`toolkit:code-reviewer` reviews whether the code of a change is right and stays easy to work with.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`code-reviewer.md`](../../plugins/toolkit/agents/code-reviewer.md) |

## When it runs

In every review of a change with [`/toolkit:pr-review`](../skills/pr-review.md), however small the change. In the workflow
a fresh agent of the same kind checks its blockers and warnings, and in a very large change one also settles the questions
between the groups of files.

It leaves security, performance, documentation, accessibility and translation to their reviewers. It does not judge
whether the change does what it promises. For only a bug hunt in a diff use the built-in `/code-review`.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

It reads the project instructions, the decisions that touch the code and similar places the change did not touch, loads
the skills for the languages and subjects, and goes through:

- correctness, always first: missing values, limits, shared state, work that never ends, swallowed errors,
- architecture and upkeep: layers, dead code, names that lie, copies,
- conventions of the project,
- error handling and logging,
- tests, such as a test that cannot fail,
- comments that the change adds,
- scripts, containers and CI, and the schema of a database, when the change touches them.

Before it reports a finding it tries to prove itself wrong. A wrong result, lost data, a broken caller, or code for money,
access or stored data without a test is a blocker.

## What it asks

Nothing. It has no dialog. A value whose origin nothing explains becomes a question in the report.

## What it changes

Nothing. It has no tool that edits files, and it runs no code of your project unless the review says that code may run.

## Example

```text
/toolkit:pr-review
```

The review of your local change starts this agent beside the others. A finding reads like a list entry with the level,
the file and line, what goes wrong and for which input, and a fix.

## Limits

- It reports what it can see in the code. A number it cannot read there is a question, not an estimate.
- Style and praise are no findings.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`toolkit:security-reviewer`](security-reviewer.md) and
  [`toolkit:performance-reviewer`](performance-reviewer.md) look at the same change from their side.
- [`/toolkit:design`](../skills/design.md) holds the design rules it loads.
