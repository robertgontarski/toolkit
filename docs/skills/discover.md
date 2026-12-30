# /toolkit:discover

`/toolkit:discover` helps you think an unclear problem or business need through before anybody decides what to build. It
ends with a short summary that you approve.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:discover <the problem or need>` |
| Loads by itself | Yes, when you want to think something over, such as "let's think this through" |
| Agents | None |
| Needs | Nothing besides Claude Code. To create an issue or a page, the plugin `toolkit-jira` or `toolkit-confluence` |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/discover/SKILL.md) |

## When to use it

Use it when you have a problem or a business need and it is not yet clear what should be built, or whether anything
should.

It is not for choosing between options that you already know, which is [`/toolkit:decide`](decide.md), for a plan, which
is [`/toolkit:plan`](plan.md), or for a bug or a clear order, which is [`/toolkit:develop`](develop.md).

## How it works

`<the problem or need>` says what to think through. A call without it takes it from the conversation, or asks.

1. **Start.** Claude reads the materials first: the repository, and the documents and tickets you name. It says in a few
   lines what it knows of the situation, who is affected, the materials, the limits and what success is, and asks its
   first question.
2. **Talk.** Each turn ends with one open question on one topic. After your answer it says in one sentence what it
   understood, adds its own hints on the topic, marked as its own, and asks the next question. It adds nothing on a topic
   before you have answered, because that would bend your answer. A solution posing as a need, a gap or a contradiction
   it names at once. It proposes no solution before the need is clear.
3. **Stop.** It stops when no answer that is left would change the conclusion, or when you say it is enough.
4. **Summary.** The problem, who is affected, limits and success, facts with their source, assumptions, open questions
   with who can answer them, and a conclusion: to build, not to build, or to find out one named thing first.
5. **End.** It names the next step in one sentence, such as [`/toolkit:decide`](decide.md) or
   [`/toolkit:plan`](plan.md), and starts none.

## What it asks

Its open questions are plain text, one at a time, because ready options would put answers into your mouth. Every choice
and approval is a dialog, see [When it asks](../how-it-works/questions.md):

- `Summary OK?`, with the whole summary: approve it, change it, or talk it through.
- `Next?`: save it as a file, create it in Jira or Confluence, finish, or talk it through. Without those two plugins that
  option is left out.
- `Where?`, when both Jira and Confluence are there.
- `Branch`, for a file on a protected branch: a new branch, only show the text, or talk it through.

## What it changes

Nothing before you choose it at `Next?`. Then, as you chose:

- **A file** `docs/discovery/<slug>.md` with exactly the text you approved. When your project keeps such notes in another
  folder, the file goes there, and outside a repository below the current directory. An existing file is never
  overwritten.
- **An issue or a page**, with [`/toolkit-jira:issues`](issues.md) or [`/toolkit-confluence:pages`](pages.md): you see the
  preview, and Claude Code asks you before it is created.
- **Nothing**, when you finish.

It changes no code and commits nothing. Secrets and personal data stay out of the summary.

## Example

```text
/toolkit:discover Our support team copies order data by hand
```

Claude says what it already knows and asks one question, such as how often that happens. After a few turns it shows the
summary in `Summary OK?`, asks `Next?` and names the next step.

## Limits

- It chooses between no options and writes no plan.
- While a change of [`/toolkit:develop`](develop.md) is unfinished or unreviewed, or right after
  [`/toolkit:plan`](plan.md) or [`/toolkit:submit`](submit.md) was loaded, the hook [`review`](../hooks/review.md) still
  tells Claude to ask with a dialog when a turn ends with a question.
- Without the dialog tool, as in `claude -p`, it ends its turn with the question, and with the whole summary above it
  when that is what it asks about.

## Related

- [`/toolkit:decide`](decide.md) weighs options that are open.
- [`/toolkit:plan`](plan.md) plans what is clear to build.
- [`/toolkit:adr`](adr.md) records a decision that is made.
