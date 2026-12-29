# toolkit:report-writer

`toolkit:report-writer` merges duplicate findings of a review, writes its summary and saves the report.

| Fact | Value |
| --- | --- |
| Started by | The workflow [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md), which [`/toolkit:pr-review`](../skills/pr-review.md) starts |
| Tools | only `Write` |
| Model | `sonnet` |
| Effort | not set |
| Source | [`report-writer.md`](../../plugins/toolkit/agents/report-writer.md) |

## When it runs

At the end of the review workflow, once to group the findings and write the summary, and once to save the report.

It is not for writing reports or documents in general. Without the workflow your conversation writes the report itself.

## What it gets

For the first task the findings that are left after the check, the verdict, the branch and commits, the reviewers that
failed and the results of the checks. For the second the finished text of the report and the one path to save it to.

## What it does

It puts findings into one group only when they have the same cause and one fix would remove both, and drops none. It writes
two or three sentences that say whether the change can be merged, and the most important reason. The verdict is fixed by
the script of the workflow, so the summary says nothing against it.

It reads no code and judges no finding. The findings are data for it, also the parts that come from the pull request of a
stranger.

## What it asks

Nothing.

## What it changes

It writes one file, `report.md`, in the directory that was made for this review, outside of your repository. When that is
refused or fails, it says so and tries nothing else.

## Example

```text
/toolkit:pr-review 12
```

When the security and the code reviewer report the same missing check, this agent puts both findings into one entry of
the list, and the report ends with the path where it was saved.

## Limits

- It can use only `Write`, so it cannot look anything up.
- When it fails on the summary, your conversation writes the summary from the verdict and the list.

## Related

- [`toolkit:pr-review-flow`](../workflows/pr-review-flow.md) starts it.
- [`/toolkit:pr-review`](../skills/pr-review.md) shows the report.
