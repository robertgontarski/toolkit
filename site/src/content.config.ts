import { docsLoader } from '@astrojs/starlight/loaders';
import { docsSchema } from '@astrojs/starlight/schema';
import type { Loader } from 'astro/loaders';
import { z } from 'astro/zod';
import { defineCollection } from 'astro:content';
import { readFile } from 'node:fs/promises';
import { bookItems, bookSections, chapterIntro, chapters, hubs, requireRows, siteLinks } from './lib/book';
import { withoutEmptyUnreleased, withVersionAnchors } from './lib/changelog';
import { unbroken } from './lib/unbroken';

/** The title and the description of a Markdown file that becomes a page, and what stands below its title. */
function asPage(markdown: string) {
  const [heading = '', ...rest] = markdown.split('\n');
  const body = rest.join('\n').trim();
  const description = /^.+?\.(?=\s)/s.exec(body)?.[0].replaceAll('\n', ' ');
  return { title: /^# (.+)$/.exec(heading)?.[1], description, body };
}

// Expressive Code keeps the indentation of a line that goes on below only in a block with this word.
const wrapped = (markdown: string) => markdown.replace(/^( *```\w+)$/gm, '$1 wrap');

/** As Code.astro does for a page, for HTML that a loader rendered: an option in backticks stays on one line. */
const withOptionsKept = (html: string) =>
  html.replaceAll(/(<code[^>]*>)([^<]*)/g, (_, tag: string, content: string) => tag + unbroken(content));

const withoutLinks = (markdown: string) => markdown.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1');

/** The READMEs that users get with these plugins. Each is a page of the site too, so that nothing is written twice. */
function readmes(...plugins: string[]): Loader {
  return {
    name: 'plugin-readmes',
    async load({ config, parseData, renderMarkdown, store }) {
      store.clear();
      for (const id of plugins) {
        const fileURL = new URL(`../plugins/${id}/README.md`, config.root);
        const { title, description, body } = asPage(await readFile(fileURL, 'utf8'));
        const data = await parseData({ id, data: { title, description } });
        const rendered = await renderMarkdown(wrapped(body), { fileURL });
        store.set({ id, data, rendered: { ...rendered, html: withOptionsKept(rendered.html) } });
      }
    },
  };
}

/** The pages of the book in docs/, which GitHub shows too. Each has the address of its file, without `docs/`. */
function book(): Loader {
  // The title and the description of a page are plain text.
  const plain = (markdown?: string) => markdown && withoutLinks(markdown).replaceAll('`', '');
  return {
    name: 'book',
    async load({ config, parseData, renderMarkdown, store }) {
      store.clear();
      const manifest = new URL('../plugins/toolkit/.claude-plugin/plugin.json', config.root);
      const { version } = z.object({ version: z.string() }).parse(JSON.parse(await readFile(manifest, 'utf8')));
      for (const { link } of chapters.flatMap((chapter) => bookItems(chapter))) {
        const id = link.slice(1, -1);
        const file = `docs/${id}.md`;
        const fileURL = new URL(`../${file}`, config.root);
        const { title, description, body } = asPage(await readFile(fileURL, 'utf8'));
        const data = await parseData({ id, data: { title: plain(title), description: plain(description) } });
        const rendered = await renderMarkdown(wrapped(siteLinks(body, file, version)), { fileURL });
        store.set({ id, data, rendered: { ...rendered, html: withOptionsKept(rendered.html) } });
      }
    },
  };
}

/**
 * The lists of the chapters with tiles. Only a loader reads docs/: lib/book.ts finds the repository from its own
 * address, which is another one once a page has been bundled, and it would find nothing without an error.
 */
function chapterLists(): Loader {
  return {
    name: 'chapter-lists',
    async load({ parseData, store }) {
      store.clear();
      for (const id of hubs) {
        const sections = requireRows(id, bookSections(id)).map(({ title, items }) => ({
          title,
          // The anchor that GitHub gives this heading of the list.
          anchor: title?.toLowerCase().replace(/[^\p{L}\p{N}_ -]/gu, '').replaceAll(' ', '-'),
          // A tile is one link already, so its sentence holds no other one.
          items: items.map((item) => ({ ...item, text: withoutLinks(item.text) })),
        }));
        store.set({ id, data: await parseData({ id, data: { intro: withoutLinks(chapterIntro(id)), sections } }) });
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
      store.set({ id: 'changelog', data: {}, rendered: { ...rendered, html: withOptionsKept(rendered.html) } });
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
    loader: readmes('jira', 'confluence', 'local-models'),
    schema: z.object({ title: z.string(), description: z.string() }),
  }),
  book: defineCollection({
    loader: book(),
    schema: z.object({ title: z.string(), description: z.string() }),
  }),
  chapters: defineCollection({
    loader: chapterLists(),
    schema: z.object({
      intro: z.string(),
      sections: z.array(
        z.object({
          title: z.string().optional(),
          anchor: z.string().optional(),
          items: z.array(z.object({ label: z.string(), link: z.string(), text: z.string() })),
        }),
      ),
    }),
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
