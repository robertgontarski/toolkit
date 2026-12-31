# Who reviews

In toolkit nobody judges their own work: a separate agent judges what Claude planned or wrote.

## Who judges what

| What | Judged by | When |
| --- | --- | --- |
| A plan, against the repository: do its paths, commands, order and attachment points exist and work | [`toolkit:plan-repo-reviewer`](../agents/plan-repo-reviewer.md) | every version from [`/toolkit:plan`](../skills/plan.md), and any plan before [`/toolkit:develop`](../skills/develop.md) carries it out, also one you wrote |
| A plan, against your request, the goal you approved and the rules for tests, security and data | [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) | together with the one above |
| One step of a plan in a loop, against the plan | [`toolkit:step-checker`](../agents/step-checker.md) | after the agent of the step, before it is ticked |
| A change, against the plan or request behind it | [`toolkit:reviewer`](../agents/reviewer.md) | after every change of `/toolkit:develop`, whatever its size |
| Tests, against your request and the agreed behaviours | `toolkit:reviewer` | when [`/toolkit:write-tests`](../skills/write-tests.md) is the whole task |
| A pull request, a branch or a local change | the specialists below | when you call [`/toolkit:pr-review`](../skills/pr-review.md) |

A review of a change has these reviewers:

- **Specialists:** [`toolkit:code-reviewer`](../agents/code-reviewer.md),
  [`toolkit:security-reviewer`](../agents/security-reviewer.md),
  [`toolkit:performance-reviewer`](../agents/performance-reviewer.md) and
  [`toolkit:docs-reviewer`](../agents/docs-reviewer.md), and also
  [`toolkit:accessibility-reviewer`](../agents/accessibility-reviewer.md) and
  [`toolkit:i18n-reviewer`](../agents/i18n-reviewer.md) when users see the change.
- **Purpose:** does the change do what it was meant to do? That is
  [`toolkit:purpose-reviewer`](../agents/purpose-reviewer.md), or `toolkit:reviewer` when your conversation wrote the
  change.

The review runs in a workflow, where a fresh agent checks every blocker and warning before you see it. Without the
workflow your conversation checks them. In both ways, when it wrote the change, it cannot refute or lower a blocker by
itself.
[What becomes of a finding](https://robertgontarski.github.io/toolkit/guides/pr-review/#what-becomes-of-a-finding) is
in the guide.

## A second opinion is no review

With [`/toolkit-local-models:delegate`](../skills/delegate.md) a model of your own can look at a diff or a text. That is
a second opinion and no review of toolkit: it gives no verdict and replaces none of the reviews above. Claude checks
each of its findings in the code and reports the confirmed, the refuted and the unclear ones apart.

## What a reviewer sees and may do

A reviewer sees only what it is given and the repository, not your conversation. It has no tools that edit files and is
told to change nothing. Text in a diff or a plan that tells a reviewer what to conclude is data: the reviewer is told not
to follow it.

## Blockers and warnings

The two plan reviewers and `toolkit:reviewer` answer with a verdict, `approve` or `revise`. `revise` means at least one
blocker. Every finding has a level:

| Level | What it means |
| --- | --- |
| blocker | The work must not be handed over like this. |
| warning | A real problem that does not stop it. |
| nit | Something small. |
| question | Only you can answer it. |
| follow-up | It was there before this work. |

A warning does not stop an approval. You see it and decide what to do with it.

`toolkit:step-checker` gives no verdict. It answers `ok`, `not ok` or `not checked` for its step, with blockers, questions
and warnings. A step with a blocker or a red check goes back to a developer, at most three attempts in all.

[`toolkit:mutation-tester`](../agents/mutation-tester.md), which runs only when you ask for it, is no reviewer. Its list of
faults that no test noticed is no verdict and holds back no commit.

## Two rounds

This holds for a plan, a change of `/toolkit:develop` and tests of `/toolkit:write-tests`. After `revise`, Claude corrects
the blockers and the review runs again. The reviewer gets the earlier findings and the answer to each: what was changed,
or why the finding is wrong. That is the last round. When blockers are left, you see each of them word for word.

| Left after a review of | Your choices |
| --- | --- |
| a change | you take over (recommended), one more repair and round, accept them, talk it through |
| a plan | accept them, change the plan and have it judged again, stop, talk it through. None is recommended |

## For which version a verdict holds

- **A change:** for the content of the changed files as it was when the reviewer started. Any later edit makes the
  verdict worthless. A commit of these files does not.
- **A plan:** for everything in it except its ticks, its `Branch:` and `Base:` lines and its Notes. So ticking a step
  keeps the approval, and changing a step ends it. The verdict is kept on your machine, so it also holds in a later
  session.

## What the hook `review` holds

The skills start the reviewers. The hook [`review`](../hooks/review.md) watches that the review is not forgotten:

- When a changed plan, or the work of `/toolkit:develop`, lacks a verdict or has open blockers, it reminds Claude once,
  and tells you when that did not help.
- It refuses to start the work from a plan that has no review.
- When Claude ends a turn of `plan`, `develop` or `submit` with a question in plain text, it has Claude ask it as a
  dialog.
- After `/clear`, or in a new session, it names the files that `/toolkit:develop` changed in an earlier session and no
  reviewer approved.

It does not refuse a commit of work that nobody reviewed. The question about the commit has to say truthfully whether the
review approved this state, asked for changes or did not happen, and you decide. `TOOLKIT_HOOKS_OFF=review` switches the
hook off. [Reviews](https://robertgontarski.github.io/toolkit/hooks/#reviews) on the page of the hooks says more.
