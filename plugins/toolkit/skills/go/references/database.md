# SQL, transactions, migrations

## Queries

- Placeholders work only for values. Map columns and `ASC`/`DESC` through an allow-list, and add a unique column
  at the end of `ORDER BY` when paging.
- `IN (?)` does not take a slice. On PostgreSQL use `= ANY($1)`. On MySQL and SQLite write one placeholder per
  element and handle the empty list first.
- `defer rows.Close()` right after the error check, and check `rows.Err()` after the loop: a lost connection ends the
  loop like the last row.
- `Exec` for statements without rows. A `QueryRow` without `Scan` keeps its connection.
- NULL into a `string` or `int` fails only when the first NULL appears. Use a pointer, `sql.Null[T]` [1.22] or
  `COALESCE`. `sql.Null*` has no JSON form.
- Never scan `NUMERIC` money into a `float64`.
- For a new filter or sort, check whether an index covers it.

## Pool

- Set `SetMaxOpenConns` (unlimited by default), `SetMaxIdleConns` (2, so raise it to match) and `SetConnMaxLifetime`.
- Do not query the pool while the same goroutine holds open rows or a transaction. Under load every connection waits
  for a second one, for ever.

## Transactions

- `defer tx.Rollback()` and return the error of `Commit`. **A commit that fails because the connection broke has an
  unknown outcome.** Give it its own error; the caller must not simply repeat it.
- Every query inside goes through `tx`, prepared statements too (`tx.Stmt`). Let repositories take a small
  interface that both `*sql.DB` and `*sql.Tx` satisfy.
- Cancelling the context given to `BeginTx` rolls everything back. Do not return a `tx` from a function that defers
  `cancel()`.
- Read all rows and close them before the next statement on the same `tx`. MySQL reports `bad connection` or
  `busy buffer`, while SQLite accepts it and hides the bug.
- Retry the **whole** function, reads included, a few times with a random delay: on PostgreSQL for `40001` and
  `40P01`, on MySQL for 1213 and 1205. Include the error from `Commit`. The code, or your
  own error for it, must reach the retry.
- No remote calls inside a transaction.

## Locks

- Checking a limit and then writing needs a lock or one conditional statement (`UPDATE ... SET stock = stock - ?
  WHERE id = ? AND stock >= ?`) with a check of the affected rows.
- `SELECT ... FOR UPDATE` works only on a `tx`, and the write uses the same one. Lock a parent row that exists, in the
  same order everywhere, and read the clock after you have the lock.
- Set the wait for a lock well below the timeout of the request (`innodb_lock_wait_timeout`, `lock_timeout`).
  MySQL waits 50 seconds by default, so one blocked row can take the whole pool.
- To claim jobs: `FOR UPDATE SKIP LOCKED` in the transaction that marks them.

## MySQL (`go-sql-driver/mysql`)

- **After 1213 (deadlock) the transaction is over.** Later statements on the same `tx` succeed and are committed one
  by one, and `Rollback` returns nil. Stop at once. After 1205 (lock wait) only that statement is undone: roll
  back yourself.
- At the default isolation level a plain `SELECT` reads an old snapshot. Decide on values from `FOR UPDATE`.
- `RowsAffected` counts **changed** rows, so saving the same values gives 0. That is not "not found", unless the
  DSN has `clientFoundRows=true`.
- `ON DUPLICATE KEY UPDATE` reports 1, 2 or 0 rows. For the id add `id = LAST_INSERT_ID(id)`.
- `parseTime=true`, and leave `loc` at UTC: it does not change the time zone of the session.
- `DATETIME` rounds to whole seconds, upwards too. Use `DATETIME(6)`.
- A context timeout does not stop the query on the server. Add `max_execution_time` for heavy reads.
- `multiStatements=true` belongs to migrations only.

## SQLite

- Set pragmas in the DSN. `db.Exec("PRAGMA ...")` reaches one connection of the pool. In `modernc.org/sqlite`
  foreign keys are off and `busy_timeout` is 0 by default.
- For transactions that read and then write use `_txlock=immediate` together with `busy_timeout`. The timeout
  alone does not help.
- With `:memory:` every connection has its own database. Use `SetMaxOpenConns(1)` and no connection lifetime.
- It has no row locks, so it proves nothing about locking on the production database.

## Migrations

- On MySQL DDL commits at once: one statement per migration.
- `CREATE INDEX CONCURRENTLY` goes alone into its own migration, in goose with `-- +goose NO TRANSACTION`. If it
  fails, it leaves an invalid index, and `IF NOT EXISTS` then skips it: drop it first.
- golang-migrate: `ErrNoChange` is success. Never automate `force`.
- goose does not lock by default. With several replicas use `goose.WithSessionLocker` (PostgreSQL),
  `goose.WithLocker` (MySQL) or one deploy job.
