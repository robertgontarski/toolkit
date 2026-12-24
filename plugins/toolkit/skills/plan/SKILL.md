---
name: plan
description: Write an implementation plan to a file in the repository, for work that a later session, another worktree or an unattended run (/toolkit:develop with --loop or --flow) carries out without this conversation. Use when the user calls it or asks to plan a change - "plan this", "write a plan for", "how would you split this up" - in any language. It asks only what changes the result, checks the plan against the code and changes no code. Not for a quick outline before Claude starts right here, that is the built-in plan mode, and not for estimates or test plans.
argument-hint: <what to build, change or fix>
---

# Plan

The task: $ARGUMENTS

If that is empty, take it from the conversation, or ask what to plan and stop.

**Write the plan file and nothing else**: no code, branch, installed package or commit. Whoever carries it out sees
the file and the repository, not this conversation, so everything they need goes into the file.

A plan pays off when the work is handed over, runs unattended, takes several sessions or waits for a person. A small
change done right here does not need one: unless the user called this skill or asked for a plan, propose
`/toolkit:develop <task>` and stop.

## 1. Understand

Run one plain command at a time, because a loop or a chain of commands asks for permission.

1. Read the task and the project instructions. If it names a ticket and this session has no tool for that tracker, ask
   the user to paste it.
2. Read the closest similar code from end to end, its tests, and the places that will change.
3. **Find the place the change attaches to**: the route, page, event or command that will reach the new code. If it is
   not in this repository, stop and ask which repository owns it, or the result is code that nothing calls.
4. Take the shape of another service's API from its schema, the code that calls it or a recorded response, and name
   the source in the plan. Without one, ask, or make getting it the first step.
5. Load `toolkit:migrations` for a schema change, `toolkit:security` when the change decides who may do what, and
   `toolkit:side-effects` for payments, messages and jobs.
6. Run the project's checks once, but none that writes to a shared database or service. One that fails already cannot
   stand under `## Checks`, or the work never ends: narrow it to what passes, and name the failure in the plan.

## 2. Settle what is open

Ask only when the answer changes the result and neither the code nor what the project does in a similar place settles
it, such as who may do it, in which states, and what happens to existing data.

When the request leaves such behaviour open, send one message before you write any steps: the goal, the acceptance
criteria and the scope as you understand them, then the questions, each with the answer you recommend. End your turn
there. When the request is clear, write the whole plan without stopping.

## 3. Write the file

Save it as `docs/plans/<slug>.md`, or where the project already keeps plans, but not below `.claude/`, where every
write asks for permission. If another plan has that name, choose a different one.

```markdown
# Plan: Limit requests per IP

## Goal
One client can no longer slow the API down for the others.

## Acceptance criteria
- A1: When one IP sends its 101st request within a minute, it gets 429 with a `Retry-After` header.
- A2: Another IP still gets its normal answer at that moment.

## Out of scope
- A limit shared by several instances

## Assumptions
- `/health` is not limited.

## Decisions
- The counter lives in process memory, because the app runs as one instance.
- Interface: `allow(ip, now) -> { ok, retryAfterSeconds }`

## Steps
- [ ] 1. Count requests per IP in a sliding window
  - files: `src/limit.js` (new), `test/limit.test.js` (new)
  - check: `node --test test/limit.test.js`
  - covers: A1, A2
  - Follow the shape of `src/users.js`.
- [ ] 2. Answer 429 before routing
  - files: `src/server.js`, `test/server-limit.test.js` (new)
  - check: `node --test test/server-limit.test.js`
  - covers: A1, A2
- [ ] 3. Raise the limit for the monitoring
  - manual: needs access to the production proxy

## Checks
- `npm test`
```

Headings and keys stay in English. The text is in the language of the conversation, unless the project sets one for
its documents. `## Assumptions`, `## Decisions` and `## Risks` are optional.

- **Criteria** say what a tester can see: the situation, the action, the result, with no names of classes. Include the
  way it fails.
- **Out of scope** names the tempting work next to the change.
- **Assumptions** hold the behaviour you chose without asking, also where you extended an answer, so that the user can
  object.
- **Decisions** hold the user's answers and the technical choices, each with its reason, and the exact interface that
  two steps share: signature, route, fields, column. Leave the design inside a step to whoever does it.
- **A step leaves the project working** and contains its own tests. Split where that holds, not by layer or by file.
  One step is fine.
- **`check:` fails before the step and passes after it.** Only the exit code counts, and an existing test file or the
  whole suite is green already. Name a new test file, or a single new test if the runner fails when nothing matches.
  If the tests belong in an existing file, name it and list the new cases as a detail. End a command with `grep`,
  `find`, `diff` or `test` in it with `|| false`, because Claude Code does not show when those fail.
- **Commands run from the root of the repository.** For a package below it use an option such as
  `npm --prefix api test`, or brackets, `(cd api && npm test)`: without them the `cd` also holds for the next command.
- **`manual:`** marks what a person has to do: production, a deployment, a purchase, access. An unattended run stops
  there, so put these steps as late as the order allows.
- Leave out `Branch:` and `Base:`. They are written when the work starts.

## 4. Check it

Run this command as it stands, without `cd`, a pipe or a second command, and correct the plan until it prints `OK`:

`python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" check "<plan>"`

If it is refused or cannot run, compare the plan with the example above and tell the user that it was not checked.

Have the `toolkit:reviewer` agent judge the plan if it contains a migration, changes an interface that others already
use or does something that cannot be undone, if it is meant for `--loop` or `--flow`, even if only you recommend that,
or if the user asks. Tell the agent that this is a plan before the work starts, without a diff or results yet. Give it
the request and the user's answers word for word, the plan, the repository, the branch, `HEAD` as the base commit, and
the files that `git status` lists.

Wait for its answer before you hand over. If there are blockers, correct them, run the command above again, and ask
once more with the first findings and what you did about each. Show the user what is still open after that in the
reviewer's own words.

## 5. Hand over

In a few lines: the path, the goal, the step titles, the assumptions worth objecting to, what is manual, and what was
not checked. Then the next command: `/toolkit:develop <plan>`, with `--loop` when several steps can run without the
user, or with `--flow` when the work is too large for one conversation. Another worktree sees only committed files, so
mention that if it matters.

## In plan mode

When Claude Code asks for the plan in a file of its own, in plan mode or for its sidebar, write the same format there
and present it the way it asks. After the approval Claude Code expects you to start. Save the plan under `docs/plans/`
first, then ask whether to go on here with `/toolkit:develop <plan>` or to hand it over.
