---
name: typescript
description: TypeScript and JavaScript coding rules, for Node and the browser. Use when writing, changing, fixing or reviewing .ts, .tsx, .js or .jsx code, including React, Next.js, Express, Fastify, NestJS, Prisma, Drizzle, Vitest, Jest and Playwright. Covers the mistakes that are easy to miss - versions, unchecked types, promises and shutdown, HTTP, transactions, money and dates, forms and accessibility, tests.
---

# TypeScript and JavaScript

These rules cover what usually goes wrong in otherwise good TypeScript and JavaScript, on the server and in the
browser. They leave out what you do well anyway.

Project instructions and the user's own skills win over this file. If one of those skills says
`Replaces toolkit:typescript.`, leave this file aside. Surrounding code decides naming, structure and formatting.
It does not excuse a new bug: the rules about failures, access, locking and money apply to every line you write.

When reviewing, use the same rules as a checklist, report what the change breaks, and edit nothing unless asked.

## Before writing

1. Read `package.json`, the lockfile and `tsconfig.json`. The lockfile names the package manager: use that one.
   `engines` or the browser targets limit the API you may call, not the Node on this machine. **Check the installed
   major of every library you touch.** Many changed their API or defaults in 2025 and 2026: TypeScript 7, Prisma 8,
   Vitest 5, Next.js 16, Zod 4, Express 5, npm 12. For an unfamiliar version read the types and the changelog in
   `node_modules`, not your memory.
2. Read a neighbouring file and its test.
3. Read the references whose row matches the task, and no others. A small change often needs none. Rows add up: a
   Fastify route that charges a card and stores it with Drizzle needs `toolkit:side-effects`, `http.md`,
   `frameworks.md`, `database.md` and `orm.md`. Load a row that names a skill with the Skill tool.

| The task involves | Read |
| --- | --- |
| adding modules or types, moving logic between them, choosing a structure or pattern | the `toolkit:design` skill, then `${CLAUDE_SKILL_DIR}/references/types.md` |
| payments, e-mails, calls to other services, scheduled jobs, loops where one item can fail | the `toolkit:side-effects` skill |
| endpoints, login, sessions, roles, tokens, personal data, webhooks, file downloads, shell commands | the `toolkit:security` skill |
| a migration, any other schema change, a backfill of existing rows | the `toolkit:migrations` skill, then `${CLAUDE_SKILL_DIR}/references/database.md` |
| type predicates, generics, `tsconfig.json`, type errors that are hard to fix, JSDoc types | `${CLAUDE_SKILL_DIR}/references/types.md` |
| parsing or validating input, Zod, arithmetic on money or dates, CSV, files, uploads, URLs or paths from users, passwords | `${CLAUDE_SKILL_DIR}/references/input.md` |
| several promises at once, timeouts, `AbortSignal`, streams, timers, cron, shutdown, child processes, workers | `${CLAUDE_SKILL_DIR}/references/async.md` |
| an HTTP server in Node, outgoing `fetch`, tokens, cookies, CORS, logging of requests | `${CLAUDE_SKILL_DIR}/references/http.md` |
| Express, Fastify or NestJS | `${CLAUDE_SKILL_DIR}/references/frameworks.md`, and `http.md` |
| SQL, `pg`, postgres.js, `mysql2`, SQLite, any transaction or lock | `${CLAUDE_SKILL_DIR}/references/database.md` |
| Prisma, Drizzle, TypeORM, Kysely or Knex | `${CLAUDE_SKILL_DIR}/references/orm.md`, and `database.md` for transactions |
| React components, TanStack Query, Zustand, or effects in Vue 3 and Svelte 5 | `${CLAUDE_SKILL_DIR}/references/react.md` |
| Next.js | `${CLAUDE_SKILL_DIR}/references/nextjs.md`, and `react.md` for client components |
| forms, dialogs, accessibility, HTML from users, browser storage, live updates, CSS and Tailwind | `${CLAUDE_SKILL_DIR}/references/browser.md` |
| a new test file, mocks, fake timers, Playwright, ESLint or Biome, CI | `${CLAUDE_SKILL_DIR}/references/testing.md` |
| dependencies, ES modules and CommonJS, running `.ts` in Node, publishing a package, an upgrade, an API newer than the oldest supported Node | `${CLAUDE_SKILL_DIR}/references/versions.md` |

## While writing

- **Propose the better solution**, with what it gives and costs: before the first edit, or in the summary when you see
  it later. Build it only after a yes, also when it stays within the code you change anyway.
- **Comment only a reason the code cannot show.** No comment that retells the code. Correct or delete one that your
  change makes untrue.
- **Types are not checks.** `JSON.parse`, `res.json()`, database rows, `process.env` and `.catch(e => ...)` hand you
  `any` or a type nobody verified. Validate where data enters, then trust the type inside. `as` and `!` silence the
  compiler and check nothing. Do not write `any` yourself: use `unknown` and narrow it.
- **Check states with an allow-list.** Name the states that permit the action, so a state added later is refused. End
  a `switch` over a union with a `never` check, or a new member returns `undefined` silently.
- **Keep three failures apart**: bad input from the caller, unexpected data already stored, and a system that did not
  answer. The caller must be able to tell which one happened. A failed query is never "not found".
- **Keep the cause.** Rethrow with `new Error(message, { cause })`. When you turn an exception into a value, log the
  error object: `fetch` says only `fetch failed` and hides the reason in `cause`. Clients get only messages you wrote.
- **Every promise is awaited, returned, or has its own `.catch`.** An unhandled rejection ends the Node process.
- **`undefined` in a filter can mean "everything".** Several ORMs drop such a condition, also in a delete. Check
  required ids before the query.
- **Every new endpoint needs an access decision**, and a Next.js Server Action is an endpoint. If it returns personal
  data or acts for a user id taken from the request, add the check next to the data. If the project has no scheme to
  follow, say so in the summary as an open question that blocks release.
- **Send the client chosen fields**, never a whole record. This includes props of client components.
- **Do not invent business limits.** A maximum quantity or price is a question for the user. A technical bound is not:
  the size of the column, or a cap on items in one request when each costs a query or a lock.
- **One source of time.** If the project has a clock, use it for every "now", validation included.
- **Keep it small.** Functions and plain objects before classes, no container, base class or wrapper that has one
  user, no dependency for a few lines.
- **A new table or column comes with a migration**, the way the project does them.

## Before finishing

1. Run the project's own scripts for type check, lint, tests and build. A green build, start or test run says nothing
   about types: esbuild, Vite, Vitest and Node only strip them. Without a script run `tsc --noEmit -p <config>`, or
   `tsc -b` when the root `tsconfig.json` has only `references`, where plain `tsc` checks nothing.
2. Check that your tests ran: a name filter or glob that matches nothing can exit with 0. Execute one failure of the
   new code path. Never run it against live services or a shared database.
3. Correctness that lives in SQL or in a lock needs a test on the real database. If you could not run it, say so
   plainly. PGlite, or SQLite in place of another database, proves nothing about locks. The same goes for focus and
   layout, which jsdom lacks.
4. Fix findings in the code. A suppression is the last resort, with a reason and named in the summary:
   `@ts-expect-error`, not `@ts-ignore`.
5. Declare every package you import, and update the lockfile with the project's package manager. Read its diff. If you
   call a newer runtime API, raise `engines` or do not use it.
6. In the summary, name what you did not run and the assumptions you made, such as the unit of an amount.
