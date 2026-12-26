# A bug

A fix without its cause comes back. The order is: see it fail, know why, repair only that. Several bugs go one after
another. A complaint about speed has no failing test: ask for the number to reach and how it is measured, and measure
before and after.

1. **Write down the bug**: what happens, what should happen, the input that shows it, where you suspect it. If the input
   or the expected behaviour is missing, ask for it. Look at the last commits of the suspected files too.
   If wrong data could be the reason and this session has a tool for the database, look there: the real schema, the
   version, and how many rows are affected. Show the user each query before you run it. Only read, never in production,
   and ask when you cannot tell which database it is. Report counts instead of rows, which can hold personal data.
2. **A test that fails, before any production code changes.** Load `toolkit:write-tests`, section 4. One test for
   exactly this bug. It has to fail with the symptom from the report, not with a wrong fixture or import. Tell the user
   in one line which test fails and with which message. Before it ask `Mode` and, where it applies, `Branch` in one
   call, and say there that only this test is written until `Start?`.
   - It passes at once: change no production code. The report is incomplete, the bug is already fixed, or the test
     asserts something else. Say what you tried and ask for what is missing.
   - It cannot be tested: say why, and ask whether to go on without.
3. **State the cause before you repair it**, in at most one paragraph: the file and line where the value first goes
   wrong, which assumption was false, and which related places could share it. If you cannot explain why this line
   produces exactly this failure, you do not have the cause yet: keep looking, or show what you know and ask. Add it to
   the block of section 2 as a line `Cause:`, and ask `Start?` below. After "stop here" name the test that stays.
4. **The smallest fix at the cause.** Catching the error, a default value or a check in the caller only hides it. If the
   cause is too expensive to remove, ask, and say what a workaround leaves behind. Before a third production file, stop
   and ask, unless the block names it: the cause is probably somewhere else. Take out every change that has nothing to
   do with the cause, or ask for it.
5. **See the test turn green, then the tests around it.** If a test that was green before turns red because the fix is
   too broad, narrow the fix. If that test expected the bug, show both and ask which behaviour is right. Never adapt it
   silently.
6. **Look for the same mistake** in the related places. List each with file and line as clean or affected. Do not repair
   them here, because each needs its own test. Offer it in the summary.

**If somebody could abuse the bug**, such as a way around the sign-in or an injection, tell the user at once and ask
`Disclosure`: fix and release it before anything describes it in public (Recommended), work in the open, talk it
through. Until then no branch name, commit or pull request describes the hole.

The summary also names the cause with file and line, the test that was red and is green now, and every related place as
clean or affected. The reviewer gets the report, the expected behaviour and the cause word for word, and the output of
the test before the fix.
