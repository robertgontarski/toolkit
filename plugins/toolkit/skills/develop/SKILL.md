---
name: develop
description: Develop a code change from start to finish - detect the stack, plan, implement, verify, summarise. Run it only when the user calls it or agrees to it. When the user asks for a larger change, such as a new feature or work across several stacks, propose it in one sentence and wait for the answer. Do not propose it for small edits, questions or reviews.
argument-hint: <what to build, change or fix>
---

# Develop

The task: $ARGUMENTS

If the user neither called this skill nor agreed to it, propose it in one sentence and stop.

If the task is empty, take it from the conversation. If there is none there either, ask what to do and stop.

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

Use the `toolkit:developer` agent in two cases:

- **Large, independent parts in several languages.** Each part is a piece of work of its own, with many files,
  and the interface between them can be fixed up front. Start one agent per part, at the same time.
- **Long, repetitive work**, such as the same change in dozens of files, that would fill this conversation. Make
  the change in one place here first and check it. Then give agents separate groups of files and that example.

Do everything else in this conversation, also a change in two languages with a few files in each. Load the
language skill before writing code, and read only the references and shared skills the task
needs.

The agent does not see this conversation. Give it the goal, the files or directory it owns, the decisions
already made, the exact interface it shares with other parts, and the commands that verify its part. Do not
repeat language rules, it loads them itself. Leave the design inside its part to the agent. Agents that run at
the same time never share a file.

If an agent stops on a decision, settle it or ask the user, then continue that agent.

## 4. Verify

1. Read the whole diff yourself, including what agents wrote. An agent's report is a claim, the diff is the
   evidence. Compare it with the task: nothing missing, nothing extra.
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
