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

Four skills cover the way from a task to a pull request. Each also works alone, so use only the ones you need.

| Step | What you get | When to skip it |
| --- | --- | --- |
| `/toolkit:plan <task>` | A plan in `docs/plans/` with steps and the command that proves each one. | For a small change, or one that Claude does right away in the same conversation. The plan is worth it when another session, another worktree or an unattended run does the work. |
| `/toolkit:develop <task or plan file>` | The change with its tests, checked and summarised, not committed. | For an edit of a few lines, just ask Claude. |
| `/toolkit:pr-review` | Numbered findings about your local change, a branch or a pull request. | When you have read a small change yourself. After a plan file, `develop` has already had the result reviewed against the plan. |
| `/toolkit:submit` | Commits, a pushed branch and a pull request, after you approve all of it in one message. | When you commit yourself. |

With a plan file `/toolkit:develop` does the steps one after another in your conversation, but Claude may end its turn
before the plan is done. Two options are for a run that you do not watch. They stop when a step needs a person or a
decision, or when a check keeps failing. Without a plan file they write one first. Neither of them commits.

- `--loop` stays in the same conversation, and a hook sends Claude on when it stops between two steps. Use it for a plan
  with several steps that you do not want to watch. It keeps the work going, it does not make it faster or better.
- `--flow` gives every step to an agent of its own. Use it only for a plan that does not fit in one conversation. A
  smaller plan costs more this way.

## Components

### Skills

Claude loads a language skill and the shared skills on its own when the task matches, and you can also call it by name.
Others, such as `/toolkit:submit`, also load when you ask for that work in your own words, for example "commit this".
For a larger change it may propose `/toolkit:develop`, which runs only when you call it or agree.

| Skill | What it does |
| --- | --- |
| `/toolkit:develop <task or plan file>` | Takes a code change from start to finish: detects the stack, plans, implements, tests, verifies and summarises. With a plan file it does the steps in order, ticks each one when its checks pass, stops before a step that needs a person, and continues from the first open step in a later session. A finished plan, or a large change, is compared with the request by the `reviewer` agent. It works in your conversation, and uses `developer` agents only when the work does not fit in it or when you ask for them. It does not commit unless you ask. |
| `/toolkit:agents-md [what to add or correct]` | Creates or updates the project's instructions for coding agents: a short `AGENTS.md` that every tool can read, and a `CLAUDE.md` that imports it. It writes only what the code does not show, runs the safe commands it lists, and asks before it changes an existing file. Rules of your team stay word for word. |
| `/toolkit:design` | Design rules for any language: where logic belongs, layers, types, names, and which pattern fits which problem. |
| `/toolkit:doctor` | Checks whether the plugin works on your machine and in this project, and gives the exact fix for each gap: Python for the hooks, git, the login of `gh` or `glab`, the version of Claude Code, whether the hooks really run, and instruction files that Claude does not load. It changes nothing. For Claude Code itself use the built-in `/doctor`. |
| `/toolkit:explain <target>` | Explains a module, a flow or a whole repository to someone who is about to change it: responsibility, one real path through the code, callers, state, tests and pitfalls, with the file and line behind each statement. It writes a file only when you ask. |
| `/toolkit:go` | Rules for writing Go, focused on mistakes that are easy to miss: what the `go` line in `go.mod` controls, errors, goroutines and shutdown, HTTP servers and clients, transactions, JSON, dates and money, tests. Details for each topic, such as pgx, GORM or gin, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:java` | Rules for writing Java, focused on mistakes that are easy to miss: the Java release a project allows, what Spring Boot 4 and Jackson 3 changed, transactions and proxies, locking, threads and shutdown, money and dates, tests. Details for each topic, such as Spring Security, Hibernate or Maven, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:migrations` | Rules for changing the schema of a database that is in use, in any language: the order of releases while old and new code run side by side, locks on busy tables, filling existing rows, and rollback. Details for PostgreSQL and MySQL are in separate files that Claude reads only when the task needs them. |
| `/toolkit:php` | Rules for writing PHP, focused on mistakes that are easy to miss: PHP version limits, locking, dates and money, uploads, tests. Details for each topic, such as Doctrine or Symfony, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:plan <task>` | Writes an implementation plan to `docs/plans/` that a later session, another worktree or an unattended run can carry out without your conversation: goal, acceptance criteria, scope, and steps with their files and the command that proves each one. It asks only what changes the result, marks the steps a person has to do, and checks the plan against the repository. It changes no code. For a quick outline before Claude starts right away, use the built-in `/plan`. |
| `/toolkit:pr-review [number, URL or branch]` | Reviews a pull request, merge request, branch or your local change, new files included: does it do what its description, ticket or plan promises, and can it be merged. It reads the version under review without switching your branch, uses the results of the checks, verifies each finding and numbers the list, so that you can say "fix 1 and 4". It changes nothing, and comments on the pull request only when you ask and have seen the text. For only a bug hunt use the built-in `/code-review`. |
| `/toolkit:security` | Rules for code that decides who may do what, or that handles secrets and untrusted content, in any language: access to objects, sign-in and sessions, roles, tokens and links, commands, templates and uploads from users. For writing and reviewing a change; to scan a branch for vulnerabilities use the built-in `/security-review`. |
| `/toolkit:side-effects` | Rules for work that cannot be undone or can fail halfway, in any language: payments, e-mails, calls to other services, queues and scheduled jobs. |
| `/toolkit:submit` | Commits finished work, pushes the branch and opens or updates its pull request on GitHub (`gh`) or merge request on GitLab (`glab`). It first shows everything in one message (files, commit messages, target, title and description) and waits for one approval. It takes only the files of this work and looks for secrets, leftovers and conflicts. It does not merge or review. |
| `/toolkit:typescript` | Rules for writing TypeScript and JavaScript, on the server and in the browser, focused on mistakes that are easy to miss: changed defaults of new versions, types that nobody checks, promises and shutdown, HTTP, transactions, dates and money, forms and accessibility, tests. Details for each topic, such as React, Next.js, Fastify or Prisma, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:write-tests [path, behaviour or bug]` | Writes or extends tests for the code you name, or for the current change, in the style of your project. It does not change production code: when a test shows a bug, it leaves the test failing and reports the file and line. It breaks the code in a temporary copy to check that the tests can fail. |

### Agents

| Agent | What it does |
| --- | --- |
| `toolkit:developer` | Implements one part of a larger change, or one step of a plan file, using the skill for its language, and reports what it changed and checked. `/toolkit:develop` starts it when needed. |
| `toolkit:reviewer` | Compares a finished change with the plan or request behind it, or checks a plan before the work starts, without knowing your conversation. It changes nothing and returns a verdict with numbered findings. `/toolkit:develop` starts it after a plan or a large change, and before the work for a plan it wrote itself for `--loop` or `--flow`, `/toolkit:plan` for a risky or unattended plan, and `/toolkit:pr-review` for a change that the same conversation wrote or that is too large for it. You can also ask for it. For a general bug hunt use the built-in `/code-review`. |

### Workflows

| Workflow | What it does |
| --- | --- |
| `toolkit:develop-flow` | Works through the steps of a plan file. Every step gets a `toolkit:developer` agent of its own, and a cheap agent then runs the checks of the step. A failed check gets one repair. It stops when a step needs your decision. `/toolkit:develop --flow` starts it and finishes the work afterwards, so do not start it yourself. |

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

### Hooks

| Hook | What it does |
| --- | --- |
| Git guard | Checks the git commands Claude is about to run in the Bash tool. |
| Loop | Keeps `/toolkit:develop --loop` working until the plan is done. Without a running loop it only allows the two commands named below. |

The hooks need Python 3.9 or later as `python3`. Without it git commands run unchecked and a loop does not hold.

#### Git guard

The guard refuses a force push without `--force-with-lease`, and tells Claude to use that option. It asks you before:

- a push that goes to a protected branch or deletes it,
- `git reset --hard`, `git clean -f`, `git stash clear`, or a checkout or restore of a whole directory, only when it would
  really throw something away,
- a commit or push with `--no-verify`,
- a commit with something that looks like a key or token of a known provider, a private key, or a new `.env` file. It names
  the file and line, never the value.

Where nobody can answer, such as in `claude -p`, Claude Code refuses the command instead of asking.

The guard protects against mistakes and is not a security boundary. A git alias, a script or `sh -c` gets past it, it
lets through commands it cannot read, it does not see the PowerShell tool, and it knows only common secret formats. For
rules that must hold, use branch protection on the server. For commands other than git, see
[Rules for other dangerous commands](#rules-for-other-dangerous-commands).

#### Loop

`/toolkit:develop <plan> --loop` works through a plan file in your conversation. When Claude ends its turn although steps
are open, the hook sends it back to the next one. The loop ends, and tells you why, when:

- the reviewer approves the finished work, or asks for changes a second time,
- the next step needs a person, or a check still fails after three attempts,
- three turns in a row finished no step, or the limit of turns is reached: twice the number of open steps before the next
  one for a person, at least 6 and at most 50, or what you ask for,
- the plan can no longer be read or has errors,
- you ask Claude to stop it.

Press Esc to pause it. You can then ask about something else, and the loop goes on when you tell Claude to go on with the
plan. It is also paused after you resume a session. A plan or a working tree has one loop at a time. After `/clear`, or in
another session, Claude can take the loop over when you ask for it.

The loop does not start on a protected branch, and it does not commit or push. Its state is one small file per session in
the plugin's data directory, `~/.claude/plugins/data/`, and is deleted when the loop ends.

So that a run does not wait for you at every step, the hook allows two commands without a question: the plugin's own
`loop.py`, which changes only that state, and `plan.py check`, which reads a plan inside your project. Both have to match
exactly, and your own `deny` and `ask` rules still apply. For all other commands, such as your tests, your permission mode
decides. `TOOLKIT_HOOKS_OFF=loop` switches off the loop and this permission.

### The jira plugin

| Component | What it does |
| --- | --- |
| `/jira:jira` | A skill that tells Claude how to read an issue before other work and how to change one safely. Claude loads it on its own when a task names an issue. |
| `jira` MCP server | 20 tools to read, search, create, edit, assign and comment on issues, change their status, move them to a sprint and log time. Claude Code asks you before every change. |

### The confluence plugin

| Component | What it does |
| --- | --- |
| `/confluence:confluence` | A skill that tells Claude how to read a page before other work and how to change one without losing its macros. Claude loads it on its own when a task names a page. |
| `confluence` MCP server | 9 tools to read and search pages, create and update them after a preview, and comment. Claude Code asks you before every change. |

## Configuration

`toolkit` works without any configuration. `jira` and `confluence` each need the address of your server and a token:
see the README of [jira](plugins/jira/README.md#configuration) and of
[confluence](plugins/confluence/README.md#configuration).

### Environment variables

| Variable | What it does |
| --- | --- |
| `TOOLKIT_PROTECTED_BRANCHES` | The branches that the git guard protects and on which no loop starts, separated by commas, such as `main,release/*`. An empty value protects none. If it is not set, this is the default branch of `origin`, or `main` and `master` when git does not know it. |
| `TOOLKIT_HOOKS_OFF` | Hooks to switch off, separated by commas: `git` for the git guard, `loop` for the loop, `all` for every hook of this plugin. |

Set them in your shell, or under `env` in `~/.claude/settings.json` or in the settings of one project:

```json
{
  "env": {
    "TOOLKIT_PROTECTED_BRANCHES": "main,production"
  }
}
```

### Rules for other dangerous commands

The [git guard](#git-guard) looks only at git. For other commands that are hard to take back Claude Code has its own
[permission rules](https://code.claude.com/docs/en/permissions). This is an example to copy into
`~/.claude/settings.json` or the settings of one project, and to cut down to what you use:

```json
{
  "permissions": {
    "deny": ["Bash(*prod.example.com*)"],
    "ask": [
      "Bash(psql *DROP *)",
      "Bash(psql *TRUNCATE *)",
      "Bash(docker volume rm *)",
      "Bash(docker volume prune *)",
      "Bash(docker compose down *-v*)",
      "Bash(terraform destroy *)",
      "Bash(npm publish *)"
    ]
  }
}
```

`deny` refuses the command. `ask` asks you every time, also when another rule allows the command, and where nobody can
answer the command is refused.

A rule compares the text of the command, so it misses the same thing written in another way: `drop table` in small
letters, SQL in a file, an option in front as in `terraform -chdir=infra destroy` or
`docker compose -f dev.yml down -v`, a script, or `sh -c`. It protects against mistakes and does not replace an account
without rights to production. A broad rule also stops ordinary work: the first one refuses even a search for that host
name, and the SQL rules ask about your local test database too, which holds up a run with `--loop` or `--flow`.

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
| A git command stops with a question or a refusal from the plugin | The reason names the rule. See [Hooks](#hooks), and [Environment variables](#environment-variables) for other branches or switching it off. |
| `/toolkit:doctor` runs `git toolkit-hook-check` and Claude Code shows an error | The command is a test. A refusal with `toolkit hooks are active` is the good result: the hooks run. If git says that it is not a git command, they do not run, and the report gives the fix. |
| The git guard does not stop anything | Hooks need Python 3.9 or later as `python3`. After installing or updating the plugin run `/reload-plugins` or start a new session. |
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
