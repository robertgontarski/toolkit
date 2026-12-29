# /toolkit:side-effects

`/toolkit:side-effects` holds rules for work that cannot be undone or can fail halfway, such as payments and e-mails.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:side-effects` |
| Loads by itself | Yes, when you write, change or review payments, e-mails, calls to other services, queues, jobs or batches |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/side-effects/SKILL.md) and its `references/` |

## When to use it

Use it for payments and refunds, e-mails, calls to other services, webhooks, queues, scheduled jobs and batches where one
item can fail, in any language.

It is not the rules for access or secrets, which are in [`/toolkit:security`](security.md), and the details of libraries
stand in the skill for the language.

## The rules

Claude assumes that every step can fail halfway, run twice or run at the same time as itself. It adds a state, table or
setting only for a failure that has to be handled differently, because a reminder needs less than a charge.

A skill of yours can add to this one, not replace it. In `/toolkit:plan`, `/toolkit:develop`, `/toolkit:write-tests` and
the agents that write or review, yours wins where the two differ, see
[a skill about a subject](https://robertgontarski.github.io/toolkit/guides/own-skills/#a-subject).

### Calls that cannot be undone

- A call gets an idempotency key made from the business event, because a random key for each attempt protects nothing.
- Refused, certainly not done and unknown are three results, because only the second is safe to try again as it is.
- The time a key was first used is stored, because providers forget keys and an unknown charge is then checked first.
- After a definite refusal a new attempt gets a new key, or the provider may repeat the stored refusal.
- When a repeated request fails, an unknown first one stays unknown and keeps its key, because the failure says nothing
  about the first one.
- "Accepted, not final yet" is a state of its own, because it is neither success nor a failed call.
- The key and every field of the request are saved before the call and repeated exactly, because a key stands for one
  request.
- The outcome is saved right after the call, and charging stops when saving fails for several items, because money taken
  without a record is the worst result.
- An unknown outcome gets a way out, a status check, a retry with the same key or a person, because cancelling the order
  does not settle it.
- While one charge is open no other starts for the same thing, enforced in the database, or it can be charged twice.
- There are only as many states as answer "what happens next", each with a way out, so that nothing is skipped for ever.
- Stored work is checked against its parent before it is repeated, because a period may have passed or the order changed.
- What happens to an item several periods late is decided and tested, because charging every missed month at once is a
  business decision.

### When you receive the request

- A create endpoint that moves money or stock takes an idempotency key with a unique constraint, because a broken
  connection during the commit leaves the outcome unknown.
- A repeated key returns the stored result only for the same request, because a different amount under it is an error.

### Loops where one item can fail

- A failed item is recorded and the rest goes on, and the run reports what was not done, so that one item does not stop
  all.
- A failing item gets a limit of attempts or a growing delay and a final state, or it blocks the items after it.
- Only signs that the service itself is ill stop a run early, because a refusal of one item says nothing about the
  others.
- A full disk or a lost network is not recorded as a rejected item, because the item is not at fault.
- Failures are logged with id and cause and a run with little success does not exit with success, so that somebody
  notices.
- A shared step, such as fetching the next item, is retried a few times, so that one lost connection does not end the run.
- Work left from an earlier run or month is picked up or reported, or it is forgotten when the period changes.
- A failed or slow notification never stops or reverses a payment, so it is recorded and sent in a separate step.

### Scheduled jobs

- Two runs are kept apart by a lock or by claiming rows, because they can overlap.
- A job selects everything that is due and not done, because a run can be skipped or repeated.
- Two runs in a row are tested, not only one, because a repeat is where a job charges or sends twice.
- In a queue shared by customers one customer runs a limited number of jobs at a time, or one of them holds up the rest.

### Messages and transactions

- A message is sent after the commit, or written in the same transaction and checked before sending, so that a cancelled
  order gets no confirmation.
- A handler that gets the same message twice does no harm the second time, because that can happen.

### Remote services

- The shape of a request or response is taken from a source and never guessed, because a mock made from the same guess
  always passes.
- A workaround for a fault of another service names its ticket or is listed for removal, or it stays for ever.
- The whole call gets a timeout, whatever the library does by default, so that it cannot wait without end.
- No call per row is made inside a request, because each call adds its time to the request.
- On 429 or 503 the wait that the service asks for is kept by every worker, because a limit on concurrency is not a limit
  on the rate.
- Only errors known to be temporary are retried, because a single 500 may concern one item only.
- A price from another service is checked against a plausible range before it is used, so that a wrong one is not charged.

### Files

- A result is built under a temporary name and renamed when complete, so that a failed run leaves the previous one.

## Details it reads when needed

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`logging.md`](../../plugins/toolkit/skills/side-effects/references/logging.md) | what to log for calls and jobs, request ids, levels | a new or changed job, endpoint, loop or call to another service, or its review |

## What it asks

- The source of a request or response shape, when there is none. Only a guess that you accept goes into the code, marked
  `UNCONFIRMED-CONTRACT`.
- A decision that is yours, such as what happens to an item several periods late.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes or reviews.

## Example

```text
Write a nightly job that charges the due subscriptions
```

Claude makes each key from the subscription and the billing month, keeps refused, not done and unknown apart, keeps two
runs apart, reads the file on logging and tests two runs in a row.

## Limits

- What a request or answer of your provider looks like has to come from its schema, your code or a recorded response.
- How a library retries or times out stands in the skill for the language.

## Related

- [`/toolkit:security`](security.md) says what must never be in a log or a queue.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md),
  [`toolkit:developer`](../agents/developer.md), [`toolkit:reviewer`](../agents/reviewer.md),
  [`toolkit:code-reviewer`](../agents/code-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) load it for payments, messages and jobs, as do
  [`/toolkit:devops`](devops.md) and the skills for a language.
- [Which rules apply](../how-it-works/rules.md).
