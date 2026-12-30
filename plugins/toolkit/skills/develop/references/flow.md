# Working with a workflow

A workflow gives every step of the plan to a `toolkit:developer` agent of its own, one after another. A cheap agent then
runs the checks of the step, and a red check gets one repair. When every step is done, the workflow runs the checks of
the whole plan and starts `toolkit:reviewer`. The mode is for a run that should stay outside of this conversation and
can do without a check of each diff before the next step builds on it. Otherwise `--loop` is the better choice, however
long the plan is: it also gives every step a fresh agent, but another agent reads its diff before the next step, and a
decision does not end the run. If the plan is small, say that in one sentence, and still do what the user asked for.

The start in `plan.md` is done before you begin here, with both plan reviewers, the terms of the run, and the answer of
the user who chose the option with `--flow`. Without that answer, or with a version of the plan that was not approved,
the hook asks or refuses. If this session has no Workflow tool, say so and ask `Mode` again without it.

## Start a run

1. Take the steps that the plan check lists as "Can run unattended". If there are none, the next step is manual: go on
   as `plan.md` says.
2. Call the Workflow tool with `name: "toolkit:develop-flow"`, never with a script of your own, because the hooks know
   only this one. If it does not load, ask how to go on. Give it these `args`, as an object and not as text:

   ```json
   {"root": "<repository>", "plan": "<plan>",
    "copies": "<new temporary directory>",
    "steps": [{"id": "2", "title": "Send 429", "checks": ["node --test test/limit.test.js"],
               "rules": ["<directory of this file>/interface.md"]}],
    "final": {"checks": ["npm test"], "base": "<Base of the plan>", "branch": "<Branch of the plan>",
              "before": ["src/config.js"], "request": "<the request and the answers, word for word>",
              "language": "<of this conversation>"}}
   ```

   `root` is the absolute path from `git rev-parse --show-toplevel`. `checks` holds the `check:` commands of the step,
   copied character for character and without the backticks around them.

   `rules` holds the absolute paths of the files next to this one that fit the kind of the step: `bug.md`,
   `refactor.md`, `risky.md` for a migration, a dependency, CI, containers or infrastructure, `interface.md` for
   something users see. The agents see neither this skill nor this conversation, so a file you leave out is a rule
   nobody follows. Leave `rules` out when none fits. The values of a design have to stand in the step itself.

   `copies` is the absolute path of a new directory from `mktemp -d`, outside the repository. Write it to Notes. Each
   agent copies the files of its step there before it changes them, to `<copies>/<id>/`, and lists the files it creates
   in `created.txt`. When the next run tries a stopped step again, give the same directory, so that the first copy
   stays. A finished step that is done again, marked with "do again" in Notes, needs a new directory, so never put both
   into one run. Otherwise take a new one. "Permissions" below says when to leave it out.

   `final` belongs in it only when no step is left after this run: its `checks` are the `check:` commands of all steps
   that are not manual and those under `## Checks`, `before` the files from the line "Changed before the work".
3. Tell the user which steps are running and that `/workflows` shows the progress. Then end your turn.

The result arrives by itself in a later turn. Until then edit nothing, run no checks and start no second run, because
the agents work in the same files.

## When the result arrives

First go through `done`, also when the run stopped. For each step:

1. Compare the returned commands with its `check:` lines in the plan as it is now. If they differ, the step was changed
   during the run: ask the user instead of ticking it.
2. Read the diff of the step. A green check does not show whether a test was weakened. The agents also see the user's
   whole request, so look for changes that belong to no step or to a later one.
3. Tick the step, tell the user one line, and write each of its `warnings` word for word to Notes, with any assumption
   that stands only in its `summary`. They go word for word into the summary at the end too. The agents do none of that.
   If the run stopped, write the step, the reason, the `summary` and the `warnings` in `stopped` to Notes too.

Then act on `stopped`:

| `stopped` | What to do |
| --- | --- |
| `null` | If a manual step is next, go on as `plan.md` says. If no step is open, look at `final`. |
| `decision` | Ask the user with the options and your recommendation. Write the answer to `## Notes`, where the next agent reads it. A database query they approve you run yourself, and write the counts there. |
| `check_failed` | One repair has already failed. Show the command and its last lines, and ask `Check red`: repair it here (Recommended), the user takes over and you stop, change the plan, talk it through. |
| `blocked` | Read `text`. Remove the cause if it lies within the plan. If the plan is wrong, a command was refused or the user stopped the agent, ask the user. |

| `final` | What to do |
| --- | --- |
| `approve` | This was round one of the review in section 4 of the skill. Execute the behaviour yourself, then summarise with every warning. |
| `revise` | Repair the blockers and start round two yourself, as section 4 says. |
| `checks_failed` | Find the cause here, with the three attempts of the skill, then start the review yourself. |
| `failed`, or missing | No review has run. Start it yourself. |

Afterwards start a new run with the steps that are still open, unless the answer ends the work or the user wants to talk
first. A stopped step may have left part of its work behind. If it will be tried again, name those files in the question
and leave them there, the next agent looks for them. If it is skipped or the work ends at it, ask `Put back?` as
`plan.md` says, with the copies in `<copies>/<id>/`. If the same step stops twice for the same reason, hand it to the
user instead of starting a third run.

## After an interruption

Do not resume the old run by its id: agents that had finished may start again and change the same files twice. If the
user stopped the run, ask before you go on. Nobody has ticked the steps that were finished, so return to the plan as
`plan.md` says: run the checks of the open steps in order and tick those that are green and visible in the diff. Then
start a new run with the rest, and with the `copies` that Notes name.

## Permissions

The agents use the permissions of this session, and a question from one of them stops the run until somebody answers.
In auto mode the first workflow a user ever starts also waits for a yes, so ask them to stay until the run has started.
Outside of auto mode name what an unattended run needs before you start it: `Workflow(toolkit:develop-flow)`, edits, and
the check commands of the plan. The copies need `mkdir` and `cp`, and a directory this session may write to: outside of
its working directories Claude Code asks in spite of an allow rule, and the run waits. So take one below a directory
from `additionalDirectories`, or leave `copies` out and tell the user that a dropped step then stays in the code. Do not
add permission rules yourself.
