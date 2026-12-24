# JSON with Jackson

**Find the major version first.** Jackson 2 is `com.fasterxml.jackson.databind`, the default in Boot 3. Jackson 3 is
`tools.jackson.databind`, the default in Boot 4. Both can be on the classpath, and the wrong import then compiles and
does nothing.

## What Jackson 3 changed

| | Jackson 2 | Jackson 3 |
| --- | --- | --- |
| Unknown property | error (Boot ignores it) | ignored |
| `null` for an `int` | 0 | error |
| Missing `int` | 0 | error in a record or constructor, still 0 with setters |
| Text after the first value | ignored | error |
| Enum | `name()` | `toString()`, both ways |
| `java.time` | needs `jackson-datatype-jsr310` | built in |
| Dates | numbers (Boot: ISO text) | ISO text |
| `final` or getter-only list | filled | stays empty, no error |
| Exceptions | `JsonProcessingException`, an `IOException` | `JacksonException`, unchecked |
| Mapper | mutable | immutable, `JsonMapper.builder()` |

- Only `@JsonProperty`, `@JsonIgnore` and the others from `jackson-annotations` keep the `com.fasterxml` package.
  `@JsonSerialize` and `@JsonDeserialize` from the old package are ignored, so a masking serializer stops masking.
- A `catch (IOException e)` around parsing and I/O no longer sees bad JSON.
- An enum with a display label in `toString()` changes the wire format. Put the label in another method.

## In Spring Boot 4

- Change the mapper with a `JsonMapperBuilderCustomizer` or `spring.jackson.*`. A `com.fasterxml` `ObjectMapper` bean has
  no effect on HTTP, and your own `JsonMapper` bean switches the `spring.jackson.*` properties off.
- Date settings are under `spring.jackson.datatype.datetime.*`. The old
  `spring.jackson.serialization.write-dates-as-timestamps` stops the application at startup.

## Strict input, both versions

- `1.9` becomes `1` for an integer, `""` becomes null for an `Integer`, and `1` selects the second constant of an enum.
  Turn off `ACCEPT_FLOAT_AS_INT` and turn on `FAIL_ON_NUMBERS_FOR_ENUMS` (in Jackson 3 an `EnumFeature`, in Boot 4 under
  `spring.jackson.datatype.enum.*`). Turning off `ALLOW_COERCION_OF_SCALARS` also refuses `"12.50"` for a number: do that
  only if no client sends decimals as strings.
- For a required number use `Integer` with `@NotNull`, not `int`. `@JsonProperty(required = true)` checks only that the
  key exists, and only for records and constructors.
- `{"role":"user","role":"admin"}` gives admin. Where a gateway or a signature check reads the same bytes, turn on
  `StreamReadFeature.STRICT_DUPLICATE_DETECTION`. It refuses the whole document, so not where one bad entry must not stop
  the rest.
- Bind moments to `Instant` or `OffsetDateTime`. `LocalDateTime` drops the `Z`. A plain number for an `Instant` is read
  as **seconds**, so `Date.now()` from JavaScript lands far in the future.
- A `LocalDate` accepts `30000`, as days since 1970, and cuts a date-time down to its date. Put
  `@JsonFormat(lenient = OptBoolean.FALSE)` on it. With a pattern such as `dd/MM/uuuu` that also refuses 31/02, which
  otherwise becomes 28 February.
- A `BigDecimal` field is exact. In a `Map` or `JsonNode` turn on `USE_BIG_DECIMAL_FOR_FLOATS`.
- In Jackson 2 `node.asInt()` gives 0 for text. In Jackson 3 `intValue()` throws unless the value is an exact integer.
- When strict parsing refuses a field, answer with its path and your own text, not the exception message, which names
  Java types.

## Request and response types

- PATCH must tell "absent" from "null". Plain nullable fields do not, and neither does `Optional` in a record.
  Use a class whose setter records that it was called, or a `JsonNode` component: Java null is absent, `NullNode` is an
  explicit null.
- Bind a request type and copy the allowed fields. Binding an entity lets a client set `id` and `admin`.
- With Jackson 2 list the variants of a sealed interface in `@JsonSubTypes`. Jackson 3 finds them itself. Test reading,
  not only writing.
- No default typing and no class names as type ids for data from outside.
