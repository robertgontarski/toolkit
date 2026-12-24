# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `jira`, a separate plugin for Jira Server and Data Center, installed with `/plugin install jira@robertgontarski`.
  Claude can read and search issues, and create, edit, assign and comment on them, change their status, move them to a
  sprint and log time. You see what will change and allow every write. It needs Python 3.9 or newer and does not
  support Jira Cloud.
- `confluence`, a separate plugin for Confluence Server and Data Center, installed with
  `/plugin install confluence@robertgontarski`. Claude can read and search pages, and create, update and comment on
  them. You see a preview of every new or changed page and allow every write. An update can change only a part of a
  page, and is refused when it would remove macros or when somebody changed the page in the meantime. It needs
  Python 3.9 or newer and does not support Confluence Cloud.
- `/toolkit:write-tests [path, behaviour or bug]`, a skill that writes or extends tests for the code you name, or for the
  current change, in the style of your project. It leaves production code alone and reports the bugs the tests find,
  with file and line. It tries the tests on deliberately broken code in a temporary copy, so that you know they can fail.
- `/toolkit:agents-md`, a skill that creates or updates the instructions a project gives to coding agents. It writes a
  short `AGENTS.md` for all tools and a `CLAUDE.md` that imports it. In existing files it proposes corrections and cuts
  separately, asks once before it changes them, and keeps the rules of your team word for word.
- `/toolkit:explain <path, module or flow>`, an overview of a part of the code, or of a whole repository, for someone who is
  about to change it: what it is responsible for, one real path through the code, who uses it, where its state lives, what
  its tests cover and what breaks easily. Statements point to the file and line they come from. Claude may also load it on
  its own when you ask for an overview, but not for a question about one function.
- `/toolkit:pr-review [number, URL or branch]`, a skill that reviews a pull request on GitHub, a merge request on GitLab, a
  branch, or your local change with its new files. It compares the change with what its description, ticket or plan
  promises, says whether it can be merged, and lists numbered findings that it has verified first. Your branch and files
  stay as they are, and nothing is posted unless you ask for a comment and have seen its text. For only a bug hunt, the
  built-in `/code-review` is still the right tool.
- `/toolkit:submit`, a skill that commits finished work, pushes the branch and opens or updates its pull request on GitHub
  or merge request on GitLab. It shows the files, commit messages, target and description in one message and does
  nothing until you approve it, unless you tell it not to ask.
- A git guard, the plugin's first hook. It refuses a force push without `--force-with-lease`, and asks you before Claude
  pushes to a protected branch, throws away uncommitted work, skips git hooks with `--no-verify`, or commits something
  that looks like a secret. It needs Python 3.9 or later. `TOOLKIT_PROTECTED_BRANCHES` sets the protected branches and
  `TOOLKIT_HOOKS_OFF=git` switches it off.
- `/toolkit:migrations`, a skill with rules for changing the schema of a database that is in use, in any language: how to
  split a change over several releases so that old and new code can run side by side, how to avoid blocking a busy table,
  how to fill existing rows, and what a rollback can and cannot restore. The parts about PostgreSQL and MySQL are read only
  when needed. Claude loads the skill on its own when a task changes a schema.
- `/toolkit:security`, a skill with rules for code that decides who may do what, or that handles secrets and untrusted
  content, in any language. Claude loads it on its own for work on users' data, sign-in, roles, tokens, share links,
  webhooks, exports or shell commands. It focuses on what is easy to miss, such as access that cannot be withdrawn, limits
  that lock the owner out, and merged data that becomes visible to the wrong people. It does not scan a branch for
  vulnerabilities, use the built-in `/security-review` for that.
- `/toolkit:doctor`, a skill that checks whether the plugin works on your machine and in the current project: Python, git, the
  login of `gh` or `glab`, the version of Claude Code, a second copy of the plugin, hooks that are switched off or do not run,
  and an `AGENTS.md` that Claude skips. It gives the exact fix for each gap and changes nothing.
- `toolkit:reviewer`, an agent that compares a finished change with the plan or request behind it, or checks a plan before
  the work starts. It does not know your conversation and changes nothing. It reports missing parts, changes nobody asked
  for, weakened checks and code that nothing reaches, each with file and line. `/toolkit:develop`, `/toolkit:plan` and
  `/toolkit:pr-review` use it, and you can ask for it by name.
- `/toolkit:plan <task>`, a skill that writes an implementation plan to `docs/plans/` for a later session, another worktree
  or an unattended run. The plan names the goal, what a tester can check, what stays out, and steps with their files and
  a command that proves each one. Claude asks you only what the code does not settle, writes down the rest as
  assumptions, and changes no code. The built-in `/plan` stays the quicker way when Claude should start right after it.
- `/toolkit:develop <plan> --loop`, which works through a plan file without stopping between the steps. A hook sends Claude
  on when it ends its turn too early. The loop ends when the reviewer approves the work, and earlier when a step needs a
  person, a check keeps failing, or nothing moves forward. Esc pauses it, it never starts on a protected branch, and
  `TOOLKIT_HOOKS_OFF=loop` switches it off. It needs Python 3.9 or later and Claude Code 2.1.335 or later.
- `/toolkit:develop <plan> --flow` works through a plan file that is too large for one conversation. A workflow,
  `toolkit:develop-flow`, gives every step to an agent of its own and runs the checks of the step before the next one
  starts. It stops when a step needs your decision or when a check still fails after one repair, and keeps the steps that
  are finished. It costs more than doing a small plan in one conversation. In auto mode Claude Code asks only before your
  first workflow. Outside of it, allow `Workflow(toolkit:develop-flow)` to start it without a question.

### Changed
- `/toolkit:develop` accepts a plan file. It does the steps in order and ticks each one after its checks have passed, so
  a later session can continue where the work stopped. It stops before a step that needs a person, and asks before it
  departs from the plan. A plan in another format, such as a SPEC.md, is rewritten to `docs/plans/` first. On the main
  branch it creates a new branch for the plan.
- `/toolkit:develop` lets the `toolkit:reviewer` agent compare a finished plan, or a change of more than about 500 lines,
  with what was asked for. It fixes the blockers, asks for at most two reviews, and reports what is still open.
- `/toolkit:develop` and `toolkit:developer` write tests as part of a change, look for the place that will lead to the new
  code before they write it, and stop when a check can pass only if it is weakened. They undo their own edits without git
  commands that would also remove your uncommitted work.
- `/toolkit:side-effects` asks Claude not to guess the shape of another service's request, response or event. When no
  schema, code or recorded response shows it, Claude asks you or marks the guess in the code with
  `UNCONFIRMED-CONTRACT`. New jobs and integrations record their outcome, without ids or URLs as metric labels, and a
  workaround for another service's fault names its ticket or is listed in the summary. A queued e-mail no longer carries
  a reset or invitation token, the job creates it when it sends the message. In a queue shared by customers, Claude limits
  how many jobs one of them can run at a time.
- `/toolkit:php` covers what PHP makes easy to miss in paths from users, in sessions and cookies, and in webhook
  signatures, such as the session cookie that has no `HttpOnly` before PHP 8.6.
- The Go, Java and TypeScript skills tell Claude to break code only in a copy of the project, not in your files, when it
  checks that a test can fail. `/toolkit:java` also warns that by default an `ALTER` on MySQL waits up to a year for its
  lock, and `/toolkit:typescript` uses the rules of `/toolkit:migrations` for schema changes.
- `/toolkit:typescript` knows the position classes that Tailwind 4.2 deprecated.
- The README of the `toolkit` plugin says what the plugin does, how to install it and what it needs.
- The language skills load `/toolkit:security` and `/toolkit:migrations` when a task needs them.

## [0.3.1] - 2026-12-24

### Changed
- `/toolkit:side-effects` prevents more payments and messages from being sent twice or lost: a failed retry no longer
  counts as proof that the first attempt failed, a server error counts as an unknown outcome, and a repeated request
  keeps the content saved with its key. It also
  covers open charges of cancelled subscriptions, messages that are no longer true when they are sent, and asks for
  less code where a failure does little harm.

## [0.3.0] - 2026-12-24

### Added
- `/toolkit:java`, a skill with rules for writing Java, including Spring Boot, JPA and Hibernate. Claude loads it on its
  own when it works on Java code, and reads the parts about JSON, threads, HTTP, Spring, databases, tests, Java and Spring
  Boot versions and other topics only when the task needs them. It does not cover Kotlin or Android.
- `/toolkit:typescript`, a skill with rules for writing TypeScript and JavaScript, on the server and in the browser.
  Claude loads it on its own when it works on such code, and reads the parts about types, promises, HTTP, Express,
  Fastify and NestJS, databases, Prisma and other ORMs, React, Next.js, forms and accessibility, tests, Node versions
  and packages only when the task needs them.

## [0.2.1] - 2026-12-24

### Changed
- `/toolkit:develop` works in your conversation by default and starts `toolkit:developer` agents only when the work
  does not fit in it or when you ask for them. For the same change in very many files it reads examples instead of
  every file, before and after the agents work.

## [0.2.0] - 2026-12-24

### Added
- `/toolkit:go`, a skill with rules for writing Go. Claude loads it on its own when it works on Go code, and
  reads the parts about goroutines, HTTP, databases, pgx, GORM, frameworks, tests, Go versions and other topics
  only when the task needs them.
- `/toolkit:design`, a skill with design rules for any language: where logic belongs, types, names and which
  pattern fits a problem. They were part of `/toolkit:php` before.
- `/toolkit:side-effects`, a skill with rules for payments, messages, calls to other services and scheduled jobs in
  any language. They were part of `/toolkit:php` before, and now also cover keys that the provider forgets, payments
  with an unknown outcome, and telling one refused item from an outage.

### Changed
- `/toolkit:php` loads the two shared skills when the task needs them and keeps only what is specific to PHP.

## [0.1.0] - 2026-12-24

### Added
- Plugin skeleton and a marketplace manifest, so the plugin can be installed with
  `/plugin install toolkit@robertgontarski`.
- `/toolkit:php`, a skill with rules for writing PHP. Claude loads it on its own when it works on PHP
  code, and reads the parts about class design, databases, Doctrine, Symfony, tests and other topics only
  when the task needs them.
- `/toolkit:develop`, a skill that takes a code change from start to finish: it detects the stack, plans,
  implements, verifies and summarises. Claude may propose it for a larger change, but it runs only when you
  call it or agree, and does not commit unless you ask.
- `toolkit:developer`, an agent that `/toolkit:develop` uses for large, independent parts in several languages
  and for long, repetitive work such as the same change in many files.

[Unreleased]: https://github.com/robertgontarski/toolkit/compare/v0.3.1...HEAD
[0.3.1]: https://github.com/robertgontarski/toolkit/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/robertgontarski/toolkit/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/robertgontarski/toolkit/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/robertgontarski/toolkit/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/robertgontarski/toolkit/releases/tag/v0.1.0
