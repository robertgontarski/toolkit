# GitHub Actions

## Rights and secrets

- **`permissions` that names one right sets all others to none**, `contents: read` for the checkout included. A block on
  a job replaces the one of the workflow, it does not add to it. Start with `contents: read` above the jobs and widen it
  in the one job that needs more.
- **Pin an action by its full commit**, with the version as a comment, and let Dependabot renew it. A tag can be moved.
  A repository with a lockfile made by `gh actions-lock` needs no commits in the workflows, but a reusable workflow
  still does. Look the commit up: `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha`.
- **Text from outside never stands in `run` as `${{ ... }}`**: a title, a branch name (`github.head_ref`), a comment, an
  input. It becomes part of the script. Pass it through `env` and use `"$TITLE"`.
- `actions/checkout` leaves its token in the configuration of git, where every later step can use it. Set
  `persist-credentials: false` unless the job pushes.
- For a cloud take OIDC instead of a stored key: `id-token: write` in that job only, and a condition on `sub` at the
  cloud that names the repository and the branch or environment. **Repositories created, renamed or moved after 15 July
  2026 have ids in it**, `repo:octo-org@123456/octo-repo@456789:ref:refs/heads/main`, so look at the form before you
  write it.
- `secrets` cannot be used in `if`. Put it into `env` of the job and test that in the `if` of a step. The `if` of a job
  does not know `env`.
- A missing secret is an empty text and no error.

## Code of strangers

| Event | Whose workflow file | Secrets and a writing token |
| --- | --- | --- |
| `pull_request` from a fork | of the pull request | no |
| `pull_request` of Dependabot | of the pull request | only secrets of Dependabot, token reads only |
| `pull_request_target`, `workflow_run`, `issue_comment` | of the default branch | yes |

- **With the last row never run anything from the pull request**: `npm install`, `make` and a config file of a linter
  are code too. `actions/checkout` 7 refuses such a checkout. `allow-unsafe-pr-checkout` switches that off, so do not
  set it to get a job green.
- Split instead: `pull_request` builds and tests without rights and uploads a result, `workflow_run` reads that result
  as data and comments.
- These events may only read the caches of the default branch. `cache-mode: write` lifts that and lets a stranger put
  files into the next build of `main`.
- No self-hosted runner for a public repository: a pull request could run code on it that stays there.

## When a job runs

- **A workflow left out by `paths` or `branches` never reports, and a required check then waits forever.** A job left
  out by `if` counts as passed. So filter inside, or have one last job that all others are `needs` of, with `if:
  always()`, that fails unless every result is `success` or an expected `skipped`. Without `always()` it is skipped
  after a failure, and that does not block the merge.
- `push` and `pull_request` without a branch filter run everything twice for a branch in the same repository.
- What `GITHUB_TOKEN` does starts no other workflow, except `workflow_dispatch` and `repository_dispatch`. A tag pushed
  by a job therefore starts no release. Call that workflow with `workflow_call` instead.
- A schedule runs only on the default branch, in UTC unless `timezone` is set, late or not at all under load, and stops
  in a public repository after 60 days without activity. Avoid the full hour.

## Concurrency

- For tests: `group: ${{ github.workflow }}-${{ github.ref }}` with `cancel-in-progress: true`.
- **Never cancel a deployment, a migration or a release halfway.** Give it a fixed group and `cancel-in-progress:
  false`.
- Even then only one run waits: a newer one replaces it, and that release is left out. That is fine when the newest
  contains all before it. When every run counts, `queue: max` keeps up to 100 waiting. GitHub Enterprise Server may not
  have it.

## Steps

- **`run` without `shell` has no `pipefail`**, so `npm test | tee log` always passes. Set `defaults: run: shell: bash`.
- Set `timeout-minutes` for each job. The default is six hours.
- A cache entry never changes. Put the hash of the lock file, the system and the version of the tool into its key.
  Everybody who can open a pull request can read a cache.
- A release builds once and passes on what was tested, by digest or as an artifact, instead of building again. A tag is
  often pushed together with its commit, before that image exists: wait for it, with a limit.

## Environments and reusable workflows

- A job with `environment` gets its secrets only after the protection rules passed. **An environment that does not exist
  is created without any rule, and the job then deploys at once.** When an approval is required, let a job before it
  check that: `gh api repos/$GITHUB_REPOSITORY/environments/production` with `actions: read` lists `protection_rules`,
  and without `required_reviewers` it fails. Tell the user what to set up.
- **A repository secret can be read by every workflow on every branch**, so by everybody who may push one. A secret that
  only reviewed code may use belongs into an environment that allows only `main`.
- A run started by hand for a pull request does not show there. Report it as a commit status.
- The called workflow gets no `env` of the caller, and secrets only by name or with `secrets: inherit`. Its rights can
  only be the same or fewer.
- For the secret of an environment the called job sets `environment`, and the caller still passes the secret. If it does
  not, the value is empty without an error. `required: true` makes the call fail.

```yaml
name: CI
on:
  pull_request:
  push:
    branches: [main]
permissions:
  contents: read
defaults:
  run:
    shell: bash
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  test:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - run: make test
  required:
    if: always()
    needs: [test]
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    steps:
      - env:
          RESULTS: ${{ join(needs.*.result, ' ') }}
        run: |
          for result in $RESULTS; do
            [ "$result" = success ] || { echo "a job ended with $result"; exit 1; }
          done
```

## Check

`actionlint` finds wrong expressions, unknown keys and, with `shellcheck` installed, errors in `run`. It can be behind:
version 1.7.12 reports `queue` as unknown, although GitHub has it. It does not see missing rights, secrets or protection
rules. A new `workflow_dispatch` or schedule can only be tried once it is on the default branch. Going back means
reverting the commit. What a run has published stays published.
