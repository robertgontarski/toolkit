# /toolkit:php

`/toolkit:php` holds rules for PHP, focused on the mistakes that are easy to miss in otherwise good code.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:php` |
| Loads by itself | Yes, when you write, change, fix or review PHP code |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/php/SKILL.md) and its `references/` |

## When to use it

Use it for PHP code, also with Symfony, Doctrine, PDO, PHPUnit and PHPStan.

It leaves out what Claude does well anyway, so it is no introduction to PHP. A review uses the same rules as a checklist
and edits nothing unless you ask.

## The rules

Your project instructions and your own skills win over this skill. With `Replaces toolkit:php.` in a skill of yours, this
one is not used. Without that sentence both are used, and yours wins where they differ, see
[add to or replace a language skill](https://robertgontarski.github.io/toolkit/guides/own-skills/#add-to-or-replace-a-language-skill).

The surrounding code decides naming, structure and formatting. It does not excuse a new bug.

### Before writing

- Claude reads `composer.json`, because the lowest PHP version it allows limits the syntax and functions, not the version
  on your machine.
- It reads a neighbouring class and its test, because the surrounding code decides naming and structure.

### While writing

- A better solution is proposed with what it gives and costs and built only after your yes, because how far a task
  reaches is your decision.
- A comment gives only a reason that the code cannot show and is corrected when the change makes it untrue, because a
  comment that retells the code says nothing and goes stale.
- Every new file starts with `declare(strict_types=1)` unless the project decided against it, so that a wrong type fails
  instead of being converted.
- States are checked with an allow-list, so that a state added later is refused, and a new backed enum comes with a
  search for comparisons with the old string, because those then fail silently.
- Bad input, unexpected stored data and a system that did not answer stay three different failures, because the caller
  has to know which one happened.
- A replaced exception keeps its cause, so that what really failed is not lost.
- An error is logged or passed on, not both, so that one failure does not show twice.
- Clients get only messages that Claude wrote, because the text of an exception shows what is inside.
- Every new endpoint gets an access decision, because an id taken from the request can belong to somebody else.
- No business limit is invented, such as a maximum price, because that is a decision about your business.
- A helper used by a second class moves next to the type it is about, so that the rules of a value are found in one
  place.
- One clock gives every "now", so that validation and the rest of the code agree on the time.
- Every package and `ext-*` used directly is declared in `composer.json`, or the code breaks when another package stops
  bringing it.
- A new table or column comes with a migration, so that every environment gets it.

### Before finishing

- The project's scripts for tests, analysis and style are run, and Claude checks that they ran the new tests, because a
  test outside the configuration never runs.
- The new code path and one failure of it are executed, never against live services or a shared database, because `php -l`
  checks only the syntax.
- A finding is fixed in the code, no level is lowered and no baseline extended, and an ignore with an identifier is the
  last resort, because a suppression only hides it.
- No files stay that the project does not track, and a tracked `composer.lock` is updated for the one package, so that
  the change holds only what it needs.
- The summary names what was not run and what was assumed, such as the unit of an amount, so that you can check it.

## Details it reads when needed

Claude reads only the files whose subject the task touches, and a small change often needs none.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`design.md`](../../plugins/toolkit/skills/php/references/design.md) | how the design rules look in PHP, with examples | new classes, moved logic, a structure or a pattern |
| [`input.md`](../../plugins/toolkit/skills/php/references/input.md) | numbers, money, dates, CSV, uploads, paths, sessions, signatures, passwords | parsing or validating input, money, dates, files or values of users |
| [`remote-calls.md`](../../plugins/toolkit/skills/php/references/remote-calls.md) | timeouts and errors of PSR-18 and Guzzle | an HTTP call through PSR-18 or Guzzle |
| [`database.md`](../../plugins/toolkit/skills/php/references/database.md) | queries, PDO, transactions and locks | hand-written SQL, PDO, any transaction or lock |
| [`doctrine.md`](../../plugins/toolkit/skills/php/references/doctrine.md) | entities, queries, locks, batches, what ORM 3 removed | Doctrine |
| [`symfony.md`](../../plugins/toolkit/skills/php/references/symfony.md) | controllers, validation, commands, HttpClient, Messenger, services | Symfony |
| [`testing.md`](../../plugins/toolkit/skills/php/references/testing.md) | what to test, PHPUnit, PHPStan, PHP-CS-Fixer | a new test class, mocks, a PHPUnit upgrade, a hard PHPStan error |
| [`versions.md`](../../plugins/toolkit/skills/php/references/versions.md) | what needs which version, traps, deprecations | a feature newer than the oldest allowed PHP, a deprecation, an upgrade |

It also loads other skills: [`/toolkit:design`](design.md) before `design.md`,
[`/toolkit:side-effects`](side-effects.md) for payments, calls to other services and jobs,
[`/toolkit:security`](security.md) for endpoints, sign-in, tokens and personal data, and
[`/toolkit:migrations`](migrations.md) for a schema change.

## What it asks

- A yes before a better solution is built.
- A business limit, such as a maximum quantity, when the task needs one.
- An endpoint without an access scheme to follow is not a dialog: the summary names it as an open question that blocks
  the release.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes or reviews.

## Example

```text
Add a Symfony command that charges the due subscriptions
```

Claude reads `composer.json`, reads the file on Symfony and loads `/toolkit:side-effects` before it writes.

## Limits

- Frameworks and libraries are covered only where the files name them.
- What lives in SQL or in a lock is not proven without a test on the real database.

## Related

- [`/toolkit:design`](design.md), [`/toolkit:side-effects`](side-effects.md), [`/toolkit:security`](security.md) and
  [`/toolkit:migrations`](migrations.md) hold what comes on top.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md), [`/toolkit:write-tests`](write-tests.md),
  [`toolkit:developer`](../agents/developer.md) and the reviewing agents load the skill for the language they work on.
- [Which rules apply](../how-it-works/rules.md).
