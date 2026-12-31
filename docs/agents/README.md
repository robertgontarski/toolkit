# Agents

A second Claude with instructions, tools and a model of its own. It sees only what it is given, not your conversation.
Skills and workflows start the agents, and you can also ask for one by name. [Contents of the book](../README.md)

## Writing code and running checks

| Agent | What it does |
| --- | --- |
| [`toolkit:developer`](developer.md) | Implements one part of a change, or one step of a plan, and reports what it checked. |
| [`toolkit:check-runner`](check-runner.md) | Runs the check commands of a step and reports their exit codes, and repairs nothing. |
| [`toolkit:step-checker`](step-checker.md) | Reads what another agent changed for a step of a loop, and runs its checks. |
| [`toolkit:mutation-tester`](mutation-tester.md) | Puts small faults into a copy of your changed code and reports those that no test noticed. |

## Judging a plan or finished work

| Agent | What it does |
| --- | --- |
| [`toolkit:plan-repo-reviewer`](plan-repo-reviewer.md) | Judges a plan against the repository before the work starts. |
| [`toolkit:plan-request-reviewer`](plan-request-reviewer.md) | Judges a plan against your request and the goal you approved. |
| [`toolkit:reviewer`](reviewer.md) | Compares finished work with the plan or request behind it. |

## Reviewing a change

| Agent | What it does |
| --- | --- |
| [`toolkit:purpose-reviewer`](purpose-reviewer.md) | Says whether a change does what it was meant to do, and nothing else. |
| [`toolkit:code-reviewer`](code-reviewer.md) | Reviews correctness, architecture, errors, tests, conventions, scripts and CI. |
| [`toolkit:security-reviewer`](security-reviewer.md) | Reviews injection, access, untrusted input, secrets, personal data and packages. |
| [`toolkit:performance-reviewer`](performance-reviewer.md) | Reviews queries, memory, calls to other services and caches. |
| [`toolkit:docs-reviewer`](docs-reviewer.md) | Finds what is written about the code and is no longer true. |
| [`toolkit:accessibility-reviewer`](accessibility-reviewer.md) | Reviews a change of a user interface against WCAG 2.2 AA. |
| [`toolkit:i18n-reviewer`](i18n-reviewer.md) | Reviews texts, plurals, dates, numbers and money for every language of the project. |
| [`toolkit:report-writer`](report-writer.md) | Merges duplicate findings, writes the summary of a review and saves the report. |
