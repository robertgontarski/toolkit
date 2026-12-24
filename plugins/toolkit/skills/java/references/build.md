# Maven and Gradle

## Both

- Use the wrapper of the project.
- Declare annotation processors explicitly: `annotationProcessorPaths` in Maven, `annotationProcessor` in Gradle. From JDK
  23 a processor on the classpath alone does not run.
- Load Mockito as a `-javaagent` in tests on JDK 21 and later. In Maven use the `properties` goal of the dependency
  plugin, `<argLine>@{argLine} -javaagent:${org.mockito:mockito-core:jar}</argLine>` in surefire, **and** an empty
  `<argLine/>` property. Without the empty property the test JVM does not start; without `@{argLine}` JaCoCo measures
  nothing.
- JaCoCo and Error Prone must know the JDK: JaCoCo 0.8.14 for Java 25, 0.8.16 for 27. Error Prone after 2.42 runs only
  on 21 or later.

## Maven

- Set `maven.compiler.release`, not `source` and `target`. With the Boot parent set `java.version`.
- If the project **imports** the Boot BOM instead of using the parent, set `maven.compiler.parameters` to true. Without it
  `@PathVariable String id` starts and then fails on the first request. Encoding, `release` and the plugin executions are
  missing too.
- With an imported BOM, properties such as `h2.version` have no effect. Declare the version in your own
  `dependencyManagement`, which wins at any position. Between two imported BOMs the first one wins.
- Maven takes the version nearest to the root, not the highest. Look with `mvn dependency:tree`.
- One module: `mvn -pl service -am test`. Without `-am` it uses old copies of the siblings from `~/.m2`. With
  `-Dtest=...` add `-Dsurefire.failIfNoSpecifiedTests=false`.
- The Boot parent does not bind failsafe. Add the plugin, or `*IT` classes never run.
- A profile with `activeByDefault` switches off as soon as another profile of the same POM is active.

## Gradle

Taken from its documentation.

- Java 25 needs Gradle 9.1, 26 needs 9.4, 27 needs 9.8. Gradle 9 itself runs on 17 or later.
- Set `options.release`, or a toolchain. A missing JDK is downloaded only with a resolver plugin in
  `settings.gradle`.
- Gradle 9: with `useJUnitPlatform()` and hand-written dependencies add
  `testRuntimeOnly("org.junit.platform:junit-platform-launcher")`. A custom `Test` task needs its own
  `testClassesDirs` and `classpath`, or it runs nothing, and `check.dependsOn(...)`.
- `UP-TO-DATE` and `FROM-CACHE` mean that the tests did not run now. Declare files and environment variables they read as
  inputs. For tests against a database use `outputs.upToDateWhen { false }`, or `--rerun`.
- `api` only for types that appear in public signatures, `implementation` for the rest.
