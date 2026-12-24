# Design in Java

Load the `toolkit:design` skill first: it says where logic belongs and which pattern fits. This file shows how that
looks in Java 17 and later.

## Shape

- Package by feature, and keep classes package-private until another package needs them.
- Do not write `FooService` with a single `FooServiceImpl`. Inject the class. Spring Boot proxies classes without an
  interface. Extract an interface for a second implementation or a real boundary.
- Inject through the constructor into final fields. A class without Spring annotations can be created in a test with
  `new`.

## Records

- Copy collections in the compact constructor, or the "immutable" record changes and gets lost in a `HashSet`.
  `List.copyOf(null)` throws, so decide what a missing list means: `tags = tags == null ? List.of() : List.copyOf(tags)`,
  or a named error.
- `Set.copyOf` and `Map.copyOf` lose the order. When it matters, wrap a new `LinkedHashSet` or `TreeMap` with
  `Collections.unmodifiable...`.
- No array components: `equals` compares arrays by identity.
- `BigDecimal` components make `1.0` and `1.00` unequal. Fix the scale in the constructor with `setScale(n, mode)`.
- `toString` prints every component. Override it, or wrap the value, when a component is a password, token or personal
  data.
- A method named `getX` or `isX` on a record becomes a JSON property.

## Sealed types and `switch`

- Omit `default` in a `switch` expression over your own enum or sealed type. For types released separately keep a
  `default` that fails on purpose.
- Pattern `switch` is final in 21. On 17 only sealed types, records and `instanceof` patterns are.
- `default` does not match null. Add `case null` where null is possible.
- Nested record patterns can compile as exhaustive and still throw `MatchException` for a null component. Reject null
  in the record.
- Guarded cases do not count as exhaustive. Leave the last case of a type without a guard, do not add a `default`.
- `valueOf` throws for unknown text. Parse outside values through a method with your own error.

## Null, collections, streams

- `List.of`, `Set.of`, `Map.of` and the `copyOf` variants throw on `contains(null)` and `get(null)`. Replacing
  `Arrays.asList` or a `HashSet` with them can add a `NullPointerException`.
- `Collections.unmodifiableList`, `subList`, `Arrays.asList` and `reversed()` are views. Use `List.copyOf` at a boundary.
- `Stream.toList()` is unmodifiable, `Collectors.toList()` in practice is not. Check for a later `add` or `sort`
  before you swap them.
- `Collectors.toMap` throws on duplicate keys without a merge function, and on null values always. `groupingBy`
  throws on a null key.
- `orElse(expr)` always evaluates `expr`. Use `orElseGet` when it costs something.
- `flag ? integerThatMayBeNull : 0` unboxes and throws. Compare boxed numbers with `equals`.
- `List<Integer>.remove(1)` removes by index.
- With JSpecify `String @Nullable []` is a nullable array, `@Nullable String[]` is an array of nullable elements.
  `@NullMarked` does not cover subpackages.

## Exceptions

- Use try-with-resources. Closing in `finally` replaces the original exception, and a `return` there discards it.
- Checked exceptions do not roll back a Spring transaction by default, see `spring.md`. Prefer unchecked ones for
  business failures in Spring code.

## Patterns

| Pattern | In Java |
| --- | --- |
| Strategy | a `switch` expression over an enum or sealed type for a closed set; a functional interface for one injected behaviour; a `Map` of beans only when variants are added independently, with a check at startup that none is missing |
| Decorator | a class that implements the interface and holds another one. In Spring build the chain in one `@Bean` method and expose only the result. With two beans plus `@Primary`, `List<TheInterface>` still gets both |
| Observer | an outbox row for events that must not be lost. A plain `@EventListener` is a direct call inside the publisher's transaction, and its exception rolls the publisher back |
| State | an enum with a transition table; for stored state `UPDATE ... WHERE id = ? AND status = ?` and a check of the count |
| Builder | only for many optional parameters. Otherwise a record with a named factory method |
| Template method | a function parameter. If a base constructor calls an overridable method, the subclass fields are not set yet |

## Lombok

- No `@Data` on JPA entities, or on mutable objects kept in a `HashSet`.
- `@Builder` ignores the initialiser of a non-final field unless it has `@Builder.Default`.
- `@RequiredArgsConstructor` does not copy `@Qualifier` from the field. Write that constructor by hand.
