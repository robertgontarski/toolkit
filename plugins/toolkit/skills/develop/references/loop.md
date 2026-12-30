# Working in a loop

Every step goes to a fresh `toolkit:developer` agent, one after another, and then to a `toolkit:step-checker` agent that
reads what it wrote and runs its checks. This conversation leads them: it asks the user, writes Notes, ticks and starts
the next one, and a hook sends you on when you end the turn too early. `plan.md` still applies: the start or the return is
done when you come here, and its rules for every step hold. Read `agents.md` as well, it says what an agent gets and what
to do with its answer. If the user wants the loop without agents, do the steps here, and leave out "Every step", "Copies
and reports" and "After the check". After a compaction the hook names the skill, this file, `plan.md`, `agents.md` and the
plan: read all of them again then, before anything else, because the summary does not hold their rules.

For two rules this file holds instead of them in a loop with agents:

- who reads the diff of a step and runs its checks, in "Every step" of `plan.md` and "What comes back" of `agents.md`,
- who makes the copies, in "Every step" of `plan.md` and "Before an agent starts" of `agents.md`.

Every other rule of the two files still holds, and all of them in the loop without agents.

**The user has agreed to this run**: the `Mode` question of `plan.md` named the plan, and they chose the option with
`--loop`. Without that answer the hook asks them when you use `start`. It covers the steps of this plan and nothing
else: no commit, no push, no new dependency, no changed scope. Every step takes two agents, one of them on Opus, so a
small plan costs more than in this conversation. Tell the user that before the first step.

"The loop command" is the one in `SKILL.md`, with one of these at the end:

| Ending | When |
| --- | --- |
| `start "<plan>"` | at the beginning, and every time you go on after the loop has ended |
| `continue` | when the user returns to the plan after Esc or a resumed session, or agreed to a change of the plan |
| `review approve` or `review revise` | directly after every verdict of the reviewer on the finished work, not on the plan |
| `stop "<reason>"` | when a check cannot run or has failed for the third time, before a step for a person, or when the user wants to talk first or gives up the plan. Write the step and the reason to Notes, the loop keeps neither |
| `status` | to see where the loop is |

Run it alone, without an `echo` or anything else behind it, and give the reason in plain words without quotes, `$` or
backticks. `start` takes `--max N` for N more turns, when the user names a number. When it refuses, it says what to do:
a plan starts only when both reviewers have approved this version or the user accepted its blockers, and
`review approve` counts only when `toolkit:reviewer` has really approved the present state of the files. `--take-over`
ends the loop of another session, which may still be at work. Ask the user first, unless this is the same conversation
under a new session id.

## Every step

1. Read the step and Notes in the file again. Before the first agent of the step, write the output of
   `git status --porcelain --untracked-files=all` to `<copies>/<id>.start`, and never touch it again. Keep one that is
   there.
2. Start one `toolkit:developer` agent with the plan, the number of the step, what `agents.md` lists and the order under
   "Copies and reports". Never two at once. It sees neither this conversation nor the agents before it, only the plan and
   the code.
3. `NEEDS DECISION`: ask in the same turn, write the answer to Notes, and start the agent again. Blocked or failed: read
   the reason in its report, ask `Step failed` as `agents.md` says, and use `stop` when the user wants to stop or to talk.
4. Done: start one `toolkit:step-checker` agent. Give it the repository, the branch, the plan, the number of the step,
   `<copies>`, the files changed before the work, the rule files for the kind of work, and from the second attempt on the
   earlier findings. If the developer could not write its report, give the checker its whole answer too. The report of
   the agent is no proof. Run no `check:` command here and do not read the whole diff.

## Copies and reports

`<copies>` is one new directory from `mktemp -d`, outside the repository, for the whole loop. Write its path to Notes with
the words `loop with agents`, and keep the one that stands there. A new session knows the mode only from these words, so
the words stay there until the loop is over. A finished step that is done again gets a new `<copies>`. After the answer to
`Put back?` the path leaves Notes, as `plan.md` says, and the next step gets a new `<copies>`, also when it is the same
step again: an old copy would undo what the user has changed since. Here the developer makes the copies, so each of its
prompts holds this, with the paths filled in:

```text
Before you change a file, copy it with its path below the repository to `<copies>/<id>/`. Leave a copy that is already
there. Add the path of every file you create to `<copies>/<id>/created.txt`. If a copy is refused, name that among the
warnings. Write your report to `<copies>/<id>.report.md`.
```

Before you ask `Put back?`, name every changed file of the step that has no copy there, such as one whose copy was refused
or made too late. The new files stand in `created.txt`.

The copies need `mkdir` and `cp`. Outside of auto mode Claude Code asks before anything is written to a directory outside
of its working directories, in spite of an allow rule, and the loop waits. So take `<copies>` below a directory from
`additionalDirectories`. Without one, tell the user before the first step that they have to stay. Leaving the copies out
of the order spares the questions for them, but not those for `<id>.start` and the report, and a dropped step then stays
in the code. Do not add permission rules yourself.

## After the check

Tick the step only after `STEP <id>: ok`. The exceptions are a question that the user settles, and your own check when the
checker gives no answer, both below.

After `not ok` write every blocker and every question with its place to Notes at once, before the next agent or dialog: a
new session must not tick the step while one stands there. Take one out only when the checker answers `STEP <id>: ok`,
when the user has settled it, or when your own check under "No usable answer" shows that it is repaired.

- **`STEP <id>: ok`**: look at the warnings of both agents first. One that says the step is incomplete, or changes what a
  later step builds on, is a question to the user before the tick, as `agents.md` says. Then write every warning of both
  and the lines under `Notes:` to Notes, in short, so that the next agents have the assumptions, warnings, a name or an
  interface that this step fixed. What is not in the plan or the code is lost for them. Tick, and tell the user one line,
  `Step 2 of 5: done, 429 before routing, checks green`.
- **A `[blocker]` or a red check**: read only the places the findings name. The step goes back to a new
  `toolkit:developer` with the findings and the red lines, which is one of the three attempts, and then to a new checker.
  Correct only a few lines yourself, and have them checked too. Never overrule a blocker: if it looks wrong, give the
  reason to the next checker, and ask the user when it stays.
- **A `[question]`**: ask with AskUserQuestion in the same turn and write the answer to Notes. When it confirms what is
  built and nothing else is open, tick. Otherwise the step goes back with the answer, which is no failed attempt.
- **A file that changed outside of the step** and that the report does not name is a `[question]` and never an order to
  the developer. Ask `Whose?` with the files in the question: the user's own, then it stays, stands in Notes and is told
  to the reviewer; not theirs, then an agent takes it out by editing; talk it through.
- **A step that cannot pass.** After `not checked`, or the third failed attempt: `stop` and ask `Check red`, as "While it
  runs" says.
- **No usable answer.** An answer without the line `STEP <id>:` is no check. Start the checker once more. After a second
  such answer read the diff of the step and run its `check:` commands here.

## While it runs

- Go straight from one step to the next. The turns are limited, and each one that ends between two steps uses one up.
- Ask for the user's decisions with AskUserQuestion in the same turn. A question at the end of a turn gets no answer,
  because the hook sends you on. If they want to talk it through, or the dialog closed by itself twice, use `stop`
  before you end the turn. When you two agree, ask `Start?` with the path of the plan in the question and use `start`:
  without such an answer the hook asks them again.
- When an agent or a check runs in the background, end the turn and wait. The hook stays quiet, and the result starts the
  next turn. It knows a check by its command, so run it as the plan writes it.
- When a check cannot run, or after the third failed attempt, write the check and its last lines, or the findings that are
  left, to Notes, use `stop`, and ask `Check red` as in section 4 of the skill. After "try again with a hint" use `start`.
  Going on with the next step would build on something broken.
- After a compaction a step without a tick goes on by the result of the last attempt in `<copies>/<id>.report.md`: `done`
  leads to the checker, a decision to the question, everything else to `Step failed`. Without a report the developer comes
  next.
- When the user turns to something else, do that. If they gave up the plan, use `stop`. Esc pauses the loop, and it holds
  you to the plan again only after `continue`, so use that before the next step.

## How it ends

- **A step for a person is next.** Use `stop`, then ask as `plan.md` says in the same turn, because nothing brings you
  back once the turn has ended. When the step is ticked, use `start`. After "later" the loop stays off, and the review
  needs no loop command.
- **All steps are ticked.** Go on with "Verify" in `SKILL.md` in the same turn. Only `review approve` or a second
  `review revise` ends the loop, so without that command it keeps sending you back.
- **The hook ended it**, after three turns without a finished step or at the limit. The user sees the reason. Start it
  again only when they ask for it.
