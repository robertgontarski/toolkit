# /toolkit:submit

`/toolkit:submit` commits finished work, pushes the branch and opens or updates its pull request, with a question before
each of the three.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:submit [what to submit, or only the commit]` |
| Loads by itself | Yes, when you ask to commit, push or open a pull request, and before Claude runs `git commit`, `git push`, `gh pr create` or `glab mr create` for you |
| Agents | None |
| Needs | git, and `python3` for the search for secrets. For a pull request `gh` or `glab`, logged in |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/submit/SKILL.md) and its `references/` |

## When to use it

Use it when the work is finished and should leave your working tree: a commit, a push, a pull request, or a merge request
on GitLab.

It does not review, merge, release or deploy, and it is not for questions about commits or changes. To have the change
judged first, use [`/toolkit:pr-review`](pr-review.md).

## How it works

`[what to submit, or only the commit]` says how far to go and what to take along. A call without it goes through all
three steps. With `only the commit`, or a request such as "commit this", it ends after the commit. A step that you leave
out does not end the run.

Claude first looks without changing anything: what is changed, which commits a push would send, which checks ran, whether
a review judged this state, and whether a secret or a leftover is in the diff. Then it asks before each step. The guide
[Commit, push and pull request](https://robertgontarski.github.io/toolkit/guides/submit/) shows what stands in each
question, and [when it asks again](https://robertgontarski.github.io/toolkit/guides/submit/#when-it-asks-again).

On a host other than GitHub or GitLab it commits and pushes, and passes on the link that `git push` printed. When `gh` or
`glab` is missing or not logged in, it commits and pushes, then gives you the command or the link for the pull request.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md). The exact text stands in the question.

Only when it applies, before the first commit or push:

- `Branch`, on a detached HEAD or a protected, default or shared branch: a new branch, stay if it is not protected, or
  talk it through. When the pull request of the branch is merged or closed, it offers a new branch. It asks before it
  touches a branch of somebody else.
- `Secret`, when the search finds one: leave the file out, stop, or talk it through.
- `Guess`, when an added line marks a guess about another service as `UNCONFIRMED-CONTRACT`: confirm the shape first,
  submit it as it is, or talk it through.
- `Checks`, when one failed or a review has open blockers: stop and repair, go on with it named, or talk it through.

The three steps:

- `Commit`, with the whole message, the files, what stays out, and a line each for the checks, the secrets and the
  review: commit it, change it, leave it uncommitted, or talk it through.
- `Push`, with the branch and the commits it sends: push it, keep it local, or talk it through.
- `Pull request`, on GitLab `MR`, with the base, the title and the whole description: create it, change title or text,
  leave it, or talk it through. For an open one `Keep text?` comes first.

Other cases bring a question of their own:

- `Purpose`, when no source says why the change was made. It never invents a reason.
- `Conflict` with the base branch: resolve it, open the pull request with it, stop, or talk it through.
- What to do with changes that you have staged yourself, when a file holds two changes.
- Which template to use, when the project has several and no default.

## What it changes

After your yes for each it makes a commit, pushes the branch and creates or updates the pull request, and it may create a
branch. Only the files of this work go into the commit. Your other changes stay where they are and are not stashed. It
runs checks that have not run, unless they are slow or need something that is missing, and it takes out its own debug
output.

It does not get past a failure with `--force`, `--no-verify`, `--amend` or `git reset`, and no line of a commit or a pull
request credits an AI. A push that overwrites a branch uses `--force-with-lease`, and its question says so.

## Example

```text
/toolkit:submit only the commit
```

Claude fetches, reads the diff and looks for secrets and leftovers. It asks `Commit` with the message and the files, and
after your yes commits them by path. It ends with one line that names the commit, without a push.

## Limits

- The search for secrets knows few formats. Claude reads the diff too.
- When the state is no longer the one you saw, it shows it and asks again.
- A refusal by a hook is final, unless it names the way on.
- Without the dialog tool, as in `claude -p`, it ends its turn with the text and the question, unless the session start
  says that the hook `confirm` is off. Then your request is the yes.

## Related

- [`/toolkit:pr-review`](pr-review.md) reviews the pull request.
- [`/toolkit:develop`](develop.md) makes the change and never commits it.
- [A separate yes for commit, push and pull request](../how-it-works/questions.md#a-separate-yes-for-commit-push-and-pull-request),
  which the hook [`confirm`](../hooks/confirm.md) also holds.
