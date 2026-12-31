# /toolkit:develop

`/toolkit:develop` carries out a code change with its tests, has it judged by an independent reviewer, and never
commits.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:develop <what to build, change or fix, or a plan file> [--loop or --flow]` |
| Loads by itself | Yes, when you ask to build, fix, restructure or update something, or to carry out a plan |
| Agents | [`toolkit:reviewer`](../agents/reviewer.md) after every change. [`toolkit:developer`](../agents/developer.md) for work that agents write. [`toolkit:step-checker`](../agents/step-checker.md) for each step of a loop. [`toolkit:plan-repo-reviewer`](../agents/plan-repo-reviewer.md) and [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) for a plan that lacks their approval. With `--flow`, the workflow [`toolkit:develop-flow`](../workflows/develop-flow.md). [`toolkit:mutation-tester`](../agents/mutation-tester.md) only when you ask for it |
| Needs | git. `python3` for the check of a plan and for the loop. The Workflow tool for `--flow` |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/develop/SKILL.md) and its `references/` |

## When to use it

Use it for a feature, a bug fix, a refactoring, a migration, a dependency update, or a plan file.

It is not for a typo or an edit that you dictate, for a question, for a review, or for a plan alone. For those, say what
you want, or call [`/toolkit:pr-review`](pr-review.md) or [`/toolkit:plan`](plan.md). When you only want tests,
[`/toolkit:write-tests`](write-tests.md) changes no production code.

## How it works

- `<what to build, change or fix, or a plan file>` is the task in your words, or the path of a plan. A call without it
  takes the task from the conversation, or asks.
- `[--loop or --flow]` is optional and names a way of working that goes on by itself. With `--loop` every step of a plan
  goes to a fresh agent, another one checks what it wrote, and this conversation leads them. With `--flow` the steps and their checks run in a workflow,
  outside of the conversation. A mode that you name comes first in the question about the mode, as the recommended one.
  When the task has no plan file yet, Claude writes one first, as [`/toolkit:plan`](plan.md) does.
  [Loop and flow](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/) explains both.
- Without a flag you choose in the question about the mode: this conversation or agents, and with a plan file also the
  loop and the workflow.

Claude reads the task and the code, asks you to start, writes the test before the code, runs the checks of your project,
executes the new behaviour and one way it can fail, has the change judged, and sums it up. Under the summary, also when
you take over, one sentence names [`/toolkit:tour`](tour.md), which takes you through the riskiest places of the change
before the pull request. The guide [Carry out a change](https://robertgontarski.github.io/toolkit/guides/develop/) shows
each stage, and what a bug, a refactoring or a migration adds to it.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md). When you said beforehand not to ask, it
takes its own advice and lists it at the end. It still asks before what you have not approved.

Before the first edit:

- What to do, when neither the call nor the conversation says.
- Which repository owns the route, page, event or job that would lead to the new code, when there is none.
- The fields of an existing API, event or table, when no source gives them.
- What the request leaves open and you would notice, and a better solution with its cost.
- `Start?`, with the kind of work, the files, the interfaces, the files it leaves alone, the tests, the checks and the
  assumptions: yes, change something, stop, or talk it through.
- `Mode`: in this conversation or an agent for each part. With a plan file also the loop and the workflow. It is left out
  when only one file and its test change.
- `Branch`, only on a protected, default or shared branch, one with commits of other work, or a detached HEAD: a new
  branch, stay, or talk it through.

On the way:

- Before anything you have not approved: a new dependency, a changed public interface, a file outside the scope, lost
  data, or a choice with lasting consequences.
- What to do after a hook or you refused something and no way on was named.
- `Check red`, when a check stays red: you take over, it tries again, or talk it through. After the workflow you can also
  have the plan changed.
- With a plan: a placeholder or a correction that changes what gets built, a check that is red before the work, a step
  for a person (done, skip it, later, talk it through), a plan that turns out wrong, and `Put back?` when a step that was
  begun is dropped.
- When the work goes on later: where to work, when the branch no longer fits, a ticked step that is missing in the code,
  and the mode again.
- With agents: the decision that an agent handed back, and `Step failed`: try again, skip, stop, or talk it through.
- With a loop: a decision that [`toolkit:step-checker`](../agents/step-checker.md) returns, because a step has taken it
  and neither the plan nor its notes settle it, and `Whose?` when a file changed outside of a step and the report of the
  agent does not name it: yours, so it stays, not yours, so an agent takes it out, or talk it through.
- With a loop or the workflow: before it takes over the loop of another session, and how to go on when the workflow does
  not load or you stopped it.
- For a bug: a missing input or expected behaviour, each database query before it runs, a test that cannot be written, an
  older test that expected the bug, a fix that needs a third production file, and `Disclosure` when somebody could abuse
  the bug.
- For a refactoring: which symbol is meant when the name fits several, uncommitted changes in its files, and `Safety net`
  when tests are missing.
- For a dependency: which one and how far, which lock file counts, a higher minor or major version, and `Install?`.
- For a migration `Migration?`, before any file is written.
- For CI, containers and infrastructure: whether the project should get a kind of file that it does not have yet, and
  `terraform plan`, which reads the live environment.
- For something users see: `Design`, when a named design cannot be read, and a click that pays, sends, deletes or
  uploads something.

After the work:

- The questions of the reviewer.
- `Blockers`, when some are left after two rounds: you take over, one more repair and round, accept them, or talk it
  through.
- `Next?`: [`/toolkit:submit`](submit.md), [`/toolkit:pr-review`](pr-review.md), not yet, or talk it through.

## What it changes

It changes code and tests in your working tree, and the documents that the change makes untrue. Changes that you had not
committed stay yours. After your yes it creates a branch. With a plan file it ticks the steps and writes the branch, the
starting commit and its notes into the plan. Copies of files that are made before a step changes them, and in a loop the
reports of the agents, go into a temporary directory outside of the repository.

It never commits, pushes or opens a pull request, also when the task asks for it, and it never deploys or migrates a
shared database. It does not weaken a check to make it pass, and it undoes its own edits by editing, not with
`git restore` or `stash`.

## Example

```text
/toolkit:develop docs/plans/rate-limit.md
```

Claude checks the plan, and has both plan reviewers judge it unless they approved this version already. It asks `Start?`
and `Mode`, then does the steps in order and ticks each one when its checks pass. At the end `toolkit:reviewer` judges
the whole change, and `Next?` shows what works now, the checks and every open finding.

## Limits

- The review has two rounds. Blockers that are left are yours to decide.
- A step that needs a person is not done for you, and an unattended run stops there.
- The workflow needs the Workflow tool. Without it Claude says so and asks for the mode again.
- Agents cost more, because each reads the code again. A loop takes two for every step, one of them on Opus.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question.

## Related

- [`/toolkit:plan`](plan.md) writes the plan file.
- [`/toolkit:tour`](tour.md) takes you through the riskiest places of the change.
- [`/toolkit:submit`](submit.md) commits the result.
- [`/toolkit:pr-review`](pr-review.md) reviews it with several specialists.
- [`toolkit:developer`](../agents/developer.md), [`toolkit:step-checker`](../agents/step-checker.md),
  [`toolkit:reviewer`](../agents/reviewer.md) and the workflow [`toolkit:develop-flow`](../workflows/develop-flow.md),
  see [Who reviews](../how-it-works/reviews.md).
- [`toolkit:mutation-tester`](../agents/mutation-tester.md) checks, when you ask for it, whether the tests of the change
  would notice a bug. When they are green, the summary names it with what it costs.
