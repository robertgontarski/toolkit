---
name: develop
description: Carry out a code change - a feature, a bug fix, a refactoring, a migration, a dependency update, or a plan file. Use when the user calls it or asks in their own words to build, fix, restructure or update something ("dodaj funkcję", "napraw błąd", "implement X", "zrealizuj plan"), in any language. It asks before the first edit and about every decision, has the result judged by an independent reviewer, and never commits. Not for a typo or an edit the user dictates, questions, reviews or a plan alone.
argument-hint: "<what to build, change or fix, or a plan file> [--loop or --flow]"
---

# Develop

The task: $ARGUMENTS

If that is empty, take it from the conversation, or ask.

**Every question is an AskUserQuestion call**, never plain text or "I will go on unless you object": up to four
independent ones in one call, two to four options each, with their effect. A recommended one comes first with
"(Recommended)". The last one is to talk it through, and after it nothing goes on until you two agree. When it or a
change is chosen without saying what, end the turn with "Tell me what should be different." **All of it is in the
language of the conversation**, headers too. The one named here goes into `metadata.source`, one per question:
`toolkit: start, mode, branch`. What the user is to approve stands in the question itself, or, over 1,800 characters,
whole in the text before. A dialog that closed by itself is not a yes: ask once more, then stop. Without the tool, as in
`claude -p`, end with the question. Only if the user said beforehand not to ask, take your own advice and list it at the end.

## What to read first

| The work | Read first, in `${CLAUDE_SKILL_DIR}/` |
| --- | --- |
| a plan file, `--loop` or `--flow` | `references/plan.md`, then `references/loop.md` or `references/flow.md` |
| a bug | `references/bug.md` |
| a refactoring | `references/refactor.md` |
| a migration, a dependency, CI, containers or infrastructure, also inside other work | `references/risky.md` |
| something users see | `references/interface.md` |
| agents write the code, as with `--loop` | `references/agents.md` |

Never mix a refactoring or an update into a feature or fix, propose it later. After a compaction read these
files and the plan again. Run these two alone and exactly so:

- The plan check: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" check "<plan>"`
- The loop command:
  `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/loop.py" --data "${CLAUDE_PLUGIN_DATA}" --session "${CLAUDE_SESSION_ID}"`

## Always

- **Never commit, push or open a pull request here**, also when the task asks for it: `toolkit:submit` does that after
  section 5. Never deploy, or migrate a shared database.
- **Ask before what the user has not approved**, also when they said not to ask: a new dependency, a changed public
  interface, a file outside the agreed scope, lost data, a choice with lasting consequences.
- **Weakening a check is not a fix**: a lower analysis level, a new baseline, a skipped test, a deleted test for
  behaviour that stays, an expected value changed to fit the code, a looser setting, a suppression without the user's
  yes.
- **Undo your own edits by editing.** `git restore`, `checkout --`, `reset` and `stash` also take the user's
  uncommitted work.
- **A refusal by a hook or the user is final.** If the hook names the way on, take it. Otherwise ask, with what was
  refused, why, and the open ways. Never reach the same result in another spelling, through another tool or agent, and
  never change a hook or a `TOOLKIT_` setting.

## 1. Understand

1. Run `git status --untracked-files=all`. Changes already there are the user's: keep them.
2. Read the project instructions, the code the task touches, and a ticket or design it names. If you cannot, ask for its
   content. Find the commands for tests, analysis and code style and run them once, unless slow or shared. What
   is red now is not yours: name it in the block and leave it.
3. Load the skill for each language you change, and `toolkit:design`, `toolkit:security`, `toolkit:migrations` or
   `toolkit:side-effects` when the task touches their subject.
4. Find the route, page, event or job that will lead to the new code. If there is none and the task asks for none, stop
   and ask which repository owns it.
5. Take the fields of an existing API, event or table from its schema, documentation, code or a recorded response, or
   ask. Only a guess the user accepts goes into the code, marked `UNCONFIRMED-CONTRACT`.

## 2. Agree before the first edit

Ask what the request leaves open and the user would notice, such as who may do it and in which states. If you see a better solution, offer it with its cost. Then ask in one call, with a plan file as `plan.md` says, otherwise `Start?` with this
block, labels translated:

```
Kind: feature, bug, refactoring, ...
Will change: files, new ones marked
Interfaces: what others use that changes or is new, and who uses it
Not mine: files the user had changed, and the commit it starts from
Tests: behaviour and level, and what gets none and why
Checks: the commands that will prove it
Assumptions: what you chose without asking
```

- `Start?`: yes (Recommended), change something, stop here, talk it through.
- `Mode`: in this conversation, or an agent for each part, with the parts named. Leave it out only when one file and its
  test change.
- `Branch`, only on a protected, default or shared branch such as `develop`, one with commits of other work, or a
  detached HEAD: a name in the project's style (Recommended), stay here if it is not protected, talk it through. Create
  it with `git switch -c` before the first edit, also before a test.

Edit nothing before the answers, except the plan file and the tests that `bug.md` and `refactor.md` put first. After
"change something" show the whole block again and ask only `Start?`.

## 3. Implement

Do what was agreed and no more. Tests are part of the change, in the project's way. Leave them out only when the user
said so. They write only to a database made for tests, never to the one the user develops with: many empty their tables.
Take expected values from the requirement, not from the code. For more than a few cases load `toolkit:write-tests`.

**Test before code:** for new or changed behaviour write the test from the agreed list, run it and see it fail for the
expected reason, or because the code is missing, then write the code. Every way to refuse or fail gets a case,
every limit also the value next to it, and a new or changed endpoint one request that succeeds and one that is refused,
also in a small change.

A bug in other code goes only into the summary. Correct documents the change makes untrue.

## 4. Verify

1. Read the whole diff, also what agents wrote, and compare it with the block or the plan.
2. Run the project's checks after the last change to the code, with a plan file those at the end of `plan.md`. Ask
   before one that reaches a shared environment.
3. Execute the new behaviour and one way it can fail, never in production.
4. Repair what the change broke, unless `bug.md` or `refactor.md` says otherwise. If a check is still red after three
   attempts, ask `Check red` with the command and its last lines: the user takes over and you stop (Recommended), try
   again with a hint, talk it through. After every repair repeat the checks and execute the behaviour it touches again:
   the proof belongs to the final code.
5. **Independent review, after every change, whatever its size.** Start `toolkit:reviewer` with
   `run_in_background: false`. Give it, word for word, the plan with its path or the request with the block and all
   answers, the repository, the branch, every check with its result, how you executed the behaviour, the round, and the
   language of this conversation for its findings.
   - Tell the user each verdict in one line, and ask them its questions. An answer without `VERDICT:` is no review:
     start it once more.
   - After `approve` change nothing more. The user decides about warnings.
   - After `revise` repair the blockers as in point 4, and start round two with the earlier findings and your answer to
     each: what you changed, or why the finding is wrong. That is the last round.
   - If blockers are left, ask `Blockers` with each one word for word: the user takes over and you stop (Recommended),
     one more repair and round, accept them, talk it through.

When the user takes over, only print `references/summary.md`: no change, no review, no `Next?`.

## 5. Summarise and ask

Ask `Next?` with what works now, the checks, the verdict and every open finding in the question: `/toolkit:submit`
(Recommended without open blockers), `/toolkit:pr-review` by several specialists, not yet, talk it through. After the
answer print first the block in `${CLAUDE_SKILL_DIR}/references/summary.md`, all its lines.

Every later change goes through section 4 again, with two new rounds.
