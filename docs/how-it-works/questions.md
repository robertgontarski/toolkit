# When it asks

toolkit asks before a step that is yours to decide, and it takes no silence for a yes.

## Dialogs

Every choice or approval is a dialog in Claude Code, not a question in plain text, and not a statement such as "I will go
on unless you object".

- As a rule the recommended answer comes first and "talk it through" comes last. After that one, nothing goes on until
  you both agree. Some questions differ: the one about [blockers left in a plan](reviews.md) recommends nothing.
- The dialog is in the language of your conversation. What a hook asks itself is in English.
- The text you approve stands in the question, word for word. A text that is too long for a dialog is printed whole
  above it, and the question says so.
- A question with several parts shows each under a line with its label. After your answer the hook
  [`answers`](../hooks/answers.md) puts a plain `Files:` in place of such a line.

One skill also asks in plain text: [`/toolkit:discover`](../skills/discover.md) asks its open questions that way, one at
a time, because ready options would put answers into your mouth. Its choices and approvals are dialogs.

## Where it asks

| Skill | What it asks about |
| --- | --- |
| [`/toolkit:plan`](../skills/plan.md) | what is open and changes the result, the goal before anything is planned, blockers that are left, how to go on |
| [`/toolkit:develop`](../skills/develop.md) | the start, with the way of working and the branch, decisions on the way, a check that stays red, blockers that are left, how to go on |
| [`/toolkit:pr-review`](../skills/pr-review.md) | what to review when that is open, how much of a very large change, the base branch and the description when `gh` or `glab` cannot tell, running foreign code, reviewing in the conversation when you refuse or stop the workflow, how to go on, the text of a comment |
| [`/toolkit:submit`](../skills/submit.md) | the commit with its message, the push, the pull request with its text |

Other skills ask when there is something to decide: [`/toolkit:adr`](../skills/adr.md), for one, shows the whole record
before it saves it.
The hooks ask on their own before some commands and edits, such as `terraform apply` or a change of a lock file.
[What the hooks do](https://robertgontarski.github.io/toolkit/hooks/) lists them.

## A separate yes for commit, push and pull request

Each of the three needs its own yes, directly before the command. A request such as "commit and open a pull request"
names the goal and approves nothing, also when it is urgent or says not to ask. A command that does two of the three is
refused.

The hook [`confirm`](../hooks/confirm.md) holds this also when no skill is loaded. It asks in the same way before other
public changes on GitHub and GitLab, such as a comment, an issue, a release or a run of a workflow. The guide lists
[what else needs your yes](https://robertgontarski.github.io/toolkit/guides/submit/#what-else-needs-your-yes).

For stacked pull requests, `gh stack submit`, `gh stack link` with a branch and `glab stack sync` push and open pull
requests in one step, so `confirm` refuses them and names the separate commands to run. The commits of `gh stack` and
`glab stack` need the same yes as `git commit`.
[Stacked pull requests](https://robertgontarski.github.io/toolkit/guides/submit/#stacked-pull-requests) lists what asks
and what passes.

While `confirm` is on, the agents of toolkit and a running loop cannot commit, push or publish at all.

## What a yes covers

A yes is for what the question showed, in the conversation where you gave it.

| You said yes to | It no longer holds when |
| --- | --- |
| a commit | the message is another one, the branch or its last commit has changed, a file has changed since, or the review no longer says what the question said |
| a push | there is a new commit, or the push would go to another remote or branch, or do more than the question said, such as overwrite or delete |
| a pull request | there is a new commit, its title or description is another one, or it targets another branch than the one the question named |
| a comment, review, new issue or release, run or API request | one command has used it up. When a command that stood alone fails, and not because it ran out of time, the same yes can serve another try |

A yes to a push of a stack is always the question of the hook itself, because a dialog cannot be matched to all its
branches. The same holds for `glab stack reorder`, `gh stack alias` and a command of a stack that the hook does not
know. A dialog holds the yes to `gh stack merge`, `unstack` or `link` with numbers only when it says "stack" and what is
done, and names every number: "Merge pull request #42?" is no yes to `gh stack merge 42`, which also merges those below.
That yes no longer holds when there is a new commit.

Only the option that does the step counts: "change the message" or "leave it" is no yes. A typed answer counts only when
it holds nothing but words of agreement in English or Polish, such as `yes` or `go ahead`. Any other word can be a wish.

When a command is exactly what you approved and nothing else, the yes also answers the permission question of Claude
Code. [When it asks again](https://robertgontarski.github.io/toolkit/guides/submit/#when-it-asks-again) names every case
of a commit and a push.

## A dialog that closed by itself

That is not a yes. The skills for planning, developing and submitting ask once more and then stop. For the hook it is no
answer, and it also takes back an earlier yes to the same question.

## When nobody can answer

In `claude -p`, for example, there is no dialog.

- A skill ends its turn with the question in plain text.
- Where a hook would ask, Claude Code refuses the command.
- For a job that has to commit or push by itself, set `TOOLKIT_HOOKS_OFF=confirm`. `/toolkit:submit` then takes your
  request as the yes. A push of a stack is still refused here, because the hook [`git`](../hooks/git.md) asks before it.
- For a job that has to push images or deploy, set `TOOLKIT_HOOKS_OFF=commands`. That switches off the whole hook
  [`commands`](../hooks/commands.md), also what it refuses.
- `/toolkit:pr-review` reviews in the conversation unless a permission rule allows its workflow. See
  [Without the workflow](https://robertgontarski.github.io/toolkit/guides/pr-review/#without-the-workflow).

[Environment variables](https://robertgontarski.github.io/toolkit/reference/settings/#environment-variables) says where
to set these.
