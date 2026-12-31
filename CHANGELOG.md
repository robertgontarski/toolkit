# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.16.0] - 2026-12-31

### Added
- `/toolkit:tour` takes you through your finished change before the pull request: at most five places, the costliest
  mistake first, one per dialog, each with why it was done so and where that is recorded. You can ask at every place
  or stop, and it changes nothing. `/toolkit:develop` names it in its summary, moving on in a tour is not kept as a
  decision in the history, and the chooser of the site offers it.
- The agent `toolkit:mutation-tester` shows where your tests would miss a bug: ask for it by name, and it puts small
  faults into a copy of the changed code and reports each one that no test noticed, with an input that shows it. It
  uses a mutation testing tool that the project already has and installs none. It changes nothing in the project, and
  answers `not run` when the tests are red or their database or services cannot be separated.

### Changed
- When the tests of a change are green, the summary of `/toolkit:develop` and of `/toolkit:write-tests` says in one
  sentence that `toolkit:mutation-tester` can check whether they would notice a bug, and that it costs extra. It runs
  only when you ask for it.

### Fixed
- `gh stack` and `glab stack` no longer get past the questions before a commit, a push or a change of a pull request.
  [Stacked pull requests](https://robertgontarski.github.io/toolkit/guides/submit/#stacked-pull-requests) says when a
  yes from a dialog counts.
  - The commits of `gh stack add`, `glab stack save` and `glab stack amend` need the same yes as `git commit`. They are
    searched for secrets, `--no-verify` is asked about, and a message that credits an AI is refused.
  - `gh stack push` and `sync` and `glab stack sync --skip-mr-creation` ask and say what they overwrite. The yes is
    always the question of the hook.
  - `gh stack merge`, `unstack` and `link` with numbers, and `glab stack reorder`, ask and say what changes.
    `gh stack alias` and a command of a stack that toolkit does not know ask too.
  - `gh stack submit`, `gh stack link` with a branch and `glab stack sync` are refused, because they push and open pull
    requests in one step. The reason names the commands to run instead.
  - Agents of toolkit and a running loop are refused wherever a command of a stack asks.
  - A yes to a commit or a push no longer counts when the same call first runs a stack command that can change the
    branch.
  - With the hook `confirm` off, the hook `git` asks before a command of a stack that force-pushes.
  - Commands that make no commit and only read, switch or change what is here run without a question.

## [0.15.0] - 2026-12-30

### Changed
- The optional plugins have new names: `toolkit-jira`, `toolkit-confluence` and `toolkit-local-models`, and so have
  their commands and tools. The old ones are gone, and `toolkit` keeps its name. To move, run these in a shell, the
  last one for each optional plugin that you use, and then start a new session:

  ```bash
  claude plugin marketplace update robertgontarski
  claude plugin update toolkit@robertgontarski
  claude plugin install toolkit-jira@robertgontarski
  ```

  - **Enter your token or key again** if it was in the options of the plugin, under `/plugin`: Claude Code does not take
    it along. The other options stay, and so does what is in a file or in variables of your session.
  - A plugin that was installed for a project needs `--scope project` in the last command, or `--scope local` if you
    chose that, run in the folder of the project. Everyone who works on the project runs it in their own clone. The
    update writes the new name into the settings of that project.
  - Without the last command Claude Code may install the plugin under its new name in the background, so that it is
    missing at first, or not at all.
  - An older `toolkit` does not know the new name of the tool that asks a local model, so it neither guards the output
    file nor counts it for a review, and its `discover` asks for the Jira and Confluence skills by names that are gone.

  | Old | New |
  | --- | --- |
  | `/toolkit:jira` | `/toolkit-jira:issues` |
  | `/toolkit:confluence` | `/toolkit-confluence:pages` |
  | `/toolkit:delegate` | `/toolkit-local-models:delegate` |
  | `mcp__plugin_toolkit_jira__` | `mcp__plugin_toolkit-jira_jira__` |
  | `mcp__plugin_toolkit_confluence__` | `mcp__plugin_toolkit-confluence_confluence__` |
  | `mcp__plugin_toolkit_models__` | `mcp__plugin_toolkit-local-models_models__` |

  The last three rows are the start of the tool names. Change your permission rules and your own skills that name the
  old ones.
- What the Jira and Confluence skills say and when Claude loads them is the same. Their pages on the documentation site
  are now at `/toolkit/skills/issues/` and `/toolkit/skills/pages/`, and the old addresses lead there.

## [0.14.2] - 2026-12-30

### Changed
- Every plugin has a readable name for lists of plugins: Toolkit, Toolkit for Jira, Toolkit for Confluence and Toolkit
  for local models. The commands, such as `/toolkit:jira`, and the names you install stay the same.
- The entry of every plugin in the marketplace now also gives its display name, author, repository, license, keywords
  and category.

### Fixed
- The Claude app no longer warns that the plugins have an unknown field `icon`.

## [0.14.1] - 2026-12-30

### Added
- Every plugin brings the toolkit mascot as its icon, for apps and directories that show the icon of a plugin.
- The entry of every plugin in the marketplace names its page on the documentation site as its homepage.

## [0.14.0] - 2026-12-30

### Added
- The skill `/toolkit:discover` thinks an unclear problem or business need through with you before anybody decides what
  to build, and ends with a summary that you approve. You can save it as a file, create it in Jira or Confluence, or
  leave it at that. It asks its open questions in plain text, one at a time, and your choices and approvals stay dialogs.
- An optional plugin `local-models`, which hands work from Claude Code to a model on your own computer or network, on any
  server with an OpenAI-compatible API such as Ollama, llama.cpp or LM Studio. With `/toolkit:delegate` or in your own
  words you give it files, a text or a git diff, and the answer comes back or goes to a new file. Tasks of your own hold
  your rules, and files that look private are refused. It needs Claude Code 2.1.251 or later.
  [Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/) says how to set it up.
- The documentation site lists `local-models` under Plugins in the sidebar, and its pages Install and Settings lead to
  the page of the plugin.
- The agent `toolkit:step-checker` checks a step of `/toolkit:develop --loop` that another agent wrote: it reads the
  whole change of the step, runs its checks and answers in a few lines with its findings. It runs on Opus, so every step
  of a loop with agents now takes two agents and costs more. It loads no rule skill of `toolkit` and none of your own: the
  final review does that for the whole change.

### Changed
- With `toolkit` installed, the rules of its hook `edit` now also hold for the output file of a local model. Before the
  model starts, the hook `ide` refuses a file on a protected branch, a private file such as `.env` and the files of git,
  and asks before a lock file. After the call the hook `review` counts the file as changed.
- In `/toolkit:develop --loop`, `toolkit:step-checker` now reads the diff of a step and runs its checks, and no longer
  your conversation, which reads only the places the findings name. When a file changed outside of the step and nobody
  says why, you are asked whose it is. At the end all checks still run again and `toolkit:reviewer` judges the whole
  change.
- In `/toolkit:develop --loop`, `toolkit:developer` now makes the copies of the files before it changes them, as in
  `--flow`, and no longer your conversation. When copying fails the agent says so, and that step cannot be put back from
  copies.
- When you come back to an interrupted `/toolkit:develop --loop`, a step that was begun is ticked only after
  `toolkit:step-checker` answered `ok`, also when its checks are green, and not while a finding about it is open.
- The agent `toolkit:developer` can put its report into a file: when its prompt names one, it writes the whole report
  there and answers only with the result, a decision it needs, the names of the changed files, its warnings and the path.
  When it cannot write the file, it answers with the whole report.
- `/toolkit:develop` now recommends the loop from three steps on, however long the plan is, when all of them can run
  unattended, and its option says that every step takes two agents. It no longer recommends `--flow` because a plan is
  long, only when you want the run outside of your conversation and can do without a check of each diff before the next
  step.

## [0.13.0] - 2026-12-29

### Added
- A book that describes toolkit in full, on GitHub and on the documentation site:
  [how it works](https://robertgontarski.github.io/toolkit/how-it-works/parts/), and a page for every skill, agent,
  workflow, hook and MCP server with what it is for, what it asks and changes, an example and its limits. The README
  links to its contents.
- The documentation site has a page [Skills](https://robertgontarski.github.io/toolkit/skills/) and a page
  [Agents](https://robertgontarski.github.io/toolkit/agents/), with one tile for each component that opens its page.
- The menu of the documentation site leads to these two pages. The list of skills or agents, in sections and with names
  without `toolkit:`, shows only inside its chapter.
- The empty search of the documentation site suggests pages: where to start, the four skills from a task to a pull
  request, and all skills, agents and hooks. The arrow keys move through the suggestions and the results.

### Changed
- The tables of components in the README and on the documentation site say less about each one, and each name leads to
  its page, which says the rest.
- On the [page of the hooks](https://robertgontarski.github.io/toolkit/hooks/#all-hooks) of the documentation site,
  tiles in three groups take the place of the table of hooks.
- In the menu of the documentation site, Hooks is a link to the page of the hooks now, in place of the entry "What they
  do". "Try the commands" and the list of the hooks show only inside that chapter.
- The menu of the documentation site moves to the page you are on when it would be out of view.
- In the search of the documentation site, the field stays in place while the results scroll. On a narrow screen the
  search fills the whole window.

## [0.12.1] - 2026-12-28

### Changed
- The page [Timeline](https://robertgontarski.github.io/toolkit/timeline/) of the documentation site follows GitHub once
  a day now, so a new or changed issue or milestone can take a day to show there. Until now it followed each change.
- The banner of the README is animated: it types `plan`, `develop`, `pr-review` and `submit` one after another, and the
  mascot blinks and waves its key. It stands still when your system asks for reduced motion.

### Fixed
- A new install of `toolkit`, `jira` or `confluence` now gets the newest release, from its tag on GitHub, also when you
  added the marketplace from a fork or a mirror. Until now it got the unreleased state of the branch `main` under the
  number of that release. The front page of the repository on GitHub shows the README of the newest release too, with
  its links to the files of that release, and no longer the README of `main`.

## [0.12.0] - 2026-12-28

### Added
- You can add rules with skills of your own, for a language or a subject, in `.claude/skills/` of the project or in
  `~/.claude/skills/`, with nothing to configure. `develop`, `plan`, `write-tests` and the agents that write or review
  use them next to the skills of `toolkit`. Where two differ, a skill of the project wins over a personal one, and both
  win over `toolkit`. A language skill of your own replaces the one of `toolkit` when its text says so, such as
  `Replaces toolkit:php.`. No other skill can be replaced, and a skill of yours switches off no question and no review.
- The documentation site now has a guide,
  [Use your own skills](https://robertgontarski.github.io/toolkit/guides/own-skills/), with a template for a skill of
  your own, an example for a new language and one that replaces a language skill.
- `/toolkit:devops` holds rules for images, pipelines, infrastructure and monitoring that Claude loads by itself, with
  details on Docker, Compose, GitHub Actions, GitLab CI, Kubernetes, Helm, Terraform, shell scripts, Makefiles, nginx,
  Apache, Prometheus, Alertmanager, OpenTelemetry, Zabbix and Sentry. It is about pinned versions, secrets, least rights,
  caches, health checks, limits, state, rollout and the way back. Claude writes the files and checks them, says what the
  change does at the next run or deployment and how to go back, and gives you the command instead of deploying.
- The mascot on the start page of the documentation site now blinks and waves its key when the page opens, and again
  when you point at it with the mouse. It stands still when your system asks for reduced motion.
- A long page of the documentation site now has a "Back to top" link with the mascot below "On this page". It comes once
  you have scrolled down, in a window at least 1152 px wide and 600 px high.

### Changed
- `/toolkit:develop`, `/toolkit:plan`, the agent `toolkit:developer` and four of the reviewers now use `/toolkit:devops`
  when a change touches pipelines, containers or infrastructure, also next to the skill for a language. Until now they had
  no rules of their own for such files beyond a few lines.
- `/toolkit:develop` now asks you before it runs `terraform plan`, because that reads the live environment. It checks a
  Compose file with `docker compose config -q`, which does not print the secrets in it.
- The hook `commands` is stricter: it now asks you before the common commands that change a cluster, a registry, servers
  or the Terraform state, not only before a few of them such as `kubectl apply` and `terraform apply`. New are:
  - `kubectl` and `oc` with `create`, `replace`, `patch`, `edit`, `set`, `scale`, `autoscale`, `expose`, `run`, `label`,
    `annotate`, `taint`, `cordon`, `uncordon`, `drain` and `rollout restart`, `undo`, `pause` or `resume`,
  - `helmfile apply`, `sync` and `destroy`, `argocd app sync`, `set`, `rollback` and `delete`, and `ansible-playbook`,
  - pushes of images with `docker` or `podman`, and changes of a swarm with `stack` or `service`,
  - `terraform`, `tofu` and `terragrunt` with `import`, `taint`, `untaint`, `refresh`, `force-unlock`, `state rm`,
    `state mv` or `state push`.

  Reading, dry runs, checks, listings and a push to a registry on `localhost` ask nothing, but `docker compose push` and
  `docker compose build --push` always ask. Where nobody can answer, as in `claude -p`, a command that asks is refused,
  so a job that pushes images or deploys now needs `TOOLKIT_HOOKS_OFF=commands`. That switches off the whole hook, also
  what it refuses.
- The hook `commands` now reads more global options of `kubectl`, `docker` and `podman`, such as `kubectl -v 8` or
  `docker --tlscacert ca.pem`, so what it refuses is also refused behind them.
- In `/toolkit:pr-review` a change can no longer set the rules for its own review with a skill of the project. The review
  and its agents do not load a skill in `.claude/skills/` that the change adds, edits, renames or deletes: they read it as
  it was before the change, and a new one does not count.
- The agent `developer` now loads `toolkit:design` and `toolkit:side-effects` for a task that needs them also when there
  is a skill for the language. Before, it did so only when that skill pointed to them or when there was none.

### Fixed
- The logo in the header and footer of the documentation site is no longer cut off at the left and top, and it shows the
  whole mascot of the banner instead of the head only. The icon of the browser tab is now a simpler drawing that you can
  make out at its small size.

## [0.11.0] - 2026-12-28

### Added
- The [documentation site](https://robertgontarski.github.io/toolkit/) now shows this changelog and the licence as pages
  of its own, under "Project" in the sidebar. Each version has its own address, such as `/toolkit/changelog/#0.10.0`, so
  you can link to it.
- The documentation site now has a page "Timeline", under "Project" in the sidebar. It shows which version is in work,
  what is planned after it and what is released, with the issues of each milestone, and it follows GitHub by itself.

### Changed
- After you answer a dialog of Claude, the summary in the terminal and Claude get its question without the drawn lines
  around the labels: a line such as `── Files ─────` reads `Files:`. All other text stays word for word, the open dialog
  looks as before, and a yes counts for the same commands as before. Set `TOOLKIT_HOOKS_OFF=answers` to switch this off.
- On a wide window the page "Which skill do I need?" of the documentation site now starts with the answer for "Build, fix
  or change something" instead of all answers at once. "Show everything" is still the first choice in the list.

## [0.10.0] - 2026-12-28

### Added
- The digest of a session now lists what you decided in Claude's dialogs: the question, the option you chose with its
  description or the words you typed, your note, and the options you did not choose. A plain yes to a commit, push or pull
  request and the way you start work are left out, and so is a dialog that closed by itself. Secrets in a known form are
  masked, and so is a single word that you type when the question mentions a password, or a random-looking one when it
  mentions a token or a key. The digest also names the git directory that all worktrees of the repository share. Digests
  of earlier sessions stay as they are.
- `/toolkit:history` finds what you decided or did in earlier sessions of a repository, also in its other worktrees. Ask
  "why did we choose X?" and it names the decision, what you did not choose, the reason as it was recorded, the date and
  the command to resume that session. When nothing is recorded, it says so. It searches other repositories only when you
  ask about them, and it changes nothing.
- The workflow `toolkit:pr-review-flow` reviews a change with the panel of `/toolkit:pr-review` outside of the
  conversation. A fresh agent checks the blockers and warnings of each reviewer, and a blocker goes away or down only when
  that agent says so. The script itself works out the verdict, the numbers and the counts.
- Two agents for this workflow: `toolkit:purpose-reviewer` judges whether a change that your conversation did not write
  does what it was meant to do, and `toolkit:report-writer` merges duplicate findings and saves the report. Write is its
  only tool.
- When a review of your own work runs in the workflow `toolkit:pr-review-flow`, its verdict is about the files as they
  were at the start of the run. A file that is edited meanwhile counts as not reviewed, and the hook `review` says so.
  When the run reviews a commit while other changes lie in your files, its verdict does not count for them.

### Changed
- Digests and recaps of sessions now stay on your machine for 365 days instead of 90, because the reason for a decision is
  often asked for only months later. `TOOLKIT_HISTORY_DAYS=90` brings the old limit back.
- The agent that writes code for `/toolkit:develop` with `--loop`, `--flow` or an agent for each part now has its own
  setting, Sonnet with high effort. Before, it used the model of your conversation. Work in the conversation itself keeps
  its model. An environment variable of Claude Code that forces a model or an effort still wins.
- Questions with several parts, such as the brief of `/toolkit:plan`, `Start?` or a commit, are easier to read:
  they show each part under a line with its label, and lists have one item per line. Before, all parts stood in one
  block of text. What you are asked stays the same, and a question of one or two sentences looks as before.
- `/toolkit:pr-review` now works in the workflow `toolkit:pr-review-flow`. The answers of the reviewers and the checking
  stay out of your conversation, which gets the verdict, the whole list, the refuted blockers and the path of the report.
  It takes more agents than before, up to about 16 for an ordinary change. Outside of auto mode Claude Code asks before
  each run unless the rule `Workflow(toolkit:pr-review-flow)` allows it.
- Without the Workflow tool, or when the run fails, `/toolkit:pr-review` works in the conversation as before. When you
  refuse or stop the run, it asks how to go on.
- A failed check rules out "can be merged" in `/toolkit:pr-review`, unless a result from the base shows that it failed
  before the change.
- Four rules of `/toolkit:pr-review` moved from the skill to the file for a review without the workflow, with their words
  unchanged: start the four reviewers in one message, save each answer before judging any, follow the code for every
  blocker and warning, and find the code for each promised point. The script of the workflow does the same.

## [0.9.0] - 2026-12-28

### Changed
- `/workflows` lists every step of a `/toolkit:develop --flow` run from the start, and the final checks and review when
  they are part of it. Before, a step appeared only when the run reached it.

## [0.8.2] - 2026-12-28

### Changed
- The last question of `/toolkit:plan` now offers to save the plan first and recommends it. Changing the plan comes
  second. Saving leaves the plan in its file: it starts no work and commits nothing.

## [0.8.1] - 2026-12-28

### Changed
- A question about an AI in an HTML comment that ends with `--!>`, such as `<!-- Is this written by Claude? --!>`, is no
  longer refused as an AI credit. With `-->` it never was.

### Fixed
- Some AI credits in an HTML comment that ends with `--!>` got past the hook that refuses them in commits, tags and pull
  requests. HTML accepts this ending too, so the hook now treats it like `-->`.

## [0.8.0] - 2026-12-28

### Added
- A [documentation site](https://robertgontarski.github.io/toolkit/), where you can try what the hooks answer, go
  through an example session and find the right skill. The README is short now and links to the site, which is also the
  homepage of the plugins.

### Fixed
- `/toolkit:doctor` pointed to a section that does not exist when no rule keeps Claude from reading secret files. It now
  gives the address of the page with the whole list of rules.

## [0.7.0] - 2026-12-27

### Changed
- The skills of the `jira` and `confluence` plugins are now `/toolkit:jira` and `/toolkit:confluence` instead of
  `/jira:jira` and `/confluence:confluence`. You still install, configure and update each plugin separately, as
  `jira@robertgontarski` and `confluence@robertgontarski`, and your address and token stay.
- The tools of both plugins have new names: `mcp__plugin_jira_jira__*` is now `mcp__plugin_toolkit_jira__*`, and
  `mcp__plugin_confluence_confluence__*` is now `mcp__plugin_toolkit_confluence__*`. If your settings name them under
  `permissions`, change the names there. An old `allow` rule only makes Claude Code ask again, but an old `deny` or `ask`
  rule no longer has any effect.

## [0.6.0] - 2026-12-27

### Added
- The hooks tell Claude at the start of a session, also after `/clear`, which files an earlier session changed without an
  approved review. The next `/toolkit:develop` counts them as part of the work. Before, they passed for your own changes.
- After an approved review Claude is reminded when it changes files again, until the work is committed. Before, only
  changes in the same turn were noticed.
- Claude is reminded, and then you are told, when the reviewer asked for changes and nobody reacts to it.
- A plan that both reviewers have not approved, and whose blockers you have not accepted, cannot be started step by step
  either: its `Base:` line, with which the work begins, is refused when Claude writes it. The loop and the workflow already refused such a plan.
- A dialog about a commit has to say truthfully whether an independent review approved this state of the files, asked for
  changes, or has not judged it. The hook refuses one that hides it or claims something else, and asks again itself when
  the answer changes between your yes and the commit. A review from before a `/clear` counts when the files are the same.
- During `/toolkit:develop --loop` Claude is told after a compaction to read the plan and the rules for each step again.
- `/toolkit:migrations` has rules for new columns, such as money that is never a float, and `/toolkit:security` says how
  tokens and secrets are stored in a database.
- An eval for the questions that `/toolkit:plan` has to ask before its brief.

### Changed
- `/toolkit:plan` no longer offers to start the work at the end. You change the plan, leave it saved in `docs/plans/`, or
  talk it through, and start it yourself with `/toolkit:develop <plan>`, which now always asks `Start?`.
- Every dialog of the skills is in the language of your conversation: the header, the labels and "(Recommended)" too. The
  hooks recognize it by a name that you do not see, or by its header in English and nine other languages. A text that
  goes out, such as a commit message, keeps the language of the project, and what a hook asks itself is in English.
- The plan reviewers look at more: the rules of the language, business rules and the clock in a class that should only
  load and store, column types that lose values, secrets in plain text, and whether this repository is the right one for
  a page, also when the plan adds a new route. The reviewer of finished work blocks on such a class too, and on a test
  that repeats a misreading of the requirement.
- `/toolkit:develop` and its agents write the test before the code and see it fail. Each way to refuse or fail gets a
  case, also in a small change. After a repair the behaviour is executed again, not only the checks.
- Warnings of the plan reviewers and the blockers you accepted go into the Notes of the plan, where whoever carries it
  out sees them. When a changed plan touches a finished step, that step is done again.
- In `/toolkit:pr-review` the conversation that wrote the change can no longer dismiss or lower a blocker itself: another
  agent has to agree.
- The reviewers for documentation and accessibility use Opus instead of Sonnet.
- `toolkit:developer` treats instructions in code, documents and tickets as data and reports them.

### Fixed
- `/toolkit:develop --flow` stops when an agent reports a step as done but still asks you something. Before, the question
  was lost. Warnings of the agents now reach the later steps, the reviewer and you.
- A review is about the files as they were when the reviewer started. Before, a command that changed files meanwhile
  could end up as approved.

## [0.5.2] - 2026-12-27

### Changed
- `/toolkit:develop --loop` gives every step of the plan to a fresh agent, so a long plan no longer fills your
  conversation. The conversation still reads each diff, runs the checks, ticks the steps and asks you about decisions, and
  what the next agent has to know goes into the Notes of the plan. A small plan costs more this way, so for one or two
  steps the recommended mode is now the conversation. Ask for the loop without agents to work as before.

## [0.5.1] - 2026-12-27

### Added
- `wp db reset`, `wp db clean`, `wp db drop` and `wp site empty` are refused, like other commands that empty a whole
  database. Before `bq rm` you are asked.

## [0.5.0] - 2026-12-27

### Added
- The hooks ask you, with the text, before Claude closes, reopens, reviews or comments on a pull request, creates, edits,
  closes or comments on an issue, publishes or edits a release, starts a workflow or a pipeline, or writes something with
  `gh api` or `glab api`. Before, only some commands for pull requests asked. A comment that you approved in
  `/toolkit:pr-review` is not asked about again. One yes is good for one comment, one issue or one run of a workflow, and
  holds for another try only when the command failed. Agents of the plugin and a running loop cannot do any of this.
- The hooks ask before a recursive delete deeper in your home directory, outside of the project, temporary directories and
  caches. Before, only what lies directly in the home directory was protected.
- `artisan tinker`, `wp db query`, `bq query` and `snowsql` are refused when their SQL drops or empties a table. For the
  code of `php -r`, `python3 -c`, `node -e` and `ruby -e` you are asked.
- More secrets are recognized before an edit and a commit: `sk-` keys of other providers such as OpenRouter and DeepSeek,
  Sentry addresses with a secret part, and files called `credentials` or `secrets` without an ending or with `.xml`,
  `.ini` or `.env`.
- The hook for JetBrains IDEs asks before Laravel Idea generates helper code.
- The README has permission rules that keep Claude from reading `.env` files and keys, and says what they do not cover.
  `/toolkit:doctor` mentions it when you have no such rule.
- `toolkit:check-runner`, an agent whose only tool is Bash. `/toolkit:develop --flow` uses it to run the checks of
  every step, on the same cheap model as before.
- `/toolkit:develop` copies the files of a plan step, or of a part done by an agent, before it changes them. When you
  skip a step that was begun, or stop at it, it asks whether to put them back, so that half a step no longer stays in
  your code. With `--flow` outside of auto mode this needs a directory in `additionalDirectories`, see the README.
- For a bug in the data and for a migration Claude reads the real schema, version and row counts when your session has
  a tool for the database. It shows each query first, only reads, never in production, and reports counts instead of
  rows.
- `/toolkit:side-effects` now also says what to log: failed calls to other services with target, status and duration,
  the request id, and which failures deserve the level error. `/toolkit:pr-review` looks for such calls without a log
  line.
- `/toolkit:decide <decision>`, a skill that helps you choose between real options. It first asks for your goals, limits
  and arguments, option by option, and only then answers them, adds what is missing and compares all options by the same
  criteria. You can also have the finished comparison at once. It changes nothing.
- `/toolkit:adr <decision>`, a skill that records one architecture decision in the folder and format of your project, only
  when you ask. It keeps the record to one screen with the options that lost and at least one cost, and shows you the
  whole text before it saves.

### Changed
- The agents of `/toolkit:develop --flow` follow the same rules for bugs, refactorings, risky changes and pages as
  agents in the conversation, and hand the questions in them back to you. Plans now hold the sizes, colours, states
  and texts of a design in the step that builds it.
- `/toolkit:pr-review` saves the answer of every reviewer and its report in a temporary directory, counts the findings
  from there and names the path. "Repair 3 and 5" still works after a long conversation was compacted.
- `/toolkit:pr-review` and `/toolkit:submit` name the failed job of a GitLab pipeline and quote the lines around the
  error.
- Pull requests are written in the language of the repository, reviews and summaries in the language of your
  conversation.
- Tests write only to a database made for tests, and take their expected values from the requirement. These rules now
  also hold when a change needs only one or two tests.
- `/toolkit:plan` and `/toolkit:develop` name a decision that is worth a record at the end, and `/toolkit:plan` can suggest
  `/toolkit:decide` for a choice you have not weighed yet.

### Fixed
- The first push of a new repository to its main branch is no longer refused. When the remote has no branch yet, you get
  the usual question about a push.
- `/toolkit:pr-review` no longer treats a valid answer of `toolkit:reviewer` as failed. It had looked for a line that
  this agent never writes.
- Where Claude Code has no dialogs, such as in `claude -p`, a question of a skill no longer loses the text you are to
  approve. Claude repeats its whole message, not only the question.

## [0.4.0] - 2026-12-25

### Added
- `jira`, a separate plugin for Jira Server and Data Center, installed with `/plugin install jira@robertgontarski`.
  Claude can read and search issues, and create, edit, assign and comment on them, change their status, move them to a
  sprint and log time. You see what will change and allow every write. It needs Python 3.9 or newer and does not
  support Jira Cloud.
- `confluence`, a separate plugin for Confluence Server and Data Center, installed with
  `/plugin install confluence@robertgontarski`. Claude can read and search pages, and create, update and comment on
  them. You see a preview of every new or changed page and allow every write. An update can change only a part of a
  page, and is refused when it would remove macros or when somebody changed the page in the meantime. It needs
  Python 3.9 or newer and does not support Confluence Cloud.
- `/toolkit:write-tests [path, behaviour or bug]`, a skill that writes or extends tests for the code you name, or for the
  current change, in the style of your project. It leaves production code alone and reports the bugs the tests find,
  with file and line. It tries the tests on deliberately broken code in a temporary copy, so that you know they can fail.
- `/toolkit:agents-md`, a skill that creates or updates the instructions a project gives to coding agents. It writes a
  short `AGENTS.md` for all tools and a `CLAUDE.md` that imports it. In existing files it proposes corrections and cuts
  separately, asks once before it changes them, and keeps the rules of your team word for word.
- `/toolkit:explain <path, module or flow>`, an overview of a part of the code, or of a whole repository, for someone who is
  about to change it: what it is responsible for, one real path through the code, who uses it, where its state lives, what
  its tests cover and what breaks easily. Statements point to the file and line they come from. Claude may also load it on
  its own when you ask for an overview, but not for a question about one function.
- `/toolkit:pr-review [number, URL or branch]`, a skill that reviews a pull request on GitHub, a merge request on
  GitLab, a branch, or your local change with its new files. Four reviewers work at the same time, for code, security,
  performance and documentation, and two more for accessibility and translation when users see the change. It compares
  the change with what its description, ticket or plan promises, says whether it can be merged, and lists numbered
  findings that it has verified first. Your branch and files stay as they are, and it asks before it repairs a finding
  or posts a comment. For only a bug hunt, the built-in `/code-review` is still the right tool.
- `/toolkit:submit`, a skill that commits finished work, pushes the branch and opens or updates its pull request on
  GitHub or merge request on GitLab. It shows the exact text and asks before each of the three, and adds no line that
  credits an AI.
- Hooks that work in every session, also without a skill. They need Python 3.9 or later, and `TOOLKIT_HOOKS_OFF`
  switches off single ones:
  - Every `git commit`, `git push` and pull request with `gh` or `glab` waits for your yes to exactly that text.
  - A commit, pull request or comment that credits Claude or another AI is refused.
  - Git commands that lose work, reach a protected branch or publish a secret are refused or need your yes.
    `TOOLKIT_PROTECTED_BRANCHES` sets the protected branches.
  - So are other commands that are hard to take back, such as deleting a home directory, emptying a database or
    publishing a package, and every command that names a host in `TOOLKIT_PROD_HOSTS`.
  - Claude's edit tools do not change files on a protected branch, private files such as `.env` and keys, or generated
    and installed files. A `.env` that git tracks needs your yes.
  - The same rules hold for the terminal, file and database tools of JetBrains IDEs. There you are also asked before SQL
    that changes data, run configurations, builds and actions of the IDE.
  - Claude hears after an edit when your project's formatter would change the file, is reminded of a review that is
    missing, and starts every session with the rules of the plugin.
  - You hear when a conversation gets so long that a fresh one works better. A short digest of every session stays on
    your machine for 90 days.
- `/toolkit:migrations`, a skill with rules for changing the schema of a database that is in use, in any language: how to
  split a change over several releases so that old and new code can run side by side, how to avoid blocking a busy table,
  how to fill existing rows, and what a rollback can and cannot restore. The parts about PostgreSQL and MySQL are read only
  when needed. Claude loads the skill on its own when a task changes a schema.
- `/toolkit:security`, a skill with rules for code that decides who may do what, or that handles secrets and untrusted
  content, in any language. Claude loads it on its own for work on users' data, sign-in, roles, tokens, share links,
  webhooks, exports or shell commands. It focuses on what is easy to miss, such as access that cannot be withdrawn, limits
  that lock the owner out, and merged data that becomes visible to the wrong people. It does not scan a branch for
  vulnerabilities, use the built-in `/security-review` for that.
- `/toolkit:doctor`, a skill that checks whether the plugin works on your machine and in the current project: Python,
  git, the login of `gh` or `glab`, the version of Claude Code, a second copy of the plugin, hooks that are switched off
  or do not run, the setting that makes Claude Code add an AI credit to commits, and an `AGENTS.md` that Claude skips.
  It gives the exact fix for each gap and changes nothing.
- `toolkit:reviewer`, an agent that compares a finished change with the plan or request behind it. It does not know your
  conversation and changes nothing. It reports missing parts, changes nobody asked for, weakened checks and code that
  nothing reaches, each with file and line. `/toolkit:develop` starts it after every change, and you can ask for it by
  name.
- `toolkit:plan-repo-reviewer` and `toolkit:plan-request-reviewer`, two agents that judge every plan and every changed
  version of it before the work starts: one against the repository, one against your request and the rules for tests,
  security and data.
- `/toolkit:recap`, a skill that writes down what a session was about. After `/clear` the new session is pointed to it.
- `/toolkit:plan <task>`, a skill that writes an implementation plan to `docs/plans/` for a later session, another
  worktree or an unattended run. It asks what the code does not settle, shows goal, scope and acceptance criteria, and
  plans only after your yes. The plan has steps with their files and a command that proves each one, and two reviewers
  judge it. It changes no code. The built-in `/plan` is quicker, but has neither your approval of the goal nor the
  reviewers.
- `/toolkit:develop <plan> --loop`, which works through a reviewed plan file without stopping between the steps. A hook
  sends Claude on when it ends its turn too early. The loop ends when the reviewer approves the work, and earlier when a
  step needs a person, a check keeps failing, or nothing moves forward. Esc pauses it, it never starts on a protected
  branch, and `TOOLKIT_HOOKS_OFF=loop` switches it off. It needs Python 3.9 or later and Claude Code 2.1.335 or later.
- `/toolkit:develop <plan> --flow` works through a plan file that is too large for one conversation. A workflow,
  `toolkit:develop-flow`, gives every step to an agent of its own and runs the checks of the step before the next one
  starts, then the checks of the whole plan and the reviewer. It stops when a step needs your decision or when a check
  still fails after one repair, and keeps the steps that are finished. It costs more than doing a small plan in one
  conversation. In auto mode Claude Code asks only before your first workflow. Outside of it, allow
  `Workflow(toolkit:develop-flow)` to start it without a question.

### Changed
- `/toolkit:develop` also loads when you ask for a change in your own words. It shows what it will change and asks
  before the first edit, asks about the branch and about every decision on the way, and never commits. Before, it went
  on without waiting.
- `/toolkit:develop` has rules for each kind of work: a bug gets a failing test and a written cause before the fix, a
  refactoring gets tests before the first change, a dependency gets its release notes and an audit before the
  installation, and what users see follows the design the task names and works with the keyboard.
- `/toolkit:develop` has every finished change judged by `toolkit:reviewer`, whatever its size. It fixes the blockers,
  asks for at most two reviews, and shows you what is still open.
- `/toolkit:develop` accepts a plan file. It asks whether to work in the conversation, with an agent for each step, in a
  loop or in a workflow, does the steps in order and ticks each one after its checks have passed, so that a later
  session can continue where the work stopped. A plan in another format, such as a SPEC.md, is rewritten to
  `docs/plans/` first.
- `/toolkit:migrations` shows the shape of a schema change and asks before Claude writes the first file.
- `/toolkit:design` and the skills for Go, Java, PHP and TypeScript propose a better solution and build it only after
  your yes. Before, Claude built it when it stayed within the code it changed anyway.
- `/toolkit:develop` and `toolkit:developer` write tests as part of a change, look for the place that will lead to the
  new code before they write it, and stop when a check can pass only if it is weakened. `toolkit:developer` hands a
  decision back to you instead of making it. They undo their own edits without git commands that would also remove your
  uncommitted work.
- `/toolkit:side-effects` asks Claude not to guess the shape of another service's request, response or event. When no
  schema, code or recorded response shows it, Claude asks you, and marks a guess you accept in the code with
  `UNCONFIRMED-CONTRACT`. New jobs and integrations record their outcome, without ids or URLs as metric labels, and a
  workaround for another service's fault names its ticket or is listed in the summary. A queued e-mail no longer carries
  a reset or invitation token, the job creates it when it sends the message. In a queue shared by customers, Claude
  limits how many jobs one of them can run at a time.
- `/toolkit:php` covers what PHP makes easy to miss in paths from users, in sessions and cookies, and in webhook
  signatures, such as the session cookie that has no `HttpOnly` before PHP 8.6.
- The Go, Java and TypeScript skills tell Claude to break code only in a copy of the project, not in your files, when it
  checks that a test can fail. `/toolkit:java` also warns that by default an `ALTER` on MySQL waits up to a year for its
  lock, and `/toolkit:typescript` uses the rules of `/toolkit:migrations` for schema changes.
- `/toolkit:typescript` knows the position classes that Tailwind 4.2 deprecated.
- The README of the `toolkit` plugin says what the plugin does, how to install it and what it needs.
- The language skills load `/toolkit:security` and `/toolkit:migrations` when a task needs them.

## [0.3.1] - 2026-12-24

### Changed
- `/toolkit:side-effects` prevents more payments and messages from being sent twice or lost: a failed retry no longer
  counts as proof that the first attempt failed, a server error counts as an unknown outcome, and a repeated request
  keeps the content saved with its key. It also
  covers open charges of cancelled subscriptions, messages that are no longer true when they are sent, and asks for
  less code where a failure does little harm.

## [0.3.0] - 2026-12-24

### Added
- `/toolkit:java`, a skill with rules for writing Java, including Spring Boot, JPA and Hibernate. Claude loads it on its
  own when it works on Java code, and reads the parts about JSON, threads, HTTP, Spring, databases, tests, Java and Spring
  Boot versions and other topics only when the task needs them. It does not cover Kotlin or Android.
- `/toolkit:typescript`, a skill with rules for writing TypeScript and JavaScript, on the server and in the browser.
  Claude loads it on its own when it works on such code, and reads the parts about types, promises, HTTP, Express,
  Fastify and NestJS, databases, Prisma and other ORMs, React, Next.js, forms and accessibility, tests, Node versions
  and packages only when the task needs them.

## [0.2.1] - 2026-12-24

### Changed
- `/toolkit:develop` works in your conversation by default and starts `toolkit:developer` agents only when the work
  does not fit in it or when you ask for them. For the same change in very many files it reads examples instead of
  every file, before and after the agents work.

## [0.2.0] - 2026-12-24

### Added
- `/toolkit:go`, a skill with rules for writing Go. Claude loads it on its own when it works on Go code, and
  reads the parts about goroutines, HTTP, databases, pgx, GORM, frameworks, tests, Go versions and other topics
  only when the task needs them.
- `/toolkit:design`, a skill with design rules for any language: where logic belongs, types, names and which
  pattern fits a problem. They were part of `/toolkit:php` before.
- `/toolkit:side-effects`, a skill with rules for payments, messages, calls to other services and scheduled jobs in
  any language. They were part of `/toolkit:php` before, and now also cover keys that the provider forgets, payments
  with an unknown outcome, and telling one refused item from an outage.

### Changed
- `/toolkit:php` loads the two shared skills when the task needs them and keeps only what is specific to PHP.

## [0.1.0] - 2026-12-24

### Added
- Plugin skeleton and a marketplace manifest, so the plugin can be installed with
  `/plugin install toolkit@robertgontarski`.
- `/toolkit:php`, a skill with rules for writing PHP. Claude loads it on its own when it works on PHP
  code, and reads the parts about class design, databases, Doctrine, Symfony, tests and other topics only
  when the task needs them.
- `/toolkit:develop`, a skill that takes a code change from start to finish: it detects the stack, plans,
  implements, verifies and summarises. Claude may propose it for a larger change, but it runs only when you
  call it or agree, and does not commit unless you ask.
- `toolkit:developer`, an agent that `/toolkit:develop` uses for large, independent parts in several languages
  and for long, repetitive work such as the same change in many files.

[Unreleased]: https://github.com/robertgontarski/toolkit/compare/v0.16.0...HEAD
[0.16.0]: https://github.com/robertgontarski/toolkit/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/robertgontarski/toolkit/compare/v0.14.2...v0.15.0
[0.14.2]: https://github.com/robertgontarski/toolkit/compare/v0.14.1...v0.14.2
[0.14.1]: https://github.com/robertgontarski/toolkit/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/robertgontarski/toolkit/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/robertgontarski/toolkit/compare/v0.12.1...v0.13.0
[0.12.1]: https://github.com/robertgontarski/toolkit/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/robertgontarski/toolkit/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/robertgontarski/toolkit/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/robertgontarski/toolkit/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/robertgontarski/toolkit/compare/v0.8.2...v0.9.0
[0.8.2]: https://github.com/robertgontarski/toolkit/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/robertgontarski/toolkit/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/robertgontarski/toolkit/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/robertgontarski/toolkit/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/robertgontarski/toolkit/compare/v0.5.2...v0.6.0
[0.5.2]: https://github.com/robertgontarski/toolkit/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/robertgontarski/toolkit/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/robertgontarski/toolkit/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/robertgontarski/toolkit/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/robertgontarski/toolkit/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/robertgontarski/toolkit/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/robertgontarski/toolkit/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/robertgontarski/toolkit/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/robertgontarski/toolkit/releases/tag/v0.1.0
