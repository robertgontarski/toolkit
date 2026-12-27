# Working in a loop

Every step goes to a fresh `toolkit:developer` agent, one after another. This conversation leads them: it checks, ticks,
asks the user and starts the next one, and a hook sends you on when you end the turn too early. `plan.md` still applies:
the start or the return is done when you come here, and its rules for every step hold. Read `agents.md` as well, it says
what an agent gets and what to do with its answer. If the user wants the loop without agents, do the steps here, and
leave out the next section. After a compaction the hook names the skill, this file, `plan.md`, `agents.md` and the plan:
read all of them again then, before anything else, because the summary does not hold their rules.

**The user has agreed to this run**: the `Mode` question of `plan.md` named the plan, and they chose the option with
`--loop`. Without that answer the hook asks them when you use `start`. It covers the steps of this plan and nothing
else: no commit, no push, no new dependency, no changed scope.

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

1. Read the step and Notes in the file again, and copy the files as `agents.md` says.
2. Start one `toolkit:developer` agent with the plan, the number of the step and what `agents.md` lists. Never two at
   once. It sees neither this conversation nor the agents before it, only the plan and the code.
3. `NEEDS DECISION`: ask in the same turn, write the answer to Notes, and start the agent again. Blocked or failed: ask
   `Step failed` as `agents.md` says, and use `stop` when the user wants to stop or to talk.
4. Done: read the diff of the step, not whole files again, and run its `check:` commands here. The report of the agent is
   no proof. A red check goes back to an agent with the same order, the command and its last lines. Each of these repairs
   is one of the three attempts. Correct only a few lines yourself.
5. Write to Notes, in short, what the next agents have to know: assumptions, warnings, a name or an interface that this
   step fixed. What is not in the plan or the code is lost for them. Then tick the step.

## While it runs

- Go straight from one step to the next. The turns are limited, and each one that ends between two steps uses one up.
- Ask for the user's decisions with AskUserQuestion in the same turn. A question at the end of a turn gets no answer,
  because the hook sends you on. If they want to talk it through, or the dialog closed by itself twice, use `stop`
  before you end the turn. When you two agree, ask `Start?` with the path of the plan in the question and use `start`:
  without such an answer the hook asks them again.
- When an agent or a check runs in the background, end the turn and wait. The hook stays quiet, and the result starts the
  next turn. It knows a check by its command, so run it as the plan writes it.
- When a check cannot run, or after the third failed attempt, write the check and its last lines to Notes, use `stop`,
  and ask `Check red` as in section 4 of the skill. After "try again with a hint" use `start`. Going on with the next
  step would build on something broken.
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
