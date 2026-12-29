# /toolkit:java

`/toolkit:java` holds rules for Java and Spring, focused on the mistakes that are easy to miss in otherwise good code.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:java` |
| Loads by itself | Yes, when you write, change, fix or review Java code |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/java/SKILL.md) and its `references/` |

## When to use it

Use it for Java code, also with Spring Boot, Spring Security, JPA, Hibernate, JDBC, Jackson, `HttpClient`, JUnit,
Mockito, Maven and Gradle.

It is not for Kotlin or Android. A review uses the same rules as a checklist and edits nothing unless you ask.

## The rules

Your project instructions and your own skills win over this skill. With `Replaces toolkit:java.` in a skill of yours,
this one is not used. Without that sentence both are used, and yours wins where they differ, see
[add to or replace a language skill](https://robertgontarski.github.io/toolkit/guides/own-skills/#add-to-or-replace-a-language-skill).

The surrounding code decides naming, structure and formatting. It does not excuse a new bug.

### Before writing

- Claude reads `pom.xml` or `build.gradle(.kts)`, because the release set there limits the syntax and the library, not
  the JDK on your machine.
- It checks the major version of Spring Boot, Jackson and Hibernate, because Boot 4 with Jackson 3 differs in ways that
  compile and then silently do nothing.
- It reads a neighbouring class and its test, because the surrounding code decides naming and structure.

### While writing

- A better solution is proposed with what it gives and costs and built only after your yes, because how far a task
  reaches is your decision.
- A comment gives only a reason that the code cannot show and is corrected when the change makes it untrue, because a
  comment that retells the code says nothing and goes stale.
- A state, setting or class is added only for a failure that the code can meet, because the shorter solution with the
  same guarantees is better.
- States are checked with an allow-list, with a `switch` expression without `default`, so that the compiler reports a
  missing case.
- Bad input, unexpected stored data and a system that did not answer stay three different failures, because the caller
  has to know which one happened.
- A replaced exception keeps its cause, so that what really failed is not lost.
- An exception is logged or rethrown, not both, so that one failure does not show twice.
- Clients get only messages that Claude wrote, because the text of a parser, driver or HTTP exception shows what is
  inside.
- `@Transactional`, `@Async`, `@Cacheable`, `@Retryable` and `@PreAuthorize` are never relied on for a call through
  `this` or on a private or final method, because they work only through their proxy.
- `InterruptedException` is rethrown, or the flag restored and the loop left, or the thread cannot be stopped.
- Every executor and client has an owner that closes it, because an exception inside `submit()` is reported nowhere.
- Every remote call has a connect timeout and a read timeout, because most Java clients have none by default.
- Every new endpoint gets an access decision, because an id taken from the request can belong to somebody else.
- No business limit is invented, such as a maximum price, because that is a decision about your business.
- One `Clock` gives every "now", so that validation and the rest of the code agree on the time.
- A new table or column comes with a migration, so that every environment gets it.

### Before finishing

- The build runs through the wrapper of the project with its JDK, because `mvn test` does not run `*IT` classes.
- Claude checks in the output that the new tests ran and executes one failure, never against live services or a shared
  database, because a skipped test leaves the build green.
- Correctness that lives in SQL, a lock or a constraint is tested on the real database, because H2 proves nothing about
  locking or dialect.
- A finding is fixed in the code, and `@SuppressWarnings` with a reason is the last resort, because a suppression only
  hides it.
- The summary names what was not run and what was assumed, such as the unit of an amount, so that you can check it.

## Details it reads when needed

Claude reads only the files whose subject the task touches, and a small change often needs none.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`design.md`](../../plugins/toolkit/skills/java/references/design.md) | packages, records, sealed types, collections, exceptions, patterns, Lombok | new types or packages, moved logic, records, collections in an API, Lombok |
| [`input.md`](../../plugins/toolkit/skills/java/references/input.md) | numbers and money, dates, text, files and archives, URLs, XML, secrets | money, dates, parsing text, CSV, XML, files, URLs or passwords |
| [`json.md`](../../plugins/toolkit/skills/java/references/json.md) | what Jackson 3 changed, strict input, request and response types | JSON with Jackson, a request or response type, PATCH |
| [`concurrency.md`](../../plugins/toolkit/skills/java/references/concurrency.md) | executors, futures, virtual threads, interruption, shutdown, commands | threads, executors, `CompletableFuture`, locks, shutdown or running a command |
| [`http.md`](../../plugins/toolkit/skills/java/references/http.md) | timeouts, Spring clients, repeated calls, redirects, the JDK's server | calling an HTTP service or the JDK's `HttpServer` |
| [`spring.md`](../../plugins/toolkit/skills/java/references/spring.md) | transactions, events, retries, `@Async`, `@Scheduled`, cache, configuration | Spring beans, `@Transactional`, events, jobs or configuration |
| [`spring-web.md`](../../plugins/toolkit/skills/java/references/spring-web.md) | validation, errors, Spring Security, webhooks, streaming, uploads, proxies | Spring controllers or Spring Security |
| [`jdbc.md`](../../plugins/toolkit/skills/java/references/jdbc.md) | transactions, locks, queries, batches, the pool, migrations | SQL through JDBC, any transaction or lock, Flyway or Liquibase |
| [`jpa.md`](../../plugins/toolkit/skills/java/references/jpa.md) | when the SQL runs, saving, locking, queries, mapping, many rows | JPA, Hibernate or Spring Data repositories |
| [`testing.md`](../../plugins/toolkit/skills/java/references/testing.md) | what to test, tests that never run, assertions, Mockito, Spring tests | a new test class, mocks, Spring tests |
| [`versions.md`](../../plugins/toolkit/skills/java/references/versions.md) | what limits the code, raising the Java version, Spring Boot 3 to 4 | a feature from Java 21 or later, or an upgrade |
| [`build.md`](../../plugins/toolkit/skills/java/references/build.md) | Maven and Gradle, annotation processors, BOMs | `pom.xml`, Gradle files, dependencies or annotation processors |

It also loads other skills: [`/toolkit:design`](design.md) before `design.md`,
[`/toolkit:side-effects`](side-effects.md) for payments, calls to other services and jobs,
[`/toolkit:security`](security.md) for endpoints, sign-in, tokens and personal data, and
[`/toolkit:migrations`](migrations.md) for a schema change.

## What it asks

- A yes before a better solution is built.
- A business limit, such as a maximum quantity, when the task needs one.
- An endpoint without an access scheme to follow is not a dialog: the summary names it as an open question that blocks
  the release.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes or reviews.

## Example

```text
Add a scheduled Spring job that charges the due invoices
```

Claude reads the build file, loads `/toolkit:side-effects`, and reads the files on Spring, HTTP and the database access
of the project before it writes.

## Limits

- The files cover Java up to 27, Spring Boot 4.2, Spring Framework 7.1, Hibernate 7.4 and Jackson 3.1.
- Libraries are covered only where the files name them.

## Related

- [`/toolkit:design`](design.md), [`/toolkit:side-effects`](side-effects.md), [`/toolkit:security`](security.md) and
  [`/toolkit:migrations`](migrations.md) hold what comes on top.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md), [`/toolkit:write-tests`](write-tests.md),
  [`toolkit:developer`](../agents/developer.md) and the reviewing agents load the skill for the language they work on.
- [Which rules apply](../how-it-works/rules.md).
