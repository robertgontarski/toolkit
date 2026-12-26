# What to log

A failure nobody can trace is found by a customer. `toolkit:security` says what must never be in a log.

- **Use the logger of the project, with fields** instead of values inside a sentence: only fields can be searched.
- **Every failed call to another service** leaves one line with its target, the status or kind of error, and how long it
  took. The target is the service and the operation, not a URL with an id or a token in it.
- **Pass on the request id that is already there**: from the incoming request into every log line, the calls to other
  services and the messages. Return it in an error answer. Do not invent a second one.
- **Level error is for what somebody has to act on.** A refused input or a call that succeeded on the second try is a
  warning or less, because an alarm that rings every day is ignored.
- A new job or integration records the outcome of each run in the logger or metrics the project has. An id or raw URL is
  never a metric label, because every value starts a new time series. The id of a failed item goes to the log.
- When a request calls a service for many items, log one summary, not one line per item.
