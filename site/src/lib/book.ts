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

const root = fileURLToPath(new URL('../../../', import.meta.url));
const isChapter = (name = ''): name is Chapter => (chapters as readonly string[]).includes(name);

/** The pages of a chapter as entries of the sidebar. A chapter that has no list yet has none. */
export function bookItems(chapter: Chapter): { label: string; link: string }[] {
  const list = join(root, 'docs', chapter, 'README.md');
  if (!existsSync(list)) return [];
  const rows = readFileSync(list, 'utf8').matchAll(/^\| \[(.+?)\]\(([\w-]+)\.md\) \|/gm);
  return Array.from(rows, ([, label = '', name = '']) => ({
    label: label.replaceAll('`', ''),
    link: `/${chapter}/${name}/`,
  }));
}

/** What the site has in place of the list of a chapter, which is for GitHub only. */
const lists: Record<Chapter, string> = {
  'how-it-works': '/toolkit/how-it-works/parts/',
  skills: '/toolkit/reference/components/#skills',
  agents: '/toolkit/reference/components/#agents',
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
