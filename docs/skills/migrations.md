# /toolkit:migrations

`/toolkit:migrations` holds rules for changing the schema of a database in use, while old and new code run side by side.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:migrations` |
| Loads by itself | Yes, when you add, rename, drop or retype a column, add a constraint or an index, split a table or fill existing rows |
| Agents | None |
| Needs | Nothing besides Claude Code. To try a migration it needs a throwaway database |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/migrations/SKILL.md) and its `references/` |

## When to use it

Use it for any change of a schema that is in use, in any language.

It is not for query tuning or for designing a whole data model. A new or unused table, or an application that is stopped
for the release, needs one plain migration.

## The rules

A skill of yours can add to this one, not replace it. In `/toolkit:plan`, `/toolkit:develop`, `/toolkit:write-tests` and
the agents that write or review, yours wins where the two differ, see
[a skill about a subject](https://robertgontarski.github.io/toolkit/guides/own-skills/#a-subject).

- After every step the running code works with the new schema and the previous release can come back without touching the
  database, because old and new code use one schema during a release.
- The route with the fewest releases that keeps both is taken, with no rewrite or backfill without need, because each
  adds work and risk.
- When you want the change itself, it also loads `/toolkit:develop`, which asks about the branch, runs the checks and has
  the result judged.

### Before writing

- Claude finds out how a release goes, because it matters whether migrations run before the new code and how long both
  versions overlap.
- It finds out whether the tool wraps files in a transaction and creates the file with the tool's own command, so that
  name, order and locks are right.
- It finds the engine, version, size and traffic of the table and assumes large and busy when it cannot, because locks
  and time depend on them.
- A real database is only read, never in production, with each query shown first, so that nothing touches your data
  unseen.
- It searches for every use of the column, because `SELECT *` or an `INSERT` without a column list can break even when a
  column is added.
- It shows the shape of the change and asks before the first file, and a step that loses data gets a question of its own,
  because lost data does not come back.

### Routes

The routes assume that migrations run before the new code starts, and each keeps old and new code working:

| Change | Releases |
| --- | --- |
| new column with a constant default | one, `NOT NULL DEFAULT` |
| new `NOT NULL` column whose value differs per row | add with a default that can never be a real value and backfill, then drop the default; if every value could be real, or the column is unique or a foreign key, nullable, backfill, `NOT NULL` |
| drop a column | stop using it, and give it a default if it is `NOT NULL` without one, then drop it |
| rename that only a few queries of your own use | code that works with both names, then rename |
| rename with other users, or a type change | add and write both, backfill and read the new, relax the old one and write only the new, drop the old |
| split a table | as the row above, with deletes kept in step too |
| unique constraint, foreign key or check | stop writing bad rows, then clean up and add it |

- A column that running code still uses is not dropped, renamed or tightened, because the previous release may come back.
- A new default has to be one that old code can read, because old code also reads the rows that new code writes.
- An index or constraint on the old column gets its counterpart first, or the new column lacks what the old one gave.
- A trigger can fill the new column while others write only the old one, so that no row is missed.
- Queued messages and cached objects in the old form count as old code, because they outlive the release.
- Public names, such as API fields and export headers, stay unless you ask, because others depend on them.

### New columns

- Money is an integer in minor units or a `DECIMAL`, never a float, because a float cannot hold most amounts exactly.
- A yes/no column is `NOT NULL` with a default unless "unknown" is a real state, or every reader has to handle a third
  value.
- A moment is stored with its zone or in UTC, or nobody can tell later which instant it was.
- A key that others refer to never changes later, unlike an e-mail address, because every reference would have to change
  with it.
- In a composite index the columns compared for equality come first, because the index narrows poorly after a range.
- A fixed set of values is stored the way the project does it, with a word on what adding one costs, so that there are
  not two ways for one thing.

### The whole change

- The directory of migrations holds only this release, because the tool applies every pending file.
- The later releases are prepared too, their migrations and backfill scripts, because an answer in the conversation gets
  lost.
- Claude asks what data without a true value should become and recommends a value that can be found later, so that it can
  still be corrected.
- A migration that has run somewhere else is never edited, because databases that ran it would not get the change.
- Every foreign key gets an index and a decision on delete, so that deleting a parent is neither slow nor a surprise.

### Locks

- The wait for a lock is limited to about a second before each DDL, because a change that only waits already blocks
  everyone behind it, plain reads included.
- DDL, backfill and validation get separate transactions and a migration changes one busy table, so that no lock is held
  through the next step.

### Backfill

- It runs as its own job and not in the migration, once no running process leaves the column empty, and again after a
  rollback, or rows stay empty.
- It goes through the primary key in small ranges with a pause and can resume, so that locks stay short and a stopped run
  goes on.
- The value is computed in the `UPDATE` itself, because an ORM that loads and saves writes back old values of other
  columns.
- For a copy of a column still in use every row that differs is updated, because old code may have changed only the old
  column.
- The loop goes by the key and not "until none is empty", because some rows may stay empty and it would never end.
- Claude checks who polls `updated_at`, because a backfill changes it and fires triggers.
- The whole table is checked at the end and the next step starts only at zero, because rows committed late slip past the
  key.

### Going back

- For each release it says what a rollback of the code does, so that going back is known before it is needed.
- A `down` restores the state or says in the migration why it cannot, so that nobody takes it for a way back.

### Before finishing

- The migration runs on a throwaway database with rows, first with the old code, then the new, and the `down` is tried,
  because both versions have to work.
- What was not measured is named, because an empty table proves nothing about time and locks.
- Nothing runs on a shared, staging or production database, and you get the command, because that step is yours.
- The SQL that the tool really sends is read, because some tools add a transaction.
- A new index is shown to be used with `EXPLAIN`, because an unused one costs writes and gains nothing.
- Without a throwaway database it says that neither direction has run, so that you try it before the merge.

## Details it reads when needed

Claude reads the file of your engine before it writes the DDL.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`postgresql.md`](../../plugins/toolkit/skills/migrations/references/postgresql.md) | which changes are quick, waiting for the lock, `NOT NULL`, constraints, indexes | a migration on PostgreSQL |
| [`mysql.md`](../../plugins/toolkit/skills/migrations/references/mysql.md) | the algorithm of an `ALTER`, waiting for the lock, constraints, replicas | a migration on MySQL |

## What it asks

- `Migration?`, before the first file, with the change, the releases, the table, the locks and the way back: write it,
  change it, or talk it through. It is left out when an approved plan already settles exactly this.
- A question of its own for a step that loses data.
- How a release goes, or which database it is, when that is unclear.
- What data without a true value should become.

## What it changes

After your yes it writes the migrations, and the later releases with their backfill scripts in a place the tool does not
read. It applies them only to a throwaway database.

## Example

```text
Rename the column mail of the users table to email
```

Claude searches for every use of the column, reads the file of your engine and shows `Migration?` with the route: for a
column that only a few queries of your own use, first code that works with both names, then a plain rename.

## Limits

- The details cover PostgreSQL and MySQL. MariaDB differs from MySQL in many of these points.
- Time and locks on a large table are not proven by a small test database.

## Related

- [`/toolkit:devops`](devops.md) covers the job that runs a migration in a pipeline.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md),
  [`toolkit:developer`](../agents/developer.md), [`toolkit:reviewer`](../agents/reviewer.md),
  [`toolkit:code-reviewer`](../agents/code-reviewer.md),
  [`toolkit:performance-reviewer`](../agents/performance-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) load it for a schema change, as do the skills
  for a language.
- [Which rules apply](../how-it-works/rules.md).
