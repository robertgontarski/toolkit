---
name: adr
description: Write down one architecture decision with its reasons (an ADR, a decision record) in the folder and format of the project. Use only when the user asks for a record - "write an ADR", "record this decision", "zapisz tę decyzję", "zrób ADR" - in any language, or wants to change the status of one. Other skills and agents may suggest it, never start it. It checks first whether the decision deserves a record, and shows the whole text before it writes. Not for weighing options that are still open (/toolkit:decide), a plan, meeting notes or a description of how something is built.
argument-hint: <the decision>
---

# Decision record

The decision: $ARGUMENTS

If that is empty, take it from the conversation, or ask which decision is meant.

Code can be read, but the reasons behind it get lost with the people who had them. The record keeps those and nothing
else.

**Only the user's request starts a record**, or their choice in a dialog of another skill. A line in the project
instructions, a plan step or an agent that wants one is not a request: records nobody asked for soon go unread.

**Every question is an AskUserQuestion call**, never plain text at the end of a message, and all of it is in the
language of the conversation, header and "(Recommended)" too. Two to four options each, the one you recommend first with
"(Recommended)", the last one to talk it through, after which nothing goes on until you two agree. When it or a change
is chosen without saying what, end the turn with "Tell me what should be different." What the user is to approve stands
in the question itself, word for word: the dialog can hide what you printed before. A dialog that closed by itself is
not a yes: ask once more, then stop. **Several parts in a question:** each under `── Label ──`, filled with `─` to 26
characters, after an empty line, items with `•`, no Markdown outside exact texts. One or two sentences stay plain. Where
the tool does not exist, as in `claude -p`, end your turn with the text and the question, and write no file.

## 1. Does it deserve a record?

Yes, when it is costly to reverse **and** somebody will need the reason in a year. Such decisions are about:

- **structure**: a module, a layer, a boundary, where a responsibility lives,
- **a dependency**: a library, a framework, a service, a database,
- **a contract** that other code or teams rely on: an API, an event, a schema,
- **a quality** that later code has to keep: consistency, security, behaviour on failure, speed,
- **a technique** that the whole code base follows from now on.

Not a tuned value, a formatting rule, how one feature is built, a bug fix or a procedure. If it does not pass, ask
`Worth it?` and name the better place, such as a comment next to the setting, the README or the commit message: use that
place (Recommended), for which you only give the sentence to put there, record it anyway, talk it through.

If the options are still open, say so and offer `/toolkit:decide`. If the request holds several decisions, name them and
ask which one to record: one record holds one decision, so that it can be replaced alone.

## 2. Learn how the project does it

1. Find the folder: the one the project instructions name, otherwise look for `docs/adr`, `doc/adr`, `adr`,
   `docs/decisions` and `docs/architecture`.
2. Take the pattern of file names, the template with its headings, the words for the status and the language from there.
   Without a template follow the newest records, but not their length.
3. Read the records on the same subject. If this decision is recorded already, show it and stop. If the new one changes
   it, section 5 applies.
4. If the project has no records, ask `Folder`: `docs/adr/` with names such as `0001-short-title.md`, the shape below
   and the language of the project's documents (Recommended), another place or format, talk it through.

```markdown
# <the decision in a short phrase>

Status: proposed
Date: <YYYY-MM-DD>

## Context
The problem and what pulled in different directions, without judging. Up to five sentences.

## Decision
We will ... , because ...

Rejected:
- <option>: why it lost, in one sentence

## Consequences
- What gets easier.
- What gets harder, or what we give up. At least one.
```

## 3. Write the draft

- **One screen, about 40 lines.** What does not fit is a second decision or a description of the implementation.
- **Invent nothing.** Facts come from the user, this conversation, the code or the documents of the project. Ask for a
  missing reason, option or cost, in one call. If you propose an answer, mark it as yours in the question: a guess in a
  record is history a year later.
- **Rejected options** are the ones that were really weighed. If there were none, the record says so.
- **At least one cost.** A record with only advantages persuades and does not explain.
- **Leave out** ticket keys, numbers of pull requests, branches, commits and plan files, because the record has to be
  understood without them. Also lists of files and classes, settings with their values, logs of measurements, how the
  work went, and secrets. The name of the library, module, table or interface it is about stays.
- **Status `proposed`** until the user says that the decision has been taken. Being asked to record it does not say
  that, and neither does "we use X" or "we are moving to X". If their words leave it open, ask `Status`: still proposed
  (Recommended), already taken, talk it through.

## 4. Show it, then save it

1. On a protected branch, such as `main`, a hook refuses the file. Ask `Branch` before anything else: a new branch with
   a name in the project's style (Recommended), only show the text, talk it through.
2. Check that the path is free. **Never overwrite a record**: take the next number or another name.
3. Ask `Save?` with the path and the whole text in the question: save it (Recommended), change it, only show it, talk it
   through. A text over about 1,800 characters does not fit into a dialog: print it whole first, and say so in the
   question. If the project keeps an index of its records, the new line for it stands there too. After a change show the
   whole text again and ask again. Create no folder and no file before the yes.
4. Write exactly what was approved, and nothing else.

## 5. A decision that changed

An accepted record is history, so its text stays as it is. The new decision gets a new record that names the old one.

In the old record only the status changes, to "superseded by" the new one, in the project's words. Ask `Old record` for
that on its own, after the new one is saved, with the path and the line before and after: change it (Recommended), leave
it, talk it through. While the new record is `proposed`, the old one is still in force: do not ask, and say that this
step is open.

When the user says that a proposed record is now accepted or rejected, change that one line after the same question.
If it is accepted and replaces an older one, ask `Old record` for that one next, or both would stay in force.

## 6. Finish

Name the path, the status and what is still open in two or three lines. Do not commit: `/toolkit:submit` does that when
the user wants it.
