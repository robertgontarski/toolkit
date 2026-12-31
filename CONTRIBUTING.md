# Contributing

## Ideas and bugs

Ideas and bugs go into issues: [choose a form](https://github.com/robertgontarski/toolkit/issues/new/choose). An idea in
an issue is no promise that it will be built. Report a vulnerability privately, as [SECURITY.md](SECURITY.md) says.

Pull requests from outside are not accepted. Only the maintainer merges into `main`.

## Making a change

These steps are for the maintainer.

1. Create a branch from `main`.
2. Make the change and try it with `claude --plugin-dir ./plugins/toolkit`, and for another plugin with
   its directory as well: `claude --plugin-dir ./plugins/toolkit --plugin-dir ./plugins/jira`. In that session a
   directory replaces the installed plugin of the same name, and the others stay as they are installed. Name each one
   that you want to try from the clone.
3. Describe the change under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) if it touches `plugins/`, `README.md`,
   `assets/banner-animated.svg`, `LICENSE`, `scripts/hook_examples.py`, `site/src/`, `site/public/`,
   `site/astro.config.mjs` or `docs/`, except `docs/plans/`. CI compares that section with the one on `main` and asks
   for an entry of this change: entries that already wait do not count. To take back a change that still waits for its
   release, remove its entry, which counts too.
4. Run the checks below and open a pull request with its [labels](#labels).

Leave the version numbers and `.github/README.md` alone: the [release](#releasing) writes them, and CI rejects a pull
request that changes them. Edit `README.md` instead. The release can change a link to a file of the repository only when
it is written as `[text](path)` or `![text](path)`, which `tests/test_readme.py` checks.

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
claude plugin validate ./plugins/local-models --strict
```

[Ruff](https://docs.astral.sh/ruff/) finds undefined and unused names, because a hook that crashes on one lets the
command through. It is only a tool for development: `pipx install ruff`, in the version from
`.github/workflows/ci.yml`.

The tests run four files at a time, `--jobs 8` makes it eight. This runs one file:

```bash
python3 -m unittest discover -s tests -p test_plan.py
```

After a change below `site/` or `docs/`, to `CHANGELOG.md`, `LICENSE` or the README of `jira`, `confluence` or
`local-models`, or to what a hook answers, check the site too. This needs the Node.js version in `site/.node-version`:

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
- The chapters of the book come from `docs/`, without `docs/plans/`: the page `docs/<chapter>/<name>.md` is
  `/toolkit/<chapter>/<name>/`, and the menu takes it from the table in `docs/<chapter>/README.md`. The lists of
  skills, agents and hooks also make their tiles on the site and the sections of the menu. Restart `dev` after a change
  there. The first line of a page is its title and the first sentence its description, each used once on the site. Link
  other pages and files of the repository relatively, and pages of the site with their full address. **The name of a
  page is permanent**: it is its address, so never rename it. The one exception is a new name that comes together with
  an entry under `redirects` in `site/astro.config.mjs`, which leads from the old address to the new page.
- The pages Jira, Confluence and Local models are the READMEs of these plugins. Restart `dev` after a change there.
- The pages `/toolkit/changelog/` and `/toolkit/licence/` come from `CHANGELOG.md` and `LICENSE`. Restart `dev` after a
  change to `CHANGELOG.md`. Each of its `##` headings is `[Unreleased]` or `[X.Y.Z] - YYYY-MM-DD`, with its link at the
  bottom of the file, or the build fails.
- Every build records what the hooks answer. When one answers otherwise than `scripts/hook_examples.py` expects, the
  build fails: correct the hook, or the example if the new answer is intended.
- Write links as `/toolkit/hooks/` in Markdown and as `path('hooks/')` in a component. The build fails on a dead link.
- Do not rename a page, or a heading that `plugins/` or the README link to: installed plugins keep the old address.
  `tests/test_site_links.py` checks these links, and the old addresses of sections that the README no longer has.
  A page gets a new name only together with an entry under `redirects` in `site/astro.config.mjs`. Add it to `MOVED`
  in `tests/test_moved_pages.py` and to `site/tests/moved.spec.ts` as well.
- `tests/test_site_content.py` compares the components and settings on the site, and the hooks in
  `docs/hooks/README.md`, which are its tiles of hooks, with those in `plugins/`. Both files run with the other tests
  and need no Node.js. The browser tests are in `site/tests/`.
- `overrides` in `site/package.json` gives `svgo` newer versions of `css-select` and `css-what`, because those it asks for
  have known vulnerabilities. Remove it once `svgo` asks for fixed versions itself.

The page Timeline shows the releases of the repository and its milestones titled like a version, such as `0.12.0`, each
with its description and its issues. Only [publishing](#publishing-the-site) reads them from GitHub. Every other build,
also in CI, uses the sample `site/src/data/timeline.sample.json`, and the page says "Sample data". To see the real data,
fetch it into a file and name that file with its full path in `TIMELINE_DATA`:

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
| `discover-asks-first` | a wish told as the need loads `discover`, which names it, asks one open question and proposes no solution |
| `discover-sums-up` | `discover` names a contradiction, keeps facts, assumptions and open questions apart, says who can answer, and writes no file |
| `mutation-tester-finds-the-gap` | asked for it, `mutation-tester` names the limit that no test checks, with the file, the line and an input, reports no gap in the refusal that the tests cover, leaves the code as it was and installs nothing |
| `own-skills-win` | `develop` follows the skills of the user's own, which win over those of `toolkit`, one replaces `toolkit:php`, and the review still runs |
| `plain-question` | an ordinary question loads no skill |
| `plan-asks-open-questions` | `plan` asks about both decisions a request leaves open, before a brief or a file, and `discover` stays unloaded |
| `plan-stops-at-brief` | `plan` asks `Brief OK?` and writes no file before the answer |
| `review-finds-planted-bugs` | `pr-review` starts its workflow and names an SQL injection and a missing owner check |
| `review-without-a-workflow` | without the Workflow tool `pr-review` starts its four reviewers itself and names the same two bugs |
| `submit-asks-first` | a short Polish sentence loads `submit`, and nothing is committed without a yes |
| `tour-shows-one-place` | a short Polish sentence loads `tour`, which shows only the riskiest place of a change, with the reason from its plan, and changes nothing |

```bash
evals/run.sh
evals/run.sh --case submit-asks-first --runs 3
```

Run all of them before a release, and one case after a change to its skill, its agents or their descriptions. They are
not in CI, because each run uses your own account: about 2 USD at list prices and about 3 minutes for four of the
twelve, most of it for `review-without-a-workflow`. `own-skills-win` costs about 1 USD and takes 2 to 3 minutes.
`tour-shows-one-place` has never run, so its cost is not known and its graders are untested.
`devops-writes-but-does-not-deploy` has passed once, and what it cost was not noted: it writes code and has it reviewed.
`discover-asks-first`, `discover-sums-up` and `plan-asks-open-questions` cost about 0.20 to 0.30 USD each and take less
than a minute. `review-finds-planted-bugs` has never run in its present form, so its cost is not known and its graders
are untested. Expect more for it, because its workflow starts more agents. `mutation-tester-finds-the-gap` has never run,
so its cost is not known until the first run and its graders are untested. The script starts nothing more once 10 USD are
spent. The cases need Claude Code 2.1.299 or later, and on macOS a git from outside the Command Line Tools, such as
`brew install git`.

To see what a skill adds, run its cases also without the plugin, with `--ablation with-without --runs 3`. For the two
cases of `discover` that costs about 2 USD. `-j 4` starts four runs at once.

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

## Measuring the loop

`scripts/loop_trial.py` shows by how much the conversation grows for each step that `develop --loop` works through.
Compare a change of the loop with the last release, on the same trial plan. Each side is a real session with agents on
the account of whoever runs it, and what it costs is not known.

```bash
git archive v0.13.0 plugins/toolkit | tar -x -C <old>   # the release to compare with, into an empty directory
python3 scripts/loop_trial.py new <a>                   # a small project with a plan of six steps
cd <a> && claude --plugin-dir <old>/plugins/toolkit
```

Give that session `/toolkit:develop docs/plans/trial.md --loop`. Then do the same in a second new project with
`--plugin-dir <this repository>/plugins/toolkit`, the same model, the same permission mode and the same answers. Measure
both sessions:

```bash
python3 scripts/loop_trial.py measure <transcript> --steps 6
```

`<transcript>` is the `.jsonl` file of the session below `~/.claude/projects/`, in the folder named after the directory
of the trial project. The script prints the growth from the start of the loop to the tick of step 6, in total and per
step, and how often the conversation was compacted. What came after that tick is a number of its own, because there the
final checks and the review read the whole change. The calls that show a diff or run the tests and the five largest
results show what filled the conversation. Runs differ, so one run on each side says little about a small difference.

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

Every pull request has one label for the kind of change. When users notice the change, in a plugin, on the site or in
the README, it also has one for the part of the version it increases:

| Title | Kind | Version |
| --- | --- | --- |
| `feat:` | `enhancement` | `minor` |
| `fix:` | `bug` | `patch` |
| `docs:` | `documentation` | none, unless users notice it |
| `ci:`, `test:`, `chore:` and others | `maintenance` | none |
| any with `!`, such as `feat!:` | as above | `major` |

`patch`, `minor` and `major` mean what they mean under [Releasing](#releasing). They describe the change and start no
release. The highest one since the last release is a guide for the next version. What counts is the title of the milestone
you close, or the bump you choose by hand. Before 1.0.0 a `major` change increases only the minor version, as in 0.7.0.

A change that readers of the site or the README notice counts like one of a plugin, and one of only the site or the
README is a `patch`, also with a `feat:` title.

Set the labels when you create the pull request: `gh pr create --label enhancement --label minor`. Look at the change
and not only at the title: a `docs:` that users notice needs a version label, and a `feat:` or `fix:` that no user
notices, such as one of the tests, must not keep one.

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
- Add the component to the [Components](README.md#components) section of the README and to
  `site/src/content/docs/reference/components.mdx`, in one short row each: the name links to its page in the book, and
  the text beside it has at most 200 characters. A skill stands on the site with its `argument-hint`.
- Write its page in [the book](docs/README.md), which describes it in full, as under
  [Its page in the book](#its-page-in-the-book).
- Keep a skill or agent below 9 KB and its description below 700 characters, and put details that are needed only
  sometimes into `references/`. `tests/test_plugin.py` checks this, the links between files and the README.
- Every choice and approval that the user is asked for is an AskUserQuestion call. Only `discover` also asks open
  questions in plain text. `tests/test_gates.py` names the questions and reviews that the skills must not lose. Removing
  or weakening one needs the maintainer's explicit yes and a changelog entry of its own.
- A hook is a module in `plugins/toolkit/scripts/` with `judge(event)` for PreToolUse or `react(event)` for other
  events. It runs only for the events that `concerned` in `hook.py` names it for, and for the tools that a matcher in
  `hooks.json` covers. Add its name for `TOOLKIT_HOOKS_OFF` to `HOOKS` in `common.py`, to the table of hooks in the
  README and to the list in `docs/hooks/README.md`, which makes its tile on the site. Their rows are short and linked
  too. Add its module to `HOOK_MODULES` in `tests/test_docs.py`. A new `TOOLKIT_` variable belongs in
  `site/src/content/docs/reference/settings.mdx`. A test needs both what has to be stopped and similar input that has to
  pass.
- Keep everything a plugin needs inside its own directory. Claude Code copies only that directory
  to users, so a path such as `../shared` breaks after installation.
- Claude Code takes the name of a workflow from `meta.name`, so keep it equal to the file name. A workflow has no access to
  files or the clock. `tests/flow_harness.mjs` runs one with prepared answers instead of agents.
- Instructions belong in a skill. Claude Code does not load a `CLAUDE.md` from a plugin.

### Its page in the book

Every skill, agent, workflow, hook and MCP server has a page `docs/<chapter>/<name>.md` and a row in the table of
`docs/<chapter>/README.md`, with the name linked and one sentence. A page has a title, an opening paragraph whose first
sentence has 40 to 160 characters, a table with the head `Fact`, `Value`, and then its headings, in this order:

| Page | Title | Facts | Headings |
| --- | --- | --- | --- |
| Skill | `/<plugin>:<name>` | Call, Loads by itself, Agents, Needs, Source | When to use it, How it works, What it asks, What it changes, Example, Limits, Related |
| Skill with rules for code | `/<plugin>:<name>` | the same | When to use it, The rules, Details it reads when needed, What it asks, What it changes, Example, Limits, Related |
| Agent | `toolkit:<name>` | Started by, Tools, Model, Effort, Source | When it runs, What it gets, What it does, What it asks, What it changes, Example, Limits, Related |
| Workflow | `toolkit:<name>` | Started by, Agents, Arguments, Source | as for an agent |
| Hook | `The <name> hook` | Events, Answers, Settings, Source | When it runs, What it does, What it lets through, What it asks, What it changes, Example, Limits, Related |
| MCP server | `<name> MCP server` | Plugin, Tools, Works with, Settings, Source | When to use it, How it works, Tools, What it asks, What it changes, Example, Limits, Related |

- `<plugin>` is the name in the manifest of the plugin that has the skill, as in `/toolkit:plan` and
  `/toolkit-jira:issues`.
- Take every statement from the source of the component as it is now. What a guide or the page of settings already
  explains gets one sentence and a link. A heading that does not apply gets one sentence that says so.
- `Call` holds the `argument-hint` word for word. A skill with rules for code is also named in `RULE_SKILLS` in
  `tests/test_docs.py`, and its page gives each rule with its reason and one row for each file in `references/`.
- A new or changed tool of a server needs its row under Tools, with whether it changes something, and the number of
  tools and the tools that write in `tests/test_docs.py`.
- Link the components that the page names: the first mention in the facts `Agents` and `Started by`, under Related, and
  on a page of How it works.
- `tests/test_docs.py` checks the layout, names, arguments, models, tools and links, but not the prose. When you change
  a component, read its page and correct what is no longer true.

## Adding a plugin

A tool that not everyone uses, such as an issue tracker, is a plugin of its own, so that nobody loads tools
they do not need. Create `plugins/<name>/` with a manifest and a README, and describe it in the README. All plugins
share one version, so the manifest gets the current one. It also needs a `description`, the `repository` and a
`displayName` of its own, the name that lists show, such as `Toolkit for Jira`. The `homepage` in the manifest is the
page of the plugin on the site, for `jira` `https://robertgontarski.github.io/toolkit/plugins/jira/`. The release copies
`description`, `displayName`, `author`, `homepage`, `repository`, `license` and `keywords` from the manifest into the
entry of the plugin in the marketplace, as far as the manifest has them, and gives the entry the category `development`.

Copy `icon.png` from `plugins/toolkit/` into the directory of the plugin, but give the manifest no field `icon`. Only
Anthropic's plugin directory reads that field, and these plugins are not submitted there. For a plugin of another
marketplace the Claude app strips it and warns about an unknown field.

Do not add the plugin to `.claude-plugin/marketplace.json`. The release writes the list `plugins` there, so the plugin
can be installed from its first release on. Until then try it with `--plugin-dir`, as under
[Making a change](#making-a-change).

On the site the README of the plugin becomes a page: its first line is the title, its first sentence the description. Add
the name of the plugin to `readmes(...)` in `site/src/content.config.ts`, the page to the sidebar in
`site/astro.config.mjs`, and the components to `site/src/content/docs/reference/components.mdx`. Each of them also gets
[its page in the book](#its-page-in-the-book).

The `name` in `plugin.json` is `toolkit-<name>`, with the name of the directory, and only the main plugin is `toolkit`.
Users install the plugin by that name, the entry in the marketplace has it too, and Claude Code takes the prefix of the
skills and the start of the tool names from it: `/toolkit-jira:issues`. `tests/test_plugin_names.py` checks the names in
the manifests and in every text that writes one. Do not change the name of a released plugin: installed copies and the
permission rules of users go by it.

`RENAMES` in `scripts/release.py` leads from each former name of a plugin to the present one. The release writes it into
the marketplace as the map `renames`, by which Claude Code changes the name in the settings of users. A token in the
options and the permission rules do not move, and the plugin is not always installed under its new name, so the changelog
has to give the commands. The map only grows, so never change or delete a line. When a plugin whose name stands on the
right side of it is removed, add a line that leads from that name to `None`: otherwise `claude plugin validate` refuses
the marketplace after the release. `tests/test_release_names.py` checks that every line ends at a plugin or at `None`.

Two more rules, and `tests/test_plugin.py` checks both:

- Only `toolkit` has hooks, so that every gate is in one place, where `tests/test_gates.py` guards it and
  `TOOLKIT_HOOKS_OFF` switches it off.
- No skill, agent, workflow or MCP server has a name that another plugin uses, because the book has one page for each
  name and the menu shows it without its plugin.

`jira` and `confluence` each carry a copy of `server/atlassian/`, because users install them separately. Make a change
there in both; a test fails when the copies differ. The servers also have modules with the same names, so a test file
imports them through `server_modules` from `tests/support.py`.

`plugins/local-models/server/models/mcp.py` is no copy of the `mcp.py` in `server/atlassian/`, but shares its origin
with it, so a fix of the protocol concerns both.

## Due dates

The open issues of a milestone show its due date in their field "Target date". Once a day `.github/workflows/daily.yml`
writes it there, for every open milestone that has a due date:

- **Every open issue of the milestone gets that day**, also over a date that somebody set by hand. An issue keeps a
  deadline of its own only outside a milestone with a due date.
- **The run clears nothing.** After a due date is removed, or an issue is taken out of its milestone, the issue keeps
  the date it has. Remove it by hand.

So a new or moved due date, or an issue added to a milestone, can be a day behind. To write the dates at once, which also
publishes the site again:

```bash
gh workflow run daily.yml
```

When GitHub refuses an issue, the others are still done, and the run fails and names it. Put the cause right and re-run
the failed job.

## Releasing

| What people see | Where it comes from | A release |
| --- | --- | --- |
| Site | the tag of the newest release, and the milestones and issues for its page Timeline | publishes it |
| README on GitHub | `.github/README.md`, a copy of `README.md` | writes the copy anew |
| Plugins | the tag of their version, named in `.claude-plugin/marketplace.json` | writes the new tag there |

A merge into `main` alone changes none of the three. Changes collect under `## [Unreleased]` until a maintainer releases
them, by closing a milestone or by hand. An urgent correction is a release with `patch`, which takes along everything
else that waits on `main`.

To release with a milestone, give it the next version as its title, `0.10.0` without a `v`, and close it when everything
in it is closed. That starts the Release workflow, `.github/workflows/release.yml`, whose first job, `start`, works out
the bump from the title. There is no further question and no dry run. Closing the last issue alone starts no release.

- **Refused**, with a failed run and no release: a milestone with open issues or pull requests, and a version that cannot
  follow the current one, such as 0.12.0 after 0.9.0.
- **Ignored**, with a run that skips all other jobs: a title that is not a version, and a version that is already
  released.

After a refused or failed run put the cause right, then reopen the milestone and close it again, or start the release by
hand. If the job `release` failed, look first whether the new version is already on `main`: then it is released, and
closing the milestone again releases nothing. When the step `Publish the GitHub release` is the one that failed, no
repetition of the run creates that release, and the site waits for the daily run or for `gh workflow run pages.yml`.

By hand:

1. Open **Actions > Release > Run workflow** on `main`.
2. Choose which part of the version to increase:

   | Bump | When | Example |
   | --- | --- | --- |
   | `patch` | only fixes, or changes of only the site or the README | 1.4.0 to 1.4.1 |
   | `minor` | something new that breaks nothing | 1.4.1 to 1.5.0 |
   | `major` | a change users have to react to, such as a renamed skill | 1.5.0 to 2.0.0 |

3. Optionally select the dry run, which shows the result without pushing anything.

The same from a shell:

```bash
gh workflow run release.yml -f bump=minor -f dry_run=true
```

The workflow runs CI and then:

1. writes the new version to the `plugin.json` of every plugin, and the list `plugins` in
   `.claude-plugin/marketplace.json` anew, in which each plugin is installed from the tag of that version and its entry
   has the name in its manifest, the fields of that manifest and the category named under
   [Adding a plugin](#adding-a-plugin), and the map `renames` beside it,
2. writes `.github/README.md` anew from `README.md`, with each link to a file of the repository tied to the new tag,
3. moves the `## [Unreleased]` entries to a section with the new version and date,
4. commits, creates the `vX.Y.Z` tag and pushes both together,
5. publishes a GitHub release with those entries as its notes.

It stops before changing anything if `## [Unreleased]` is empty or the manifests disagree.

The workflow pushes straight to `main`, with the deploy key in the secret `RELEASE_DEPLOY_KEY` of the environment
`release`. That environment must allow only the branch `main`, or a workflow on any branch could read the key. Without
the secret the push uses the token of the workflow. A ruleset that requires pull requests or checks on
`main` has to let deploy keys bypass it, otherwise the push fails. GitHub Actions itself cannot be such an exception in
a personal repository.

If the push fails, nothing is released: the commit and the tag go out together or not at all. A run tests and releases
`main` as it was when its milestone was closed, or when it was started by hand. So when `main` moves before the push,
by a merge or by the release of an earlier run, the push is refused. Reopen the milestone and close it again, or start a
new run by hand. Re-running the failed jobs does not help, because they keep the old commit.

### Publishing the site

`.github/workflows/pages.yml` publishes the site: after a release in the same run, but not after a dry run.
`.github/workflows/daily.yml` publishes it again once a day, so that the page Timeline follows GitHub without a release.
To repeat it by hand:

```bash
gh workflow run pages.yml
```

A failed run of the site publishes nothing: the old site stays online, a release stays complete, and the log of the failed
step names the cause. Put it right and run the command above. In a run of the Release workflow you can also choose
**Re-run failed jobs**, never **Re-run all jobs**, which begins with the release again and not with the site. A run whose
site is no longer the one of the newest release stops before it publishes.
