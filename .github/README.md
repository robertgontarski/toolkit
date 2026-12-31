<!-- The README of the newest release. The release writes this file from README.md: edit that one. -->

# toolkit

![toolkit: a Claude Code plugin for testing, development and everyday engineering work](https://raw.githubusercontent.com/robertgontarski/toolkit/v0.16.0/assets/banner-animated.svg)

[![CI](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/robertgontarski/toolkit/actions/workflows/ci.yml)
[![Latest version](https://img.shields.io/github/v/release/robertgontarski/toolkit?label=latest&color=blue)](https://github.com/robertgontarski/toolkit/releases/latest)
[![Changelog](https://img.shields.io/badge/changelog-md-blue.svg)](https://github.com/robertgontarski/toolkit/blob/v0.16.0/CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/robertgontarski/toolkit/blob/v0.16.0/LICENSE)

[Claude Code](https://code.claude.com/docs) plugins for testing, development and everyday engineering
work.

**[Read the documentation](https://robertgontarski.github.io/toolkit/)**, with
[an example session](https://robertgontarski.github.io/toolkit/start/example/),
[a guide to the right skill](https://robertgontarski.github.io/toolkit/start/choose/) and
[what the hooks answer](https://robertgontarski.github.io/toolkit/hooks/explorer/).

| Plugin | What it is for |
| --- | --- |
| `toolkit` | Planning, writing, testing, reviewing and submitting code changes, with rules for Go, Java, PHP, TypeScript and DevOps files. Start with this one. |
| `toolkit-jira` | Optional: reading and updating issues in Jira Server and Data Center. |
| `toolkit-confluence` | Optional: reading and updating pages in Confluence Server and Data Center. |
| `toolkit-local-models` | Optional: handing work to a model on your own computer or network. |

> **Status: early development.** The repository, the release process and the documentation are in
> place, and components are still being added. [Components](#components) lists everything that exists today.

## Installation

You need [Claude Code](https://code.claude.com/docs/en/setup) and git. The `toolkit` plugin needs Claude Code 2.1.335 or
later: in an older version Esc does not pause a [loop](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/).
Its [hooks](#hooks), the check of plan files, the search for secrets in `/toolkit:submit`, the search of
`/toolkit:history` and the optional plugins need Python 3.9 or later as `python3`.
[What needs which version](https://robertgontarski.github.io/toolkit/start/install/#what-needs-which-version) says the
rest. In a Claude Code session, run:

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit@robertgontarski
```

Add the optional plugins you need in the same way, for example `/plugin install toolkit-jira@robertgontarski`.
Their skills have the prefix of their plugin, such as `/toolkit-jira:issues`, and are there only when you install it.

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

Restart Claude Code after an update. What changed is in the [changelog](https://github.com/robertgontarski/toolkit/blob/v0.16.0/CHANGELOG.md).

## From a task to a pull request

Four skills cover the way from a task to a pull request. Each also works alone, and Claude loads them when you ask for
that work in your own words. For a typo or an edit you dictate none of them is needed.

| Step | What you get | Where it stops and asks you |
| --- | --- | --- |
| [`/toolkit:plan <task>`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/plan.md) | A plan in `docs/plans/` with steps and the command that proves each one. Two independent reviewers judge every version of it. | open questions, the goal before anything is planned, findings that are left, how to go on |
| [`/toolkit:develop <task or plan file>`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/develop.md) | The change with its tests, checked, judged by an independent reviewer and summarised. Never committed. | before the first edit, the way of working, the branch, every decision on the way, a check that stays red, findings that are left |
| [`/toolkit:pr-review`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/pr-review.md) | Numbered findings from four to six specialist reviewers about your local change, a branch or a pull request. Blockers and warnings are verified. | what to review when that is open, running foreign code, the way to go on when you refuse its workflow, how to go on, the text of a comment |
| [`/toolkit:submit`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/submit.md) | Commits, a pushed branch and a pull request. | the commit with its message, the push, and the pull request with its text, each on its own |

The [hooks](#hooks) hold the most important of these stops also when no skill is loaded: every `git commit`, `git push`
and pull request waits for your yes to exactly that text.

[From task to pull request](https://robertgontarski.github.io/toolkit/start/path/) says how the skills ask, and which
[four ways of working](https://robertgontarski.github.io/toolkit/start/path/#four-ways-of-working) there are for a plan
file, `--loop` and `--flow` included.

## Components

[The book](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/README.md) says more about each of them: what it is for, what it asks and changes, an example and its
limits. Each name below leads to its page there, and
[Components](https://robertgontarski.github.io/toolkit/reference/components/) on the site lists the same pages.

### Skills

Claude loads a skill on its own when the task matches, and you can also call it by name.
You can add rules with skills of your own, for a language or a subject:
[Use your own skills](https://robertgontarski.github.io/toolkit/guides/own-skills/).

| Skill | What it does |
| --- | --- |
| [`/toolkit:develop`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/develop.md) | Carries out a feature, a bug fix, a refactoring, a migration, a dependency update or a plan file. |
| [`/toolkit:adr`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/adr.md) | Writes down one architecture decision with its reasons. |
| [`/toolkit:agents-md`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/agents-md.md) | Creates or updates the project's `AGENTS.md`, and a `CLAUDE.md` that imports it. |
| [`/toolkit:decide`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/decide.md) | Helps you choose between two or more real options. |
| [`/toolkit:design`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/design.md) | Design rules for any language: layers, types, names, patterns. |
| [`/toolkit:devops`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/devops.md) | Rules for images, pipelines, infrastructure, shell scripts, web servers and monitoring. |
| [`/toolkit:discover`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/discover.md) | Thinks an unclear problem or business need through with you, before anything is built. |
| [`/toolkit:doctor`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/doctor.md) | Checks whether the plugin works on your machine and in this project, and gives the fix for each gap. |
| [`/toolkit:explain`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/explain.md) | Explains a module, a flow or a whole repository to someone who is about to change it. |
| [`/toolkit:go`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/go.md) | Rules for writing Go. |
| [`/toolkit:history`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/history.md) | Finds what you decided or did in earlier sessions of the repository, and why. |
| [`/toolkit:java`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/java.md) | Rules for writing Java. |
| [`/toolkit:migrations`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/migrations.md) | Rules for changing the schema of a database that is in use. |
| [`/toolkit:php`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/php.md) | Rules for writing PHP. |
| [`/toolkit:plan`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/plan.md) | Writes an implementation plan to `docs/plans/` after you approved the goal, and has two reviewers judge it. |
| [`/toolkit:pr-review`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/pr-review.md) | Reviews a pull request, a merge request, a branch or your local change with several specialists, in a workflow outside of your conversation. |
| [`/toolkit:recap`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/recap.md) | Writes down what the session was about, for a fresh one that goes on with it. |
| [`/toolkit:security`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/security.md) | Rules for code that decides who may do what, or that handles secrets and untrusted content. |
| [`/toolkit:side-effects`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/side-effects.md) | Rules for work that cannot be undone or can fail halfway, such as payments and e-mails. |
| [`/toolkit:submit`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/submit.md) | Commits, pushes and opens or updates the pull request, and asks before each of the three. |
| [`/toolkit:tour`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/tour.md) | Takes you through the riskiest places of your finished change before the pull request. |
| [`/toolkit:typescript`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/typescript.md) | Rules for writing TypeScript and JavaScript. |
| [`/toolkit:write-tests`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/write-tests.md) | Writes or extends tests in the style of your project, without changing production code. |

### Agents

The agents see only what they are given, not your conversation, and the reviewers change nothing. You can also ask for
one by name.

| Agent | What it does |
| --- | --- |
| [`toolkit:developer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/developer.md) | Implements one part of a larger change, or one step of a plan file. |
| [`toolkit:check-runner`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/check-runner.md) | Runs the checks of a step in `/toolkit:develop --flow`. |
| [`toolkit:step-checker`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/step-checker.md) | Checks a step of `/toolkit:develop --loop` that another agent wrote, and runs its checks. |
| [`toolkit:mutation-tester`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/mutation-tester.md) | Only on request: breaks a copy of your changed code and reports the faults that no test noticed. |
| [`toolkit:plan-repo-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/plan-repo-reviewer.md) | Judges a plan against the repository. |
| [`toolkit:plan-request-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/plan-request-reviewer.md) | Judges a plan against your request and the goal you approved. |
| [`toolkit:reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/reviewer.md) | Judges finished work against the plan or request behind it, for `develop`, `write-tests` and `pr-review`. |
| [`toolkit:purpose-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/purpose-reviewer.md) | For the workflow `toolkit:pr-review-flow`: whether a change of somebody else does what it was meant to do. |
| [`toolkit:code-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/code-reviewer.md) | For `/toolkit:pr-review`: correctness, architecture, tests, conventions. |
| [`toolkit:security-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/security-reviewer.md) | For `/toolkit:pr-review`: access, untrusted input, secrets, packages. |
| [`toolkit:performance-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/performance-reviewer.md) | For `/toolkit:pr-review`: queries, memory, calls to other services, caches. |
| [`toolkit:docs-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/docs-reviewer.md) | For `/toolkit:pr-review`: documents and comments that are no longer true. |
| [`toolkit:accessibility-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/accessibility-reviewer.md) | For `/toolkit:pr-review`, when users see the change: WCAG 2.2 AA. |
| [`toolkit:i18n-reviewer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/i18n-reviewer.md) | For `/toolkit:pr-review`, when users see the change: translation, plurals, dates, money. |
| [`toolkit:report-writer`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/agents/report-writer.md) | For the workflow `toolkit:pr-review-flow`: merges duplicate findings, writes the summary and saves the report. |

### Workflows

| Workflow | What it does |
| --- | --- |
| [`toolkit:develop-flow`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/workflows/develop-flow.md) | Works through the steps of a plan file. `/toolkit:develop --flow` starts it, so do not start it yourself. |
| [`toolkit:pr-review-flow`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/workflows/pr-review-flow.md) | Reviews a change with the agents of `/toolkit:pr-review`, has their findings checked and saves one report. It needs arguments that `/toolkit:pr-review` prepares, so do not start it yourself. |

### Hooks

The hooks hold the rules that must not depend on whether Claude remembers them. They work in every session, also when no
skill is loaded. They need Python 3.9 or later as `python3`. They protect against mistakes and are not a security
boundary: see [what they do not see](https://robertgontarski.github.io/toolkit/hooks/#what-they-do-not-see).

| Name | What it does |
| --- | --- |
| [`confirm`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/confirm.md) | Asks you before every commit, push, pull request, comment, issue, release and other public change that you have not approved in a dialog. |
| [`attribution`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/attribution.md) | Refuses a commit, tag, pull request, issue, release or comment that credits Claude or another AI. |
| [`git`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/git.md) | Refuses git commands that lose uncommitted work or reach a protected branch, and asks before a commit that seems to hold a secret. |
| [`commands`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/commands.md) | Refuses other commands that are hard to take back or name a production host, and asks before others. |
| [`edit`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/edit.md) | Refuses edits on a protected branch, in files with secrets and in generated or installed files. |
| [`ide`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/ide.md) | Holds the same rules for JetBrains IDEs and for the output file of a local model. |
| [`review`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/review.md) | Has plans and finished work judged by an independent reviewer. |
| [`format`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/format.md) | Tells Claude when the formatter of your project would change a file it has edited. |
| [`session`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/session.md) | Tells Claude these rules at the start of a session. |
| [`context`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/context.md) | Tells you when a conversation gets so long that a fresh one works better. |
| [`history`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/history.md) | Keeps a short digest of every session on your machine, with your decisions from dialogs, and points Claude to a recap after `/clear`. |
| [`loop`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/loop.md) | Keeps `/toolkit:develop --loop` working until the plan is done. |
| [`answers`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/hooks/answers.md) | After you answer a dialog, writes `Files:` in place of a drawn line such as `── Files ─────`, for Claude and in the summary. |

### The jira plugin

[Jira](https://robertgontarski.github.io/toolkit/plugins/jira/) says how to set it up.

| Component | What it does |
| --- | --- |
| [`/toolkit-jira:issues`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/issues.md) | Tells Claude how to read an issue before other work and how to change one safely. |
| [`jira` MCP server](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/servers/jira.md) | 20 tools to read and change issues. Claude Code asks you before every change. |

### The confluence plugin

[Confluence](https://robertgontarski.github.io/toolkit/plugins/confluence/) says how to set it up.

| Component | What it does |
| --- | --- |
| [`/toolkit-confluence:pages`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/pages.md) | Tells Claude how to read a page before other work and how to change one without losing its macros. |
| [`confluence` MCP server](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/servers/confluence.md) | 9 tools to read and change pages. Claude Code asks you before every change. |

### The local-models plugin

[Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/) says how to set it up.

| Component | What it does |
| --- | --- |
| [`/toolkit-local-models:delegate`](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/skills/delegate.md) | Hands work to a model of your own and tells Claude to check what it answers. |
| [`models` MCP server](https://github.com/robertgontarski/toolkit/blob/v0.16.0/docs/servers/models.md) | 2 tools to list your models and to ask one, which can save its answer to a new file. |

## On the site

| Topic | What you find |
| --- | --- |
| <a name="contents"></a>[All pages](https://robertgontarski.github.io/toolkit/) | the start page, with a search over everything |
| <a name="commit-push-and-pull-request"></a>[Commit, push and pull request](https://robertgontarski.github.io/toolkit/guides/submit/) | when you are asked, when again, and what a yes covers |
| <a name="git"></a>[Git](https://robertgontarski.github.io/toolkit/hooks/#git) | which git commands are refused or asked about |
| <a name="other-commands"></a>[Other commands](https://robertgontarski.github.io/toolkit/hooks/#other-commands) | the same for files, databases, containers and publishing |
| <a name="edits"></a>[Edits](https://robertgontarski.github.io/toolkit/hooks/#edits) | which files Claude may not change |
| <a name="reviews"></a>[Reviews](https://robertgontarski.github.io/toolkit/hooks/#reviews) | who judges plans and finished work |
| <a name="loop"></a>[Loop](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/) | how `--loop` and `--flow` work, and when they stop |
| <a name="history"></a>[History](https://robertgontarski.github.io/toolkit/guides/long-sessions/#the-digest-of-every-session) | what the digest of a session holds |
| <a name="configuration"></a>[Configuration](https://robertgontarski.github.io/toolkit/reference/settings/) | all settings; `toolkit` works without any |
| <a name="environment-variables"></a>[Environment variables](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) | protected branches, switching hooks off, production hosts, limits |
| <a name="commit-messages-without-an-ai-credit"></a>[Commit messages without an AI credit](https://robertgontarski.github.io/toolkit/reference/settings/#commit-messages-without-an-ai-credit) | how to switch the credit off in Claude Code |
| <a name="rules-of-your-own"></a>[Rules of your own](https://robertgontarski.github.io/toolkit/reference/settings/#rules-of-your-own) | for commands that the hooks do not know |
| <a name="keep-claude-from-reading-secrets"></a>[Keep Claude from reading secrets](https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets) | permission rules for `.env` files and keys |
| <a name="permission-to-read-the-files-of-skills"></a>[Permission to read the files of skills](https://robertgontarski.github.io/toolkit/reference/settings/#permission-to-read-the-files-of-skills) | one rule that saves you a question |

## Troubleshooting

Run `/toolkit:doctor` in the project where something does not work. It checks the setup and gives a fix for each gap.
[Troubleshooting](https://robertgontarski.github.io/toolkit/help/troubleshooting/) on the site answers the usual
questions.

For anything else, [open an issue](https://github.com/robertgontarski/toolkit/issues/new/choose) with the report of
`/toolkit:doctor`, or with the output of `claude --version` and `claude plugin list`. Remove paths and host names you do
not want to publish.

## Development

Load the plugin from a clone, without installing it:

```bash
git clone https://github.com/robertgontarski/toolkit.git
cd toolkit
claude --plugin-dir ./plugins/toolkit
```

In that session the directory replaces the installed `toolkit`. The optional plugins that you installed stay as they
are. Add a `--plugin-dir` for each one that you want from the clone, such as `--plugin-dir ./plugins/jira`.

After a change, run `/reload-plugins` in the session.

```
.claude-plugin/marketplace.json   the marketplace: lists the plugins in this repository
.github/README.md                 what GitHub shows: this file as of the newest release, written by the release
plugins/toolkit/                  the main plugin; users receive only the directory of a plugin
  .claude-plugin/plugin.json      its manifest
  skills/                         one directory with a SKILL.md per skill
  agents/                         one Markdown file per agent
  workflows/                      one JavaScript file per workflow
  hooks/                          hooks.json
  scripts/                        Python scripts that hooks and skills run
plugins/jira/                     the jira plugin
  skills/                         its skill
  server/                         its MCP server, in Python without dependencies
    atlassian/                    the part that jira and confluence share, as two equal copies
plugins/confluence/               the confluence plugin, laid out in the same way
plugins/local-models/             the local-models plugin
  skills/                         its skill
  server/                         its MCP server, in Python without dependencies
    models/                       the code of the server
    tasks/                        the tasks that come with it
scripts/release.py                version and changelog tooling
scripts/hook_examples.py          records what the hooks answer, for the site
scripts/check_site.py             finds dead links in the built site
docs/                             the book: one page for each component, read on GitHub and on the site
site/                             the documentation site, built with Astro Starlight
tests/                            tests of the scripts, the toolkit plugin, the servers and the texts of the site
```

[CONTRIBUTING.md](https://github.com/robertgontarski/toolkit/blob/v0.16.0/CONTRIBUTING.md) says how to suggest an idea or report a bug, and covers the checks, the changelog,
the site and adding a component.

## Versioning and releases

Versions follow [Semantic Versioning](https://semver.org/). Nobody edits a version number by hand: the
[Release workflow](https://github.com/robertgontarski/toolkit/blob/v0.16.0/.github/workflows/release.yml) updates all manifests and the changelog in one
commit, tags it and publishes a
[GitHub release](https://github.com/robertgontarski/toolkit/releases). See
[Releasing](https://github.com/robertgontarski/toolkit/blob/v0.16.0/CONTRIBUTING.md#releasing).

## License

[MIT](https://github.com/robertgontarski/toolkit/blob/v0.16.0/LICENSE)
