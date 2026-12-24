# GitLab: reading and commenting with `glab`

If `glab` is missing or not logged in, ask the user for the target branch and the description. The commits still come
from git, as below.

## The version

```bash
glab mr view <iid> --output json
git fetch origin merge-requests/<iid>/head
git diff <diff_refs.base_sha>...<sha>
```

- `sha` is the head commit. After the fetch, `git show <sha>:<path>` reads a file without a checkout. `base_sha` is
  the point where the branch was cut, so it stays right when the target branch moves on or the merge request is
  merged.
- A `source_project_id` that differs from `target_project_id` is a fork. Do not run its code without asking.
- `has_conflicts` and `draft` belong in the verdict.
- `origin` can be a fork. Then fetch from the URL of the target project, and add `--repo <group>/<project>` to the
  `glab` commands.

## The purpose and what was already said

The JSON has `title` and `description`. Read the issue it names with `glab issue view <number> --comments`, and the
discussion with `glab mr view <iid> --comments --per-page 100`. Check first what was already raised: list it only if
it is still open, and say who raised it.

## The pipeline

`glab ci get --merge-request <iid> --output json`: read `status`, because the exit code does not tell whether the
pipeline passed. Compare its `sha` with the head commit. If they differ, it ran for an older commit, or for the result
of merging into the target branch.

## A comment

Only after the user approved the exact text. Write it to a file outside the repository. A line that starts with `/`,
such as `/approve` or `/merge`, is a command that GitLab executes, so do not leave one in the text.

```bash
glab api --method POST projects/<target_project_id>/merge_requests/<iid>/notes --field "body=@<file>"
```

This makes a plain comment. `glab mr note` starts a thread that can block the merge until somebody resolves it.
