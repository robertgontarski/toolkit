# Special cases

Read only the part that applies.

## Part of a file

For a file that holds two changes, or a change of yours next to one the user made earlier. `git add -p` needs a terminal,
and `git commit -- <file>` always takes the whole file, so build the index from a patch.

1. Look at the index: `git diff --cached --stat`. A commit without paths takes all of it. If the user staged anything,
   ask whether to commit it first or to unstage it with `git restore --staged -- <paths>`.
2. Save the diff in a temporary directory. The options keep the user's settings from changing the format:

   ```bash
   git diff --no-color --no-ext-diff --src-prefix=a/ --dst-prefix=b/ -- <file> > <dir>/part.patch
   ```

3. Keep the header and only the `@@` blocks that belong to this commit. Inside a block, leave out a `+` line by deleting
   it, and a `-` line by turning its `-` into a space.
4. `git apply --cached --recount --check <dir>/part.patch`, then the same without `--check`. The file itself does not
   change.
5. Read `git diff --cached`. It must show this change and nothing else. Then `git commit -F <message file>`, without paths.

If the parts depend on each other, make one commit and say so in the question. The checks ran on the files with both
changes, not on the state of this commit.

`MM` in `git status --short` means that the user staged one version of a file and has another one in the working
directory. `git commit -- <file>` takes the second and loses their selection, so ask which one they want. After a commit
hook that changed files, `MM` means that the index still holds the version from before the hook. Then run
`git add -- <file>`, or the next commit undoes the hook's edit.

## A conflict with the base

Show the files and ask `Conflict`: resolve it here (Recommended), open the pull request with the conflict, stop, talk it
through. Keep what both sides meant, and run the checks again. The commit that resolves it is shown and asked about like
any other.

- The branch was never pushed, and nothing else is uncommitted: commit, then `git rebase origin/<base>`. The history stays
  free of a merge commit.
- The branch is on the remote, or other changes stay uncommitted: `git merge origin/<base>`. After a rebase of a pushed
  branch only a force push would work, and a rebase refuses to start next to uncommitted changes. Do not use
  `--autostash`, because it can leave those changes in the shared stash.

## A merge or rebase in progress

Git refuses a commit with paths during a merge. When all conflicts are resolved and `git diff --cached --stat` shows
nothing that is not part of the merge, commit without paths. Leave a rebase to the user, unless you started it.

## A repository without commits

There is no base, so make the first commit on the current branch and plan no pull request. Skip the `Branch` question,
the check for conflicts and the scan of earlier commits.

The first push may go to the main branch when the remote has no branch yet: ask `Push` as usual. If the hook `git`
refuses it, the remote already has a branch or did not answer, so tell the user to push.

## Work that has to move to another branch

Because the pull request of this branch is already merged, or because the branch holds commits that must not be pushed.

- Commits on a protected branch that were not pushed: `git switch -c <new branch>` from there takes them along. Say that
  the local <base> is still ahead of `origin/<base>`.
- Uncommitted work: `git switch -c <new branch> origin/<base>` takes it along.
- If git refuses because it would overwrite a file, commit the work on the current branch first, create the new
  branch from `origin/<base>`, and run `git cherry-pick <commit>` for each commit of this work.
- The old branch stays as it is. Name it in the report.

## A secret in a commit

- **Not pushed yet.** Do not push the branch: deleting the secret in a later commit leaves it in the history. Do not commit
  this work on top of it either. Propose a new branch from the base that holds only this work, as above, and say which
  commit and file hold the secret. Cleaning the old branch is the user's decision.
- **Already pushed.** Tell the user to replace the secret with a new one. Removing it from the history is not enough.
