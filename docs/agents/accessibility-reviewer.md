# toolkit:accessibility-reviewer

`toolkit:accessibility-reviewer` reviews whether people can use a change with a keyboard, a screen reader or zoom.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `medium` |
| Source | [`accessibility-reviewer.md`](../../plugins/toolkit/agents/accessibility-reviewer.md) |

## When it runs

In a review with [`/toolkit:pr-review`](../skills/pr-review.md) when users see the change: pages, components, styles,
templates, e-mails, translation files, or texts in an answer. In the workflow a fresh agent of the same kind checks its
blockers and warnings.

It does not run for a change that users do not see. The code, security and the other subjects have reviewers of their
own.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

The measure is WCAG 2.2 level AA. It finds the components your project already has for buttons, fields and dialogs,
reads the whole component and goes through:

- the meaning of the markup, the keyboard and the focus, and ARIA,
- forms: labels, required fields, errors and `autocomplete`,
- pictures and media, colour contrast and motion,
- content that changes, sizes at 320 pixels and 200 percent zoom, and names of buttons and links.

A finding says who cannot do what. A blocker means that somebody cannot finish a main task, such as signing in or paying.

## What it asks

Nothing. A colour or a size that it cannot read from the code becomes a question in the report.

## What it changes

Nothing. It has no tool that edits files.

## Example

```text
/toolkit:pr-review feature/new-checkout
```

For a new dialog that does not keep the focus, this agent reports what a keyboard user cannot do, and points at the
dialog component of your project that does it right.

## Limits

- It reads code and does not open the page, so what only a browser or a screen reader shows can stay unseen.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`toolkit:i18n-reviewer`](i18n-reviewer.md) runs for the same kind of change.
