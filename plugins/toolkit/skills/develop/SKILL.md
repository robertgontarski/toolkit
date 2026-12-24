---
name: develop
description: Develop a code change from start to finish - detect the stack, plan, implement, verify, summarise. Run it only when the user calls it or agrees to it. When the user asks for a larger change, such as a new feature or work across several stacks, propose it in one sentence and wait for the answer. Do not propose it for small edits, questions or reviews.
argument-hint: <what to build, change or fix>
---

# Develop

The task: $ARGUMENTS

If the user neither called this skill nor agreed to it, propose it in one sentence and stop.

If the task is empty, take it from the conversation. If there is none there either, ask what to do and stop.

## Modes

`--loop` and `--flow` anywhere in the task are not part of it. Both work through a plan file without stopping between the
steps, and end with the same section 4. Read `${CLAUDE_SKILL_DIR}/references/plan.md` first, then:

- `--loop`: `${CLAUDE_SKILL_DIR}/references/loop.md`. This conversation does the steps.
- `--flow`: `${CLAUDE_SKILL_DIR}/references/flow.md`. A workflow gives every step to an agent of its own.

These files name two commands. Run each one alone and exactly in this form:

- The plan check: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" check "<plan>"`
- The loop command: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/loop.py" --data "${CLAUDE_PLUGIN_DATA}" --session "${CLAUDE_SESSION_ID}"`,
  followed by what it should do.

## 1. Understand

1. Run `git status`. Changes that are already there belong to the user: keep them, and tell them apart from
   yours in the summary.
2. Read the project instructions and the code the task touches. Find the commands the project uses for tests,
   static analysis and code style.
3. Detect the stack of the files that will change, from their extensions and the nearest package manifest. A
   repository can hold several stacks, and only those the task touches count.
4. For each of them, check whether the available skills include one for that language. If not, work from the
   project's own conventions and say so in the summary. `toolkit:design` and `toolkit:side-effects` apply to every
   language.

Ask the user only when the answer changes what gets built and the code does not settle it. Put all questions
in one message, each with the answer you recommend.

## 2. Plan

Choose the simplest change that does the job. If you see a better solution than the one asked for, recommend it
with its cost, and let the user decide when it widens the task.

Before the first edit, tell the user in a few lines what you will change and where. When the request leaves
behaviour open, add a line that starts with "Assumptions:" and names what you chose, such as which states allow
the action. A longer change also gets its list of steps.

Then go on without waiting, unless the plan contains a decision that is the user's: a new dependency, a change
to a public interface, a migration that can lose data, or a scope wider than the request.

## 3. Implement

When a command or a file is refused, do not reach the same result another way, such as through a container or
another interpreter. Continue without it and name it in the summary.

Do the work in this conversation. Load the language skill before writing code, and read only the references and
shared skills the task needs.

Agents cost more and rarely give a better result, so use the `toolkit:developer` agent only when the user asks for
agents, or when the work does not fit in one conversation. The same small change in 60 files fits, and so does a
feature of 1,500 lines in two languages. When you do use agents, there are two ways to split the work:

- **Large, independent parts**, such as one per language, with an interface that can be fixed up front. Start one
  agent per part, at the same time.
- **The same change in very many files.** Do not read them all, or this conversation fills up anyway:
  1. Search for the forms the old code takes, and read one file of each form.
  2. Make the change here in one file of each form and check it.
  3. Give each agent its own group of files, those examples, and the order to report every file that did not match
     any of them.

The agent does not see this conversation. Give it the goal, the files or directory it owns, the decisions
already made, the exact interface it shares with other parts, and the commands that verify its part. Do not
repeat language rules, it loads them itself. Leave the design inside its part to the agent. Agents that run at
the same time never share a file.

If an agent stops on a decision, settle it or ask the user, then continue that agent.

## 4. Verify

1. Read the whole diff yourself, including what agents wrote. An agent's report is a claim, the diff is the
   evidence. Compare it with the task: nothing missing, nothing extra. Only for the same change made by agents in
   very many files, do this instead: search for what is left of the old form, compare the list of changed files with
   the list of files to change, and read every file an agent reported as different and a few others from each group.
2. Run the project's checks on the result as a whole, even if agents ran them on their parts.
3. Execute the new behaviour and one way it can fail.
4. Fix what the change broke and check again. If the same check still fails after three attempts, stop and
   report what you know.

Never weaken a test or a rule to make a check pass.

## 5. Summarise

Keep it short, with the result first:

- what works now that did not before,
- the checks you ran and their outcome, what was not checked, and any command or file that was refused,
- assumptions, open questions and recommendations.

Leave the changes uncommitted unless the user asked for a commit.
