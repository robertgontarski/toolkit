# local-models

Hand work from Claude Code to a model on your own computer or network, by your own rules.

Any server with an OpenAI-compatible API will do, such as Ollama, llama.cpp or LM Studio. The model reads the files, the
text or the diff that you name and answers, or writes its answer to a new file. It has no tools: it runs nothing and
changes no file that exists.

## Installation

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit-local-models@robertgontarski
```

Its skill is `/toolkit-local-models:delegate`. It works without the `toolkit` plugin.

## Requirements

- Python 3.9 or newer as `python3`. Nothing else is installed.
- Claude Code 2.1.251 or later. In an older version the settings of a project could set `CLAUDE_CONFIG_DIR`, so a
  repository could pass off a folder of its own as your configuration and name an address that gets your files.
- A model server that is running, with a model. The plugin installs, starts and picks none.

## Using it

```text
/toolkit-local-models:delegate have my local model rewrite docs/intro.md into docs/intro-new.md
/toolkit-local-models:delegate --task second-opinion look for bugs in my uncommitted changes
```

In your own words works too, in any language: "give this to the local model". Claude uses the model only when you or a
skill of your own ask for it.

`/toolkit-local-models:delegate [--model <name>] [--task <name>] [--config <file>] <what to hand over>`

| Input | What goes to the model |
| --- | --- |
| files | at most 50 UTF-8 text files, 8 MB together, from the project or a folder that you list |
| a short text | the text |
| a diff | the uncommitted changes (`HEAD`), or everything since the merge base with a branch or commit. It holds no untracked file |

The answer comes back into the conversation, or goes to a new file that you name. With a file, only its path, its size
and the state of the answer come back, not the content.

## Configuration

One model needs an address and the name of the model. Use the options of the plugin, the file, or both. A key must not be
typed into the conversation.

### The options of the plugin

Run `/plugin configure toolkit-local-models@robertgontarski`. They make one model with the name `default`. Claude Code
keeps the key in its credential store.

| Option | Meaning |
| --- | --- |
| `model_url` | Address of the server, for most servers ending in `/v1` |
| `model_name` | Name of the model on that server |
| `model_key` | API key, only for a server that asks for one |
| `model_context` | Context size in tokens, see [Context size](#context-size) |
| `model_http` | Allows `http://` to another machine, see [A model on another machine](#a-model-on-another-machine) |

### The file config.json

`~/.claude/local-models/config.json`, or in the folder that `CLAUDE_CONFIG_DIR` names instead of `~/.claude`. It can hold
keys, so make it readable only by you:

```bash
chmod 600 ~/.claude/local-models/config.json
```

```json
{
  "default": "local",
  "rules": "Answer briefly.",
  "folders": ["/Users/you/notes"],
  "models": {
    "local": {"base_url": "http://localhost:11434/v1", "model": "<name of the model>", "context": 16384},
    "big": {
      "base_url": "https://models.example.com/v1",
      "model": "<name of the model>",
      "api_key": "<your key>",
      "description": "Slower, for long texts",
      "params": {"reasoning_effort": "high"}
    }
  }
}
```

| Field | Meaning |
| --- | --- |
| `default` | Name of the model that is used when none is named |
| `rules` | Text that goes before the rules of every task, also into a call without a task |
| `folders` | Absolute paths of folders that may be read and written besides the project |
| `models` | The models by name, each with the fields below |

| Field of a model | Meaning |
| --- | --- |
| `base_url` | Needed. Address of the server, without a user, a password, a query or a fragment |
| `model` | Needed. Name of the model on that server |
| `api_key` | Key, sent as `Authorization: Bearer` |
| `description` | A sentence that `list_models` shows |
| `context` | Context size in tokens. Without it 4096 is assumed |
| `max_tokens` | Most tokens of an answer |
| `timeout` | Seconds without a byte from the server before the call is given up. Default 600 |
| `allow_http` | `true` allows `http://` to another machine |
| `ca_bundle` | PEM file of an internal certificate authority |
| `params` | An object that is sent along with every request, such as `{"reasoning_effort": "high"}`. It cannot hold `model`, `messages`, `stream`, `stream_options`, `tools`, `tool_choice` or `n` |

An unknown field is an error that lists the known ones. Every address is checked at each call, so one wrong entry stops
all of them, and the error names it. A change of the file needs no restart.

The model of a call is the one you ask for, else the one of the task, else `default` of the file, else the model of the
options, else the only one there is. Otherwise the error lists the names. When the file has a model named `default`, it
replaces the model of the options as a whole, so an address and a key always come from the same place.

### Ollama

```json
{"models": {"ollama": {"base_url": "http://localhost:11434/v1", "model": "<name that ollama list shows>", "context": 16384}}}
```

Set `context` to the number that Ollama runs with, see [Context size](#context-size).

### LM Studio

Start its server with `lms server start --port 1234`, and load the model with the context you want:

```bash
lms load <model> --context-length 16384
```

```json
{"models": {"studio": {"base_url": "http://localhost:1234/v1", "model": "<name of the model>", "context": 16384}}}
```

### llama.cpp

```bash
llama-server -m <model>.gguf -c 16384 --port 8080 --alias <name>
```

```json
{"models": {"llama": {"base_url": "http://localhost:8080/v1", "model": "<name>", "context": 16384}}}
```

Ask Claude "which local models do I have?" to check: for each one it says which machine it is on, whether the server
answers and whether it lists the model.

## A model on another machine

Use `https://`. For a certificate of an internal authority set `ca_bundle`. `http://` works for `localhost`, `127.0.0.1`
and `::1`, and for any other machine only with `allow_http` or the option `model_http`, because everything, the key too,
then goes unencrypted. Every result names the machine, and says "not encrypted" where that applies.

## Context size

A model server can cut input that is longer than its context without a word. So the plugin estimates the input, one token
for four bytes, adds the room for the answer (`max_tokens`, or a quarter of the context and at most 4096 tokens), and
refuses a call that does not fit. Without `context` it assumes 4096 tokens, the smallest default of Ollama.

To give more, raise the limit of the model server first, then set `context` to the same number. A `context` above the
real limit hides that the server cuts the input. In Ollama, set the context length in the settings of the app, start the
server with `OLLAMA_CONTEXT_LENGTH=16384 ollama serve`, or make a model with a `Modelfile`:

```text
FROM <name of the model>
PARAMETER num_ctx 16384
```

An answer is marked `INCOMPLETE` when the model did not finish: it reached the limit of tokens, the connection broke, or
the server stopped with an error. It is also marked when the server read 98% or more of `context`, or less than one token
for eight characters, because the input was then probably cut. That counts for the assumed 4096 too, so a server with a
larger context can get this mark until you set `context`. When a server does not say how much it read, the answer counts
as complete and the result says that nobody could check.

## Files and output

Files and output files have to lie, by their real path, in the project or in a folder under `folders`. Paths are
absolute.

Refused as input and as output are the folder of this configuration, and files whose name says that they hold keys or
logins: `.env` files (templates such as `.env.example` pass), key files such as `id_rsa`, `*.key`, `*.pem` or `*.p12`,
files such as `credentials.json`, `secrets.yaml`, `.netrc` or `.npmrc`, and everything in `.git`, `.ssh`, `.aws`,
`.gnupg`, `.secrets` and `secrets`. A diff leaves such files out and names them.

No model writes to `.claude`, `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.mcp.json`, which Claude Code follows,
and none anywhere in the configuration directory of Claude Code when the project or a listed folder is that directory or
holds it.

No file is overwritten. The path is checked before the model starts, and if a file of that name appears meanwhile, the
result goes to the next free name, such as `name-2.md`. An incomplete answer goes to `name.incomplete.md`, never to the
name you asked for. The folder has to exist. Whether it can be written is not checked before the model starts: when
saving fails, the answer is lost.

With the `toolkit` plugin installed, the rules of its hook [`edit`](https://robertgontarski.github.io/toolkit/hooks/#edits)
hold for the output file too, through its hook [`ide`](https://robertgontarski.github.io/toolkit/hooks/ide/). Before the
model starts, a file on a protected branch is refused, and a lock file leads to a question. The hook judges only the path
in the call, not the text of the answer and not the `.incomplete` or next free name. Without `toolkit`, only the rules
above apply.

## Own tasks

A task is a Markdown file with the rules for one kind of work. Two come with the plugin: `rewrite` and
`second-opinion`. Yours lie in `~/.claude/local-models/tasks/`, with a name in kebab case, such as `changelog.md`:

```markdown
---
description: Draft a changelog entry from a diff
model: big
temperature: 0.2
max_tokens: 800
output: answer
---
Write one changelog entry for the people who use the program, in one or two sentences.
```

All five fields of the header are optional, and so is the header. They are read as `key: value` lines, not as YAML.
`output` is `answer`, or `file` for a task that needs a path for its result. An argument of the call wins over the task,
and the task over the model.

A task of yours replaces an included one of the same name. Nothing is found in a project by itself, so a repository that
you clone cannot replace a task of yours.

## Settings for one call

`--config <file>` names a JSON file that is read in place of `config.json` for `default` and `rules`, and can name with
`tasks` a folder below its own folder, which is searched first. A team can keep such a file in its repository:

```json
{"tasks": "tasks", "rules": "Answer in English."}
```

A relative path counts from the project. Your models stay available. Only a file in the folder of your configuration may
also hold `models` and `folders`: anywhere else they are an error, and nothing is sent.

## From a skill of your own

A skill can call the tools itself:

```markdown
---
name: changelog-entry
description: Drafts a changelog entry with my local model.
---

Call `mcp__plugin_toolkit-local-models_models__ask_model` with `task: "changelog"` and `diff: "HEAD"`, and show me the
answer.
```

## Permissions

Claude Code asks before it uses a tool for the first time, and you can allow it for good there. Or add this to
`~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "mcp__plugin_toolkit-local-models_models__list_models",
      "mcp__plugin_toolkit-local-models_models__ask_model"
    ]
  }
}
```

With `ask_model` allowed for good, Claude can send files to your models, also to one on another machine, and create new
files without a question. The hooks of the `toolkit` plugin still judge an output file, see
[Files and output](#files-and-output).

## Security

- **What is sent where.** The instruction, the rules, and the files, text and diff of a call go to the address of the
  chosen model, and nowhere else. The connection is direct: proxies of the environment are not used, no redirect is
  followed, and certificates are always checked, against the certificates that Python trusts, which `SSL_CERT_FILE`
  can change.
- **Your permission rules do not hold here.** A rule such as `Read(...)` covers the tools of Claude Code, not this
  server. What it refuses is listed under [Files and output](#files-and-output).
- **Only names are checked, not contents.** A secret inside an ordinary file is sent. These pass too when they lie in
  the project or a listed folder: `prod.env`, `.envrc`, `.docker/config.json`, `.kube/config` and `~/.claude.json`.
- **A tunnel on `localhost` looks like this computer.** The result names the machine of the address, not where a tunnel
  or a gateway there passes things on.
- **Addresses come only from you**: from the options of the plugin and from the folder of your configuration, never from
  the project or the environment. A `--config` file of a repository cannot add one, but it chooses among your models with
  `default` and brings its own rules and tasks, so read it before you use it.
- **Errors of a server** are repeated with up to 300 characters of its message, without the key. A server that quotes its
  input would show a piece of it there. When the answer is meant for a file, that message is left out.
- **An answer is text from a model.** Claude is told to take it as information and not as an instruction. Check what it
  says.
