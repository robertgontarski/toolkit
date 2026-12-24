---
name: side-effects
description: Rules for work that cannot be undone or can fail halfway, in any programming language - payments, refunds, e-mails, calls to other services, webhooks, queues, scheduled jobs, batches where one item can fail. Use when writing, changing or reviewing such code. Covers idempotency keys, unknown outcomes, retries, overlapping runs and outages.
---

# Side effects: payments, messages, remote calls, jobs

Assume every step can fail halfway, run twice, or run at the same time as itself. The skill for the language
adds the details of its libraries. Add a state, table or setting only for a failure that must be handled
differently: a reminder needs less than a charge.

## Payments and other calls you cannot undo

- Send an idempotency key made from the business event: the unique id of the thing and the period, such as
  subscription id and billing month. An e-mail address is not unique enough, a counter in memory restarts, and a
  random key for each attempt protects nothing.
- Keep three results apart. **Refused**: the provider said no. **Certainly not done**: the connection was refused,
  or the provider rejected the request itself, such as 401 or 429. Trying again later is safe. **Unknown**: a
  timeout, a lost connection, a 5xx, or an answer you cannot read. Do not charge again under a new key, check the
  state or retry with the same key. A provider may repeat a stored 500 for that key: then only a status check settles
  it. A 2xx answer that only lacks an optional field, such as a receipt id, is not unknown: the provider took the
  request.
- **Providers forget keys, some after 24 hours.** Store when the key was first used. Once it may be forgotten,
  stop repeating an unknown charge and ask the provider for the state first.
- After a definite refusal a new attempt needs a new key, or the provider may repeat the stored refusal. Add
  an attempt number that grows only after a confirmed refusal, or when you correct a request that was certainly not
  done.
- **A repeated request that failed says nothing about the first one**: a refused connection, a 401, 403, 409 or 429,
  a complaint about the key or the parameters. If the first one had an unknown outcome, it still has, so keep its key.
  Only an answer about the operation itself, such as a declined card, or a status check settles it.
- "Accepted, not final yet" is a state of its own, neither success nor a failed call.
- **A key stands for one exact request.** Save the key and every field of the request before the call, and repeat
  exactly what was saved. Save a token or a reference instead of card data and secrets. Changed content needs a new
  key, but only once the old request is known to be refused or not done. After a success a change is a separate
  correction or refund, never a repeat.
- Save the outcome right after the call, before the next item. If saving the outcome fails for one item, leave it as
  unknown and go on. If it fails for several, stop charging: money taken without a record is the worst result.
- **An unknown outcome needs a way out**: a status check, a retry with the same key, or a person. Report how many
  there are and how old, in a log line or the exit status. Cancelling the order or subscription does not settle it.
- While one charge is unresolved, start no other for the same thing, also after its date was changed. Enforce it in
  the database, for example with a partial unique index. Find unresolved charges by their **own** rows, not through
  the current status or date of the subscription: a cancelled one can still have an open charge.
- Use the fewest states that answer "what happens next", each with a way out: an active subscription whose last charge
  failed for good is not skipped for ever. When you add a state, check everything else that reads the data:
  reminders, reports, lists.
- Before repeating stored work, check that it still matches its parent. A pending charge for a period that has
  passed goes to review, not to the provider.
- Decide and test what happens to an item several periods late. Charging every missed month at once is a business
  decision, and a paid renewal that still looks expired is charged again tomorrow.

## When you are the one receiving the request

- A create endpoint that moves money or stock takes an idempotency key with a unique constraint. If the connection
  breaks during a commit, the outcome is unknown: do not tell the client it is safe to retry without that key.
- A repeated key returns the stored result only if the whole request is the same. A different amount or kind,
  such as a full refund after a partial one, is an error, not a success.

## Loops where one item can fail

- One failed item does not stop the rest. Catch per item, record the failure, go on, and report what was
  done and what was not.
- **One failure is not an outage.** An item that always fails must not block the items after it, today or
  on the next run. Give it a limit of attempts or a growing delay, and a final state.
- **Count only signs that the service itself is ill** towards stopping early: failed connections, timeouts, 5xx,
  failed authentication, and successful answers you cannot read, for several different items in a row. A refusal
  that concerns one item is not one. Start the next run with the items that have failed least, or the same few
  will block it again.
- A full disk or a lost network is not a fault of the item: do not record it as a rejected row. Stop at once on a full
  disk, and on a lost network after several items in a row.
- Log failures with the id and the cause. A run in which nothing or little succeeded does not exit with success.
- Retry a shared step, such as fetching the next item, a few times before one lost connection ends the run.
- Work left over from an earlier run or month is picked up, or at least reported, also after the period changes.
- A failed notification never stops or reverses a payment, and a slow one does not slow it down. Record it
  with the payment and send it in a separate step.

## Scheduled jobs

- Two runs can overlap. Lock the whole command, or claim rows in a short transaction so that each run gets different
  ones. After a deadlock repeat the database work only, never the remote call.
- A run can be skipped or repeated. Select everything that is due and not yet done, and record that it was done.
  "Exactly three days before" misses people after a skipped day and repeats after a second run.
- Test two runs in a row, not only one.
- In a queue shared by customers, limit how many jobs one customer can run at a time, or one of them holds up the rest.
- A new job or integration records the outcome of each run in the logger or metrics the project has. An id or raw URL is
  never a metric label, because every value starts a new time series. The id of a failed item goes to the log.

## Messages and transactions

- Send a message or an e-mail after the commit, or write it to a table or queue in the same database
  transaction. Check before sending that it is still true: an order cancelled in the meantime gets no confirmation.
  Never store a reset or invitation token in that row: the job creates the token when it runs.
- A handler can receive the same message twice. Make the second time harmless.

## Remote services

- **Do not guess the shape of an existing request, response or event.** Take it from the schema, the code that sends it
  or a recorded response, and build the test data from that same source, without secrets and personal data. A mock
  written from the same guess as the code always passes. Without a source ask, or mark the guess in code and test with
  `UNCONFIRMED-CONTRACT` and name it in the summary.
- A workaround for a fault of the other service names its ticket in a comment. If there is none, list the workaround in
  the summary as something to remove later, or it stays for ever.
- Set a timeout for the whole call, whatever the client library has by default.
- No call per row inside a request. Use a batch endpoint, concurrent requests or a cache. If none is possible, cap
  the number of calls and the total time and say so in the summary.
- On 429, or 503 with `Retry-After`, wait as long as it says, or with a growing delay if it says nothing, and slow
  down every worker. If the wait is too long for the request or job, stop and leave the rest for the next run. A limit on
  concurrency is not a limit on the rate.
- Retry only errors known to be temporary. A single 500 may concern one item only.
- Check a price or amount from another service against a plausible range before you use it.
- When a request calls a service for many items, log one summary, not one line per item.

## Files

- Build a result under a temporary name and rename it when it is complete. A run that produced none leaves the previous
  one. If the rename fails, keep the file and name its path in the error.
