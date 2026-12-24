# Spring MVC and Spring Security

Checked on Boot 4.2, Framework 7.1 and Security 7.2.

## Validation

- `@Valid` on an object body raises `MethodArgumentNotValidException`. A `List` body, or a constraint directly on a
  parameter such as `@RequestParam @Min(1)`, raises `HandlerMethodValidationException` [Boot 3.2]. Handle both.
- No `@Validated` on a controller class: the error becomes a `ConstraintViolationException`, which ends as a 500.
- Nested objects and list elements are checked only with `@Valid`: `List<@Valid Line>`. A service class needs
  `@Validated`, and there you map `ConstraintViolationException` yourself.
- Messages follow the locale. Set your own, and do not parse them.

## Errors

- A bare `@ExceptionHandler(Exception.class)` turns 404, 405, `ResponseStatusException` and a denied `@PreAuthorize` into
  500. Extend `ResponseEntityExceptionHandler`, and rethrow `AccessDeniedException` and `AuthenticationException`.
- With several `@RestControllerAdvice` classes put `@Order` on each, the general one last.
- Exceptions from a filter do not reach the advice. Write the response there or use `HandlerExceptionResolver`.

## Requests

- Allow-list the sort properties of a `Pageable` and add a unique last one. Clients can sort by any field of the entity.
  Lower `spring.data.web.pageable.max-page-size`, which is 2000.
- The multipart and form limits do not cover JSON. Limit such bodies at the proxy or in a filter.
- `/items/` does not match `/items` from Framework 6.
- `getParameter` also reads the query string, so `?a=x` wins over a form field `a`.
- Set `spring.jpa.open-in-view=false`. While it is on, a request keeps its connection until the response is done.

## Spring Security

- Rules match in order, the first one wins. Specific ones first, and end with `anyRequest().denyAll()` or
  `authenticated()`.
- **Permit the error dispatch** in the chain that covers `/error`:
  `dispatcherTypeMatchers(DispatcherType.ERROR).permitAll()`. Otherwise an exception on a public endpoint reaches the
  client as an empty 401 or 403. `MockMvc` never shows this.
- A custom token filter based on `OncePerRequestFilter` does not run again on the async dispatch, so `SseEmitter`,
  `DeferredResult` and `StreamingResponseBody` fail with 403 or break off. In the filter also call
  `new RequestAttributeSecurityContextRepository().saveContext(context, request, response)`, and test one such endpoint.
- If every chain has a `securityMatcher`, all other paths are open. Add a last chain without one.
- `@PreAuthorize` needs `@EnableMethodSecurity`. Test one denied call.
- A filter that is also a bean is registered with the container too and runs outside the chain. Create it with `new`, or
  switch that off with a `FilterRegistrationBean`.
- CSRF protection is on by default. Turn it off only when the browser never sends the credentials by itself: bearer
  tokens yes, session cookies and HTTP Basic no.
- CORS set in `WebMvcConfigurer` also needs `http.cors(withDefaults())`.
- In Security 7 only the lambda style exists. `and()`, `authorizeRequests`, `AntPathRequestMatcher` and
  `MvcRequestMatcher` are gone.

## Webhooks

- Take the body from `HttpServletRequest`: compute the signature over `getInputStream().readAllBytes()` and parse
  those same bytes. The body can be read once: `@RequestBody` beside it leaves it empty, and so does `@RequestParam`
  when the body is a form. For a form body `@RequestBody byte[]` alone is rebuilt from the parameters and differs.
  `ContentCachingRequestWrapper` is empty before the handler has run.
- Answer 2xx to a correctly signed event you do not handle, or the provider keeps sending it.

## Streaming and downloads

- Look up, authorise and open the source **before** you return a streaming body. After the first bytes the status is
  fixed, and a matching `@ExceptionHandler` appends its error text to the file, which then looks complete.
- The async timeout is 30 seconds and cuts a download that is still sending. Pass a timeout to the constructor of
  `SseEmitter` or `DeferredResult`. For `StreamingResponseBody` set `spring.mvc.async.request-timeout`.
- Without virtual threads only 8 streaming bodies run at once.
- `SseEmitter`: send heartbeats, because a lost client is noticed only on a write. Remove it in `onCompletion`, and
  expect `IllegalStateException` as well as `IOException` from `send`. Complete open emitters when shutdown starts, or
  they use up the whole grace period.
- `ContentDisposition.attachment().filename(name, UTF_8)` for the file name.
- `postHandle` is too late for headers of a `@ResponseBody` method.

## Uploads

- Defaults are 1 MB for a file, 10 MB for a request and 50 parts. Above 2 MB over the limit Tomcat closes the connection,
  so clients see an I/O error, not 413.
- The temporary file goes away with the request: copy it before `@Async` work. `transferTo` needs an absolute path, and
  `getOriginalFilename()` never becomes part of a path.

## Behind a proxy

- Boot 4.2: `server.request.header.forwarded.strategy` with `web-server`, `framework` or `none`. Before:
  `server.forward-headers-strategy`, where `web-server` was called `native`. Using `native` with the new name, or setting
  both properties, stops the startup.
- The `framework` strategy believes the first `X-Forwarded-For` entry from anyone. Prefer the server's own, and let the
  outer proxy overwrite the header.
- Keep `server.tomcat.keep-alive-timeout`, 60 seconds by default, above the idle timeout of the load balancer.
