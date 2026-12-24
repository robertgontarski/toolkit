# Threads, futures, shutdown

## Executors

- `submit()` stores the exception in the `Future`. Read every `Future`, or catch and log inside the task. Closing an
  executor does not report failures either.
- One exception ends a `scheduleAtFixedRate` or `scheduleWithFixedDelay` task for good, without a log line. Wrap the
  whole body in a catch that logs, `Throwable` included. After a long run `scheduleAtFixedRate` catches up in a burst.
- With an unbounded queue a `ThreadPoolExecutor` never grows beyond its core size. Give it a bounded queue and decide
  what happens on rejection. With `DiscardPolicy` the `Future` of a dropped task never completes.
- A task that waits for another task of the same bounded pool can block for ever.
- `invokeAll` does not throw for failed tasks. With a timeout the unfinished ones throw `CancellationException` from
  `get()`.
- `close()` [19] waits **without a limit** and does not interrupt.

## `CompletableFuture`

- Pass an executor to every blocking `supplyAsync` and `...Async` call. The default is the common pool, which parallel
  streams share. From 25 it is used even with 1 or 2 CPUs, where tasks then run one at a time.
- `cancel(true)`, `orTimeout` and `completeOnTimeout` do not stop the work. Put a timeout into the blocking call itself.
- End a chain nobody joins with `whenComplete` that logs. That callback must not throw, or it turns a success into a
  failure.
- In `exceptionally` and `handle` the exception is usually wrapped in `CompletionException`, but not always. Unwrap it
  before you test the type.
- `allOf` waits for the slowest input, also after a failure. `anyOf` completes with the first **failure** too: use
  `invokeAny` for the first success.
- Do not block in a callback attached right after `orTimeout`: it runs on the one timer thread of the whole JVM.
- `stream.map(supplyAsync).map(join)` runs one call after another. Collect the futures first.

## Virtual threads [21]

- They remove the limit that the pool size gave you. Add a `Semaphore` for each limited service, and call `acquire()`
  **before** the `try`.
- They are daemon threads: the JVM exits while they work. Join them or close their executor.
- No CPU-heavy loops and no expensive objects in a `ThreadLocal`.
- On 21 to 23 blocking inside `synchronized` holds the carrier thread: use `ReentrantLock` there. From 24 it does not, so
  do not rewrite code for that. Look for pinning with the JFR event `jdk.VirtualThreadPinned`.
- `StructuredTaskScope` is still a preview in 27 and its API changed in most releases. Do not use it unless the project
  already runs with `--enable-preview`. `ScopedValue` is final in 25, and its value does not reach tasks given to an
  executor.

## Context and shared state

- To carry the MDC or a tenant into a task: capture it, set it, and in `finally` **restore the previous value**. Clearing
  it wipes the caller's context when the task runs on the calling thread, as with `CallerRunsPolicy`.
- `InheritableThreadLocal` does not work with pools.
- `map.put(k, map.get(k) + 1)` on a `ConcurrentHashMap` and `volatile++` lose updates. Use `merge` or `LongAdder`.
- Keep the function of `computeIfAbsent` short and never touch the same map in it: other writers wait. For slow loads
  store a future, and on failure remove it with `map.remove(key, future)` **after** `computeIfAbsent` has returned.
- `SimpleDateFormat` shared between threads returns wrong dates. Use `DateTimeFormatter`.

## Interruption

- It does not stop `Lock.lock()`, `synchronized`, `CompletableFuture.join()` or a socket read on a platform thread. Those
  need a timeout of their own.
- An interrupt closes a `FileChannel` for everyone who shares it.
- Restoring the flag and staying in the loop makes the next blocking call throw at once, so the loop spins.

## Shutdown

```java
Runtime.getRuntime().addShutdownHook(new Thread(() -> {
    accepting.set(false);
    pool.shutdown();
    try {
        if (!pool.awaitTermination(grace.toMillis(), TimeUnit.MILLISECONDS)) {
            pool.shutdownNow();
            pool.awaitTermination(5, TimeUnit.SECONDS); // why: interrupted tasks still record their state
        }
    } catch (InterruptedException e) {
        pool.shutdownNow();
    }
}));
```

- On SIGTERM running threads are cut off and their `finally` blocks do not run. Whatever must finish belongs to a hook
  that waits, or to the lifecycle of the framework. Close the connection pool after the workers.
- Never call `System.exit` from a hook or from code the hook waits for: the JVM hangs.
- `shutdown()` still waits for delayed tasks that are due later. Switch that off with
  `setExecuteExistingDelayedTasksAfterShutdownPolicy(false)`.
- In a command line program close executors on every path. An idle fixed pool keeps the JVM alive after `main` has failed.
- A worker loop that calls plugin or listener code catches `LinkageError` per item too, or each one costs a worker.

## Commands

- Read the output while the process runs, before `waitFor`, or a full pipe blocks both sides: `redirectErrorStream(true)`
  and another thread, a file, or `Redirect.DISCARD`.
- After a timeout kill it yourself. Collect `process.descendants()` first, because `destroyForcibly` leaves the children
  running.
