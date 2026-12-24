# Existing instruction files and monorepos

## What Claude Code loads

By default, checked against the documentation in December 2026:

| In the working directory or above it | Claude Code reads |
| --- | --- |
| `AGENTS.md` only | `AGENTS.md`, from version 2.1.277, and on some setups, such as Amazon Bedrock, from 2.1.281 |
| `AGENTS.md` and any of `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, without an import | **not `AGENTS.md`**, and nothing says so |
| a `CLAUDE.md` with `@AGENTS.md` | both, also in older versions, and `AGENTS.md` only once |

- In a subdirectory `CLAUDE.md` loads when Claude works on a file there. Once a `CLAUDE.md` exists at the root, an
  `AGENTS.md` in a subdirectory does **not** load by itself: it needs its own `CLAUDE.md` with `@AGENTS.md` beside it.
- An import is relative to the file that contains it, so `.claude/CLAUDE.md` needs `@../AGENTS.md`. It does not work
  inside backticks or a code block. Imported text costs as much context as text in the file.
- Users can change the default with "Project instructions" in `/config`. That setting is personal, so the repository
  should not depend on it.

If the user reports different behaviour, check https://code.claude.com/docs/en/memory. These rules have changed
several times.

## Sort every statement before you change anything

Go through the old text line by line, including directory trees, technology lists and tables. A rule often hides in a
comment there: "frozen, ask before changing" next to a directory name.

| The statement is | What to do |
| --- | --- |
| a fact that the code contradicts: a renamed command, a moved directory, an old version | propose the correction, with the file that proves it |
| something the code shows by itself: a tree, a list of dependencies, an overview of layers | propose to cut it, in a separate list, so the user can refuse only that |
| a rule, an intent, a reason or a warning | keep it word for word, even without evidence in the code |

- Code that breaks a rule does not make the rule a wrong fact. "Messages for clients are in Polish" with English
  messages in the code stays, and the difference goes to the user as a question.
- When you cut a line that holds both, keep the rule and drop only the rest.
- Do not merge, shorten or reword rules to save lines. If the file is over 200 lines because of them, propose moving
  one topic to a document or, for a rule that concerns only some paths, to `.claude/rules/` with `paths`. Only
  Claude Code reads that directory.

Show the user three lists: corrections, cuts, moves. Say how many rules stay unchanged, and ask one question. After
the answer, write only what was accepted. Then compare the old text with the new one, statement by statement, and
check that each missing one is on an accepted list.

## Starting points

**Only `CLAUDE.md`.** Propose to move the text to `AGENTS.md` and leave the import. These stay in `CLAUDE.md` below the
import: lines about features of Claude Code, such as plan mode, compaction, subagents or hooks, and lines with other
`@` imports, because other tools do not follow them. Give `AGENTS.md` a plain pointer to such a document: "Before
changing the queue, read `docs/oncall.md`". Correct sentences such as "guidance for Claude Code" in the moved text.

**`AGENTS.md` and `CLAUDE.md` without an import.** Tell the user that Claude Code has been ignoring `AGENTS.md`. Merge
into `AGENTS.md`: identical rules once, everything that exists in only one file kept. When the two contradict each
other, look at the code. For a fact, the code decides. For a rule, the user does, and until then keep the version from
`CLAUDE.md`, which Claude has been following, and name the choice.

**`CLAUDE.md` is a symlink to `AGENTS.md`.** It works, so change the text in `AGENTS.md`; the edit tools refuse to
write through the link. Propose to replace the link with a file that holds the import, because a Windows clone can turn
the link into a text file with only a path in it. Remove the link before writing the new file, or you overwrite
`AGENTS.md`.

**`CLAUDE.local.md` exists.** It is one person's file: do not edit, move or commit it. The import in `CLAUDE.md` keeps
`AGENTS.md` loading despite it.

**Rules of other tools**, such as `.cursor/rules` or `.github/copilot-instructions.md`. Read them as a source of team
rules, and leave the files alone.

## Blocks managed by another tool

A block between begin and end markers, or with a note such as "managed by" or "do not edit", belongs to the tool that
writes it. Copy it byte for byte with its markers, including odd spacing, and do not correct or shorten it. The tool
finds its block by file and marker, so before moving one from `CLAUDE.md` to `AGENTS.md`, check in the repository which
file the tool writes to. If you cannot tell, leave the block in `CLAUDE.md` and ask. Then add a line to `AGENTS.md`
that says what the block covers and where it is, or other tools never learn about it.

## Several packages in one repository

- The root file holds what is true everywhere: shared checks, git conventions, a line on where each kind of check
  runs.
- A package gets its own `AGENTS.md` only when its rules or commands differ, and always together with a `CLAUDE.md`
  holding `@AGENTS.md`. Without that second file Claude Code does not see it. Do not repeat the root rules there.
- A package without rules of its own gets no file.
- Moving a package's rules from the root to the package is a move like any other: list it and ask.
- Say in which directory a command runs. `cd services/billing && python3 -m unittest` is clear, `run the tests` is not.
