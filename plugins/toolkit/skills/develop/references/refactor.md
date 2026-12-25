# A refactoring

The structure changes, the behaviour does not: results, exceptions, side effects, messages others read and public
signatures stay the same. A new feature, a fix, a faster algorithm or a changed interface is other work. Name it and
leave it out.

1. **Read the files completely**, and their last commits for the reason behind odd code. Tell the user the public
   interface, who calls it (how many places, how many modules), and which behaviour has no test. If the name fits
   several symbols, ask which one. If a file holds uncommitted changes, ask before the first edit: the user commits them
   first (Recommended), go on with both, talk it through.
2. **No tests, no refactoring.** Find the tests that would fail if the behaviour changed. If they are missing, ask
   `Safety net` with the behaviours to record in the question: record in tests first what the code does today
   (Recommended), also where it looks wrong; go on without, with the risk named; talk it through. Ask `Mode` and, where
   it applies, `Branch` in the same call. Load `toolkit:write-tests` and leave out its `Tests OK?`. The tests are
   written and green before the first change. One that checks internals would break although nothing is wrong: rewrite
   it now.
3. **List the transformations one by one**: what, where, and one sentence on why the behaviour stays the same. This list
   is part of the block of section 2 of the skill. Name in the question how many callers and modules are affected.
4. **One transformation, then the tests of this code, then the next one.** Never several at once. Before each one copy
   the files it touches to a temporary directory outside the repository. Tell the user one line for each.
5. **Red means undo this step and take a smaller one**, not repair: put the copies back and delete what the step
   created. After the second red in a row undo that step and ask `Check red`: keep the green ones and stop
   (Recommended), try again with a hint, undo all but the tests, talk it through. A red check or a blocker of the
   reviewer at the end is treated the same: if only another behaviour would help, ask.
6. **Compare the public signatures** at the end with those before the work. A difference nobody planned is an error.

A mistake you find on the way stays as it is, because repairing it changes the behaviour. Put it into the summary, which
also names the tests that protected the work, how often they turned red, whether the public signatures are the same,
and, if the code grew, what became simpler. The reviewer gets the list of transformations word for word and the results
of the tests after every step.
