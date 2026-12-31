# Skills

Instructions that Claude follows in your conversation. Claude loads a skill on its own when the task matches, and you can
also call it by name. [Contents of the book](../README.md)

## From a task to a pull request

| Skill | What it does |
| --- | --- |
| [`/toolkit:plan`](plan.md) | Writes an implementation plan to a file, after you approved the goal, and has it judged. |
| [`/toolkit:develop`](develop.md) | Carries out a change with its tests, has it judged, and never commits. |
| [`/toolkit:pr-review`](pr-review.md) | Reviews a pull request, a branch or your local change with several specialists. |
| [`/toolkit:submit`](submit.md) | Commits, pushes and opens the pull request, with a question before each. |

## Along the way

| Skill | What it does |
| --- | --- |
| [`/toolkit:adr`](adr.md) | Writes down one architecture decision with its reasons, only when you ask. |
| [`/toolkit:agents-md`](agents-md.md) | Creates or updates your project's instructions for coding agents. |
| [`/toolkit:decide`](decide.md) | Helps you choose between options by your own goals and arguments. |
| [`/toolkit:discover`](discover.md) | Thinks an unclear problem or business need through with you, before anything is built. |
| [`/toolkit:doctor`](doctor.md) | Checks whether toolkit works on your machine and gives the fix for each gap. |
| [`/toolkit:explain`](explain.md) | Explains a module, a flow or a repository to someone who is about to change it. |
| [`/toolkit:history`](history.md) | Finds what you decided or did in earlier sessions, and why. |
| [`/toolkit:recap`](recap.md) | Writes down the session, so that a fresh one can go on. |
| [`/toolkit:tour`](tour.md) | Takes you through the riskiest places of your finished change, and why each was done so. |
| [`/toolkit:write-tests`](write-tests.md) | Writes tests in the style of your project and reports the bugs they find. |

## Rules for writing code

| Skill | What it does |
| --- | --- |
| [`/toolkit:design`](design.md) | Design rules for any language: layers, types, names and patterns. |
| [`/toolkit:devops`](devops.md) | Rules for images, pipelines, infrastructure and monitoring, without ever deploying. |
| [`/toolkit:go`](go.md) | Rules for Go, on the mistakes that are easy to miss. |
| [`/toolkit:java`](java.md) | Rules for Java and Spring, on the mistakes that are easy to miss. |
| [`/toolkit:migrations`](migrations.md) | Rules for changing the schema of a database that is in use. |
| [`/toolkit:php`](php.md) | Rules for PHP, on the mistakes that are easy to miss. |
| [`/toolkit:security`](security.md) | Rules for access, accounts, secrets and untrusted content. |
| [`/toolkit:side-effects`](side-effects.md) | Rules for payments, messages, jobs and other work that cannot be undone. |
| [`/toolkit:typescript`](typescript.md) | Rules for TypeScript and JavaScript, on the server and in the browser. |

## Optional plugins

| Skill | What it does |
| --- | --- |
| [`/toolkit-jira:issues`](issues.md) | How Claude reads an issue and changes one safely. |
| [`/toolkit-confluence:pages`](pages.md) | How Claude reads a page and changes one without losing its macros. |
| [`/toolkit-local-models:delegate`](delegate.md) | How Claude hands work to a model of your own and checks what it answers. |
