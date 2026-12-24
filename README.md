# toolkit

![toolkit: a Claude Code plugin for testing, development and everyday engineering work](assets/banner.png)

[![CI](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml)
[![Latest version](https://img.shields.io/github/v/release/robertgontarski/toolkit?label=latest&color=blue)](https://github.com/robertgontarski/toolkit/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[Claude Code](https://code.claude.com/docs) plugins for testing, development and everyday engineering
work.

| Plugin | What it is for |
| --- | --- |
| `toolkit` | Development skills and an agent. Start with this one. |
| `jira` | Optional: reading and updating issues in Jira Server and Data Center. |
| `confluence` | Optional: reading and updating pages in Confluence Server and Data Center. |

> **Status: early development.** The repository, the release process and the documentation are in
> place. `toolkit` has seven skills and one agent so far, and no hooks yet.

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

## Components

### Skills

Claude loads a language skill and the shared skills on its own when the task matches, and you can also call it by name.
For a larger change it may propose `/toolkit:develop`, which runs only when you call it or agree.

| Skill | What it does |
| --- | --- |
| `/toolkit:develop <task>` | Takes a code change from start to finish: detects the stack, plans, implements, verifies and summarises. It works in your conversation, and uses `developer` agents only when the work does not fit in it or when you ask for them. It does not commit unless you ask. |
| `/toolkit:agents-md [what to add or correct]` | Creates or updates the project's instructions for coding agents: a short `AGENTS.md` that every tool can read, and a `CLAUDE.md` that imports it. It writes only what the code does not show, runs the safe commands it lists, and asks before it changes an existing file. Rules of your team stay word for word. |
| `/toolkit:design` | Design rules for any language: where logic belongs, layers, types, names, and which pattern fits which problem. |
| `/toolkit:explain <target>` | Explains a module, a flow or a whole repository to someone who is about to change it: responsibility, one real path through the code, callers, state, tests and pitfalls, with the file and line behind each statement. It writes a file only when you ask. |
| `/toolkit:go` | Rules for writing Go, focused on mistakes that are easy to miss: what the `go` line in `go.mod` controls, errors, goroutines and shutdown, HTTP servers and clients, transactions, JSON, dates and money, tests. Details for each topic, such as pgx, GORM or gin, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:java` | Rules for writing Java, focused on mistakes that are easy to miss: the Java release a project allows, what Spring Boot 4 and Jackson 3 changed, transactions and proxies, locking, threads and shutdown, money and dates, tests. Details for each topic, such as Spring Security, Hibernate or Maven, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:php` | Rules for writing PHP, focused on mistakes that are easy to miss: PHP version limits, locking, dates and money, uploads, tests. Details for each topic, such as Doctrine or Symfony, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:side-effects` | Rules for work that cannot be undone or can fail halfway, in any language: payments, e-mails, calls to other services, queues and scheduled jobs. |
| `/toolkit:typescript` | Rules for writing TypeScript and JavaScript, on the server and in the browser, focused on mistakes that are easy to miss: changed defaults of new versions, types that nobody checks, promises and shutdown, HTTP, transactions, dates and money, forms and accessibility, tests. Details for each topic, such as React, Next.js, Fastify or Prisma, are in separate files that Claude reads only when the task needs them. |
| `/toolkit:write-tests [path, behaviour or bug]` | Writes or extends tests for the code you name, or for the current change, in the style of your project. It does not change production code: when a test shows a bug, it leaves the test failing and reports the file and line. It breaks the code in a temporary copy to check that the tests can fail. |

### Agents

| Agent | What it does |
| --- | --- |
| `toolkit:developer` | Implements one part of a larger change, using the skill for its language, and reports what it changed and checked. `/toolkit:develop` starts it when needed. |

### Hooks

None yet.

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
plugins/toolkit/                  the main plugin; users receive only the directory of a plugin
  .claude-plugin/plugin.json      its manifest
  skills/                         one directory with a SKILL.md per skill
  agents/                         one Markdown file per agent
  hooks/                          hooks.json and the hook scripts
scripts/release.py                version and changelog tooling
plugins/jira/                     the jira plugin
  skills/                         its skill
  server/                         its MCP server, in Python without dependencies
    atlassian/                    the part that jira and confluence share, as two equal copies
plugins/confluence/               the confluence plugin, laid out in the same way
tests/                            tests of the release tooling and of both servers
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
