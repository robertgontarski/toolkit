---
name: migrations
description: Rules for changing the schema of a database in use, in any language, while old and new code run side by side. Use when adding, renaming, dropping or retyping a column, adding NOT NULL, a foreign key, an index or a unique constraint, splitting a table, or filling existing rows. Covers the order of releases, locks, backfills, rollback and the type of a new column, with details for PostgreSQL and MySQL. Not for query tuning or designing a whole data model.
---

# Migrations: changing a schema that is in use

**These are rules, not the whole work.** When the user wants the change itself and `toolkit:develop` is not at work yet,
load it too: it asks about the branch, runs the checks and has the result judged.

During a release old and new code use the same schema. Workers, scheduled jobs and queued messages keep the old version
alive longer than web servers. After every step:

- the running code works with the new schema, reads and writes,
- the previous release can come back without touching the database.

**Take the cheapest route that keeps both**: the fewest releases, and no rewrite or backfill without need. A new or
unused table, or an application stopped for the release, needs one plain migration.

## Before writing

1. Find out how a release goes: do migrations run before or after the new code starts, how long do both versions
   overlap, does a failed migration stop the release, does a rollback of the code touch the database. If unclear, ask:
   new code without its migration is an outage.
2. Does the migration tool wrap a file, or all pending files, in one transaction, and how is that turned off? Create the
   file with the tool's own command, so name and order fit.
3. Find the engine, its version, and the size and traffic of the table. With a tool for the database in this session,
   read the real schema, version and row count there: old migrations do not show an index somebody added by hand. Show
   each query first, only read, never in production, ask when you cannot tell which database it is, and report counts,
   not rows. If the size stays open, assume large and busy, and say so.
4. Search for every use of the column: code, jobs, exports, views, triggers, reports, other services. `SELECT *`,
   `RETURNING *`, `INSERT` without a column list and rows mapped by position can break when a column is **added**. If
   running code has them, name the columns one release earlier.
5. Read `${CLAUDE_SKILL_DIR}/references/postgresql.md` or `${CLAUDE_SKILL_DIR}/references/mysql.md` before writing the
   DDL.
6. **Show the shape and ask before the first file**, with AskUserQuestion: `Migration?`, write it (Recommended), change
   it, talk it through, labels too in the language of the conversation. Leave the question out when an approved
   plan already settles exactly this. Otherwise it holds:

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

They assume that migrations run before the new code starts. If not, code that relies on a migration ships one release
later.

| Change | Releases, cheapest route first |
| --- | --- |
| New column with a true constant default | one, `NOT NULL DEFAULT` |
| New `NOT NULL` column, value differs per row | 1. add it `NOT NULL` with a default that can never be a real value, such as `''`; all writers fill it; backfill. 2. when no such value is left, drop the default, so that a forgotten column is an error. If every value could be real, or the column is unique or a foreign key: nullable, backfill, then `NOT NULL` |
| Drop a column | 1. stop using it, and give it a default if it is `NOT NULL` without one. 2. drop it |
| Rename, used only by a few queries of your own | 1. code that works with both names. 2. a plain rename, and code with the new name |
| Rename with other users or many queries, change a type | 1. add the new column, write both, read the old. 2. backfill, then read the new, still write both. 3. relax the old one, write only the new. 4. drop it |
| Split a table | as the row above, and deletes are kept in step too |
| Unique constraint, foreign key, check | 1. code stops writing bad rows. 2. clean up, then add it |

- **Do not drop, rename or tighten a column that running code still uses.** That includes the previous release, as long
  as it may come back.
- **Old code also reads the rows that new code writes.** Choose a default that it can read, harmless in its conditions
  and sorting. A constant fails in a unique or foreign key column: make it nullable if old code copes with NULL.
- An index or constraint on the old column needs its counterpart before code relies on the new one.
- A trigger can fill the new column while others write only the old one.
- Queued messages and cached objects in the old form count as old code: accept both forms until they are gone.
- Public names, such as API fields and export headers, stay unless the user asks.

## New columns

- Money is an integer in minor units or a `DECIMAL`, never a float.
- A yes/no column is `NOT NULL` with a default, unless "unknown" is a real third state.
- A moment is stored with its zone or in UTC, as the project does it.
- No key that others refer to may change later, as an e-mail address does.
- In a composite index columns compared for equality come before the one compared by range.
- A fixed set of values is stored as the project already does it. Say what adding one costs.

## Deliver the whole change

- The tool applies every pending file, so the migrations directory holds only this release.
- **Prepare the later releases too**, do not only describe them: their migrations, and a backfill as a script that runs,
  in a place the tool does not read. Test the sequence. Write the order and condition of each step where the
  project keeps such notes: your answer gets lost.
- When data has no true value, such as a missing country, ask what it should become and wait. Recommend one that can be
  found and corrected later.
- **Never edit a migration that has already run somewhere else**, write a new one. Give every foreign key an index, and
  say what happens on delete.

## Locks

- **A change that only waits for its lock already blocks everyone behind it**, plain reads included. One forgotten open
  transaction then stops the table, even for a quick change. Limit the wait to about a second before each DDL, and
  repeat later when it fails.
- DDL, backfill and validation get separate transactions, and a migration changes one busy table.

## Backfill

- Run it as its own job, not in the migration, once no running process leaves the column empty. After a rollback run it
  again. If old code loses something for good, such as decimals, tell the user to pause that job during the release.
- Go through the primary key in small ranges, one short transaction each, with a pause. Make it resumable: store the
  last key, or start over when an empty value marks what is left. Slow down when replicas lag.
- Compute the value in the `UPDATE` itself. An ORM that loads and saves an object writes back old values of other
  columns.
- Skip rows new code has filled, if the value belongs to the moment of writing. For a copy of a column still in use
  update every row that **differs**: old code may have changed only the old column.
- Loop by the key, not "until none is empty": some rows may stay empty, and it never ends.
- It changes `updated_at` and fires triggers. Check who polls that column.
- Finish with a check of the whole table, null-safe. Rows committed late slip past the key. The next step starts only
  at zero.

## Going back

- Say for each release what a rollback of the code does, and what has to run again.
- Write a `down` that really restores the state. If it cannot, because data is gone or new rows no longer fit, write
  that reason in the migration.

## Before finishing

1. Apply the migration to a throwaway database of the same engine and major version, with rows in it. Run the **old**
   code against the new schema, writes too, then the new code. Try the `down`.
2. An empty table proves nothing about time and locks. Say what was not measured, and what to try on a copy of
   production size.
3. Do not run migrations or backfills on a shared, staging or production database. Give the user the command.
4. The tool's status command lists the new file as pending. Read the SQL that the tool really sends: some add a
   transaction.
5. Show with `EXPLAIN` that a new index is used, or that the table is too small for it.
6. Without a throwaway database say that neither direction has run, and where it can before the merge.
