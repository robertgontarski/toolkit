# Tests and tools

## What to test

- Behaviour through exported functions, and the failures as well as the normal path: refused states, limits on both
  sides, a dependency that fails halfway, a second run of the same job.
- For each guarantee you claim, break it once in a copy of the project and see a test fail. The copy can still
  write to the original database: section 5 of the `toolkit:write-tests` skill says how to make one. For a limit on
  concurrency check that it is never exceeded **and** that it is reached.
- Replace only what leaves the process: network, mail, clock. A small hand-written fake is often clearer than a
  mock. It honours its arguments, such as a cutoff or an order, and records which operation was called: two
  methods that share one implementation cannot show that the right one ran.
- Use what the project has, `testify` or plain `testing`. Do not add a library for one assertion.
- A database test must fail in CI, not skip, when the database is missing. Decide it with an environment variable.

## Traps in `testing`

- `t.Fatal` and testify's `require` do not work in a goroutine or an `httptest` handler: they end only that
  goroutine, and the test runs on: it can hang, or finish before the failure is recorded. Send the error back, or
  use `t.Error` and return. `go vet` does not see `require`.
- With `t.Parallel` in subtests release shared fixtures with `t.Cleanup` on the parent. A `defer` there runs
  before they start. `t.Setenv` and `t.Chdir` panic in a parallel test.
- Below `go 1.22` in `go.mod` parallel subtests need `tt := tt`, or all of them test the last row.
- `t.Context()` [1.24] is cancelled **before** cleanups run. Use `context.WithoutCancel` with a timeout there.
- Results are cached. For a test that depends on a database or another process use `-count=1`.
- Packages are tested in parallel even without `t.Parallel`. If they share a database, give each its own schema.
- Assert headers through `rec.Result().Header`. `rec.Header()` also shows those set too late. A handler that does
  nothing answers 200, so check the body too.
- `os.Exit` in `TestMain` and a `-timeout` skip deferred clean-up.

## Time: `testing/synctest` [1.25]

- `synctest.Test(t, func(t *testing.T) {...})` replaces real sleeps. `synctest.Run` no longer exists.
- Waiting for a real socket or a mutex stops the fake clock, and the test hangs. Use `net.Pipe`, or
  `httptest.NewTestServer` [1.27].
- Create channels, timers and contexts inside, from the inner `t`. Do not call `t.Run`, `t.Parallel` or
  `t.Deadline` there: put one `synctest.Test` in each subtest.
- Every goroutine must be able to end, for example through `t.Context()`.
- After `time.Sleep` call `synctest.Wait()` before you assert. The clock starts on 2000-01-01, so build tokens and
  certificates from `time.Now()`.

## Comparing

- `assert.Equal` on `time.Time`, or a struct that holds one, also compares the zone and the monotonic clock. Use
  `t1.Equal(t2)`, `assert.WithinDuration` or `cmp.Diff`.
- Compare errors with `assert.ErrorIs`. `assert.Equal` accepts two different errors with the same text.
- `assert.JSONEq` treats different ids above 2^53 as equal.
- `cmp.Diff` panics on unexported fields. `IgnoreUnexported` hides real differences: use `AllowUnexported` for
  your types.
- A testify mock reports missing calls only after `AssertExpectations`. Polling uses `EventuallyWithT` with its own
  `*CollectT`.

## Benchmarks and fuzzing

- `for b.Loop() {...}` [1.24] keeps the compiler from removing the work.
- `-fuzz` runs for ever without `-fuzztime`. Commit the failing input from `testdata/fuzz`.

## Tools

- `go test -race` needs cgo, so it fails in images without a C compiler. Run it elsewhere, do not drop it.
- Files behind a tag such as `//go:build integration` are invisible to build, vet and linters. Add
  `go vet -tags=integration ./...`.
- `./...` stops at a nested `go.mod`. Test each module, and check a release with `GOWORK=off`.
- golangci-lint v2 has another configuration than v1: `version: "2"`, `linters.default`, `linters.settings`,
  `linters.exclusions`, a separate `formatters` section. `golangci-lint migrate` converts it. `gosimple` and
  `stylecheck` are part of `staticcheck`. By default it shows only 3 findings with the same text: set
  `max-same-issues: 0`.
- `//nolint:name // reason`, without spaces before the name.
- `govulncheck` exits with 0 in JSON and SARIF mode whatever it finds.
