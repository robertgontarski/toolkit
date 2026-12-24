# Input, money, dates, files

## Numbers

- `filter_var($v, FILTER_VALIDATE_INT)` returns `0` for `'0'`, so compare with `=== false`. It accepts
  `+5` and surrounding spaces and rejects `007`. If you reject a value, the reason you report must be
  the true one.
- `FILTER_VALIDATE_BOOL` returns `false` for `'no'` and for garbage. Add `FILTER_NULL_ON_FAILURE`.
- Bound amounts and quantities by what their column can hold. PostgreSQL also fails on an identifier that
  is too large, which turns a 404 into a 500.
- `FILTER_VALIDATE_URL` accepts `javascript://x/%0aalert(1)` and `http://127.0.0.1`. Check the scheme, and
  for a URL the server will call also the host, against an allow-list.

## Money

- Integers in minor units, or decimal strings. `(int) ($price * 100)` loses a cent: 19.99 gives 1998.
- Currencies have 0, 2, 3 or 4 decimals. Check the code against the list you support and never assume 2
  for an unknown one.
- `bcadd()`, `bcsub()`, `bcmul()`, `bcdiv()` and `bccomp()` use the default scale, normally 0, so they drop
  the decimals. Pass the scale every time, and pass strings, not floats.
- `BcMath\Number` adds at most 10 digits when dividing. Round explicitly before storing.

## Dates

- `createFromFormat()` turns 31 February into 3 March without an error, and Symfony's
  `DateTimeNormalizer` does the same. Reject the value when `getLastErrors()` has warnings. Comparing the
  formatted result with the input works only for formats with one spelling, such as `Y-m-d`.
- `createFromFormat('Y-m-d', ...)` fills in the current time. Use `'!Y-m-d'`.
- `+1 month` from 31 January lands in March. Clamp to the last day of the month.
- For something that repeats monthly, keep the original day and clamp from it each time. Clamping the
  previous result turns the 31st into the 28th for good. Test two steps in a row across February.
- `+24 hours` moves the clock on the wall, `new DateInterval('PT24H')` adds elapsed time. They differ by
  an hour when the clocks change.
- The time zone argument is ignored when the string has its own offset or starts with `@`. Call
  `setTimezone()` afterwards.
- Store moments in UTC. In a zone with summer time, one hour in autumn happens twice, and a stored local
  time cannot say which one it was.
- An API that accepts ISO 8601 should take what clients send: `Z`, an offset, fractional seconds. The
  error message names the expected format.

## CSV and large files

- Read with a generator and pass `escape: ''`.
- The parser is lenient. An unclosed quote swallows the following lines, and `"A"B` becomes `AB`. For
  files you do not control, check the quoting before you trust the row.
- A failed read raises only a notice, and `feof()` is true after it as well, so a partial import passes
  as complete. Turn the notice into an exception with an error handler that includes `E_NOTICE`.
- Nothing in a function with `yield` runs until iteration starts. Open the file in an ordinary method that
  returns the generator from a second one, so that a missing file fails at once.
- When you **write** a CSV that people open in a spreadsheet, a value from a user that starts with `=`, `+`,
  `-` or `@` runs as a formula. Prefix it with `'`.

## Uploads

- Ignore the client's file name and MIME type. Choose the name and the extension on the server.
- `finfo` checks only the first bytes. For an image also read its dimensions, and reject what cannot be
  read or is too large. A file cut in half still passes, only decoding finds it. Re-encoding is safer but changes the picture and costs memory: propose it, do not
  add it unasked.
- A request over `post_max_size` arrives with no files and no fields. If `Content-Length` is above the
  limit, answer 413, not "file missing".
- Replacing a file takes several steps, and two uploads can delete each other's result. Write under a
  unique name and switch one reference, or hold a lock per entity.

## Passwords

- The output of `password_hash()` can grow: use a 255-character column and call `password_needs_rehash()`
  after a successful login. bcrypt reads only 72 bytes, so limit the length with `strlen()`.
