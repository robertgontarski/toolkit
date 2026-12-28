/** One skill on the way from a task to a pull request. */
export interface Step {
  /** The name of the skill, and the anchor of its step. */
  id: string;
  /** What it leaves behind. Text in backticks is code. */
  get: string;
  /** Where it stops and asks. Each stop is one yellow bar on the path. */
  asks: string[];
}

export const steps: Step[] = [
  {
    id: 'plan',
    get: 'A plan in `docs/plans/` with steps and the command that proves each one. Two independent reviewers judge every version of it.',
    asks: ['open questions', 'the goal, before anything is planned', 'findings that are left', 'how to go on'],
  },
  {
    id: 'develop',
    get: 'The change with its tests, checked, judged by an independent reviewer and summarised. Never committed.',
    asks: [
      'before the first edit',
      'the way of working',
      'the branch',
      'every decision on the way',
      'a check that stays red',
      'findings that are left',
    ],
  },
  {
    id: 'pr-review',
    get: 'Numbered findings from four to six specialist reviewers about your local change, a branch or a pull request.',
    asks: [
      'what to review, when that is open',
      'running foreign code',
      'the way to go on when you refuse its workflow',
      'how to go on',
      'the text of a comment',
    ],
  },
  {
    id: 'submit',
    get: 'Commits, a pushed branch and a pull request.',
    asks: ['the commit with its message', 'the push', 'the pull request with its text'],
  },
];
