# The ide hook

The hook `ide` applies the same guards to the MCP tools of JetBrains IDEs as to the tools of Claude Code.

| Fact | Value |
| --- | --- |
| Events | `PreToolUse` |
| Answers | Refuses or asks |
| Settings | [`TOOLKIT_HOOKS_OFF=ide`](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) switches it off. `TOOLKIT_PROD_HOSTS` names production hosts, and `TOOLKIT_PROD_HOSTS_MODE=ask` asks instead |
| Source | [`ide_guard.py`](../../plugins/toolkit/scripts/ide_guard.py) |

## When it runs

Before a tool of an MCP server whose name it knows from the IDEs: the terminal, the file tools, SQL queries, run
configurations, the debugger, database connections and builds.

It does not run for tools of other names, and it does not check the format of what an IDE writes. For a tool that it does
not know, [permission rules](https://robertgontarski.github.io/toolkit/reference/settings/#rules-of-your-own) of Claude
Code fit.

## What it does

| Tool of the IDE | What happens |
| --- | --- |
| Terminal | The hooks [`git`](git.md), [`commands`](commands.md), [`confirm`](confirm.md) and [`attribution`](attribution.md) judge the command. Your yes to a commit does not answer the permission question of this terminal |
| Files and patches | The hook [`edit`](edit.md) judges each file |
| SQL | Refuses `DROP`, `TRUNCATE` and `DELETE` without `WHERE`, and asks before every other statement that does not only read |
| Running and settings | Asks before run configurations, actions of the IDE, builds, the debugger and database connections |

With `TOOLKIT_PROD_HOSTS` set, a database connection to such a host is refused, and one whose address the settings of the
IDE do not show leads to a question. This check is off when the hook `commands` is.

A tool that the IDE runs through `execute_tool` is judged by its name. One that the hook does not know leads to a
question.

## What it lets through

- Statements that only read, such as `SELECT`.
- Tools that only get, list, find, search or read.
- A breakpoint without a condition or a log expression.

## What it asks

A permission question of Claude Code that says what the tool does.

## What it changes

Nothing. To find where a database connection leads, it reads the data sources in the settings of your project and of
your IDEs.

## Example

Claude wants to run this query with the SQL tool of the IDE:

```text
DELETE FROM orders
```

The hook refuses it, because it has no `WHERE`. `SELECT * FROM orders` passes, and an `UPDATE` leads to a question.

## Limits

- A query too long to check leads to a question.
- Of a call that changes more than 50 files, only the first 50 are checked, and you are asked about the call.

## Related

- [`edit`](edit.md), [`git`](git.md), [`commands`](commands.md) and [`confirm`](confirm.md) hold the rules that this hook
  brings to the IDE.
