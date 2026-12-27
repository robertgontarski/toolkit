---
name: recap
description: Write down what this session was about, so that a fresh one can go on - goal, decisions with their reasons, what is done, what is open, the next step. Use when the user calls it, before /clear, or when they ask to summarise or save the session ("podsumuj sesję", "zapisz podsumowanie", "summarize this session"), in any language. After /clear the plugin points the new session to it. It changes nothing in the repository. Not for a summary of code, a pull request or a document.
argument-hint: "[what matters most]"
---

# Recap

What matters most to the user: $ARGUMENTS

Write for a reader who knows nothing of this conversation: Claude after `/clear`, or the user next week. Take it from
the conversation, not from memory of how such work usually goes. What you are not sure of, mark as unsure.

1. **Ask first** with AskUserQuestion, header `Recap`, all in the language of the conversation: save it for the next
   session (Recommended), only show it here, talk it through. If a recap of this session exists already, the first
   option says that it gets replaced. Where the tool does not exist, only show it.
2. **Look at the facts**: `git status --short`, the branch, and the commits of this session. If a plan file is being
   worked on, read which steps are open.
3. **Write it**, at most about 60 lines, in the language of the conversation:

   ```markdown
   # <the goal in a few words>

   Repository: <absolute path>   Branch: <branch>   Date: <date>

   ## Goal
   What the user wants, in their terms, and what they said about how it should be done.

   ## Decisions
   - What was decided, by whom, and why. Also what was tried and rejected.

   ## Done
   - With the files, and how it was checked.

   ## Open
   - What is not finished, not checked or waits for an answer.

   ## Next step
   The one thing to do first, with the command or the file.
   ```

   Leave out secrets, tokens and personal data, and name where they are kept instead. Do not call something done that
   was not checked.
4. **Save it** with the Write tool as `${CLAUDE_PLUGIN_DATA}/history/${CLAUDE_SESSION_ID}.recap.md`, and nowhere else.
   Change nothing in the repository and commit nothing.
5. **Tell the user** the path and the next step in two or three lines, and that they can now use `/clear`: the new
   session in this repository is pointed to the recap. `claude --resume ${CLAUDE_SESSION_ID}` brings the whole
   conversation back.
