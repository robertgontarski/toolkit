# /toolkit:tour

`/toolkit:tour` takes you through the riskiest places of a finished change, and says why each was done so. It changes
nothing and replaces no review.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:tour [path; empty for the whole change]` |
| Loads by itself | Yes, when you want to understand your change before a pull request, such as "take me through my change" |
| Agents | None |
| Needs | git, and `python3` for the search of earlier sessions |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/tour/SKILL.md) |

## When to use it

Use it when Claude wrote a change, or a part of it, and you have to answer for it: before you open the pull request, go
through what could cost the most if it is wrong.

It is not for an overview of code that you did not change, which is [`/toolkit:explain`](explain.md), for a verdict on a
change or for the pull request of somebody else, which is [`/toolkit:pr-review`](pr-review.md), or for a repair, which is
[`/toolkit:develop`](develop.md).

## How it works

The change is your branch against its base, with what is not committed, also new files. A path narrows it to what lies
under it.

It picks at most five places by what a mistake would cost and how hard it is to notice or undo, such as money, rights,
lost data, what cannot be taken back, two things at once, an interface that others use, or behaviour without a test. The
costliest comes first, and fewer are shown when fewer matter.

Each place is one dialog with four parts:

- `Where`: the file and the line.
- `What it does`: the behaviour.
- `If it is wrong`: what would go wrong. A suspected mistake is named here.
- `Why so`: the reason and where it is recorded. It comes from your answers in the session, the plan, decision records,
  comments and commit messages, and in a session that did not write the change also from
  [`/toolkit:history`](history.md). Without a record it says so, and a guess is marked as one.

You can ask about a place, also by typing your question right into the dialog. It is answered from the code before the
next place comes. You can stop at any place. At the end it names the suspected mistakes and the places it did not show.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- `Place`, at each place: the next place, stop here, or ask about this place. At the last place it is done, or ask about
  this place.
- `Base`, when it is not clear what the branch was cut from.
- `Whose?`, when you name a pull request and it is not clear whose it is.

## What it changes

Nothing: no file, commit, branch, ticket or comment. It runs no test and no code of your project.

## Example

```text
/toolkit:tour
```

Claude reads your change and shows the first place, for example a refund that is sent with an idempotency key: its file
and line, what would go wrong if the key were lost, and why the key is stored before the call, with the section of the
plan that says so. You ask what happens after a timeout, read the answer, and go on.

## Limits

- It is no review. It does not look for bugs, and a place that it does not show may still be wrong.
- It asks you nothing about what you understood, keeps no score and blocks nothing.
- It gives a reason only where one is recorded.
- It covers the branch that is checked out, and only your own work.
- Without the dialog tool, as in `claude -p`, it ends its turn with one place and the question.

## Related

- [`/toolkit:pr-review`](pr-review.md) judges the change.
- [`/toolkit:develop`](develop.md) repairs what a tour made you suspect.
- [`/toolkit:explain`](explain.md) explains code before you change it.
- [`/toolkit:history`](history.md) finds why something was decided in an earlier session.
- [`/toolkit:submit`](submit.md) commits the change and opens the pull request.
