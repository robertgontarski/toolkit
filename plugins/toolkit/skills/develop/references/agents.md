# When agents write the code

The user chose an agent for each part or the loop, or the work does not fit in one conversation. Agents cost more,
because each reads the code again. What they give is a fresh context for every part and an author who is not the one who
checks it. In a loop with agents `loop.md` says who reads the diff, who runs the checks and who makes the copies.

## Splitting the work

- **With a plan file**: one `toolkit:developer` agent for each step, one after another, in the order of the plan. The
  next step may need the one before.
- **Independent parts** with an interface fixed up front, such as one per language: one agent each, at once. Agents that
  run at the same time never share a file and check only their own part. Run the checks of the whole project yourself
  after the last one.
- **Parts that need each other**, such as a column, the code and the endpoint: one after another.
- **A bug is one part**, and so is each transformation of a refactoring.
- **The same change in very many files**: do not read them all, that fills this conversation. Search for the forms the
  old code takes, and change and check one file of each here. Give each agent its own group of files, those examples,
  and the order to report every file that matched none.

## What an agent gets

It does not see this conversation. Give it:

- the goal and its part word for word, or the plan with its path and the number of the step, and the order to read its
  Notes, which hold the open warnings of the plan review and what earlier steps left for the later ones,
- the files it owns, and what is out of scope,
- the decisions already made and the exact interface it shares with other parts,
- the repository and the branch it has to find,
- the commands that verify its part,
- the kind of work and the full path of its file next to this one (`bug.md`, `refactor.md`, `risky.md`, `interface.md`),
  with the order to follow it and to return every question in it as a decision; for a bug also the cause and the failing
  test, for something users see the design as you read it, in words,
- the behaviours to test, and the files that already hold changes of the user,
- "plan first" when its part changes a public interface, adds a dependency or crosses the border of a module, unless the
  plan or an answer of the user already settles exactly that: then the answer word for word. It then returns its plan as
  a decision and writes nothing.

Start it without a model or an effort of your own: its definition sets both. Only when the user asks for another one,
pass that.

It loads the language rules itself, and writes the tests of its part before the code. No second agent writes them.

## Before an agent starts

Copy the files its part will change to a new temporary directory outside the repository, with their paths, and note which
files it will create. With a plan file both go to its Notes. A part that fails can then be taken out again without git,
which would also take the user's uncommitted work. When the same part starts again, after a decision or with a hint, keep
the first copy: a second one would hold half a part. A finished step that is done again gets new copies.

## What comes back

1. **`NEEDS DECISION`**: the agent cannot ask the user, so you do. Show its text and what it has written so far, and ask
   with its options, the recommended one first. Then start the same agent again with the same order plus the answer.
   This is no failure. Never answer for the user. A database query they approve you run yourself, and the agent gets the
   counts.
2. **Done**: read the diff of the part, run its checks yourself, and tell the user one line:
   `Step 2 of 5: done, 429 before routing, checks green`. Keep every warning of the agent for the summary. One that says
   the part is incomplete, or changes what a later part builds on, is a question to the user now.
3. **Blocked or failed**: show its words, and ask `Step failed`: try again with a hint (Recommended when something was
   missing), skip it if nothing later needs it, stop, talk it through.
   After "skip" or "stop" ask `Put back?` with the files in the question: put the copies back and delete the files the
   part created (Recommended after "skip", because half a change breaks later checks), leave them as they are, talk it
   through. Name a file that somebody else has changed since, because the copy would undo that too, and one without a
   copy, whose old content you do not guess. Never use `git restore` or `stash`.

An agent never reviews its own part. The review of section 4 covers the whole change.
