# Tests

## What to test

- Behaviour through public methods, and the failures as well as the normal path: refused states, limits on both sides, a
  dependency that fails halfway, a second run of the same job.
- For each guarantee you claim, break it once in a copy of the project and see a test fail. The copy can still write to the
  original database: section 5 of the `toolkit:write-tests` skill says how to make one. A deadlock test whose input is
  already sorted proves nothing.
- Calling a job method tests its logic, not its trigger. Keep one test that shows the scheduler or listener fires.
- Replace only what leaves the process: network, mail, clock. Inject a `Clock`.

## Tests that never run

- Surefire runs `Test*`, `*Test`, `*Tests` and `*TestCase`. `FooSpec` and `FooIT` are skipped without a message. `*IT`
  needs the failsafe plugin with **both** goals, `integration-test` and `verify`, and `mvn verify`.
- Surefire skips `@Test` in a static nested class, Gradle runs it. Use a non-static inner class with `@Nested`.
- `org.junit.Test` in a JUnit 5 or 6 project is skipped by surefire up to 3.5. Next to a
  Jupiter `@Test`, `@Before` is always ignored.
- A failed assumption leaves the build green. In CI fail when the database is missing.

## Assertions that prove nothing

- `assertThat(x)` alone, `satisfies(v -> v.equals(y))`, `SoftAssertions` without `assertAll()`, and `allSatisfy` on an
  empty list all pass. `await()` without `until...` too.
- One call in the lambda of `assertThrows`, and the narrowest type: `RuntimeException` accepts a
  `NullPointerException`.
- An assertion on another thread does not fail the test. Collect every `Future` and call `get` with a timeout.
- That something does **not** happen: `await().during(d).atMost(longer).untilAsserted(...)`. A plain `untilAsserted`
  passes at once.
- Compare `BigDecimal` with `isEqualByComparingTo`, inside recursive comparisons with
  `withComparatorForType(BigDecimal::compareTo, BigDecimal.class)`.

## Mockito

- Call the constructor instead of `@InjectMocks`, which leaves null for a dependency without a mock.
- `verify` and captors see the **final** state of an argument. If the code clears a list after the call, copy it in an
  `Answer`.
- `thenReturn(list)` gives the same instance each time. Use `thenAnswer` for mutable values and streams.
- `anyString()` and `any(Type.class)` do not match null. On spies write `doReturn(x).when(spy).call()`.
- If the code catches `Exception`, it also swallows Mockito's complaint about wrong arguments. Assert the outcome.
- `mockStatic` works only on the thread that created it.

## Spring

- **A `@Transactional` test, `@DataJpaTest` included, hides the commit.** Constraints are not checked without a `flush()`,
  `AFTER_COMMIT` listeners never run, and lazy loading works that fails in production. Test commit behaviour without it
  and clean up yourself.
- In it, use no `assertTimeoutPreemptively` and no Awaitility for its own data: another thread does not see the
  transaction.
- On a real port (`RANDOM_PORT`) nothing is rolled back, and `@WithMockUser` has no effect.
- `MockMvc` does not do the container's error dispatch. Test the body and status of one unexpected error on a real port.
- `@DataJpaTest` silently replaces a configured database with H2. Use `@ServiceConnection`, or
  `@AutoConfigureTestDatabase(replace = NONE)`.
- `@WebMvcTest` does not load your `SecurityFilterChain`: `@Import` its class. Unsafe methods need `.with(csrf())`.
- `flush()` and `clear()` before you read back what you saved, or you compare the object with itself.
- `@MockitoBean(enforceOverride = true)` fails if there is nothing to replace. Without it you may get an unused mock
  beside the real bean. Every different set of mocks starts another context: share one base class or annotation.
- Extra beans go into a nested `@TestConfiguration`. A nested `@Configuration` replaces the application's.
- `src/test/resources/application.properties` hides the main file of the same name. Use `application-test.properties`
  with a profile.
- Finish with an expectation: a `MockMvcTester` or `RestTestClient` call without one accepts a 404. Call
  `MockRestServiceServer.verify()`.

## Boot 4

- `spring-boot-starter-test` has no slices. Add one test starter per technology, such as
  `spring-boot-starter-webmvc-test` and `spring-boot-starter-data-jpa-test`. Without
  `spring-boot-starter-security-test` a `@WebMvcTest` runs **without security**.
- The annotations moved, for example to `org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest` and
  `org.springframework.boot.data.jpa.test.autoconfigure.DataJpaTest`.
- `@MockBean` and `@SpyBean` are gone: `@MockitoBean`, `@MockitoSpyBean`.
- `@SpringBootTest` alone gives neither `MockMvc` nor a client. Add `@AutoConfigureMockMvc` or
  `@AutoConfigureRestTestClient`. `TestRestTemplate` is deprecated in 4.2.
- Testcontainers 2: artifacts `testcontainers-postgresql`, `testcontainers-junit-jupiter`, classes in
  `org.testcontainers.postgresql`.
