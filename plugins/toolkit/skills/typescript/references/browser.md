# Browser: forms, accessibility, security, data

## Forms

- With `noValidate`, or errors from the server, **every** form moves the focus to the first invalid field, and
  connects each message with `aria-describedby` and `aria-invalid`. Do not forget the sign-in form.
- Keep what the user typed after every failure, an expired session included.
- Create the `FormData` before you disable fields: disabled ones are left out. An unchecked box has no entry, an empty
  file input gives a `File` of size 0, an empty number `''`, which `Number` turns into 0. Use `getAll()` for repeated
  names.
- Read numbers with `valueAsNumber` and handle `NaN`. Decimals need `step="any"`. Codes and card numbers are
  `type="text"` with `inputmode="numeric"`.
- Enter presses the **first** submit button of the form, also if it says Delete. Put the main one first, and give
  buttons that do not submit `type="button"`.
- A key handler for Enter ignores `event.isComposing || event.keyCode === 229`, or Asian input methods send half a
  word. In React read `event.nativeEvent.isComposing`.
- `form.submit()` skips validation and the submit event. Use `requestSubmit()`.
- `aria-disabled` blocks nothing: stop the action in the handler. It does keep the focus, which a button can lose when
  it becomes `disabled`.
- Do not turn a filter value that is out of range into "no filter" while the field still shows it.

## Accessibility

- Close a `<dialog>` with `close()` **before** you remove it. `{open && <Dialog/>}` loses the focus. In React close it
  in the cleanup of `useLayoutEffect`, `useEffect` is too late.
- A `role="status"` element is on the page, empty, before the message arrives. One that appears together with its text
  is often not read out.
- `popover` gives no role and no name, and does not block the page. For that use `<dialog>` with `showModal()`.
- WCAG 2.2 AA: dragging has an alternative by click, targets are at least 24 by 24 px or spaced apart, sticky bars do
  not cover the focused element (`scroll-padding`), and password and code fields allow pasting and have
  `autocomplete`.
- Move the focus to the new heading after a navigation on the client, unless the framework announces it.

## Security

- Check a URL from users before `href`, `src` or `window.open`: `new URL(value, location.origin)` and an allow-list of
  protocols. React blocks `javascript:` only, not `data:` or `srcDoc`.
- DOMPurify removes scripts, but keeps forms, `<style>` and `position: fixed`, enough for a fake login. Pass a narrow
  `ALLOWED_TAGS` and `ALLOWED_ATTR`.
- JSON inside a `<script>`: replace `<` with `\u003c`.
- In a CSP `default-src` does not cover `base-uri`, `form-action` and `frame-ancestors`. A nonce in cached HTML is
  worthless.
- A `message` listener checks `event.origin`, and `postMessage` names the target.

## Data and time

- Tie waiting and repeated writes to the user who made them. After a sign-out a retry otherwise runs in the session of
  the next user.
- An aborted or timed-out write may have been saved. Load the state again before you report a failure or roll back.
- `EventSource` gives up for good after a status other than 200. On `error` with `readyState` `CLOSED` connect again
  with a growing delay and a limit: 204 (stop) and 401 look the same. Over HTTP/1.1 all tabs together have about 6
  connections.
- A page restored with the Back button runs no load code. On `pageshow` with `event.persisted` check the session and
  the data.
- Do not use `unload`, Chrome no longer runs it. Save on `visibilitychange` to `hidden`. `sendBeacon` and `keepalive`
  requests share 64 KiB.
- Reading `window.localStorage` can throw: put that inside the `try` too. Safari deletes data written by scripts after
  7 days without a click or key press on the site.
- To copy loaded data call `clipboard.write` with a `ClipboardItem` directly in the click handler, and give it a
  promise of a `Blob`.
- New APIs need a check and a fallback. Safari got `Temporal` and `closedby` on dialogs only in 27.3 (December 2026)
  and has no `scheduler.yield`.

## CSS and loading

- No `loading="lazy"` on the largest image of the first screen. Give it `fetchpriority="high"`.
- CSS outside a layer beats every `@layer`, so an unlayered reset switches off Tailwind 4 utilities. Put it into
  `@layer base`.
- Tailwind 4: `bg-(--x)`, not `bg-[--x]`, which produces invalid CSS silently. When porting classes from 3,
  `shadow-sm`, `rounded-sm` and `blur-sm` become `-xs`, the bare names become `-sm`, `ring` is `ring-3`,
  `outline-none` is `outline-hidden`. `<dialog>` needs `m-auto`. `tailwind.config.js` is read only with `@config`, and
  packages in `node_modules` need `@source`.
- Tailwind 4.2 deprecated `start-*` and `end-*`, the logical positions, in favour of `inset-s-*` and `inset-e-*`. `ms-*` and
  `pe-*` stay.
- Class names put together at run time, `text-${color}-500`, are not generated.
