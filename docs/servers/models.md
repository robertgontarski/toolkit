# models MCP server

The `models` server lets Claude hand work to a model on your own computer or network and save what it answers.

| Fact | Value |
| --- | --- |
| Plugin | `toolkit-local-models`, see [Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/) |
| Tools | 2 |
| Works with | Servers with an OpenAI-compatible API, such as Ollama, llama.cpp and LM Studio, with Claude Code 2.1.251 or later |
| Settings | The options of the plugin and `~/.claude/local-models/`, see [Configuration](https://robertgontarski.github.io/toolkit/plugins/local-models/#configuration) |
| Source | [`tools.py`](../../plugins/local-models/server/models/tools.py) |

## When to use it

Install the plugin when you run a model of your own and want Claude to hand it work: a rewrite, a second opinion on a
diff, or a task with your own rules. The skill [`/toolkit-local-models:delegate`](../skills/delegate.md) tells Claude
how to use these tools.

It does not install, start or pick a model, and the model gets no tools.

## How it works

Claude Code starts the server on your machine with `python3` 3.9 or newer, and nothing else is installed. Each call reads
your configuration and tasks anew, so a change of a file needs no restart. Addresses and keys come only from the options
of the plugin and the folder of your configuration, never from the project or the environment.

The server collects what a call names, files, a short text or a diff, and refuses what may not be sent before the model
starts. It connects directly to the address of the chosen model, without the proxies of the environment, follows no
redirect and always verifies certificates. `http://` to another machine works only when you allow it.

The answer is marked `complete` or `INCOMPLETE`. With a file for the output only the path, the size and the state come
back, and no existing file is overwritten. While a call runs, the server reports progress, and when you stop the call, it
closes the connection, so the model stops too.

The version 2.1.251 of Claude Code is needed because in an older one the settings of a project could set
`CLAUDE_CONFIG_DIR`, and so name a folder of the repository as your configuration.

## Tools

| Tool | What it does | Changes something |
| --- | --- | --- |
| `list_models` | Lists your models with their machine and whether each answers and lists the model, and the tasks. | No |
| `ask_model` | Sends an instruction or a task, with files, a text or a diff, to a model and returns its answer or saves it. | Yes |

## What it asks

Claude Code asks you to allow a tool at its first use, and you can
[allow it for good](https://robertgontarski.github.io/toolkit/plugins/local-models/#permissions). The server opens no
dialog of its own.

With the `toolkit` plugin installed, its hook [`ide`](../hooks/ide.md) also judges the `output` of `ask_model` by the
rules of the hook [`edit`](../hooks/edit.md). It refuses, for example, a file on a protected branch, and asks before a
lock file, also when you allowed the tool for good.

## What it changes

On your machine, only the new file that a call names as its output, or the next free name, or the same with `.incomplete`
when the answer is not whole. It sends content to the chosen model server.

## Example

```text
Have my local model rewrite docs/intro.md into docs/intro-new.md
```

Claude calls `ask_model` with the task `rewrite`, the file and the output path. The result names the model and its
machine, the state and the saved file with its size, and no part of the text.

## Limits

- Only names of files tell what is private, their contents are not searched for secrets.
- Your permission rules such as `Read(...)` do not hold for this server.
- Without `context` in the configuration, 4096 tokens are assumed and longer input is refused.
- That an output folder can be written is not checked before the model starts. When saving fails, the answer is lost.
- A call that you stop while its file is being written can leave the file. A `git diff` that runs is not stopped.
- What a tool returns becomes part of the conversation with the model of Claude.

## Related

- [`/toolkit-local-models:delegate`](../skills/delegate.md), the skill for these tools.
- [Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/): installation, configuration and
  security.
