# Goroutines, context, shutdown

## Goroutines and groups

- `errgroup` runs every submitted function, also after a failure. Check `gctx.Err()` at the start of each task,
  and stop submitting when it is set.
- `errgroup` keeps only the first error. If items fail independently, return nil, store `errs[i]` and report per item.
- The context of `errgroup.WithContext` is cancelled after `Wait`, even on success. Name it `gctx` and use the
  parent afterwards. Create a new group for each batch.
- With `SetLimit`, `Go` blocks: no nested `Go` in the same group, start the reader of results before the loop, refuse
  a limit of 0.
- A `recover` in middleware does not cover goroutines the handler started. Recover inside the function if a panic
  there must not end the process. `wg.Go(f)` [1.25] replaces `Add` and `Done`, and `f` must not panic.
- If a function can return before it has read all results, give the channel room for every sender or let senders
  select on `ctx.Done()`.
- `select` picks randomly among ready cases. Check `ctx.Err()` again after taking a job.
- Only the sending side closes a channel; with several senders, one goroutine does it after `wg.Wait()`. A closed
  channel in a `select` loop is always ready: set the variable to nil.
- `defer` in a loop runs at the end of the function. Move the body into a function.
- `singleflight`: the first caller's context would govern everyone. Run the work on `context.WithoutCancel(ctx)`
  with its own timeout, wait with `DoChan` and a `select`, and recover inside the function.

## Locks and lazy values

- Concurrent map access is a fatal error that `recover` cannot catch. Copy the map under the lock before you return
  or marshal it.
- Unlock with `defer` where the code in between can panic, or `net/http` recovers and the lock stays taken.
- Do not take `RLock` twice in one call path: a writer in between causes a deadlock.
- `sync.Once` and `sync.OnceValues` keep a failure for ever. For a connection or token use a mutex and store only
  success.
- Never return memory that belongs to a buffer you put back into a `sync.Pool`.

## Context

- `WithTimeoutCause` reports your cause only when its own deadline fires. For a reason on cancel use
  `WithCancelCause`, and read it with `context.Cause`.
- With a custom cause, the HTTP client returns that cause: `errors.Is(err, context.Canceled)` and `Timeout()` are
  then false. Check `ctx.Err()` instead. `signal.NotifyContext` sets a cause from 1.26, which matches
  `context.Canceled` only from 1.26.5.
- `context.AfterFunc`: `stop()` returning false does not mean that the function has finished.
- Cancellation does not interrupt a blocking read. Closing ends it for a pipe or socket, but not for `os.Stdin`: do
  not wait for that reader. Check `ctx.Err()` before you report success.

## Timers

- `Stop` and `Reset` leave no old tick, and unused timers are collected, only with `go 1.23` or later in `go.mod` or
  toolchain 1.27. Below that keep the guarded drain. In the new mode an unconditional `<-t.C` after `Stop` hangs and
  `len(t.C)` is always 0.
- `Stop` does not close a ticker's channel, so `for range t.C` never ends. `NewTicker` panics on zero.

## Shutdown of a server

```go
ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
defer stop()

serveErr := make(chan error, 1)
go func() { serveErr <- srv.ListenAndServe() }()

select {
case err := <-serveErr:
	return err
case <-ctx.Done():
}
stop() // why: a second Ctrl+C must be able to end a hung shutdown

shutdownCtx, cancel := context.WithTimeout(context.Background(), grace)
defer cancel()
if err := srv.Shutdown(shutdownCtx); err != nil {
	return errors.Join(err, srv.Close())
}
```

- `ListenAndServe` returns as soon as `Shutdown` **starts**. Close the database only after `Shutdown` has returned.
- `Shutdown` does not cancel request contexts, so streams use up the whole grace period: give them their own signal.
  It does not wait for WebSockets, for `RegisterOnShutdown` functions or for goroutines from handlers.
- Do not use the signal context as `BaseContext`, or the signal cuts every active request.
- A connection that never sent a request can hold `Shutdown` for 5 to 7 seconds. Make the grace period longer.

## Commands and CPU

- `exec.CommandContext` kills only the direct child, and `Wait` blocks until grandchildren close the output. Set
  `cmd.WaitDelay`.
- Size CPU-bound pools with `runtime.GOMAXPROCS(0)`, not `NumCPU()`, which ignores the container limit. With `go 1.25`
  or later on Linux the runtime reads that limit itself, and `automaxprocs` is not needed.
