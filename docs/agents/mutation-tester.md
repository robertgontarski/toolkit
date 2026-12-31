# toolkit:mutation-tester

`toolkit:mutation-tester` puts small faults into a copy of your changed code and reports each one that no test noticed.

| Fact | Value |
| --- | --- |
| Started by | you, when you ask for it by name. [`/toolkit:develop`](../skills/develop.md) and [`/toolkit:write-tests`](../skills/write-tests.md) name it, and start it only when you ask |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `sonnet` |
| Effort | `high` |
| Source | [`mutation-tester.md`](../../plugins/toolkit/agents/mutation-tester.md) |

## When it runs

Only when you ask for it, for example when your tests are green and you want to know whether they would notice a real
bug. No skill or workflow of toolkit starts it on its own. When the tests of a change are green, the summary of
`/toolkit:develop` and of `/toolkit:write-tests` names it in one sentence, with what it costs.

It reports what is missing and writes no test and no fix.

## What it gets

The repository and the branch, the base commit or the files, the test commands with their results, the database of the
tests, and your request or the criteria if they are known. It does not see your conversation.

## What it does

- It takes the diff against the base commit and the new files, or the files that you named when there is no change.
- It finds what the tests connect to, makes a copy of the project outside of it with a database and services of its own,
  and runs the tests there before it breaks anything. It works in a copy also in Go.
- It puts one fault at a time into changed lines of production code: a limit moved by one, a condition removed, a result
  swapped, a call skipped. It starts with what your request asks for, then takes access, money, data, limits and
  refusals, and puts in at most 12 faults of its own.
- It uses a mutation testing tool that your project already has, in the copy, next to its own faults. It proves at most 12
  of the faults that the tool reports as unnoticed, and lists the rest as not tried. It installs and downloads nothing.
- It compares each result with the same command without the fault. For a fault that no test noticed it runs an input on
  the correct and on the broken code and gives both results. Without such an input the fault is listed as unclear.

It answers with how many faults were noticed, unnoticed and unclear. Each unnoticed one has its file and line, the
change, the input with both results, the tests that ran and the test that is missing. Then come the unclear faults, those
that ran out of time, the tool, the test commands, what it did not try, whether the project is unchanged and where the
copy is. It is information and no verdict. It quotes no password or token, and names the setting instead.

It answers `not run` with the reason, and breaks nothing, when a test is red without a fault or does not start in the
copy, when the test commands are missing, or when a database or a service cannot be separated.

It uses no skill with rules, neither one of toolkit nor one of yours.

## What it asks

It has no dialog, and answers `not run` when it cannot go on. Claude Code may ask you for permission to write into a
temporary directory outside of the project. When you refuse, the agent answers `not run`.

## What it changes

Nothing in your project: it has no tool that edits files, it writes no test into the project and it does not commit. It
breaks only the copy, with shell commands, and removes the copy at the end or names its path. It compares `git status`
and the checksums of the files before and after. A file that git ignores shows in neither.

This protects against mistakes and is no security boundary. The tests and the tool are those of your project, and they do
what they do when you run them.

## Example

```text
Use toolkit:mutation-tester to check whether the tests of this branch would notice a bug.
```

Claude names the branch, its base commit and the test commands. In the answer, an unnoticed fault could be `>=` turned
into `>` at the limit for free shipping: a cart of exactly 100.00 ships free before and is charged after, and no test has
that amount.

## Limits

- It costs: every fault runs tests, and an unnoticed one runs more of them.
- It does not try everything. What has no fault is listed, and no unnoticed fault is no proof that the tests are
  complete.
- It needs tests that are green and that run in a copy with a database and services of their own.

## Related

- [`/toolkit:write-tests`](../skills/write-tests.md) writes the tests that are missing.
