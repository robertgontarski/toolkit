import { docsLoader } from '@astrojs/starlight/loaders';
import { docsSchema } from '@astrojs/starlight/schema';
import type { Loader } from 'astro/loaders';
import { z } from 'astro/zod';
import { defineCollection } from 'astro:content';
import { readFile } from 'node:fs/promises';
import { withoutEmptyUnreleased, withVersionAnchors } from './lib/changelog';
import { unbroken } from './lib/unbroken';

/** The READMEs that users get with these plugins. Each is a page of the site too, so that nothing is written twice. */
function readmes(...plugins: string[]): Loader {
  return {
    name: 'plugin-readmes',
    async load({ config, parseData, renderMarkdown, store }) {
      store.clear();
      for (const id of plugins) {
        const fileURL = new URL(`../plugins/${id}/README.md`, config.root);
        const [heading = '', ...rest] = (await readFile(fileURL, 'utf8')).split('\n');
        const body = rest.join('\n').trim();
        const data = await parseData({
          id,
          data: {
            title: /^# (.+)$/.exec(heading)?.[1],
            description: /^.+?\.(?=\s)/s.exec(body)?.[0].replaceAll('\n', ' '),
          },
        });
        // Expressive Code keeps the indentation of a line that goes on below only in a block with this word.
        const rendered = await renderMarkdown(body.replace(/^( *```\w+)$/gm, '$1 wrap'), { fileURL });
        store.set({ id, data, rendered });
      }
    },
  };
}

/** The changelog of the repository, which pages/changelog.astro shows with an address for each version. */
function changelog(): Loader {
  return {
    name: 'changelog',
    async load({ config, renderMarkdown, store }) {
      store.clear();
      const fileURL = new URL('../CHANGELOG.md', config.root);
      const text = withoutEmptyUnreleased(await readFile(fileURL, 'utf8'));
      const rendered = withVersionAnchors(await renderMarkdown(text, { fileURL }));
      // As Code.astro does for a page: an option in backticks stays on one line.
      const html = rendered.html.replaceAll(/(<code[^>]*>)([^<]*)/g, (_, tag: string, content: string) => tag + unbroken(content));
      store.set({ id: 'changelog', data: {}, rendered: { ...rendered, html } });
    },
  };
}

/** What scripts/timeline.py read from GitHub for this build, or else the sample, so that no other build asks GitHub. */
function timelineData(sample: string): Loader {
  return {
    name: 'timeline-data',
    async load({ config, parseData, store }) {
      store.clear();
      const file = process.env.TIMELINE_DATA ?? new URL(sample, config.root);
      const data = await parseData({ id: 'versions', data: JSON.parse(await readFile(file, 'utf8')) });
      store.set({ id: 'versions', data });
    },
  };
}

// It becomes an href, where any other kind of address, such as javascript:, could run a script.
const onGitHub = z.string().startsWith('https://github.com/');
const version = z.strictObject({
  version: z.string().regex(/^\d+\.\d+\.\d+$/),
  description: z.string().nullable(),
  due: z.iso.date().nullable(),
  released: z.iso.date().nullable(),
  url: onGitHub,
  changelog: onGitHub.nullable(),
  progress: z.strictObject({ closed: z.int().nonnegative(), total: z.int().positive() }).nullable(),
  issues: z.array(
    z.strictObject({
      number: z.int().positive(),
      title: z.string(),
      type: z.string().nullable(),
      state: z.enum(['open', 'closed', 'not planned']),
      url: onGitHub,
    }),
  ),
});

export const collections = {
  docs: defineCollection({ loader: docsLoader(), schema: docsSchema() }),
  plugins: defineCollection({
    loader: readmes('jira', 'confluence'),
    schema: z.object({ title: z.string(), description: z.string() }),
  }),
  changelog: defineCollection({ loader: changelog() }),
  timeline: defineCollection({
    loader: timelineData('src/data/timeline.sample.json'),
    schema: z.strictObject({
      sample: z.boolean(),
      inWork: version.nullable(),
      planned: z.array(version),
      released: z.array(version),
    }),
  }),
};
