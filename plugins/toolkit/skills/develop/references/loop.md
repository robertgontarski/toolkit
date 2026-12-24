# Working in a loop

This conversation works through the plan without stopping, and a hook sends you on when you end the turn too early.
Choose it when the steps fit in one conversation. `plan.md` still applies: the start or the return is done when you come
here, and its rules for every step hold.

"The loop command" is the one in the Modes section of `SKILL.md`, with one of these at the end:

| Ending | When |
| --- | --- |
| `start "<plan>"` | at the beginning, and every time you go on after the loop has ended |
| `continue` | when the user returns to the plan after Esc or a resumed session, or agreed to a change of the plan |
| `review approve` or `review revise` | directly after every verdict of the reviewer on the finished work, not on the plan |
| `stop "<reason>"` | when a check cannot run or has failed for the third time, or the user gives up the plan |
| `status` | to see where the loop is |

Run it alone, without an `echo` or anything else behind it, and give the reason in plain words without quotes, `$` or
backticks. `start` takes `--max N` for N more turns, when the user names a number. When it refuses, it says what to do.
`--take-over` ends the loop of another session, which may still be at work. Ask the user first, unless this is the same
conversation under a new session id.

## While it runs

- Go straight from one step to the next. The turns are limited, and each one that ends between two steps uses one up.
- Ask for the user's decisions with AskUserQuestion. A question at the end of a turn gets no answer, because the hook
  sends you on.
- When an agent or a check runs in the background, end the turn and wait. The hook stays quiet, and the result starts the
  next turn. It knows a check by its command, so run it as the plan writes it.
- When a check cannot run, or after the third failed attempt, write the check and its last lines to Notes, use `stop`,
  and tell the user. Going on with the next step would build on something broken.
- When the user turns to something else, do that. If they gave up the plan, use `stop`. Esc pauses the loop, and it holds
  you to the plan again only after `continue`, so use that before the next step.

## How it ends

- **A step for a person is next.** The loop ends by itself when you end the turn. Once the user has done the step and you
  have ticked it, use `start`.
- **All steps are ticked.** Go on with "Verify" in `SKILL.md` in the same turn. Only `review approve` or a second
  `review revise` ends the loop, so without that command it keeps sending you back.
- **The hook ended it**, after three turns without a finished step or at the limit. The user sees the reason. Start it
  again only when they ask for it.
