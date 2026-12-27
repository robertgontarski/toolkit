# The format of a plan file

```markdown
# Plan: Limit requests per IP

## Goal
One client can no longer slow the API down for the others.

## Acceptance criteria
- A1: When one IP sends its 101st request within a minute, it gets 429 with a `Retry-After` header.
- A2: Another IP still gets its normal answer at that moment.

## In scope
- All routes of the public API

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
  - tests: unit: request 100 passes, 101 does not, the window moves on, another IP has its own count
  - Follow the shape of `src/users.js`.
- [ ] 2. Answer 429 before routing
  - files: `src/server.js`, `test/server-limit.test.js` (new)
  - check: `node --test test/server-limit.test.js`
  - covers: A1, A2
  - tests: request over HTTP: the 101st gets 429 with the header, another IP gets 200
- [ ] 3. Raise the limit for the monitoring
  - manual: needs access to the production proxy

## Checks
- `npm test`
```

Headings and keys stay in English. The text is in the language of the conversation, unless the project sets one for its
documents. `## Assumptions`, `## Decisions` and `## Risks` are optional.

- **Goal, criteria and scope** are those of the approved brief, word for word, and the goal says for whom. Criteria say
  what a tester can see: the situation, the action, the result, with no names of classes. They include the way it fails.
- **Out of scope** names the tempting work next to the change. Something the change cannot work without is not out of
  scope: it is a reason to stop and ask.
- **Assumptions** hold what you chose without asking, also where you extended an answer, so that the user can object.
  Who may do something, in which states, money and existing data are never an assumption.
- **Decisions** hold the user's answers and the technical choices, each with its reason and, where it is costly to take
  back, the strongest option that lost. Also a new dependency, an effect on a public interface, where the look of
  something users see comes from, and the exact interface that two steps share: signature, route, fields, column. For a
  migration its shape: change, releases, table, locks, way back. For CI, containers and infrastructure what may change
  there. Ask the user about these two while planning, because an unattended run writes them without a look. Leave the
  design inside a step to whoever does it.
- **A step built from a visual design** holds the sizes, colours, states and texts that were read from it, by the names of
  the project's tokens where they exist. Whoever does the step may have no tool to open the design, and guesses then.
- **Risks** hold what can go wrong outside the code: a busy table, the order of releases, another team that has to act.
- **A step leaves the project working** and contains its own tests. Split where that holds, not by layer or by file. One
  step is fine. Say what changes, never only "handle" or "support".
- **`tests:`** names the behaviours that get a test and the level, not methods. Input from outside, sign-in and roles
  include the refused case. What depends on a query or a constraint is tested against a real database.
- **`check:` fails before the step and passes after it.** Only the exit code counts, and an existing test file or the
  whole suite is green already. Name a new test file, or a single new test if the runner fails when nothing matches. If
  the tests belong in an existing file, name it and list the new cases under `tests:`. End a command with `grep`,
  `find`, `diff` or `test` in it with `|| false`, because Claude Code does not show when those fail.
- **Commands run from the root of the repository.** For a package below it use an option such as
  `npm --prefix api test`, or brackets, `(cd api && npm test)`: without them the `cd` also holds for the next command.
- **No command reaches a shared or live environment**, because an unattended run repeats it. Such a step is `manual:`.
  Under `## Checks` one that writes files, such as a formatter, comes first.
- **`manual:`** marks what a person has to do: production, a deployment, a purchase, access, and running a migration on
  a shared database. An unattended run stops there, so put these steps as late as the order allows.
- **`## Notes`**, the last section, is written after the review: its result, the open warnings and the accepted
  blockers. Later it collects what comes up during the work. A change in it leaves the review valid.
- Leave out `Branch:` and `Base:`. They are written when the work starts.
