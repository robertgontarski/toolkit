---
name: migrations
description: Rules for changing the schema of a database that is in use, in any language, while old and new code run side by side. Use when adding, renaming, dropping or retyping a column, adding NOT NULL, a foreign key, an index or a unique constraint, splitting a table, or filling existing rows. Covers the order of releases, locks, backfills and rollback, with details for PostgreSQL and MySQL. Not for query tuning, or for choosing tables and columns.
---

# Migrations: changing a schema that is in use

**These are rules, not the whole work.** When the user wants the change itself and `toolkit:develop` is not at work yet,
load it too: it asks about the branch, runs the checks and has the result judged.

During a release the old code and the new code use the same schema. Workers, scheduled jobs and queued messages keep
the old version alive longer than the web servers. Two things hold after every step:

- the code that is still running works with the new schema, reads and writes,
- the previous release can come back without touching the database.

**Take the cheapest route that keeps both**: the fewest releases, and no rewrite or backfill that the change does not
need. A new table, a table nobody uses yet, or an application that is stopped for the release needs one plain
migration.

## Before writing

1. Find out how a release goes: do migrations run before or after the new code starts, how long do both versions
   overlap, does the release stop when a migration fails, does a rollback of the code touch the database. If you
   cannot see it, ask: new code without its migration is an outage.
2. Look at the migration tool: does it wrap a file, or all pending files, in one transaction, and how is that turned
   off. Create the file with the tool's own command, so that name and order fit.
3. Find the engine, its version, and the size and traffic of the table. If this session has a tool for the database, read
   the real schema, version and row count there: old migrations do not show an index somebody added by hand. Show each
   query first, only read, never in production, ask when you cannot tell which database it is, and report counts, not
   rows. If the size stays open, assume large and busy, and say so.
4. Search for everything that uses the column: code, jobs, exports, views, triggers, reports, other services.
   `SELECT *`, `RETURNING *`, `INSERT` without a column list and rows mapped by position can break when a column is
   **added**. If the running code has them, name the columns in a release before.
5. Read `${CLAUDE_SKILL_DIR}/references/postgresql.md` or `${CLAUDE_SKILL_DIR}/references/mysql.md` before writing the
   DDL.
6. **Show the shape and ask before the first file**, with AskUserQuestion: `Migration?`, write it (Recommended), change
   it, talk it through. Leave the question out when an approved plan already settles exactly this. Otherwise it holds:

   ```
   Change:    expand, fill, contract, or a plain new table
   Releases:  what goes into which one, and the condition for the next
   Table:     size and traffic, or "assumed large and busy"
   Locks:     which one, and for how long
   Back:      what a rollback does, and what it cannot bring back
   ```

   A step that loses data gets a question of its own, with what is lost, and never travels with the code that stops
   using it.

## Routes

They assume that migrations run before the new code starts. If they run after it, code that relies on a migration
ships one release later.

| Change | Releases, cheapest route first |
| --- | --- |
| New column with a true constant default | one, `NOT NULL DEFAULT` |
| New `NOT NULL` column, value differs per row | 1. add it `NOT NULL` with a default that can never be a real value, such as `''`; all writers fill it; backfill. 2. when no such value is left, drop the default, so that a forgotten column is an error. If every value could be real, or the column is unique or a foreign key: nullable, backfill, then `NOT NULL` |
| Drop a column | 1. stop using it, and give it a default if it is `NOT NULL` without one. 2. drop it |
| Rename, and all users are a few queries of your own | 1. code that works with both names. 2. a plain rename, and code with the new name |
| Rename with other users or many queries, change a type | 1. add the new column, write both, read the old. 2. backfill, then read the new, still write both. 3. relax the old one, write only the new. 4. drop it |
| Split a table | as the row above, and deletes are kept in step too |
| Unique constraint, foreign key, check | 1. code stops writing bad rows. 2. clean up, then add it |

- **Do not drop, rename or tighten a column that running code still uses.** That includes the previous release, for as
  long as it may come back.
- **Old code also reads the rows that new code writes.** Choose a default that it can read and that does no harm in
  its conditions and sorting. A constant fails in a unique or foreign key column: make that one nullable if the old
  code copes with NULL.
- An index or constraint on the old column needs its counterpart before code relies on the new one.
- If old code or other services keep writing only the old column, a trigger can fill the new one.
- Queued messages and cached objects in the old form are old code as well: accept both forms until they are gone.
- Public names, such as API fields and export headers, do not change with the column unless the user asks.

## Deliver the whole change

- The tool applies every pending file, so the migrations directory holds only this release.
- **Prepare the later releases too**, instead of only describing them: their migrations, and a backfill as a script
  that runs, in a place the tool does not read. Test the whole sequence. Write the order and the condition for each
  step where the project keeps such notes, because your answer gets lost.
- When data has no true value, such as a missing country, ask what it should become and wait for the answer. Recommend a
  value that can be found and corrected later.
- **Never edit a migration that has already run somewhere else**, write a new one. Give every foreign key an index, and
  say what happens on delete.

## Locks

- **A change that only waits for its lock already blocks everyone behind it**, plain reads included. One forgotten
  open transaction then stops the table, however quick the change is. Limit the wait to about a second before each DDL
  and repeat later when it fails. Both engines wait practically for ever by default.
- Keep DDL, backfill and validation in separate transactions, and change one busy table per migration.

## Backfill

- Run it as its own job, not inside the migration, when no process that leaves the column empty is running. After a
  rollback run it again. If old code loses something for good, such as decimals, tell the user to pause that job
  during the release.
- Go through the primary key in small ranges, one short transaction each, with a pause. Make it resumable: store the
  last key, or start over when an empty value marks what is left. Slow down when replicas lag.
- Compute the value in the `UPDATE` itself. An object loaded and saved by an ORM writes back old values of other
  columns.
- Skip rows that new code has filled, if the value belongs to the moment of writing. For a copy of a column that is
  still in use update every row that **differs**: old code may have changed only the old column.
- Use the key for progress and not "until none is empty": some rows may stay empty, and the loop never ends.
- It changes `updated_at` and fires triggers. Check who polls that column.
- Finish with a check of the whole table, null-safe. Rows committed late slip past the key. The next step starts only
  at zero.

## Going back

- Say for each release what a rollback of the code does, and what has to run again after it.
- Write a `down` that really restores the state. When it cannot, because the data is gone or new rows no longer fit,
  write that reason in the migration.

## Before finishing

1. On a throwaway database of the same engine and major version, with rows in it, apply the migration, then run the
   **old** code against the new schema, writes too, and the new code. Try the `down`.
2. An empty table proves nothing about time and locks. Say what was not measured, and which statement to try on a copy
   of production size.
3. Do not run migrations or backfills on a shared, staging or production database. Give the user the command.
4. The status command of the tool lists the new file as pending. Read the SQL that the tool really sends: some drop
   `CONCURRENTLY` or add a transaction.
5. Show with `EXPLAIN` that a new index is used. On a small table that proves nothing, so say it.
6. Without a throwaway database say that neither direction has run, and where that can happen before the merge.
