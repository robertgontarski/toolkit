# Next.js

App Router, checked on 16.5. For client components read `react.md` too.

## Security

- **Use at least 16.5.2, or 15.5.31 on the 15 line** (December 2026), and look for newer releases on nextjs.org/blog.
  Older ones have critical holes that allow remote code execution. Updating only `react` does not help, Next.js ships
  its own copy of the server code.
- **A layout protects nothing.** The page below it still runs and its output is sent, also when the layout redirects.
  Check the session in the page, or better in the function that reads the data.
- `proxy.ts` (before 16 `middleware.ts`) is for redirects, not for access control. A Server Action can be called
  through every route whose code includes it.
- Every export of a `'use server'` file can be called by anyone, also if no page uses it. Check the session, the
  ownership and the input in each, and keep helpers elsewhere, with `import 'server-only'`.
- Values given with `action.bind(null, id)` are readable and changeable by the client.
- Everything passed to a client component is in the page source, unused fields too.

## Is the page fresh?

- Look for `cacheComponents` in `next.config` first. New projects have it since 16.4, and the two modes use different
  APIs.
- **A database query does not make a page dynamic.** Without `cacheComponents` a page that reads no request data is
  built once. Call `await connection()` before the read, or set `dynamic = 'force-dynamic'`.
- With `cacheComponents` a synchronous driver such as `node:sqlite` is also read at build time, even inside
  `<Suspense>`. Call `await connection()` there too, inside `<Suspense>`, and in GET route handlers that read no
  request data.
- `revalidateTag` takes two arguments. `revalidateTag(tag, 'max')` still serves the old value until the new one is
  ready. In a Server Action use `updateTag(tag)` when users must see their own change, in a route handler
  `revalidateTag(tag, { expire: 0 })`.
- A `'use cache'` function loses the class, `code` and message of its errors. Return only lasting results such as "not
  found" as data, because they are cached too, and let temporary failures throw.
- React's `cache()` works within one server render, not in route handlers, and compares object arguments by reference.

## Errors, redirects, status

- `redirect()` and `notFound()` work by throwing. Call them outside `try`, or rethrow.
- Return expected failures of a Server Action as values. In production the client sees only a digest instead of the
  message.
- After streaming has started `notFound()` answers 200. Decide the status above any `loading.tsx` or `<Suspense>`;
  with `cacheComponents` in `proxy.ts` or a route handler.
- In `error.tsx` use `retry` (16.3). `reset` renders again without fetching.

## Other changes and traps

- `params` and `searchParams` are promises. Untyped code that reads `params.id` gets `undefined` without an error.
- `proxy.ts` always runs on Node. A body over 10 MB on a route it matches is cut off with only a line in the server
  log: exclude uploads from the matcher.
- Client code reads `process.env.NEXT_PUBLIC_NAME` only written out in full. A computed key or an alias is
  `undefined`.
- The browser sends Server Actions one at a time. Read data in Server Components, not through actions.
- With `cacheComponents` a page stays mounted and hidden after navigation. Reset open dialogs and success messages
  yourself.
- `next/image` changes a `quality` that is not in `images.qualities` to the nearest allowed one. The default list is
  `[75]`.
- `next build` no longer runs the linter, and `next lint` is gone. Give lint its own CI step.
- Several instances: one build for all, or a common `NEXT_SERVER_ACTIONS_ENCRYPTION_KEY` and `deploymentId`, and
  shared `cacheHandler` and `cacheHandlers`, the latter with `refreshTags()`. Otherwise revalidation reaches one
  instance only.
