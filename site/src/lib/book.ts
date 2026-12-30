/**
 * The book in docs/, which is read on GitHub and on the site. A chapter is a folder there, and the README.md in it
 * lists its pages in the order of the menu.
 *
 * astro.config.mjs imports this file and Node only strips its types: no `import.meta.env`, enum or namespace.
 */
import { existsSync, readFileSync } from 'node:fs';
import { join, posix } from 'node:path';
import { fileURLToPath } from 'node:url';

export const chapters = ['how-it-works', 'skills', 'agents', 'workflows', 'hooks', 'servers'] as const;
export type Chapter = (typeof chapters)[number];
/** The chapters whose list also makes a page of tiles on the site. */
export const hubs = ['skills', 'agents', 'hooks'] as const;

type Item = { label: string; link: string; text: string };
export type Section = { title?: string; items: Item[] };

const root = fileURLToPath(new URL('../../../', import.meta.url));
const isChapter = (name = ''): name is Chapter => (chapters as readonly string[]).includes(name);

function listOf(chapter: Chapter): string {
  const list = join(root, 'docs', chapter, 'README.md');
  return existsSync(list) ? readFileSync(list, 'utf8') : '';
}

/** The rows of the list of a chapter, under its `##` headings. A list without them is one section without a title. */
export function bookSections(chapter: Chapter): Section[] {
  // With the split at a heading, the titles stand at the odd places.
  const [head = '', ...parts] = listOf(chapter).split(/^## (.+)$/m);
  const items = (part: string) =>
    Array.from(
      part.matchAll(/^\| \[(.+?)\]\(([\w-]+)\.md\) \|(?: (.*?) \|)?/gm),
      ([, label = '', name = '', text = '']) => ({
        label: label.replaceAll('`', '').replace(/^\/?toolkit(-[a-z-]+)?:/, ''),
        link: `/${chapter}/${name}/`,
        text,
      }),
    );
  const titled = parts.flatMap((part, i) => (i % 2 ? [] : [{ title: part, items: items(parts[i + 1] ?? '') }]));
  const first = items(head);
  return first.length ? [{ items: first }, ...titled] : titled;
}

/** The pages of a chapter as entries of the sidebar. A chapter that has no list yet has none. */
export function bookItems(chapter: Chapter): { label: string; link: string }[] {
  return bookSections(chapter).flatMap(({ items }) => items.map(({ label, link }) => ({ label, link })));
}

/** What the list of a chapter says about it: its first paragraph, without the way back to the contents. */
export function chapterIntro(chapter: Chapter): string {
  const [, paragraph = ''] = listOf(chapter).split(/\n\s*\n/);
  return paragraph.replace(/\s*\[Contents of the book\]\([^)]*\)/, '').replaceAll('\n', ' ').trim();
}

/** The sections of a hub, whose tiles come from these rows: the build stops rather than publish an empty page. */
export function requireRows(chapter: string, sections: Section[]): Section[] {
  if (!sections.length || sections.some(({ items }) => !items.length))
    throw new Error(`docs/${chapter}/README.md: the chapter ${chapter} needs a section, and a row in each one`);
  return sections;
}

/** What the site has in place of the list of a chapter, which is for GitHub only. */
const lists: Record<Chapter, string> = {
  'how-it-works': '/toolkit/how-it-works/parts/',
  skills: '/toolkit/skills/',
  agents: '/toolkit/agents/',
  workflows: '/toolkit/reference/components/#workflows',
  hooks: '/toolkit/hooks/#all-hooks',
  servers: '/toolkit/reference/components/#the-jira-plugin',
};

function address(target: string, file: string, version: string): string {
  // Without the host, so that scripts/check_site.py sees a dead one.
  const onSite = target.replace(/^https:\/\/robertgontarski\.github\.io\/toolkit(?=$|[/#?])/, '/toolkit');
  if (onSite !== target) return onSite === '/toolkit' ? '/toolkit/' : onSite;
  if (/^[a-z][a-z0-9+.-]*:/i.test(target) || target.startsWith('#')) return target;

  const at = target.indexOf('#');
  const anchor = at < 0 ? '' : target.slice(at);
  const path = posix.join(posix.dirname(file), at < 0 ? target : target.slice(0, at));
  if (path === '..' || path.startsWith('../') || !existsSync(join(root, path)))
    throw new Error(`${file}: the link to ${target} leads nowhere`);

  if (path === 'docs/README.md') return lists['how-it-works'];
  const [, chapter, name] = /^docs\/([\w-]+)\/([\w-]+)\.md$/.exec(path) ?? [];
  if (isChapter(chapter)) return name === 'README' ? lists[chapter] : `/toolkit/${chapter}/${name}/${anchor}`;
  // The tag of the release, so that the link does not follow main.
  return `https://github.com/robertgontarski/toolkit/blob/v${version}/${path}${anchor}`;
}

// Code is matched first, so that a link in it stays as it is.
const CODE_OR_LINK =
  /^[ \t]*(```+|~~~+)[\s\S]*?(?:^[ \t]*\1[ \t]*$|(?![\s\S]))|(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n)[\s\S])+?(?<!`)\2(?!`)|\]\(\s*([^)\s]+)/gm;

/** A page of the book with its links as the site needs them. `file` is its path from the root of the repository. */
export function siteLinks(markdown: string, file: string, version: string): string {
  return markdown.replace(CODE_OR_LINK, (found: string, _fence?: string, _ticks?: string, target?: string) => {
    if (target === undefined) return found;
    const changed = address(target, file, version);
    return changed === target ? found : `](${changed}`;
  });
}
