# Express, Fastify, NestJS

Read only the part for the framework the project uses. The version in brackets is the one these rules were checked on.

## All of them

- **Trusting every proxy (`true`) lets a client choose its own IP address.** In Express set `trust proxy` to the
  number of proxies or their addresses. In Fastify set `trustProxy` to addresses: from 5.12.1 a number trusts nobody.
- Send a fixed message for unexpected errors. Express sends the stack outside production, Fastify the message of every
  error, 500 included. Do not trust `err.status` alone, errors of other services have one too.

## Express [4.22, 5.3]

- Express 4 does not catch a rejected handler: the request hangs and the process can end. Pass the error to `next`.
  Express 5 does it for you.
- In Express 5 `req.body` is `undefined` without a matching parser: validate before you destructure. `req.query` is
  parsed on every read, so changes to it are lost: keep the validated value in `res.locals`. `a[b]=1` is not expanded
  by default.
- Paths in Express 5: `/files/*rest` gives an array, `/{*rest}` also matches the root, `/users{/:id}` is optional. No
  inline regular expressions.
- The callback of `app.listen` in Express 5 also receives the startup error. Throw it.
- `express-session` with `cookie.secure` behind a proxy sends no cookie, and no error, until `trust proxy` is set.

## Fastify [5.12]

- **Do not use `request.signal` in a route with a body**: it aborts as soon as the body was read. Abort your own
  controller on `reply.raw` `close` when `!reply.raw.writableFinished`.
- Validation converts JSON bodies too: `null` becomes 0 or `''`. If that matters set `coerceTypes: false`, and convert
  path and query values yourself.
- `additionalProperties: false` removes unknown fields silently. With `removeAdditional: false` the client gets a 400.
  Without the keyword the fields reach the handler.
- A response schema filters fields only for its status. Use `'2xx'`, or a 201 sends the whole object.
- In an async handler return the value, or `return reply` when a callback calls `reply.send()` later. Otherwise the
  client gets an empty 200.
- Hooks apply to their plugin and its children only. An access hook inside `register()` does not protect routes beside
  it.
- The format `uuid` accepts `urn:uuid:...`, which PostgreSQL refuses.
- `requestTimeout` is 0, so set one if no proxy limits slow clients.

## NestJS [12.7]

- **Without decorator metadata `ValidationPipe` accepts every body.** esbuild and tsx do not emit it. Use `tsc`, or
  SWC with `decoratorMetadata`, and test that a bad body gets 400.
- `@Body()` needs a DTO class. An interface, `Dto[]`, `Partial<Dto>` and `@Body('name') name: string` are not checked.
  For arrays use `new ParseArrayPipe({ items: Dto, whitelist: true, forbidNonWhitelisted: true })`: it ignores the
  options of the global pipe.
- Nested lists need `@IsArray()`, `@ValidateNested({ each: true })` and `@Type(() => Item)`, a required nested object
  also `@IsDefined()`.
- `@IsOptional()` and `PartialType` let `null` through. If it is not allowed, use
  `@ValidateIf((_, v) => v !== undefined)`, and `PartialType(Dto, { skipNullProperties: false })`.
- No `enableImplicitConversion`: it turns `'false'` into true. Use `transform: true` with explicit `@Type` and
  `@Transform`.
- Call `app.enableShutdownHooks()`, or nothing is cleaned up on SIGTERM.
