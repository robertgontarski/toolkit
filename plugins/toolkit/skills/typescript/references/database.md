# SQL, transactions, migrations

For an ORM or query builder read `orm.md` too.

## Transactions

- **On PostgreSQL never catch a failed statement inside a transaction and go on.** The server then answers `COMMIT`
  with a rollback, and `pg`, Drizzle, Knex, TypeORM and Prisma still report success. Use `ON CONFLICT`, a savepoint,
  or let the error leave the transaction.
- Every query inside goes through the client of the transaction, in helpers too. A query on the pool is not rolled
  back, and under load all connections wait for each other.
- Run the steps one after another. After `Promise.all` fails, a branch that is still going can write outside the
  transaction.
- Retry the **whole** function, reads included, a few times with a random delay: `40001` and `40P01` on PostgreSQL,
  1213 and 1205 on MySQL. Look for the code in `err.cause` too.
- A connection that breaks during `COMMIT` leaves an unknown outcome. Do not simply repeat it.
- No remote calls inside a transaction.

## Locks and conditions

- A transaction alone does not protect "read, compute, write". Use one conditional statement and check the number of
  rows, a version column, or `SELECT ... FOR UPDATE`.
- On PostgreSQL lock a parent row with `FOR NO KEY UPDATE`: `FOR UPDATE` also blocks inserts of its children. Use
  `FOR UPDATE` when you need that, for example to count them, or will delete the row.
- To claim jobs use `FOR UPDATE SKIP LOCKED` in the transaction that marks them.
- PostgreSQL stores microseconds, a JS `Date` milliseconds. A cursor or version check built from a `Date` skips or
  repeats rows: carry the column as text. Add a unique column to every `ORDER BY` used for paging.

## `pg` [8.23]

- Put an `error` listener on the pool **and** on every client you check out. A connection lost between two statements
  otherwise ends the process.
- `release()` does not roll back. If `ROLLBACK` failed, or after a `query_timeout`, call `release(true)`.
- Set `connectionTimeoutMillis`: by default a full pool waits for ever. `query_timeout` stops only the waiting, the
  statement may still commit. `statement_timeout` stops it on the server.
- `numeric` and `int8` arrive as strings, but `numeric[]` as floats. A `date` becomes local midnight: register
  `types.setTypeParser(types.builtins.DATE, (v) => v)`.
- Use `timestamptz`. For `timestamp` `pg` uses the zone of the process, postgres.js 4 and Drizzle use UTC.
- For `json` and `jsonb` pass `JSON.stringify(value)` when it can be an array or a string: an empty array is stored as
  `{}`.
- `SET` on a pooled client stays for the next user. Use `SET LOCAL` or `set_config(name, value, true)` in a
  transaction.

## postgres.js [4.3]

- For `jsonb` pass the value itself. A value from `JSON.stringify` is stored as a JSON string.
- Version 4 removed `sql.array()` and lets the server choose parameter types. Check the major first.

## `mysql2` [3.27]

- After 1213 (deadlock) the transaction is over, and later statements run outside it. After 1205 (lock wait) only the
  statement was undone: roll back yourself.
- `affectedRows` counts matched rows, `changedRows` changed ones. For a conditional update put the old value in
  `WHERE` and require `affectedRows === 1`.
- Set `supportBigNumbers` and `bigNumberStrings`, or large ids are rounded. With `timezone: 'Z'` also set the session
  to UTC.
- Refuse arrays and plain objects from a request before `query()`: an array expands into a list at any placeholder,
  and before 3.17 an object into SQL.

## SQLite

- One connection is shared by all requests. Do not `await` between `BEGIN` and `COMMIT`, or other requests join the
  transaction.
- better-sqlite3 needs a synchronous transaction function. With an async one the part after the first `await` is
  committed alone.
- `node:sqlite`: a missing parameter becomes NULL, a `Date` as first argument binds nothing, a second statement in
  `prepare()` is ignored, all without an error. The busy timeout is 0: set `timeout`. Large integers throw until
  `setReadBigInts(true)`.
- Switch to WAL once, in a setup step. When several processes open a new file at once, the change can fail despite the
  timeout.

## Migrations

- For a new filter or sort, check whether an index covers it.
- `CREATE INDEX CONCURRENTLY` cannot run in a transaction, and Drizzle always opens one: run it as a separate step. A
  failed build leaves an invalid index that `IF NOT EXISTS` accepts. Drop it first.
- Old and new code run side by side during a deployment, so some changes need more than one release. Read the
  `toolkit:migrations` skill before you change a schema.
