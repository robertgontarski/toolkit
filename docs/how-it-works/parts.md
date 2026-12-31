# How the parts fit together

toolkit is made of skills, agents, workflows, hooks and MCP servers, and each kind has a job of its own.

There are four plugins. `toolkit` is the main one. `toolkit-jira`, `toolkit-confluence` and `toolkit-local-models` are
optional and are installed on their own. The skills of each have the prefix of their plugin, such as `/toolkit:` or
`/toolkit-jira:`.

## The five kinds

| Kind | What it is here | Who starts it |
| --- | --- | --- |
| Skill | Instructions that Claude follows in your conversation, such as how to plan or how to submit. | You, by its name, or Claude when the task matches. |
| Agent | A second Claude with its own instructions, tools and model. It sees only what it is given, not your conversation. | A skill or a workflow. You can also ask for one by name. |
| Workflow | A script that runs agents outside of your conversation and gives back the result. | A skill. Do not start one yourself. |
| Hook | A script that Claude Code runs at set moments, such as before a command or at the end of a turn. It can refuse, ask you or tell Claude something. | Claude Code, in every session. |
| MCP server | A program that gives Claude tools for another system: [`jira`](../servers/jira.md) for Jira, [`confluence`](../servers/confluence.md) for Confluence and [`models`](../servers/models.md) for a model of your own, each in its own plugin. | Claude Code, when the plugin is installed. |

Skills say how work is done. Agents give a part of the work, or its review, a fresh view. Hooks hold the rules that
must not depend on whether Claude remembers them.

## Who starts whom

| You call | What it starts |
| --- | --- |
| [`/toolkit:plan`](../skills/plan.md) | [`toolkit:plan-repo-reviewer`](../agents/plan-repo-reviewer.md) and [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md), together, for every version of the plan. |
| [`/toolkit:develop`](../skills/develop.md) | [`toolkit:reviewer`](../agents/reviewer.md) after every change. For a plan that lacks its review, the two plan reviewers first. [`toolkit:developer`](../agents/developer.md) when you choose an agent for each step or part, or a loop, or when the work does not fit in one conversation. In a loop [`toolkit:step-checker`](../agents/step-checker.md) checks each step. [`toolkit:mutation-tester`](../agents/mutation-tester.md) only when you ask for it. |
| `/toolkit:develop` with the workflow | [`toolkit:develop-flow`](../workflows/develop-flow.md), which runs `toolkit:developer`, [`toolkit:check-runner`](../agents/check-runner.md) and `toolkit:reviewer`. |
| [`/toolkit:write-tests`](../skills/write-tests.md) | `toolkit:reviewer`, when the tests are the whole task. `toolkit:mutation-tester` only when you ask for it. |
| [`/toolkit:pr-review`](../skills/pr-review.md) | [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md), which runs the reviewers and [`toolkit:report-writer`](../agents/report-writer.md). Without the workflow the skill starts the reviewers itself. |

Which reviewer looks at what stands in [Who reviews](reviews.md).

## From a task to a pull request

Four skills cover the way. Each also works alone.

1. **Plan.** `/toolkit:plan <task>` writes a plan to a file, after you approved its goal, and has it judged. It changes
   no code.
2. **Develop.** `/toolkit:develop <task or plan file>` carries out the change with its tests, checks it and has it
   judged. It never commits.
3. **Review.** `/toolkit:pr-review` has several specialists look at your local change, a branch or a pull request.
   Before you submit, [`/toolkit:tour`](../skills/tour.md) can take you through the riskiest places of your change and
   say why each was done so.
4. **Submit.** [`/toolkit:submit`](../skills/submit.md) commits, pushes and opens the pull request, and [asks before
   each of the three](questions.md).

When it is not yet clear what to build, [`/toolkit:discover`](../skills/discover.md) can come before the plan: it thinks
the problem through with you and ends with a summary.

A small change needs no plan, and a typo or an edit you dictate needs none of the four.
[From task to pull request](https://robertgontarski.github.io/toolkit/start/path/) shows the way with what you see.

With a plan file `/toolkit:develop` asks how to work: in the conversation, with an agent for each step, as a loop or in
a workflow. A mode that you name, such as `/toolkit:develop <plan> --flow`, comes first in that question as the
recommended one. [Loop and flow](https://robertgontarski.github.io/toolkit/guides/loop-and-flow/) explains the two that
go on by themselves.

## What happens by itself

- **Skills load on their own.** Claude loads one when your request matches its description, such as "commit this" for
  `/toolkit:submit`. You need not know the names.
- **Hooks run in every session**, also when no skill is loaded. At the start of one, a hook tells Claude
  [the rules that always hold](rules.md).
- **A plan does not start by itself.** Read it, then call `/toolkit:develop` with it.
