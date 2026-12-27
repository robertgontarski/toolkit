# PostgreSQL

Run on 14, 18 and 19. A number in brackets is the first version that has it.

## Which changes are quick

All forms of `ALTER TABLE` below take `ACCESS EXCLUSIVE`, which blocks reads too, unless stated otherwise. What
differs is for how long. `VALIDATE CONSTRAINT` blocks neither reads nor writes.

| Only the catalogue | Reads the whole table | Rewrites the table |
| --- | --- | --- |
| `ADD COLUMN`, also `NOT NULL` with a constant or `now()` as default | `SET NOT NULL` without a valid check | `ADD COLUMN` with `gen_random_uuid()`, `random()`, `clock_timestamp()` |
| `SET DEFAULT`, `RENAME`, `DROP COLUMN` | `ADD CHECK` without `NOT VALID` | `ADD COLUMN` as identity, `serial` or `GENERATED ... STORED` |
| `varchar(n)` to a larger one or to `text` | `ADD COLUMN ... CHECK (...)`, even nullable | `int` to `bigint`, `text` to `varchar(n)`, `json` to `jsonb` |
| `numeric(p,s)` to a larger `p` with the same `s` | `ADD FOREIGN KEY` without `NOT VALID` (blocks writes to both tables) | `numeric` with another scale |

- For a random default: add the column without it, then `SET DEFAULT`, then backfill.
- `now()` as the default gives every existing row the time of the migration.
- `timestamp` to `timestamptz` skips the rewrite only if the session zone is UTC and there is no `USING`, and is right
  only if the stored values are UTC. It rebuilds the indexes on the column in any case.
- Even a quick type change fails if a view uses the column, and deletes its statistics: run `ANALYZE`.
- To see what a statement does, run it on an empty copy of the schema after `SET client_min_messages = debug1`. It
  prints `rewriting table`, `verifying table`, `validating foreign key` or `building index`.
- To make the server refuse a rewrite, a superuser can create an event trigger on `table_rewrite` that raises an
  exception.

## Waiting for the lock

- `SET lock_timeout = '1s'` or less, and repeat with a pause. The default waits for ever. In a transaction use
  `SET LOCAL`; outside one `SET LOCAL` does nothing but warn. The limit counts for each lock, not for the statement.
- If every attempt fails, look for an autovacuum on the table. It gives way only after `deadlock_timeout` (1 s), so
  try once with about `2s`. An autovacuum "to prevent wraparound" does not give way.
- `ADD COLUMN IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS` take the lock even when there is nothing to do.

## NOT NULL

A new column can be `NOT NULL` with a placeholder default from the start, and lose the default after the backfill.
Both steps touch only the catalogue. For a column that exists and is nullable, from 18, in two transactions:

```sql
ALTER TABLE t ADD CONSTRAINT t_c_not_null NOT NULL c NOT VALID;
ALTER TABLE t VALIDATE CONSTRAINT t_c_not_null;
```

Finish with `VALIDATE`, not with `SET NOT NULL`, which reads the table under the full lock. Until then `attnotnull` is
already true: look at `pg_constraint.convalidated`.

Before 18, each step in its own transaction:

1. `ADD CONSTRAINT t_c_check CHECK (c IS NOT NULL) NOT VALID`
2. `VALIDATE CONSTRAINT t_c_check`
3. `ALTER COLUMN c SET NOT NULL`, which now skips the scan
4. `DROP CONSTRAINT t_c_check`. In the same `ALTER TABLE` as step 3 it brings the scan back.

## Checks and foreign keys

- `ADD CONSTRAINT ... NOT VALID`, then `VALIDATE CONSTRAINT` in another transaction. In one file that the tool wraps
  in a transaction the whole scan runs under the first lock.
- `NOT VALID` applies to new writes at once, and a check also to every update of an old bad row. Add it after all
  writers are correct and the rows are cleaned up.
- `NOT VALID` foreign keys on a partitioned table need 18. Before, add them to each partition.
- Dropping a foreign key, or a column that has one, also locks the referenced table completely.
- `NOT ENFORCED` [18] is not a step towards a valid constraint: new rows are not checked either.

## Indexes

- `CREATE INDEX CONCURRENTLY` and `DROP INDEX CONCURRENTLY` run outside a transaction, one per migration. Several
  statements sent in one string count as a transaction, so send `SET` separately on the same connection. Read the SQL
  that the tool really sends: some drop `CONCURRENTLY`.
- For these two set `statement_timeout = 0` and `lock_timeout = 0`. Their wait does not block reads or writes, and a
  timeout leaves an invalid index.
- A failed build usually leaves an invalid index, and `IF NOT EXISTS` then accepts it. Find it with
  `pg_index.indisvalid`, drop it, remove duplicates if the index is unique, and build again.
- Run no other migration on the table meanwhile: it waits for the build, and reads wait behind it.
- Unique constraint: build the unique index concurrently, then `ADD CONSTRAINT ... UNIQUE USING INDEX`.
- On a partitioned table: `CREATE INDEX ... ON ONLY parent`, build concurrently on each partition, then
  `ATTACH PARTITION`.

## Dropping a column

- It silently removes every index that contains the column, multi-column and partial ones too, and multi-column
  `UNIQUE` and `CHECK` constraints. Create the replacement first.
- A view that uses it blocks the drop. Change the view first; `CASCADE` would delete it. `CREATE OR REPLACE VIEW`
  cannot remove a column, and a view created again has lost its grants.
- The space is not returned. `VACUUM FULL` blocks everything, `REPACK (CONCURRENTLY)` [19] only at the end.

## Running code

- Code that works before and after a rename can address columns by position for one release:
  `SELECT id, title FROM t AS x(id, title, state)` and `INSERT INTO t VALUES (DEFAULT, $1, DEFAULT)`. No column may be
  added meanwhile.
- After a column is added or dropped, a prepared `SELECT *` or `RETURNING *` fails with "cached plan must not change
  result type", until the driver prepares it again or the connection is closed. A list of columns survives.
- `ALTER TYPE ... ADD VALUE` works in a transaction, but the value can be used only after the commit.
- Dead rows of a backfill are reused only after `VACUUM`. Leave time for it between batches, and index the new column
  after the backfill.
- Logical replication does not copy DDL: add a column on the subscriber first, drop it on the publisher first.
