# JDBC, transactions, migrations

Notes on PostgreSQL and MySQL come from the documentation and source of their drivers.

## Transactions

- Call `rollback()` in a catch for every `Throwable`, before `finally` restores auto-commit: `setAutoCommit(true)`
  **commits** what is open.
- **A commit that fails because the connection broke has an unknown outcome.** Give it its own error. The caller must not
  simply repeat it.
- PostgreSQL: after a failed statement the transaction is lost, yet `commit()` returns normally and nothing is saved.
  Never swallow the `SQLException` and go on. For a duplicate you expect use `ON CONFLICT DO NOTHING` or a savepoint.
- Repeat the **whole** transaction from outside it, a few times with a random delay, on SQLState `40001` and `40P01`. On
  MySQL look at the error code: 1213 rolled everything back, 1205 only the statement, so roll back yourself.
- In Spring take connections from `JdbcTemplate`, `JdbcClient` or `DataSourceUtils`. `dataSource.getConnection()` is
  outside the transaction.
- No remote calls inside a transaction.

## Locks

- Checking a limit and then writing needs a lock or one conditional statement (`UPDATE ... SET stock = stock - ?
  WHERE id = ? AND stock >= ?`) with a check of the count.
- Lock rows in the same order everywhere, and read the clock after you have the lock.
- Set `lock_timeout` on PostgreSQL in production, not only in tests: it has none by default. MySQL waits 50 seconds
  for a row lock, but a year for the lock of an `ALTER` (`lock_wait_timeout`).
- To claim jobs: `FOR UPDATE SKIP LOCKED` in the transaction that marks them.
- Connector/J counts **matched** rows, so `SET status = 'X' WHERE id = ?` returns 1 also when nothing changed. Put the old
  state into `WHERE`.

## Queries

- `ORDER BY` columns go through an allow-list, with a unique column last when paging.
- An empty list for `IN` breaks on some databases: return an empty result. For `NOT IN` drop the condition instead. Split
  large lists, or pass one array on PostgreSQL (`= ANY(?)`).
- `getInt` returns 0 for NULL. Use `getObject(col, Integer.class)`.
- `timestamptz`: bind and read `OffsetDateTime`. pgjdbc refuses an `Instant`, H2 accepts it.
- Generated keys: name the column, `prepareStatement(sql, new String[]{"id"})` or `update(keyHolder, "id")`. PostgreSQL
  otherwise returns every column.
- `JdbcClient`: `single()` throws when the value is NULL, as with `max()` over no rows. `optional()` does not tell "no
  row" from NULL.
- Map rows to records with wrapper types. A record fails on a missing column, a JavaBean leaves null. A primitive
  component fails on NULL.
- In code that uses both APIs catch `DataIntegrityViolationException`. For a unique violation JPA does not throw its
  subclass `DuplicateKeyException`.

## Batches and streams

- Run a batch inside a transaction. With auto-commit some rows of a failed batch stay.
- A count of -2 (`SUCCESS_NO_INFO`) is a success. Do not test for 1.
- PostgreSQL streams only with auto-commit off **and** a fetch size above 0. Otherwise the whole result is loaded.
- MySQL ignores a normal fetch size. Use `Integer.MIN_VALUE`, or `useCursorFetch=true` with a positive one. With
  `Integer.MIN_VALUE` run nothing else on the connection until the result is read or closed.
- Close `JdbcClient...stream()` and `queryForStream` with try-with-resources, also after `toList()`. Each open one holds a
  connection.

## Pool (HikariCP)

- 10 connections by default. If a thread needs a second one while it holds the first, the pool must have at least
  threads x (connections per thread - 1) + 1.
- Set the driver's `socketTimeout`, or a dead network holds a connection for ever.

## Migrations

- **Boot 4 runs no migration with `flyway-core` alone.** Add `spring-boot-starter-flyway` or `-liquibase`, and the module
  of the database, such as `flyway-database-postgresql`.
- For a new filter or sort, check whether an index covers it.
- `CREATE INDEX CONCURRENTLY` goes alone into its own migration, with `spring.flyway.postgresql.transactional-lock=false`.
  If it fails, drop the invalid index first.
- MySQL commits DDL at once: one statement per file.
- `baseline-on-migrate` skips V1 on an existing schema, because the baseline version is 1. Set it on purpose.
- Never edit an applied migration, not even a comment. A version lower than one already applied stops the startup.
