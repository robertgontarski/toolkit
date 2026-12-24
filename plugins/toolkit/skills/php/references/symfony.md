# Symfony

The number in brackets is the first version that has the feature.

## Controllers and validation

- `#[MapRequestPayload]` and `#[MapQueryString]` [6.3] bind input to a DTO and validate it.
  `#[MapUploadedFile]` [7.1].
- Validation stops at the first level. Put `#[Assert\Valid]` on every nested DTO and list of DTOs, and type
  the list as `/** @var list<LineDto> */`, or its items stay plain arrays. That needs
  `phpstan/phpdoc-parser` in `composer.json`, and without it the type is ignored silently. Most constraints accept `null`, so a
  required nullable field also needs `NotNull`.
- Invalid data gives 422 from `#[MapRequestPayload]` but 404 from `#[MapQueryString]`. Set
  `validationFailedStatusCode` [6.4] on the second one.
- With an empty query string, versions before 7.2 do not create the DTO and a required argument fails. A default works in
  every version: `#[MapQueryString] FilterDto $filter = new FilterDto()`.
- A JSON array of objects: `#[MapRequestPayload(type: LineDto::class)] array $lines` [7.1].
- An entity by a field other than id: `#[Route('/product/{slug:product}')]` [7.1], which also renames the
  request attribute to `product`. Before that, `#[MapEntity(mapping: ['slug' => 'slug'])]`.
- Constraints such as `GreaterThan('today')` read the system clock before 8.1. Check "in the future" where the
  project's clock is available.

## Commands

- A plain class with `#[AsCommand]` and `__invoke(): int` [7.3]. Before that, extend `Command` and
  implement `execute()`.
- Every `#[Option]` parameter needs a default. `bool $x = true` creates `--x` and `--no-x`.
- `symfony/lock` keeps two runs of a scheduled command apart.

## HttpClient

- `request()` does not wait and does not throw on a failed connection. Errors come from `getStatusCode()`,
  `getContent()` or `toArray()`, so keep that call inside the same `try`.
- `timeout` is the longest silence, not the total time. Set `max_duration` too.
- `retry_failed` also repeats a POST after some error statuses. For calls that cannot be undone, send an
  idempotency key or limit `http_codes` and `methods`.

## Messenger

- Put ids and plain values in a message, not entities. Load the entity in the handler and skip the work
  if it is gone or its state has changed.
- After 3 retries a message is dropped unless `failure_transport` is set. The default delays are a few
  seconds, too short for a mail server that is down for a minute.
- `UnrecoverableMessageHandlingException` stops the retries. `RecoverableMessageHandlingException` retries
  without a limit.
- A message sent from a handler that runs in a transaction can be handled before a rollback. Add
  `DispatchAfterCurrentBusStamp`.
- Dispatching inside a transaction is safe only with the Doctrine transport on the same connection. If the
  project reads the transport from an environment variable, dispatch after the commit.
- A worker keeps services in memory between messages. A service that stores anything in a property, such as a
  cache or the current tenant, implements `ResetInterface` and clears it. Otherwise the next message sees the
  data of the previous one.

## Services

- One of several services of the same type: `#[Target('name')]` for a named alias,
  `#[Autowire(service: '...')]` for an id. Choosing by the argument's name alone is deprecated [8.1].
- `#[AutowireIterator]` and `#[AutowireLocator]` [6.4] replace `#[TaggedIterator]` and `#[TaggedLocator]`.

## Gone in 8.0

| Use | Instead of |
| --- | --- |
| `$request->query`, `->request`, `->attributes` | `$request->get()` |
| `...\Attribute\Route`, `...\Attribute\Groups` | the `Annotation` namespace |
| `new Length(min: 3)` | `new Length(['min' => 3])` |
| YAML or PHP service files | XML service files |
| `#[AutowireIterator]`, `#[AutowireLocator]` | `#[TaggedIterator]`, `#[TaggedLocator]` |
| `?Vote $vote = null` as the last parameter of `voteOnAttribute()` | the method without it, now a fatal error |
