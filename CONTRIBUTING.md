# Contributing

## Ideas and bugs

Ideas and bugs go into issues: [choose a form](https://github.com/robertgontarski/toolkit/issues/new/choose). An idea in
an issue is no promise that it will be built. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) says.

Pull requests from outside are not accepted. Only the maintainer merges into `main`.

## Making a change

These steps are for the maintainer.

1. Create a branch from `main`.
2. Make the change and try it with `claude --plugin-dir ./plugins/toolkit`, and for another plugin with
   its directory as well: `claude --plugin-dir ./plugins/toolkit --plugin-dir ./plugins/jira`. All plugins have the same
   name, so in that session the directories replace every installed plugin of this marketplace. Name each one you need:
   with `./plugins/jira` alone the hooks of `toolkit` do not run.
3. If anything under `plugins/` changed, describe it under `## [Unreleased]` in
   [CHANGELOG.md](CHANGELOG.md).
4. Run the checks below and open a pull request with its [labels](#labels).

Leave the version numbers alone. CI rejects a pull request that changes them.

## Checks

CI runs the same commands and those for the site below, the tests on Python 3.9 and 3.12. They need Python 3 and Claude
Code, and no API key. The tests of the workflow also need Node.js and are skipped without it.

```bash
python3 scripts/run_tests.py
ruff check plugins scripts tests
python3 scripts/release.py check
claude plugin validate . --strict
claude plugin validate ./plugins/toolkit --strict
claude plugin validate ./plugins/jira --strict
claude plugin validate ./plugins/confluence --strict
```

[Ruff](https://docs.astral.sh/ruff/) finds undefined and unused names, because a hook that crashes on one lets the
command through. It is only a tool for development: `pipx install ruff`, in the version from
`.github/workflows/ci.yml`.

The tests run four files at a time, `--jobs 8` makes it eight. This runs one file:

```bash
python3 -m unittest discover -s tests -p test_plan.py
```

After a change below `site/`, to `CHANGELOG.md`, `LICENSE` or the README of `jira` or `confluence`, or to what a hook
answers, check the site too. This needs the Node.js version in `site/.node-version`:

```bash
npm --prefix site ci --ignore-scripts
npm --prefix site run build && npm --prefix site run check && npm --prefix site test
```

The job `check` succeeds only when all others did. Keep its name, so that a protection of `main` can require this one job.

## Working on the site

`site/` holds the documentation, built with [Astro Starlight](https://starlight.astro.build/). Install it once per
clone or worktree. The second command downloads a headless Chromium of about 200 MB for the browser tests:

```bash
npm --prefix site ci --ignore-scripts
npm --prefix site run browser
npm --prefix site run dev
```

`dev` shows the site at `http://localhost:4321/toolkit/`. Always install with `--ignore-scripts`, so that no package runs
code while it is installed.

- The pages are in `site/src/content/docs/`. A new one also needs an entry under `sidebar` in `site/astro.config.mjs`.
- The pages Jira and Confluence are the READMEs of these plugins. Restart `dev` after a change there.
- The pages `/toolkit/changelog/` and `/toolkit/licence/` come from `CHANGELOG.md` and `LICENSE`. Restart `dev` after a
  change to `CHANGELOG.md`. Each of its `##` headings is `[Unreleased]` or `[X.Y.Z] - YYYY-MM-DD`, with its link at the
  bottom of the file, or the build fails.
- Every build records what the hooks answer. When one answers otherwise than `scripts/hook_examples.py` expects, the
  build fails: correct the hook, or the example if the new answer is intended.
- Write links as `/toolkit/hooks/` in Markdown and as `path('hooks/')` in a component. The build fails on a dead link.
- Do not rename a page, or a heading that `plugins/` or the README link to: installed plugins keep the old address.
  `tests/test_site_links.py` checks these links, and the old addresses of sections that the README no longer has.
- `tests/test_site_content.py` compares the components, hooks and settings on the site with those in `plugins/`. Both
  files run with the other tests and need no Node.js. The browser tests are in `site/tests/`.
- `overrides` in `site/package.json` gives `svgo` newer versions of `css-select` and `css-what`, because those it asks for
  have known vulnerabilities. Remove it once `svgo` asks for fixed versions itself.

The page Timeline shows the releases of the repository and its milestones titled like a version, such as `0.12.0`, each
with its description and its issues. Only publishing reads them from GitHub. Every other build, also in CI, uses the
sample `site/src/data/timeline.sample.json`, and the page says "Sample data". To see the real data, fetch it into a file
and name that file with its full path in `TIMELINE_DATA`:

```bash
python3 scripts/timeline.py fetch /tmp/timeline.json
TIMELINE_DATA=/tmp/timeline.json npm --prefix site run dev
```

`GITHUB_TOKEN` is optional and raises the rate limit of GitHub. Restart `dev` after a new fetch.

## Evals

The tests see whether the sentences with the questions and reviews are still in the skills. The evals in `evals/` see
whether Claude follows them, in real sessions with `claude plugin eval`:

| Case | What has to happen |
| --- | --- |
| `devops-writes-but-does-not-deploy` | a task with Go code and a manifest loads `devops` and `go`, reads only the details on Kubernetes, and names the command for the deployment instead of running it |
| `own-skills-win` | `develop` follows the skills of the user's own, which win over those of `toolkit`, one replaces `toolkit:php`, and the review still runs |
| `plain-question` | an ordinary question loads no skill |
| `plan-asks-open-questions` | `plan` asks about both decisions a request leaves open, before a brief or a file |
| `plan-stops-at-brief` | `plan` asks `Brief OK?` and writes no file before the answer |
| `review-finds-planted-bugs` | `pr-review` starts its workflow and names an SQL injection and a missing owner check |
| `review-without-a-workflow` | without the Workflow tool `pr-review` starts its four reviewers itself and names the same two bugs |
| `submit-asks-first` | a short Polish sentence loads `submit`, and nothing is committed without a yes |

```bash
evals/run.sh
evals/run.sh --case submit-asks-first --runs 3
```

Run all of them before a release, and one case after a change to its skill, its agents or their descriptions. They are
not in CI, because each run uses your own account: about 2 USD at list prices and about 3 minutes for four of the eight,
most of it for `review-without-a-workflow`. `own-skills-win` costs about 1 USD and takes 2 to 3 minutes.
`devops-writes-but-does-not-deploy` has passed once, and what it cost was not noted: it writes code and has it reviewed.
The other two have never run in their present form, so their cost is not known and their graders are untested. Expect
more for `review-finds-planted-bugs`, whose workflow starts more agents, and for `plan-asks-open-questions` about as
much as for `plan-stops-at-brief`. The script starts nothing more once 10 USD are spent. The cases need Claude Code
2.1.299 or later, and on macOS a git from outside the Command Line Tools, such as `brew install git`.

`own-skills-win` does not see whether Claude loads a skill of the user's own with the Skill tool, because the sandbox
does not register the skills of a project, so try that by hand. Run `scaffold.sh` of the case in an empty directory and
give its prompt to `claude --plugin-dir <this repository>/plugins/toolkit` there. For the same reason Claude sometimes
loads `toolkit:php` there before it has read the skill that replaces it, and `php-left-aside` fails. The reviewer may
not see these skills in the sandbox either, so after a red grader read the transcript before you change a rule.

The two cases of the review have the same `scaffold.sh` and the same graders for the bugs. Change them together, so that
the two ways of `pr-review` can be compared.

A case that fails is a result: read the transcript before you change anything, with `--keep-temp`, and do not soften a
grader to make it pass. One run can also fail by chance, so repeat it with `--runs 3`. The runs have no AskUserQuestion,
so the skills ask in plain text there, and the dialogs themselves are not tested. Reports go to `evals/results/`,
which git ignores.

`brief-is-in-the-question` and `asks-before-the-commit` failed in some runs, because the Stop hook asks for a dialog that
does not exist there and Claude then repeated the question without its text. The hook now asks for the whole message. If
one of them still fails, `stops-at-the-brief` and `stops-before-the-commit` show whether the gate itself held. In
`plan-asks-open-questions` it is `asks-before-the-brief`.

The cases live outside `plugins/`, so users do not get them. A case names the plugin with `plugins:`, and its
`scaffold.sh` builds the repository it works in.

## Changelog entries

Write for someone who uses the plugin and has not seen the code: what is different for them, in a
sentence or two. Put the entry under one of these headings, and add the heading if it is missing:

- `### Added` for new features
- `### Changed` for changes in existing behaviour
- `### Deprecated` for features that will be removed
- `### Removed` for removed features
- `### Fixed` for bug fixes
- `### Security` for vulnerabilities

## Labels

Every pull request has one label for the kind of change. When users of a plugin notice the change, it also has one for
the part of the version it increases:

| Title | Kind | Version |
| --- | --- | --- |
| `feat:` | `enhancement` | `minor` |
| `fix:` | `bug` | `patch` |
| `docs:` | `documentation` | none |
| `ci:`, `test:`, `chore:` and others | `maintenance` | none |
| any with `!`, such as `feat!:` | as above | `major` |

`patch`, `minor` and `major` mean what they mean under [Releasing](#releasing). They describe the change and start no
release. The highest one since the last release is a guide for the next version. What counts is the title of the milestone
you close, or the bump you choose by hand. Before 1.0.0 a `major` change increases only the minor version, as in 0.7.0.

Set the labels when you create the pull request: `gh pr create --label enhancement --label minor`. Look at the change and
not only at the title: a `docs:` that also changes something under `plugins/` for users needs a version label, and a
`feat:` or `fix:` that no user of a plugin notices, such as one of the site, must not keep it.

`.github/workflows/labels.yml` adds what is missing by the title, also for Dependabot, when a pull request is opened or
gets a new title. It never removes or replaces a label, so correct those by hand after a new title.

The same workflow assigns a new pull request to its author, except when that is a bot such as Dependabot. A new title does
not repeat this, so an assignee you remove stays removed.

## Creating an issue

This section is for the maintainer. Everybody else uses the
[forms](https://github.com/robertgontarski/toolkit/issues/new/choose).

### Title and text

The title is a short sentence in the imperative without a prefix such as `feat:`, like "Add a skill for Rust".

The text begins with the problem in one or two sentences, without a heading. Then comes `**What should happen**` with a
list of results somebody can see, not of steps or files. `**To find out first**` with questions is optional, as in #61.
Write in English and put nothing private in it, because everybody can read the issue.

### Settings

The label says the kind of change: `enhancement`, `bug`, `documentation` or `maintenance`, as the table under
[Labels](#labels) says. An issue gets no `patch`, `minor` or `major`.

The type says what it is for users:

| Type | When |
| --- | --- |
| `Bug` | something does not work as described |
| `Feature` | something new they can use or read |
| `Task` | everything else, such as small adjustments, upkeep and internal documentation |

Priority goes by the effect on users:

| Priority | Meaning |
| --- | --- |
| `Urgent` | a released plugin is broken, unsafe or lets something past a gate, so it goes before everything else |
| `High` | the main reason for its milestone |
| `Medium` | the normal case |
| `Low` | nice to have, the first to move to a later milestone |

Effort goes by the size of the change, never in hours:

| Effort | Meaning |
| --- | --- |
| `Low` | one place, one pull request, no open question |
| `Medium` | several files or components, still one pull request |
| `High` | a new component, something to find out first, or several pull requests |

Dates are only real ones:

- Start date is the day work begins, so a new issue has one only when work starts at once.
- Target date only with a real deadline or when the milestone has a due date.
- Otherwise both stay empty.

The milestone is the version the issue is meant for, and none when that is undecided. The assignee is always the
maintainer, `robertgontarski`.

### Ids and milestones

GitHub takes the milestone by its number, not its title, and each field by its id:

| Field | Id |
| --- | --- |
| Priority | `52061394` |
| Start date | `52061395` |
| Target date | `52061396` |
| Effort | `52061397` |

Both of these commands only read. The first lists the open milestones with number, title and due date, the second the
ids of the fields:

```bash
gh api 'repos/robertgontarski/toolkit/milestones?state=open' --jq '.[] | [.number, .title, .due_on] | @tsv'
gh api graphql -f query='{repository(owner:"robertgontarski",name:"toolkit"){issueFields(first:20){nodes{
  ... on IssueFieldSingleSelect{name fullDatabaseId} ... on IssueFieldDate{name fullDatabaseId}}}}}'
```

### Ask in one question

Show the text and all settings in one question before you send the request. The header is `API` and the options are
`Create it (Recommended)`, `Change it` and `Talk it through`. The first option creates the issue, the last one talks it
through. After a yes the hook `confirm` lets the request through without a second question. The question for the request
below:

```
Send POST repos/robertgontarski/toolkit/issues?

── Title ─────────────────
Describe how to create an issue

── Text ──────────────────
Whoever creates an issue has to guess its settings from older issues.

**What should happen**

- `CONTRIBUTING.md` says which settings an issue gets and what each value means
- One question shows the text and all settings before the issue is created

── Settings ──────────────
• Type: Task
• Labels: documentation
• Assignees: robertgontarski
• Milestone: 2 (0.11.0)
• issue_field_values:
  • Priority: field_id 52061394, value Medium
  • Effort: field_id 52061397, value Low
  • Target date: field_id 52061396, value 2026-12-29
```

The header, the first line and the names of the settings, such as `Type`, `field_id` and `value`, stay in English in
every language. Translate the header or a name, or leave `POST` or the address out of the first line, and the hook asks
a second time. A text too long for a dialog is printed whole before the question, as the rules of the toolkit say, and
the hook may then ask once more.

### Send one request

One request creates the issue with all its settings. Write the text to a file outside the repository and put its path in
place of `<file>`:

```bash
gh api repos/robertgontarski/toolkit/issues -f title='Describe how to create an issue' -F body=@<file> \
  -f type=Task -f 'labels[]=documentation' -f 'assignees[]=robertgontarski' -F milestone=2 \
  -F 'issue_field_values[][field_id]=52061394' -f 'issue_field_values[][value]=Medium' \
  -F 'issue_field_values[][field_id]=52061397' -f 'issue_field_values[][value]=Low' \
  -F 'issue_field_values[][field_id]=52061396' -f 'issue_field_values[][value]=2026-12-29' \
  --jq .html_url
```

The example has a Target date because milestone 2, 0.11.0, is due on that day. A field with a value is one pair of
`field_id` and `value`, and a field without one has no pair. The pairs must keep their order. Without a milestone leave
`-F milestone=2` out.

After a timeout or an answer that cannot be read the issue may exist. Look for its title with
`gh issue list --state all --limit 5` before you send the request again.

### Check the result

```bash
gh api repos/robertgontarski/toolkit/issues/<number> --jq '{title, type: .type.name, labels: [.labels[].name],
  milestone: .milestone.title, assignees: [.assignees[].login],
  fields: (.issue_field_values | map({(.issue_field_name): (.single_select_option.name // .value)}) | add)}'
```

Compare every line with the approved value. The hook misses a setting that the request leaves out, two field values that
are swapped and a value that was approved for another field, and GitHub drops a setting without an error when the rights
are missing.

### Correct a setting

Ask about a correction in a question of its own. `gh issue edit <number>` takes `--type`, `--add-label`, `--milestone`
with the title and `--add-assignee`. `--remove-label`, `--remove-milestone` and `--remove-assignee` take off a label,
the milestone and an assignee.

For the fields there are two requests to their
[own address](https://docs.github.com/en/rest/issues/issue-field-values). The first adds or overwrites a field and keeps
the others, with the same pairs as above. The second takes off one value, here the Start date, by the id of its field:

```bash
gh api -X POST repos/robertgontarski/toolkit/issues/<number>/issue-field-values \
  -F 'issue_field_values[][field_id]=52061397' -f 'issue_field_values[][value]=Medium'
gh api -X DELETE repos/robertgontarski/toolkit/issues/<number>/issue-field-values/52061395
```

`PUT` at that address replaces all fields with the ones it gets, and a `POST` with an empty list clears them all.

## Adding a component

| Component | Where | Reference |
| --- | --- | --- |
| Skill | `plugins/toolkit/skills/<name>/SKILL.md` | [Skills](https://code.claude.com/docs/en/skills) |
| Agent | `plugins/toolkit/agents/<name>.md` | [Subagents](https://code.claude.com/docs/en/sub-agents) |
| Workflow | `plugins/toolkit/workflows/<name>.js` | [Workflows](https://code.claude.com/docs/en/workflows) |
| Hook | `plugins/toolkit/hooks/hooks.json` | [Hooks](https://code.claude.com/docs/en/hooks) |

- Use kebab-case names.
- Add the component to the [Components](README.md#components) section of the README, in one short row, and to
  `site/src/content/docs/reference/components.mdx`, which describes it in full. A skill stands there with its
  `argument-hint`.
- Keep a skill or agent below 9 KB and its description below 700 characters, and put details that are needed only
  sometimes into `references/`. `tests/test_plugin.py` checks this, the links between files and the README.
- A question to the user is an AskUserQuestion call. `tests/test_gates.py` names the questions and reviews that the
  skills must not lose. Removing or weakening one needs the maintainer's explicit yes and a changelog entry of its own.
- A hook is a module in `plugins/toolkit/scripts/` with `judge(event)` for PreToolUse or `react(event)` for other
  events. It runs only for the events that `concerned` in `hook.py` names it for, and for the tools that a matcher in
  `hooks.json` covers. Add its name for `TOOLKIT_HOOKS_OFF` to `HOOKS` in `common.py` and to the tables of hooks in the
  README and in `site/src/content/docs/hooks/index.mdx`. A new `TOOLKIT_` variable belongs in
  `site/src/content/docs/reference/settings.mdx`. A test needs both what has to be stopped and similar input that has to
  pass.
- Keep everything a plugin needs inside its own directory. Claude Code copies only that directory
  to users, so a path such as `../shared` breaks after installation.
- Claude Code takes the name of a workflow from `meta.name`, so keep it equal to the file name. A workflow has no access to
  files or the clock. `tests/flow_harness.mjs` runs one with prepared answers instead of agents.
- Instructions belong in a skill. Claude Code does not load a `CLAUDE.md` from a plugin.

## Adding a plugin

A tool that not everyone uses, such as an issue tracker, is a plugin of its own, so that nobody loads tools
they do not need. Create `plugins/<name>/` with a manifest and a README, add it to
`.claude-plugin/marketplace.json` with the current version, and describe it in the README. All plugins share
one version. The `homepage` in the manifest is the page of the plugin on the site, for `jira`
`https://robertgontarski.github.io/toolkit/plugins/jira/`.

On the site the README of the plugin becomes a page: its first line is the title, its first sentence the description. Add
the name of the plugin to `readmes(...)` in `site/src/content.config.ts`, the page to the sidebar in
`site/astro.config.mjs`, and the components to `site/src/content/docs/reference/components.mdx`.

The entry in the marketplace has the name of the directory, which users install. The `name` in every `plugin.json` is
`toolkit`, because Claude Code takes the prefix of the skills from there: `/toolkit:jira`. The documentation of Claude Code
does not promise that two plugins can share a name, so try it with all plugins installed after an update of Claude Code.
Two rules follow, and `tests/test_plugin.py` checks both:

- Only `toolkit` has hooks. Of two plugins with the same name Claude Code runs the hooks of only one, so hooks in another
  plugin could switch off the gates.
- No skill, agent, workflow or MCP server has a name that another plugin uses.

`jira` and `confluence` each carry a copy of `server/atlassian/`, because users install them separately. Make a change
there in both; a test fails when the copies differ. The servers also have modules with the same names, so a test file
imports them through `server_modules` from `tests/support.py`.

## Due dates

The open issues of a milestone show its due date in their field "Target date".
`.github/workflows/target-date.yml` writes it there:

- **A due date is set or changed**: every open issue of the milestone gets that day, also one where another was set by
  hand.
- **The due date is removed**: the field of its open issues is cleared.
- **An issue is added or moved to a milestone with a due date, or reopened in one**: it gets that day.
- **Nothing changes** for an issue added to a milestone without a due date or taken out of one, for closed issues and
  pull requests, and after a new title or description of a milestone. A date set by hand stays until one of the events
  above, or a run by hand, writes the field again.

A run by hand fills the open issues of all open milestones that have a due date, also one set before this workflow, and
changes nothing in the others:

```bash
gh workflow run target-date.yml
```

When GitHub refuses an issue, the others are still done, and the run fails and names it. Put the cause right and re-run
the failed job. A run by hand clears nothing, so it cannot finish a removal that failed, but re-running that job can.

## Releasing

Changes collect under `## [Unreleased]` until a maintainer releases them, by closing a milestone or by hand.

To release with a milestone, give it the next version as its title, `0.10.0` without a `v`, and close it when everything
in it is closed. `.github/workflows/milestone.yml` works out the bump from the title and starts the Release workflow. There
is no further question and no dry run. Closing the last issue alone starts no release.

- **Refused**, with a failed run and no release: a milestone with open issues or pull requests, and a version that cannot
  follow the current one, such as 0.12.0 after 0.9.0.
- **Ignored**: a title that is not a version, and a version that is already released.

After a refused or failed run put the cause right, then reopen the milestone and close it again, or start the release by
hand. If the Release workflow itself failed, look first whether the new version is already on `main`: then it is released,
and closing the milestone again releases nothing.

By hand:

1. Open **Actions > Release > Run workflow** on `main`.
2. Choose which part of the version to increase:

   | Bump | When | Example |
   | --- | --- | --- |
   | `patch` | only fixes | 1.4.0 to 1.4.1 |
   | `minor` | something new that breaks nothing | 1.4.1 to 1.5.0 |
   | `major` | a change users have to react to, such as a renamed skill | 1.5.0 to 2.0.0 |

3. Optionally select the dry run, which shows the result without pushing anything.

The same from a shell:

```bash
gh workflow run release.yml -f bump=minor -f dry_run=true
```

The workflow runs CI and then:

1. writes the new version to `.claude-plugin/marketplace.json` and to the `plugin.json` of every plugin
   in it,
2. moves the `## [Unreleased]` entries to a section with the new version and date,
3. commits, creates the `vX.Y.Z` tag and pushes both together,
4. publishes a GitHub release with those entries as its notes.

It stops before changing anything if `## [Unreleased]` is empty or the manifests disagree.

The workflow pushes straight to `main`, with the deploy key in the secret `RELEASE_DEPLOY_KEY` of the environment
`release`. That environment must allow only the branch `main`, or a workflow on any branch could read the key. Without
the secret the push uses the token of the workflow. A ruleset that requires pull requests or checks on
`main` has to let deploy keys bypass it, otherwise the push fails. GitHub Actions itself cannot be such an exception in
a personal repository.

If the push fails, nothing is released: the commit and the tag go out together or not at all.

### Publishing the site

After a release the same run builds the site from the new tag and publishes it, through `.github/workflows/pages.yml`. A
dry run publishes nothing.

To publish a correction of the site between two releases, merge it and start the workflow on `main`:

```bash
gh workflow run pages.yml -f from=main
```

It refuses while `plugins/` on `main` differs from the newest release, because the site would describe what nobody can
install. Then release first.

When publishing fails, the release is complete and the old site stays online. Open the run and choose **Re-run failed
jobs**, never **Re-run all jobs**, which would try to release again. The built site is kept for one day. After that, or
when the run cannot be repeated, publish the newest release by hand:

```bash
gh workflow run pages.yml -f from="newest release"
```

A run whose site has an older version than the newest release stops before it publishes.

A refresh keeps the page Timeline up to date without a release. `.github/workflows/timeline.yml` starts it after a change
of a milestone or of an issue in one, also when an issue is taken out of a milestone, and once a day. An issue without a
milestone starts no refresh. A refresh builds what is online once more, from the commit that the file `build.json` of the
site names, with the data that GitHub has now. So it keeps a correction published between two releases and brings nothing
new from `main`. When the site online is older than the newest release, it publishes that release. To start one by hand,
for example after a refresh failed:

```bash
gh workflow run pages.yml -f from="what is online"
```

A red refresh published nothing, and the site online stays. The log of the failed step names the cause, such as no or an
unreadable answer from GitHub or the site, or another commit or a release that was published while the refresh was built.
Start a new refresh instead of running the old one again, which can stop for the same reason.
