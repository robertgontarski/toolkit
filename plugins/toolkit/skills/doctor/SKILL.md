---
name: doctor
description: Check whether the toolkit plugin works in this environment and give the exact fix for each gap - Python for its hooks, git, the login of gh or glab, the Claude Code version, hooks that do not run, workflows for develop --flow, instruction files Claude does not load, no rule against reading secret files, loops left behind. Use when the user asks if the toolkit is set up correctly, or when its hooks, --flow or pull requests do not work. It changes nothing. Not for problems of Claude Code itself, which the built-in /doctor checks, and not for the health of the user's project.
---

# Check the setup of the toolkit

Only look and report. Do not install, log in, edit settings or delete anything, even when the fix is obvious: these are
the user's machine and accounts. If the user asks for a fix after the report, make that one.

Run each command below on its own, exactly as written, so that the user is asked for permission once at most. If one is refused, go on with the
next and name what was not checked. In a subagent, stop: it never has the Workflow tool, so the main conversation has to
run this.

1. Run `python3 --version`. If it fails or shows a version below 3.9, that is the whole result: the hooks of the plugin
   are Python scripts, and when they cannot start, Claude Code runs the commands without the check. Say how to install
   Python on this system and stop.
2. Run the checks. Write `no` instead of `yes` if this session has no tool named `Workflow`:

   ```bash
   python3 -B "${CLAUDE_PLUGIN_ROOT}/skills/doctor/scripts/check.py" --workflow-tool yes --project "${CLAUDE_PROJECT_DIR}" --data "${CLAUDE_PLUGIN_DATA}"
   ```

   Each row is a status, a name and a detail, with the fix behind `->`. `fix` is broken, `optional` can stay as it is,
   and `off` was switched off on purpose, so it is not a gap.
3. Files cannot show whether the hooks really run, so test one. Skip this if a row says that `TOOLKIT_HOOKS_OFF` switches
   off `git` or `all`. Tell the user first that the next command is a test and that **a refusal is the good result**.
   Then run `git toolkit-hook-check` with the Bash tool. A session with only the PowerShell tool gets no test: the git
   guard watches the Bash tool alone, so say that git commands run unchecked there.

   | Answer | Meaning |
   | --- | --- |
   | refused with `toolkit hooks are active` | the hooks run |
   | git says that it is not a git command | the hooks do not run |
   | anything else, such as a refusal by another rule or by the user | not known, say what stopped it |

   The test decides, also against a row about hooks: when the hooks run although a setting switches them off, that setting is
   not in effect in this session but may be in the next one, so report both. When they do not run, a `fix` row for `python`, `plugin` or `hooks` is the likely cause. Without such a row, the fix is
   `/reload-plugins` or a new session, because a plugin that was installed or updated during a session has no hooks until
   then. If that does not help, `/hooks` lists the hooks that are active.

## Report

Start with one sentence: does the plugin work here, and how many things need a fix. Then only the rows that need
attention, `fix` first, then `optional` and `off`, each with its fix. Copy commands, paths and settings from the script
without changes. Name everything that is `ok` in one line. Do not add checks or advice of your own: a guess next to checked
facts looks like one of them.

End with one line: the built-in `/doctor` checks Claude Code itself.
