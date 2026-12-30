import { expect, test } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';
import { bookItems, bookSections, chapterIntro, chapters, requireRows, siteLinks } from '../src/lib/book';

const repository = new URL('../../', import.meta.url);
const exists = (path: string) => existsSync(new URL(path, repository));
const read = (path: string) => readFileSync(new URL(path, repository), 'utf8');
const version: string = JSON.parse(read('plugins/toolkit/.claude-plugin/plugin.json')).version;

/** The group of the sidebar for each chapter, and where a link to its list leads on the site. */
const expected = {
  'how-it-works': { group: 'How it works', list: '/toolkit/how-it-works/parts/' },
  skills: { group: 'Skills', list: '/toolkit/skills/' },
  agents: { group: 'Agents', list: '/toolkit/agents/' },
  workflows: { group: 'Workflows', list: '/toolkit/reference/components/#workflows' },
  hooks: { group: 'Hooks', list: '/toolkit/hooks/#all-hooks' },
  servers: { group: 'MCP servers', list: '/toolkit/reference/components/#the-jira-plugin' },
} as const;
/** Their list stands in the menu only inside the chapter, and it has no switch. */
const hubs: string[] = ['skills', 'agents', 'hooks'];

const plain = (markdown: string) => markdown.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replaceAll('`', '');

/** The pages of a chapter in the order of its list, read from docs/. A chapter without a list has none. */
function listed(chapter: string) {
  const list = `docs/${chapter}/README.md`;
  if (!exists(list)) return [];
  return [...read(list).matchAll(/^\| \[(.+?)\]\((.+?)\.md\) \|/gm)].map(([, label = '', name = '']) => {
    const [heading = '', ...rest] = read(`docs/${chapter}/${name}.md`).split('\n');
    const sentence = /^.+?\.(?=\s)/s.exec(rest.join('\n').trim())?.[0] ?? '';
    return {
      name,
      label: plain(label).replace(/^\/?toolkit(-[a-z-]+)?:/, ''),
      address: `/toolkit/${chapter}/${name}/`,
      title: plain(heading.replace(/^# /, '')),
      description: plain(sentence).replaceAll('\n', ' '),
    };
  });
}

const book = chapters.map((chapter) => ({ chapter, ...expected[chapter], pages: listed(chapter) }));

test('the chapter How it works has its five pages', () => {
  expect(listed('how-it-works').map((page) => page.name)).toEqual(['parts', 'questions', 'reviews', 'rules', 'limits']);
});

test('the menu lists each chapter in the order of its list', async ({ page }) => {
  const sidebar = page.getByRole('navigation', { name: 'Documentation' });
  for (const { chapter, group, pages } of book) {
    if (hubs.includes(chapter)) {
      await page.goto(`/toolkit/${chapter}/`);
      // The lists of its sections, without the title and what stands above them.
      await expect(sidebar.locator('ul[aria-labelledby] a'), group).toHaveText(pages.map((each) => each.label));
      continue;
    }
    await page.goto('/toolkit/start/install/');
    const label = page.getByText(group, { exact: true });
    if (!pages.length) {
      await expect(sidebar.locator('summary').filter({ has: label }), group).toHaveCount(0);
      continue;
    }
    // The last one, because a group inside another is found in both.
    const details = sidebar.locator('details').filter({ has: label }).last();
    expect(await details.evaluate((each) => (each as HTMLDetailsElement).open), group).toBe(true);
    await expect(details.getByRole('link'), group).toHaveText(pages.map((each) => each.label));
  }
});

for (const { address, title, description } of book.flatMap(({ pages }) => pages)) {
  test(`${address} opens with its title and its first sentence`, async ({ page }) => {
    expect((await page.goto(address))?.status()).toBe(200);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
    await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', description);
  });
}

test('a name in the components table opens its page', async ({ page }) => {
  await page.goto('/toolkit/reference/components/');
  await page.getByRole('cell').getByRole('link', { name: '/toolkit:adr <the decision>', exact: true }).click();
  await expect(page).toHaveURL(/\/toolkit\/skills\/adr\/$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('/toolkit:adr');
});

test('search finds a page of the book', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.getByRole('dialog').getByRole('textbox').fill('nobody judges their own work');
  await expect(page.getByRole('dialog').locator('a[href^="/toolkit/how-it-works/reviews/"]').first()).toBeVisible();
});

test('a link between two pages of the book leads to the page on the site', async ({ page }) => {
  await page.goto('/toolkit/how-it-works/parts/');
  await page.getByRole('main').locator('.sl-markdown-content a[href="/toolkit/how-it-works/questions/"]').first().click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('When it asks');
});

test('a link to a file of the repository leads to the release, not to main', async ({ page }) => {
  await page.goto('/toolkit/how-it-works/limits/');
  await expect(page.getByRole('main').locator('a[href$="/scripts/history.py"]')).toHaveAttribute(
    'href',
    `https://github.com/robertgontarski/toolkit/blob/v${version}/plugins/toolkit/scripts/history.py`,
  );
});

test('an option in a sentence of the book stays on one line', async ({ page }) => {
  await page.goto('/toolkit/how-it-works/parts/');
  await expect(page.getByRole('main').locator('code .unbroken', { hasText: '--flow' }).first()).toBeVisible();
});

test('the page that tries the commands still opens beside the hooks of the book', async ({ page }) => {
  expect((await page.goto('/toolkit/hooks/explorer/'))?.status()).toBe(200);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Try the commands');
});

test.describe('the items of a chapter', () => {
  test('carry the names of the list and the addresses of the pages', () => {
    expect(bookItems('how-it-works')).toEqual([
      { label: 'How the parts fit together', link: '/how-it-works/parts/' },
      { label: 'When it asks', link: '/how-it-works/questions/' },
      { label: 'Who reviews', link: '/how-it-works/reviews/' },
      { label: 'Which rules apply', link: '/how-it-works/rules/' },
      { label: 'Limits', link: '/how-it-works/limits/' },
    ]);
  });

  test('are none while a chapter has no list', () => {
    for (const { chapter, pages } of book) expect(bookItems(chapter), chapter).toHaveLength(pages.length);
  });
});

test.describe('the sections of a chapter', () => {
  test('are one for each ## of its list, with the sentence of each row', () => {
    const sections = bookSections('skills');
    expect(sections.map(({ title }) => title)).toEqual([
      'From a task to a pull request',
      'Along the way',
      'Rules for writing code',
      'Optional plugins',
    ]);
    expect(sections[0]?.items[0]).toEqual({
      label: 'plan',
      link: '/skills/plan/',
      text: 'Writes an implementation plan to a file, after you approved the goal, and has it judged.',
    });
    expect(sections.at(-1)?.items.map(({ label }) => label)).toEqual(['issues', 'pages', 'delegate']);
  });

  test('are one without a title for a list without ##', () => {
    const sections = bookSections('how-it-works');
    expect(sections.map(({ title }) => title)).toEqual([undefined]);
    expect(sections[0]?.items.map(({ link }) => link)).toEqual(bookItems('how-it-works').map(({ link }) => link));
  });

  test('stand below the first paragraph, which comes without the link to the contents', () => {
    expect(chapterIntro('agents')).toBe(
      'A second Claude with instructions, tools and a model of its own. It sees only what it is given, not your ' +
        'conversation. Skills and workflows start the agents, and you can also ask for one by name.',
    );
  });

  test('stop the build with the chapter when a hub has no section or a section no row', () => {
    const row = { label: 'plan', link: '/skills/plan/', text: 'Plans.' };
    for (const sections of [[], [{ items: [] }], [{ title: 'A', items: [row] }, { title: 'B', items: [] }]]) {
      expect(() => requireRows('skills', sections)).toThrow('docs/skills/README.md');
    }
    expect(requireRows('skills', [{ items: [row] }])).toEqual([{ items: [row] }]);
  });
});

test.describe('the links of a page of the book', () => {
  const on = (markdown: string) => siteLinks(markdown, 'docs/how-it-works/parts.md', '9.8.7');

  test('to another page lead to its address, with the anchor', () => {
    expect(on('[a](questions.md) [b](reviews.md#two-rounds) [c](../how-it-works/limits.md) [d](#here)')).toBe(
      '[a](/toolkit/how-it-works/questions/) [b](/toolkit/how-it-works/reviews/#two-rounds) ' +
        '[c](/toolkit/how-it-works/limits/) [d](#here)',
    );
    expect(on('[two\nlines](\nrules.md)')).toBe('[two\nlines](/toolkit/how-it-works/rules/)');
  });

  test('to the contents and to a list lead to what the site has in their place', () => {
    expect(on('[contents](../README.md)')).toBe('[contents](/toolkit/how-it-works/parts/)');
    for (const { chapter, list } of book.filter(({ pages }) => pages.length)) {
      expect(on(`[list](../${chapter}/README.md)`), chapter).toBe(`[list](${list})`);
    }
  });

  test('to the site lead there without its host', () => {
    const site = 'https://robertgontarski.github.io/toolkit';
    expect(on(`[a](${site}/hooks/#git) [b](${site}/) [c](${site}-other/)`)).toBe(
      `[a](/toolkit/hooks/#git) [b](/toolkit/) [c](${site}-other/)`,
    );
  });

  test('to any other file lead to the release', () => {
    const blob = 'https://github.com/robertgontarski/toolkit/blob/v9.8.7';
    expect(on('[a](../../CONTRIBUTING.md#checks) [`b`](../../plugins/toolkit/scripts/history.py)')).toBe(
      `[a](${blob}/CONTRIBUTING.md#checks) [\`b\`](${blob}/plugins/toolkit/scripts/history.py)`,
    );
  });

  test('to other servers and in code stay as they are', () => {
    const text = '[a](https://example.com/gone.md) `[b](gone.md)`\n\n```md\n[c](gone.md)\n```\n';
    expect(on(text)).toBe(text);
  });

  test('to a file that is not there stop the build with the page and the target', () => {
    for (const target of ['gone.md', '../skills/gone.md', '../../..', '../../../gone']) {
      expect(() => on(`[a](${target})`), target).toThrow(`docs/how-it-works/parts.md: the link to ${target}`);
    }
  });
});
