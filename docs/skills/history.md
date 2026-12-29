# /toolkit:history

`/toolkit:history` finds what was decided or done in earlier sessions of this repository, and why. It only reads.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:history [what you want to know]` |
| Loads by itself | Yes, when you ask about earlier work, such as "why did we choose X" or "what did we do last week" |
| Agents | None |
| Needs | `python3`, and the digests that toolkit keeps of your sessions on this machine |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/history/SKILL.md) |

## When to use it

Use it to find an earlier decision, its reason and the session it was made in.

It is not for writing down the current session, which is [`/toolkit:recap`](recap.md), for a record of a decision, which
is [`/toolkit:adr`](adr.md), or for what changed in the code, which `git log` answers.

## How it works

`[what you want to know]` is your question. A call without it takes the question from the conversation, and when there is
none, shows what the newest sessions were about.

Claude searches the digests and recaps of this repository, also those of its other worktrees, with a few stems of the
words that a decision would hold. It searches other repositories only when you ask about them. The answer names what was
decided, what was not chosen, the reason as it is recorded, the date, the branch and the command that resumes that
session. What a digest holds stands in
[the digest of every session](https://robertgontarski.github.io/toolkit/guides/long-sessions/#the-digest-of-every-session).

## What it asks

Nothing.

## What it changes

Nothing. It changes no file, and starts no work from an old session unless you ask for it.

## Example

```text
/toolkit:history why did we choose Postgres for the cache?
```

Claude searches for stems such as the names of the things in your question, and answers with the decision first. When
nothing fits, it says so and how many sessions it searched.

## Limits

- The digests do not hold decisions that were made only in plain text and named in no recap, those from before the
  version of toolkit that records them, or deleted sessions.
- It invents no reason. What it concludes itself is marked as its conclusion.
- A decision says what was true then. Claude checks the code before it says that it still holds.
- `claude --resume` works only while Claude Code still has that conversation.

## Related

- [`/toolkit:recap`](recap.md) writes down a session, and the search reads it.
- [`/toolkit:adr`](adr.md) keeps a decision in the repository, where others find it too.
- [Long sessions](https://robertgontarski.github.io/toolkit/guides/long-sessions/#find-an-earlier-decision).
