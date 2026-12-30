# toolkit:developer

`toolkit:developer` implements one well-defined part of a code change and reports what it did and checked.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:develop`](../skills/develop.md), and its workflow [`toolkit:develop-flow`](../workflows/develop-flow.md) |
| Tools | all except `Agent` |
| Model | `sonnet` |
| Effort | `high` |
| Source | [`developer.md`](../../plugins/toolkit/agents/developer.md) |

## When it runs

- When you choose an agent for each step or part in the question about the mode of
  [`/toolkit:develop`](../skills/develop.md), or a loop. A loop can also run without agents, when you want that.
- When the work does not fit in one conversation.
- For every step of the workflow [`toolkit:develop-flow`](../workflows/develop-flow.md), also for the one repair of a
  step whose check is red.

It is not the way to get a small change: there `/toolkit:develop` writes the code in your conversation. Agents cost more,
because each reads the code again.

## What it gets

It does not see your conversation, so the prompt has to carry everything:

- the goal and its part word for word, or a plan file with the step to do,
- the files or the directory it owns, and what is out of scope,
- the decisions already made, and the exact interface it shares with other parts,
- the repository and the branch,
- the commands that verify its part,
- in a loop, where to put the copy of each file before it changes it, and a file for its report,
- for a kind of work such as a bug, a refactoring or a migration, the file with its rules,
- the behaviours to test, and the files that already hold changes of yours.

## What it does

- It compares the repository and the branch with the prompt, and writes nothing if they differ.
- It reads the instructions of the project, loads the skill for the language and the subjects of the work, and your own
  skills, which come first.
- It reads the code it will change, its callers and its tests, and looks for something that already does the job.
- For new or changed behaviour it writes the test first and sees it fail, then writes the code. Every way to refuse or
  fail gets a case, and every limit also the value next to it. No second agent writes the tests of its part.
- It runs the checks. It does not weaken one to make it pass, and it stops as blocked when that is the only way or a
  check still fails after three attempts.

It answers with the result, the changed files, the checks, the tests, the rules it loaded, bugs it saw outside its part,
and its assumptions.

When the prompt names a file for the report, as a loop does, it writes all of this into that file, after what the file already holds, and
its answer is short: the result in one sentence, a decision it needs, whole, the names of the changed files, one line for
each warning, and the path of the file. A warning is an assumption, changed behaviour without a test, a bug seen outside
its part, or anything refused. If it cannot write the file, it answers with the whole report.

## What it asks

It has no dialog. It stops and returns the question, its options and its recommendation when neither the prompt nor the
plan settles something you would want to know: a business rule, lost data, a new dependency, a changed public interface,
a new boundary between modules, the shape of a migration, wider rights, secrets or a deployment target, or a file outside
its part. Your conversation asks you, and the agent is started again with your answer.

## What it changes

It changes code and tests within its part, and the documents that its change makes untrue. It does not edit the plan
file, commit, push or run anything against live services or shared data. It undoes its own edits by editing, not with
`git restore` or `stash`. In a loop it also writes the copies of the files and its report into a temporary directory
outside of the repository.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md --loop
```

For the first open step, Claude starts `toolkit:developer` with the plan, the number of the step, the order to copy each
file before it changes it, and a file for its report. When the agent is done,
[`toolkit:step-checker`](step-checker.md) reads what changed and runs the checks of the step. After its `ok` Claude ticks
the step, then starts a fresh agent for the next one.

## Limits

- Its report is no proof. In a loop `toolkit:step-checker` reads the change and runs the checks, and otherwise the one who
  started it does.
- While the hook [`confirm`](../hooks/confirm.md) is on, it cannot commit, push or publish.
- Where the hook [`edit`](../hooks/edit.md) asks you about a file, such as a lock file, it refuses this agent instead.
- It runs on Sonnet with high effort, unless an environment variable of Claude Code forces another model or effort, or
  the call that starts it sets one.

## Related

- [`/toolkit:develop`](../skills/develop.md) starts it.
- [`toolkit:develop-flow`](../workflows/develop-flow.md) runs it for every step.
- [`toolkit:check-runner`](check-runner.md) runs the checks of a step in the workflow.
- [`toolkit:step-checker`](step-checker.md) checks a step that it wrote in a loop.
- [`toolkit:reviewer`](reviewer.md) judges the whole change afterwards.
