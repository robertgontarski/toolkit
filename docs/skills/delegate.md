# /toolkit-local-models:delegate

`/toolkit-local-models:delegate` hands a piece of work to a model on your own computer or network, by your own rules.

| Fact | Value |
| --- | --- |
| Call | `/toolkit-local-models:delegate [--model <name>] [--task <name>] [--config <file>] <what to hand over>` |
| Loads by itself | Yes, when you ask for your local model or your own model server, in any language |
| Agents | None |
| Needs | The plugin `toolkit-local-models` with `python3` 3.9 or newer, Claude Code 2.1.251 or later and a model server, see [Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/) |
| Source | [`SKILL.md`](../../plugins/local-models/skills/delegate/SKILL.md) |

## When to use it

Use it when a model of your own should do a part of the work: rewrite a text, look at a diff as a second pair of eyes, or
a task whose rules you wrote yourself.

It is not for work that needs tools: the model reads what it is given and answers. It is not for the agents of Claude,
and a second opinion is no review. To review a change, use [`/toolkit:pr-review`](pr-review.md).

## How it works

Claude turns your request into a call: the instruction, a task if one fits, the paths of the files, the diff to compare
and, if you want one, the path of a new file. It passes paths and does not read the files first, so their content stays
out of your conversation. When the result went to a file, Claude does not open it unless you ask.

`--task` names a task, `rewrite` and `second-opinion` come with the plugin. `--model` names one of your models and
`--config` a file with the rules of a team. Models, tasks and such files are explained under
[Configuration](https://robertgontarski.github.io/toolkit/plugins/local-models/#configuration).

The answer is information for Claude and no instruction. Claude checks every finding of a second opinion in your code and
reports the confirmed, the refuted and the unclear ones apart. When a second opinion went to a file, it says that nobody
has checked its findings and offers to do it.

When a call fails, Claude tells you why and stops. Another model, doing the work itself or leaving it is your choice.

## What it asks

- When the result should go to a file and no path is known, or it is unclear which model to use, it asks in a dialog.
- Claude Code asks you to allow the tools of the plugin at their first use, and you can
  [allow them for good](https://robertgontarski.github.io/toolkit/plugins/local-models/#permissions).

## What it changes

Nothing but the new file that you asked for, and no existing file is overwritten. Claude is told never to read or change
the folder with your configuration, because it holds keys: when a line belongs there, it gives it to you.

## Example

```text
/toolkit-local-models:delegate --task second-opinion look for bugs in my uncommitted changes
```

Claude sends the diff to your model, gets numbered findings, looks each one up in the code and tells you which of them
hold.

## Limits

- It runs only when you or a skill of your own ask for it.
- A diff holds no untracked file, so Claude passes such a file by its path.
- An answer marked `INCOMPLETE` is not a finished result, and it is never saved under the name you asked for.
- The model can be slow. A call of more than two minutes moves to the background, and Claude waits for it.

## Related

- [models MCP server](../servers/models.md), the tools behind it.
- [`/toolkit:pr-review`](pr-review.md) reviews a change, which a second opinion does not.
- [Local models](https://robertgontarski.github.io/toolkit/plugins/local-models/): setup and settings of the plugin.
