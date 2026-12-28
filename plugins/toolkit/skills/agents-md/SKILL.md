---
name: agents-md
description: Create or update a project's instructions for coding agents - a short AGENTS.md that every tool can read, and a CLAUDE.md that imports it. Use when the user asks to set up, write, correct, shorten or merge AGENTS.md or CLAUDE.md, or to add a rule to them. Unlike the built-in /init, which writes CLAUDE.md, it keeps one source file for all tools and never drops a team rule on its own. Not for a report on stale or conflicting prompts (/doctor prompt-audit), a README, architecture documentation, or personal settings and memory.
argument-hint: "[what to add or correct]"
---

# Project instructions for agents

The request: $ARGUMENTS

The text lives in `AGENTS.md` at the root of the repository. `CLAUDE.md` next to it holds one line, `@AGENTS.md`, and
below it only what concerns Claude Code alone. Write the import even when `AGENTS.md` would load without it: any
`CLAUDE.md` or `CLAUDE.local.md` added later would silently switch that off. Do not create a `CLAUDE.local.md`, and
do not use a symlink, which breaks on Windows clones.

## Start here

1. List every `AGENTS.md`, `CLAUDE.md` and `CLAUDE.local.md`, also in subdirectories and `.claude/`, with `ls -l`: it
   shows a symlink, which otherwise looks like a second file with the same text.
2. If there is any, or the repository holds several packages, read `${CLAUDE_SKILL_DIR}/references/existing-files.md`
   before anything else. It says which of these files Claude Code really loads and how to change them without losing
   a rule. If the read is refused, say so in the summary.

If the request names one thing to add or correct, do that and leave the rest of the file alone. Mention other problems
you saw in a sentence.

## What belongs in the file

Every line is loaded in every session, so it has to earn its place: an agent could not find it in the code, or would
not think of looking and would then do the wrong thing.

| Write | Leave out |
| --- | --- |
| the exact commands that check a change, and how to run **one** test | a directory tree, the list of technologies, an architecture overview |
| commands that destroy data or deploy, with the condition under which they are allowed | what a manifest or a neighbouring file shows at once |
| traps when starting the project: a variable that nothing loads, a service that has to run | a history of what the project used to do |
| generated files and their source, places that mislead: dead code that looks alive, an old pattern not to copy | what the linter, formatter or compiler already reports |
| conventions that no tool enforces | general advice, such as "write clean code" |
| decisions with their reason, and boundaries: what not to touch, whom to ask | secrets, personal paths, commands of a Claude Code plugin: other tools and people read this file too |

A habit becomes an entry only when it repeats across the code, no linter guards it and the file next door does not
show it. One occurrence is not a convention.

Usually 30-80 lines are enough, and 200 is the limit, because longer files are followed less well. A small project may
need 15. Use only the headings that have content. A procedure of many steps belongs in a document or a skill, with one
line here that says when to read it. A rule without exceptions, such as a forbidden command, is safer as a hook or a
deny rule: say so in the summary, but keep the line.

The shape, not a template to fill in:

```markdown
# Orders

Takes orders from the shop and passes them to the warehouse. Invoices are a separate service.

## Checks

- Everything CI runs: `make ci`
- One test: `pytest tests/test_stock.py::test_reserve -p no:randomly`
- `make seed` empties the database in `DATABASE_URL`. Run it only against a local one.

## Boundaries

- `src/client/` is generated from `openapi.yaml`. Change the YAML and run `make client`.
- `v1/` looks unused, but the scanners in the warehouse call it.

## Conventions

- Quantities are integers in the smallest unit. Floats lost stock in the past.
```

## Collect the facts

1. Read what defines the checks: the CI configuration, manifests with their scripts, the Makefile, linter
   configuration. Then contributing guides, decision records, `.env.example`, and a few source files and tests from
   the main parts. Never open `.env` or another file with live secrets.
2. Take every claim from a file you read. When sources disagree, what CI and configuration enforce wins over the
   README. Write the right value into the file, such as the Node version, because agents read the README too. Leave
   the README itself out of the file, and offer in the summary to correct it.
3. Run the check commands you are going to list, including the one for a single test: a wrong command misleads every
   later session. Read what a script does first. Do not run one that deploys, writes to a database, calls a live
   service or installs packages. If a tool is missing here, list the project's command and say it was not run.

## Write

**No instruction files yet:** show the text of both files, then ask.

**A file exists:** change nothing yet. Sort its statements the way `existing-files.md` describes, show the list of
changes, and ask. An entry the user dictated in the request is already approved, so add it straight away. If an existing
line says otherwise, change that line instead of adding a second one that contradicts it.

Every question is an AskUserQuestion call in the language of the conversation, never plain text: write it (Recommended),
change something, talk it through. The question holds the list of changes, because the dialog can hide what you printed
before. A dialog that closed by itself is not a yes. **Several parts in a question:** each under `── Label ──`, filled
with `─` to 26 characters, after an empty line, items with `•`, no Markdown outside exact texts. One or two sentences
stay plain. Where the tool does not exist, as in `claude -p`, end your turn with the question.

Some facts are in nobody's code: a frozen module, who approves a migration, the format of branch names. Ask about them
only when something in the repository suggests there is an answer and it would change what an agent does. Put them into
the same call, each with the answer you propose first. Do not write a guess into the file as if it were a fact.

Then read the result once as an agent that knows nothing about the project, and cut each line that would not change
what it does. This applies to lines you wrote. Lines the team wrote are cut only after a yes.

## Summarise

In a few lines: which files changed, which commands you ran with what result and which you did not run, and
disagreements you found in the repository. Leave the changes uncommitted: `toolkit:submit` asks about the commit.
