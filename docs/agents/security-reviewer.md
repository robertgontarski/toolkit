# toolkit:security-reviewer

`toolkit:security-reviewer` reviews whether a change opens or exposes a security hole.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `high` |
| Source | [`security-reviewer.md`](../../plugins/toolkit/agents/security-reviewer.md) |

## When it runs

In every review with [`/toolkit:pr-review`](../skills/pr-review.md), also when the change seems to have nothing to do with
security. In the workflow a fresh agent of the same kind checks its blockers and warnings.

It looks at a change, not at a whole branch of code by itself: for that use the built-in `/security-review`.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

It loads [`/toolkit:security`](../skills/security.md), the skill for each language and, for CI and containers,
[`/toolkit:devops`](../skills/devops.md). It reads how the neighbouring code checks access and input. In every review it
says that it looked at:

- injection: input that becomes part of SQL, a command, a path, a template or HTML,
- who may do what: a route without sign-in, an object loaded without checking its owner,
- input at the border: type, range, length and format, and uploads,
- secrets and personal data in logs, errors and answers.

It also looks for secrets in the code, weak crypto, unsafe reading of foreign data, missing protection against foreign
sites, and new packages. A blocker names the attack: who sends what, and what they get.

## What it asks

Nothing. What depends on something outside the repository becomes a question that names it.

## What it changes

Nothing. It has no tool that edits files. It never prints a secret that it finds, only its place and kind.

## Example

```text
/toolkit:pr-review 12
```

When the change adds a route that loads an order by its id, this agent looks for the check of its owner and reports a
missing one as a blocker, with the request that would get somebody else's order.

## Limits

- For a new package it looks for known vulnerabilities only when the session can read the web, and says when it could not.
- It is a review, not a proof that the change is secure.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`/toolkit:security`](../skills/security.md) holds the rules it checks against.
- [`toolkit:code-reviewer`](code-reviewer.md) reviews correctness.
