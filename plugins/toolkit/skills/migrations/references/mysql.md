# MySQL (InnoDB)

Run on 8.0.46, 8.4.9 and 26.10. A number in brackets is the first version that has it. MariaDB differs in many of
these points: read its own documentation.

## State the algorithm

Try `ALGORITHM=INSTANT` first. If the server refuses, use `ALGORITHM=INPLACE, LOCK=NONE`. If it refuses that as well
(error 1845 or 1846), read the reason: it can be a session setting (`sql_mode`, `foreign_key_checks`). Otherwise the
change blocks writes: use a new column or a tool.

- Without a clause the server falls back to `COPY` and says nothing.
- `INSTANT` accepts no `LOCK=NONE`.
- `INPLACE` for `ADD COLUMN` or `DROP COLUMN`, which could be `INSTANT`, rebuilds the whole table.
- One clause decides for the whole statement: `ADD COLUMN` with `ADD INDEX` is no longer instant. Send them
  separately.

| `INSTANT` | `INPLACE, LOCK=NONE` | `COPY`, blocks writes |
| --- | --- | --- |
| add a column at the end, with a literal default or `CURRENT_TIMESTAMP` [8.0.12] | add, drop or rename an index, `ADD UNIQUE` | change a type, `INT` to `BIGINT` too |
| add a column anywhere, drop a column [8.0.29] | `NULL` to `NOT NULL` and back (rebuild) | shorten a `VARCHAR` |
| rename a column [8.0.28], but `INPLACE` if a foreign key of another table refers to it | widen a `VARCHAR` on the same side of 255 **bytes** | widen it across 255 bytes, 63 to 64 characters in utf8mb4 |
| `SET DEFAULT`, `DROP DEFAULT` | foreign key with `foreign_key_checks=0` | foreign key with checks on, the default |
| append to an `ENUM` | drop an indexed column (rebuild) | add or enforce a `CHECK` |
| add a `VIRTUAL` column at the end | change the primary key (rebuild) | add a `STORED` column, or a column with an expression default |

- A table with a `FULLTEXT` index cannot be rebuilt online: no `NOT NULL` change, and no adding or dropping a column
  except a `VIRTUAL` one.
- For an expression default: add the column without one, then `ALTER COLUMN c SET DEFAULT (...)`, then backfill.
- Do not index an expression on a busy table, it blocks writes. Add a `VIRTUAL` column and index that.
- Instant adds and drops use up row versions: 64 per table, 255 from 9.1. After that `INSTANT` fails with error 4092,
  and without a clause the table is rebuilt. See `TOTAL_ROW_VERSIONS` in `information_schema.INNODB_TABLES`.
- **Before 8.0.41, 8.4.4 and 9.2 an `INPLACE` rebuild could lose rows.** Check the version before any rebuild.

## Waiting for the lock

- Every `ALTER`, instant ones too, waits for open transactions that have only read the table, and all new queries wait
  behind it. `SET SESSION lock_wait_timeout = 2` before DDL and repeat later. The default is a year.
  `innodb_lock_wait_timeout` covers row locks only.
- `INPLACE` needs that lock again at the end. A long transaction then makes the whole build fail and start over.
- Closing the client does not stop an `ALTER`. After a timeout of the tool look in the process list before you try
  again.
- Do not run migrations during a `mysqldump`.

## NOT NULL

- `ADD COLUMN c ... NOT NULL` without a default succeeds and gives old rows `''`, `0` or the first `ENUM` value. No
  error does not mean that the data is right. A `DATE` fails, but only on a table with rows.
- `ADD COLUMN c ... NOT NULL DEFAULT ''` and later `ALTER COLUMN c DROP DEFAULT` are both instant. From a nullable
  column the way is longer: all writers fill it, backfill, then `MODIFY c ... NOT NULL, ALGORITHM=INPLACE, LOCK=NONE`,
  which rebuilds the table. One NULL written during the build makes it fail at the end.
- `MODIFY` replaces the whole definition: repeat the default, comment and character set.
- Without strict `sql_mode` a plain `MODIFY ... NOT NULL` turns NULLs into `''` or `0`. Stating `INPLACE` prevents
  that.

## Constraints

- There is no `NOT VALID`. With `foreign_key_checks=0` a foreign key is added online but old rows are never checked:
  look for orphans before and after. From 26.10 at the latest, a later copying `ALTER` fails on them.
- `ADD UNIQUE` fails at the end on a duplicate written during the build. Stop duplicates in the code first.
- An inline `REFERENCES` after a column is ignored up to 8.4 and enforced from 9.0. Write `FOREIGN KEY (...)`.

## Failure and retry

- DDL commits at once. After a failure in the middle the earlier statements stay, and the repeated file stops at the
  first of them. One `ALTER` per migration; within one `ALTER` it is all or nothing.
- There is no `IF NOT EXISTS` for columns and indexes. A failed build leaves no invalid index: run it again.
- Online changes are kept in a log of 128 MB (`innodb_online_alter_log_max_size`). On error 1799 raise it or choose a
  quieter hour.

## Replicas and tools

- `LOCK=NONE` helps on the source only. A replica runs the same `ALTER` afterwards and lags by its duration.
- For a copy on a busy table, or when replicas must not lag, use gh-ost or pt-online-schema-change. gh-ost does not
  support foreign keys, and `--discard-foreign-keys` silently drops them. pt-online-schema-change needs options for
  them. Both need options for triggers, and adding a unique index can drop duplicate rows without an error.

## Renaming and dropping a column

- Code that works before and after a rename can repeat the statement with the other name on error 1054 (unknown
  column).
- The column vanishes from every index that contains it: `UNIQUE (a, b)` becomes `UNIQUE (a)`. Replace such indexes
  first, in a statement of their own. The drop itself is then instant.
- Views do not block the drop, they fail when read. Triggers fail on the next write.

## Backfill

- Under `REPEATABLE READ`, the default, a range that reaches the end of the table blocks inserts. Use
  `READ COMMITTED`, which skips rows not committed yet, so the comparison at the end is not optional.
- Add `updated_at = updated_at` to the `UPDATE` if the column has `ON UPDATE CURRENT_TIMESTAMP`.
- Compare with `NOT (new <=> f(old))`. The default collation ignores case and accents, so for text compare
  `CAST(... AS BINARY)` of both sides.
