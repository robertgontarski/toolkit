# toolkit:plan-repo-reviewer

`toolkit:plan-repo-reviewer` judges a plan against the repository before anybody works from it.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:plan`](../skills/plan.md) and [`/toolkit:develop`](../skills/develop.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`plan-repo-reviewer.md`](../../plugins/toolkit/agents/plan-repo-reviewer.md) |

## When it runs

- Every time [`/toolkit:plan`](../skills/plan.md) has written or changed a plan, together with
  [`toolkit:plan-request-reviewer`](plan-request-reviewer.md).
- When [`/toolkit:develop`](../skills/develop.md) is about to carry out a plan that both have not approved in its present
  version, also one that you wrote.

It does not judge whether the plan does what you asked for, which is the job of
[`toolkit:plan-request-reviewer`](plan-request-reviewer.md), and it does not judge finished work, see
[`toolkit:reviewer`](reviewer.md).

## What it gets

The request, your answers and the approved goal word for word, the blockers you accepted, the path of the plan, the
repository, the branch, the commit, the files that were already changed, and the number of the round. In the second round
also the earlier findings and what was done about each.

## What it does

It asks one thing: can a person or an agent who has only this file carry it out in this repository, without asking again
and without getting stuck? It reads the project instructions, the plan, every file the plan wants to change and the
closest similar code. A blocker is, for example:

- a path, function or command that does not exist and is not marked as new,
- a feature that nothing will reach, because no route, page, event or command leads to it,
- a check that this project cannot run, or that passes already before its step,
- a step that needs something from a later one, or leaves the project broken in between,
- an interface that two steps share without its exact shape,
- a step that breaks a rule of the project,
- a field or endpoint of another service without a named source,
- a step that needs a person but does not say so,
- a vague step or a placeholder, such as `TBD`.

It answers `VERDICT: approve` or `VERDICT: revise` with the path of the plan and numbered findings.

## What it asks

Nothing. It returns a verdict. What is yours to decide about a finding, your conversation asks.

## What it changes

Nothing. It has no tool that edits files, and it runs no command that writes, installs, builds or tests. The hook
[`review`](../hooks/review.md) keeps its verdict for this version of the plan.

## Example

```text
/toolkit:plan Limit requests per IP
```

After the plan is written, Claude starts both plan reviewers at once. This one looks whether the files and commands of
the steps are there. A `revise` with a blocker leads to a corrected plan and a second round.

## Limits

- When the repository, branch or commit differ from the prompt, that is its only finding.
- It checks the plan, not the quality of the code that the plan names.
- A plan has two rounds. Blockers that are left are yours to decide.

## Related

- [`toolkit:plan-request-reviewer`](plan-request-reviewer.md) judges the same plan against your request.
- [`/toolkit:plan`](../skills/plan.md) and [`/toolkit:develop`](../skills/develop.md) start it.
- The hook [`review`](../hooks/review.md) keeps the verdict.
- [Who reviews](../how-it-works/reviews.md).
