# /toolkit:write-tests

`/toolkit:write-tests` writes or extends automated tests in the style of your project, and reports the bugs it finds.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:write-tests [path, behaviour or bug]` |
| Loads by itself | Yes, when you ask for tests, for missing test cases, or for a test that reproduces a bug |
| Agents | [`toolkit:reviewer`](../agents/reviewer.md), when the tests are the whole task. [`toolkit:mutation-tester`](../agents/mutation-tester.md) only when you ask for it |
| Needs | A way to run tests. A project without tests gets the runner that is built into its language |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/write-tests/SKILL.md) and its `references/` |

## When to use it

Use it to test existing code or your current change, or to turn a bug report into a failing test.

It changes no production code. To repair a bug, use [`/toolkit:develop`](develop.md). It is not for test plans, manual
test cases or end-to-end browser suites.

## How it works

`[path, behaviour or bug]` says what to test. A call without it takes that from the conversation, and when nothing there
says, tests the current change: uncommitted files, or the commits that are not on the main branch. When the argument is a
test file, it tests the code of that file and adds the new cases there.

Claude looks how your project tests, lists the behaviours and takes each expected value from what the code should do, not
from what it returns. It writes each test at the cheapest level that can show the fault. Then it breaks the code once for
each behaviour that matters, in a copy outside the project, to see that the test can fail.

A test that shows a bug stays failing. Its expected value is not changed, and it is not skipped unless you ask.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- What to test, when there is nothing to take it from. Then it stops.
- `Test runner`, when the project has no tests and its language has no runner built in.
- Which behaviour is right, when the sources disagree or say nothing.
- `Tests OK?`, with one line for each behaviour: write them, add or drop some, or talk it through. It is left out for one
  or two cases, and inside a larger task that already names the behaviours.
- `Blockers`, when the reviewer still has some after two rounds: you take over, one more repair and round, accept them,
  or talk it through.
- `Next?`: [`/toolkit:submit`](submit.md), repair the bugs with `/toolkit:develop`, nothing, or talk it through.

## What it changes

It writes test files. Tests write only to a database made for tests, never to the one you develop with. To see a test
fail it breaks a copy, not your working tree.

As one step of a larger task, such as [`/toolkit:develop`](develop.md), it may then fix in the changed code what the tests
found.

## Example

```text
/toolkit:write-tests the rate limit refuses the request after the limit
```

Claude reads how the project tests, writes the cases at the limit and next to it, runs them, breaks the limit in a copy
to see them fail, and has `toolkit:reviewer` judge the result. The summary starts with the bugs it found.

## Limits

- Code that cannot be tested without a change is named, with the smallest change that would open it.
- Code without a decision, such as getters or plain data, gets no test.
- When a service that a test needs cannot be started, the test is written anyway, and the summary says first that it has
  not run.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question.

## Related

- [`/toolkit:develop`](develop.md) writes the tests of its own change and repairs bugs.
- [`toolkit:reviewer`](../agents/reviewer.md) judges the tests, see [Who reviews](../how-it-works/reviews.md).
- [`toolkit:mutation-tester`](../agents/mutation-tester.md) checks, when you ask for it, whether the tests would notice a
  bug. When they are green, the summary names it with what it costs.
