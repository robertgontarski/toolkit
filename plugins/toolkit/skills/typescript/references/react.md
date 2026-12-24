# React

Checked on React 19.3. The last part covers Vue 3 and Svelte 5.

## Forms and actions

- **`<form action={fn}>` resets the form when the action ends, also when it returned a validation error.** Return the
  submitted values and use them as `defaultValue`; a `<select>` also needs a changed `key`. Never return a password.
- Controlled checkboxes, radios and selects are reset on the screen while the state keeps the old value. For such
  forms use `onSubmit` with `preventDefault()` and `startTransition`.
- `disabled={pending}` arrives with the next render. When a repeated submit does harm, also set a ref before the
  request, clear it in `finally`, and send an idempotency key.
- Call the dispatcher of `useActionState` and the setter of `useOptimistic` inside an action or `startTransition`.
  Outside, pending stays false and the optimistic value vanishes.
- **Show the result of an optimistic change where it survives.** If the user moves on and the component unmounts, a
  failure must still be visible, and the typed values not lost.
- Return expected errors as state. An error thrown in an action or transition replaces the page with the error
  boundary, and cancels the queued actions of `useActionState`.
- After an `await` in a transition wrap the next state update in `startTransition` again. Transitions do not keep the
  order of requests.

## Effects and state

- A `fetch` in an effect needs an `AbortController` or an ignore flag in the cleanup, or a slow old answer replaces
  the new one.
- `useState(prop)` keeps the first value. Reset with a `key`, or compute during render. No effect that copies one
  state into another.
- `use()` with a promise created during render never leaves the fallback.
- The function from `useEffectEvent` belongs in no dependency array, and is not called during render.
- `onWheel`, `onTouchStart` and `onTouchMove` are passive, so `preventDefault()` does nothing. Use `addEventListener`
  with `{ passive: false }` in an effect.

## Server rendering

- The first render on the client must equal the server's, attributes included. React does not repair a different
  `href` or `className` and does not report it in production. `suppressHydrationWarning` keeps the server's text.
- Dates and numbers need an explicit `timeZone` and locale. Read storage and the window in an effect or through
  `useSyncExternalStore`. `typeof navigator` and `typeof localStorage` do not mean "browser": Node has both by now.

## React Compiler

- It remembers calls by the reference of the object. Data read through methods of an object that changes inside stays
  stale: subscribe with `useSyncExternalStore` or the library's hook.
- It skips a component without failing the build, for example one with `try ... finally` or a disabled hooks rule, and
  a clean lint run does not prove otherwise. Check in React DevTools before you remove `useMemo`.
- `defaultProps` and `propTypes` of function components are ignored silently. Use parameter defaults.

## TanStack Query [5.108]

- `isError` is also true when a refetch failed and the old data is still there. Show the error page only when
  `data === undefined`.
- A disabled or offline query stays `isPending`. Choose the spinner by `isLoading`, and handle missing data
  separately.
- `queryFn` must throw on `!res.ok`, and pass on its `signal`.
- Invalidate in the callbacks of `useMutation`. Those given to `mutate()` do not run after an unmount, and only for
  the last of several calls.
- `initialData: []` with a `staleTime` counts as fresh, so nothing is fetched. Use `placeholderData`.
- On a server create a `QueryClient` per request, or users see each other's data.

## Zustand 5

- A selector that returns a new object or array, also `s.items ?? []`, loops until React stops it. Select single
  values, use `useShallow`, or a constant for the fallback.

## Vue 3 and Svelte 5

- `watchEffect` and `$effect` track only what they read before the first `await`.
- A Vue watcher created after an `await` in a plain async `setup()` goes on after the component unmounts. Create it
  before.
- `$state` does not reach into class instances, `Map` or `Set`. Use `$state` fields, `SvelteMap` and `SvelteSet`. Pass
  `$state.snapshot(value)` to `structuredClone`.
