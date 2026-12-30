# Working from a plan file

The plan file is the contract and the only record of progress: its steps in order, none added or left out silently,
nothing from `Out of scope`. This conversation is the only one that edits it: it ticks steps, writes `Branch:` and
`Base:`, and adds to `## Notes`. Agents never change it. Any other change needs the user's agreement and a new review.

A plan with a `Base:` line was started before: go to "Coming back". For a plan in another format look in `docs/plans/`
first: if the version made from it is there, use that one. Otherwise begin with "Starting".

## Starting

1. **Get a plan in the right format.** `skills/plan/references/format.md` of this plugin describes it.
   - There is none, because the task came with `--loop` or `--flow`: write one with `toolkit:plan`, sections 1 to 4.
     `Start?` below takes the place of its `Next?`. Nothing runs unattended from a plan the user has not seen.
   - It has another format, such as a plan from plan mode or a SPEC.md: leave that file alone and write
     `docs/plans/<slug>.md` from it. Keep its decisions and its order, and take what is missing, such as files and
     commands, from the repository. Show the user what you added.
2. **Run the plan check** and correct what it reports, such as a path. If a correction changes what gets built, ask. Do
   this before step 5: once there is a `Base:`, the check no longer looks at the files of the step in progress. It does
   not see a placeholder such as `TBD`, `?` or `<path>`: look for them, and ask the user what belongs there. Leave out a
   step that commits, pushes or opens a pull request, and say so: `toolkit:submit` does that after the review.
3. **Have it reviewed, unless both reviewers have already approved exactly this version** or the user accepted its
   blockers: then Notes has a line `Reviewed:` with the contract that the plan check prints now. Otherwise do what
   section 4 of `skills/plan/SKILL.md` in this plugin says, without loading that skill, up to the lines for Notes in its
   last point: the verdict, the open warnings and the accepted blockers. That holds for every plan, also one the user
   wrote or handed over. Without an approved brief its own goal, criteria and scope take that place, so say in the
   prompt that the user wrote or handed it over. The reviewers get the original next to a version you converted. In the
   user's own plan ask before a correction that changes a goal, a criterion, a decision or what a step builds.
4. **Agree on the start**, section 2 of the skill. Ask in one call. The question `Start?` holds what you corrected in
   the user's plan, one line per open step (number, title, files, checks, `manual: reason` where it applies), the files
   that already hold changes of the user. Print before it the terms of the loop and the workflow: which steps run, that
   a step for a person or a red check ends the run, and that it never commits, pushes or weakens a check. The loop sends
   you on twice as often as it has steps to do, at least 6 and at most 50 times, or as often as the user says. Esc
   pauses it. `/workflows` shows and stops the workflow, which also ends at a decision and waits when an agent needs a
   permission.
   - `Start?`: yes, with step n (Recommended), change or leave out a step, stop here, talk it through.
   - `Mode`, with the path of the plan in the question, and with the flag and a colon at the beginning of the
     description of the loop and the workflow, `--loop: ...` and `--flow: ...`, in every language, because the hook looks
     for it: in this conversation, step by step; an
     agent for each step, see `agents.md`; the loop, `--loop`, two agents for each step, one that writes it and one on
     Opus that checks it, and this conversation goes on by itself; the workflow, `--flow`, every step and its checks in
     fresh agents outside of this conversation. These four fill the question, so it has no option to talk it through.
     Leave the workflow out when this session has no Workflow tool. Recommend this conversation for one or two steps,
     because every agent reads the code again, and the loop from three steps on, however long the plan is, when the plan
     check lists all of them as "Can run unattended". Recommend the workflow only when the user wants the run outside of
     this conversation and can do without a check of each diff before the next step. A mode the user named with a flag
     comes first, as the recommended one.
   - `Branch`, when the skill asks for it.
5. **Create the branch and write the starting point into the plan** with the Edit tool, and with the output of
   `git status --porcelain --untracked-files=all` from before this edit. The user's uncommitted changes move along.
   Without this line the review takes them for a part of the work.

   ```
   # Plan: Limit requests per IP
   Branch: feature/rate-limit
   Base: <full hash of HEAD>
   ...
   ## Notes
   - Changed before the work: `src/config.js`, `notes.txt`        or: none
   ```

6. **Run the commands under `## Checks` once.** If one is red for a reason the plan does not address, write it to Notes
   and ask before the first step. Otherwise you cannot tell later whether the work broke it.

## Coming back

This is a new session, the time after a manual step, or a new run after a decision. `Branch:`, `Base:` and the line
"Changed before the work" stay as they are, because `git status` now shows the finished steps too. Create no branch.

1. The current branch is not the one in `Branch:`, or `git merge-base --is-ancestor <Base> HEAD` fails: ask where to
   work, and change nothing until the answer. If it is here, correct `Branch:`, and after a rebase `Base:`. If
   `git log --oneline <Base>..HEAD` shows commits that came from another branch, write them with their files to Notes as
   not part of the work, and give that line to the reviewer.
2. Look for every ticked step that is not manual in the code: `git diff <Base>`, and for new files, which that leaves
   out, `git ls-files --others --exclude-standard :/`. If one is missing, it was probably done in another checkout, so
   ask.
3. If the work was interrupted, run the checks of the open steps in order. Tick a step when they pass and you see its
   change in the code, because a check can also pass without the step. Stop at the first that does not qualify. A step
   that Notes mark with "do again" does not qualify. In a loop with agents a step that was begun goes to
   `toolkit:step-checker` first, and qualifies only after its `ok`, see `loop.md`. Notes say `loop with agents` when it
   was one. A step with a blocker or a question of `toolkit:step-checker` that is open in Notes does not qualify.
4. Run the plan check last. A step that is done but not ticked would look like an error in the plan. If it prints
   another contract than the line `Reviewed:` in Notes, find what was changed, and ask the user if you cannot tell. Take
   away the ticks that no longer hold, as "Every step" says, then step 3 of "Starting" comes before the next step.

Then go on with the first open step, in the mode agreed before. In a new session ask for the mode again.

## Every step

In a loop with agents `loop.md` says who reads the diff, who runs the checks and who makes the copies.

1. Read the step in the file again, the user may have edited it. Do what it says and no more. Follow `Decisions`,
   `Assumptions` and `Notes`. Before the first edit copy the files it will change to a new temporary directory outside
   the repository, with their paths, and write that directory and the files the step creates to Notes. If Notes name one
   for this step already, keep it: a second copy would hold half a step. In the workflow the agents make the copies.
2. Run its `check:` commands exactly as written, from the root of the repository. If the shell is somewhere else, put
   `cd "<root>" &&` in front. Tick the step, `- [x]`, when all of them returned 0 in this run. A command that could not
   run has not passed.
3. Write every assumption, warning and bug in other code from this step to Notes: a compaction loses them, and the
   summary needs them. Tell the user one line, `Step 2 of 5: done, answers 429, checks green`, and go on.

- **A step has `manual:`**: do not do it and do not skip it on your own. Ask `Step 4`: done; skip it; later, then check
  and review what is finished now (sections 4 and 5 of the skill, with the open steps named); talk it through. After the
  first two write to Notes which it was, such as `- Step 4: skipped by the user`, and tick it, because an open step
  holds up all that follow.
- **A step touches a public interface, a new dependency, lost data, a migration, CI, containers or a deployment**, and
  `Decisions` does not settle exactly that: show the signature, package, statement or file, and ask before you write it.
  For the last four read `risky.md` first.
- **A decision is the user's**: ask in the same turn and write the answer to Notes.
- **The plan is wrong**, for example a step cannot work or its check cannot pass: ask, with what is wrong and what you
  recommend. Do not add, drop or rewrite a step on your own. Once a change is agreed, take away the ticks that no longer
  hold, see the next rule. After an agreed change the plan check and both reviewers come before the next step.
- **A tick no longer holds** when an agreed change of the plan, or an edit by the user, touches that step, or a
  decision, an interface or a criterion that it rests on. Take the tick away and write to Notes, for example,
  `- Step 2: do again, the limit is now 50`. Do that step again before the next open one. Copy its files anew and name
  that directory in Notes instead of the old one, because the old copies would undo later steps too. If the plan check
  misses a file that this step has already deleted or moved, that is expected: leave the plan as it is, tell both reviewers which file is gone and why, write `Reviewed:` as soon as the check
  prints the contract again, and do these steps here and not in a loop or a workflow. When you tick the step again, take the line with "do again" out of Notes.
- **A check cannot run, or still fails after three attempts**: leave the step open, write the command and its last lines
  to Notes, without passwords or tokens, and ask `Check red` as in section 4 of the skill. In a loop stop it first.
- **A step that was begun is skipped, left out, or the work stops at it**, also when the user takes over: ask
  `Put back?` before the summary, with its files in the question: put the copies back and delete the files the step
  created (Recommended when it is skipped, because half a step breaks later checks), leave them as they are, talk it
  through. Name a file that somebody else has changed since, because the copy would undo that too, and one without a
  copy, whose old content you do not guess. Never use `git restore` or `stash`. Write the answer to Notes and take the
  directory out of them. A step that will be tried again keeps its files and its first copy.

When every step is ticked, continue with section 4 of the skill, "Verify". The checks there are the `check:` commands of
all steps that are not manual and those under `## Checks`, each once and exactly as written. One that changes files,
such as a formatter, comes first. One that was cancelled has not run. If the check of a step fails there only because a
later step removed what it tests, do not repair it. Report it with that reason, to the reviewer too. The reviewer also
gets every manual step with its line from Notes.
