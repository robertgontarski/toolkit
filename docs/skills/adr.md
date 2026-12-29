# /toolkit:adr

`/toolkit:adr` writes down one architecture decision with its reasons, in the folder and format of your project.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:adr <the decision>` |
| Loads by itself | Yes, but only when you ask for a record, such as "write an ADR" or "record this decision" |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/adr/SKILL.md) |

## When to use it

Use it for a decision that is costly to reverse and whose reason somebody will need in a year, such as a module boundary,
a new dependency or a contract that other teams rely on. Use it too to change the status of a record.

It is not for options that are still open, which [`/toolkit:decide`](decide.md) weighs, and not for a plan, meeting notes
or a description of how something is built. A tuned value, a formatting rule or a bug fix belongs in a comment, the
README or a commit message.

Only your request starts a record. Other skills and agents may suggest one.

## How it works

`<the decision>` names what was decided. A call without it takes the decision from the conversation, or asks which one is
meant.

Claude checks that the decision deserves a record, finds the folder, template, status words and language that your
project uses, and reads the records on the same subject. It writes a draft of about one screen: the context, the
decision, the options that lost and why, and what follows, with at least one cost. It invents nothing.

## What it asks

Every question is a dialog, see [When it asks](../how-it-works/questions.md).

- Which decision is meant, when the call and the conversation do not say, or which one to record when the request holds
  several.
- `Worth it?`, when the decision does not deserve a record: use the better place, record it anyway, or talk it through.
- `Folder`, when the project has no records: `docs/adr/` with numbered names, another place or format, or talk it
  through.
- A missing reason, option or cost. An answer that it proposes is marked as its own.
- `Status`, when your words leave open whether the decision is taken: still proposed, already taken, or talk it through.
- `Branch`, on a protected branch: a new branch, only show the text, or talk it through.
- `Save?`, with the path and the whole text: save it, change it, only show it, or talk it through.
- `Old record`, when the new one replaces an accepted record: change its status line, leave it, or talk it through.

## What it changes

After your yes it writes one record, and the line for it in the index when your project keeps one. It creates no folder
and no file before that. An existing record is never overwritten, and its text stays as it is: a changed decision gets a
new record, and in the old one only the status changes, after a question of its own. It does not commit.

## Example

```text
/toolkit:adr Keep the rate limit in process memory
```

Claude reads your records, asks for the reason or the lost option when nothing gives it, and shows the whole text in
`Save?`. After your yes it names the path, the status and what is still open.

## Limits

- One record holds one decision, so that it can be replaced alone.
- The status stays `proposed` until you say that the decision has been taken.
- On a protected branch a hook refuses the file.
- Without the dialog tool, as in `claude -p`, it ends its turn with the text and the question, and writes no file.

## Related

- [`/toolkit:decide`](decide.md) compares options before the record.
- [`/toolkit:submit`](submit.md) commits the record.
- [`/toolkit:plan`](plan.md) and [`/toolkit:develop`](develop.md) name decisions that may deserve one.
