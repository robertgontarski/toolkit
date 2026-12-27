# GitHub: reading and commenting with `gh`

If `gh` is missing or not logged in, ask the user for the base branch and the description. The commits still come from
git, as below.

## The version

```bash
gh pr view <number> --json number,title,body,state,isDraft,author,isCrossRepository,baseRefName,baseRefOid,headRefOid,mergeable,closingIssuesReferences
git fetch origin <baseRefOid> pull/<number>/head
git diff <baseRefOid>...<headRefOid>
```

- Always give the number. Without it `gh` looks the pull request up by branch, and it can find an old one.
- The pull request can belong to another repository than `origin`, for example when `origin` is your fork. Then fetch
  from the URL of that repository, and add `--repo <owner>/<repository>` to every `gh` command.
- After the fetch, `git show <headRefOid>:<path>` reads a file without a checkout. Use the hashes and not the
  branches: the author can push in the meantime, `origin/<base>` can be old, and after a merge the base already holds
  the change.
- `isCrossRepository: true` is a fork. Do not run its code without asking.
- `mergeable: CONFLICTING` belongs in the verdict. `UNKNOWN` only means that GitHub has not worked it out yet.

## The purpose and what was already said

- `gh issue view <number> --json title,body,comments` for each issue in `closingIssuesReferences`. With `--comments`
  the body is left out.
- `gh pr view <number> --comments` gives the conversation and the reviews. Comments on lines are only in
  `gh api --paginate repos/<owner>/<repository>/pulls/<number>/comments`. Check first what was already raised: list it
  only if it is still open, and say who raised it.

## The checks

`gh pr checks <number>`: exit code 8 means some are still running, 1 means a failure or that there are no checks. 0
means only that nothing failed: skipped checks count as passed, and runs that wait for an approval, usual for a new
author of a fork, are missing. See that the tests are in the list. For a failure read
`gh run view <run id> --log-failed`; the run id is in the link.

## A comment

Only after the user approved the exact text. Write it to a file outside the repository, because the shell runs text in
backticks inside `--body "..."`.

```bash
gh pr comment <number> --body-file <file>
```

If the user wants the comments on the lines, show the text of each of them before you ask, because the hook `confirm` asks
again about a text the user has not seen. Then send one review:
`gh api --method POST repos/<owner>/<repository>/pulls/<number>/reviews --input <file>`, with a JSON file that holds
`commit_id`, `event: "COMMENT"`, `body`, and `comments` with `path`, `line`, `side: "RIGHT"` and `body`. Without
`event` the review stays a draft that nobody else sees. A line outside the diff is refused, so put such a finding in
`body`.
