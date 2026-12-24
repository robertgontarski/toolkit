# PHP versions

PHPStan checks the version limit when `phpVersion` is set to the lowest version the project allows.

## What needs which version

| From | Available |
| --- | --- |
| 8.1 | enums, `readonly` properties, `new` in initializers, first-class callables `f(...)` |
| 8.2 | `readonly` classes |
| 8.3 | typed class constants, `#[\Override]` on methods, `json_validate()`, `C::{$name}` |
| 8.4 | property hooks, `public private(set)`, `new Foo()->bar()` without parentheses, `array_find()`, `array_any()`, `array_all()`, `BcMath\Number`, `bcround()`, native lazy objects |
| 8.5 | the pipe operator, `clone($obj, ['x' => 1])`, `array_first()`, `array_last()`, `#[\NoDiscard]`, `#[\Override]` on properties, first-class callables in constant expressions |
| 8.6 | partial application `f(?, 1)`, `clamp()`, `SortDirection`, `Time\Duration`, defaults on `readonly` properties, `#[\Override]` on constants |

An attribute whose class does not exist yet is ignored by an older PHP. A new target for an existing
attribute is a fatal error: `#[\Override]` on a property breaks 8.3 and 8.4.

## Traps

- **Changing a `readonly` object.** 8.1 and 8.2: build a new instance. 8.3 and 8.4: assign inside
  `__clone()` or build a new instance. 8.5: `clone($this, ['x' => $x])`, only from inside the class
  unless the property is `public(set)`.
- A `readonly` class can be extended only by a `readonly` class, and all its properties need a type.
- A `readonly` property cannot be passed by reference: `preg_match($p, $s, $this->matches)` throws. Use a
  local variable.
- Property hooks do not work on `readonly` properties. Use `public private(set)` with the hook.
  `private(set)` also makes the property final.
- `array_find()` returns `null` both for "no match" and for a matching `null`.
- `json_validate()` before `json_decode()` parses twice. Decode with `JSON_THROW_ON_ERROR` instead.
- In a pipe, wrap an arrow function in parentheses: `$x |> (fn ($v) => $v + 1)`.
- `(void) f()` to silence `#[\NoDiscard]` is a syntax error before 8.5.
- `strict_types` covers calls made **from** the file that declares it. A caller without it still has its
  arguments converted.

## Deprecations

| Since | Write | Instead of |
| --- | --- | --- |
| 8.2 | a declared property | a dynamic property |
| 8.4 | `?Foo $a = null` | `Foo $a = null` |
| 8.4 | `fgetcsv($h, escape: '')`, same for `fputcsv()` and `str_getcsv()` | the default escape argument |
| 8.5 | `(int)`, `(bool)`, `(float)` | `(integer)`, `(boolean)`, `(double)` |
| 8.5 | nothing, they have no effect | `curl_close()`, `finfo_close()`, `imagedestroy()`, `setAccessible()` |
| 8.5 | `Pdo\Mysql::ATTR_*` (exists from 8.4) | `PDO::MYSQL_ATTR_*` |
| 8.5 | `''` or a check for `null` | `null` as an array key |
| 8.6 | `is_int()`, `is_float()`, `floatval()` | `is_integer()`, `is_double()`, `doubleval()` |
| 8.6 | `spl_object_id()` | `spl_object_hash()` |
| 8.6 | a return after the `try` | `return` inside `finally` |
