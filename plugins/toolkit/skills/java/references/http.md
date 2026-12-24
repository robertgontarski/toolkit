# HTTP clients

For controllers and streaming responses read `spring-web.md`. For retries, keys and outages read the
`toolkit:side-effects` skill.

## Timeouts

- `java.net.http.HttpClient`: set `connectTimeout` on the client and `timeout` on **every** request. There is no default.
- **Up to JDK 25 that request timeout ends when the headers arrive.** A body that stalls then blocks for ever. Bound the
  whole call: `sendAsync(request, ofString())`, `get(limit)` on the future, and `cancel(true)` on it when that times out.
  With `ofInputStream()` this does not help, because the future completes at the headers. From 26 the timeout covers
  the body.
- `orTimeout` on that future does not stop the request. `cancel(true)` does.
- In Boot 4 set `spring.http.clients.connect-timeout` and `read-timeout`. Boot 3.4 and 3.5 use
  `spring.http.client.*`, which Boot 4 ignores silently. Before 3.4 there is no such property: set both timeouts on the
  request factory.
- With the JDK client, the default from Boot 3.4 when no other library is present, `read-timeout` limits the **whole**
  response. Give large downloads their own client.

## Spring clients

- Build `RestClient` from the injected `RestClient.Builder`. `RestClient.create()` and `new RestTemplate()` ignore the
  timeouts and settings from the properties.
- `retrieve()` sends nothing until `body()`, `toEntity()` or `toBodilessEntity()`.
- Inside `exchange()` no status handler runs. Check the status yourself.
- Query values go in as variables: `queryParam("q", "{q}").build(value)`. A literal `+` arrives as a space, and a string
  that is already encoded gets encoded twice.
- If any dependency brings Apache HttpClient 5, Boot uses it, and three things change: it repeats a call after 429 and 503
  by itself, **POST included**; only 5 calls run at once to one host; cookies are kept and sent again, also for another
  user. Set each on purpose, or choose the client with `spring.http.clients.imperative.factory`.

## Failed and repeated calls

- "Certainly not sent" is only `ConnectException` or `HttpConnectTimeoutException`, and only on a client that neither
  follows redirects nor repeats calls by itself. In Spring look at the cause of `ResourceAccessException`. After any other
  `IOException` or timeout the outcome of a write is **unknown**.
- `HttpClient` repeats GET and HEAD by itself when the connection breaks, up to 5 attempts on 27. It does not repeat POST.
  Plain `HttpURLConnection` does repeat a POST once: call `setFixedLengthStreamingMode`.
- A status other than 2xx is not an exception in `HttpClient`. Check it before you parse.

## Redirects

- `HttpClient.newHttpClient()` does not follow them, the builder injected by Boot does. Set the policy explicitly.
- 301 and 302 turn a POST into a GET without a body, and the final 200 looks like success.
- Do not follow redirects when you send credentials. Headers such as `X-Api-Key` go along to the other host.
- For addresses from users give a **dedicated** client an `InetAddressFilter` through
  `HttpClientSettings.withInetAddressFilter` [Boot 4.1]. Use 4.1.3 or later: before that it does not check redirect targets
  with the JDK client. As a bean it also blocks your own internal services. It does not check calls made through a proxy.

## Bodies and resources

- One `HttpClient` for the application, never one per request: each has its own thread. `close()` [21] waits for running
  calls.
- Close a body from `ofInputStream()` or `ofLines()` on every path, error statuses included.
- `ofFile(path)` does not shorten an existing file and also saves error pages. Download to a new temporary file, check
  the status, then move it.
- `HttpClient` never unpacks gzip, so do not ask for it.
- On plain `http://` it sends `Upgrade: h2c`. Set `version(HTTP_1_1)` if the server cannot handle that.

## Secrets in messages

- An illegal header value, such as a token with a line break at the end, throws an exception that **contains the token**.
  Trim and check secrets at startup, and build fixed headers once.
- The message of a `RestClient` status exception contains the response body, and a `ResourceAccessException` the URL. Log
  the status and your own id instead.

## `com.sun.net.httpserver`

- Set an executor: by default it serves one request at a time.
- Up to 26 the context `/foo` also serves `/foobar`. Compare the exact path.
- `sendResponseHeaders(status, -1)` for an empty body, otherwise the number of **bytes**. 0 means "unknown length".
- Catch exceptions and send the 500 yourself, the server never does. Close the exchange in `finally`, or the client can
  hang.
