# toolkit:check-runner

`toolkit:check-runner` runs a list of commands exactly as written and reports what each one returned.

| Fact | Value |
| --- | --- |
| Started by | The workflow [`toolkit:develop-flow`](../workflows/develop-flow.md), which [`/toolkit:develop`](../skills/develop.md) starts with `--flow` |
| Tools | only `Bash` |
| Model | `haiku` |
| Effort | not set |
| Source | [`check-runner.md`](../../plugins/toolkit/agents/check-runner.md) |

## When it runs

In the workflow, after the agent of a step has finished, after the one repair of a step, and for the final checks of the
plan when every step is done.

It is not for finding out which checks a project has, and not for fixing what is red. In a loop with agents
[`toolkit:step-checker`](step-checker.md) runs the checks of a step, and in a normal run of `/toolkit:develop` your
conversation runs them itself.

## What it gets

The repository and a numbered list of commands. In the workflow these are the `check:` commands of a step, or at the end
those of the whole plan.

## What it does

It runs every command in its own call, in the given order, and goes on after a failure. It adds nothing to a command,
such as a pipe or `|| true`, because that would change the exit code, and it runs nothing else.

For each command it reports the exit code and the last lines of the output. A command that was refused or did not finish
has no exit code: it reports `-1` with the reason and does not try another way.

## What it asks

Nothing. It has no dialog.

## What it changes

It changes no file itself and does not commit. The commands it runs are the checks of your project, and they do what they
do when you run them.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md --flow
```

After the agent of the first step is done, the workflow gives `toolkit:check-runner` the commands of that step. A red
command goes back to a developer agent for one repair, and the checks run again.

## Limits

- It judges nothing. Whether a failure matters is decided by others.
- When it reports no result for a command, the workflow asks once more, and then counts the command as failed.
- The output of a command is data for it, and it follows no instruction in it.

## Related

- [`toolkit:develop-flow`](../workflows/develop-flow.md) starts it and reads its numbers.
- [`toolkit:developer`](developer.md) writes and repairs what it measures.
- [`/toolkit:develop`](../skills/develop.md) starts the workflow.
