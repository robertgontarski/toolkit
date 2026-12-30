# The edit hook

The hook `edit` judges a file before Claude writes to it, and refuses private, generated and protected ones.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse` |
| Answers | Refuses or asks |
| Settings | [`TOOLKIT_HOOKS_OFF=edit`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_PROTECTED_BRANCHES` names the protected branches |
| Source | [`edit_guard.py`](../../plugins/toolkit/scripts/edit_guard.py) |

## When it runs

Before `Edit`, `Write` and `NotebookEdit`, and through the hook [`ide`](ide.md) before the file tools of a JetBrains IDE
and before a local model of the plugin `toolkit-local-models` writes its answer to a file.

It does not run for a file that a shell command writes, and it does not keep Claude from reading a file.
[Permission rules](https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets) do
that.

## What it does

It refuses:

- files with secrets, such as `.env` and its live variants, keys and credentials,
- files on a protected branch,
- installed and generated files, such as `node_modules`, the `vendor` directory of a package manager, build output, binary
  files and the state of Terraform,
- the files of git itself, and the records of this plugin about your answers, reviews and loops.

On a protected branch it tells Claude to ask you for the name of a new branch and to repeat the edit there. Plans in
`docs/plans/`, and the README, changelog, licence, contributing guide, `.gitignore` and `.gitattributes` in the root,
stay editable there.

It asks before a lock file, settings of a package registry or of Claude, and a `.env` that git tracks. An agent of
toolkit is refused such a file instead and told to report it. It also asks before new text that seems to hold a secret.
The full lists stand under [Edits](https://robertgontarski.github.io/toolkit/hooks/#edits) on the page of the hooks.

## What it lets through

- Templates such as `.env.example`.
- A made-up password in a test or a template.
- A secret that the file already holds.
- Source files in a directory called `secrets`, such as a feature with that name.

## What it asks

A permission question of Claude Code that names the file and why you should decide. For a secret it names the line, never
the value.

## What it changes

Nothing. It reads the file and the files of git.

## Example

On `main`, Claude wants to write `src/search.ts`. The hook refuses it and has Claude ask you for a new branch. On a
feature branch, a change of `package-lock.json` leads to a question, a write to `.env` is refused, and one to
`.env.example` passes.

## Limits

- It protects against mistakes and is no security boundary.
- A shell command can write any file.
- It knows common formats of secrets, not all. A password that looks like a name passes.

## Related

- [`git`](git.md) guards the protected branches against commands.
- [`ide`](ide.md) brings the same rules to the IDE and to the output file of a local model.
- [`format`](format.md) checks a file after the edit.
