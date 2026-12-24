# GitHub: pull requests with `gh`

Check the login for the host of `origin` with `gh auth status --hostname <host>`. If `gh` is missing or not logged in,
still commit and push. Then give the user the `gh pr create` command to run, or the link that `git push` printed.

## Find the pull request and the base

```bash
gh pr view --json number,state,isDraft,author,title,body,baseRefName,url,isCrossRepository
gh repo view --json defaultBranchRef,visibility,pullRequestTemplates
```

- `gh pr view` also returns merged and closed pull requests, with exit code 0. Read `state` before you treat it as open.
  Exit code 1 with "no pull requests found" means there is none; another message is a real error.
- Base: the one of the open pull request, then `git config branch.<branch>.gh-merge-base`, then the default branch.
- **Stacked branch.** If this branch was cut from another branch that has an open pull request
  (`gh pr list --json headRefName,number,url`), use that branch as the base. Against the default branch, the reviewer
  would see both changes. Say so in the plan.

## Template

`pullRequestTemplates` returns the content. On disk it is `pull_request_template.md` in the root, `docs/` or
`.github/`, in any letter case, or one of several files in a `PULL_REQUEST_TEMPLATE/` directory. `gh` does not apply a
template when you pass a body, so fill it in yourself.

## Create

```bash
gh pr create --base <base> --head <branch> --title "<title>" --body-file <file>
```

- Add `--draft` when the user wants a draft or the work is not finished.
- From a fork, `--head` is `<user>:<branch>`, and `origin` is usually the fork. Use the remote of the original repository in
  every command that says `origin/<base>`. `gh` does not accept an organization as `<user>`: then give the user the
  link that `git push` printed.
- Add `Closes #<number>` to the body only when merging really finishes that issue.
- Write the body to a file outside the repository. In `--body "..."` the shell runs text in backticks.

## Update

```bash
gh pr edit <number> --title "<title>" --body-file <file>
```

This replaces the whole body. Start from the current one and keep what other people added, such as ticked boxes and links.
Pass the number, because without it `gh` looks the pull request up by branch and can find an old one.

## State of the checks

`gh pr checks <number>` once. Exit code 0 means all passed, 8 means some are still running, 1 means a failure, or that
no checks exist yet: the message says which.
