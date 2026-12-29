# /toolkit:plan

`/toolkit:plan` writes an implementation plan to a file in your repository, and changes no code. You approve the goal
first, and two reviewers judge the plan.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:plan <what to build, change or fix>` |
| Loads by itself | Yes, when you ask for a plan of a change, such as "plan this" or "how would you split this up" |
| Agents | [`toolkit:plan-repo-reviewer`](../agents/plan-repo-reviewer.md) and [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) |
| Needs | git. `python3` for the check of the plan's form, without which the plan is reported as not checked |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/plan/SKILL.md) and its `references/` |

## When to use it

Use it for a plan of a change, also when the work starts right afterwards. Whoever carries the plan out sees the file and
the repository, not your conversation, so a later session, another worktree or an unattended run can follow it.

It is not for estimates or test plans. When the work itself is what you want,
[`/toolkit:develop`](develop.md) carries it out. When you cannot choose between options yet,
[`/toolkit:decide`](decide.md) compares them.

## How it works

`<what to build, change or fix>` is the task. A call without it takes the task from the conversation, or asks what to
plan.

Claude reads the code and runs the checks of your project once, asks what changes the result, has you approve the goal
and the scope, writes the steps with a check for each, and has two reviewers judge every version. The guide
[Plan a change](https://robertgontarski.github.io/toolkit/guides/plan/) shows each stage and what stands in the file.

In the plan mode of Claude Code your approval of the goal and both reviewers come first too, and the plan is then also
saved under `docs/plans/`.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- What to plan, when neither the call nor the conversation says.
- Whether to run `/toolkit:agents-md`, when the project has no instructions for agents or the code contradicts them.
- The text or a picture of a ticket or design, when this session has no tool to read it.
- Which repository owns the place that will reach the new code, when it is not in this one.
- The shape of another service's API, when no schema, code or recorded response gives it.
- What changes the plan and neither the code nor the habits of the project settle, such as who may do it, what happens
  to existing data, a new library, or sync against async. It may offer a better solution with its cost.
- `Brief OK?`, with the goal, whom it is for, what is in and out of scope, the acceptance criteria and the assumptions:
  approve and plan it, change it, or talk it through. No file is written before your yes.
- A finding of a reviewer that is yours to decide, and the brief again when the goal, the scope or a criterion changes.
- `Plan open`, when blockers are left after two rounds: accept them, change the plan, stop, or talk it through. None is
  recommended.
- `Next?`: save the plan, change it, or talk it through. It does not offer to start the work.

## What it changes

It writes the plan file and nothing else: no code, branch, installed package or commit. The file is
`docs/plans/<slug>.md`, or lies where your project keeps plans, never below `.claude/`. On a protected branch it is
always `docs/plans/`. A plan that exists under that name is not overwritten.

The checks of your project that it runs once are only those that write to no shared database or service.

## Example

```text
/toolkit:plan Limit requests per IP
```

Claude reads the code that the limit would attach to, and asks what the code does not settle. It shows the brief in
`Brief OK?`. After your yes it writes the plan to a file in `docs/plans/`, checks its form, starts both reviewers, and
asks `Next?` with their verdicts and the titles of the steps. You start the work with `/toolkit:develop <plan>`.

## Limits

- After a second round of review the blockers that are left are yours to decide.
- The approval belongs to the version that was judged. A later change of the plan goes through both reviewers again.
- Another worktree sees only committed files, so it does not see a new plan until you commit it.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question.

## Related

- [`/toolkit:develop`](develop.md) carries out the plan.
- [`/toolkit:decide`](decide.md) weighs options that are open, and [`/toolkit:adr`](adr.md) records a decision that is
  costly to take back.
- [`/toolkit:agents-md`](agents-md.md) writes the instructions that the plan reads.
- [`toolkit:plan-repo-reviewer`](../agents/plan-repo-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) judge the plan, see
  [Who reviews](../how-it-works/reviews.md).
