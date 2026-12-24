# Doctrine

ORM 2 and 3, and DBAL 3 and 4, differ a lot, so check which ones are installed. For transactions and locks
read `database.md` too.

## Entities

- `final` or `readonly` entities work only with native lazy objects, which need PHP 8.4 and the option
  turned on. Otherwise leave entities open.
- Use `DateTimeImmutable` with the immutable types, such as `Types::DATETIME_IMMUTABLE`. In DBAL 4 the
  mutable types no longer accept it.
- `DATETIME` columns store no offset. Convert to UTC before saving, or to the one zone the project uses.
- `enumType` on an existing column fails on every stored value that is not a case. Check the data or
  migrate it first.

## Queries

- Fetch-join the relations you will read, or each row runs its own query.
- Never filter on a fetch-joined collection. `->addSelect('c')->where('c.status = :s')` leaves an incomplete
  collection on the entity, and later reads in the same request, even `find()`, treat it as complete.
  Filter with a second join that is not selected, or with `EXISTS`.
- `setMaxResults()` with a fetch-joined collection limits joined rows, not entities. Use Doctrine's
  paginator: `OffsetPaginator` from ORM 3.7, `Paginator` before. Pass `fetchJoinCollection: false` when you
  join only to-one relations, which saves a query.

## Locks

- `$em->lock($entity, LockMode::PESSIMISTIC_WRITE)` and a query with `setLockMode()` lock the row but keep the
  old values of an entity that is already loaded. Use
  `$em->find($class, $id, LockMode::PESSIMISTIC_WRITE)` and check the state after it.

## Batches

- Iterate with `toIterable()`. It does not work with a fetch-joined collection.
- In a loop that touches only the database, `flush()` and `clear()` every few hundred rows, and once more at the end. `clear()` detaches everything,
  so objects loaded before the loop have to be loaded again.
- If each item makes a remote call, `flush()` after each item.
- An exception in `flush()` closes the EntityManager, and every later `flush()` fails. To go on with the next
  item, call `ManagerRegistry::resetManager()` and load the entities again. If the failed
  `flush()` was recording a payment, stop instead. For a duplicate you expect, use an `INSERT` through DBAL instead of catching the exception.

## Removed in ORM 3

- `flush($entity)` and `clear($class)` accept the argument silently and act on **everything**.
- `merge()`, `Query::iterate()` and `EntityManager::create()` are gone. Use a fresh query, `toIterable()`
  and the constructor.
- Annotation and YAML mappings are gone. Use attributes.
