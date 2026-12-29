# toolkit:i18n-reviewer

`toolkit:i18n-reviewer` reviews whether a change works in every language and country that your project serves.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `sonnet` |
| Effort | `medium` |
| Source | [`i18n-reviewer.md`](../../plugins/toolkit/agents/i18n-reviewer.md) |

## When it runs

In a review with [`/toolkit:pr-review`](../skills/pr-review.md) when users see the change. In the workflow a fresh agent of
the same kind checks its blockers and warnings.

It does not translate anything, and it does not run for a change that users do not see.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

First it finds out what your project does: the translation library, the catalogs and their languages, and how a
neighbouring component gets its texts. Then it looks at:

- fixed texts in the code, sentences glued together and missing keys,
- plurals, such as a language that needs more than one form for many,
- formats of numbers, dates and money,
- addresses, names and phone numbers forced into the form of one country,
- right-to-left layouts, if a language of the project needs them,
- catalogs, new pages and the fallback for a missing text.

A project with one language and no catalog gets only the checks of formats and of data of people. A finding names the
language or country and what its users see.

## What it asks

Nothing. What only a person can answer becomes a question in the report.

## What it changes

Nothing. It has no tool that edits files.

## Example

```text
/toolkit:pr-review 12
```

For a new message built with `count === 1`, in a project that also has Polish, this agent reports that Polish needs more
forms than one and many, and points at the catalog the neighbouring component uses.

## Limits

- It judges what the code and the catalogs show, not the quality of a translation.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`toolkit:accessibility-reviewer`](accessibility-reviewer.md) runs for the same kind of change.
