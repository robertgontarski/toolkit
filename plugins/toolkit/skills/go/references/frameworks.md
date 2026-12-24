# gin, chi, echo, fiber, gRPC

Read only the part for the framework the project uses. The version in brackets is the one these rules were checked on.

## All of them

- Configure trusted proxies before you use the client's IP for limits or access. By default gin trusts every proxy,
  so any client chooses its own address. In chi `RealIP` is deprecated for the same reason, use `ClientIPFrom*`. echo
  needs an `IPExtractor`.

## gin [1.12]

- Middleware that refuses calls `c.AbortWithStatusJSON` **and** returns. After a plain `return` the next handler
  still runs.
- `Bind*` sets the error status itself. Use `ShouldBind*` to choose it.
- Pass `c.Copy()` or plain values to a goroutine, never `c`.
- As a `context.Context` use `c.Request.Context()`. `c` itself is never cancelled by default.
- Call `Use` before you register routes.
- `Recovery` also swallows `http.ErrAbortHandler`, so a broken response looks complete.

## chi [5.5]

- Read `chi.URLParam` before you start a goroutine. It returns the segment still escaped
  when `r.URL.RawPath` is set, as with `%2F`. Unescape only then.
- `middleware.Timeout` does not stop the handler. It cancels the context and sends 504 once the handler returns.
- `Use` after a route panics.

## echo [4.16, 5.5]

- Check the major version: v4 has the interface `echo.Context`, v5 the struct `*echo.Context` and `slog`.
- `Bind` lets the JSON body overwrite path parameters. Take the id from `c.Param`, or a body with another `id` gets
  past the access check.
- In v4 use `ContextTimeout`, not `Timeout`, which has data races.

## fiber [3.8]

- Strings and byte slices from the context, bound structs included, point into a reused buffer. Copy what you keep
  after the handler with `strings.Clone`, or set `Immutable: true`.
- Pass `c.Context()`, not `c`, to other code, and add a timeout: neither is cancelled when the client leaves.

## gRPC [1.86]

- Return `status.Error` with a code. A plain error becomes `Unknown`, a wrapped status or context error keeps its
  code, and the whole text goes to the client in every case.
- On the client compare `status.Code(err)`. `errors.Is(err, context.DeadlineExceeded)` is false.
- Put a deadline on every call. `grpc.NewClient` does not connect, so it does not fail on a dead address, and ignores
  `WithBlock`. A custom dialer, such as `bufconn`, needs the target `passthrough:///name`.
