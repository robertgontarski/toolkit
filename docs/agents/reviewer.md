# toolkit:reviewer

`toolkit:reviewer` compares finished work with the plan or request behind it, and changes nothing.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:develop`](../skills/develop.md), [`/toolkit:write-tests`](../skills/write-tests.md), [`/toolkit:pr-review`](../skills/pr-review.md), and the workflows [`toolkit:develop-flow`](../workflows/develop-flow.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`reviewer.md`](../../plugins/toolkit/agents/reviewer.md) |

## When it runs

- After every change of [`/toolkit:develop`](../skills/develop.md), whatever its size.
- For [`/toolkit:write-tests`](../skills/write-tests.md), when the tests are the whole task.
- At the end of the workflow [`toolkit:develop-flow`](../workflows/develop-flow.md), when the final checks pass.
- In [`/toolkit:pr-review`](../skills/pr-review.md), for the purpose of a change that your conversation wrote.

A change that somebody else wrote gets [`toolkit:purpose-reviewer`](purpose-reviewer.md) for its purpose, and a plan gets
the two plan reviewers. For a general bug hunt in a diff use the built-in `/code-review`.

## What it gets

The plan or the request word for word with your answers, the repository, the branch and the base commit, the files that
were changed before the work, and every check with its result. In a second round also the earlier findings and the answer
to each.

## What it does

It reads the whole diff and the new files, and the code around them: the callers, the tests, the place where the new code
is registered. It goes through the acceptance criteria one by one and looks for the code that fulfils each and the test
that would fail without it. A blocker is, for example:

- a promised step that is missing or fulfilled only in name,
- a change that nobody asked for,
- a check that is red, was weakened or has no result,
- a test that was changed to accept the new result,
- a broken rule on access, secrets, untrusted input, existing data or repeated effects,
- a bug for an input it can name.

It answers `VERDICT: approve` or `VERDICT: revise` with numbered findings and what it did not check. The levels are
explained in [Blockers and warnings](../how-it-works/reviews.md#blockers-and-warnings).

## What it asks

It has no dialog. A decision that belongs to you and that nobody has taken becomes a finding of the level question, and
the skill that started it asks you.

## What it changes

Nothing. It has no tool that edits files, and it does not commit. The hook [`review`](../hooks/review.md) keeps its
verdict for the files as they were when it started, so any later edit needs a new review.

## Example

```text
/toolkit:develop Limit requests per IP
```

When the code and the tests are written and the checks have run, Claude starts `toolkit:reviewer` with what you agreed.
After `revise` it repairs the blockers and starts round two. You hear each verdict in one line.

## Limits

- It does not run your checks again. It compares those that were due with the results it was given.
- The changes that you had made before the work are never a finding, and it does not propose to revert them.
- A piece of work has two rounds. Blockers that are left are yours to decide.

## Related

- [`/toolkit:develop`](../skills/develop.md), [`/toolkit:write-tests`](../skills/write-tests.md) and
  [`/toolkit:pr-review`](../skills/pr-review.md) start it.
- [`toolkit:develop-flow`](../workflows/develop-flow.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md)
  run it.
- The hook [`review`](../hooks/review.md) keeps its verdict.
- [Who reviews](../how-it-works/reviews.md).
