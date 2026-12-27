---
name: plan
description: Write an implementation plan to a file in the repository, with a goal the user approves first, steps, and a check for each step. Use when the user calls it or asks for a plan of a change - "plan this", "zaplanuj", "write a plan for", "how would you split this up" - in any language, also when the work is to start right after it. It asks about everything that changes the result, has two independent reviewers judge every version of the plan, and changes no code. Not for estimates or test plans.
argument-hint: <what to build, change or fix>
---

# Plan

The task: $ARGUMENTS

If that is empty, take it from the conversation, or ask what to plan.

**Write the plan file and nothing else**: no code, branch, installed package or commit. Whoever carries it out sees the
file and the repository, not this conversation, so all they need goes into the file.

**Every question is an AskUserQuestion call**, never plain text at the end of a message, and never a statement such as
"I will assume X unless you object". Up to four independent questions in one call, two to four options each, with what
happens then. If you recommend one, it comes first with "(Recommended)". The last one is to talk it through, and after
it nothing goes on until you two agree. When it or a change is chosen without saying what, end the turn with "Tell me
what should be different." **All of it is in the language of the conversation**, the header too. The one named here goes
into `metadata.source` for the hooks: `toolkit: plan open`. What the user is to approve stands in the question itself,
word for word: the dialog can hide what you printed before. A dialog refuses a question over about 2,000 characters:
print a longer text whole first, and say so in the question. A dialog that closed by itself is not a yes: ask once more,
then stop. Without the tool, as in `claude -p`, end your turn with the question.

## 1. Understand

Run one plain command at a time: a loop or chain asks for permission.

1. Read the task and the project instructions. If there are none, or the code contradicts them, say so and offer
   `/toolkit:agents-md`. Read a ticket or a design the task names with the tool this session has. Without one ask for
   its text or a picture.
2. Read the closest similar code from end to end, its tests, the places that will change and who calls them, and its
   history with `git log --oneline -20 -- <path>`.
3. **Find the place the change attaches to**: the route, page, event or command that will reach the new code. If it is
   not in this repository, or you cannot tell, stop and ask which repository owns it, or nothing will call the code.
4. Take the shape of another service's API from its schema, the code that calls it or a recorded response, and name
   the source in the plan. Without one, ask, or make getting it the first step.
5. Load the skill for the language, `toolkit:design` for new types or moved logic, `toolkit:security` for input from
   outside, sign-in, roles or secrets, `toolkit:migrations` for a schema change, and `toolkit:side-effects` for
   payments, messages, jobs and calls to other services.
6. Run the project's checks once, but none that writes to a shared database or service. One that fails already cannot
   stand under `## Checks`, or the work never ends: narrow it to what passes, and name the failure in the plan.

## 2. Agree on the goal

1. **Ask what changes the plan** and neither the code nor the project's habits settle: who may do it, in which states,
   what happens to existing data, money, a new library, a boundary between modules, sync or async. Questions that depend
   on an answer come in the next call. Go on until none is left. What does not change the result becomes an assumption.
   If you see a better solution than the one asked for, offer it here with its cost. For a costly choice the user has
   not weighed, `/toolkit:decide` can be one of the options.
2. **Write the brief**, always, also when the request is clear, on one screen, labels too in the language of the plan:
   the one the project sets for its documents, otherwise that of the conversation:

   ```
   Goal:          the result in behaviour, understandable without the request
   For whom:      who uses it and what they gain
   In scope:      ...
   Out of scope:  the tempting work next to it
   Criteria:      A1: situation, action, result a tester can see. Include the way it fails
   Assumptions:   what you chose without asking
   ```

   No files, steps or class names, they belong to the plan.
3. **Ask `Brief OK?`** with the whole brief in the question: approve and plan it (Recommended), with the file it will be
   written to, change it, talk it through. The request itself is not the approval. After a change show the whole brief
   again and ask again. Write no step and no file before the approval.

## 3. Write the file

Read `${CLAUDE_SKILL_DIR}/references/format.md` for the format and rules of steps and checks. Save the plan as
`docs/plans/<slug>.md`, or where the project keeps plans, but not below `.claude/`, where every write asks for
permission. On a protected branch use `docs/plans/` in any case, the hook allows no other place. If that name is taken,
choose another. Take goal, scope and criteria from the approved brief word for word.

Then run this command as it stands, without `cd`, a pipe or a second command, and correct the plan until it prints `OK`:

`python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/plan.py" check "<plan>"`

If it cannot run, compare the plan with the format and say it was not checked.

## 4. Have it reviewed

Every plan, also one that looks obvious, and every later version of it. You wrote it, so your reading does not count.

1. Start `toolkit:plan-repo-reviewer` and `toolkit:plan-request-reviewer` together in one message, both with
   `run_in_background: false`. Give each, word for word, the request, the user's answers and later wishes, the approved
   brief and the blockers the user accepted, then the path of the plan, the repository, the branch, `HEAD`, the files
   `git status` lists, and the number of the round. An answer without `VERDICT:` is no review: start that one again.
2. After `approve` from both change only Notes, see point 4: the user sees the warnings and decides. After `revise`
   correct every blocker that holds. Ask first when it is the user's to decide, and show the brief again when goal,
   scope or a criterion changes. Then run the command of section 3 again, and start both once more, with the earlier
   findings and what you did about each: what you changed, or why the finding is wrong. That is the last round.
3. If blockers are left, ask with the header `Plan open` (`toolkit: plan open accept`), and with the path of the plan
   and every blocker word for word in the question: accept them, change the plan (a new review with two rounds), stop
   here, talk it through. Keep this order and recommend none: the hook takes the first as the yes. Never drop or soften
   a finding.
4. Write the result to `## Notes`, the last section of the plan: `- Reviewed: <Contract from the plan check>, approved`,
   or `accepted by the user`. Below it write every open warning and every accepted blocker word for word, one bullet
   each: `- Warning from the plan review: ...`, `- Blocker accepted by the user: ...`. Whoever carries out the plan sees
   only the file. After a later review replace all these lines. Notes do not belong to the contract, so the approval
   stays valid. A later session compares the contract and sees whether the review still holds.

## 5. Show it and ask how to go on

Ask `Next?`. The question holds one line with both verdicts and the round, with "accepted by you" where blockers stayed
open, the path, the titles of the steps, every warning, and the decisions that are not the user's own answers. The
options, in this order and none recommended: change the plan, leave it saved in `docs/plans/`, talk it through. **Do not
offer to start the work**: the user does that with `/toolkit:develop <plan>`. After the answer name that command and
print the same again with the goal, the assumptions, the shape of every migration, what is manual, and what was not
checked. Another worktree sees only committed files: say so if it matters. Name a decision that is costly to take back
in one sentence, with `/toolkit:adr <decision>` to record it. Never write the record or a step for it unasked.

**Every later change of the plan** goes into the same file and through section 4 again, with two new rounds, before you
show it. If it changes the goal, the scope or a criterion, the brief needs a new approval first.

## In plan mode

When Claude Code asks for the plan in a file of its own, in plan mode or for its sidebar, sections 2 and 4 hold as well:
brief, approval and both reviewers come before you present it. Write the same format there. After the approval save the
plan under `docs/plans/`, then ask how to go on as in section 5.
