# /toolkit:typescript

`/toolkit:typescript` holds rules for TypeScript and JavaScript in Node and the browser, on mistakes easy to miss.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:typescript` |
| Loads by itself | Yes, when you write, change, fix or review `.ts`, `.tsx`, `.js` or `.jsx` code |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/typescript/SKILL.md) and its `references/` |

## When to use it

Use it for TypeScript and JavaScript code, also with React, Next.js, Express, Fastify, NestJS, Prisma, Drizzle, Vitest,
Jest and Playwright.

It leaves out what Claude does well anyway. A review uses the same rules as a checklist and edits nothing unless you ask.

## The rules

Your project instructions and your own skills win over this skill. With `Replaces toolkit:typescript.` in a skill of
yours, this one is not used. Without that sentence both are used, and yours wins where they differ, see
[add to or replace a language skill](https://robertgontarski.github.io/toolkit/guides/own-skills/#add-to-or-replace-a-language-skill).

The surrounding code decides naming, structure and formatting. It does not excuse a new bug.

### Before writing

- Claude reads `package.json`, the lockfile and `tsconfig.json` and uses that package manager, because `engines` and the
  browser targets limit the API, not the Node on your machine.
- It checks the installed major of every library it touches, because many changed their API or defaults in 2025 and 2026.
- It reads a neighbouring file and its test, because the surrounding code decides naming and structure.

### While writing

- A better solution is proposed with what it gives and costs and built only after your yes, because how far a task
  reaches is your decision.
- A comment gives only a reason that the code cannot show and is corrected when the change makes it untrue, because a
  comment that retells the code says nothing and goes stale.
- Data is validated where it enters and no `any` is written, because a type, `as` or `!` checks nothing.
- States are checked with an allow-list and a `switch` ends with a `never` check, or a new member returns `undefined`
  silently.
- Bad input, unexpected stored data and a system that did not answer stay three different failures, because the caller
  has to know which one happened.
- A rethrown error keeps its `cause`, because `fetch` says only `fetch failed` and hides the reason there.
- Clients get only messages that Claude wrote, so that nothing of the inside leaks.
- Every promise is awaited, returned or caught, because an unhandled rejection ends the Node process.
- Required ids are checked before a query, because `undefined` in a filter can mean "everything", also in a delete.
- Every new endpoint and every Next.js Server Action gets an access decision, because anyone can call it.
- The client gets chosen fields and never a whole record, props included, because whatever is sent can be read.
- No business limit is invented, such as a maximum price, because that is a decision about your business.
- One clock gives every "now", so that validation and the rest of the code agree on the time.
- Code stays small, with functions before classes and no dependency for a few lines, because each layer is more to keep
  up.
- A new table or column comes with a migration, so that every environment gets it.

### Before finishing

- The project's scripts for type check, lint, tests and build are run, because a green build or test run says nothing
  about types.
- Claude checks that the new tests ran and executes one failure, never against live services or a shared database,
  because a filter that matches nothing can exit with 0.
- Correctness that lives in SQL or a lock is tested on the real database, because PGlite or SQLite in place of it proves
  nothing about locks.
- A finding is fixed in the code, and `@ts-expect-error` with a reason is the last resort, because unlike `@ts-ignore` it
  reports when it is no longer needed.
- Every imported package is declared and the lockfile updated and read, and a newer runtime API raises `engines`, or it
  fails where the project still supports it.
- The summary names what was not run and what was assumed, such as the unit of an amount, so that you can check it.

## Details it reads when needed

Claude reads only the files whose subject the task touches, and a small change often needs none.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`types.md`](../../plugins/toolkit/skills/typescript/references/types.md) | where types lie, design, `tsconfig.json`, TypeScript 6 and 7 | new modules or types, moved logic, generics, hard type errors, JSDoc types |
| [`input.md`](../../plugins/toolkit/skills/typescript/references/input.md) | numbers, Zod 4, money, dates, CSV, files, URLs, secrets | parsing or validating input, money, dates, files or values of users |
| [`async.md`](../../plugins/toolkit/skills/typescript/references/async.md) | promises, timeouts, repeated work, streams, processes, shutdown | several promises, timeouts, streams, timers, cron, shutdown or workers |
| [`http.md`](../../plugins/toolkit/skills/typescript/references/http.md) | the Node server, `fetch`, tokens, cookies, cross-origin, logging | an HTTP server or call in Node, tokens, cookies or CORS |
| [`frameworks.md`](../../plugins/toolkit/skills/typescript/references/frameworks.md) | the traps of each framework and of trusted proxies | Express, Fastify or NestJS |
| [`database.md`](../../plugins/toolkit/skills/typescript/references/database.md) | transactions, locks, `pg`, postgres.js, `mysql2`, SQLite, migrations | SQL, any transaction or lock, a schema change |
| [`orm.md`](../../plugins/toolkit/skills/typescript/references/orm.md) | what each library does without an error | Prisma, Drizzle, TypeORM, Kysely or Knex |
| [`react.md`](../../plugins/toolkit/skills/typescript/references/react.md) | forms and actions, effects, server rendering, TanStack Query, Zustand, Vue, Svelte | React components, TanStack Query, Zustand, or effects in Vue and Svelte |
| [`nextjs.md`](../../plugins/toolkit/skills/typescript/references/nextjs.md) | security, fresh pages, errors and redirects | Next.js |
| [`browser.md`](../../plugins/toolkit/skills/typescript/references/browser.md) | forms, accessibility, security, data in the browser, CSS and loading | forms, dialogs, accessibility, HTML of users, storage, CSS or Tailwind |
| [`testing.md`](../../plugins/toolkit/skills/typescript/references/testing.md) | what to test, tests that prove nothing, Vitest, Jest, Playwright, lint and CI | a new test file, mocks, fake timers, Playwright, ESLint, Biome or CI |
| [`versions.md`](../../plugins/toolkit/skills/typescript/references/versions.md) | what needs which Node, running `.ts`, modules, publishing, npm and pnpm | dependencies, modules, running `.ts` in Node, publishing or an upgrade |

It also loads other skills: [`/toolkit:design`](design.md) before `types.md` for structure and patterns,
[`/toolkit:side-effects`](side-effects.md) for payments, calls to other services and jobs,
[`/toolkit:security`](security.md) for endpoints, sign-in, tokens and personal data, and
[`/toolkit:migrations`](migrations.md) for a schema change.

## What it asks

- A yes before a better solution is built.
- A business limit, such as a maximum quantity, when the task needs one.
- An endpoint without an access scheme to follow is not a dialog: the summary names it as an open question that blocks
  the release.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes or reviews.

## Example

```text
Add a Fastify route that charges a card and stores the payment with Drizzle
```

Claude reads `package.json` and the lockfile, loads `/toolkit:side-effects`, and reads the files on HTTP, frameworks,
transactions and Drizzle before it writes.

## Limits

- The files describe the versions of December 2026. For an unfamiliar version Claude reads the types and the changelog in
  `node_modules`.
- Libraries are covered only where the files name them.

## Related

- [`/toolkit:design`](design.md), [`/toolkit:side-effects`](side-effects.md), [`/toolkit:security`](security.md) and
  [`/toolkit:migrations`](migrations.md) hold what comes on top.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md), [`/toolkit:write-tests`](write-tests.md),
  [`toolkit:developer`](../agents/developer.md) and the reviewing agents load the skill for the language they work on.
- [Which rules apply](../how-it-works/rules.md).
