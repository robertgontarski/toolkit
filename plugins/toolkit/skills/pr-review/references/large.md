# A very large change

1. Look at `git diff --stat` for the commands of section 1. Leave out lock files and generated files, and name them in
   the report.
2. Split the rest into groups of files that belong together, each below about 3,000 changed lines. Every group gets the
   four agents, and the two for users only where users see something. The run cannot tell the groups apart in this: there
   every group gets these two as soon as users see any part of the change.
3. With more than two groups ask `Size`: all groups, with the number of agents (Recommended), only the riskiest groups,
   named, talk it through. Name the groups that were left out in the report, as not checked.
4. Hand the groups over:
   - **For the run** each one goes into `groups`, with a short name and the paths of its files. What an agent needs from
     another group comes back as a question that names both sides, such as a call and its endpoint. The run settles these
     questions itself, and the purpose is judged once for the whole change.
   - **Without the run** tell each agent which files are its own, and that such a question is no finding. You settle
     these questions yourself when you verify.
5. Without the run verify the blockers first. Mark a warning you did not get to with `[unverified]`, and say how many
   there are. The run checks every warning and marks one by itself when no agent could.
