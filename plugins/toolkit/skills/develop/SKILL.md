---
name: develop
description: Develop a code change from start to finish, from a request or a plan file - plan, implement with tests, verify, summarise. Run it only when the user calls it or agrees to it. When the user asks for a larger change, such as a new feature or work across several stacks, or wants a plan file carried out, propose it in one sentence and wait for the answer. Do not propose it for small edits, questions, reviews, or a plan without the change.
argument-hint: "<what to build, change or fix, or a plan file> [--loop or --flow]"
---

# Develop

The task: $ARGUMENTS

If the user neither called this skill nor agreed to it, propose it in one sentence and stop.

If the task is empty, take it from the conversation, or ask what to do and stop.

## Modes

**A plan file** in the task is the contract: its steps in order, none added or left out silently, nothing from
`Out of scope`. Read `${CLAUDE_SKILL_DIR}/references/plan.md` first. It replaces section 2.

`--loop` and `--flow`, anywhere in the task, are not part of it. Both work through a plan file without stopping
between the steps, and write one first if there is none. With both flags, ask which one. Read `plan.md`, then:

- `--loop`: `${CLAUDE_SKILL_DIR}/references/loop.md`. This conversation does the steps.
- `--flow`: `${CLAUDE_SKILL_DIR}/references/flow.md`. A workflow gives every step to an agent of its own.

After a compaction read these files and the plan again. They name two commands. Run each alone and exactly so,
with nothing behind it, not even an `echo`:

- The plan check: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" check "<plan>"`
- The loop command: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/loop.py" --data "${CLAUDE_PLUGIN_DATA}" --session "${CLAUDE_SESSION_ID}"`, followed by what it should do.

## What holds all the time

- **Weakening a check is not a fix**: a lower analysis level, a new baseline, a skipped test, a deleted test for
  behaviour that stays, an expected value changed to fit the code instead of the request, a looser setting, a
  suppression without a reason. If a check can pass only that way, or still fails after three attempts, stop and
  report it.
- **Undo your own edits by editing.** `git restore`, `checkout --`, `reset` and `stash` also take the user's
  uncommitted work.
- **When a command or a file is refused**, do not reach the same result another way, such as through a container or
  another interpreter. Continue without it.
- Do not commit, push, open a pull request, deploy or migrate a shared database unless the user asked for exactly
  that, and never with `--loop` or `--flow`.

## 1. Understand

1. Run `git status --untracked-files=all`. Changes already there belong to the user: keep them, and tell them apart in
   the summary.
2. Read the project instructions and the code the task touches. Find the commands the project uses for tests, static
   analysis and code style.
3. Detect the stack of the files that will change, from extensions and the nearest package manifest.
4. Check whether an available skill covers each language. If not, work from the project's own conventions and say so
   in the summary. `toolkit:design` and `toolkit:side-effects` apply to every language.
5. Find the route, page, event or job that will lead to the new code. If this repository has none and the task does
   not ask for one, stop and ask: the change may belong in another repository. A function asked for by itself needs
   none.

Ask the user only when the answer changes what gets built and the code does not settle it. Put all questions in one
message, each with the answer you recommend.

## 2. Plan

Choose the simplest change that does the job. If you see a better solution than the one asked for, recommend it with
its cost.

Before the first edit, tell the user in a few lines what you will change and where. When the request leaves behaviour
open, add a line that starts with "Assumptions:" and names what you chose, such as which states allow the action. A
longer change also gets its list of steps.

Go on without waiting, unless the plan contains a decision that is the user's: a new dependency, a change to a public
interface, a migration that can lose data, or a scope wider than the request.

## 3. Implement

Do the work in this conversation. Load the language skill before writing code, and read only the references and shared
skills the task needs.

Tests are part of the change: add or update them for the behaviour it touches, the way the project does it. If it has
none, say so instead of adding a framework. Load `toolkit:write-tests` when it takes more than a few cases, or for a
bug, which starts with a test that fails.

Take the fields of an existing API, event or table from its schema, documentation, code or a recorded response.
Without a source, mark the guess with `UNCONFIRMED-CONTRACT` in the code.

Agents cost more and rarely give a better result, so use the `toolkit:developer` agent only when the user asks for
agents, or when the work does not fit in one conversation. The same small change in 60 files fits, and so does a
feature of 1,500 lines in two languages. Split the work in one of two ways:

- **Large, independent parts** with an interface fixed up front, such as one per language: one agent each, at once.
- **The same change in very many files**: do not read them all, that fills this conversation. Search for the forms the
  old code takes, and change and check one file of each here. Give each agent its own group of files, those examples,
  and the order to report every file that matched none.

The agent does not see this conversation. Give it the goal, the files it owns, the decisions already made, the exact
interface it shares with other parts, and the commands that verify its part. It loads the language rules itself.
Agents that run at once never share a file. If one stops on a decision, settle it or ask the user, then continue that
agent.

## 4. Verify

1. Read the whole diff yourself, also what agents wrote. Compare it with the task: nothing missing, nothing extra.
   Only for the same change made by agents in very many files, search for what is left of the old form instead,
   compare the changed files with the list, and read those reported as different and a few from each group.
2. Run the project's checks on the result. With a plan file these are, after the last change to the code, the `check:`
   commands of all steps that are not manual and those under `## Checks`, each once and exactly as written.
3. Execute the new behaviour and one way it can fail.
4. Fix what the change broke and check again.
5. **Independent review** by the `toolkit:reviewer` agent: always with a plan file, otherwise only for more than about
   500 changed lines or when the user asks. Give it, word for word, the plan with its path or the request with your
   assumptions. Add the repository, the branch, the commit the work started from, the files that were already changed
   then, every check with its result, manual steps as done by the user with their line from Notes, and the number of
   the round.
   - Its answer can arrive in a later turn. Until then say only that you are waiting, without a summary.
   - In a loop, run the loop command with `review approve` or `review revise` directly after every verdict, before you
     fix or summarise anything. Without it the loop does not end.
   - After `revise` fix the blockers, repeat the checks, and start round two with the earlier findings and your answer
     to each: what you changed, or why the finding is wrong. That is the last round.

## 5. Summarise

Result first:

- what works now that did not before, and with a plan the steps done and left out, with the reason,
- the checks you ran and their outcome, the verdict of the review, and its open blockers word for word,
- what was not checked, and any command or file that was refused,
- assumptions, guessed interfaces, open questions and recommendations.

When the work is ready, propose `/toolkit:submit`.
