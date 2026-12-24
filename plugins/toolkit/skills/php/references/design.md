# Design: classes, layers, patterns

For new classes and business logic. If the project already has a layout, follow it, even where this file
says otherwise.

## Propose the better solution

Do not stop at the literal request when you see a better shape for the code.

- Give **one** recommendation: what to change, what it gives, what it costs. Name an alternative only if
  the choice is close.
- It widens the task (more modules, a public interface, a new dependency): do what was asked, and propose
  the rest in the summary. Ask first only if the request cannot be done well without it.
- If the people who change the rules are not developers, or the rules change often, propose where the values
  should live: constants, configuration or a table with validity dates.

## Layers

- **A use case does one thing** and has one public method, `execute()` unless the project uses another
  name. It loads, calls the domain, saves.
- **A controller, command or message handler** translates its input, calls the use case and translates the
  result. No business decisions.
- **A repository only maps** objects to rows and back. It does not read the clock, hide a business decision or
  call other repositories and services. It may filter by status when its name says so.
- **Entities guard their own rules.** Check the format of input at the edge, and business rules in the
  entity. Commands and queues do not pass through HTTP validation, so a rule that lives only there is
  missing for them.
- **An interface marks a real boundary**: payments, another service, the clock, a second implementation
  that exists. Not one for every class.

## Types and names

- Make a value object when the value has a rule, appears in two or more signatures, or can be swapped with
  another argument of the same type. Text without rules stays a `string`.
- One concept has one name in code, database and API: the one the business uses. No `DataManager` or
  `processItem()`.
- Name a condition when the name says more than the expression: `$order->isRefundable()`. Leave a simple
  `&&` where it is.
- A comment gives a reason: `// why: the supplier rounds half down, so we do too`.

## From symptom to pattern

Start with the simplest shape that holds the rules in one place: a method, a `match`, an enum with methods. Move
to classes when that stops being enough.

| You see | Propose |
| --- | --- |
| the same `match` on a type or status in several places | an enum with one method per question |
| variants that need their own services, have a lot of logic, or are added often | Strategy: one class per variant, found by the container |
| types of a foreign API used in the domain | Adapter behind your own interface |
| cache, logging or retries that hide the logic or repeat across methods | Decorator; in Symfony `#[AsDecorator]`. Retry only calls that are safe to repeat |
| one action with a growing list of consequences | Observer: an event sent after the commit. What must succeed together with the action stays in the use case |
| work that can happen later | Command: a message and a handler, such as Messenger |
| many ordered rules that change independently or come from different modules | Chain of Responsibility: a list of small classes. A few guard clauses stay in the method |
| an object that is hard to create correctly | a named constructor (`Money::ofMinor()`), a factory, or a Builder in tests |
| the same few services always called together | one use case with the whole operation, not a separate Facade |
| a tree handled with special cases per level | Composite |

Leave the pattern out when:

- there is one variant, or a few fixed ones with a line of logic each, and nothing announces more,
- a function, a closure, a `match` or something the framework already has is enough,
- the reader would have to open more files to understand the same thing.

Never propose a Singleton: the container shares services. Name classes after the business
(`WeekendPricing`), not after the pattern (`PricingStrategyImpl`).

## Examples

The entity decides, not its caller:

```php
// before
if ($order->status() !== OrderStatus::Pending) {
    throw new OrderCannotBeApproved($order->id);
}
$order->setStatus(OrderStatus::Approved);

// after: the same check inside the entity
$order->approve();
```

A few fixed variants fit in one enum:

```php
// before: the same match on 'courier' and 'locker' in the price and in the delivery time

// after
enum DeliveryMethod: string
{
    case Courier = 'courier';
    case Locker = 'locker';

    public function price(int $startedKilograms): Money
    {
        return match ($this) {
            self::Courier => Money::ofMinor(1500 + 200 * $startedKilograms, 'PLN'),
            self::Locker => Money::ofMinor(990, 'PLN'),
        };
    }

    public function deliveryDays(): int
    {
        return match ($this) {
            self::Courier => 1,
            self::Locker => 2,
        };
    }
}
```

One class per method pays off when, for example, the courier price comes from the courier's API.

The repository receives the time, and its name says what it filters:

```php
// before: reads the clock and decides what "due" means
public function findDue(): array;

// after
/** @return list<Invoice> */
public function findUnpaidDueBefore(\DateTimeImmutable $moment): array;
```
