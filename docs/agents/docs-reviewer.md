# toolkit:docs-reviewer

`toolkit:docs-reviewer` reviews whether what is written about the code is still true after a change.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `medium` |
| Source | [`docs-reviewer.md`](../../plugins/toolkit/agents/docs-reviewer.md) |

## When it runs

In every review of a change with [`/toolkit:pr-review`](../skills/pr-review.md), also when the change touches no document.
In the workflow a fresh agent of the same kind checks its blockers and warnings.

It does not write documentation and leaves spelling and style alone.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

It reads the project instructions, the README and that of every touched module, and the decision records that touch the
change. It looks at:

- interfaces: an endpoint, field, command or option that changed while its description did not,
- decision records: a change against a decision in force, or an accepted record rewritten in place,
- instructions for people and agents, such as `CLAUDE.md` or a contributing guide,
- setup: a new setting that the example environment file or the README does not show,
- comments that the change makes wrong, also ones it did not touch,
- the changelog and upgrade notes, and business terms in a glossary.

It points at the document that is wrong now. A broken decision, or a published interface that no longer does what its
description promises, is a blocker.

## What it asks

Nothing. A large decision without a record becomes a question to the team, never a demand.

## What it changes

Nothing. It has no tool that edits files.

## Example

```text
/toolkit:pr-review 12
```

When pull request 12 renames a setting that the README still shows, this agent reports the line of the README as a
warning, because somebody who follows it now does something wrong.

## Limits

- It judges documents against the change, not whether the documentation is complete or good.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`/toolkit:adr`](../skills/adr.md) writes the decision records it reads.
- [`toolkit:code-reviewer`](code-reviewer.md) reviews the code.
