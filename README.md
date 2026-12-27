# toolkit

![toolkit: a Claude Code plugin for testing, development and everyday engineering work](assets/banner.png)

[![CI](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml)
[![Latest version](https://img.shields.io/github/v/release/robertgontarski/toolkit?label=latest&color=blue)](https://github.com/robertgontarski/toolkit/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Claude Code](https://code.claude.com/docs) plugins for testing, development and everyday engineering
work.

| Plugin | What it is for |
| --- | --- |
| `toolkit` | Planning, writing, testing, reviewing and submitting code changes, with rules for Go, Java, PHP and TypeScript. Start with this one. |
| `jira` | Optional: reading and updating issues in Jira Server and Data Center. |
| `confluence` | Optional: reading and updating pages in Confluence Server and Data Center. |

> **Status: early development.** The repository, the release process and the documentation are in
> place, and components are still being added. [Components](#components) lists everything that exists today.

## Contents

- [Installation](#installation)
- [Updating and removing](#updating-and-removing)
- [From a task to a pull request](#from-a-task-to-a-pull-request)
- [Components](#components)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Versioning and releases](#versioning-and-releases)
- [License](#license)

## Installation

You need [Claude Code](https://code.claude.com/docs/en/setup) and git. The `toolkit` plugin needs Claude Code 2.1.335 or
later: in an older version Esc does not pause a [loop](#loop). Its [hooks](#hooks), the check of plan files, the
search for secrets in `/toolkit:submit` and the optional plugins need Python 3.9 or later as `python3`. In a Claude Code
session, run:

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit@robertgontarski
```

Add the optional plugins you need in the same way, for example `/plugin install jira@robertgontarski`.
Their skills have the same prefix, such as `/toolkit:jira`, and are there only when you install the plugin.

The same from a shell:

```bash
claude plugin marketplace add robertgontarski/toolkit
claude plugin install toolkit@robertgontarski
```

To share the plugin with everyone who works on a project, install it at project scope. This records
it in the project's `.claude/settings.json`:

```bash
claude plugin install toolkit@robertgontarski --scope project
```

## Updating and removing

```bash
claude plugin marketplace update robertgontarski   # fetch the list of versions
claude plugin update toolkit@robertgontarski       # install the newest one
claude plugin uninstall toolkit@robertgontarski
```

Restart Claude Code after an update. What changed is in the [changelog](CHANGELOG.md).

## From a task to a pull request

Four skills cover the way from a task to a pull request. Each also works alone, and Claude loads them when you ask for
that work in your own words. For a typo or an edit you dictate none of them is needed.

| Step | What you get | Where it stops and asks you |
| --- | --- | --- |
| `/toolkit:plan <task>` | A plan in `docs/plans/` with steps and the command that proves each one. Two independent reviewers judge every version of it. | open questions, the goal before anything is planned, findings that are left, how to go on |
| `/toolkit:develop <task or plan file>` | The change with its tests, checked, judged by an independent reviewer and summarised. Never committed. | before the first edit, the way of working, the branch, every decision on the way, a check that stays red, findings that are left |
| `/toolkit:pr-review` | Numbered and verified findings from four to six specialist reviewers about your local change, a branch or a pull request. | what to review when that is open, running foreign code, how to go on, the text of a comment |
| `/toolkit:submit` | Commits, a pushed branch and a pull request. | the commit with its message, the push, and the pull request with its text, each on its own |

Questions come as a dialog in the language of your conversation, as a rule with a recommended answer and with "talk it
through" as the last one. What a hook asks itself is in English. A plan never starts by itself: read it, then call
`/toolkit:develop` with it. The [hooks](#hooks) hold the most important of these stops also when no skill is loaded:
every `git commit`, `git push` and pull request waits for your yes to exactly that text.

With a plan file `/toolkit:develop` asks how to work:

- **In the conversation**, step by step.
- **An agent for each step**, in the same conversation. You see one line per step.
- **`--loop`** also gives every step to a fresh agent, and goes on by itself: your conversation checks and ticks each
  step, and a hook sends Claude on when it stops between two of them. Use it for a plan with several steps that you do not
  want to watch. Each agent reads the code again, so a small plan costs more this way than in the conversation. You can
  ask for the loop without agents.
- **`--flow`** runs the agents and the checks in a workflow, outside of your conversation. Use it only for a plan with
  so many steps that leading the agents one by one would fill your conversation.

The last two stop when a step needs a person or a check keeps failing. For a decision the loop asks you in a dialog, and
the workflow stops.

## Components

### Skills

Claude loads a skill on its own when the task matches, and you can also call it by name.

| Skill | What it does |
| --- | --- |
| `/toolkit:develop <task or plan file>` | Carries out a feature, a bug fix, a refactoring, a migration or a dependency update. It shows what it will change and asks before the first edit. Each kind of work has its own rules: a bug gets a failing test and a written cause before the fix, a refactoring gets tests before the first change, a dependency gets its release notes and an audit before the installation, and what users see follows the design the task names. With a plan file it does the steps in order, ticks each one when its checks pass, stops before a step that needs a person, asks whether to put the files back when a begun step is dropped, and continues from the first open step in a later session. At the end `toolkit:reviewer` judges every change, whatever its size. It never commits. |
| `/toolkit:adr <decision>` | Writes down one architecture decision with its reasons, the options that lost and what it costs, in the folder, format and language your project uses. Only when you ask for it. It says so when a decision does not need a record, asks for what it does not know, and shows the whole text before it saves. An existing record is never rewritten: a changed decision gets a new one. |
| `/toolkit:agents-md [what to add or correct]` | Creates or updates the project's instructions for coding agents: a short `AGENTS.md` that every tool can read, and a `CLAUDE.md` that imports it. It writes only what the code does not show, runs the safe commands it lists, and shows you the text before it writes. Rules of your team stay word for word. |
| `/toolkit:decide <decision>` | Helps you choose between two or more real options. You name your goals and limits, then what speaks for and against each option, and only then it answers: your points one by one, what you did not mention, and all options against the same criteria. It recommends one only when that follows from your priorities, and otherwise names the fact that would settle it. You can also ask for the finished comparison at once. It changes nothing. |
| `/toolkit:design` | Design rules for any language: where logic belongs, layers, types, names, and which pattern fits which problem. |
| `/toolkit:doctor` | Checks whether the plugin works on your machine and in this project, and gives the exact fix for each gap: Python for the hooks, git, the login of `gh` or `glab`, the version of Claude Code, whether the hooks really run, and instruction files that Claude does not load. It changes nothing. For Claude Code itself use the built-in `/doctor`. |
| `/toolkit:explain <target>` | Explains a module, a flow or a whole repository to someone who is about to change it: responsibility, one real path through the code, callers, state, tests and pitfalls, with the file and line behind each statement. It writes a file only when you ask. |
| `/toolkit:go` | Rules for writing Go, focused on mistakes that are easy to miss: what the `go` line in `go.mod` controls, errors, goroutines and shutdown, HTTP servers and clients, transactions, JSON, dates and money, tests. Details for each topic, such as pgx, GORM or gin, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:java` | Rules for writing Java, focused on mistakes that are easy to miss: the Java release a project allows, what Spring Boot 4 and Jackson 3 changed, transactions and proxies, locking, threads and shutdown, money and dates, tests. Details for each topic, such as Spring Security, Hibernate or Maven, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:migrations` | Rules for changing the schema of a database that is in use, in any language: the order of releases while old and new code run side by side, locks on busy tables, filling existing rows, and rollback. It shows the shape of the change and asks before it writes the first file. Details for PostgreSQL and MySQL are in separate files that Claude reads only when the task needs them. |
| `/toolkit:php` | Rules for writing PHP, focused on mistakes that are easy to miss: PHP version limits, locking, dates and money, uploads, tests. Details for each topic, such as Doctrine or Symfony, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:plan <task>` | Writes an implementation plan to `docs/plans/` that a later session, another worktree or an unattended run can carry out without your conversation. It asks what changes the result, shows goal, scope and acceptance criteria and plans only after your yes. Then it writes steps with their files and the command that proves each one, and has two reviewers judge the plan, again after every change. It changes no code. At the end you change it, leave it saved or talk it through, and start the work yourself. Use it also when the work starts right afterwards: the built-in `/plan` is quicker, but has neither your approval of the goal nor the reviewers. |
| `/toolkit:pr-review [number, URL or branch]` | Reviews a pull request, merge request, branch or your local change, new files included: does it do what its description, ticket or plan promises, and can it be merged. Reviewers for code, security, performance and documentation work at the same time, and for accessibility and translation when users see the change. It reads the version under review without switching your branch, verifies each finding and numbers the list. It changes nothing, and asks before it repairs a finding or posts a comment. For only a bug hunt use the built-in `/code-review`. |
| `/toolkit:recap [what matters most]` | Writes down what the session was about: goal, decisions, what is done and open, and the next step. If you save it, a new session after `/clear` in the same repository is pointed to it for 24 hours, unless the hook `history` is off. |
| `/toolkit:security` | Rules for code that decides who may do what, or that handles secrets and untrusted content, in any language: access to objects, sign-in and sessions, roles, tokens and links, commands, templates and uploads from users. For writing and reviewing a change; to scan a branch for vulnerabilities use the built-in `/security-review`. |
| `/toolkit:side-effects` | Rules for work that cannot be undone or can fail halfway, in any language: payments, e-mails, calls to other services, queues and scheduled jobs. |
| `/toolkit:submit [what]` | Commits finished work, pushes the branch and opens or updates its pull request on GitHub (`gh`) or merge request on GitLab (`glab`). It asks about each of the three separately, with the exact text in the question, or above it when it is too long for a dialog. It takes only the files of this work, looks for secrets, leftovers and conflicts, and adds no line that credits an AI. It does not merge or review. |
| `/toolkit:typescript` | Rules for writing TypeScript and JavaScript, on the server and in the browser, focused on mistakes that are easy to miss: changed defaults of new versions, types that nobody checks, promises and shutdown, HTTP, transactions, dates and money, forms and accessibility, tests. Details for each topic, such as React, Next.js, Fastify or Prisma, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:write-tests [path, behaviour or bug]` | Writes or extends tests for the code you name, or for the current change, in the style of your project. It shows the list of behaviours before it writes. It does not change production code: when a test shows a bug, it leaves the test failing and reports the file and line. It breaks the code in a temporary copy to check that the tests can fail, and has the result judged by `toolkit:reviewer`. |

### Agents

The agents see only what they are given, not your conversation, and the reviewers change nothing. You can also ask for
one by name.

| Agent | What it does |
| --- | --- |
| `toolkit:developer` | Implements one part of a larger change, or one step of a plan file, using the skill for its language, and reports what it changed and checked. It hands a decision back instead of making it. |
| `toolkit:check-runner` | Runs the check commands of a step in `/toolkit:develop --flow` and reports their exit codes and last lines. Its only tool is Bash, and it repairs nothing. |
| `toolkit:plan-repo-reviewer` | Judges a plan against the repository: do its paths, commands, order and attachment points exist and work here. |
| `toolkit:plan-request-reviewer` | Judges a plan against your request, the goal you approved, and the rules for tests, security and data. |
| `toolkit:reviewer` | Compares finished work with the plan or request behind it. `/toolkit:develop` starts it after every change. |
| `toolkit:code-reviewer` | For `/toolkit:pr-review`: correctness, architecture, errors, tests, conventions, scripts and CI. |
| `toolkit:security-reviewer` | For `/toolkit:pr-review`: injection, access, untrusted input, secrets and personal data, packages. |
| `toolkit:performance-reviewer` | For `/toolkit:pr-review`: queries, memory, calls to other services, caches. |
| `toolkit:docs-reviewer` | For `/toolkit:pr-review`: interfaces, decision records, instructions and comments that are no longer true. |
| `toolkit:accessibility-reviewer` | For `/toolkit:pr-review`, when users see the change: WCAG 2.2 AA. |
| `toolkit:i18n-reviewer` | For `/toolkit:pr-review`, when users see the change: texts, plurals, dates, numbers and money in every language of the project. |

`developer` runs on the model of your conversation. The reviewers have a fixed one: translation Sonnet, all others Opus.
`check-runner` uses Haiku.

### Workflows

| Workflow | What it does |
| --- | --- |
| `toolkit:develop-flow` | Works through the steps of a plan file. Every step gets a `toolkit:developer` agent of its own, which also follows the rules for the kind of work, such as a bug or a refactoring, and copies the files before it changes them. `toolkit:check-runner` then runs the checks of the step. A failed check gets one repair. After the last step it runs the checks of the whole plan and starts `toolkit:reviewer`. It stops when a step needs your decision. `/toolkit:develop --flow` starts it and finishes the work afterwards, so do not start it yourself: a hook refuses a plan that was not reviewed. |

`--flow` is for plans that do not fit in one conversation. Every agent reads the plan and the code again, so a smaller plan
costs more this way. `/workflows` shows the progress.

In auto mode Claude Code asks once, before your first run of any workflow. Outside of it, it asks before every run, and
again when an agent edits a file or runs a command that you have not allowed. The run waits for your answer. To let it
work alone, add the workflow, edits and the check commands of your plan to the permission rules:

```json
{
  "permissions": {
    "allow": ["Workflow(toolkit:develop-flow)", "Edit", "Bash(npm test)"]
}
}
```

Copying the files of a step before it changes needs more outside of auto mode: `Bash(mkdir *)`, `Bash(cp *)` and a
directory for the copies in `additionalDirectories`. Without them the run works without copies, and a dropped step stays
in your code.

### Hooks

The hooks hold the rules that must not depend on whether Claude remembers them. They work in every session, also when no
skill is loaded. Each has a name for [`TOOLKIT_HOOKS_OFF`](#environment-variables).

| Name | What it does |
| --- | --- |
| `confirm` | Asks you before every commit, push, pull request, comment, issue, release and other [public change](#commit-push-and-pull-request) that you have not approved in a dialog. The text you see is the text that goes out. A dialog about a commit has to say truthfully what the independent review thinks of these files. |
| `attribution` | Refuses a commit, tag, pull request or comment that credits Claude or another AI, such as a `Co-Authored-By` line. |
| `git` | Stops git commands that lose work, reach a protected branch or publish a secret. |
| `commands` | Stops other commands that are hard to take back, and those that name a production host. |
| `edit` | Refuses edits on a protected branch, in files with secrets and in generated or installed files. |
| `ide` | The same rules for the terminal, file and database tools of JetBrains IDEs. It also asks before SQL that changes data, run configurations, builds and actions of the IDE. |
| `review` | Reminds Claude to have a changed plan and finished work judged by an independent reviewer, and refuses to start the work with a plan that has none. When Claude ends a turn of `plan`, `develop` or `submit` with a question in plain text, it has Claude ask it as a dialog. |
| `format` | Runs the formatter of your project in check mode on a file that Claude has edited, and tells Claude when it would change the file. Reports JSON that is not valid. It changes nothing itself. |
| `session` | Tells Claude these rules at the start of a session. |
| `context` | Tells you when a conversation gets so long that a fresh one works better. |
| `history` | Keeps a short [digest](#history) of every session on your machine, and points Claude to a recap after `/clear`. |
| `loop` | Keeps `/toolkit:develop --loop` working until the plan is done. |

They need Python 3.9 or later as `python3`. Without it none of this happens, and Claude is told so at the start of a
session.

Where nobody can answer, such as in `claude -p`, Claude Code refuses a command instead of asking. Set
`TOOLKIT_HOOKS_OFF=confirm` for a job that has to commit or push by itself.

The hooks protect against mistakes and are not a security boundary. A script or a git alias gets past them, and so does
a file that a shell command writes, because `edit` sees only the edit tools. They do not see the PowerShell tool, and
they know only common formats of secrets. For rules that must hold, use branch protection on the server and an account
without rights to production.

#### Commit, push and pull request

`/toolkit:submit` asks with the exact message, branch or description. When you say yes, the hook lets exactly that
command through. It asks again when the text, the branch, the last commit or one of the files has changed since, when
you were not shown the whole text, and when Claude commits without having asked. Its own question then shows the message
and the changed files, or the commits that would be pushed. A push with `--force-with-lease` needs a question that says
so.

The hook also asks, with the text, before Claude uses `gh` or `glab` to:

- change, merge, approve, close or reopen a pull request, mark it as ready, or comment on it or review it,
- create, edit, close, reopen or comment on an issue,
- create or edit a release, or upload files to one,
- start or repeat a workflow, a pipeline or a job,
- send a request with `gh api` or `glab api` that is not a `GET` or a GraphQL query.

A yes in a dialog counts only when the dialog named the options, inputs and fields of the command with their values.
Reading never asks. A comment that you approved in the dialog of `/toolkit:pr-review` goes out without a second question,
to one place only.

A yes to a comment, also one of a review, to a new issue or release, a run of a workflow or a request to the API is used
up by one command. A second run needs a new yes, also with other options, in a loop or later in the session. When the command ends
with an error, Claude can try again with the same yes. That does not hold for a command that is only a part of a longer
one, and not after a timeout, because it may have gone through.

The hook does not ask about the commits that `git merge`, `revert`, `cherry-pick` and `rebase` make, and not about other
commands of `gh` and `glab`, such as those for labels, secrets and settings of a repository.

While `confirm` is on, agents of this plugin and a running loop cannot commit, push or do any of this.

#### Git

The guard refuses:

- a push to a protected branch, its deletion, `--all` and `--mirror`. Only the first push to a remote that has no branch
  yet gets the usual question instead. If the remote does not answer within three seconds, the push stays refused,
- a force push without `--force-with-lease`,
- `git reset --hard` and `git clean -f`, when they would throw something away.

It asks you before `git branch -D`, `git stash clear`, a checkout or restore of a whole directory that would lose
changes, `--no-verify`, and a commit with something that looks like a secret or a new file such as `.env`, `credentials`
or `secrets.xml`. It names the file and line, never the value. The password in a connection string to this machine or to
a service of docker compose does not count as a secret.

It also asks when it cannot tell from the command what a push or a `git reset --hard` would hit, such as in a loop over
`*/`.

#### Other commands

Refused are, among others: deleting system or home directories, `chmod 777`, a download that is piped into a shell,
writing to a disk device, `DROP TABLE`, `DROP DATABASE`, `TRUNCATE` and `DELETE` without `WHERE` in a database client,
`artisan tinker`, `wp db query` or `bq query`, commands that empty a whole database such as `migrate:fresh`,
`prisma migrate reset`, `rails db:drop`, `wp db reset` or `redis-cli flushall`, removing Docker volumes, deleting a Kubernetes
namespace, `terraform destroy`, publishing a package, deleting a repository, and every command that names a host in
`TOOLKIT_PROD_HOSTS`. The hook asks before such SQL in the code of `php -r`, `python3 -c`, `node -e` or `ruby -e`,
`terraform apply`, `docker rm -f`, `bq rm`, `kubectl apply`, `helm upgrade`, deleting anything else in Kubernetes, deleting a
folder that is a git repository, running migrations with Doctrine, and a program that `python3`, `node` or another
interpreter runs straight from the network. When the command itself names a test environment, such as `--env=test`, or a
database whose name ends in `_test`, the hook asks instead of refusing. Commands that only print or search are left
alone.

The hook also asks before a recursive delete deeper in your home directory, such as `~/Documents/invoices`. The project,
temporary directories, caches such as `~/.cache` and `~/Library/Caches`, and what an installer or a build makes again,
such as `node_modules` in another worktree, need no question.

If you want one of the refused commands, run it yourself, in Claude Code with `!` in front.

#### Edits

On a protected branch Claude has to ask you for a branch first. Plans in `docs/plans/` stay editable there, and so do
the README, changelog, licence, contributing guide, `.gitignore` and `.gitattributes` in the root of the repository.

Never edited are `.env` and its live variants, keys and credentials, `node_modules`, `vendor` and other generated or
installed files. The hook asks you instead when git tracks the `.env`, as Symfony projects have it for defaults, and
when a file with such a private name lies among tests or samples.

It also asks before a lock file, `.npmrc`, `.pypirc`, `phinx.yml`, `.mcp.json`, the settings, hooks, agents, skills,
commands and rules in `.claude/`, and a text that seems to hold a secret. A made-up password in a test, a template or a
sample file is not asked about.

#### Reviews

The hook knows which version of a plan the two plan reviewers have approved. After a change of its steps, goal or
criteria it reminds Claude once to have the new version judged, and tells you when that did not happen. The same holds
for changes made with `/toolkit:develop` that `toolkit:reviewer` has not seen, until they are committed, and for blockers
that nobody reacts to. The work starts only with an approved plan, or after you accepted what the reviewers still had to
say.

A verdict is about the files as they were when the reviewer started, and any later change makes it worthless. After
`/clear`, or in a new session, Claude is told which files that it changed still lack an approval, so that they do not
pass for your own.

#### Loop

`/toolkit:develop <plan> --loop` works through a plan file, with a fresh `toolkit:developer` agent for each step. The agents
do not see your conversation or each other. What one step leaves for the next stands in the code and under `## Notes` in
the plan, and your conversation runs the checks and ticks the steps there. When Claude ends its turn although steps are
open, the hook sends it back to the next one. The loop ends, and tells you why, when:

- the reviewer approves the finished work, or asks for changes a second time,
- the next step needs a person, or a check still fails after three attempts,
- three turns in a row finished no step, or the limit of turns is reached: twice the number of open steps before the next
  one for a person, at least 6 and at most 50, or what you ask for,
- the plan can no longer be read or has errors,
- you ask Claude to stop it.

Press Esc to pause it. You can then ask about something else, and the loop goes on when you tell Claude to go on with the
plan. It is also paused after you resume a session. A plan or a working tree has one loop at a time. After `/clear`, or in
another session, Claude can take the loop over when you ask for it.

The loop does not start on a protected branch, and it does not commit or push. Its state is one small file per session
in the plugin's data directory, `~/.claude/plugins/data/`. When the loop ends, only a note about that stays there, and a
later loop deletes it after 30 days.

You start it by choosing the loop in the dialog of `/toolkit:develop`. If Claude starts it without that, the hook asks
you. So that a run does not wait for you at every step, the hook allows two commands without a question: the plugin's
own `loop.py`, which changes only that state, and `plan.py check`, which reads a plan inside your project. Both have to
match exactly, and your own `deny` and `ask` rules still apply. For all other commands, such as your tests, your
permission mode decides. `TOOLKIT_HOOKS_OFF=loop` switches off the loop and this permission.

#### History

At the end of every turn the hook writes `history/<session>.md` in the plugin's data directory. Only your user can read
it. It holds the first line of each of your prompts, the names of changed files, the `git`, `gh` and `glab` commands,
and the agents and skills, but no content of files and no output. Secrets in a known form are masked. A password in the
middle of a sentence is not.

Digests and recaps are deleted after 90 days, see [`TOOLKIT_HISTORY_DAYS`](#environment-variables).
`TOOLKIT_HOOKS_OFF=history` writes no digest.

### The jira plugin

| Component | What it does |
| --- | --- |
| `/toolkit:jira` | A skill that tells Claude how to read an issue before other work and how to change one safely. Claude loads it on its own when a task names an issue. |
| `jira` MCP server | 20 tools to read, search, create, edit, assign and comment on issues, change their status, move them to a sprint and log time. Claude Code asks you before every change. |

### The confluence plugin

| Component | What it does |
| --- | --- |
| `/toolkit:confluence` | A skill that tells Claude how to read a page before other work and how to change one without losing its macros. Claude loads it on its own when a task names a page. |
| `confluence` MCP server | 9 tools to read and search pages, create and update them after a preview, and comment. Claude Code asks you before every change. |

## Configuration

`toolkit` works without any configuration. `jira` and `confluence` each need the address of your server and a token:
see the README of [jira](plugins/jira/README.md#configuration) and of
[confluence](plugins/confluence/README.md#configuration).

### Environment variables

| Variable | What it does |
| --- | --- |
| `TOOLKIT_PROTECTED_BRANCHES` | The branches on which Claude neither edits, pushes nor starts a loop, separated by commas, such as `main,release/*`. An empty value protects none. If it is not set, these are `main`, `master`, the default branch of `origin` and git's `init.defaultBranch`. |
| `TOOLKIT_HOOKS_OFF` | [Hooks](#hooks) to switch off, separated by commas, such as `format,history`, or `all`. |
| `TOOLKIT_PROD_HOSTS` | Hosts that no command may name, separated by commas, such as `prod.example.com`. A host covers its subdomains. Not set by default. |
| `TOOLKIT_PROD_HOSTS_MODE` | `ask` asks you about a command with such a host instead of refusing it. |
| `TOOLKIT_CONTEXT_LIMIT` | The number of tokens from which the plugin suggests a fresh conversation, such as `300k`. By default 60 percent of the size at which Claude Code compacts it: 240,000 for a model with a window of 1M, 120,000 for one with 200k. |
| `TOOLKIT_HISTORY_DAYS` | After how many days the digest and the recap of a session are deleted, 90 by default. `0` keeps them. |

Set them in your shell, or under `env` in `~/.claude/settings.json` or in the settings of one project:

```json
{
  "env": {
    "TOOLKIT_PROTECTED_BRANCHES": "main,production"
}
}
```

### Commit messages without an AI credit

Claude Code tells Claude by default to add a `Co-Authored-By` line to commits and a note to pull requests. The
`attribution` hook refuses such a text, and Claude then removes the line and tries again. To save that round, switch it
off in `~/.claude/settings.json`:

```json
{
  "attribution": {
    "commit": "",
    "pr": "",
    "sessionUrl": false
}
}
```

`sessionUrl` is the link to the session that cloud and Remote Control sessions add. If you want the credit, set
`TOOLKIT_HOOKS_OFF=attribution`.

### Rules of your own

For a command that the [hooks](#hooks) do not know, Claude Code has its own [permission
rules](https://code.claude.com/docs/en/permissions):

```json
{
  "permissions": {
    "deny": ["Bash(./scripts/deploy-production.sh *)"],
    "ask": ["Bash(helm upgrade *)"]
}
}
```

`deny` refuses the command. `ask` asks you every time, also when another rule allows the command. A rule compares the
text of the command, so it misses the same thing written in another way.

#### Keep Claude from reading secrets

The hook `edit` keeps Claude from changing files with secrets, but not from reading them, and a plugin cannot bring
permission rules along. These rules in `~/.claude/settings.json` refuse the reading in every project:

```json
{
  "permissions": {
    "deny": [
      "Read(//**/.env)",
      "Read(//**/.env.local)",
      "Read(//**/.env.*.local)",
      "Read(//**/.env.production)",
      "Read(//**/.env.prod)",
      "Read(//**/.env.staging)",
      "Read(//**/.env.live)",
      "Read(//**/*.pem)",
      "Read(//**/*.key)",
      "Read(//**/*.p12)",
      "Read(//**/id_rsa)",
      "Read(//**/id_ed25519)",
      "Read(//**/credentials.json)",
      "Read(//**/.netrc)",
      "Read(//**/.pgpass)"
    ]
  }
}
```

`//` stands for the root of the disk. `Read(**/.env)` covers only the directory you work in.

Know their limits:

- They hold for the file tools of Claude and for commands that Claude Code recognizes, such as `cat .env`. A search
  through a whole directory with `grep -r`, or a script that opens the file itself, still reads it. For a real
  boundary use the [sandbox](https://code.claude.com/docs/en/sandboxing) of Claude Code, or keep the values off the
  machine.
- They also block a `.env` that git tracks and that holds only defaults, as in Symfony projects, and they block editing it.
  An `allow` rule does not bring it back. Leave out the first line if you work on such projects.
- `*.pem` also blocks public certificates.

### Permission to read the files of skills

The skills keep details in separate files, and Claude Code may ask for permission when Claude reads one of them. To
allow these reads without a question, add this rule to `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": ["Read(~/.claude/plugins/cache/robertgontarski/**)"]
}
}
```

It covers only reading the files of plugins installed from this marketplace. To try it in a single session:

```bash
claude --allowedTools "Read(~/.claude/plugins/cache/robertgontarski/**)"
```

## Troubleshooting

Run `/toolkit:doctor` in the project where something does not work. It checks the setup and gives a fix for each gap.

| Problem | What to do |
| --- | --- |
| `/plugin marketplace add` cannot clone the repository | Check that `git ls-remote https://github.com/robertgontarski/toolkit` works in your shell. |
| An update does not show up | Run `claude plugin marketplace update robertgontarski`, update the plugin, then restart Claude Code. |
| Claude asks for permission to read a file of the plugin | Allow it once, or add the rule from [Permission to read the files of skills](#permission-to-read-the-files-of-skills). |
| A command or an edit stops with a question or a refusal from the plugin | The reason names the rule. See [Hooks](#hooks), and [Environment variables](#environment-variables) for other branches or switching one off. |
| You are asked about a commit twice | The text, the branch, the last commit or one of the files has changed since your answer, for example because a commit hook formatted it, the first question did not show the whole message, or the verdict of the review is no longer the one you were told. |
| `/toolkit:doctor` runs `git toolkit-hook-check` and Claude Code shows an error | The command is a test. A refusal with `toolkit hooks are active` is the good result: the hooks run. If git says that it is not a git command, they do not run, and the report gives the fix. |
| The first push of a new repository to `main` is refused | The remote already has a branch, or did not answer in time without a login prompt. A `git remote` or `git config` that changes the address in the same command has the same effect. Check it with `git ls-remote --heads origin`, or push yourself with `!` in front. |
| The hooks do not stop anything | Hooks need Python 3.9 or later as `python3`. After installing or updating the plugin run `/reload-plugins` or start a new session. |
| You are not sure what the plugin loads | Run `claude plugin details toolkit@robertgontarski`. It lists the components and their token cost. |

For anything else, [open an issue](https://github.com/robertgontarski/toolkit/issues) with the report of
`/toolkit:doctor`, or with the output of `claude --version` and `claude plugin list`. Remove paths and host names you do
not want to publish.

## Development

Load the plugin from a clone, without installing it:

```bash
git clone https://github.com/robertgontarski/toolkit.git
cd toolkit
claude --plugin-dir ./plugins/toolkit
```

In that session the directory replaces every installed plugin of this marketplace, also `jira` and `confluence`, because
they all have the same name. Add a `--plugin-dir` for each one you need, such as `--plugin-dir ./plugins/jira`.

After a change, run `/reload-plugins` in the session.

```
.claude-plugin/marketplace.json   the marketplace: lists the plugins in this repository
plugins/toolkit/                  the main plugin; users receive only the directory of a plugin
  .claude-plugin/plugin.json      its manifest
  skills/                         one directory with a SKILL.md per skill
  agents/                         one Markdown file per agent
  workflows/                      one JavaScript file per workflow
  hooks/                          hooks.json
  scripts/                        Python scripts that hooks and skills run
scripts/release.py                version and changelog tooling
plugins/jira/                     the jira plugin
  skills/                         its skill
  server/                         its MCP server, in Python without dependencies
    atlassian/                    the part that jira and confluence share, as two equal copies
plugins/confluence/               the confluence plugin, laid out in the same way
tests/                            tests of the release tooling, the toolkit plugin and both servers
```

[CONTRIBUTING.md](CONTRIBUTING.md) covers the checks, the changelog and adding a component.

## Versioning and releases

Versions follow [Semantic Versioning](https://semver.org/). Nobody edits a version number by hand: the
[Release workflow](.github/workflows/release.yml) updates all manifests and the changelog in one
commit, tags it and publishes a
[GitHub release](https://github.com/robertgontarski/toolkit/releases). See
[Releasing](CONTRIBUTING.md#releasing).

## License

[MIT](LICENSE)
