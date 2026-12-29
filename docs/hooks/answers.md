# The answers hook

The hook `answers` takes the drawn lines out of the question of an answered dialog, for Claude and for the terminal.

| Fact | Value |
| --- | --- |
| Events | `PostToolUse` |
| Answers | Changes what Claude gets back from the dialog |
| Settings | [`TOOLKIT_HOOKS_OFF=answers`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`answered.py`](../../plugins/toolkit/scripts/answered.py) |

## When it runs

After you answer a dialog of `AskUserQuestion`.

It does not run while the dialog is open, which stays as it is.

## What it does

The skills put each part of a question under a line such as `── Files ─────`. After your answer, Claude and the summary
in the terminal get `Files:` in its place. The other hooks read the question as it was asked, so what your yes covers
stays the same.

## What it lets through

- A line of this form in a code block, or one that does not follow an empty line.
- The whole result, when two questions would become the same, because their answers would be mixed up.

## What it asks

Nothing.

## What it changes

Only the result of the dialog that Claude and the summary get. It writes nothing on your machine.

## Example

A question has this line after an empty line:

```text
── Files ─────────────────
```

After you answer, the summary shows `Files:` there.

## Limits

- It changes only lines of this drawn form.

## Related

- [`confirm`](confirm.md) keeps your answers.
- [Dialogs](../how-it-works/questions.md#dialogs).
