---
name: devops
description: Rules for images, pipelines, infrastructure and monitoring, also next to the skill for a language. Use when writing, changing, fixing or reviewing a Dockerfile, compose.yaml, .github/workflows, .gitlab-ci.yml, Kubernetes manifests, Helm charts, Terraform or OpenTofu (.tf), shell scripts, a Makefile, nginx or Apache, Prometheus, Alertmanager, OpenTelemetry, Zabbix or Sentry, or when asked to deploy. Covers the mistakes that are easy to miss - versions, secrets, rights, caches, health checks, limits, state, rollout and the way back. It writes and checks files and names the command, it never deploys. Not for schema changes, which are in migrations.
---

# DevOps: pipelines, images, infrastructure

**These are rules, not the whole work.** When the user wants the change itself and `toolkit:develop` is not at work yet,
load it too: it asks before it changes such a file, runs the checks and has the result judged.

**Write files and check them. Never deploy, apply, publish or delete, also not in a test environment.** When the task
asks for it, finish and check the files, and give the user the exact command with what it will change.

Project instructions and the user's own skills win over this file, and the form of the files that are there wins over
the examples. Do not add a tool, a stage, an environment or a file that the task does not need. When reviewing, use the
same rules as a checklist, report what the change breaks, and edit nothing unless asked.

## Before writing

1. Read a similar file of this project from end to end, and keep its form.
2. **Find the versions that really run**: of the tool, the platform and the runner, from lock files, the pipeline or the
   documentation of the project. The references name the version from which a feature exists. When the version is not to
   be found, ask, or use what also works in the older one, and say so.
3. Find out who runs the file and with which rights: a pull request of a stranger, a job on `main`, a person with access
   to production, a schedule.
4. Read the references whose row matches the files, and no others. Load a row that names a skill with the Skill tool.
   The skill for a language comes on top when the task also changes code, such as a health endpoint.

| The task involves | Read |
| --- | --- |
| a Dockerfile, `.dockerignore`, Compose | `${CLAUDE_SKILL_DIR}/references/docker.md` |
| `.github/workflows`, an action | `${CLAUDE_SKILL_DIR}/references/github-actions.md` |
| `.gitlab-ci.yml` and what it includes | `${CLAUDE_SKILL_DIR}/references/gitlab-ci.md` |
| Kubernetes manifests, Helm charts, Kustomize | `${CLAUDE_SKILL_DIR}/references/kubernetes.md` |
| Terraform or OpenTofu, `.tf` files, modules, state | `${CLAUDE_SKILL_DIR}/references/terraform.md` |
| a shell script, a script inside a pipeline or image that is longer than a few lines, a Makefile | `${CLAUDE_SKILL_DIR}/references/shell.md` |
| nginx or Apache | `${CLAUDE_SKILL_DIR}/references/web-server.md` |
| metrics, Prometheus, Alertmanager, an OpenTelemetry SDK or collector | `${CLAUDE_SKILL_DIR}/references/monitoring.md` |
| Zabbix templates, items, triggers, agents | `${CLAUDE_SKILL_DIR}/references/zabbix.md` |
| Sentry in the application, its build or its settings | `${CLAUDE_SKILL_DIR}/references/sentry.md` |
| a job that migrates a database, or the order of a migration and a release | the `toolkit:migrations` skill |
| who may do what in the application, sign-in, tokens, webhooks, shell commands with values from users | the `toolkit:security` skill |
| a scheduled job, a queue, retries, work that must not happen twice | the `toolkit:side-effects` skill |

## While writing

- **Pin what comes from outside**: images, actions, modules, charts, tools that a script downloads. The strongest pin is
  a digest or a commit. Say what renews it, because a pin that nobody renews keeps its security holes.
- **Take a version, digest or commit from its source**: the registry, the release page, a command. Never from memory.
  When you cannot look it up, say so and leave the line for the user, marked.
- **Secrets come from the store of the platform**, never from the file, a build argument, a command line, a log or a
  default value. A short-lived identity, such as OIDC, is better than a stored key. A secret that was in a commit or an
  image is known: say that it has to be replaced.
- **Least rights**: each job, role, container and token gets what it needs, named one by one. Widening a right is a
  decision of the user.
- **A cache may be empty, old or written by somebody else.** The work succeeds without it, and it holds no secret.
- **Ready is not alive.** Readiness may look at what the service needs. A check that leads to a restart looks only at
  the process itself, or one slow database restarts everything.
- **Everything that runs has an end**: a time limit for a job, a request and a stop, a limit for memory, a size for
  logs, a period for old artifacts, images and metrics.
- **State outlives the file.** Before you rename or remove something, find out what happens to its data: a volume, a
  resource in the state, a claim, the history of a metric. When something would be deleted or replaced, stop and ask.
- **During a rollout the old and the new version run side by side**, with the same database, queues and configuration.
- **A step that fails has to fail the job.** Look for pipes, `|| true`, `allow_failure` and conditions that hide it.
- **A schedule has a lock and its reason.** Two runs can overlap, and one can be missing.
- **What is still missing stops with an error.** A value to fill in, a secret, an approval in the settings: let the file
  refuse to go on without it, where the tool can do that. A plausible example goes live unnoticed.
- Take limits, time limits and thresholds from a measurement or from the project. Otherwise mark them as a start value
  and say what to measure.

## Before finishing

1. Run what checks the files and changes nothing. A tool that is missing is not a reason to skip the point: say which
   one was missing and which command the user or the pipeline can run. Do not install it unasked.

   | Files | Checks |
   | --- | --- |
   | Dockerfile, Compose | `docker build --check`, `hadolint`, `docker build`, `docker compose config -q` |
   | GitHub Actions, GitLab CI | `actionlint`; `glab ci lint` only after a yes, because it sends the file to the server |
   | Kubernetes, Helm, Kustomize | `kubeconform -strict`, `helm lint --strict`, `helm template`, `kubectl kustomize` |
   | Terraform, OpenTofu | `fmt -check`, `init -backend=false`, `validate`; `plan` only after a yes, because it reads the live environment |
   | Shell, Makefile | `shellcheck`, `bash -n`, `make -n` |
   | nginx, Apache | `nginx -t`, `apachectl configtest`, in a container of the same version |
   | Prometheus, Alertmanager, OpenTelemetry | `promtool check` and `promtool test rules`, `amtool check-config`, `otelcol validate` |
   | Zabbix, Sentry | none without a server: say so |

   A check that sends the file to a server, or reads a live environment, needs a yes of the user.
2. A linter knows the syntax, not the effect. Try the behaviour where that is possible without a live environment, also
   once the way it fails.
3. In the summary name **what the change does the next time the pipeline runs or somebody deploys, and how to go back**,
   also what going back does not bring back, such as deleted data.
4. Then name what a person has to do first, such as creating a secret or a right, and what was not checked.
