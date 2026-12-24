# Prisma, Drizzle, TypeORM, Kysely, Knex

Read only the part for the library the project uses. For transactions and locks read `database.md` too.

## Prisma

- **Check the major.** `npm i prisma` installs 8, which has no `PrismaClient`, `prisma generate`, `migrate dev` or
  `$transaction`, while `@prisma/client` stays at 7. For a project on 7 pin `prisma`, `@prisma/client` and the adapter
  to `^7`. For 8 read its documentation first, code from memory does not work.

### Prisma 7 [7.10]

- **An `undefined` value in `where` is dropped**: `deleteMany({ where: { email: undefined } })` deletes every row.
  Check the value, or turn on the preview feature `strictUndefinedChecks`.
- It needs a driver adapter and an `output` path, does not load `.env`, and `migrate dev` no longer generates or
  seeds.
- P2002 has no `meta.target` with the `pg` adapter. Read `meta.driverAdapterError.cause.constraint`, and handle its
  absence.
- `upsert` can fail with P2002 when two run at once. Run it again, inside a transaction the whole transaction.
- An interactive transaction ends after 5 seconds by default.

### Prisma 8 [8.0]

- Database errors have `sqlState`, not a P code. A `Decimal` field takes a `BigNumber`, not a string. Transactions
  have no time limit until you set one.

## Drizzle [0.45, 1.0 rc]

- **`where(undefined)` means no condition**, also on `delete`, and `and()` of only undefined parts is undefined.
  `notInArray(col, [])` matches everything.
- A second `where()` on a `$dynamic()` query replaces the first, and a tenant filter with it. Collect the conditions
  and call `where(and(...conditions))` once.
- The database error is in `err.cause`: `err.cause.code === '23505'`.
- In `sql` an array becomes a list of parameters. Use `inArray`, or `sql.param(array)` with `ANY`.
- In 0.x `migrate()` skips a migration that is older than the last one applied, without an error. After merging a
  branch generate its migration again.

## TypeORM [1.1]

- `save()` writes every difference between your copy and the row, so it reverts changes of others, and it inserts a
  deleted row again. Use `update()` with the changed columns and check `affected`.
- In 0.3 an undefined value in `where` is dropped and `findOneBy({ id: undefined })` returns some row. In 1.x it
  throws, but `find({ where: undefined })` still returns everything.
- 1.x reads a relation with `nullable: false` through an inner join: a parent whose related row is missing disappears.

## Kysely [0.29] and Knex [3.3]

- `numUpdatedRows` in Kysely is a `bigint`. `=== 0` is never true, write `=== 0n`.
- A Knex transaction callback must be `async` and await every query. If it returns no promise, the transaction stays
  open.
- `[]` for a `jsonb` column is stored as `{}` with `pg`. Pass `JSON.stringify(value)`.
