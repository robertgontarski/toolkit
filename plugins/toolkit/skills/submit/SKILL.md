---
name: submit
description: Commit, push, and open or update a pull request (merge request on GitLab) after one approval of the whole plan. Load it before running git commit, git push, gh pr create or glab mr create for the user, also when the request is short and looks routine - "commit this", "push it", "open a PR", "commit and open a pull request" - in any language. It finds what does not belong in the commit and shows the plan before anything leaves the machine. Not for reviewing code, merging, releasing or deploying, and not for questions about commits or changes.
argument-hint: "[what to submit, or only the commit]"
---

# Submit

The request: $ARGUMENTS

The user approves the plan once, then you do exactly that plan. Go only as far as asked: "commit this" ends after
the commit, with no push. Do not merge, release or review.

## 1. Look

Change nothing in this step.

1. Run `git fetch origin`, then read `git status`, the full diff with untracked files, and the commits that are not on
   the remote yet. A push sends those too, so name the ones that are not from this work.
2. Take the style of commit messages, branch names and pull requests from the last 15 commits, the contributing guide
   and the project instructions.
3. For a push or a pull request, read the reference for the host in `git remote get-url origin`:
   `${CLAUDE_SKILL_DIR}/references/github.md` or `${CLAUDE_SKILL_DIR}/references/gitlab.md`. On another host, commit
   and push, then give the user the link that `git push` printed.
4. Find out which project checks ran after the last edit. If none did, run them now, unless they are slow or need
   something you do not have.
5. Look for secrets: `python3 -B "${CLAUDE_PLUGIN_ROOT}/scripts/git_guard.py" scan <paths>`, and before a push also
   `scan --commits origin/<base>..HEAD`. It prints the place, never the value, and you do not print it either. It knows
   only common formats, so read the diff as well.
6. Before a pull request, predict conflicts: `git merge-tree --write-tree --name-only origin/<base> HEAD` changes no
   file. Exit code 1 with a list of files is a conflict, any other error means that you do not know. It sees only
   commits, so compare your uncommitted files with `git diff --name-only HEAD...origin/<base>` too.

**The branch.** On a detached HEAD, or on the default branch of a project that uses pull requests, plan a new branch. If
the pull request of this branch is merged or closed, new commits there reach nobody, so plan a new branch from the
current base. Ask before you touch someone else's pull request.

Read `${CLAUDE_SKILL_DIR}/references/special-cases.md` when one file holds two changes, `git status --short` shows `MM`,
a conflict is expected, a merge or rebase is in progress, the repository has no commits, work has to move to another branch, or a secret
is already in a commit.

## 2. Choose what goes in

- Only the files of this work, in one commit per logical change. Changes the user had before, or that you cannot
  place, stay where they are and are named in the plan. Do not stash them: worktrees share one stash, and another
  session can lose its work.
- A file with a secret stays out. If the value is clearly fake, such as one in a test, say so and let the user decide.
- Look in the added lines for conflict markers, debug output, skipped or focused tests, and
  `UNCONFIRMED-CONTRACT`, which marks a guessed API. Put the removal of your own debug output in the plan.

## 3. Show the plan and ask once

One message, as short as it can be with all of this in it:

- the branch and its base, and whether the branch is new,
- the files of each commit, with the full commit message,
- where the push goes, with the commits that were already there,
- the title and the full description of the pull request, and whether it is new or updated,
- last, directly above the question: files left out and why, checks that failed or did not run, leftovers, and
  expected conflicts with the way you would resolve them.

Then ask: do all of it, only commit, or change something? Offer only the steps that were requested. Write the plan as a
normal message and end your turn there, because a question dialog can hide the text above it.

The approval covers what you showed and nothing else. "Commit and open a pull request" does not approve a plan nobody
has seen. Skip the question only when the user explicitly said not to ask. A secret, a failed check or a rejected push stops you even then.

**Descriptions.** Say what changes and why, for a reader who has not seen this conversation, then what they need to
know before merging: a migration, a new setting, something that has no effect yet. Leave out lists of files, how the work
went, and a section about tests, unless the project's template has one. In a template tick only what was done.

**The reason** comes from the conversation, the plan file, the ticket or the commits. Read the ticket if this session has
a tool for that tracker. If no source gives a reason, ask for it in the same message instead of inventing one.

Commits and pull requests stay readable for years, often by more people than this conversation. Leave out what was said
only here and does not help a reviewer: remarks about competitors, customers or colleagues, internal addresses,
private projects. "Sales asked for it" is enough. Tell the user what you left out.

Add no line about AI because of this skill, and remove none: the user's `attribution` setting and instructions decide.

## 4. Do exactly that

1. Create the branch if the plan has one.
2. Commit by path, never with `git add -A` or `git add .`. What the user had staged in other files then stays staged and
   out of the commit. Without `--literal-pathspecs`, `[id].ts` is a pattern that also matches `i.ts`:

   ```bash
   git --literal-pathspecs add -- <paths>
   git --literal-pathspecs commit -F <message file> -- <the same paths>
   ```

   Keep the message file in a temporary directory. A renamed file counts as two paths. Leave a path whose deletion is
   already staged out of `git add`, which would fail, but keep it in `git commit`.
3. Compare `git show --stat HEAD` and `git status` with the plan. If a commit hook changed the content, show the user what
   it changed before the push. Pure formatting of the same files needs no new question.
4. Push with the target spelled out: `git push -u origin <branch>`.
5. Create or update the pull request as the reference says.

If anything else differs from the plan, stop and ask again with the new state.

When a step fails, show the error and propose one next step. Do not get past it with `--force`, `--no-verify`,
`--amend` or `git reset`: they overwrite other people's commits or skip checks the project relies on. When a command is
refused, do not reach the same result another way.

## 5. Report

Give the link, what went in, what was left out, and the state of the remote checks as you saw it once, without waiting
for them. If the pull request step could not run, give the exact command or the link that finishes it.
