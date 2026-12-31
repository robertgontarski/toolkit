# The confirm hook

The hook `confirm` asks before every commit, push, pull request and other public change on GitHub or GitLab.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse`, `PostToolUse`, `PostToolUseFailure` |
| Answers | Asks, refuses, or allows what you have approved |
| Settings | [`TOOLKIT_HOOKS_OFF=confirm`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off |
| Source | [`approvals.py`](../../plugins/toolkit/scripts/approvals.py) |

## When it runs

- Before a command of `Bash` or `Monitor` with `git`, `gh` or `glab`, and through the hook [`ide`](ide.md) in the terminal
  of a JetBrains IDE.
- Before a dialog, to check what a question about a commit says of the review.
- After a dialog, to keep your answer.
- After a command that failed, so that the yes it used can serve another try.

It does not judge whether git loses work, which is the job of the hook [`git`](git.md). It works without any skill, also
when you ask in plain words.

## What it does

A commit, a push, a pull request or another public change passes when you approved exactly this in a dialog. Otherwise
the hook asks you itself, and its question shows the message, the commits or the text that would go out. When the `Bash`
tool runs that one command and nothing else, your yes also answers the permission question of Claude Code.

A comment, an issue, a release, a run of a workflow and a request to the API that writes something count as public
changes too. [Commit, push and pull
request](https://robertgontarski.github.io/toolkit/hooks/#commit-push-and-pull-request) lists them.

The commands of `gh stack` and `glab stack` count by what they do:

| Command | What happens |
| --- | --- |
| `gh stack add` with a message, `-A` or `-u`, `glab stack save` and `amend` | A commit, with the same yes |
| `gh stack push` and `sync`, `glab stack sync --skip-mr-creation` | Asks itself, also after a yes in a dialog |
| `gh stack merge`, `unstack` and `link` with numbers | Asks and says what changes, or takes a yes from a dialog |
| `glab stack reorder`, `gh stack alias`, a command it does not know | Asks itself, also after a yes in a dialog |

[Stacked pull requests](https://robertgontarski.github.io/toolkit/guides/submit/#stacked-pull-requests) says when a
dialog counts.

It refuses:

- two of commit, push and pull request in one command,
- `gh stack submit`, `gh stack link` with a branch and `glab stack sync`, which push and open pull requests in one step;
  the reason names the separate commands to run,
- any commit, push or public change by an agent of toolkit or by a running loop,
- a question about a commit that says nothing or something untrue about the independent review, while the hook
  [`review`](review.md) is on.

When the check fails or git takes too long, it asks.

What a yes covers stands in [What a yes covers](../how-it-works/questions.md#what-a-yes-covers).

## What it lets through

- Reading, such as `gh pr view`, a GraphQL query or `git push --dry-run`.
- Commands of a stack that only read, switch or change what is here, such as `gh stack view`, `up` or `unstack --local`
  and `glab stack list` or `sync --skip-push`.
- A commit or a push in a repository made to try something: outside of your project, with no remote or only one in a
  temporary directory.
- A comment or a new issue that you send yourself in the browser, with `--web`.
- The commits that `git merge`, `revert`, `cherry-pick` and `rebase` make, and commands of `gh` and `glab` for labels,
  secrets and settings of a repository.

## What it asks

A permission question of Claude Code with what would go out. A yes to a comment, a review, a new issue or release, a run
of a workflow or a request to the API is used up by one command.
[What else needs your yes](https://robertgontarski.github.io/toolkit/guides/submit/#what-else-needs-your-yes) says when a
yes can serve another try.

## What it changes

Nothing in your project. It keeps your answers to dialogs in the data directory of the plugin, for 30 days and at most 60
for each session. It keeps them also while it is off, because other hooks read them. Only `TOOLKIT_HOOKS_OFF=all` stops
that.

## Example

With one file staged and no dialog before it, Claude runs:

```text
git commit -m "feat: add search"
```

The hook asks you and shows the branch and the message. The same command followed by `&& git push` is refused, because
each needs its own yes. `gh pr view 12` passes without a word.

## Limits

- A script, an editor, a git alias and the short name that `gh stack alias` makes, `gs` by default, get past the
  question.
- What another part of the same call writes before a commit is not seen.
- A typed answer counts only when it holds nothing but words of agreement in English or Polish.

## Related

- [`/toolkit:submit`](../skills/submit.md) asks the three questions that this hook checks.
- [`attribution`](attribution.md) checks the same texts for credits.
- [`review`](review.md) keeps the verdict that a commit question has to name.
- [When it asks](../how-it-works/questions.md).
