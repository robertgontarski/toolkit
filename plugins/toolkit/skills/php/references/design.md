# Design in PHP

Load the `toolkit:design` skill first: it says where logic belongs and which pattern fits. This file shows how that
looks in PHP.

- A use case has one public method, `execute()` unless the project uses another name.
- Where the shared skill says `switch`, use `match`.
- Repeated `match` on a type or status: an enum with one method per question, backed if the value is stored.
- Strategy: one class per variant, found by the container, in Symfony with `#[AutowireIterator]` [6.4].
- Decorator: in Symfony `#[AsDecorator]`.
- Command: a message and a handler, such as Messenger.
- An object that is hard to create correctly: a named constructor (`Money::ofMinor()`).
- Instead of a Singleton: the container shares services.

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
