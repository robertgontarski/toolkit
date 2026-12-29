# /toolkit:pr-review

`/toolkit:pr-review` has specialists review a pull request, a branch or your local change, and says whether it can be
merged. It changes nothing.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:pr-review [PR or MR number, URL or branch; empty for the local change]` |
| Loads by itself | Yes, when you ask to review a pull request, merge request or branch, or whether it is ready to merge |
| Agents | [`toolkit:code-reviewer`](../agents/code-reviewer.md), [`toolkit:security-reviewer`](../agents/security-reviewer.md), [`toolkit:performance-reviewer`](../agents/performance-reviewer.md), [`toolkit:docs-reviewer`](../agents/docs-reviewer.md), and when users see the change [`toolkit:accessibility-reviewer`](../agents/accessibility-reviewer.md) and [`toolkit:i18n-reviewer`](../agents/i18n-reviewer.md). For the purpose [`toolkit:purpose-reviewer`](../agents/purpose-reviewer.md) or [`toolkit:reviewer`](../agents/reviewer.md). In the workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) also [`toolkit:report-writer`](../agents/report-writer.md) |
| Needs | git. `gh` for GitHub or `glab` for GitLab, logged in, for a pull request. The Workflow tool, or else the review runs in your conversation |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/pr-review/SKILL.md) and its `references/` |

## When to use it

Use it to learn whether a change does what it was meant to do and whether it can be merged.

It is not for only hunting bugs in a diff, which the built-in `/code-review` does, or for a security scan, which the
built-in `/security-review` does. To make the change itself, use [`/toolkit:develop`](develop.md).

## How it works

`[PR or MR number, URL or branch; empty for the local change]` says what to review:

- A number or URL names a pull request or merge request.
- A branch name reviews the branch against the target of its pull request, the branch it was cut from, or the default
  branch.
- A call without it reviews the local change, which is everything since the merge base with the default branch, new files
  included.

The version under review is read without switching your branch. The specialists look at the change at the same time. In
the workflow one more agent judges its purpose, and a fresh agent checks every blocker and warning before you see it.
Without the workflow your conversation does both, but it does not judge the purpose of a change that it wrote. The guide
[Review a change](https://robertgontarski.github.io/toolkit/guides/pr-review/) says who looks at what, what becomes of a
finding, and what happens
[without the workflow](https://robertgontarski.github.io/toolkit/guides/pr-review/#without-the-workflow).

The report starts with the verdict, then lists blockers first, numbered, each with its file, line and fix. It ends with
the checks, the counts of each reviewer and what was not checked.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- `Scope`, when neither your request nor the work just done says what to review: everything since the base, only what is
  not committed, a pull request by its number, or talk it through.
- `Run code?`, only when a check has no result and the code is from a fork or an author Claude cannot place: do not run
  it, run it in a copy, or talk it through.
- `Size`, when a very large change falls into more than two groups of files: all groups, only the riskiest, or talk it
  through.
- `Run it?`, when you refused or stopped the workflow, or a permission rule refused it: review here in the conversation,
  stop, or talk it through.
- The base branch and the description, when `gh` or `glab` is missing or not logged in.
- `Next?`: repair findings, comment on the pull request, or go on with `/toolkit:submit` for a local change, nothing
  more, or talk it through.
- `Comment`, with the number and the exact text: post it, on GitHub also on the lines, change it or leave it, or talk it
  through.

## What it changes

It edits no file of your project and does not commit, check out, merge or push. It fetches from your remote, runs the
checks of your project on a local change, and saves the report in a temporary directory.

A comment on the pull request is posted only after you approved its exact text. It approves, requests changes or merges
only when you ask for exactly that.

## Example

```text
/toolkit:pr-review 12
```

Claude reads pull request 12 with `gh` or `glab`, notes what it promises and how its checks went, and starts the review.
When the workflow has finished you get the verdict and the numbered list, then `Next?` when there is something to do.

## Limits

- When two reviewers fail, there is no verdict.
- A failed check means that the change cannot be merged, unless a result from the base shows that it failed before.
- The rules of your project are read as they were before the change, so a change cannot set the rules for its own review.
- When your conversation wrote the change, it cannot refute or lower a blocker by itself.
- At most three nits are listed, and style and praise are left out.

## Related

- [`/toolkit:develop`](develop.md) repairs findings, all or the numbers you name.
- [`/toolkit:submit`](submit.md) goes on with a local change.
- [Who reviews](../how-it-works/reviews.md) and the workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md).
