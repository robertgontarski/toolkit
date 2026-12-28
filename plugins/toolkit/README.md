# toolkit

Testing, development and everyday engineering workflows for Claude Code.

The skills take a change from a task to a pull request: `/toolkit:plan` writes a plan, `/toolkit:develop` carries it
out, `/toolkit:pr-review` reviews the result and `/toolkit:submit` commits it and opens the pull request. Rules for Go,
Java, PHP, TypeScript and DevOps files load when a task needs them. Independent reviewers judge every plan and every
finished change. Hooks ask you before Claude commits, pushes or opens a pull request, and stop commands and edits that
lose work, publish a secret or name a host that you listed as production.

Skills of your own add rules for a language or a subject, and can replace a language skill:
[Use your own skills](https://robertgontarski.github.io/toolkit/guides/own-skills/).

## Installation

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit@robertgontarski
```

## Requirements

- Claude Code 2.1.335 or newer, and git.
- Python 3.9 or newer as `python3`, for the hooks, the check of plan files, the search for secrets and the search of
  earlier sessions. Nothing else is installed.

`/toolkit:doctor` checks the setup. The [documentation](https://robertgontarski.github.io/toolkit/) shows how to work
with the plugin, all [components](https://robertgontarski.github.io/toolkit/reference/components/) and the
[settings](https://robertgontarski.github.io/toolkit/reference/settings/).
