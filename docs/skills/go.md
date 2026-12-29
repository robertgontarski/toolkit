# /toolkit:go

`/toolkit:go` holds rules for Go, focused on the mistakes that are easy to miss in otherwise good code.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:go` |
| Loads by itself | Yes, when you write, change, fix or review Go code |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/go/SKILL.md) and its `references/` |

## When to use it

Use it for Go code, also with `net/http`, `database/sql`, pgx, GORM, gin, chi, echo, fiber, gRPC and Go tests.

It leaves out what Claude does well anyway, so it is no introduction to Go. A review uses the same rules as a checklist
and edits nothing unless you ask.

## The rules

Your project instructions and your own skills win over this skill. With `Replaces toolkit:go.` in a skill of yours, this
one is not used. Without that sentence both are used, and yours wins where they differ, see
[add to or replace a language skill](https://robertgontarski.github.io/toolkit/guides/own-skills/#add-to-or-replace-a-language-skill).

The surrounding code decides naming, structure and formatting. It does not excuse a new bug.

### Before writing

- Claude reads `go.mod`, because the `go` line limits the syntax and the standard library and also changes how the
  program behaves, such as loop variables and timers.
- It reads a neighbouring file and its test, because the surrounding code decides naming and structure.

### While writing

- A better solution is proposed with what it gives and costs and built only after your yes, because how far a task
  reaches is your decision.
- A comment gives only a reason that the code cannot show and is corrected when the change makes it untrue, because a
  comment that retells the code says nothing and goes stale.
- States are checked with an allow-list, so that a state added later is refused.
- Bad input, unexpected stored data and a system that did not answer stay three different failures, because the caller
  has to know which one happened.
- An error is wrapped only when something is added, and mapped to your own error at the edge of a package, because `%w`
  makes the inner error part of your API.
- An error is logged or returned, not both, so that one failure does not show twice.
- Clients get only messages that Claude wrote, because the text of a decoder, driver or network error shows what is
  inside.
- Every goroutine has an owner that waits for it and a way to stop it, because a panic in it ends the whole process.
- `context.Context` is the first argument and is not stored, and work that outlives the request gets a context of its own
  with a timeout, or it is cancelled with the request.
- `panic` is for programmer errors and `os.Exit` and `log.Fatal` for `main`, because they skip every `defer`.
- Every new endpoint gets an access decision, because an id taken from the request can belong to somebody else.
- No business limit is invented, such as a maximum price, because that is a decision about your business.
- One clock gives every "now", so that validation and the rest of the code agree on the time.
- A new table or column comes with a migration, so that every environment gets it.

### Before finishing

- The project's own commands for tests, linting and formatting are run, with `go test -race` for goroutines, because a
  race shows only there.
- Claude checks that the new tests ran and executes one failure, never against live services or a shared database,
  because `ok` also appears for skipped tests and for files hidden by a build tag.
- Correctness that lives in SQL or in a lock is tested on the real database, because a test that skips itself without one
  looks like a pass.
- A finding is fixed in the code, and a `//nolint` with a reason is the last resort, because a suppression only hides it.
- After a dependency change `go mod tidy` is run and the diff of `go.mod` read, because a changed `go` line changes
  behaviour for everyone.
- The summary names what was not run and what was assumed, such as the unit of an amount, so that you can check it.

## Details it reads when needed

Claude reads only the files whose subject the task touches, and a small change often needs none.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`design.md`](../../plugins/toolkit/skills/go/references/design.md) | packages and interfaces, types, errors, patterns in Go | new types or packages, moved logic, an error type, a decorator, `slog` handlers |
| [`input.md`](../../plugins/toolkit/skills/go/references/input.md) | numbers, JSON, money, dates, CSV, files, uploads, URLs, secrets | parsing or validating input, money, dates, files or values of users |
| [`concurrency.md`](../../plugins/toolkit/skills/go/references/concurrency.md) | goroutines, locks, context, timers, shutdown, commands | goroutines, channels, context, timers, locks, shutdown or running a command |
| [`http.md`](../../plugins/toolkit/skills/go/references/http.md) | servers, routes, middleware, streams, clients, repeated calls | an HTTP server, handler, middleware, client, proxy or cookies |
| [`frameworks.md`](../../plugins/toolkit/skills/go/references/frameworks.md) | the traps of each framework and of trusted proxies | gin, chi, echo, fiber or gRPC |
| [`database.md`](../../plugins/toolkit/skills/go/references/database.md) | queries, the pool, transactions, locks, MySQL, SQLite, migrations | SQL, `database/sql`, any transaction or lock, a schema change |
| [`pgx.md`](../../plugins/toolkit/skills/go/references/pgx.md) | queries, time, transactions and connections in pgx, sqlc | pgx or sqlc |
| [`gorm.md`](../../plugins/toolkit/skills/go/references/gorm.md) | what GORM writes and reads without an error, soft delete | GORM |
| [`testing.md`](../../plugins/toolkit/skills/go/references/testing.md) | what to test, traps of `testing`, fake time, benchmarks, tools | a new test file, mocks, time in tests, golangci-lint, CI |
| [`versions.md`](../../plugins/toolkit/skills/go/references/versions.md) | what the `go` line does, what needs which version, modules | a feature from Go 1.22 or later, the `go` line, dependencies, build tags |

It also loads other skills: [`/toolkit:design`](design.md) before `design.md`,
[`/toolkit:side-effects`](side-effects.md) for payments, calls to other services and jobs,
[`/toolkit:security`](security.md) for endpoints, sign-in, tokens and personal data, and
[`/toolkit:migrations`](migrations.md) for a schema change.

## What it asks

- A yes before a better solution is built.
- A business limit, such as a maximum quantity, when the task needs one.
- An endpoint without an access scheme to follow is not a dialog: the summary names it as an open question that blocks
  the release.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes or reviews.

## Example

```text
Add a job that charges the due orders from PostgreSQL through pgx
```

Claude reads `go.mod`, loads `/toolkit:side-effects`, and reads the files on HTTP, pgx and transactions before it writes.

## Limits

- The files cover Go up to 1.27.
- Frameworks and libraries are covered only where the files name them.

## Related

- [`/toolkit:design`](design.md), [`/toolkit:side-effects`](side-effects.md), [`/toolkit:security`](security.md) and
  [`/toolkit:migrations`](migrations.md) hold what comes on top.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md), [`/toolkit:write-tests`](write-tests.md),
  [`toolkit:developer`](../agents/developer.md) and the reviewing agents load the skill for the language they work on.
- [Which rules apply](../how-it-works/rules.md).
