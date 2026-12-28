/** A dialog with the answer that was chosen. */
export interface Asked {
  head: string;
  questions: {
    question?: string;
    options: string[];
    /** The index of the answer. */
    chosen: number;
  }[];
  /** The exact text that goes out. */
  message?: string;
  /** What else the first question says, line by line. */
  facts?: string[];
  /** The goal to approve, as pairs of a label and its text. */
  brief?: [label: string, text: string][];
}

/** One step of the example. Text in backticks is code. Its anchor is `step-` and its number, counted from 1. */
export type SessionStep = {
  /** The skill whose stop on the path this step belongs to. */
  skill: 'plan' | 'develop' | 'submit';
} & (
  | { kind: 'typed'; /** What follows the command. */ rest?: string }
  | { kind: 'asks'; asked: Asked; /** What comes after the answer. */ result?: Result[] }
  | { kind: 'result'; result: Result[] }
);

export interface Result {
  label?: string;
  text: string;
}

/** Written by hand after the skills plan, develop and submit: their questions, options and order. */
export const session: SessionStep[] = [
  {
    skill: 'plan',
    kind: 'typed',
    rest: 'One client can slow the API down for everyone. Limit requests per IP.',
  },
  {
    skill: 'plan',
    kind: 'asks',
    asked: {
      head: 'Questions',
      questions: [
        {
          question: 'How many requests per minute may one IP send?',
          options: ['100 (Recommended)', '300', 'Talk it through'],
          chosen: 0,
        },
        {
          question: 'Where does the counter live?',
          options: ['In process memory (Recommended)', 'In Redis, a new dependency', 'Talk it through'],
          chosen: 0,
        },
      ],
    },
  },
  {
    skill: 'plan',
    kind: 'asks',
    asked: {
      head: 'Brief OK?',
      questions: [
        { options: ['Approve and plan it (Recommended)', 'Change it', 'Talk it through'], chosen: 0 },
      ],
      brief: [
        ['Goal', 'One client can no longer slow the API down for the others.'],
        ['For whom', 'Everyone who uses the public API.'],
        ['In scope', 'All routes of the public API.'],
        ['Out of scope', 'A limit shared by several instances.'],
        ['Criteria', 'A1: When one IP sends its 101st request within a minute, it gets 429 with a `Retry-After` header.'],
        ['Assumptions', '`/health` is not limited.'],
      ],
    },
  },
  {
    skill: 'plan',
    kind: 'result',
    result: [
      { text: 'Two independent reviewers read the plan.' },
      { label: 'Request', text: 'approve.' },
      {
        label: 'Repository',
        text: 'revise. The check of step 2 already passes before the step. Claude corrects it.',
      },
      { label: 'Second round', text: 'both approve.' },
      { text: 'Claude shows you the steps and asks `Next?`. You leave the plan saved. It never starts by itself.' },
    ],
  },
  { skill: 'develop', kind: 'typed', rest: 'docs/plans/rate-limit.md' },
  {
    skill: 'develop',
    kind: 'asks',
    asked: {
      head: 'Questions',
      questions: [
        {
          question: 'Start?',
          options: ['Yes, with step 1 (Recommended)', 'Change or leave out a step', 'Stop here', 'Talk it through'],
          chosen: 0,
        },
        {
          question: 'How to work through docs/plans/rate-limit.md?',
          options: [
            'In this conversation, step by step (Recommended)',
            'An agent for each step',
            'The loop, --loop',
            'The workflow, --flow',
          ],
          chosen: 0,
        },
        {
          question: 'You are on main, which is protected. Which branch?',
          options: ['feature/rate-limit (Recommended)', 'Talk it through'],
          chosen: 0,
        },
      ],
      facts: ['1. Count requests per IP in a sliding window', '2. Answer 429 before routing'],
    },
  },
  {
    skill: 'develop',
    kind: 'result',
    result: [
      { label: 'Step 1 of 2', text: 'done, checks green' },
      { label: 'Step 2 of 2', text: 'done, answers 429, checks green' },
      { text: '101 real requests sent: the last one gets 429.' },
    ],
  },
  {
    skill: 'develop',
    kind: 'result',
    result: [
      { text: 'An independent reviewer judges the work: approve.' },
      { label: 'One warning', text: 'the README does not mention the limit. You decide about it, and leave it for now.' },
      {
        text: 'Nothing is committed. Claude asks `Next?` and offers `/toolkit:submit`, or first `/toolkit:pr-review`. You submit.',
      },
    ],
  },
  { skill: 'submit', kind: 'typed' },
  {
    skill: 'submit',
    kind: 'asks',
    // Word for word the question of the start page, which stands in Hero.astro. A test compares the two.
    asked: {
      head: 'Commit',
      questions: [
        {
          question: 'Commit these 3 files on feature/rate-limit?',
          options: [
            'Commit it (Recommended)',
            'Change the message or the files',
            'Leave it uncommitted',
            'Talk it through',
          ],
          chosen: 0,
        },
      ],
      message: 'feat(api): limit requests per IP',
      facts: [
        '`src/limit.js` (new), `src/server.js`, `test/limit.test.js` (new)',
        'Stays out: `docs/plans/rate-limit.md`, only the plan',
        'Checks: npm test, passed',
        'Secrets: none found',
        'Independent review: approved for this state',
      ],
    },
  },
  {
    skill: 'submit',
    kind: 'asks',
    asked: {
      head: 'Push',
      questions: [
        {
          question: 'Push 1 commit to origin/feature/rate-limit?',
          options: ['Push it (Recommended)', 'Keep it local', 'Talk it through'],
          chosen: 0,
        },
      ],
      facts: ['`1a2b3c4` feat(api): limit requests per IP'],
    },
  },
  {
    skill: 'submit',
    kind: 'asks',
    asked: {
      head: 'Pull request',
      questions: [
        {
          question: 'Create this pull request into main?',
          options: ['Create it (Recommended)', 'Change the title or the text', 'Leave it', 'Talk it through'],
          chosen: 0,
        },
      ],
      message: `feat(api): limit requests per IP

One client could slow the API down for everyone. Now each IP may send 100 requests per minute. After that it gets 429 with a Retry-After header.

The counter lives in process memory, so every instance counts for itself.`,
      facts: [
        'New, from `feature/rate-limit`',
        'Conflicts: none expected',
        'Open finding: the README does not mention the limit',
      ],
    },
    result: [
      { label: 'Commit', text: '`1a2b3c4`' },
      { label: 'Push', text: 'done' },
      { label: 'Pull request', text: 'open' },
    ],
  },
];
