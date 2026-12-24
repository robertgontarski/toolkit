# SQL, PDO, transactions

## Queries

- Placeholders work only for values. Map table names, columns and `ASC`/`DESC` through an allow-list, and
  create one marker per element of an `IN` list.
- Escape `%`, `_` and the escape character in a `LIKE` term, then bind the whole pattern. Use a character
  other than the backslash, such as `ESCAPE '!'`: `ESCAPE '\'` is a syntax error on MySQL.
- Add a unique column at the end of `ORDER BY` when paging. Otherwise rows repeat or disappear between
  pages.
- For a new filter or sort, check whether an index covers it. If none does and the table is large
  or the query frequent, add it with the migration. Otherwise mention it in the summary.

## PDO

- PHP 8.0 and later throw on errors by default. On 7.x, or with a connection you did not create, check
  the mode or the result of every `prepare()`, `execute()` and `commit()`. A failed query must not look
  like an empty result.
- On MySQL, `rowCount()` after an `UPDATE` by default counts changed rows, so saving the same values again gives 0. Do
  not read 0 as "not found". For claiming a row (`SET status = 'taken' ... WHERE status = 'new'`) it is
  reliable.
- MySQL emulates prepared statements by default. With `ATTR_EMULATE_PREPARES => false`, the same named
  marker cannot be used twice in one query.
- MySQL returns `DECIMAL` as a string: keep it one. SQLite returns it as a number, so a test on SQLite does
  not show what production gets.

## Transactions and locks

- Checking a limit and then writing needs a lock, or two requests both pass the check.
- Lock one row that exists: `SELECT ... FOR UPDATE` on the parent by primary key, and take the same lock in
  every place that writes the children. On InnoDB, `FOR UPDATE` on a range that may be empty takes gap
  locks, and concurrent inserts deadlock.
- **On MySQL the lock must be the first query of the transaction.** At the default isolation level an earlier
  plain `SELECT` fixes the snapshot, and the children you read after the lock are then stale, so the check
  passes twice. If something was read before, use `READ COMMITTED` or a locking read for the children.
- Read the clock after you have the lock. The wait can be long.
- Lock rows in the same order everywhere. Be ready to repeat the transaction after a deadlock.
- No remote calls inside a transaction.
- SQLite has no row locks and rejects `FOR UPDATE`. Test locking on the real database with two connections,
  or say plainly that it was not tested.
