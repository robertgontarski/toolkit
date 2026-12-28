---
name: go
description: Go (Golang) coding rules. Use when writing, changing, fixing or reviewing Go code, including net/http, database/sql, pgx, GORM, gin, chi, echo, fiber, gRPC and Go tests. Covers the mistakes that are easy to miss - what the go line in go.mod controls, errors, goroutines and shutdown, HTTP clients and servers, transactions, JSON, money and dates, tests.
---

# Go

These rules cover what usually goes wrong in otherwise good Go code. They leave out what you do well
anyway.

Project instructions and the user's own skills win over this file. If one of those skills says `Replaces toolkit:go.`,
leave this file aside. Surrounding code decides naming, structure and formatting. It does not excuse a new bug: the
rules about failures, access, locking and money apply to every line you write.

When reviewing, use the same rules as a checklist, report what the change breaks, and edit nothing unless
asked.

## Before writing

1. Read `go.mod`. The `go` line is the limit for syntax and the standard library, not the toolchain installed
   on this machine. It also decides how the program behaves: loop variables, `ServeMux` patterns, timers. Check
   library versions there before you use their API.
2. Read a neighbouring file in the package and its test.
3. Read the references whose row matches the task, and no others. A small change often needs none. Rows add
   up: a job that charges cards from PostgreSQL needs `toolkit:side-effects`, `http.md`, `pgx.md` and `database.md`. Load a row
   that names a skill with the Skill tool.

| The task involves | Read |
| --- | --- |
| adding types or packages, moving logic between them, choosing a structure or pattern, an error type, a decorator, `slog` handlers | the `toolkit:design` skill, then `${CLAUDE_SKILL_DIR}/references/design.md` |
| payments, e-mails, calls to other services, scheduled jobs, loops where one item can fail | the `toolkit:side-effects` skill |
| endpoints, login, sessions, roles, tokens, personal data, webhooks, file downloads, shell commands | the `toolkit:security` skill |
| a migration, any other schema change, a backfill of existing rows | the `toolkit:migrations` skill, then `${CLAUDE_SKILL_DIR}/references/database.md` |
| parsing or validating input, JSON, arithmetic on money or dates, CSV, files, uploads, URLs or paths from users, passwords, tokens | `${CLAUDE_SKILL_DIR}/references/input.md` |
| goroutines, channels, `errgroup`, context, timers, locks, shutdown, running a command | `${CLAUDE_SKILL_DIR}/references/concurrency.md` |
| an HTTP server, handler, middleware or client, a proxy, cookies | `${CLAUDE_SKILL_DIR}/references/http.md` |
| gin, chi, echo, fiber or gRPC | `${CLAUDE_SKILL_DIR}/references/frameworks.md` |
| SQL, `database/sql`, MySQL, SQLite, any transaction or lock | `${CLAUDE_SKILL_DIR}/references/database.md` |
| pgx or sqlc | `${CLAUDE_SKILL_DIR}/references/pgx.md`, and `database.md` for transactions |
| GORM | `${CLAUDE_SKILL_DIR}/references/gorm.md`, and `database.md` for transactions |
| a new test file, mocks, time in tests, benchmarks, golangci-lint, CI, several modules | `${CLAUDE_SKILL_DIR}/references/testing.md` |
| a feature from Go 1.22 or later, a change of the `go` line or toolchain, dependencies, build tags | `${CLAUDE_SKILL_DIR}/references/versions.md` |

## While writing

- **Propose the better solution**, with what it gives and costs: before the first edit, or in the summary when you see
  it later. Build it only after a yes, also when it stays within the code you change anyway.
- **Comment only a reason the code cannot show.** No comment that retells the code. Correct or delete one that your
  change makes untrue.
- **Check states with an allow-list.** Name the states that permit the action, so a state added later is
  refused. The compiler checks neither the values of an enum nor that a `switch` covers them, so handle the
  unknown value where it matters.
- **Keep three failures apart**: bad input from the caller, unexpected data already stored, and a
  system that did not answer. The caller must be able to tell which one happened. A failed query is
  never "not found".
- **Wrap an error when you add something**: the operation or the id. `%w` makes the inner error part of your
  API, so at the edge of a storage or client package map known cases to your own error and use `%v` for
  the rest. Context errors and conflicts worth a retry (deadlock, serialization failure) must stay recognisable. Then compare with `errors.Is`, also where the code used `==` before.
- **Log an error or return it, not both.** Clients get only messages you wrote, never the text of a decoder,
  driver or network error.
- **Every goroutine has an owner** that waits for it, and a way to stop. A panic in it ends the whole process.
- **`context.Context` is the first argument** and is passed on, not stored. Work that outlives the request gets
  `context.WithoutCancel(ctx)` and a new timeout.
- **`panic` is for programmer errors**, `os.Exit` and `log.Fatal` are for `main` only: they skip every `defer`.
- **Every new endpoint needs an access decision.** If it returns personal data or acts for a user id
  taken from the request, add the check. If the project has no scheme to follow, say so in the summary
  as an open question that blocks release.
- **Do not invent business limits.** A maximum quantity or price is a question for the user. A technical bound is not:
  the size of the column, or a cap on items in one request when each costs a query or a lock.
- **One source of time.** If the project has a clock, use it for every "now", validation included.
- **A new table or column comes with a migration**, the way the project does them.

## Before finishing

1. Run the project's own commands for tests, linting and formatting. Without them: `gofmt -l` on the changed
   files, `go vet ./...`, `go test ./...`, and `go test -race` when the code uses goroutines.
2. Check that your tests ran. `ok` also appears for `[no tests to run]`, skipped tests, and files hidden by a
   build tag. Execute one failure of the new code path. Never run it against live services or a shared
   database.
3. Correctness that lives in SQL or in a lock needs a test on the real database. If you could not run it, say
   so plainly. A test that skips itself without a database looks like a pass.
4. Fix findings in the code. A suppression is the last resort: `//nolint:name // reason`, named in the summary.
5. After a dependency change run `go mod tidy` and read the diff of `go.mod`. A changed `go` line changes
   behaviour and the minimum version for everyone.
6. In the summary, name what you did not run and the assumptions you made, such as the unit of an amount.
