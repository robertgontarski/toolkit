# Money, dates, text, files, URLs

For JSON read `json.md`.

## Numbers and money

- Limit the length of numeric text **before** parsing, then bound `Math.abs((long) d.scale())` and `d.precision()`.
  `setScale` on `1e10000000` takes seconds, `toPlainString` builds 10 MB of text, and a million digits parse for seconds.
- Compare amounts with `compareTo`. `equals`, `hashCode`, map keys and `distinct()` see `1.0` and `1.00` as different.
- `divide(x)` throws on an endless result, and `divide(x, mode)` keeps the scale of the dividend. Pass a scale and a
  mode for a final amount, a `MathContext` for an intermediate rate.
- Display money with `setScale(digits, mode).toPlainString()`. `stripTrailingZeros` turns 12.50 into 12.5 and 100
  into 1E+2. `String.format` rounds half up, `DecimalFormat` half to even, so round once yourself.
- Take the digits from the currency, not a constant 2. `getDefaultFractionDigits` is -1 for some codes, and
  `Currency` also knows withdrawn currencies: keep your own list of accepted ones.
- `Double.parseDouble` accepts `NaN`, `1d` and hex, and gives `Infinity` for `1e400`. `NaN` passes
  `d < min || d > max`.
- `30 * 24 * 60 * 60 * 1000` overflows before it becomes a `long`. For counts and amounts use `Math.addExact`,
  `multiplyExact` and `toIntExact`. `IntStream.sum` wraps silently.
- `NumberFormat.parse` stops at the first bad character and accepts misplaced grouping: German `1.50` gives 150. For
  machine input use `new BigDecimal(text)`.

## Dates

- For recurring dates compute `anchor.plusMonths(n)` from the original day. Adding a month to the previous result turns
  31 into 28 for ever.
- Custom patterns for user input: `uuuu` with `ResolverStyle.STRICT`. The default turns 31/02 into 28 February, and
  `yyyy` with `STRICT` rejects everything. `YYYY` is the week-based year, `DD` the day of the year.
- A day is `date.atStartOfDay(zone)` up to, not including, `date.plusDays(1).atStartOfDay(zone)`. Never `LocalTime.MAX`:
  the database may round it into the next day.
- Count calendar days with `ChronoUnit.DAYS` between two `LocalDate`s in the same zone. On `ZonedDateTime` 23:00 to
  01:00 is 0.
- `atZone` silently moves a time that does not exist when clocks change, and takes the earlier one of two. Where it
  matters check `zone.getRules().getValidOffsets(ldt)`. Recompute a daily time from the local time each day.
- Truncate an `Instant` to the precision of the column, usually `ChronoUnit.MICROS`, **before** you store it. The
  database rounds, so memory and row differ, on some machines only.
- Compare `OffsetDateTime` with `isEqual`. `equals` also compares the offset.

## Text

- `toLowerCase`, `toUpperCase` and `String.format` follow the locale of the host. For keys, SQL, CSV and URLs pass
  `Locale.ROOT`. `"...".formatted()` cannot take one.
- Text from `ofLocalizedTime` contains U+202F on newer JDKs. For exchange use an explicit pattern with an explicit
  locale: `Locale.ENGLISH` if it has names of days or months.
- `new String(bytes, UTF_8)` and `InputStreamReader` replace invalid bytes silently. `Files.readString` rejects them.
- On a Java 17 runtime the default charset follows the host. Pass one everywhere.
- Validate with `matches()`. `find()` with `^...$` accepts a trailing line break. Limit the length first: nested
  repeats can still take for ever.
- `replaceAll` treats `$` and `\` in the replacement as special. Use `replace` for user text.
- `split(",")` drops trailing empty fields. Use `split(",", -1)`, or a CSV library for real CSV.
- Remove a leading U+FEFF yourself from decoded text such as CSV. `strip()` does not. Jackson skips it in bytes, not in a
  `String`.
- When you **write** a CSV that people open in a spreadsheet, a value that starts with `=`, `+`, `-`, `@`, a tab or a line
  break runs as a formula. Prefix text with `'`, and leave real numbers alone.

## Files and archives

- Close `Files.lines`, `list` and `walk` with try-with-resources, also when the stream was read to the end.
- `PrintWriter` hides write errors. Use `Files.newBufferedWriter`.
- Passing any `OpenOption` replaces the defaults: `CREATE` alone leaves the old tail of a longer file. Pass `CREATE` and
  `TRUNCATE_EXISTING`, or nothing.
- Replace a file through a temporary file in the **same directory** and `ATOMIC_MOVE`. `createTempFile` sets owner-only
  permissions: set the ones you need. Call `FileChannel.force(true)` first if you delete the source afterwards.
- Paths from users: `base = dir.toRealPath()`, then `base.resolve(name).normalize().startsWith(base)` on `Path` objects,
  and refuse the base itself. If users can create links, check `toRealPath()` of the target too.
- For archives check each name the same way, but skip an entry such as `./` that is the base itself: common tools write it.
  Count the bytes you really read per entry and in total, and limit the
  number of entries. `ZipEntry.getSize()` is -1 or a claim of the sender.
- `InputStream.read(buffer)` may return less than asked. Use `readNBytes`.

## URLs, XML, secrets

- Check the parsed `URI`: scheme `http` or `https` and a non-null `getHost()`. `base.resolve("//evil.com/x")` replaces
  the host.
- For addresses from users prefer an allow-list of hosts. Otherwise check every resolved address, also `fc00::/7` and
  `100.64.0.0/10`, for which `isSiteLocalAddress` is false, connect to the address you checked, and refuse redirects.
  From Boot 4.1.3 `InetAddressFilter` helps with this, see `http.md`.
- XML from outside: `disallow-doctype-decl` on `DocumentBuilderFactory` and `SAXParserFactory`, `SUPPORT_DTD` false on
  `XMLInputFactory`, `ACCESS_EXTERNAL_DTD` and `ACCESS_EXTERNAL_STYLESHEET` set to `""` on `TransformerFactory`. All are
  open by default.
- BCrypt takes 72 UTF-8 **bytes**. `@Size(max = 72)` counts characters, and current Spring Security throws on longer input.
- `SecureRandom` for tokens, `MessageDigest.isEqual` to compare them.
