# Promises, streams, processes

## Several promises

- Start promises and await them **together**. `const a = f(); const b = g(); await a; await b` ends the process when
  `b` rejects first, even inside `try`. `for await` over an array of started promises does the same.
- `Promise.all` fails fast and stops nothing: the others go on writing. For independent items use `Promise.allSettled`
  or a result per item. p-limit still runs its whole queue after a failure; p-map stops starting new items, and needs
  `concurrency`, which is unlimited by default.
- `clearQueue()` of p-limit leaves the removed promises pending for ever, unless `rejectOnClear: true`.
- An async callback is not awaited by `forEach`, an `EventEmitter`, a stream method or a timer, and
  `filter(async ...)` keeps everything. Catch inside it.
- `return f()` in a `try`, or in a function with `using`, leaves before `f` finishes. Write `return await f()`.
- `total += await f()` reads `total` before the wait and loses parallel updates. Await into a `const` first.
- A cached promise caches its failure. Delete the entry when it rejects.
- A lock or a `Map` in memory protects one process only. With several instances use the database.
- `Array.fromAsync` works through its items one at a time.

## Timeouts and cancellation

- `AbortSignal.timeout()` does not keep the process alive and cannot be reset. Create a new one for each attempt.
- To tell a timeout from a cancellation check that the signal is aborted, then its `reason`. `fetch` rejects with a
  `TimeoutError`, but most Node APIs with an `AbortError` that has the reason in `cause`.
- A function that accepts a signal calls `signal.throwIfAborted()` first, and removes its listener at the end.
- After `Promise.race` clear the timer and abort the loser. Do not race in a loop against one long-lived promise, it
  leaks.
- `setTimeout` with more than 2^31-1 ms (24.8 days) or `NaN` fires at once.

## Repeated work

- Poll with a loop that works and then waits. `setInterval` overlaps, and its iterator form delivers the missed ticks
  in a burst.
- node-cron, croner and cron start a run while the last one is still going. Set `noOverlap`, `protect` or
  `waitForCompletion`, and use a shared lock when there are several instances. Handle errors inside the job.
- BullMQ does not retry by default: set `attempts` and `backoff`. A job that blocks the event loop loses its lock and
  runs twice.
- BullMQ 6 has no `repeat` option, use Job Schedulers. A ready-made ioredis client for a `Worker` needs
  `maxRetriesPerRequest: null`.

## Streams

- `pipeline` from `node:stream/promises`, not `pipe`, which leaves the target open after an error.
- An async `transform` or `write` method that rejects ends the process. Use an async generator inside `pipeline`.
- Leaving `for await` early destroys the stream. To read on use `iterator({ destroyOnReturn: false })`.
- Decode with `setEncoding('utf8')` or a `TextDecoder` with `{ stream: true }`. `text += chunk` breaks letters split
  between chunks.
- `pipeline(source, process.stdout)` closes stdout. Pass `{ end: false }` if you write more.

## Child processes and workers

- `timeout` and `kill` send SIGTERM to the direct child only and go on waiting. For a hard limit use
  `killSignal: 'SIGKILL'`. For children of children spawn with `detached: true` and signal `-pid`, also at your own
  shutdown.
- Read or ignore every output pipe, or the child blocks. Take the output after `close`, not `exit`, with a limit on
  that wait. Put an `error` listener on `child.stdin` too.
- `spawnSync` does not throw. Success is `status === 0`.
- Reject a promise around a `Worker` on `exit` too.
- Async `crypto`, `zlib`, `fs` and DNS lookups share 4 threads. Limit parallel password hashes.

## `AsyncLocalStorage`

- Listeners, queued callbacks and async generators see the store of whoever emits, drains or iterates. Wrap a stored
  function with `AsyncLocalStorage.bind()`. Prefer `run()` to `enterWith()`.

## Shutdown of a server

```ts
let stopping = false
const server = http.createServer((req, res) => {
  if (stopping) res.setHeader('Connection', 'close')
  void handle(req, res) // handles its own errors
})

async function shutdown() {
  if (stopping) return
  stopping = true
  const closed = new Promise<void>((resolve) => server.close(() => resolve()))
  const force = setTimeout(() => server.closeAllConnections(), graceMs)
  await closed
  clearTimeout(force)
  await pool.end()
}
for (const signal of ['SIGTERM', 'SIGINT'] as const) {
  // why: with `once` a repeated signal would kill the process halfway
  process.on(signal, () => {
    shutdown().catch((err) => {
      log.error({ err }, 'shutdown failed')
      process.exitCode = 1
    })
  })
}
```

- A busy keep-alive connection goes on sending requests after `server.close()`, which then never finishes.
  `Connection: close` and the deadline end it. Frameworks have their own call, such as `app.close()` in Fastify: use
  that.
- `closeAllConnections()` does not touch WebSockets. Track and close them.
- With a SIGTERM listener the process no longer ends by itself.
- Set `process.exitCode` and let the process finish. `process.exit()` cuts off output written to a pipe.
- In a script write `await main()` at the top level. A bare `main()` that waits for ever exits with 0, the awaited one
  with 13.
