import { z } from 'astro/zod';
import recorded from '../data/hooks.json';

const groups = ['git', 'files', 'databases', 'infrastructure', 'publishing', 'edits', 'consent', 'gaps'] as const;

const schema = z.object({
  version: z.string().min(1),
  examples: z
    .array(
      z
        .object({
          id: z.string().min(1),
          group: z.enum(groups),
          kind: z.enum(['command', 'edit']),
          input: z.string().min(1),
          scene: z.string().min(1),
          outcome: z.enum(['refused', 'asks', 'silent']),
          hooks: z.array(z.string().min(1)),
          reason: z.string(),
          /** The reason ended with the sentence that Claude must not try another way. It is cut from `reason`. */
          final: z.boolean(),
        })
        .refine(({ outcome, reason, hooks }) => (outcome === 'silent') === (reason === '' && hooks.length === 0), {
          message: 'Only a silent example has neither a reason nor a hook',
        }),
    )
    .min(1),
});

export type Example = z.infer<typeof schema>['examples'][number];
export type Outcome = Example['outcome'];

/** What the hooks of `version` answered, recorded by scripts/hook_examples.py. A missing field fails the build. */
export const { version, examples } = schema.parse(recorded);

/** The words for the outcomes, the same in every list and filter. */
export const verdicts: Record<Outcome, string> = { refused: 'Refused', asks: 'Asks you', silent: 'No objection' };

export function inGroup(group: Example['group']): Example[] {
  const found = examples.filter((example) => example.group === group);
  if (found.length === 0) throw new Error(`hooks.json has no example in the group "${group}"`);
  return found;
}

export function exampleOf(id: string): Example {
  const found = examples.find((example) => example.id === id);
  if (!found) throw new Error(`hooks.json has no example "${id}"`);
  return found;
}
