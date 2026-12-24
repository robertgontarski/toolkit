# Go versions and modules

The newest version covered here is 1.27. Only the two newest releases get security fixes.

## What the `go` line does

- It is the minimum version for everyone who builds the module, the language version, and, in the main module, the
  source of the default `GODEBUG` settings. A new toolchain with an old line keeps the old behaviour.
- `go list -f '{{.DefaultGODEBUG}}' ./cmd/app` shows which old behaviours are active.
- **The compiler accepts newer standard library symbols** under an older line. `go vet` reports them if the line
  is 1.21 or later, and from toolchain 1.27 `go test` fails on them. To be sure, build with the declared version:
  `GOTOOLCHAIN=go1.N.P go build ./...`.
- `toolchain` only suggests a newer compiler for work on this module. It changes no behaviour.
- `go run main.go` uses the language version of the toolchain. Try things out with `go run .`.
- `go mod init` writes the full version of the installed Go. For a library lower it to the oldest version you
  support.
- `go get` can raise the line because a dependency needs it. If that is not wanted, choose an older version of the
  dependency.
- The official Docker images do not download a toolchain. Raise the image together with the line.

## What needs which version

| From | Available |
| --- | --- |
| 1.21 | `slices`, `maps`, `log/slog`, `min`, `max`, `clear`, `context.WithoutCancel`, `sync.OnceValues` |
| 1.22 | a new loop variable per iteration, `for i := range 10`, `ServeMux` patterns, `math/rand/v2`, `sql.Null[T]`, `cmp.Or` |
| 1.23 | iterators, `slices.Collect`, `slices.Sorted(maps.Keys(m))`, new timers, `r.Pattern` |
| 1.24 | `omitzero`, `os.Root`, `t.Context`, `b.Loop`, `tool` in `go.mod`, `rand.Text`, generic type aliases |
| 1.25 | `wg.Go`, `testing/synctest`, `http.CrossOriginProtection`, `GOMAXPROCS` from the container limit |
| 1.26 | `new(expr)`, `errors.AsType[T]`, `go fix` that modernises code |
| 1.27 | `encoding/json/v2`, `uuid`, methods with type parameters, `httptest.NewTestServer`, the `goroutineleak` profile |

## Traps

- **Loop variables.** Remove `x := x` only if the line is 1.22 or later. A missing line means 1.16.
- **`//go:build go1.N`** also sets the language version of that file. A forgotten `go1.18` or `go1.21` tag brings
  the old loop variables back in this file only. `go1.23.1` never matches, so the file disappears from the build.
- **`errors.AsType[E]`** and `*E` are different. The wrong one is silently false.
- **`encoding/json/v2` is not a new import for the old package.** Names are case-sensitive, nil slices become
  `[]`, `omitempty` keeps `0` and `false`, `time.Duration` is an error, map order is random, and unknown fields
  are still accepted. Version 1 stays supported and needs no migration.
- **`go fix`** removes a useless `omitempty` from struct fields and does not add `omitzero`. Set the `go` line
  first, read `go fix -diff ./...`, then run the tests.
- Check `err` before you touch the other result. From 1.25 `f.Name()` before the check panics.
- From line 1.26 `ecdsa`, `ecdh` and `rsa` key generation ignore the reader you pass. In tests use
  `cryptotest.SetGlobalRandom`.
- From line 1.26 `url.Parse` refuses `http://::1/`. Build addresses with `net.JoinHostPort`.
- 1.27 removed settings such as `asynctimerchan` and `tlsrsakex`. An old value in `go.mod` stops the build, and in the
  environment it stops the program at startup. Search the deployment files too.
- Compressed bytes and JPEG output changed in 1.26 and 1.27. Compare the decoded content.

## Modules

- `replace` works only in the main module. Do not publish a library or a tool that needs one.
- If `vendor/` exists, run `go mod vendor` after every dependency change. Edits to the files of a local
  `replace` are not noticed.
- Tools go into `tool` lines (`go get -tool`), a heavy one into its own `-modfile`, because it can raise the
  versions of your dependencies. Install golangci-lint as a binary.
- `golang.org/x/...@latest` and database drivers can need a newer Go than the project. Read the change to `go.mod`.
