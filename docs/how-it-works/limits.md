# Limits

toolkit guards against mistakes and is no security boundary, so some things get past it.

## What it never does

The skills give Claude these rules. The hooks enforce some of them, not all.

- It does not commit, push or open a pull request without your yes. [`/toolkit:develop`](../skills/develop.md), a loop
  and the agents do none of the three.
- It puts no credit for Claude or another AI into a commit, a tag or a pull request.
- [`/toolkit:submit`](../skills/submit.md) does not merge or release. `/toolkit:develop` never deploys and never
  migrates a shared database.
- [`/toolkit:pr-review`](../skills/pr-review.md) changes no file of your project.
- It does not weaken a check to make it pass, such as by skipping a test or lowering an analysis level.
- It does not undo its own edits with `git restore`, `checkout`, `reset` or `stash`, which would take your uncommitted
  work too.
- The server [`jira`](../servers/jira.md) cannot delete anything. The server [`confluence`](../servers/confluence.md)
  cannot delete or move pages, change permissions or upload files.

## A refusal is final

When a hook refuses something and names no way on, Claude is told to say what was refused and why, and to leave it there.
It is not to reach the same result with another spelling, tool or agent, and never to change a hook or a `TOOLKIT_`
setting. A refused command that you do want, you can run yourself, in Claude Code with `!` in front.

## What gets past the hooks

- A script or a git alias.
- A file that a shell command writes, because the hook [`edit`](../hooks/edit.md) sees only the edit tools.
- The PowerShell tool.
- A secret in a format that the hooks do not know.
- Reading: no hook keeps Claude from reading a file with secrets.
  [Permission rules](https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets) do.
- A hook that crashes or takes too long does not stop the work. When the check of a commit, a push or another public
  change fails, [`confirm`](../hooks/confirm.md) asks you, as long as it can still answer.
- The commits that `git merge`, `revert`, `cherry-pick` and `rebase` make, and commands of `gh` and `glab` for labels,
  secrets and settings of a repository.
- A commit or a push in a repository made to try something: outside of your project, with no remote or only one in a
  temporary directory.

Without Python 3.9 or later as `python3` no hook runs. Claude is told so at the start of a session.

For rules that must hold, use branch protection on the server and an account without rights to production. See
[What they do not see](https://robertgontarski.github.io/toolkit/hooks/#what-they-do-not-see).

## What it stores on your machine

The hooks write into the data directory of the plugin, below `~/.claude/plugins/data/`.

| What | Kept for |
| --- | --- |
| A digest of every session and the recaps you save: your decisions, the first line of each prompt, names of changed files, `git`, `gh` and `glab` commands, agents and skills. Secrets in a known form are masked in the digest | 365 days. `TOOLKIT_HISTORY_DAYS` sets another number, and `0` keeps them |
| Your answers to dialogs, each with its whole question, the branch and the commit. Nothing is masked here | 30 days, at most 60 for each session |
| What the reviews of a session found, and which files it changed | 30 days |
| The verdicts on plans | no time limit, for at most 200 versions of plans |
| The state of a loop | while it runs. A note that it ended is deleted after 30 days |
| The size of a conversation, for the warning that it got long | 30 days |
| Compiled Python files | 30 days |

Old files are deleted when the plugin is used again, not by a timer. The digest holds no content of files
and no output of commands, and only your user can read it.
[`history.py`](../../plugins/toolkit/scripts/history.py) says what goes into it, and the guide explains
[the digest of every session](https://robertgontarski.github.io/toolkit/guides/long-sessions/#the-digest-of-every-session).

Outside of that directory, the copies of files that are made before an agent changes them, the reports of the agents of a
loop with the list of changed files at the start of each step, and the reports of reviews go into temporary directories.
toolkit does not delete them. Plans, decision records and `AGENTS.md` are files in your
repository.

## What leaves your machine

- The plugin `toolkit` has no server of its own and sends no usage data.
- The skills run `git`, `gh` and `glab` against your remote, to fetch, push and read or write pull requests. A hook asks
  your remote for its branches to see whether a first push may go to `main`.
  [`/toolkit:doctor`](../skills/doctor.md) checks the login of `gh` or `glab`.
- The servers `jira` and `confluence` send requests, with your token, only to the address you configured. They follow no
  redirects and always verify certificates.
- The server [`models`](../servers/models.md) of `toolkit-local-models` sends the instruction, the rules, and the files,
  text and diff of a call to the address of the chosen model, which can be another machine. `http://` to one is
  unencrypted and works only when you allow it. Proxies of the environment are not used and no redirect is followed.
  Permission rules such as `Read(...)` do not hold for this server, and only names of files, not their contents, keep
  secrets back. See [Security](https://robertgontarski.github.io/toolkit/plugins/local-models/#security).
- Whatever Claude reads, such as code, a digest, an issue or a page, becomes part of the conversation with the model, as
  in every session of Claude Code.
