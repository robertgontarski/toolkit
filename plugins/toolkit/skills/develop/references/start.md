# The block of `Start?`

The question of `Start?` looks exactly like this, labels in the language of the conversation:

```
<the question in one sentence>

── Kind ──────────────────
feature, bug, refactoring, ...

── Will change ───────────
• files, new ones marked

── Interfaces ────────────
• what others use that changes or is new, and who uses it

── Not mine ──────────────
• files the user had changed, and the commit it starts from

── Tests ─────────────────
• behaviour and level, and what gets none and why

── Checks ────────────────
• the commands that will prove it

── Assumptions ───────────
• what you chose without asking
```

Every list has one item per line, each with `•`.
