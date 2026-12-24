# Input, money, dates, files

## Numbers and text

- `Number('')`, `Number(null)` and `Number(' ')` are 0, and `parseInt('12abc')` is 12. Check the text first, then
  convert, then check `Number.isSafeInteger` or `Number.isFinite`.
- Ids above 2^53 change in `JSON.parse` without an error. Carry them as strings.
- `JSON.stringify` drops `undefined`, writes `NaN` and an invalid `Date` as `null`, and throws on `bigint`.
- Decide what a length limit counts: `.length` counts UTF-16 units, Zod from 4.5 code points, a column often bytes
  (`Buffer.byteLength`). `slice` can cut an emoji in half, and `encodeURIComponent` then throws.
- `sort()` compares as text: pass a comparator, or `Intl.Collator` for names. `normalize('NFC')` before comparing
  names.
- A regex with `g` remembers its position between `test()` calls. Leave `g` out of a validator.
- Limit the length before a backtracking regex: `/\s+$/` on 50,000 spaces and then a letter blocks the process for
  seconds. Use `trimEnd()`.
- Text from data as the second argument of `replace` interprets `$&` and `$$`. Pass a function:
  `replace(x, () => text)`.
- Copying parsed JSON key by key: skip `__proto__`, `constructor` and `prototype`, or use a `Map`.

## Zod 4

- `z.coerce.number()` turns `''` and `null` into 0, `z.coerce.boolean()` turns `'false'` into true,
  `z.coerce.string()` turns `null` into `'null'`. Validate the text and convert it, and use `z.stringbool()` for
  flags.
- `.partial()` keeps `.default()`: a PATCH without the field resets the stored value. Put defaults only in the schema
  for creating.
- `.default()` skips transforms and checks. `.prefault()` runs them. Neither replaces `null`.
- `.omit()`, `.pick()` and `.partial()` throw on an object that has `.refine()`: derive first, refine last. A
  refinement of the object does not run while a field is missing or has the wrong type.
- Unknown keys are dropped silently. Use `z.strictObject` where a misspelled field must be an error.
- Validate a list from another service item by item. With one strict schema a single unknown status or currency hides
  the whole list.
- `z.url()` accepts `javascript:`. Add `{ protocol: /^https?$/ }`.

## Money

- Integers in minor units or a decimal library, parsed by splitting the text, not by truncating `x * 100`. `toFixed`
  rounds the binary value, so 1.005 becomes 1.00.
- Currencies have 0, 2, 3 or 4 decimals, and a payment provider can differ from ISO: Stripe takes ISK and UGX times
  100. Use the provider's table, and refuse an unknown currency.

## Dates

- `new Date('2026-03-01')` is midnight UTC, `new Date('2026-03-01T00:00')` is local midnight. Keep a calendar date as
  a `YYYY-MM-DD` string. `toISOString().slice(0, 10)` gives the day in UTC, not the user's day.
- `new Date('2026-02-30T00:00:00Z')` is 2 March, and other text becomes some date too. Check format and calendar:
  `z.iso.date()`, or dayjs with `customParseFormat` and strict mode.
- `setMonth` on 31 January lands in March. Use `addMonths` of date-fns, and compute each date from the original day.
- Calendar arithmetic in a named zone: date-fns with `@date-fns/tz`, or `Temporal`. The dayjs `tz` plugin keeps the
  old offset when `add` crosses a clock change.
- `new TZDate('2026-06-01T10:00', zone)` reads the text in the zone of the machine. Pass numbers (the month starts at
  0), or `parseISO(text, { in: tz(zone) })`.
- `Temporal` clamps 31 February and moves times that do not exist, without an error. Pass `overflow: 'reject'` and
  `disambiguation: 'reject'` for user input. Compare with `compare` and `equals`, not `<` and `===`.
- Pass `timeZone` and the locale to `Intl` on a server. For a 24-hour clock use `hourCycle: 'h23'`, without `hour12`.

## CSV

- For a file from Excel set `bom: true` in csv-parse, or the first column name has an invisible prefix. Papa Parse
  does not throw: check `result.errors`. Its `dynamicTyping` removes leading zeros from codes.
- A CSV that people open in a spreadsheet needs `escape_formulas` (csv-stringify) or `escapeFormulae` (Papa Parse).
  Leave it off in files for programs, it changes values that start with a minus sign.

## Files

- To keep a path inside a directory, resolve it and check `path.relative(base, target)`: not `..`, not starting with
  `..` plus `path.sep`, not absolute. `startsWith(base)` accepts `/srv/up-evil`. With symlinks compare `realpath`, and
  create new files with the flag `wx`.
- Write to a temporary name in the same directory, then rename. `pipeline` leaves the partial file after a failure:
  delete it. The new file does not inherit the mode of the old one.
- Zip files: limit the number of entries and the bytes actually unpacked, check each name against the target, refuse
  symlinks.
- Uploads: generate the name yourself. The declared type and the first bytes prove nothing: `GIF89a<script>` is
  detected as a GIF. Re-encode images, and serve other files as attachments with `nosniff`. multer garbles names
  outside ASCII unless `defParamCharset: 'utf8'`.
- sharp drops the EXIF rotation: call `autoOrient()`. Keep `limitInputPixels`.
- `execFile` avoids the shell, but a value such as `-o/path` is still an option. Put `--` before it or refuse a
  leading `-`.

## URLs from users

- A return address: `new URL(input, ownOrigin)` in a `try`, require the same `origin`, and redirect to `url.href`. The
  `pathname` alone can be `//evil.com`.
- Requests to addresses from users: `http` or `https` only, and check the resolved IP with a parser such as
  `ipaddr.js`, allowing only `unicast` after unwrapping mapped IPv4. A `lookup` hook is not called when the host is
  already an IP, so check that too, and every redirect.
- Count the bytes while you read `response.body`. `Content-Length` is the compressed size, and `fetch` decompresses.

## Secrets

- `bcrypt` ignores everything after 72 **bytes** without an error. Refuse longer passwords, or use argon2id or scrypt.
- `scrypt` with N = 2^17 throws until you raise `maxmem`, for example to 256 MiB.
- `timingSafeEqual` throws when the lengths differ, so a malformed signature becomes a 500. `Buffer.from(x, 'hex')`
  stops at the first bad character without an error. Check format and length first.
