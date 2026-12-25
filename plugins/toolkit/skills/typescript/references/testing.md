# Tests and tools

## What to test

- Behaviour through the public interface, and the failures as well as the normal path: refused states, limits on both
  sides, a dependency that fails halfway, a second run of the same job.
- For each guarantee you claim, break it once in a copy of the project and see a test fail: remove the lock, the access
  check, the cookie flag. The copy can still write to the original database: section 5 of the `toolkit:write-tests` skill
  says how to make one. A test of "two at once" often runs one after the other.
- Replace only what leaves the process: network, mail, clock. Whatever a mock replaces needs a check of its own.
  Sessions, cookies, redirects and revalidation need at least one test over HTTP.
- PGlite has one connection. It proves nothing about locks, isolation or pools. Inside its `db.transaction` use only
  `tx`, or the test hangs.
- For dates set `TZ`, and run them in a second zone too. A fake clock does not change the zone.

## Tests that pass and prove nothing

- `await expect(promise).rejects.toThrow()`. `expect(asyncFn).not.toThrow()` always passes, and an `expect` in a
  `.then` you do not return belongs to no test.
- A pattern for `-t` that matches nothing exits with 0, as does `node --test` with a glob that matches no file. Vitest
  5 joins names with ` > `, so old patterns match nothing. No `passWithNoTests` in CI.
- `toEqual` ignores `undefined` properties, `toStrictEqual` does not.
- Test runners check no types. Include the tests in a `tsc` run. `expectTypeOf` works only with `vitest --typecheck`
  or `tsc`.
- Vitest reports coverage only for loaded files. Set `coverage.include`.

## Vitest [5.1]

- It needs Node 22.12, 24 or 26. `clearMocks` is on by default, so calls recorded before the first test are gone.
- `restoreMocks` undoes `spyOn`, not a `mockReturnValue` on a shared `vi.fn()`: that needs `mockReset`. Create spies
  inside the test or `beforeEach`.
- `mockReset` brings back the original function in Vitest, and gives `undefined` in Jest.
- A mock called with `new` needs a `class` or `function`, not an arrow function.
- `vi.mock` only at the top level. Inside a test: `vi.resetModules()`, `vi.doMock()`, then `await import()`. It does
  not replace calls inside the mocked module itself.
- Without `globals: true` call `cleanup()` of Testing Library in `afterEach`.
- **Fake timers with React Testing Library or user-event hang.** Use `vi.useFakeTimers({ shouldAdvanceTime: true })`,
  or fake only `Date`. Call `vi.useRealTimers()` in `afterEach`.
- When code awaits between timers use `advanceTimersByTimeAsync`.
- The `json` and `junit` reporters write to `.vitest/`, not to stdout. For an agent it hides output of passing tests:
  use `--reporter=verbose`.

## Jest and `node:test`

- In Jest with native ES modules `jest.mock` does nothing. Use `jest.unstable_mockModule` and then `await import()`.
- In `node:test` use the `mock` of the test context `t`. The global one stays after the test.

## MSW, Testing Library, Playwright

- MSW 3: `server.listen({ onUnhandledFrame: 'error' })`. The old `onUnhandledRequest` is ignored, and requests reach
  the real network.
- Async Server Components: test the functions they call, and the page end to end.
- Playwright: `await expect(locator).toBeVisible()`. `isVisible()` and `count()` read once and do not wait.
- `beforeAll` runs again after a failure and in every worker. Give inserted rows a random id, and pick shared accounts
  by `parallelIndex`.

- Component tests find elements as a user does: `getByRole`, then label or text, `getByTestId` only when nothing else
  names them. Check what the user sees or can do, not classes or markup, and use no snapshots. Render the real children.

## Linting and CI

- typescript-eslint: the `recommended` set has no promise rules. Use `recommendedTypeChecked` with
  `projectService: true`, and `disableTypeChecked` for files outside a `tsconfig`. Add `switch-exhaustiveness-check`
  yourself.
- Biome 2.6 has `noFloatingPromises` and `noMisusedPromises` only under `nursery`. Enable each by name, and prove it
  on a wrong line.
- ESLint 10 reads only `eslint.config.*`. `ignores` next to other keys limits that object only: use
  `globalIgnores([...])`.
- `eslint-plugin-react-hooks` 7: take `configs.flat.recommended`. `exhaustive-deps` is only a warning there.
- An unused `eslint-disable` is a warning, so use `--max-warnings 0`.
- CI runs install from the lockfile, type check, lint, tests and build as separate steps.
