# Working from a plan file

The plan file is the contract and the only record of progress. This conversation is the only one that edits it: it
ticks steps, writes `Branch:` and `Base:`, and adds to `## Notes`. Agents never change it. Any other change to the
plan needs the user's agreement.

A plan with a `Base:` line was started before: go to "Coming back". For a plan in another format look in `docs/plans/`
first: if the version made from it is there, use that one. Otherwise begin with "Starting".

## Starting

1. **Get a plan in the right format.** The comment at the top of `scripts/plan.py`, the script of the plan check,
   describes it.
   - There is none, because the task came with `--loop` or `--flow`: read the code, write `docs/plans/<slug>.md`, and
     ask only about decisions that are the user's.
   - It has another format, such as a plan from plan mode or a SPEC.md: leave that file alone and write
     `docs/plans/<slug>.md` from it. Keep its decisions and its order, and take what is missing, such as files and
     commands, from the repository. Tell the user what you added. Ask when a gap changes what gets built.
2. **Run the plan check** and correct what it reports, such as a path. If a correction changes what gets built, ask.
   Do this before step 5: once there is a `Base:`, the check no longer looks at the files of the step in progress.
3. **Only for a plan you wrote yourself for `--loop` or `--flow`**: let `toolkit:reviewer` judge the plan. Give it the
   request and the plan word for word, the repository, the branch, the current commit and the files that are already
   changed, the plan included, and say that it judges the plan, before any work and checks. Its answer can arrive in a
   later turn: wait for it before step 4. Correct the blockers, run the plan check again, and ask once more with the
   earlier findings and your answer to each. Blockers left after two rounds go to the user before the work starts. A
   plan the user gave you is not reviewed here.
4. **On the main branch or a detached HEAD, create a new branch.** The user's uncommitted changes move along.
5. **Write the starting point into the plan** with the Edit tool, and with the output of
   `git status --porcelain --untracked-files=all` from before this edit. Without this line the review takes the user's own changes for a part of the work.

   ```
   # Plan: Limit requests per IP
   Branch: feature/rate-limit
   Base: <full hash of HEAD>
   ...
   ## Notes
   - Changed before the work: `src/config.js`, `notes.txt`        or: none
   ```

6. **Run the commands under `## Checks` once.** If one is red for a reason the plan does not address, write it to
   Notes and ask the user before the first step. Otherwise you cannot tell later whether the work broke it.

## Coming back

This is a new session, the time after a manual step, or a new run after a decision. `Branch:`, `Base:` and the line
"Changed before the work" stay as they are, because `git status` now shows the finished steps too. Create no branch.

1. The current branch is not the one in `Branch:`, or `git merge-base --is-ancestor <Base> HEAD` fails: ask the user
   where to work, and change nothing until they answer. If it is here, correct `Branch:`, and after a rebase `Base:`.
   If `git log --oneline <Base>..HEAD` shows commits that came from another branch, write them with their files to Notes
   as not part of the work, and give that line to the reviewer.
2. Look for every ticked step that is not manual in the code: `git diff <Base>`, and for new files, which that leaves
   out, `git ls-files --others --exclude-standard :/`. If one is missing, it was probably done in another checkout, so
   ask.
3. If the work was interrupted, run the checks of the open steps in order. Tick a step when they pass and you see its
   change in the code, because a check can also pass without the step. Stop at the first that does not qualify.
4. Run the plan check last. A step that is done but not ticked would look like an error in the plan.

Then go on with the first open step. With `--loop` or `--flow` its file says how.

## Every step

1. Read the step in the file again, the user may have edited it. Do what it says and no more. Follow `Decisions`,
   `Assumptions` and `Notes`.
2. Run its `check:` commands exactly as written, from the root of the repository. If the shell is somewhere else, put
   `cd "<root>" &&` in front. Tick the step, `- [x]`, when all of them returned 0 in this run. A command that could not
   run has not passed.
3. Go on with the next step without waiting for the user.

- **A step has `manual:`**: stop before it, without the final checks and without the review. Tell the user what to do,
  and that those two are still to come. Do not do the step yourself and do not skip it. When they say it is done, tick
  it, add `- Step 4: done by the user` to Notes, and go on.
- **A decision is the user's**: ask with AskUserQuestion in the same turn and write the answer to Notes.
- **The plan is wrong**, for example a step cannot work or its check cannot pass: ask in the same way, with what is
  wrong and what you recommend. Do not add, drop or rewrite a step on your own. If you cannot ask, stop there.
- **A check cannot run, or still fails after three attempts**: leave the step open, write the command and its last
  lines to Notes, and stop.

When every step is ticked, continue with section 4 of the skill, "Verify". If the check of a step fails there only
because a later step removed what it tests, do not repair it. Report it with that reason, to the reviewer too.
