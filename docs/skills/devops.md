# /toolkit:devops

`/toolkit:devops` holds rules for images, pipelines, infrastructure and monitoring. Claude writes and checks files with
it, and never deploys.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:devops` |
| Loads by itself | Yes, when you work on a Dockerfile, a pipeline, infrastructure, a shell script, a web server or monitoring, or ask to deploy |
| Agents | None |
| Needs | Nothing besides Claude Code. A check runs only when its tool is installed |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/devops/SKILL.md) and its `references/` |

## When to use it

Use it to write, change, fix or review a Dockerfile, `compose.yaml`, a GitHub Actions or GitLab CI file, Kubernetes
manifests, Helm charts, Terraform or OpenTofu, a shell script, a Makefile, the configuration of nginx or Apache, or of
Prometheus, Alertmanager, OpenTelemetry, Zabbix or Sentry. It also applies when you ask to deploy.

It is not for schema changes, which are in [`/toolkit:migrations`](migrations.md). The rules come on top of the skill for
a language when the task also changes code, such as a health endpoint.

## The rules

Your project instructions and your own skills win over this skill, and the form of the files you have wins over its
examples. A skill of yours can add to it, not replace it, see
[a skill about a subject](https://robertgontarski.github.io/toolkit/guides/own-skills/#a-subject).

### What it never does

- Claude writes the files and checks them, but never deploys, applies, publishes or deletes, also not in a test
  environment, and gives you the exact command with what it will change, because that step changes a running system and
  is yours.
- When you want the change itself, it also loads `/toolkit:develop`, which asks before it changes such a file, runs the
  checks and has the result judged.
- It adds no tool, stage, environment or file that the task does not need, because each one has to be maintained.

### Before writing

- It reads a similar file of your project from end to end and keeps its form, so that the new file behaves like the
  others.
- It finds the versions that really run, because a feature does not exist before its version.
- It finds out who runs the file and with which rights, because a pull request of a stranger and a job with access to
  production need different care.

### While writing

- What comes from outside is pinned, best by a digest or a commit, with a word on what renews it, because a tag can move
  and a pin that nobody renews keeps its security holes.
- A version, digest or commit is taken from its source and never from memory, because a remembered one can be wrong or
  old.
- Secrets come from the store of the platform, never from a file, a build argument, a command line, a log or a default,
  because from there they can be read later.
- A short-lived identity such as OIDC is preferred to a stored key, because it expires by itself.
- A secret that was in a commit or an image has to be replaced, because it counts as known.
- Each job, role, container and token gets only the rights it needs, and widening one is your decision, so that one
  mistake reaches little.
- The work has to succeed without its cache and the cache holds no secret, because it may be empty, old or written by
  somebody else.
- A check that leads to a restart looks only at the process itself, or one slow database restarts everything.
- Everything that runs has an end, in time, memory, logs and kept artifacts, because what has no limit can hang a job or
  fill a disk.
- Before something is renamed or removed, Claude finds out what happens to its data and asks before anything is deleted
  or replaced, because data outlives the file that described it.
- The old and the new version have to work side by side, because during a rollout both use the same database, queues and
  configuration.
- A step that fails has to fail the job, because a pipe, `|| true` or `allow_failure` can hide the failure.
- A schedule gets a lock, because two runs can overlap, and one can be missing.
- What is still missing, such as a value or a secret, stops with an error, because a plausible example goes live
  unnoticed.
- Limits and thresholds come from a measurement or the project, and are otherwise marked as a start value, because a
  guess that looks measured is trusted.

### Before finishing

- The checks that change nothing are run, such as `hadolint`, `actionlint`, `shellcheck` or `validate`, and a missing
  tool is named and not installed unasked, because installing it changes your machine.
- A check that sends a file to a server or reads a live environment needs your yes, because it leaves your machine or
  touches what is running.
- The behaviour is tried where that is possible without a live environment, also the way it fails, because a linter knows
  the syntax, not the effect.
- The summary says what the change does at the next pipeline run or deployment and how to go back, because going back
  does not bring deleted data back.
- It names what a person has to do first and what was not checked, so that nobody takes an unchecked part for a checked
  one.

## Details it reads when needed

Claude reads only the files that match the files of the task.

| File | What it covers | Read when the task involves |
| --- | --- | --- |
| [`docker.md`](../../plugins/toolkit/skills/devops/references/docker.md) | image tags and digests, secrets while building, caches, several platforms, signals, health checks, Compose | a Dockerfile, `.dockerignore` or Compose |
| [`github-actions.md`](../../plugins/toolkit/skills/devops/references/github-actions.md) | permissions, pinned actions, code of strangers, when a job runs, concurrency, environments | `.github/workflows` or an action |
| [`gitlab-ci.md`](../../plugins/toolkit/skills/devops/references/gitlab-ci.md) | rules and pipelines, order, cache and artifacts, variables and rights, deployments | `.gitlab-ci.yml` and what it includes |
| [`kubernetes.md`](../../plugins/toolkit/skills/devops/references/kubernetes.md) | probes and shutdown, resources, rollout, rights, jobs, Helm, Kustomize | Kubernetes manifests, Helm charts or Kustomize |
| [`terraform.md`](../../plugins/toolkit/skills/devops/references/terraform.md) | versions, state, changes without destroying, reading a plan, modules, OpenTofu | Terraform or OpenTofu |
| [`shell.md`](../../plugins/toolkit/skills/devops/references/shell.md) | where `set -euo pipefail` does not stop, paths and values, secrets, locks, Makefiles | a longer shell script or a Makefile |
| [`web-server.md`](../../plugins/toolkit/skills/devops/references/web-server.md) | proxy paths and headers, the address of the client, limits and time, names, TLS | nginx or Apache |
| [`monitoring.md`](../../plugins/toolkit/skills/devops/references/monitoring.md) | metrics, queries, alerts, Alertmanager, the OpenTelemetry collector | metrics, Prometheus, Alertmanager or OpenTelemetry |
| [`zabbix.md`](../../plugins/toolkit/skills/devops/references/zabbix.md) | templates, items, triggers, discovery, commands on the host, encryption | Zabbix |
| [`sentry.md`](../../plugins/toolkit/skills/devops/references/sentry.md) | the start of the SDK, source maps, what is sent, volume, grouping, alerts | Sentry in the application, its build or its settings |

It also loads other skills: [`/toolkit:migrations`](migrations.md) for a job that migrates a database,
[`/toolkit:security`](security.md) for access, tokens, webhooks and values of users in commands, and
[`/toolkit:side-effects`](side-effects.md) for scheduled jobs, queues and retries.

## What it asks

- Before something that holds data is deleted or replaced.
- Before a right is widened.
- Before a check that sends a file to a server, such as `glab ci lint`, or reads a live environment, such as
  `terraform plan`.
- Which version of a tool or platform runs, when it cannot find out. It may also use what works in the older one and say
  so.

## What it changes

It writes and changes the files of the task and runs checks that change nothing. It never deploys, applies, publishes or
deletes. When you ask for a review, it edits nothing unless you ask.

## Example

```text
Write a Dockerfile for this service and a workflow that builds it for every pull request
```

Claude reads a similar file of your project and the files on Docker and GitHub Actions, pins the image and the actions,
and runs the checks that are installed. The summary says what the workflow will do and what you have to set up first.

## Limits

- It does not deploy. The command is yours to run.
- Zabbix and Sentry settings have no check without a server, and the summary says so.
- A missing tool means that its check did not run.

## Related

- [`/toolkit:migrations`](migrations.md), [`/toolkit:security`](security.md) and
  [`/toolkit:side-effects`](side-effects.md) hold the rules it hands over to.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md),
  [`toolkit:developer`](../agents/developer.md), [`toolkit:reviewer`](../agents/reviewer.md),
  [`toolkit:code-reviewer`](../agents/code-reviewer.md),
  [`toolkit:security-reviewer`](../agents/security-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) load it for CI, containers and infrastructure.
- [Which rules apply](../how-it-works/rules.md).
