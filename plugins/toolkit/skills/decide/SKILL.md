---
name: decide
description: Help the user choose between two or more real options - a library, a boundary between modules, a data model, sync or async, build or buy. Use when the user calls it or cannot decide and wants to weigh options ("help me decide", "A or B?", "weigh the pros and cons", "pomóż mi wybrać", "co lepsze, X czy Y"), in any language. It collects their goals and arguments before it gives its own view, or compares at once if they prefer. It changes nothing. Not for a decision that is already made (/toolkit:adr), a plan of the work (/toolkit:plan), a question of fact, or a detail that the project's conventions settle.
argument-hint: <the decision and its options>
---

# Decide

The decision: $ARGUMENTS

If that is empty, take it from the conversation, or ask what is to be decided.

**Change nothing**: no file, branch, package or ticket. You may read the repository and documentation. The choice stays
the user's, and the result is a comparison they can check.

**Every question is an AskUserQuestion call**, never plain text at the end of a message, and all of it is in the
language of the conversation, header and "(Recommended)" too. Two to four options each, and the last one is to talk it
through, after which nothing goes on until you two agree. The dialog can hide what you printed before, so the question
holds everything needed to answer it. A dialog that closed by itself is not a yes and not an empty answer: ask once
more, then stop. **Several parts in a question:** each under `── Label ──`, filled with `─` to 26 characters, after an
empty line, items with `•`, no Markdown outside exact texts. One or two sentences stay plain. Where the tool does not
exist, as in `claude -p`, end your turn with the question, and with nothing that belongs to a later section. There only
the last message is printed, so at `Next?` the whole comparison stands above the question.

## 1. Is there something to weigh?

1. Name the decision in one sentence and list its options in the user's order and words. Ask if either is unclear.
2. **One option is nothing to weigh.** Say so, and ask whether there is another one they could really take, such as
   leaving things as they are. If not, stop. Do not invent a rival that is only there to lose.
3. If the project instructions, a decision record or the code next to it settle the matter already, show where, and stop
   unless the user wants to reopen it.
4. If the decision is already made, `/toolkit:adr` records it.

Then ask `How?`: option by option, where they say first what they see and you answer afterwards (Recommended, because
an opinion heard first colours their own), a finished comparison at once, talk it through. Skip the question when the
request already says which one.

## 2. Listen

**Goals first, in both ways of working.** Ask `Goals` for what is still open and could change the result: what a good
outcome is, what must not be given up, and what matters most when not everything is possible, such as cost, time, risk,
or how easily it can be taken back. Do not ask what the request already says. The choices may be such general
criteria, never one that points to an option. For a finished comparison go on to section 3.

**Then each option on its own**, in the user's order:

1. Ask `Upsides`: what speaks for this option? The choices are to write them in the next message, none that I see, and
   talk it through. Say in the question that they can also type them right into the dialog. When
   they choose to write them, end the turn and wait for that message.
2. In the next turn, after the answer, ask `Downsides` with the same choices: what speaks against it, what worries them?
3. Then the next option.

Upsides and downsides never share a call, because the one asked for second gets a shorter answer.

Until the last answer is in, **give no judgement, hint, example, argument or favourite**, also not in the options of a
dialog, by praise, or by what you found in the code: it bends every answer that follows. Say only that you noted it.
"None" is a complete answer, so do not press for more. If they ask what you would take, say that it comes after their
points, and offer to switch to the finished comparison now.

## 3. Answer

Look up what the comparison rests on: the code that would change, the version in use, the documentation of a library,
its price or licence. Give the source of each such fact, as `path:line` or a link, and mark what you only assume.
Then write, in the language of the conversation:

1. **Goals and limits** in the user's words, with what you inferred marked as inferred.
2. **Your points, answered.** Every argument of the user, one by one, under its option: it holds, it holds only when
   ..., or it does not, and why. Drop none silently, they would not notice. After a finished comparison this part is
   only there for arguments the request held.
3. **What you did not mention**, kept apart so that they see which points are yours. Only what could change the choice.
4. **The comparison**: every option against the same criteria, which come from the goals and limits. No points, totals
   or invented weights, because they look exact and are not, and a longer list is not a better option. An option that
   breaks a hard limit is out, say so plainly. **Every option has a cost.** Name it also for the
   one you recommend, so that the user knows what they agree to.
5. **The conclusion.** Recommend one option only when it follows from what they said matters most. Name that link, and
   the condition under which another one would win. Otherwise recommend none, and name the one fact, measurement or
   preference that would settle it, and how to get it.

Keep it to about one screen. For three or more options with the same criteria a table is easier to read.

## 4. Ask how to go on

Ask `Next?` with the conclusion in the question, and with the main gain and cost of each option, because the dialog can
hide the comparison. The options:

- record the decision, for which you load `toolkit:adr`,
- plan the work, for which you load `toolkit:plan`,
- leave it at that,
- talk it through.

Recommend one only if the decision is settled. A recommendation of yours is not a decision of theirs: if they want a
record or a plan and have not said which option they take, ask that first. Then hand over the decision, the options that
lost with their reasons, and the costs, all as they stand above.
