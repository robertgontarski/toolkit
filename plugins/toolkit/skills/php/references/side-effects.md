# Side effects: payments, messages, remote calls, jobs

Assume every step can fail halfway, run twice, or run at the same time as itself.

## Payments and other calls you cannot undo

- Send an idempotency key made from the business event: the unique id of the thing and the period, such as
  subscription id and billing month. An e-mail address is not unique enough, and a random key created for
  each attempt protects nothing.
- A timeout means "unknown", not "declined". Do not charge again under a new key. Check the state or
  retry with the same key. Providers forget keys, some after 24 hours, so later than that check first.
- After a definite refusal a new attempt needs a new key, or the provider may repeat the stored refusal. Add
  an attempt number that grows only after a confirmed refusal.
- Save the outcome right after each successful call, before the next item. If saving fails, stop charging:
  money taken without a record is the worst result.
- Decide what happens to an item that is several periods late, and test it. A paid renewal that still
  looks expired will be charged again tomorrow.

## Loops where one item can fail

- One failed item does not stop the rest. Catch per item, record the failure, go on, and report what was
  done and what was not.
- **One failure is not an outage.** An item that always fails must not block the items after it, today or
  on the next run. Stop early only after several different items in a row could not reach the service, and
  start the next run with the items that have failed least, or the same few will block it again.
- Work left over from an earlier run or month is picked up, or at least reported. It does not vanish when
  the period changes.
- A failed notification never stops or reverses a payment.

## Scheduled jobs

- Two runs can overlap. Take a lock for the whole command, or claim rows in a short transaction so that
  each run gets different ones. After a deadlock repeat the database work only, never the remote call.
- A run can be skipped or repeated. Select everything that is due and not yet done, and record that it
  was done. "Exactly three days before" misses people when a day is skipped and repeats when the job
  runs twice.

## Messages and transactions

- Send a message or an e-mail after the commit, or write it to a table or queue in the same database
  transaction.
- A handler can receive the same message twice. Make the second time harmless.

## Remote services

- Set a timeout. PSR-18 has no standard way to do it, so configure the client and say so.
- No call per row inside a request. Use a batch endpoint, concurrent requests or a cache. If none is
  possible, cap the number of calls and the total time, and mention it in the summary.
- In PSR-18, `NetworkExceptionInterface` means that no response arrived. The service may still have done
  the work, so for a write the outcome is unknown. `RequestExceptionInterface` concerns that one request.
- On 429 stop and respect `Retry-After`. A single 500 may concern one item only.
- Log one summary per request, not one line per failed item.
