# A place

The question of `Place` looks exactly like this, labels in the language of the conversation:

```
Place <number> of <count>: <what it is, in one sentence>. How do you want to go on?

── Where ─────────────────
path:line

── What it does ──────────
the behaviour, in one or two sentences

── If it is wrong ────────
what would go wrong, and who would notice when

── Why so ────────────────
the reason as it is recorded, then its source. Or: no reason is recorded, and what you guess, marked as a guess
```

The source is an answer in this session, the plan with `## Decisions` or `## Notes`, a decision record, `path:line` of a
comment, the hash of a commit, or the date of a line of the history. Name a plan by its title and not by its file name:
for the hooks, an answer to a question that names the plan file is a word on the work on that plan, so "Stop here" would
count as a refusal of it.

A suspected mistake stands under `If it is wrong`, marked as suspected, with `/toolkit:develop`. An answer to a question
comes as one more part at the end, `── Answer ──`, filled like the others. Keep the whole question below 1,800
characters, so that a dialog can hold it.
