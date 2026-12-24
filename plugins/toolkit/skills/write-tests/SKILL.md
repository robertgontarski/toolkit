---
name: write-tests
description: Write or extend automated tests for existing code, for the current change, or for a reported bug, in the project's own style and in any language. Use when the user asks for tests, for missing test cases, or for a test that reproduces a bug. It changes no production code and reports the bugs it finds. Not for test plans, manual test cases, end-to-end browser suites, or fixing the code under test.
argument-hint: "[path, behaviour or bug]"
---

# Write tests

What to test: $ARGUMENTS

If that is empty, take it from the conversation. If nothing there says, test the current change: uncommitted files, or
the commits that are not on the main branch. Without any change, ask what to test and stop. If the argument is a test
file, the subject is the code it tests, and new cases go into that file.

**Leave production code as it is, also when it is wrong.** The user asked for tests and decides about the rest. When
the tests are one step of a larger task, such as `toolkit:develop`, this holds only while you write them: then go back
and fix what they found in the code that task changed.

## 1. Find how the project tests

1. Run `git status --short -uall`. If it lists files, run `shasum` on them as well: the status does not show a second
   change to a file that the user had already changed. The output in the conversation is enough to compare with at the
   end, so do not write it to a file.
2. Check where the tests connect. They write only to a database made for tests, never to the one the user develops with.
3. Run the existing tests of this code, so that you know which failures are not yours.
4. Add your cases to the test file that covers this code. Start a new file only when there is none, and copy its place,
   name, helpers and fixtures from the nearest test.
5. If the available skills include one for this language, load it and read its reference about tests. The traps of the
   test libraries are there.
6. If the project has no tests, use the runner built into the language. If there is none, recommend one and ask before
   you add it.

## 2. Choose the behaviours

- **Take the expected value from what the code should do, not from what it returns**, or the test confirms the bug. The
  sources are the request, documentation, the schema, the comment on the function or interface, and the callers. When
  the code disagrees with them, write the test for the sources. When they disagree with each other, or say nothing,
  ask in the summary instead of leaving a failing test for a guess.
- Test the exact limit and the value next to it, in the smallest unit the input can carry: one second past the hour, not
  one minute. The same goes for the first and last day, a missing value and a rounding half.
- **Give a query or a sum something to get wrong**: a second parent with its own rows, two rows on each joined side, a
  row for every reason to be left out. With one record, code without its condition still passes.
- One test per behaviour. Leave out a case that can only fail together with another one: it costs reading and adds no
  information.
- Skip code without a decision, such as getters, constructors, plain data and delegation, and name in one line what you
  skipped.

## 3. Choose the cheapest level that can show the fault

A rule or a calculation gets a unit test with real objects. What depends on SQL, a constraint or a transaction needs a
real database of the kind used in production, and routing, validation, access and serialisation need a request through
the framework. A call to another service uses the real client against a local server or a recorded answer.

A mock of the database or the HTTP client repeats your belief about it, so it stays green when the query is wrong, even
if the other tests of the project use one.

If the real thing is not running, start it the way the project does. If you cannot, write the test for it anyway and put
first in the summary that it has not run.

## 4. For a bug, see it fail first

The test has to fail with the symptom from the report: the same wrong value, or the same exception in the same place. A
wrong fixture, a missing import or a refusal by another rule is a different failure and proves nothing, so read the
message, not only the colour.

If it passes, go up a level, to the entry point the user of the report used, and try the other inputs the report
allows. If it still passes, say that the bug is not reproduced and what information is missing. Do not leave that test
as proof.

## 5. Prove that the tests can fail

People rely on a green test, so one that cannot fail is worse than none. For each behaviour that matters, break the code
once and see its test fail: move the limit by one, remove a condition, swap a result. A test that is already red because
of a bug needs the opposite: correct the code and see it turn green.

Do both **in a copy outside the project**. In the working tree an interrupted run leaves the fault behind, and restoring
with git deletes the user's uncommitted work. Read `${CLAUDE_SKILL_DIR}/references/copy.md` before the first break: a copy
can still run the original code, or write to the original database. Use short commands with the paths written out. One
long command with shell functions and variables is hard to review, so it is often refused and the proof is lost.

If a test stays green, first make sure that the file you broke is the one that runs, then correct the test. If the
project cannot run from a copy, or copying costs far more than the tests, say which tests were not seen to fail.

## 6. When something does not fit

- **A test shows a bug.** Leave it failing. Do not change the expected value, skip it or mark it as a known failure
  unless the user asks.
- **The code cannot be tested without a change**, for example because it reads the clock. Test what you can reach, and
  describe the smallest change that would open the rest.
- **An existing test, threshold or setting is in the way.** Say so and leave it, unless changing it was the request.

## 7. Finish

Run the new tests together with the ones next to them, with the project's own command, and check in the output that the
new ones ran. Compare the status and the checksums with those from the start: only test files differ.

In the summary, the most important first:

- bugs found: file and line, input, expected and actual result,
- the commands and their results, and what did not run,
- what is covered, which breaks the tests caught, and which behaviours you did not try to break,
- what you skipped, assumptions, open questions, and changes the code would need to be testable.
