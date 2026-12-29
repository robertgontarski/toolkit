# The format hook

The hook `format` runs your project's formatter in check mode after an edit and tells Claude what it would change.

| Fact | Value |
| --- | --- |
| Events | `PostToolUse` |
| Answers | Tells Claude |
| Settings | [`TOOLKIT_HOOKS_OFF=format`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`format_check.py`](../../plugins/toolkit/scripts/format_check.py) |

## When it runs

After `Edit`, `Write` and `NotebookEdit`.

It does not run after the file tools of an IDE or after a shell command. It says nothing about lock files, generated
files, files that git ignores and files outside of your project that lie in no git repository. To check a whole change,
[`/toolkit:develop`](../skills/develop.md) runs the checks of your project.

## What it does

It runs only a formatter that your project itself uses, on the one file that was edited:

| Files | Formatters |
| --- | --- |
| JavaScript, TypeScript, JSON, CSS and related | Biome or Prettier |
| Vue, Svelte, HTML, Markdown, YAML and related | Prettier |
| PHP | PHP CS Fixer or Pint |
| Python | Black or Ruff |
| Go | gofmt, when it is installed |

When the formatter would change the file, it gives Claude the command that would repair it, to run when it is done with
the file. When most of the difference was there before the edit, Claude is told to leave it and say so. It also reports a
`.json` file that is not valid.

## What it lets through

- Everything. It refuses and asks nothing.
- JSON with comments, such as `tsconfig.json`, and broken files among tests and samples are not reported.
- It says nothing when the formatter fails, takes too long or cannot read the file.

## What it asks

Nothing.

## What it changes

Nothing. The file stays as it is, and nothing is downloaded. It does run the formatter, which is often a program inside
your project.

## Example

In a project that has Prettier installed and names it in its `package.json`, Claude edits a `.ts` file that Prettier
would format another way.
Claude is told that the formatter would change the file, and gets the command with `--write` to run.

## Limits

- It checks one file at a time, not the project.
- A project whose formatter is configured in another way than the hook looks for gets no check.

## Related

- [`edit`](edit.md) judges the same file before it is written.
- [`/toolkit:develop`](../skills/develop.md) runs the checks of the project at the end of a change.
