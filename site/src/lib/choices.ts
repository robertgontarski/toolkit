/** Something a reader wants to do, and the skill for it. Text in backticks is code. */
export interface Choice {
  /** The anchor of the choice: `start/choose/#review` opens it. */
  id: string;
  /** What the reader wants to do. */
  want: string;
  /** The name of the skill, left out when the work needs none. */
  skill?: string;
  /** What may follow the command: the `argument-hint` of the skill, word for word, because Claude Code shows it too. */
  hint?: string;
  /** What the skill does. */
  does: string;
  /** When something else fits better. */
  not?: string;
}

export const choices: Choice[] = [
  {
    id: 'build',
    want: 'Build, fix or change something',
    skill: 'develop',
    hint: '<what to build, change or fix, or a plan file> [--loop or --flow]',
    does: 'Shows what it will change, asks before the first edit, tests the result and has it reviewed. It never commits.',
    not: 'To agree on the goal and the steps first, start with `/toolkit:plan`.',
  },
  {
    id: 'plan',
    want: 'Agree on the goal and the steps first',
    skill: 'plan',
    hint: '<what to build, change or fix>',
    does: 'Writes a plan that a later session can carry out. Two independent reviewers judge it. It changes no code.',
    not: 'For a quick outline without reviewers use the built-in `/plan`.',
  },
  {
    id: 'discover',
    want: 'Think through an unclear need',
    skill: 'discover',
    hint: '<the problem or need>',
    does: 'Asks one open question at a time and proposes no solution before the need is clear. It ends with a summary that you approve.',
    not: 'To choose between options you already know, use `/toolkit:decide`.',
  },
  {
    id: 'decide',
    want: 'Choose between options',
    skill: 'decide',
    hint: '<the decision and its options>',
    does: 'Collects your goals and arguments, then compares all options against the same criteria.',
    not: 'To write down a decision you have made, use `/toolkit:adr`.',
  },
  {
    id: 'explain',
    want: 'Understand a part of the code',
    skill: 'explain',
    hint: '<path, module or flow>',
    does: 'Explains a module or a flow with the file and line behind each statement.',
    not: 'For one function or one error, just ask.',
  },
  {
    id: 'tests',
    want: 'Add tests',
    skill: 'write-tests',
    hint: '[path, behaviour or bug]',
    does: 'Writes tests in the style of your project and reports the bugs they find. It changes no production code.',
  },
  {
    id: 'review',
    want: 'Know whether it can be merged',
    skill: 'pr-review',
    hint: '[PR or MR number, URL or branch; empty for the local change]',
    does: 'Four to six specialist reviewers look at the change at the same time. Every blocker and warning is verified.',
    not: 'For only a bug hunt use the built-in `/code-review`.',
  },
  {
    id: 'tour',
    want: 'Understand my change before the pull request',
    skill: 'tour',
    hint: '[path; empty for the whole change]',
    does: 'Takes you through at most five risky places, one at a time, with why each was done so. It changes nothing.',
    not: 'For a verdict on whether it can be merged, use `/toolkit:pr-review`.',
  },
  {
    id: 'submit',
    want: 'Commit, push or open a pull request',
    skill: 'submit',
    hint: '[what to submit, or only the commit]',
    does: 'Asks before each of the three, with the exact text.',
  },
  {
    id: 'recap',
    want: 'Leave a long conversation',
    skill: 'recap',
    hint: '[what matters most]',
    does: 'Writes down goal, decisions and the next step, so that a new session can go on.',
  },
  {
    id: 'agents',
    want: 'Set up AGENTS.md or CLAUDE.md',
    skill: 'agents-md',
    hint: '[what to add or correct]',
    does: 'Writes one short `AGENTS.md` for all coding agents, and a `CLAUDE.md` that imports it.',
  },
  {
    id: 'doctor',
    want: 'Find out why something does not work',
    skill: 'doctor',
    does: 'Checks the setup of toolkit and gives the exact fix for each gap.',
    not: 'For Claude Code itself use the built-in `/doctor`.',
  },
  {
    id: 'typo',
    want: 'Fix a typo',
    does: 'Just ask. A typo or an edit you dictate needs no skill.',
  },
];
