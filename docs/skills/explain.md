# /toolkit:explain

`/toolkit:explain` gives an overview of a module, a flow or a whole repository to someone who is about to change it.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:explain <path, module or flow>` |
| Loads by itself | Yes, when you ask for an overview, a walkthrough or an introduction to a part of the code |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/explain/SKILL.md) |

## When to use it

Use it before you plan a change in code that you do not know.

It is not for a question about one function, line or error, which gets a direct answer: just ask it. It is not for a
review, which is [`/toolkit:pr-review`](pr-review.md), or for a change, which is [`/toolkit:develop`](develop.md).

## How it works

`<path, module or flow>` is the target. A call without it takes the target from the conversation, or explains the whole
repository when nothing there names a part. A name that matches nothing gets the closest names instead of an overview of
a guess.

For a part you get what it is responsible for, its entry points, one real flow followed through the code, who uses it,
where its state lives, where a new case plugs in, what the tests cover, the hardest logic and what breaks without an
error. For a whole repository you get a map: the parts, how they connect, where a run starts and how to test it.

Every statement about behaviour carries its file and line, and what was concluded without reading is marked. The answer
stands in the conversation, in about 600 words.

## What it asks

A question is a dialog, see [When it asks](../how-it-works/questions.md).

- `Target`, when several parts match and the conversation points to none.
- Whether to replace an existing file, when you asked it to save the overview there.

## What it changes

Nothing in your repository. It saves the overview to a file only when you ask.

## Example

```text
/toolkit:explain the checkout flow
```

Claude searches paths, routes and configuration for the name, follows the flow from the input to what is stored and what
goes back, searches for its callers, and answers with the flow as numbered steps.

## Limits

- It explains. It does not judge or repair what it finds.
- When there is more than fits, it keeps what a change would trip over and offers the rest.
- Code that looks odd is called a mistake only after it looked for the reason, and its own guess is marked as one.

## Related

- [`/toolkit:plan`](plan.md) and [`/toolkit:develop`](develop.md) change what you have read about.
- [`/toolkit:history`](history.md) finds why something was decided in an earlier session.
- [`/toolkit:tour`](tour.md) goes through the riskiest places of a change you made, before the pull request.
