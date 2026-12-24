# GitLab: merge requests with `glab`

Check the login for the host of `origin` with `glab auth status --hostname <host>`. If `glab` is missing or not logged in,
still commit and push. GitLab usually prints a link that opens the new merge request form, so give the user that link.
Do not build the link yourself.

Options change between versions. If one of these is refused, read `glab mr create --help`.

## Find the merge request and the base

```bash
glab mr list --all --source-branch <branch> --output json
glab repo view --output json
```

- The list holds open, merged and closed merge requests. Read `state`: `opened`, `merged`, `closed` or `locked`.
  `iid` is the number that the other commands take.
- Base: `target_branch` of the open merge request, then `default_branch` of the project.
- **Stacked branch.** If this branch was cut from another branch that has an open merge request, use that branch as
  the target. Against the default branch, the reviewer would see both changes. Say so in the plan.

## Template

`.gitlab/merge_request_templates/*.md`, and `Default.md` applies when nobody chooses one. A group can have templates that
are not in the repository. Read the file and fill it in yourself.

## Create

```bash
glab mr create --source-branch <branch> --target-branch <base> --title "<title>" --description-file <file> --yes
```

- Leave out `--fill` and `--push`: they push on their own.
- Add `--draft` when the user wants a draft or the work is not finished.
- From a fork, `--head <owner>/<repository>` names the fork.
- Write the description to a file outside the repository. A line that starts with `/`, such as `/merge` or `/assign`,
  is a command that GitLab executes. Do not add one the user did not approve.
- Add `Closes #<number>` only when merging really finishes that issue.

## Update

```bash
glab mr update <iid> --title "<title>" --description-file <file> --yes
```

This replaces the whole description. Start from the current one and keep what other people added.

## State of the pipeline

`glab ci get --merge-request <iid> --output json` once. Read the `status` field: the exit code does not tell whether the
pipeline passed.
