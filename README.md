# toolkit

![toolkit: a Claude Code plugin for testing, development and everyday engineering work](assets/banner.png)

[![CI](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml)
[![Latest version](https://img.shields.io/github/v/release/robertgontarski/toolkit?label=latest&color=blue)](https://github.com/robertgontarski/toolkit/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A [Claude Code](https://code.claude.com/docs) plugin for testing, development and everyday
engineering work.

> **Status: early development.** The repository, the release process and the documentation are in
> place. The plugin has seven skills and one agent so far, and no hooks yet.

## Contents

- [Installation](#installation)
- [Updating and removing](#updating-and-removing)
- [Components](#components)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [Versioning and releases](#versioning-and-releases)
- [License](#license)

## Installation

You need [Claude Code](https://code.claude.com/docs/en/setup) and git. In a Claude Code session, run:

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit@robertgontarski
```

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

## Components

### Skills

Claude loads a language skill and the shared skills on its own when the task matches, and you can also call it by name.
For a larger change it may propose `/toolkit:develop`, which runs only when you call it or agree.

| Skill | What it does |
| --- | --- |
| `/toolkit:develop <task>` | Takes a code change from start to finish: detects the stack, plans, implements, verifies and summarises. It works in your conversation, and uses `developer` agents only when the work does not fit in it or when you ask for them. It does not commit unless you ask. |
| `/toolkit:design` | Design rules for any language: where logic belongs, layers, types, names, and which pattern fits which problem. |
| `/toolkit:go` | Rules for writing Go, focused on mistakes that are easy to miss: what the `go` line in `go.mod` controls, errors, goroutines and shutdown, HTTP servers and clients, transactions, JSON, dates and money, tests. Details for each topic, such as pgx, GORM or gin, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:java` | Rules for writing Java, focused on mistakes that are easy to miss: the Java release a project allows, what Spring Boot 4 and Jackson 3 changed, transactions and proxies, locking, threads and shutdown, money and dates, tests. Details for each topic, such as Spring Security, Hibernate or Maven, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:php` | Rules for writing PHP, focused on mistakes that are easy to miss: PHP version limits, locking, dates and money, uploads, tests. Details for each topic, such as Doctrine or Symfony, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:side-effects` | Rules for work that cannot be undone or can fail halfway, in any language: payments, e-mails, calls to other services, queues and scheduled jobs. |
| `/toolkit:submit` | Commits finished work, pushes the branch and opens or updates its pull request on GitHub (`gh`) or merge request on GitLab (`glab`). It first shows everything in one message (files, commit messages, target, title and description) and waits for one approval. It takes only the files of this work and looks for secrets, leftovers and conflicts. It does not merge or review. |
| `/toolkit:typescript` | Rules for writing TypeScript and JavaScript, on the server and in the browser, focused on mistakes that are easy to miss: changed defaults of new versions, types that nobody checks, promises and shutdown, HTTP, transactions, dates and money, forms and accessibility, tests. Details for each topic, such as React, Next.js, Fastify or Prisma, are in separate files that Claude reads only when the task needs them. |

### Agents

| Agent | What it does |
| --- | --- |
| `toolkit:developer` | Implements one part of a larger change, using the skill for its language, and reports what it changed and checked. `/toolkit:develop` starts it when needed. |

### Hooks

| Hook | What it does |
| --- | --- |
| Git guard | Checks the git commands Claude is about to run in the Bash tool. It needs Python 3.9 or later as `python3`. Without it the commands run unchecked. |

The guard refuses a force push without `--force-with-lease`, and tells Claude to use that option. It asks you before:

- a push that goes to a protected branch or deletes it,
- `git reset --hard`, `git clean -f`, `git stash clear`, or a checkout or restore of a whole directory, only when it would
  really throw something away,
- a commit or push with `--no-verify`,
- a commit with something that looks like a key or token of a known provider, a private key, or a new `.env` file. It names
  the file and line, never the value.

Where nobody can answer, such as in `claude -p`, Claude Code refuses the command instead of asking.

The guard protects against mistakes and is not a security boundary. A git alias, a script or `sh -c` gets past it, it
lets through commands it cannot read, and it knows only common secret formats. For rules that must hold, use
[permission rules](https://code.claude.com/docs/en/permissions) and branch protection on the server.

## Configuration

The plugin works without any configuration.

### Environment variables

| Variable | What it does |
| --- | --- |
| `TOOLKIT_PROTECTED_BRANCHES` | The branches that the git guard protects, separated by commas, such as `main,release/*`. An empty value protects none. If it is not set, the guard protects the default branch of `origin`, or `main` and `master` when git does not know it. |
| `TOOLKIT_HOOKS_OFF` | Hooks to switch off, separated by commas: `git` for the git guard, `all` for every hook of this plugin. |

Set them in your shell, or under `env` in `~/.claude/settings.json` or in the settings of one project:

```json
{
  "env": {
    "TOOLKIT_PROTECTED_BRANCHES": "main,production"
  }
}
```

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

| Problem | What to do |
| --- | --- |
| `/plugin marketplace add` cannot clone the repository | Check that `git ls-remote https://github.com/robertgontarski/toolkit` works in your shell. |
| An update does not show up | Run `claude plugin marketplace update robertgontarski`, update the plugin, then restart Claude Code. |
| Claude asks for permission to read a file of the plugin | Allow it once, or add the rule from [Configuration](#configuration). |
| A git command stops with a question or a refusal from the plugin | The reason names the rule. See [Hooks](#hooks), and [Environment variables](#environment-variables) for other branches or switching it off. |
| You are not sure what the plugin loads | Run `claude plugin details toolkit@robertgontarski`. It lists the components and their token cost. |

For anything else, [open an issue](https://github.com/robertgontarski/toolkit/issues) with the output
of `claude --version` and `claude plugin list`.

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
plugins/toolkit/                  the plugin, the only part users receive
  .claude-plugin/plugin.json      its manifest
  skills/                         one directory with a SKILL.md per skill
  agents/                         one Markdown file per agent
  hooks/                          hooks.json
  scripts/                        Python scripts that hooks and skills run
scripts/release.py                version and changelog tooling
tests/                            tests of that tooling and of the plugin's scripts
```

[CONTRIBUTING.md](CONTRIBUTING.md) covers the checks, the changelog and adding a component.

## Versioning and releases

Versions follow [Semantic Versioning](https://semver.org/). Nobody edits a version number by hand: the
[Release workflow](.github/workflows/release.yml) updates both manifests and the changelog in one
commit, tags it and publishes a
[GitHub release](https://github.com/robertgontarski/toolkit/releases). See
[Releasing](CONTRIBUTING.md#releasing).

## License

[MIT](LICENSE)
