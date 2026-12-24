# JPA, Hibernate, Spring Data

Checked on Hibernate 7.4 and Spring Data JPA 4.2 with H2. For retries, batches and migrations read `jdbc.md` too.

## When the SQL runs

- `save()` on an entity with a sequence or assigned id sends nothing until the flush. A `try/catch` around it
  **inside** the transaction does not see a unique violation: catch it outside the transactional method.
- After a failed flush or a lock failure the transaction is over. Repeat the whole unit of work in a new one. For a
  duplicate you expect use `insert ... on conflict`.
- At the flush inserts run **before** deletes. To replace a row with a unique key, `flush()` after the delete.
- `JdbcTemplate` in the same transaction does not trigger a flush and reads old data. Call `flush()` first.
- `readOnly = true` drops changes silently.

## Saving

- With an id you assign yourself `save()` calls `merge`: an extra select, an existing row overwritten, and changes to the
  object you passed are lost. Add a `@Version` wrapper field or implement `Persistable`, and use the returned object.
- Do not set the id of an entity with `@GeneratedValue`. From Hibernate 6.6 saving a detached entity whose row is gone
  throws.
- A child in a loaded collection with `CascadeType.ALL` is not deleted by `childRepository.delete(child)`: the cascade
  saves it again, without an error. Remove it from the collection, with `orphanRemoval`.
- Never assign a new list to an `orphanRemoval` collection. Use `clear()` and `addAll()`.
- No `CascadeType.ALL` or `REMOVE` on `@ManyToMany`: it deletes the shared rows. Map it as a `Set`.
- `getReferenceById` does not check that the row exists. The error comes at the flush, as a foreign key violation.

## Locking

- **Optimistic**: compare the version the client sent with the one you loaded, and throw.
  `entity.setVersion(dto.version())` checks nothing.
- `@Version` on a parent does not notice changes to its children. Where a rule covers them, lock the parent, with
  `PESSIMISTIC_WRITE` or `OPTIMISTIC_FORCE_INCREMENT`. If the parent is already loaded, use `em.lock` for the second: a
  query then raises nothing.
- **Pessimistic**: take the lock with the **first** read of the row. If the entity is already loaded, a later lock
  query leaves the old values in it, or throws if it has a `@Version` and the row changed. Use `em.refresh(entity,
  PESSIMISTIC_WRITE)`.
- A bulk JPQL update does not raise the version. Write `update versioned ...`.

## Queries

- `@Modifying(clearAutomatically = true)` also needs `flushAutomatically = true`, or pending changes to other entities
  are lost.
- `join fetch` of a collection with a `Pageable`: up to Hibernate 7.3 the limit is applied in memory. Set
  `hibernate.query.fail_on_pagination_over_collection_fetch=true`. From 7.4 it goes into the SQL, unless the query
  sorts by the fetched collection. A condition on the fetched alias then fails: select the ids first, with `exists`.
- The derived count of a `Page` with `join fetch` counts children, unless the query has `select distinct`. Use
  `@EntityGraph` on a query without the join, or write a `countQuery`.
- Do not filter on the alias of a `join fetch`: the entity then holds part of its collection and looks complete.
- `deleteByX` and `deleteAll()` load every row and delete one by one. Use a `@Modifying` query for many, which skips
  cascades and callbacks. `deleteByX` needs a transaction.
- A repository `Stream` is read inside a transaction and closed.
- Spring Data JPA 4: `Specification.unrestricted()` instead of null.

## Mapping

- `equals` and `hashCode` on a generated id lose the entity in a `HashSet` when it is saved. Use a business key, or a
  constant `hashCode` with an id comparison that treats null as different.
- `@Enumerated(EnumType.STRING)`: the default stores the position. Hibernate's own DDL adds a check on the values, so a
  new constant needs a migration.
- `@ManyToOne` and `@OneToOne` are eager by default. `LAZY` on the `mappedBy` side of `@OneToOne` does not work: one more
  query per row.
- A type behind an `AttributeConverter` needs `equals`, or every read sends an `UPDATE` and raises the version.
- Set `precision` and `scale` for `BigDecimal` and round before saving. The defaults round silently.
- `Instant` goes into `timestamp with time zone`. On MySQL or in a column without a zone fix the JVM and the session to
  UTC. A `LocalDateTime` in the hour skipped by the clock change is stored shifted.
- Long text on PostgreSQL is `@Column(columnDefinition = "text")`. `@Lob` creates an `oid`.
- A sequence in a migration needs `increment by 50`, the default `allocationSize`, and the name `<table>_seq`.
- An `@Embeddable` whose columns are all null is loaded as null.

## Many rows

- `saveAll` does not batch. Set `hibernate.jdbc.batch_size`, `order_inserts` and `order_updates`, and use sequences:
  `IDENTITY` switches insert batching off. For tens of thousands of rows also `flush()` and `clear()` every few hundred.
  `clear()` detaches **everything**: later changes to entities loaded before are lost.
