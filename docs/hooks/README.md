# Hooks

Scripts that Claude Code runs at set moments, such as before a command or at the end of a turn. They work in every
session, also when no skill is loaded. Each has a name, with which you can switch it off.
[Contents of the book](../README.md)

## Consent and credits

| Hook | What it does |
| --- | --- |
| [`confirm`](confirm.md) | Asks before every commit, push, pull request and other public change. |
| [`attribution`](attribution.md) | Refuses a text for git, GitHub or GitLab that credits an AI. |

## Commands and files

| Hook | What it does |
| --- | --- |
| [`git`](git.md) | Refuses git commands that reach a protected branch or throw work away. |
| [`commands`](commands.md) | Refuses or asks about other commands that are hard to take back. |
| [`edit`](edit.md) | Judges a file before Claude writes to it. |
| [`format`](format.md) | Runs the formatter of the project in check mode after an edit. |
| [`ide`](ide.md) | Brings the same guards to JetBrains IDEs and to the output file of a local model. |

## The work of a session

| Hook | What it does |
| --- | --- |
| [`review`](review.md) | Has plans and finished work judged by an agent that did not write them. |
| [`session`](session.md) | Tells Claude the rules when a session starts. |
| [`context`](context.md) | Tells you when a conversation gets very long. |
| [`history`](history.md) | Keeps a short digest of every session. |
| [`loop`](loop.md) | Keeps `/toolkit:develop --loop` working until the plan is done. |
| [`answers`](answers.md) | Takes the drawn lines out of an answered dialog. |
