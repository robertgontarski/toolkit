# /toolkit:decide

`/toolkit:decide` helps you choose between two or more real options, by your own goals and arguments. It changes
nothing.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:decide <the decision and its options>` |
| Loads by itself | Yes, when you cannot decide and want to weigh options, such as "A or B?" |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/decide/SKILL.md) |

## When to use it

Use it for a choice such as a library, a boundary between modules, a data model, sync or async, or build or buy.

It is not for a decision that is already made, which [`/toolkit:adr`](adr.md) records, for a plan of the work, which is
[`/toolkit:plan`](plan.md), for a question of fact, or for a detail that the conventions of your project settle.

## How it works

`<the decision and its options>` says what is to be decided. A call without it takes the decision from the conversation,
or asks.

You choose how to work:

- **Option by option:** you name your goals, then what speaks for and against each option, and only then Claude answers.
  Until your last answer it gives no judgement or hint, because that would bend what you say.
- **A finished comparison at once:** you name your goals and get the comparison.

The answer holds your goals, each of your arguments with whether it holds, what you did not mention, every option against
the same criteria, and a conclusion. It recommends one option only when that follows from what you said matters most,
and otherwise names the fact that would settle it. Every option has a cost, also the recommended one.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- What is to be decided, or what the options are, when that is unclear.
- With only one option, whether there is another one you could really take, such as leaving things as they are.
- `How?`: option by option, a finished comparison, or talk it through. It is left out when your request says which.
- `Goals`: what a good outcome is, what must not be given up, and what matters most.
- `Upsides` and then `Downsides` of each option, one after the other.
- `Next?`: record the decision, plan the work, leave it at that, or talk it through.

## What it changes

Nothing: no file, branch, package or ticket. It reads the repository and documentation, and gives the source of each
fact it rests on.

## Example

```text
/toolkit:decide Redis or a table in Postgres for the job queue
```

Claude asks how you want to work and what matters to you, hears what you see for and against each option, looks at the
code that would change, and writes the comparison. From `Next?` it can go on to `/toolkit:adr` or `/toolkit:plan`.

## Limits

- One option is nothing to weigh, and it invents no rival for it.
- It gives no points, totals or weights.
- The choice stays yours. Its recommendation is not your decision.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question.

## Related

- [`/toolkit:adr`](adr.md) records what you chose.
- [`/toolkit:plan`](plan.md) plans the work.
- [`/toolkit:explain`](explain.md) shows the part of the code that the choice touches.
