# Which rules apply

Some rules hold in every session, others come with a language or a subject, and you can add your own.

## Told at the start of a session

The hook [`session`](../hooks/session.md) tells Claude which version of toolkit is active, which hooks you switched off,
on which branch it is, and these rules:

- Every choice or approval of yours is a [dialog](questions.md), never a question in plain text, and a dialog that closed
  by itself is not a yes.
- The whole dialog is in the language of the conversation.
- Commit, push and pull request each need their own yes, and so does every other public change on GitHub or GitLab.
- No commit, tag or pull request credits Claude or another AI.
- Work goes through the skill for it, also when you ask in plain words: a plan, a change or a review. Only a typo or an
  edit you dictate needs none.
- Whoever wrote a plan or a change does not judge it.
- A refusal of a hook is final unless it names the way on, and Claude never changes a `TOOLKIT_` setting.

On a protected branch, while the hook [`edit`](../hooks/edit.md) is on, Claude is also told to ask you for a new one
before the first edit. The hook `session` says all this again after `/clear`, a resume and a compaction, when the first
text may be gone.

These are instructions to Claude. Some have a hook behind them that also refuses or asks:
[`confirm`](../hooks/confirm.md), [`attribution`](../hooks/attribution.md) and [`review`](../hooks/review.md). When you
switch one of these off, its rule is not told either. With `TOOLKIT_HOOKS_OFF=session` nothing is told.

## Rules for a language or a subject

Nine skills hold rules for writing code. Claude loads them when the work needs them,
[`/toolkit:plan`](../skills/plan.md), [`/toolkit:develop`](../skills/develop.md) and the agents that write or review
code load them too, and you can call one by name. [`toolkit:step-checker`](../agents/step-checker.md),
which checks a step of a loop, loads none of them: the final review does that for the whole change. Neither does
[`toolkit:mutation-tester`](../agents/mutation-tester.md), which puts faults into a copy of your code.

| Skill | Used for |
| --- | --- |
| [`/toolkit:go`](../skills/go.md) | Go |
| [`/toolkit:java`](../skills/java.md) | Java, not Kotlin or Android |
| [`/toolkit:php`](../skills/php.md) | PHP |
| [`/toolkit:typescript`](../skills/typescript.md) | TypeScript and JavaScript |
| [`/toolkit:design`](../skills/design.md) | new classes and modules, moving logic, choosing a structure or a pattern |
| [`/toolkit:devops`](../skills/devops.md) | Dockerfiles, pipelines, infrastructure, shell scripts, web servers, monitoring |
| [`/toolkit:migrations`](../skills/migrations.md) | changing the schema of a database that is in use |
| [`/toolkit:security`](../skills/security.md) | who may do what, secrets, untrusted content |
| [`/toolkit:side-effects`](../skills/side-effects.md) | work that cannot be undone or can fail halfway, such as payments and e-mails |

## Which rule wins

You can write skills of your own, for your project or for all your projects. Claude follows them together with those of
toolkit, and where two differ, the earlier one in this list wins:

1. a skill of the project,
2. a personal skill,
3. a skill of `toolkit`.

The order holds in `/toolkit:plan`, `/toolkit:develop`, [`/toolkit:write-tests`](../skills/write-tests.md) and the
agents that write or review. In other work only the language skills and `devops` say by themselves that yours win.

Beside that:

- The language skills and `devops` also say that the instructions of your project win over them.
- In code, the surrounding code decides naming, structure and formatting. It does not excuse a new bug.
- The rules of `design` give way to the skill of the language and to a layout that your project already has.
- [`/toolkit:pr-review`](../skills/pr-review.md) reads the rules of your project as they were before the change under
  review, so a change cannot set the rules for its own review.

A skill of yours says how the work has to look. It does not change what toolkit asks, who reviews, or what an agent may
do. Only a language skill can be replaced, with a sentence such as `Replaces toolkit:php.` in yours.
[Use your own skills](https://robertgontarski.github.io/toolkit/guides/own-skills/) shows how.
