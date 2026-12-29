# toolkit:performance-reviewer

`toolkit:performance-reviewer` reviews whether a change stays fast and light with the data your project has.

| Fact | Value |
| --- | --- |
| Started by | [`/toolkit:pr-review`](../skills/pr-review.md) and its workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) |
| Tools | all except `Agent`, `Edit`, `Write`, `NotebookEdit` |
| Model | `opus` |
| Effort | `medium` |
| Source | [`performance-reviewer.md`](../../plugins/toolkit/agents/performance-reviewer.md) |

## When it runs

In every review of a change with [`/toolkit:pr-review`](../skills/pr-review.md). In the workflow a fresh agent of the same
kind checks its blockers and warnings.

It is no load test and no profiler: it reads the code. Correctness, security and the other subjects have reviewers of
their own.

## What it gets

The repository, the base and head, the commands that show the change, how to read the version under review and the project
instructions at the base, whether code may run, the purpose, and the results of the checks. In a second review it also
gets the earlier findings, and in a very large change it judges one group of files.

## What it does

It reads the decisions of the project about caching, paging, queues and load, loads the skills for the languages, and
[`/toolkit:migrations`](../skills/migrations.md) when the change touches the schema or adds a query. It looks for:

- a query or a relation loaded once per item of a loop, a new condition or join without an index, a list without a limit,
- everything read into memory, work repeated in every round,
- calls one after another that do not need each other, no timeout,
- caches that fail together or are never removed,
- heavy objects and larger bundles than the change needs,
- a new path under load without the measurement its neighbours have.

It reads the whole file and follows the callers first, because a loop that hurts in a public list does not in a weekly
command. A blocker means that a page, job or database stops working with the load of this project.

## What it asks

Nothing. An unknown amount, such as how many rows a table holds in production, becomes a question in the report.

## What it changes

Nothing. It has no tool that edits files, and it runs no code of your project unless the review says that code may run.

## Example

```text
/toolkit:pr-review feature/order-list
```

For a list that loads the customer of each order one by one, this agent reports one query per item instead of one for
all, and points at the way your project already loads such data in a batch.

## Limits

- It gives a number only when it read it in your configuration, schema or project instructions.
- Small problems in code that hardly runs are left out.

## Related

- [`/toolkit:pr-review`](../skills/pr-review.md) and [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) start it.
- [`/toolkit:migrations`](../skills/migrations.md) holds the rules for indexes and locks it loads.
- [`toolkit:code-reviewer`](code-reviewer.md) reviews correctness.
