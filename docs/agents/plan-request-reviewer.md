# toolkit:plan-request-reviewer

`toolkit:plan-request-reviewer` judges whether a plan, carried out as written, gives you what you asked for.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:plan`](../skills/plan.md) and [`/toolkit:develop`](../skills/develop.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`plan-request-reviewer.md`](../../plugins/toolkit/agents/plan-request-reviewer.md) |

## When it runs

- Every time [`/toolkit:plan`](../skills/plan.md) has written or changed a plan, together with
  [`toolkit:plan-repo-reviewer`](plan-repo-reviewer.md).
- When [`/toolkit:develop`](../skills/develop.md) is about to carry out a plan that both have not approved in its present
  version. In a plan that you wrote, its own goal, criteria and scope count as approved.

It leaves paths, commands and the order to [`toolkit:plan-repo-reviewer`](plan-repo-reviewer.md). Finished work is judged
by [`toolkit:reviewer`](reviewer.md).

## What it gets

The request, your answers and the approved goal word for word, the blockers you accepted, the path of the plan, the
repository, the branch, the commit, the files that were already changed, and the number of the round. In the second round
also the earlier findings and what was done about each.

## What it does

It reads the project instructions and the plan, and loads the skills whose subject the plan touches, also your own. A
blocker is, for example:

- a criterion or a part of the scope that differs from what you approved,
- a criterion that no step really delivers, or a part of the request that is missing,
- a step, dependency or behaviour that nobody asked for,
- a decision that is yours and was taken without saying so,
- a criterion, or the way it fails, that no planned test would notice,
- a business rule, the clock or a call to another service in a class that should only load and store,
- input from outside, roles or secrets without a step or a test for the refused case,
- a schema change that breaks the running version, a step that loses data without a way back,
- a payment, message or call that can happen twice or get lost.

It answers `VERDICT: approve` or `VERDICT: revise` with the path of the plan and numbered findings.

## What it asks

Nothing. It has no dialog, and its findings go to the skill that started it.

## What it changes

Nothing. It edits no file and runs no command that writes, installs, builds or tests. The hook
[`review`](../hooks/review.md) keeps its verdict for this version of the plan.

## Example

```text
/toolkit:plan Limit requests per IP
```

Claude shows you the brief, and after your yes writes the plan and starts both plan reviewers. This one compares the steps
and their tests with the criteria you approved, such as what happens at the limit.

## Limits

- Without the request or the approved goal it judges nothing and says so.
- It does not judge the approved goal itself, or how the plan is worded.
- A plan has two rounds. Blockers that are left are yours to decide.

## Related

- [`toolkit:plan-repo-reviewer`](plan-repo-reviewer.md) judges the same plan against the repository.
- [`/toolkit:plan`](../skills/plan.md) and [`/toolkit:develop`](../skills/develop.md) start it.
- The hook [`review`](../hooks/review.md) keeps the verdict.
- [Who reviews](../how-it-works/reviews.md).
