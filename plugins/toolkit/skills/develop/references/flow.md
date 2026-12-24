# Working with a workflow

A workflow gives every step of the plan to a `toolkit:developer` agent of its own, one after another. A cheap agent then
runs the checks of the step, and a red check gets one repair. The mode is for plans that do not fit in one conversation.
Every agent reads the plan and the code again, so for anything smaller it costs more than `--loop` without a better
result. If the plan is small, say that in one sentence, and still do what the user asked for.

The start in `plan.md` is done before you begin here. If this session has no Workflow tool, say so in one sentence and
follow `loop.md` instead.

## Start a run

1. Take the steps that the plan check lists as "Can run unattended". If there are none, the next step is manual: go on as
   `plan.md` says.
2. Call the Workflow tool with `name: "toolkit:develop-flow"` and these `args`, as an object and not as text:

   ```json
   {"root": "<repository>", "plan": "<plan>",
    "steps": [{"id": "2", "title": "Send 429", "checks": ["node --test test/limit.test.js"]}]}
   ```

   `root` is the absolute path from `git rev-parse --show-toplevel`. `checks` holds the `check:` commands of the step,
   copied character for character and without the backticks around them.
3. Tell the user which steps are running and that `/workflows` shows the progress. Then end your turn.

The result arrives by itself in a later turn. Until then edit nothing, run no checks and start no second run, because the
agents work in the same files.

## When the result arrives

First go through `done`, also when the run stopped. For each step:

1. Compare the returned commands with its `check:` lines in the plan as it is now. If they differ, the step was changed
   during the run: ask the user instead of ticking it.
2. Read the diff of the step. A green check does not show whether a test was weakened. The agents also see the user's
   whole request, so look for changes that belong to no step or to a later one.
3. Tick the step. The agents never do that.

Then act on `stopped`:

| `stopped` | What to do |
| --- | --- |
| `null` | If a manual step is next, go on as `plan.md` says. If no step is open, go on with the section "Verify" of the skill. |
| `decision` | Ask the user with AskUserQuestion, with your recommendation. Write the answer to `## Notes`, where the next agent reads it. |
| `check_failed` | One repair has already failed. Find the cause here, in this conversation, with the three attempts of the skill. When the checks of the step are green, tick it. |
| `blocked` | Read `text`. Remove the cause if it lies within the plan. If the plan is wrong, a command was refused or the user stopped the agent, ask the user. |

Afterwards start a new run with the steps that are still open. A stopped step may have left part of its work behind. Leave
it there, the next agent looks for it. If the same step stops twice for the same reason, hand it to the user instead of
starting a third run.

## After an interruption

- **In the same session**, call the Workflow tool again with the same `name` and `args`, and with the id of the run as
  `resumeFromRunId`. Agents that had finished are not paid for again. If the user stopped the run, ask before you do this.
- **In a new session**, or when there is nothing to resume, nobody has ticked the steps that were finished. Return to the
  plan as `plan.md` says: run the checks of the open steps in order and tick those that are green and visible in the diff.
  Then start a new run with the rest.

## Permissions

The agents use the permissions of this session, and a question from one of them stops the run until somebody answers.
In auto mode the first workflow a user ever starts also waits for a yes, so ask them to stay until the run has started.
Outside of auto mode name what an unattended run needs before you start it: `Workflow(toolkit:develop-flow)`, edits, and
the check commands of the plan. Do not add permission rules yourself.
