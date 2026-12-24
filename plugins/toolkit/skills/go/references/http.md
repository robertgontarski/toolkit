# HTTP servers and clients

## Server

- All timeouts of `http.Server` are off by default. Set at least `ReadHeaderTimeout` and `IdleTimeout`.
- On HTTP/1 `WriteTimeout` does not stop the handler: it goes on, a small write even succeeds, and the client gets
  an empty reply. Give the work its own `context.WithTimeout`, and make `WriteTimeout` longer than that plus the
  steps that ignore the context, such as a commit. `http.TimeoutHandler` cancels only the context, the handler
  goes on.
- On HTTP/1 the server notices that a client has left only after the body was read to the end. Read it before long
  work that relies on `r.Context()`.
- `MaxBytesReader` does not answer 413. Check every body error with `errors.As` for `*http.MaxBytesError`, and
  answer a read timeout with 408.
- Before the first `FormValue` call `ParseForm`, or `ParseMultipartForm` for multipart, and check the error.
  `FormValue` hides it, and a later `ParseForm` returns nil.
- `http.Error` sets the content type to text and keeps `ETag` and `Cache-Control`. For JSON errors write the response
  yourself. Return right after it.
- In a recover middleware re-panic `http.ErrAbortHandler`, and send no 500 once the response has started.
- **A handler that returns without writing sends 200.** Write an error status on every failure, also when the
  context is cancelled: the client may still be reading. Only in the log keep such requests apart from server
  errors.

## `ServeMux` patterns [1.22]

- They need `go 1.22` or later in the `go.mod` of the main module. With an older line `GET /items/{id}` registers
  without an error and every request gets 404.
- `GET /` next to `/api/` panics at startup. Give both a method or neither. A `/` pattern also takes requests with
  a wrong method that would otherwise get 405: use `GET /{$}` for the home page.
- `POST /tree` is redirected to `/tree/`, before 1.26 with a 301, which turns it into a GET. Register both.
- `PathValue` is unescaped, so it can contain `/` and `..`.
- Middleware around the mux sees `r.Pattern` only if nobody in between called `r.WithContext` or `r.Clone`.

## Middleware and streams

- A `ResponseWriter` wrapper needs `Unwrap() http.ResponseWriter`, and starts with status 200, because handlers may
  never call `WriteHeader`. Handlers use `http.NewResponseController(w)` instead of `w.(http.Flusher)`.
- `MaxBytesReader` closes the connection only if it gets the server's own writer. Set the limit in the outermost
  middleware.
- For server-sent events clear the deadline once with `SetWriteDeadline(time.Time{})`, and stop when `rc.Flush()`
  returns an error.
- CSRF for applications with cookies: `http.NewCrossOriginProtection()` [1.25]. It never checks GET, and it
  blocks sibling subdomains until you add them with `AddTrustedOrigin`.
- `ReverseProxy`: use `Rewrite`, not `Director`, where a client can remove your headers. `SetURL` changes the `Host`,
  and `X-Forwarded-*` needs `SetXForwarded()`.

## Client

- `http.DefaultClient` has no timeout. Set one per call with a context. `Client.Timeout` also covers reading the
  body, so it does not suit large downloads.
- A status other than 2xx is not an error. Check it before you decode.
- Do not `defer cancel()` in a function that returns the response: the caller cannot read the body.
- Build a transport from `http.DefaultTransport.(*http.Transport).Clone()`. A literal loses the proxy, the
  timeouts and often HTTP/2. Raise `MaxIdleConnsPerHost`, which is 2, for a client that calls one host.
- Up to 1.26 closing a body you did not read drops the connection. Read a limited rest first.
- Redirects: 301, 302 and 303 turn a POST into a GET. Headers such as `X-Api-Key` go along to another host,
  only the standard ones are removed. Set `CheckRedirect`, which also replaces the limit of 10, or refuse redirects.
- `*url.Error` contains the whole URL, with a token in the query. Log `urlErr.Err`.

## Failed and repeated calls

- After a timeout, `EOF` or a reset connection the outcome of a write is **unknown**. A refused connection means "not
  sent" only if no redirect was followed and the transport did not retry.
- `context.DeadlineExceeded` also matches `Client.Timeout` and the dialer's timeout. Check `ctx.Err()` for your own
  deadline.
- **The transport repeats requests itself** when a reused connection breaks: GET, HEAD, OPTIONS and TRACE, and
  every method with an `Idempotency-Key` or `X-Idempotency-Key` header. Send those headers only to a server that
  honours them.
- For your own retry set a fresh body from `req.GetBody()` each time; `Clone` does not rewind it. `NewRequest` sets
  `GetBody` only for `*bytes.Buffer`, `*bytes.Reader` and `*strings.Reader`. With another reader the retry sends
  an **empty body** without an error.
- `Retry-After` is a number of seconds or a date (`http.ParseTime`). Cap it, and wait with a timer and `ctx.Done()`.
