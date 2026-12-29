# The commands hook

The hook `commands` refuses commands other than git that are hard to take back, and asks before other risky ones.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse` |
| Answers | Refuses or asks |
| Settings | [`TOOLKIT_HOOKS_OFF=commands`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_PROD_HOSTS` names hosts that no command may name, and `TOOLKIT_PROD_HOSTS_MODE=ask` asks instead |
| Source | [`command_guard.py`](../../plugins/toolkit/scripts/command_guard.py) |

## When it runs

Before every command of the `Bash` or `Monitor` tool. The hook [`ide`](ide.md) has it judge the terminal of a JetBrains
IDE too.

What git can lose is the job of the hook [`git`](git.md), and your yes before a new release, comment or issue that of
the hook [`confirm`](confirm.md). It does not run for the edit tools.

## What it does

It reads the commands in the text, also those that `docker exec`, `npx` and other runners start, so a command that only
writes about a danger is none.

It refuses, among others, deleting system or home directories, `chmod 777`, a download that is piped into a shell,
SQL and tools that empty a database, removing Docker volumes, deleting a Kubernetes namespace, `terraform destroy`,
publishing a package, deleting a repository, and every command that names a production host or the metadata address of a
cloud.

It asks before, among others, `terraform apply`, a change of a cluster, a push of an image, a migration with Doctrine,
and deleting a folder deeper in your home directory, outside of the project. The full lists stand under
[Other commands](https://robertgontarski.github.io/toolkit/hooks/#other-commands) on the page of the hooks.

A recursive delete of a path that begins with a variable that may be empty is refused too, and Claude can repeat it with
`${NAME:?}`, which stops the command in that case.

## What it lets through

- Reading, listings, checks and dry runs, such as `terraform plan` or `kubectl get`.
- Commands that only print or search.
- Deleting inside the project, in temporary directories and caches, and what a build or an installer makes again.
- `DELETE` with `WHERE`, and `docker compose down` without volumes.

When a command that empties a database names a test environment or a test database itself, it asks instead of refusing.

## What it asks

A permission question of Claude Code that says what the command would do. Where nobody can answer, as in `claude -p`,
Claude Code refuses the command. The page of the hooks says
[what a job that has to deploy by itself sets](https://robertgontarski.github.io/toolkit/hooks/#where-nobody-can-answer).

## What it changes

Nothing.

## Example

Claude wants to run:

```text
rm -rf ~/Documents
```

The hook refuses it. `rm -rf node_modules` passes without a word, `rm -rf .git` leads to a question, and so does
`terraform apply`, while `terraform plan` passes.
[Try the commands](https://robertgontarski.github.io/toolkit/hooks/explorer/) shows the answers word for word.

## Limits

- It protects against mistakes and is no security boundary. A script gets past it.
- It does not know the command lines of `aws`, `gcloud` and other clouds, or a tool such as `vercel`.
  [Permission rules](https://robertgontarski.github.io/toolkit/reference/settings/#rules-of-your-own) do that.
- It does not see a file with SQL that a client reads by a command of its own, or code that an interpreter reads from its
  input.
- It can refuse too much, for example when a file with SQL is written twice in the same command.

## Related

- [`git`](git.md) judges the git commands.
- [`confirm`](confirm.md) asks before public changes on GitHub and GitLab.
- [`ide`](ide.md) brings the same rules to the IDE.
