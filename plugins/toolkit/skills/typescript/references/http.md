# HTTP in Node

## Server

- Detect a client that left with `res.on('close')` and `!res.writableFinished`. `req` also emits `close` after its
  body was read, so work tied to it is cancelled on healthy requests. `req.signal` is safe only from
  Node 24.20 and 26.7.
- Set `keepAliveTimeout` above the idle timeout of the load balancer (65 s for a default AWS ALB). Node up to 26 has 5
  s, and users see random 502s.
- After the headers are sent an error can only break the connection: `res.destroy(err)`, in Express `next(err)`.
  `res.end()` makes half an answer look complete.
- `compression` holds back server-sent events. Send `Cache-Control: no-cache, no-transform`.
- When you proxy a `fetch` response, drop `content-encoding` and `content-length`: the body is already decompressed.
- `requestTimeout` is 300 s and cuts slow uploads with a 408.

## `fetch`

- Pass `signal: AbortSignal.timeout(ms)` to every call except a long stream, which it would cut: it covers the body
  too. Keep `await res.json()` in the same `try`.
- `fetch` rejects only when there is no response. Check `res.ok`, and read or `cancel()` the body also on that path,
  or the connection stays taken.
- **Before you repeat a write, read `err.cause?.code`.** `ECONNREFUSED`, `ENOTFOUND`, `EAI_AGAIN` and
  `UND_ERR_CONNECT_TIMEOUT` mean not sent, if no redirect was followed. `ECONNRESET`, `UND_ERR_SOCKET`, a timeout and
  everything else are an unknown outcome.
- `fetch` retries nothing, also when a reused connection was just closed by the server. Repeat idempotent requests a
  few times. undici's `RetryAgent` skips POST and every `fetch` with a body.
- **Redirects** turn a POST into a GET on 301, 302 and 303, and pass headers such as `X-Api-Key` to another host; only
  `Authorization` and cookies are removed. For calls with such a key, or writes, set `redirect: 'error'` or
  `'manual'`.
- A `dispatcher` from the npm package `undici` needs the `fetch` of that package, and then `FormData`, `Request` and
  `Response` from it too. A mixed `FormData` is sent as the text `[object FormData]`.
- `HTTP_PROXY` is ignored unless `NODE_USE_ENV_PROXY=1` (22.21, 24.0).

## Tokens, cookies, cross-origin

- JWT: pass `algorithms`, `audience` and `issuer` to every verification, and fail at startup if one is not configured.
  With `undefined` jose and jsonwebtoken skip the check. Require `exp`: `requiredClaims: ['exp']` in jose, by hand in
  jsonwebtoken.
- Lifetimes as `'1h'`. In jsonwebtoken `'3600'` means milliseconds. In jose the number 3600 is a moment in 1970.
- Verify a webhook signature over the raw bytes, before a parser touches the body.
- CORS does not stop a request from running. An endpoint with cookies that changes data checks `Origin` or a CSRF
  token, and accepts only `application/json`. `SameSite` lets sibling subdomains through. Never reflect any origin
  together with credentials.
- Create a new session id at login (`req.session.regenerate()`), and set `Secure` and `SameSite` on the cookie.
- Limit login attempts per account **and** per client. A lock per account alone lets a stranger lock people out.

## Logging

- With pino write `log.error({ err }, 'message')`. `log.error('message', err)` drops the error, and `{ error: err }`
  logs `{}`.
- pino-http logs all headers: redact `req.headers.authorization`, `req.headers.cookie` and
  `res.headers["set-cookie"]`, and tokens in `req.url` and `req.query`. A redact path covers that exact place only.
