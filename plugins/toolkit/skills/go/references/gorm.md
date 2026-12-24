# GORM v2

Checked on 1.31. For transactions and locks read `database.md` too.

## Writing

- `Updates` with a struct skips zero values, so `false`, `0` and `""` are not saved, without an error. Use a map or
  `Select("Name", "Active")`. Do not use `Select("*")`: it also writes the primary key.
- `default:` on a field whose zero value has a meaning replaces it: creating with `Active: false` stores `true`. Use a
  pointer.
- Do not use `Save` for updates. It writes every column and inserts the row if it is gone. Use
  `Model(&x).Where(...).Select(...).Updates(...)` and check `RowsAffected`.
- `Save` on a parent neither updates nor deletes existing children. Use `FullSaveAssociations` for edits and delete
  removed children yourself: `Association().Replace` only clears their foreign key.

## Reading

- A struct in `Where` skips zero values too: `Where(&User{ID: 0})` has no condition, and `First` returns any row.
- A `*gorm.DB` after `Where` or `Model` collects conditions. Call `.Session(&gorm.Session{})` before you make two
  queries from one base.
- Pass a fresh struct to `First` and `Find`. A primary key left in it is added to the query.
- Only `First`, `Take` and `Last` return `ErrRecordNotFound`. After `Find`, `Scan`, `Update` and `Delete` check
  `RowsAffected`.
- `NOT IN ?` with an empty slice becomes `NOT IN (NULL)` and matches nothing. Leave the condition out.
- **A string condition is raw SQL**: `db.First(&u, c.Param("id"))` is an injection. Write `Where("id = ?", id)`,
  and pass `Order` only values from an allow-list.

## Transactions and errors

- In `db.Transaction` return every `result.Error` and use only `tx`. An error you do not return is committed.
- `gorm.ErrDuplicatedKey` needs `gorm.Config{TranslateError: true}`.

## Soft delete

- `Raw`, hand-written joins, and `Table` with a map or another struct do not filter deleted rows.
- A unique index still counts them. On PostgreSQL use a partial index `WHERE deleted_at IS NULL`; MySQL has none,
  so add to the index a column that is 0 for live rows and unique for each deletion, such as the id of the row.
