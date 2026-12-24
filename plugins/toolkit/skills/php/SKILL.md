---
name: php
description: PHP coding rules. Use when writing, changing, fixing or reviewing PHP code, including Symfony, Doctrine, PDO, PHPUnit and PHPStan work. Covers the mistakes that are easy to miss - version limits, payments and batches, locking, dates and money, uploads, tests, class design.
---

# PHP

These rules cover what usually goes wrong in otherwise good PHP code. They leave out what you do well
anyway.

Project instructions win over this file. Surrounding code decides naming, structure and formatting. It
does not excuse a new bug: the rules about failures, access, locking and money apply to every line you
write.

When reviewing, use the same rules as a checklist, report what the change breaks, and edit nothing unless
asked.

## Before writing

1. Read `composer.json`. The lowest PHP version it allows is the limit for syntax and functions, not
   the version installed on this machine. Check framework and library versions there and in
   `composer.lock` before you use their API.
2. Read a neighbouring class and its test.
3. Read the references whose row matches the task, and no others. A small change often needs none. Rows add
   up: a Symfony command that charges cards needs both `symfony.md` and `toolkit:side-effects`. Load a row that
   names a skill with the Skill tool.

| The task involves | Read |
| --- | --- |
| adding classes, moving logic between classes, choosing a structure or pattern; not a change inside one method | the `toolkit:design` skill, then `${CLAUDE_SKILL_DIR}/references/design.md` |
| parsing or validating input, arithmetic on money or dates, CSV, uploads, URLs and paths from users, sessions and cookies without a framework, webhook signatures, password hashing | `${CLAUDE_SKILL_DIR}/references/input.md` |
| payments, e-mails, calls to other services, scheduled jobs, loops where one item can fail | the `toolkit:side-effects` skill |
| endpoints, login, sessions, roles, tokens, personal data, webhooks, file downloads, shell commands | the `toolkit:security` skill |
| a migration, any other schema change, a backfill of existing rows | the `toolkit:migrations` skill |
| an HTTP call through PSR-18 or Guzzle | `${CLAUDE_SKILL_DIR}/references/remote-calls.md` |
| hand-written SQL, PDO, any transaction or lock, with Doctrine too | `${CLAUDE_SKILL_DIR}/references/database.md` |
| Doctrine entities, mappings, queries, `flush()` in a loop | `${CLAUDE_SKILL_DIR}/references/doctrine.md` |
| Symfony controllers, validation, commands, Messenger, HttpClient, services | `${CLAUDE_SKILL_DIR}/references/symfony.md` |
| a new test class, mocks, a PHPUnit upgrade, a PHPStan error that is hard to fix, setting up a tool | `${CLAUDE_SKILL_DIR}/references/testing.md` |
| a feature newer than the oldest PHP the project allows, `readonly` or property hooks, a deprecation, a PHP upgrade | `${CLAUDE_SKILL_DIR}/references/versions.md` |

## While writing

- **Propose the better solution.** Do it when it stays within the code the task changes anyway and alters no
  other signature. Otherwise recommend it in the summary, with its cost. Do not widen the task silently.
- **Check states with an allow-list.** Name the states that permit the action, so a state added later is
  refused. Use a backed enum for a new status, or when this change is the first to build rules on it and
  you know every stored value. Comparisons with the old string then fail silently, so find them.
- **Keep three failures apart**: bad input from the caller, unexpected data already stored, and a
  system that did not answer. The caller must be able to tell which one happened. A failed query is
  never "not found".
- **Keep the cause.** An exception that replaces another one, or a PHP warning, carries the original
  as `previous` or in its message.
- **Every new endpoint needs an access decision.** If it returns personal data or acts for a user id
  taken from the request, add the check. If the project has no scheme to follow, say so in the summary
  as an open question that blocks release.
- **Do not invent business limits.** A technical bound, such as the size of the column, is fine. A maximum
  quantity or price is a question for the user.
- **Share by type, not by utility.** Keep a helper private while one class uses it. When a second class needs
  it, move it next to the type it is about: parsing an amount belongs to `Money`.
- **One source of time.** If the project has a clock, use it for every "now", validation included.
- **Declare what you import.** Every package and `ext-*` the new code uses directly is in `composer.json`.
- **A new table or column comes with a migration**, the way the project does them.

## Before finishing

1. Run the project's own scripts for tests, static analysis and code style. Check that they ran the tests
   you added. If not, move the tests to where the configuration expects them, or add the missing
   configuration.
2. Execute the new code path and one failure of it. A test that reaches the changed lines counts,
   `php -l` does not. Never run it against live services or a shared database.
3. Fix findings in the code. Do not lower a level or extend a baseline. An ignore is the last resort: with
   an identifier and a reason, and named in the summary.
4. Leave no files the project does not track: `vendor/`, caches, a `composer.lock` where there was none. If
   the lock file is tracked and you changed `composer.json`, update it for that package only, resolved for
   the oldest PHP the project allows.
5. In the summary, name what you did not run and the assumptions you made, such as the unit of an amount.
