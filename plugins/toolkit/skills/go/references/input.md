# Input, JSON, money, dates, files

## Numbers

- `strconv.ParseFloat` accepts `NaN` and `Inf`, and `NaN` passes `f < 0 || f > max`. Reject both.
- Integer conversions and multiplications wrap silently. Parse with the target width, `ParseInt(s, 10, 32)`, and
  bound external numbers before `time.Duration(n) * time.Second` or quantity times price.
- On a range error `ParseInt` returns the nearest limit, not 0. Never use the value without checking the error.

## JSON (`encoding/json`)

- Keys match case-insensitively and the last duplicate wins, so `{"role":"user","ROLE":"admin"}` gives admin. If
  a gateway or a signature check also reads the raw body, pass on the re-encoded struct.
- `Decode` stops after the first value. Decode once more and require `io.EOF`.
- `null`, a missing key and a zero value look the same, and the body `null` decodes without an error. Validate
  required fields. For PATCH use a generic `Optional[T]` **value** field that records "set" and "null".
- `DisallowUnknownFields` does not reach into a type with its own `UnmarshalJSON`.
- Decode into a fresh variable every time: absent keys keep the old values.
- A nil slice becomes `null`, also from `slices.Collect` of nothing. Start with `[]T{}` when clients expect a list.
- `omitempty` never omits a struct or a zero `time.Time`. Use `omitzero` [1.24], which older toolchains ignore
  silently.
- Invalid UTF-8 is replaced silently. Where exact bytes matter, check `utf8.Valid` on the raw body before decoding.
- Numbers in `any` become `float64` and ids above 2^53 change. `time.Time` accepts only RFC 3339.
- Never send the decoder's error text to clients: it names Go types.

## Money

- Integers in minor units or a decimal type, parsed from the string. `int64(f * 100)` loses a cent.
- Currencies have 0, 2, 3 or 4 decimals. Look the code up with `scale, ok :=` in the list you support and refuse an
  unknown one: a plain map lookup silently answers 0.

## Dates

- `AddDate(0, 1, 0)` from 31 January lands in March. Clamp to the last day, and compute each date from the
  original day, not from the previous result. Test two steps in a row across February.
- `t.Truncate(24 * time.Hour)` is not local midnight. Use `time.Date(y, m, d, 0, 0, 0, 0, loc)`, and for pure
  dates UTC. In zones that change the clock at midnight, 00:00 may not exist.
- Move by days with `AddDate(0, 0, n)`. `Add(24 * time.Hour)` shifts the hour when the clocks change, and dividing
  hours by 24 loses a day.
- A zone abbreviation (`MST` in the layout) that the local zone does not use gets offset 0 without an error. Ask
  for a numeric offset. `ParseInLocation` helps only with abbreviations of the zone you pass.
- Compare with `t.Equal`, not `==`. For map keys and comparisons after storing use `t.UTC().Round(0)`, truncated
  to the precision of the column.
- `LoadLocation` fails in scratch and other images without tzdata unless you `import _ "time/tzdata"`.
  `LoadLocation("")` is UTC, which hides a missing setting.

## CSV

- Strip a UTF-8 byte order mark before `csv.NewReader`, and set `Comma` for files with semicolons.
- A stray quote at the start of a field swallows the lines up to the next quote. There is no error if a comma or a
  line end follows that quote. If every line
  must be accounted for, treat a record that spans several lines as suspicious.
- Call `Flush` and then check `Error()`. With `ReuseRecord` clone what you keep.
- When you **write** a CSV that people open in a spreadsheet, a value that starts with `=`, `+`, `-`, `@`, a tab
  or a line break runs as a formula. Prefix it with `'`.
- `bufio.Scanner` stops at a line over 64 KB as if the file had ended. Check `scanner.Err()` and set `Buffer`.

## Files and paths

- Open paths from users with `os.OpenRoot(dir)` [1.24]. `filepath.Join` with a prefix check accepts
  `/srv/up-evil` and follows symlinks. `os.Root` refuses absolute symlinks, and does not stop device files, so
  check `Mode().IsRegular()`.
- `archive/zip` and `archive/tar` do not reject `../` names. Check with `filepath.IsLocal` or extract through
  `os.Root`, refuse symlinks, and limit the total **decompressed** size and the number of entries.
- Return the error of `Close` for a written file, and of `Flush` or `Close` for `bufio`, gzip and zip before it.
- Replace a file through `os.CreateTemp` in the same directory, `Sync`, `Close`, `Rename`. The mode is then
  0600: set it with `Chmod`. `os.WriteFile` leaves the mode of an existing file as it was.
- Two processes that append need `O_APPEND` or a lock.

## Uploads

- `http.MaxBytesReader` first, then `ParseMultipartForm`: its argument is only the memory limit, the rest goes to
  disk. `io.LimitReader` ends like a normal end of file, so read one byte more than allowed and compare.
- Choose the name and extension yourself, after decoding the file. `DetectContentType` looks only at the start.
- `image.DecodeConfig` first and refuse too many pixels, then `Seek` to the start before `Decode`.

## URLs and requests to user-supplied addresses

- `url.Parse` accepts almost anything. Require the scheme `http` or `https`, and compare `Hostname()` with an
  allow-list: `https://good.com@evil.com` goes to evil.com.
- Without an allow-list check the address in `net.Dialer.Control`, which sees the resolved IP on every redirect. Set
  `Transport.Proxy = nil`, or the check sees only the proxy. `IsGlobalUnicast` and `!IsPrivate` do not mean public:
  also deny the special ranges, such as 100.64.0.0/10, 0.0.0.0/8, 192.0.0.0/24, 198.18.0.0/15, 240.0.0.0/4,
  64:ff9b::/96 and 2002::/16. Call `Unmap()` before `Prefix.Contains`.
- `r.URL.Query()` drops malformed parts silently, so a filtered list becomes an unfiltered one. Use
  `url.ParseQuery(r.URL.RawQuery)` and answer 400.
- A `next` address must start with exactly one `/` and contain no backslash or control character.

## Secrets and HTML

- `bcrypt` refuses more than 72 **bytes**: check `len(pw)` and return a validation error.
- `crypto/rand.Text()` [1.24] makes tokens. `crypto/rand.Read` no longer returns an error from that version.
- `text/template` has the same API as `html/template` and escapes nothing. Render into a buffer first, or a failure
  sends status 200 and half a page.
