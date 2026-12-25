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

**Every question is an AskUserQuestion call**, never plain text: two to four options with what happens then, the
recommended one first, the last one to talk it through. A dialog that closed by itself is not a yes. Where the tool does
not exist, as in `claude -p`, end your turn with the question.

## 1. Find how the project tests

1. Run `git status --short -uall`. If it lists files, run `shasum` on them as well: the status does not show a second
   change to a file that the user had already changed. The output in the conversation is enough to compare with at the
   end, so do not write it to a file.
2. Check where the tests connect. They write only to a database made for tests, never to the one the user develops with.
3. Read what the project instructions say about tests, it wins over this file. Run the existing tests of this code, so
   that you know which failures are not yours.
4. Add your cases to the test file that covers this code. Start a new file only when there is none, and copy its place,
   name, helpers and fixtures from the nearest test.
5. If the available skills include one for this language, load it and read its reference about tests. The traps of the
   test libraries are there.
6. If the project has no tests, use the runner built into the language. If there is none, recommend one and ask
   `Test runner` before you add it.

## 2. Choose the behaviours

- **Take the expected value from what the code should do, not from what it returns**, or the test confirms the bug. The
  sources are the request, documentation, the schema, the comment on the function or interface, and the callers. When
  the code disagrees with them, write the test for the sources. When they disagree with each other, or say nothing, ask
  which behaviour is right, instead of writing a test for a guess.
- **Before a refactoring the running code is the source.** Record what it does today, also where that looks wrong, so
  that the tests are green before the first change. Say in the test that it is a record, and report what looks wrong.
- Cover the normal path and each way it refuses or fails, then an empty list, a duplicate and a second run. A new or
  changed endpoint gets one request that succeeds and one that is refused.
- Test the exact limit and the value next to it, in the smallest unit the input can carry: one second past the hour, not
  one minute. The same goes for the first and last day, a missing value and a rounding half.
- **Give a query or a sum something to get wrong**: a second parent with its own rows, two rows on each joined side, a
  row for every reason to be left out. With one record, code without its condition still passes.
- One test per behaviour. Leave out a case that can only fail together with another one: it costs reading and adds no
  information.
- Skip code without a decision, such as getters, constructors, plain data and delegation, and name in one line what you
  skipped.

**Show the list before you write.** Ask `Tests OK?` with one line per behaviour in the question: situation, action,
expected result, level, and where the expected value comes from, then what gets no test and why: write them
(Recommended), add or drop some, talk it through. Leave the question out inside a larger task whose plan or block
already names the behaviours, and for one or two cases.

## 3. Choose the cheapest level that can show the fault

A rule or a calculation gets a unit test with real objects. What depends on SQL, a constraint or a transaction needs a
real database of the kind used in production, and routing, validation, access and serialisation need a request through
the framework. A call to another service uses the real client against a local server or a recorded answer.

A mock of the database or the HTTP client repeats your belief about it, so it stays green when the query is wrong, even
if the other tests of the project use one.

No sleep, no real outside service, nothing one test leaves for the next. An unstable test is repaired or reported, never
hidden behind a retry.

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

**When the tests are the whole task, have them judged**, because their author does not notice a test that cannot fail.
Start `toolkit:reviewer` with `run_in_background: false`. Give it, word for word, the request, the agreed list of
behaviours and the answers, then that this is work on tests only, the repository, the branch, the commit, the files that
were already changed before, the commands with their results, and which breaks the tests caught. After `revise` correct
them and start it once more with what you did about each finding. Ask `Blockers` with those that are left, word for
word: the user takes over and you stop (Recommended), one more repair and round, accept them, talk it through. Inside a
larger task the review of that task covers the tests.

In the summary, the most important first:

- bugs found: file and line, input, expected and actual result,
- the commands and their results, and what did not run,
- what is covered, which breaks the tests caught, and which behaviours you did not try to break,
- the verdict of the review, with every warning,
- what you skipped, assumptions, and changes the code would need to be testable.

Inside a larger task go back to it. Otherwise ask `Next?`: `/toolkit:submit` for the tests (Recommended when they pass),
repair the bugs they found with `/toolkit:develop`, nothing, talk it through.
