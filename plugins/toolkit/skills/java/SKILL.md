---
name: java
description: Java coding rules. Use when writing, changing, fixing or reviewing Java code, including Spring Boot, Spring Security, JPA, Hibernate, JDBC, Jackson, HttpClient, JUnit, Mockito, Maven and Gradle. Covers the mistakes that are easy to miss - the Java release a project allows, Boot 4 and Jackson 3 changes, transactions and proxies, locking, threads and shutdown, money and dates, tests. Not for Kotlin or Android.
---

# Java

These rules cover what usually goes wrong in otherwise good Java code. They leave out what you do well
anyway.

Project instructions and the user's own skills win over this file. If one of those skills says `Replaces toolkit:java.`,
leave this file aside. Surrounding code decides naming, structure and formatting. It does not excuse a new bug: the
rules about failures, access, locking and money apply to every line you write.

When reviewing, use the same rules as a checklist, report what the change breaks, and edit nothing unless
asked.

## Before writing

1. Read `pom.xml` or `build.gradle(.kts)`. The compiler `release`, `java.version` or toolchain is the limit for
   syntax and the standard library, not the JDK installed on this machine. Boot 4 still defaults to Java 17.
2. Check the **major** version of Spring Boot, Jackson and Hibernate there. Boot 4 with Jackson 3 differs from Boot 3
   in ways that compile and then silently do nothing.
3. Read a neighbouring class and its test.
4. Read the references whose row matches the task, and no others. A small change often needs none. Rows add
   up: a Spring job that charges cards needs `toolkit:side-effects`, `spring.md`, `http.md` and the file for its
   database access. Load a row that names a skill with the Skill tool.

| The task involves | Read |
| --- | --- |
| adding types or packages, moving logic between them, choosing a structure or pattern, records, sealed types, collections in an API, Lombok | the `toolkit:design` skill, then `${CLAUDE_SKILL_DIR}/references/design.md` |
| payments, e-mails, calls to other services, scheduled jobs, loops where one item can fail | the `toolkit:side-effects` skill |
| endpoints, login, sessions, roles, tokens, personal data, webhooks, file downloads, shell commands | the `toolkit:security` skill |
| a migration, any other schema change, a backfill of existing rows | the `toolkit:migrations` skill, then `${CLAUDE_SKILL_DIR}/references/jdbc.md` |
| arithmetic on money or dates, parsing text, CSV, XML, files, archives, URLs or paths from users, passwords | `${CLAUDE_SKILL_DIR}/references/input.md` |
| JSON with Jackson, a request or response type, PATCH | `${CLAUDE_SKILL_DIR}/references/json.md` |
| threads, executors, `CompletableFuture`, virtual threads, locks, shutdown, running a command | `${CLAUDE_SKILL_DIR}/references/concurrency.md` |
| calling an HTTP service (`HttpClient`, `RestClient`, `RestTemplate`, `WebClient`), the JDK's `HttpServer` | `${CLAUDE_SKILL_DIR}/references/http.md` |
| Spring beans, `@Transactional`, events, `@Async`, `@Scheduled`, retries, caching, configuration | `${CLAUDE_SKILL_DIR}/references/spring.md` |
| Spring controllers, validation, error handling, Spring Security, uploads, streaming, webhooks | `${CLAUDE_SKILL_DIR}/references/spring-web.md` |
| SQL through JDBC, `JdbcTemplate` or `JdbcClient`, any transaction or lock, HikariCP, Flyway, Liquibase | `${CLAUDE_SKILL_DIR}/references/jdbc.md` |
| JPA, Hibernate, Spring Data repositories | `${CLAUDE_SKILL_DIR}/references/jpa.md`, and `jdbc.md` for retries and batches |
| a new test class, mocks, Spring tests, tests that do not run | `${CLAUDE_SKILL_DIR}/references/testing.md` |
| a feature from Java 21 or later, a Java, Spring Boot or Jackson upgrade | `${CLAUDE_SKILL_DIR}/references/versions.md` |
| changing `pom.xml` or Gradle files, dependencies, annotation processors | `${CLAUDE_SKILL_DIR}/references/build.md` |

## While writing

- **Propose the better solution**, with what it gives and costs: before the first edit, or in the summary when you see
  it later. Build it only after a yes, also when it stays within the code you change anyway.
- **Comment only a reason the code cannot show.** No comment that retells the code. Correct or delete one that your
  change makes untrue.
- **Follow a rule only where its case can happen.** Add a state, a setting or a class only for a failure that this code can
  meet and must handle differently. The shorter solution that keeps the guarantees is the better one.
- **Check states with an allow-list.** Name the states that permit the action, so a state added later is refused.
  Use a `switch` **expression** without `default` over your own enum or sealed type, and the compiler reports a
  missing case. An old-style `switch` statement over an enum ignores a new constant silently.
- **Keep three failures apart**: bad input from the caller, unexpected data already stored, and a
  system that did not answer. The caller must be able to tell which one happened. A failed query is
  never "not found".
- **Keep the cause** when you replace an exception. Log an exception or rethrow it, not both. Clients get only
  messages you wrote, never the text of a parser, driver or HTTP exception.
- **An annotation works only through its proxy.** `@Transactional`, `@Async`, `@Cacheable`, `@Retryable` and
  `@PreAuthorize` do nothing on a call through `this`, or on a private or final method. At most a public final
  method gets a warning in the startup log.
- **Handle `InterruptedException`**: rethrow it, or restore the flag **and leave the loop**. A `catch (Exception e)` in a
  worker loop swallows it.
- **Every executor and client has an owner** that closes it. An exception inside `submit()` or a dropped
  `CompletableFuture` is reported nowhere.
- **Every remote call has a connect timeout and a read timeout.** Most Java clients have none by default.
- **Every new endpoint needs an access decision.** If it returns personal data or acts for a user id
  taken from the request, add the check. If the project has no scheme to follow, say so in the summary
  as an open question that blocks release.
- **Do not invent business limits.** A maximum quantity or price is a question for the user. A technical bound is not:
  the size of the column, or a cap on items in one request when each costs a query or a lock.
- **One source of time.** If the project has a `Clock`, use it for every "now", validation included.
- **A new table or column comes with a migration**, the way the project does them.

## Before finishing

1. Run the project's own build through its wrapper (`./mvnw verify`, `./gradlew check`), with the JDK the project
   uses. `mvn test` does not run `*IT` classes.
2. Check in the output that your tests ran. A wrong class name, a static nested class under Surefire or a
   cached Gradle result skips them, and the build stays green. Execute one failure of the new code path. Never run it
   against live services or a shared database.
3. Correctness that lives in SQL, in a lock or in a constraint needs a test on the real database. H2 proves nothing
   about locking or dialect. If you could not run it, say so plainly.
4. Fix findings in the code. `@SuppressWarnings` is the last resort: the narrowest scope, a reason, and named in the
   summary.
5. In the summary, name what you did not run and the assumptions you made, such as the unit of an amount.
