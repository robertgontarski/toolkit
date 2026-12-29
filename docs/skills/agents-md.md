# /toolkit:agents-md

`/toolkit:agents-md` creates or updates a short `AGENTS.md` with your project's instructions for coding agents, and a
`CLAUDE.md` that imports it.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:agents-md [what to add or correct]` |
| Loads by itself | Yes, when you ask to set up, write, correct, shorten or merge `AGENTS.md` or `CLAUDE.md`, or to add a rule to them |
| Agents | None |
| Needs | The tools of your project's checks. A command whose tool is missing is listed as not run |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/agents-md/SKILL.md) and its `references/` |

## When to use it

Use it so that every coding agent gets the same instructions from one file, and so that Claude Code really loads it.
Unlike the built-in `/init`, which writes `CLAUDE.md`, it keeps one source file for all tools and never drops a rule of
your team on its own.

It is not for a report on stale or conflicting prompts, which `/doctor prompt-audit` gives, and not for a README,
architecture documentation, or personal settings and memory.

## How it works

`[what to add or correct]` is optional. With it, Claude does that one thing, leaves the rest of the file alone and
mentions other problems in a sentence. A call without it creates the files or goes through the whole text.

Claude lists the instruction files that exist, reads what defines your checks, such as the CI configuration and the
manifests, and runs the check commands it is going to list. It writes only what the code does not show: exact commands,
traps, boundaries and conventions that no tool enforces. Usually 30 to 80 lines are enough, and 200 is the limit. In a
repository with several packages a package gets files of its own only when its rules differ.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- With no instruction files yet: whether to write the text of both, after showing it.
- With a file: the list of corrections, cuts and moves, to write, change or talk through.
- Facts that stand in no code, such as who approves a migration, when the repository suggests that there is an answer.
- For two rules that contradict each other, which one holds.
- Where a block that another tool manages belongs, when it cannot tell which file the tool writes to.

## What it changes

It writes `AGENTS.md` and `CLAUDE.md` after your yes. An entry that you dictated in the request is approved already and
goes in at once. Rules of your team stay word for word. It creates no `CLAUDE.local.md` and no symlink, and it commits
nothing.

It runs none of the commands that deploy, write to a database, call a live service or install packages, and it never
opens `.env` or another file with live secrets.

## Example

```text
/toolkit:agents-md never edit the generated client in src/client/
```

Claude reads the existing files and adds this rule. When a line there says otherwise, it changes that line instead. It
names the files it changed and leaves them uncommitted.

## Limits

- It keeps no directory tree, list of technologies or architecture overview, because an agent finds those in the code. It
  cuts such lines of yours only after your yes.
- A rule without exceptions is safer as a hook or a deny rule. It keeps the line and says so.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question.

## Related

- [`/toolkit:doctor`](doctor.md) finds instruction files that Claude does not load.
- [`/toolkit:plan`](plan.md) offers this skill when the instructions are missing or wrong.
- [`/toolkit:submit`](submit.md) commits the files.
