# The summary

Print this block after the answer to `Next?`, before anything else happens, or as the last message when the user takes
over. Every line stays, and one that did not happen says so: a missing line looks as if all was well. The keys stay in
English, the text is in the language of this conversation.

```
Steps:    done, manual, left out with the reason, and whether the files of those were put back
Checks:   each command and its result, or not run because ..., and what has no test
Review:   approve or revise, round n
Findings: every warning, question and blocker that is still open, word for word
Seen:     how the behaviour was executed, or not executed because ...
Open:     assumptions, guessed interfaces, refused commands, bugs in other code
Ran via:  /toolkit:develop, skills, agents that really ran with their number
```

Under the block, when the change has tests and they are green, say in one sentence that `toolkit:mutation-tester`
can, on request, check whether the tests would notice a bug, and that this costs extra tokens and time. Start it only
when the user asks for it, and give it what its description names.

Under the block, name a decision that lasts and is costly to take back in one sentence, with `/toolkit:adr <decision>` to
record it. Never write the record unasked.

Under the block, also when the user takes over, say in one sentence, never as a question, that `/toolkit:tour` goes
through the riskiest places of the change before the pull request.

`bug.md`, `refactor.md` and `risky.md` name what else belongs into it for their kind of work.
