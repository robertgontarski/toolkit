# Spring: beans, transactions, events, jobs, configuration

Checked on Boot 4.2 and Framework 7.1. Where Boot 3 differs, it says so.

## Transactions

- Calls through `this`, private methods, final methods and `@PostConstruct` get no transaction. Move the method to another
  bean, or use `TransactionTemplate`. A final method also sees null in injected fields.
- **A checked exception commits.** Set `rollbackFor`, or once
  `@EnableTransactionManagement(rollbackOn = RollbackOn.ALL_EXCEPTIONS)` [Framework 6.2].
- Do not catch an exception from an inner `@Transactional` method and go on: the shared transaction is already marked, and
  the commit throws `UnexpectedRollbackException`.
- A writing method called from a `readOnly = true` one joins it, and its JPA changes are lost without an error.
- `REQUIRES_NEW` holds two connections. If all threads do it at once, they wait for each other until the timeout. Do that
  work before or after the outer transaction.
- No remote calls inside a transaction.

## Events

- `@TransactionalEventListener` runs after the commit. Its database writes need `REQUIRES_NEW`: JPA changes are otherwise
  lost silently, and JDBC ones have no transaction of their own.
- Its exception is only logged and the caller sees success. Work that must happen goes into an outbox table in the
  original transaction.
- Without an active transaction the listener is not called at all, unless `fallbackExecution = true`.

## Retry and concurrency limits

- Framework 7 has its own `org.springframework.resilience.annotation.Retryable` and `@ConcurrencyLimit`. They do nothing
  without `@EnableResilientMethods`, which Boot does not add.
- `maxRetries = 3` means four calls. By default every exception is retried: narrow `includes` to temporary ones.
- Put the retry where the transaction **starts**. Inside a transaction opened by a caller each new attempt fails.

## `@Async` and `@Scheduled`

- An `ExecutorService` bean of your own switches Boot's executor off and is not used by `@Async` unless it is named
  `taskExecutor`. Define a `ThreadPoolTaskExecutor` with that name, or write `@Async("name")`.
- Without virtual threads the default executor has 8 threads and an unlimited queue. Set
  `spring.task.execution.pool.queue-capacity` **and** `max-size` (not below `core-size`, 8), and handle the rejection. With
  virtual threads only `spring.task.execution.simple.concurrency-limit` counts.
- Return `void` or `CompletableFuture`. An exception from a `void` method is only logged.
- `@Scheduled` jobs share one thread, so one slow job delays the others. With virtual threads a `fixedRate` or cron job can
  overlap **itself**.
- Every instance of the application runs every job. Claim the work in the database, or take a lock there.
- At shutdown running tasks are not waited for on virtual threads, and queued tasks on a pool can be lost. Set
  `shutdown.await-termination` and its period, under `spring.task.execution` for `@Async` and `spring.task.scheduling` for
  `@Scheduled`, and keep important work in a table.
- An application without a web server that uses virtual threads needs `spring.main.keep-alive=true`, or it exits at once.
- `spring.threads.virtual.enabled` removes the limit of 200 request threads. Put limits in front of what is scarce.

## Cache

- Evict after the **outermost** commit, from an `AFTER_COMMIT` listener or with a transaction-aware cache manager. Earlier,
  a concurrent reader puts the old value back.
- The default key holds only the arguments: two methods that share a cache name read each other's values.
- Return immutable values. `sync = true` stops parallel loads but cannot be combined with `unless`, and null is cached.

## Configuration

- A `@ConfigurationProperties` record needs `@Validated` on the class **and** a constraint or `@DefaultValue` on each
  required component. Otherwise a missing setting is null, 0 or false. Use `Integer` with `@NotNull` for required numbers.
- Nested types need `@Valid`, and `@NotNull` on the nested object itself.
- Write units for a `Duration`: a bare `30` is 30 milliseconds, but seconds for some of Boot's own, such as
  `server.servlet.session.timeout`. Hikari's timeouts are plain `long` and refuse `30s`.
- `@Value("${my.max-size}")` in kebab-case. `${my.maxSize}` does not find `my.max-size` or `MY_MAX_SIZE`, and a default
  value hides it.
- A list in a higher source replaces the whole lower list.
- An unknown property gives no error, so a renamed one just stops working. After an upgrade run once with
  `spring-boot-properties-migrator`.

## Startup and shutdown

- The web server already answers while an `ApplicationRunner` works. Send traffic by `/actuator/health/readiness`.
- `@ConditionalOnMissingBean` is reliable only in auto-configuration, not in scanned classes.
- Graceful shutdown of the web server is on from Boot 3.4; before that set `server.shutdown=graceful`. Keep
  `spring.lifecycle.timeout-per-shutdown-phase` below the time the platform gives the container.
