# pgx v5 and sqlc

For transactions and locks read `database.md` too.

## Queries

- A nil error from `Query` does not mean success. Constraint violations may appear only while reading. Pass the
  rows to `pgx.CollectRows` or `CollectExactlyOneRow`, or check `rows.Err()` after closing. `CollectOneRow` and
  `QueryRow` silently ignore further rows.
- Compare with `errors.Is(err, sql.ErrNoRows)` in code that may get errors from both APIs. From 5.7 it also matches
  `pgx.ErrNoRows`; the other way round it does not.
- **A nil slice is sent as NULL.** `id <> ALL($1)` with a nil slice then matches no row. An empty slice is fine. A
  nil map or slice for a `jsonb` column is stored as NULL, not as `{}`.
- pgtype values built by hand need `Valid: true`, or they are written as NULL.
- List the columns. After a migration `SELECT *` fails once on every connection, because the statement is cached.

## Time

- Use `timestamptz`. For a `timestamp` column pgx drops the offset, so call `.UTC()` first. A
  `timestamptz` is read back in the local zone of the machine, a `timestamp` as UTC.
- PostgreSQL keeps microseconds. Truncate before you compare a value in Go with the stored one: tests that pass on
  macOS fail on Linux.

## Transactions

- The context given to `Begin` covers only that command. Cancelling it does **not** roll back, so always defer
  `Rollback`, or use `pgx.BeginFunc`.
- After a failed statement the transaction is lost, and `Commit` returns `pgx.ErrTxCommitRollback`. For a
  duplicate you expect use `ON CONFLICT DO NOTHING`, or a savepoint (`tx.Begin`).
- A context that expires during a query closes the connection. To survive a slow statement inside a transaction, use
  the server's `statement_timeout` and a savepoint.

## Connections

- Set `pool_max_conns`. The default follows the CPU count of the host, not the container or the server's limit.
- Behind PgBouncer in transaction mode the default needs PgBouncer 1.21 and `max_prepared_statements` above 0.
  Otherwise set `default_query_exec_mode=cache_describe` or `exec`. With `exec` pass JSON as a string, not as
  `[]byte`.
- `SendBatch` with the simple protocol needs 5.12 or later, which fixes an SQL injection. Through `database/sql`
  use 5.13 or later: older versions could repeat a statement that had already run.

## sqlc

- Set `emit_empty_slices: true` when lists go to JSON.
- Use `sqlc.narg` for optional parameters in `coalesce(..., col)`, or a missing field clears the column.
- `sqlc.slice` with an empty slice becomes `IN (NULL)`. With `NOT IN` that matches no row
  instead of all, so run a query without the condition.
