# toolkit:pr-review-flow

`toolkit:pr-review-flow` reviews a change with several specialists outside of your conversation and saves one report.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) |
| Agents | [`toolkit:code-reviewer`](../agents/code-reviewer.md), [`toolkit:security-reviewer`](../agents/security-reviewer.md), [`toolkit:performance-reviewer`](../agents/performance-reviewer.md), [`toolkit:docs-reviewer`](../agents/docs-reviewer.md), [`toolkit:accessibility-reviewer`](../agents/accessibility-reviewer.md), [`toolkit:i18n-reviewer`](../agents/i18n-reviewer.md), [`toolkit:purpose-reviewer`](../agents/purpose-reviewer.md), [`toolkit:reviewer`](../agents/reviewer.md) and [`toolkit:report-writer`](../agents/report-writer.md) |
| Arguments | `root`, `folder`, `base`, `head`, `branch`, `own`, `ui`, `diff`, `read`, `rules`, `run`, `purpose`, `checks`, `skip`, `approved`, `earlier`, `groups`, `language` |
| Source | [`pr-review-flow.js`](../../plugins/toolkit/workflows/pr-review-flow.js) |

## When it runs

It is the usual way of a review with [`/toolkit:pr-review`](../skills/pr-review.md), so there is no question about it.
The review happens in your conversation instead when the session has no Workflow tool, when the start or the run ends with
a technical error, when `claude -p` is refused the start, or when you or a permission rule refused or stopped the run and
you choose to review there.

Do not start it yourself: it needs arguments that the skill prepares.

## What it gets

| Argument | What it is |
| --- | --- |
| `root` | the absolute path of the repository |
| `folder` | the absolute path of a new directory outside the repository, for the report |
| `base` | the base commit |
| `head` | the commit under review, or `work tree` for your local change |
| `branch` | the branch |
| `own` | whether your conversation wrote the change, also only a part of it |
| `ui` | whether users see the change |
| `diff` | the commands that together show the whole change |
| `read` | how to read and search the version under review |
| `rules` | how to read the project instructions as they are at the base |
| `run` | whether code may run, and how |
| `purpose` | what the change was meant to do, word for word with its source, or nothing |
| `checks` | every check with its result, and whether it failed before the change |
| `skip` | changed files that are yours and no part of the change |
| `approved` | the commits you approved, needed only with `own` |
| `earlier` | the findings of an earlier review and what you decided to leave, or nothing |
| `groups` | optional: for a very large change, groups of files with a name each |
| `language` | the language of your conversation |

## What it does

It has three phases, which `/workflows` shows:

1. **Review.** One agent judges the purpose: [`toolkit:reviewer`](../agents/reviewer.md) for your own work, otherwise
   [`toolkit:purpose-reviewer`](../agents/purpose-reviewer.md). The code, security, performance and documentation reviewers
   run at the same time, and with `ui` also those for accessibility and translation. With `groups` each specialist runs
   once per group. A reviewer whose answer cannot be used is asked once more, and then named as not reviewed.
2. **Check.** For each reviewer with blockers or warnings a fresh agent of the same kind confirms, refutes or lowers them,
   or marks them as not settled. One that nobody could check stays, marked `[unverified]`. With `groups` one more agent
   settles the questions that need the files of two groups.
3. **Report.** [`toolkit:report-writer`](../agents/report-writer.md) merges duplicates and writes the summary, then saves
   the report.

The script works out the verdict itself, and the first of these that fits counts:

- `none` when at least two reviewers failed,
- `blocked` when a blocker is left, or a check failed that did not fail before the change,
- `open` when a possible blocker is not settled,
- `mergeable` otherwise.

## What it asks

It has no dialog. What [`/toolkit:pr-review`](../skills/pr-review.md) asks stands on its page. Outside of auto mode Claude
Code asks before each start, unless the permission rule `Workflow(toolkit:pr-review-flow)` allows it.

## What it changes

It changes no file of your project. It saves `report.md` in the directory given as `folder`. For your own work the hook
[`review`](../hooks/review.md) keeps the verdict on the purpose as the one on your work, when the reviewed version is what
lies in your working tree.

## Example

```text
/toolkit:pr-review 12
```

Claude says what is being reviewed and ends its turn. About 16 agents work on an ordinary change. The result brings the
verdict, the numbered list, the refuted blockers and the path of the saved report.

## Limits

- Do not edit the reviewed files while it runs: a file that changes counts as not reviewed.
- The run does not know about a conflict with the target branch or a draft. The skill adds that.
- `claude -p` cannot start it without the permission rule, and waits at most 10 minutes for the result, unless
  `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` allows more.
- A run without a result is gone in a later session, so the review begins again.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) starts it and shows the result.
- [`toolkit:code-reviewer`](../agents/code-reviewer.md), [`toolkit:security-reviewer`](../agents/security-reviewer.md),
  [`toolkit:performance-reviewer`](../agents/performance-reviewer.md),
  [`toolkit:docs-reviewer`](../agents/docs-reviewer.md),
  [`toolkit:accessibility-reviewer`](../agents/accessibility-reviewer.md),
  [`toolkit:i18n-reviewer`](../agents/i18n-reviewer.md), [`toolkit:purpose-reviewer`](../agents/purpose-reviewer.md),
  [`toolkit:reviewer`](../agents/reviewer.md) and [`toolkit:report-writer`](../agents/report-writer.md) work in it.
- [Who reviews](../how-it-works/reviews.md) and the hook [`review`](../hooks/review.md).
