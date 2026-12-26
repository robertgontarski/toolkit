# GitLab: merge requests with `glab`

Check the login for the host of `origin` with `glab auth status --hostname <host>`. If `glab` is missing or not logged in,
still commit and push. GitLab usually prints a link that opens the new merge request form, so give the user that link.
Do not build the link yourself.

Options change between versions. If one of these is refused, read `glab mr create --help`. If the host does not answer,
ask about the VPN instead of repeating the call, and never switch off the check of certificates.

## Find the merge request and the base

```bash
glab mr list --all --source-branch <branch> --output json
glab repo view --output json
```

- The list holds open, merged and closed merge requests. Read `state`: `opened`, `merged`, `closed` or `locked`.
  `iid` is the number that the other commands take.
- Base: `target_branch` of the open merge request, then `default_branch` of the project.
- **Stacked branch.** If this branch was cut from another branch that has an open merge request, use that branch as the
  target. Against the default branch, the reviewer would see both changes. Say so in the question.

## Template

`.gitlab/merge_request_templates/*.md`, and `Default.md` applies when nobody chooses one. A group can have templates
that are not in the repository. Read the file and fill it in yourself. With several templates and no default ask which
one.

## Conflicts

`git merge-tree --write-tree --name-only origin/<base> HEAD` changes no file. Exit code 1 with a list of files is a
conflict, any other error means that you do not know. It sees only commits, so compare your uncommitted files with
`git diff --name-only HEAD...origin/<base>` too.

## Create

```bash
glab mr create --source-branch <branch> --target-branch <base> --title "<title>" --description-file <file> --yes
```

- Leave out `--fill` and `--push`: they push on their own.
- Add `--draft` when the user wants a draft or the work is not finished.
- From a fork, `--head <owner>/<repository>` names the fork.
- Title and text are in the language of the repository's commits and merge requests, also when this conversation is in
  another one: the reviewers read them, not the conversation.
- Write the description to a file outside the repository. A line that starts with `/`, such as `/merge` or `/assign`,
  is a command that GitLab executes. Do not add one the user did not approve.
- Name the ticket, whose key stands in the request, the branch name or the commits: `Closes #<number>` only when merging
  really finishes it, otherwise `Refs`. If you cannot read it, say so in the question.

## Update

```bash
glab mr update <iid> --title "<title>" --description-file <file> --yes
```

This replaces the whole description. Start from the current one and keep what other people added.

## State of the pipeline

`glab ci get --merge-request <iid> --output json` once. Read the `status` field: the exit code does not tell whether the
pipeline passed.

If it is `failed`, say why. The same command with `--status failed --with-job-details` lists the failed jobs with their
ids. Read the log with `glab ci trace <job id> > <file>`, into a file in a temporary directory, search it for the error,
and quote the lines around it with the name of the job, never the whole log and no token or password. Always give the id,
or `glab` asks for it, and do not use `glab ci view`, which opens an interactive screen.
