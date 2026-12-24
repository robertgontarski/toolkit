# Java and Spring versions

The newest versions covered here are Java 27, Spring Boot 4.2, Spring Framework 7.1, Hibernate 7.4 and Jackson 3.1.

## What limits the code

- The compiler `release` (`maven.compiler.release`, `java.version` with the Boot parent, `options.release` in Gradle), and
  the JDK in the runtime image. Neither the installed JDK nor the framework version tells you.
- `source` and `target` do not check the library: `list.getFirst()` compiles for 17 and fails there with
  `NoSuchMethodError`. Use `release`.

| Final in | Available |
| --- | --- |
| 17 and older | records, sealed types, `instanceof` patterns, `switch` expressions, text blocks, `Stream.toList()` |
| 18, 19 | UTF-8 as the default charset (18), `ExecutorService.close()` (19) |
| 21 | pattern `switch`, record patterns, virtual threads, `getFirst()`, `getLast()`, `reversed()`, `Math.clamp`, `HttpClient.close()` |
| 22 | `_` for unused variables, foreign function and memory API |
| 24 | stream gatherers; `synchronized` no longer pins virtual threads |
| 25 | `ScopedValue`, statements before `super(...)`, module imports, compact source files |
| 26 | HTTP/3 in `HttpClient` on request, a request timeout that covers the body |
| 27 | G1 as the default collector also in small containers |

- **Still a preview in 27**: `StructuredTaskScope`, `LazyConstant`, primitive patterns. **Do not exist**: string templates
  (`STR."..."`) and `with` for records.

## Raising the Java version

- From 23 `javac` ignores annotation processors that are only on the classpath, so Lombok and MapStruct generate nothing.
  See `build.md`.
- From 24 any `-Djava.security.manager` value except `disallow` stops the JVM, and so does `-XX:+ZGenerational` from 26. Such
  flags hide in Dockerfiles and `JAVA_TOOL_OPTIONS`. Start the new JVM once with the real flags.
- `Thread.stop` is gone from 26, `suspend` and `resume` from 23.
- The default charset affects files. `System.out` in a container without `LANG=C.UTF-8` still prints `?`.
- After a move to 27 measure the memory of containers with one CPU or under 1792 MB again: they used the serial collector.

## Spring Boot 3 to 4

These compile, or start, and then do something else:

| Before | In Boot 4 |
| --- | --- |
| `flyway-core` or `liquibase-core` alone | no migration runs. Use `spring-boot-starter-flyway`, `-liquibase` |
| a `com.fasterxml` `ObjectMapper` bean, `@JsonSerialize` from there | ignored, see `json.md` |
| `@Retryable` from Framework 7 without `@EnableResilientMethods` | no retry |
| `spring.http.client.*` | `spring.http.clients.*`, but `factory` is `spring.http.clients.imperative.factory` |
| `spring.data.mongodb.uri` and other connection keys | `spring.mongodb.*` |
| `spring.session.redis.*` | `spring.session.data.redis.*` |
| `spring-boot-starter-amqp` [4.2] | AMQP 1.0. RabbitMQ is `spring-boot-starter-rabbitmq` |
| `javax.annotation.PostConstruct`, `javax.inject.Inject` | not supported. Use `jakarta.*` |

These fail at once or are deprecated, and the new name is what you need:

- Starters: `aspectj` (was `aop`, which is gone), `webmvc` (was `web`), `security-oauth2-client` and
  `security-oauth2-resource-server` (the old names still work), `restclient`, and a `-test` starter for each.
- `@EntityScan` is in `org.springframework.boot.persistence.autoconfigure`. `hibernate-jpamodelgen` became
  `hibernate-processor`.
- `HttpHeaders` is no longer a `Map`. Undertow is not supported.
- `org.jspecify.annotations.Nullable` replaces Spring's own, which is deprecated.
- `RestTemplate` is deprecated in Framework 7.1. Use `RestClient` for new blocking code.

Go through 4.0 and 4.1 and clear the deprecations there: 4.2 removes what 4.0 deprecated. Run once with
`spring-boot-properties-migrator`, because an unknown property is silent.
