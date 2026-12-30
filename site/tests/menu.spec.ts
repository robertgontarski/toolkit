import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const hubs = [
  { chapter: 'skills', title: 'Skills' },
  { chapter: 'agents', title: 'Agents' },
  { chapter: 'hooks', title: 'Hooks' },
] as const;

/** The sections of a chapter with tiles, as its list in docs/ has them. */
function sections(chapter: string) {
  const text = readFileSync(new URL(`../../docs/${chapter}/README.md`, import.meta.url), 'utf8');
  return text
    .split(/^## /m)
    .slice(1)
    .map((part) => ({
      title: part.split('\n')[0] ?? '',
      pages: [...part.matchAll(/^\| \[(.+?)\]\((.+?)\.md\) \|/gm)].map(([, label = '', name = '']) => ({
        label: label.replaceAll('`', '').replace(/^\/?toolkit(-[a-z-]+)?:/, ''),
        address: `/toolkit/${chapter}/${name}/`,
      })),
    }));
}

const menu = (page: Page) => page.getByRole('navigation', { name: 'Documentation' });
const title = (page: Page, name: string) => menu(page).getByRole('link', { name, exact: true });
/** The place of a chapter in the menu: its title, and its list when it has one. */
const chapterOf = (page: Page, name: string) =>
  menu(page)
    .locator('li')
    .filter({ has: page.locator(':scope > a').getByText(name, { exact: true }) });
const current = (page: Page) => menu(page).locator('a[aria-current="page"]');
const allPages = (page: Page) => page.getByRole('button', { name: 'All pages' });

const paneTop = (page: Page) => page.locator('#starlight__sidebar').evaluate((pane) => pane.scrollTop);
const windowTop = (page: Page) => page.evaluate(() => scrollY);
/** Where the current link stands in the pane of the menu: 0 at its top, 1 at its bottom. */
const placeInPane = (page: Page) =>
  current(page).evaluate((link) => {
    const pane = document.getElementById('starlight__sidebar');
    if (!pane) return NaN;
    return (link.getBoundingClientRect().top - pane.getBoundingClientRect().top) / pane.clientHeight;
  });

for (const { chapter, title: name } of hubs) {
  test(`${name} in the menu opens its page from another chapter`, async ({ page }) => {
    await page.goto('/toolkit/start/install/');
    await title(page, name).click();
    await expect(page).toHaveURL(`/toolkit/${chapter}/`);
    await expect(title(page, name)).toHaveAttribute('aria-current', 'page');
  });

  test(`outside of the chapter ${name} is a title with a caret and no list`, async ({ page }) => {
    await page.goto('/toolkit/start/install/');
    await expect(title(page, name)).not.toHaveAttribute('aria-current');
    await expect(chapterOf(page, name).locator('.caret')).toBeVisible();
    await expect(chapterOf(page, name).getByRole('list')).toHaveCount(0);
    await expect(chapterOf(page, name).locator('details, summary')).toHaveCount(0);
  });

  test(`inside the chapter ${name} shows the sections and pages of its list, and no other chapter does`, async ({
    page,
  }) => {
    const wanted = sections(chapter);
    const last = wanted.at(-1)?.pages.at(-1);
    if (!last) throw new Error(`docs/${chapter}/README.md has no row`);
    await page.goto(last.address);
    await expect(title(page, name)).not.toHaveAttribute('aria-current');
    await expect(current(page)).toHaveText(last.label);
    const own = chapterOf(page, name);
    await expect(own.locator('.caret')).toHaveCount(0);
    await expect(own.locator('details, summary')).toHaveCount(0);
    const extra = chapter === 'hooks' ? ['Try the commands'] : [];
    const all = wanted.flatMap((section) => section.pages);
    await expect(own.locator(':scope > a')).toHaveText(name);
    await expect(own.locator(':scope > ul > li > a')).toHaveText(extra);
    await expect(own.locator('ul[aria-labelledby]')).toHaveCount(wanted.length);
    for (const section of wanted) {
      const links = own.getByRole('list', { name: section.title, exact: true }).getByRole('link');
      await expect(links, section.title).toHaveText(section.pages.map(({ label }) => label));
      for (const [i, { address }] of section.pages.entries()) await expect(links.nth(i)).toHaveAttribute('href', address);
    }
    await expect(own.getByRole('link')).toHaveText([name, ...extra, ...all.map(({ label }) => label)]);
    for (const other of hubs.filter((hub) => hub.title !== name)) {
      await expect(chapterOf(page, other.title).getByRole('list'), other.title).toHaveCount(0);
    }
  });
}

test('Try the commands keeps the list of Hooks and has no line or indent of its own', async ({ page }) => {
  await page.goto('/toolkit/hooks/explorer/');
  const own = chapterOf(page, 'Hooks');
  const link = own.getByRole('link', { name: 'Try the commands' });
  await expect(link).toHaveAttribute('aria-current', 'page');
  const places = await own.evaluate((li) => {
    const [first, second] = li.querySelectorAll('a');
    const list = li.querySelector('ul[aria-labelledby]');
    if (!first || !second || !list) return null;
    return {
      title: first.getBoundingClientRect().left,
      second: second.getBoundingClientRect().left,
      list: list.getBoundingClientRect().left,
      line: getComputedStyle(list).borderLeftWidth,
    };
  });
  expect(places?.second).toBe(places?.title);
  expect(places?.line).toBe('1px');
  expect(places?.list).toBeGreaterThan(places?.title ?? NaN);
});

test('the title of a chapter stands in the row of the other group titles', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  const look = (row: Locator) =>
    row.evaluate((each) => {
      const label = each.querySelector('.large') ?? each;
      const { fontSize, fontWeight, color } = getComputedStyle(label);
      const { left, width, height } = each.getBoundingClientRect();
      return { fontSize, fontWeight, color, left, width, height };
    });
  const group = await look(menu(page).locator('summary', { hasText: 'Workflows' }));
  for (const { title: name } of hubs) expect(await look(title(page, name)), name).toEqual(group);
});

for (const width of [390, 1440]) {
  test(`the tint of the current page stands beside the line of its section at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/toolkit/skills/plan/');
    if (width < 800) await allPages(page).click();
    const gap = await current(page).evaluate((link) => {
      const list = link.closest('ul');
      return list ? link.getBoundingClientRect().left - list.getBoundingClientRect().left - list.clientLeft : NaN;
    });
    expect(gap).toBeGreaterThanOrEqual(0);
  });
}

test.describe('at 1440 x 800', () => {
  test.use({ viewport: { width: 1440, height: 800 } });
  const typescript = '/toolkit/skills/typescript/';

  async function isInView(page: Page) {
    await expect(current(page)).toBeInViewport({ ratio: 1 });
    expect(await placeInPane(page)).toBeGreaterThan(0.25);
    expect(await placeInPane(page)).toBeLessThan(0.42);
    expect(await paneTop(page)).toBeGreaterThan(0);
    expect(await windowTop(page)).toBe(0);
  }

  test('the current page is in view in the menu after a direct visit', async ({ page }) => {
    await page.goto(typescript);
    await isInView(page);
  });

  test('the current page is in view in the menu after a click', async ({ page }) => {
    await page.goto('/toolkit/skills/');
    expect(await paneTop(page)).toBe(0);
    await page.getByRole('main').getByRole('link', { name: 'typescript', exact: true }).click();
    await expect(page).toHaveURL(typescript);
    await isInView(page);
  });

  test('a current page that is already in view stays where it is', async ({ page }) => {
    await page.goto('/toolkit/guides/plan/');
    await expect(current(page)).toBeInViewport({ ratio: 1 });
    // Far enough below the first third that a menu which always moved it would have scrolled.
    expect(await placeInPane(page)).toBeGreaterThan(0.45);
    expect(await paneTop(page)).toBe(0);
  });

  test('a current page in a group that the reader closed does not move the menu', async ({ page }) => {
    await page.goto('/toolkit/help/troubleshooting/');
    await menu(page).locator('summary', { hasText: 'Help' }).click();
    await page.locator('#starlight__sidebar').evaluate((pane) => (pane.scrollTop = 120));
    await page.reload();
    await expect(current(page)).toBeHidden();
    expect(await paneTop(page)).toBe(120);
  });
});

// A tablet held upright: the header scrolls away here, so the pane begins below it and ends below the window.
test.describe('at 820 x 1180', () => {
  test.use({ viewport: { width: 820, height: 1180 }, hasTouch: true });

  for (const name of ['develop', 'submit', 'typescript']) {
    test(`the current page ${name} is in view in the menu and not below the window`, async ({ page }) => {
      await page.goto(`/toolkit/skills/${name}/`);
      await expect(current(page)).toHaveText(name);
      await expect(current(page)).toBeInViewport({ ratio: 1 });
      expect(await paneTop(page)).toBeGreaterThan(0);
      expect(await windowTop(page)).toBe(0);
    });
  }
});

test.describe('at 320 px', () => {
  test.use({ viewport: { width: 320, height: 640 } });

  test('All pages brings the current page into view, and closing it brings the page back', async ({ page }) => {
    await page.goto('/toolkit/skills/typescript/');
    await page.evaluate(() => scrollTo({ top: 40, behavior: 'instant' }));
    await expect(current(page)).toBeHidden();
    await allPages(page).click();
    await expect(current(page)).toBeInViewport({ ratio: 1 });
    await page.keyboard.press('Escape');
    await expect(current(page)).toBeHidden();
    await expect.poll(() => windowTop(page)).toBe(40);
  });

  test('All pages leaves the page where it is when the current page is in the window', async ({ page }) => {
    await page.goto('/toolkit/start/install/');
    await page.evaluate(() => scrollTo({ top: 40, behavior: 'instant' }));
    await allPages(page).click();
    await expect(current(page)).toBeInViewport({ ratio: 1 });
    expect(await windowTop(page)).toBe(40);
  });
});

for (const javaScriptEnabled of [true, false]) {
  test.describe(`at 320 px ${javaScriptEnabled ? 'by keyboard' : 'without JavaScript'}`, () => {
    test.use({ viewport: { width: 320, height: 640 }, javaScriptEnabled });

    test('the menu leads to a chapter and on to one of its pages', async ({ page }) => {
      const open = async (name: string) => {
        await allPages(page).focus();
        await page.keyboard.press('Enter');
        for (let i = 0; i < 60; i++) {
          await page.keyboard.press('Tab');
          if (await title(page, name).and(page.locator(':focus')).count()) return;
        }
        throw new Error(`Tab does not reach ${name}`);
      };
      await page.goto('/toolkit/start/install/');
      await open('Skills');
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL('/toolkit/skills/');
      await open('plan');
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL('/toolkit/skills/plan/');
    });
  });
}

test('the links before and after a page follow the menu, with its names', async ({ page }) => {
  const [first, second] = sections('skills')[0]?.pages ?? [];
  if (!first || !second) throw new Error('the list of skills has not two rows');
  const previous = page.getByRole('navigation', { name: 'Previous and next page' }).locator('[rel="prev"]');
  const next = page.getByRole('navigation', { name: 'Previous and next page' }).locator('[rel="next"]');

  await page.goto('/toolkit/skills/');
  await expect(previous).toHaveText(/^\s*Previous page\s*Your own skills\s*$/);
  await expect(next).toHaveText(new RegExp(`^\\s*Next page\\s*${first.label}\\s*$`));

  await next.click();
  await expect(page).toHaveURL(first.address);
  await expect(previous).toHaveText(/^\s*Previous page\s*Skills\s*$/);
  await expect(previous).toHaveAttribute('href', '/toolkit/skills/');
  await expect(next).toHaveAttribute('href', second.address);
});

test('a group of another chapter keeps its caret, without list marker and underline', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  const group = menu(page).locator('details', { has: page.getByText('Guides', { exact: true }) });
  const summary = group.locator('summary');
  const look = () =>
    group.evaluate((details) => {
      const style = (selector: string) => {
        const each = details.querySelector(selector);
        if (!each) throw new Error(`no ${selector}`);
        return getComputedStyle(each);
      };
      return {
        marker: getComputedStyle(details.querySelector('summary') ?? details, '::marker').content,
        display: style('summary').display,
        between: style('summary').justifyContent,
        pointer: style('summary').cursor,
        turned: style('.caret').transform !== 'none',
        list: style('ul').listStyleType,
        indent: style('ul').paddingLeft,
        underline: style('a').textDecorationLine,
      };
    });
  const open = { marker: 'normal', display: 'flex', between: 'space-between', pointer: 'pointer', turned: true };
  const links = { list: 'none', indent: '0px', underline: 'none' };
  expect(await look()).toEqual({ ...open, ...links });
  await summary.click();
  await expect(group.getByRole('link').first()).toBeHidden();
  await expect.poll(async () => (await look()).turned).toBe(false);
});

test('a group that the reader closed stays closed on the next page', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  const group = (name: string) => menu(page).locator('details', { has: page.getByText(name, { exact: true }) });
  await group('Guides').locator('summary').click();
  // Into a chapter with tiles, whose list is one that the pages before did not have.
  await title(page, 'Skills').click();
  await expect(page).toHaveURL('/toolkit/skills/');
  await expect(group('Guides').getByRole('link').first()).toBeHidden();
  await expect(group('Start').getByRole('link').first()).toBeVisible();
  await expect(group('Help').getByRole('link')).toBeVisible();
});
