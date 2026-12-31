# The git hook

The hook `git` refuses git commands that reach a protected branch or throw work away, and asks before other risky ones.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse` |
| Answers | Refuses or asks |
| Settings | [`TOOLKIT_HOOKS_OFF=git`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_PROTECTED_BRANCHES` names the protected branches |
| Source | [`git_guard.py`](../../plugins/toolkit/scripts/git_guard.py) |

## When it runs

Before a command of the `Bash` or `Monitor` tool that names `git`, and before one of `gh stack` or `glab stack`. The
hook [`ide`](ide.md) has it judge the terminal of a JetBrains IDE too.

It does not see what a script or a git alias does, or the PowerShell tool. The hook [`confirm`](confirm.md) asks for your
yes to a commit or a push. Other dangerous commands are the job of the hook [`commands`](commands.md).

## What it does

It reads the commands in the text, so a command that only prints or searches for these words is none. It asks git about
the repository where that matters.

It refuses:

- a push to a protected branch, its deletion, and a push of every branch,
- a force push without `--force-with-lease`,
- `git reset --hard` and `git clean -f`, when they would throw something away.

It asks before other commands that can lose work, such as `git branch -D` or `git stash clear`, before `--no-verify`, and
before a commit that seems to hold a secret or a private file such as `.env`. It also asks when it cannot tell what a
command would hit, or git gives no answer in time.

The protected branches are those of `TOOLKIT_PROTECTED_BRANCHES`. Without it they are `main`, `master`, the default
branch of `origin` and git's `init.defaultBranch`. The full lists stand under
[Git](https://robertgontarski.github.io/toolkit/hooks/#git) on the page of the hooks.

It searches the commits of `gh stack add`, `glab stack save` and `glab stack amend` for secrets like those of
`git commit`, and asks before `--no-verify` on a command of a stack that commits or pushes. When the hook `confirm` is
off, it also asks before a push of a stack: `gh stack push`, `submit` and `sync`, and `glab stack sync`, which overwrite
branches on the remote. It does not ask about `gh stack link`, also when that pushes a branch.

## What it lets through

- `git reset --hard` and `git clean -f` with nothing to lose.
- Dry runs, such as `git push --dry-run`.
- The first push to a remote that has no branch yet, also to a protected one. When the hook `confirm` is off, it asks
  first.
- A password in a connection string to this machine or to a service of docker compose, and values that are plainly
  placeholders.

## What it asks

A permission question of Claude Code with the reason of the hook. For a secret it names the file and the line, never the
value. Where nobody can answer, as in `claude -p`, Claude Code refuses the command.

## What it changes

Nothing. Before a first push to a protected branch it may ask the remote once for its branches.

## Example

In a project with one changed file that is not committed, Claude runs:

```text
git reset --hard
```

The hook refuses it and names the file that would be lost. With nothing to commit, the same command passes without a
word. `git log --grep "reset --hard"` passes too, because it only searches.

## Limits

- It protects against mistakes and is no security boundary.
- It knows common formats of secrets, not all.
- A command that it cannot read completely is asked about only when it looks like a push, commit, reset, clean or branch
  command of git, or like a command of a stack that commits or force-pushes.
- It does not know which branches a command of a stack pushes, so it refuses none of them.
- A refusal is final. A command that you do want, you can run yourself, in Claude Code with `!` in front.

## Related

- [`confirm`](confirm.md) asks before every commit and push.
- [`commands`](commands.md) judges the other dangerous commands.
- [`ide`](ide.md) brings the same rules to the IDE.
- [`/toolkit:submit`](../skills/submit.md) searches for secrets with the same script.
