# Tests and static analysis

## What to test

- Behaviour through public methods, and the failures as well as the normal path: refused states, limits
  on both sides, a dependency that fails halfway, a second run of the same job.
- No tests for getters, constructors or plain delegation. Coverage is a hint, not a goal.
- Use the project's fixtures and factories. Do not start a second set.
- Use real value objects. Replace only what leaves the process: network, mail, clock. A small
  hand-written fake is often clearer than a mock. For files use a temporary directory.
- Test repositories against a real database of the same kind as production. A mocked connection proves only
  the mock.
- When code saves a state, check the saved state, not only the object in memory.
- Name the cases of a data provider, so a failure says which one broke.

## PHPUnit

Version 10 needs PHP 8.1, 11 needs 8.2, 12 needs 8.3, 13 needs 8.4.

- Attributes (`#[Test]`, `#[DataProvider]`, `#[CoversClass]`) from 10. Annotations in comments no longer
  work in 12.
- Data providers are `public static`, take no parameters, and their name does not start with `test`.
- `createStub()` when the test only needs an answer, `createMock()` when it checks the call. A mock
  without expectations causes a notice from 12.5. Never call `with()` or `expects()` on a stub.
- Two `expects()` for one method do not describe two calls: both are checked on every call, or the second
  `with()` throws. From 13: `withParameterSetsInOrder()`. Before: one `expects($this->exactly(2))` with
  `willReturnCallback()`. `withConsecutive()` is gone since 10.
- Final classes and enums cannot be mocked. Use the real object or depend on an interface.
- `expectException()` goes right before the one statement that should throw. Nothing after it runs.
- From 13.2 prefer `expectExceptionMessageIsOrContains()` to `expectExceptionMessage()`.
- In a new configuration set `cacheDirectory=".phpunit.cache"` and ignore that directory in git.

## PHPStan

- Describe arrays: `list<Line>`, `non-empty-list<Line>`, `array{id: int, name: string}`,
  `array<string, Money>`. A `list` has keys from 0 without gaps, so `array_filter()` needs
  `array_values()`.
- Correct the type at its source. PHPStan trusts an inline `@var` over `mixed` and PHPDoc types, so a wrong
  one hides real errors. `assert($x instanceof Foo)` checks at runtime, but production settings usually turn
  it off: throw an exception where the check matters.
- An unavoidable ignore: `// @phpstan-ignore argument.type (reason)`. Never `@phpstan-ignore-line`.

## PHP-CS-Fixer

- Use the project's configuration and run it on the files you changed.
- In a new configuration choose `@PER-CS` or `@Symfony`, not both: `@PER-CS` after `@Symfony` overrides
  parts of it.
