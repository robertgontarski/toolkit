# /toolkit:doctor

`/toolkit:doctor` checks whether toolkit works on your machine and in this project, and gives the exact fix for each
gap. It changes nothing.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:doctor` |
| Loads by itself | Yes, when you ask whether toolkit is set up correctly, or when its hooks, `--flow` or pull requests do not work |
| Agents | None |
| Needs | The main conversation, not a subagent. `python3` 3.9 or later for the checks, and its absence is the first finding |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/doctor/SKILL.md) and [`check.py`](../../plugins/toolkit/skills/doctor/scripts/check.py) |

## When to use it

Use it after installing toolkit, or when a hook, the workflow or a pull request does not behave as it should.

It is not for problems of Claude Code itself, which the built-in `/doctor` checks, and not for the health of your
project.

## How it works

The skill takes no argument. It runs `python3 --version`, then a script that checks:

| Subject | What is looked at |
| --- | --- |
| Tools | Python, git, and the login of `gh` or `glab` for the host of `origin` |
| Claude Code and the plugin | the version, whether the plugin loaded completely and only once |
| Settings and hooks | settings files that cannot be read, the files of the hooks, settings that stop hooks, `TOOLKIT_HOOKS_OFF` |
| Workflows | whether `/toolkit:develop --flow` can run, and which setting stops it |
| The project | instruction files that Claude does not load, and loops left behind |
| Optional settings | the AI credit, the permission to read the files of the plugin, and a rule against reading `.env` |

Files cannot show that the hooks really run, so it then runs `git toolkit-hook-check`. A refusal is the good result.

The report starts with whether the plugin works here. It lists what is broken first, then what is optional or switched
off, each with its fix, and names everything that works in one line.

## What it asks

Nothing. Claude Code may ask your permission to run its commands, and one that you refuse is reported as not checked.

## What it changes

Nothing. It does not install, log in, edit settings or delete anything, also when the fix is obvious. When you ask for a
fix after the report, it makes that one. From the settings files it reads only the keys that the checks need, and it
prints no value of them and no address of a remote.

## Example

```text
/toolkit:doctor
```

Claude runs the checks, tells you that the next command is a test, runs it, and reports. Where the settings have no rule
against reading `.env`, for one, the report gives the rule to add and the file for it.

## Limits

- With Python older than 3.9, or none, nothing else is checked, because the hooks cannot start.
- A session that has only the PowerShell tool gets no test of the hooks, and git commands run unchecked there.
- The login of `gh` or `glab` is reported as not checked when the host does not answer.

## Related

- [`/toolkit:agents-md`](agents-md.md) repairs instruction files that Claude does not load.
- [Troubleshooting](https://robertgontarski.github.io/toolkit/help/troubleshooting/) and
  [what needs which version](https://robertgontarski.github.io/toolkit/start/install/#what-needs-which-version).
- [Keep Claude from reading secrets](https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets).
