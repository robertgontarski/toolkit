---
name: explain
description: Overview of a module, feature, flow or whole repository for someone who is about to change it - what it owns, one real path through the code, who uses it, where its state lives, what tests cover it, what breaks easily. Use when the user asks for an overview, a walkthrough or an introduction to a part of the code. Not for a question about one function, line or error, which gets a direct answer, and not for reviewing or changing code.
argument-hint: <path, module or flow>
---

# Explain

The target: $ARGUMENTS

If it is empty, take it from the conversation, or explain the whole repository when nothing there names a part.

The reader will plan a change on this answer, so one invented caller costs more than a gap that is named. If the
question turns out to be about one function or line, answer it directly and leave the rest of this file aside.

## Find the target

Search for the name in paths, symbols, routes, commands and configuration. If nothing matches, say so, list the closest
names with their paths, and stop: an overview of a guessed target reads just as convincing as the right one. If several
parts match, take the one the conversation points to and name the others. If it points to none, ask `Target` with
AskUserQuestion, with the matches as options, in the language of the conversation.

Read the project instructions, the documentation and the decision records about the target, and use code navigation or
documentation tools if this session has them. When they disagree with the code, the code wins, and the disagreement
belongs in the answer.

## What to find out

- **Responsibility.** What this part decides or owns, and what a reader would expect here but lives elsewhere.
- **Entry points.** Routes, commands, message handlers, scheduled jobs, exported functions, hooks.
- **One real flow.** Pick the most important one and follow it through the code, from the input to what is stored and
  what goes back. Open every file on the way. Include where it leaves the process and what happens when a step fails.
- **Users.** Search the whole repository for callers, also through configuration, dependency injection, events and
  names built from strings. Name the few that matter and count the rest: "and 12 more".
- **State.** Tables, files, caches, globals, queues: who writes each one and who only reads it.
- **Where to plug in.** The interface, registry, event or configuration a new case goes through, with an existing case
  to copy.
- **Tests.** What they cover, the command that runs them, and which behaviour above has no test.
- **The hardest logic.** The rules a change is most likely to get wrong, such as when a counter grows or a retry stops.
  Give every condition, or say which ones you left out: a rule that is almost complete misleads more than a missing one.
- **Pitfalls.** What breaks without an error: an order that matters, a value repeated in two places, a condition that
  looks redundant.

For code that looks odd, look for the reason before you call it a mistake: decision records, comments, tests, then
`git log -S'<text>' -- <file>` and `git blame -L <from>,<to> <file>`, and the message of the commit they lead to. If
no reason is recorded, say so next to that code, and mark your own guess as a guess.

## Evidence

- Every statement about behaviour carries `path:line`, from a line you opened. Check the numbers before you answer.
- Mark what you concluded but did not read, for example "probably, from the name". Text without a mark means you
  read it.
- "Not found" is a result when the reader would expect the thing, such as tests or a caller. Say where you looked.
  Leave out any other question that does not apply to this target.

## The answer

In the conversation, up to about 600 words. When there is more, keep what a change would trip over, the hardest logic
and the five or so worst pitfalls, and offer the rest in one line.

Start with two or three sentences that say what the part does and the one thing to know before changing it. Then the
flow as numbered steps, and the rest under short headings in the order that helps this reader. Explain a project term
when it first appears. Do not list files the reader can see in the directory.

**Whole repository:** a map instead. What the product does, the parts with their directories and one line each, how
they connect, where a request or a run starts, how to run and test it. Follow one flow across the parts only. End with
the two or three parts worth a closer look and offer to explain one.

Change nothing in the repository. Save the overview to a file only when the user asks. If that file already exists, ask with AskUserQuestion, in the language of the conversation, before replacing it.
