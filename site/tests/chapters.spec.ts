import { expect, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const plain = (markdown: string) => markdown.replaceAll('`', '');

/** The list of a chapter as docs/ has it: the paragraph below its title, and the rows below each of its headings. */
function list(chapter: string) {
  const text = readFileSync(new URL(`../../docs/${chapter}/README.md`, import.meta.url), 'utf8');
  const [, paragraph = ''] = text.split('\n\n');
  const intro = plain(paragraph.replace(/\s*\[Contents of the book\]\([^)]*\)/, '')).replaceAll('\n', ' ');
  const sections = text
    .split(/^## /m)
    .slice(1)
    .map((part) => ({
      title: part.split('\n')[0] ?? '',
      tiles: [...part.matchAll(/^\| \[(.+?)\]\((.+?)\.md\) \| (.+?) \|$/gm)].map(
        ([, label = '', name = '', sentence = '']) => ({
          name: plain(label).replace(/^\/?toolkit(-[a-z-]+)?:/, ''),
          address: `/toolkit/${chapter}/${name}/`,
          text: plain(sentence),
        }),
      ),
    }));
  return { intro, sections };
}

const main = (page: Page) => page.getByRole('main');
const tiles = (page: Page) => main(page).locator('.tiles > li');
const contents = (page: Page) => page.locator('.right-sidebar-container starlight-toc a');

async function showsTheList(page: Page, chapter: string) {
  const { sections } = list(chapter);
  const lists = main(page).locator('ul.tiles');
  await expect(lists).toHaveCount(sections.length);
  for (const [i, { title, tiles: wanted }] of sections.entries()) {
    const shown = lists.nth(i).locator(':scope > li');
    expect(wanted.length, title).toBeGreaterThan(0);
    await expect(shown.getByRole('link'), title).toHaveText(wanted.map(({ name }) => name));
    await expect(shown.locator('p'), title).toHaveText(wanted.map(({ text }) => text));
    for (const [j, { address }] of wanted.entries()) {
      await expect(shown.nth(j).getByRole('link'), title).toHaveAttribute('href', address);
    }
  }
}

for (const { chapter, title, call, anchors } of [
  {
    chapter: 'skills',
    title: 'Skills',
    call:
      'Type /toolkit: and the name to call one: /toolkit:plan. The skills of the optional plugins have the prefix of ' +
      'their plugin, such as /toolkit-jira:issues.',
    anchors: ['from-a-task-to-a-pull-request', 'along-the-way', 'rules-for-writing-code', 'optional-plugins'],
  },
  {
    chapter: 'agents',
    title: 'Agents',
    call: 'Ask for one as toolkit: and its name: toolkit:developer.',
    anchors: ['writing-code-and-running-checks', 'judging-a-plan-or-finished-work', 'reviewing-a-change'],
  },
]) {
  test(`the page of ${chapter} has the sections and tiles of its list`, async ({ page }) => {
    const { intro, sections } = list(chapter);
    const titles = sections.map((section) => section.title);
    expect((await page.goto(`/toolkit/${chapter}/`))?.status()).toBe(200);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
    await expect(main(page).locator('.lead')).toHaveText(intro);
    await expect(page.locator('meta[name="description"]')).toHaveAttribute(
      'content',
      /^.+?\.(?=\s)/.exec(intro)?.[0] ?? '',
    );
    await expect(main(page).locator('.lead + p')).toHaveText(call);
    const headings = main(page).getByRole('heading', { level: 2 });
    await expect(headings).toHaveText(titles);
    for (const [i, anchor] of anchors.entries()) await expect(headings.nth(i)).toHaveId(anchor);
    await expect(contents(page)).toHaveText(['Overview', ...titles]);
    await showsTheList(page, chapter);
  });
}

test('the page of the hooks shows its list as tiles below the headings it had', async ({ page }) => {
  const h2 = [
    'All hooks',
    'Where nobody can answer',
    'What they do not see',
    'Commit, push and pull request',
    'Git',
    'Other commands',
    'Edits',
    'Reviews',
    'Loop',
    'History',
  ];
  await page.goto('/toolkit/hooks/');
  await expect(main(page).getByRole('heading', { level: 2 })).toHaveText(h2);
  await expect(main(page).getByRole('heading', { level: 3 })).toHaveText(
    list('hooks').sections.map((section) => section.title),
  );
  await expect(contents(page)).toHaveText(['Overview', ...h2]);
  await expect(main(page).locator('table')).toHaveCount(0);
  await showsTheList(page, 'hooks');
});

test('a click beside the name of a tile opens its page', async ({ page }) => {
  await page.goto('/toolkit/skills/');
  const tile = tiles(page).first();
  const box = await tile.boundingBox();
  if (!box) throw new Error('the tile has no place');
  await tile.click({ position: { x: box.width - 8, y: box.height - 8 } });
  await expect(page).toHaveURL('/toolkit/skills/plan/');
});

test('a tile is reached and opened by keyboard', async ({ page }) => {
  await page.goto('/toolkit/skills/');
  await tiles(page).first().getByRole('link').focus();
  await page.keyboard.press('Tab');
  await expect(tiles(page).nth(1).getByRole('link')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL('/toolkit/skills/develop/');
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('a tile opens its page', async ({ page }) => {
    await page.goto('/toolkit/agents/');
    await tiles(page).first().getByRole('link').click();
    await expect(page).toHaveURL('/toolkit/agents/developer/');
  });
});

for (const [width, columns] of [
  [390, 1],
  [1440, 2],
] as const) {
  test(`the tiles stand in ${columns} column${columns > 1 ? 's' : ''} at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const address of ['/toolkit/skills/', '/toolkit/agents/', '/toolkit/hooks/']) {
      await page.goto(address);
      const boxes = await tiles(page).evaluateAll((all) =>
        all.map((tile) => {
          const { left, width } = tile.getBoundingClientRect();
          return { left: Math.round(left), width: Math.round(width) };
        }),
      );
      expect(new Set(boxes.map((box) => box.left)).size, address).toBe(columns);
      expect(new Set(boxes.map((box) => box.width)).size, address).toBe(1);
    }
  });
}

test('an option in a tile stays on one line', async ({ page }) => {
  await page.goto('/toolkit/hooks/');
  await expect(main(page).locator('.tiles code .unbroken', { hasText: '--loop' })).toBeVisible();
});

test('the skills of the optional plugins have their short names on the tiles and in the menu', async ({ page }) => {
  await page.goto('/toolkit/skills/');
  const short = ['issues', 'pages', 'delegate'];
  await expect(main(page).locator('ul.tiles').last().getByRole('link')).toHaveText(short);
  const menu = page.getByRole('navigation', { name: 'Documentation' });
  await expect(menu.getByRole('list', { name: 'Optional plugins', exact: true }).getByRole('link')).toHaveText(short);
});

test('the menu names skills, agents and workflows without the name of their plugin', async ({ page }) => {
  // The list of skills and the one of agents stand in the menu only inside their chapter.
  for (const [address, name] of [
    ['/toolkit/skills/', 'plan'],
    ['/toolkit/agents/', 'developer'],
    ['/toolkit/workflows/develop-flow/', 'develop-flow'],
  ] as const) {
    await page.goto(address);
    // All of them, also those in a closed group.
    const names = await page.getByRole('navigation', { name: 'Documentation' }).locator('a').allTextContents();
    const trimmed = names.map((each) => each.trim());
    expect(trimmed, address).toContain(name);
    expect(trimmed.filter((each) => /toolkit[a-z-]*:/.test(each)), address).toEqual([]);
  }
});
