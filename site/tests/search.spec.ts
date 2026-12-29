import { AxeBuilder } from '@axe-core/playwright';
import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

/** How many components the list of a chapter has in docs/, and so how many tiles its page has. */
const tiles = (chapter: string) =>
  readFileSync(new URL(`../../docs/${chapter}/README.md`, import.meta.url), 'utf8').match(/^\| \[.+?\]\(.+?\.md\) \|/gm)
    ?.length ?? 0;

const sections = [
  {
    title: 'Start here',
    rows: [
      ['Install', 'start/install/', 'What you need, updating and removing'],
      ['Which skill do I need?', 'start/choose/', 'Pick what you want to do'],
      ['Try the commands', 'hooks/explorer/', 'What the hooks refuse, word for word'],
      ['Troubleshooting', 'help/troubleshooting/', 'When something does not work'],
    ],
  },
  {
    title: 'From a task to a pull request',
    rows: [
      ['plan', 'skills/plan/', 'An implementation plan, judged before you start'],
      ['develop', 'skills/develop/', 'A change with its tests, never committed'],
      ['pr-review', 'skills/pr-review/', 'A review by several specialists'],
      ['submit', 'skills/submit/', 'Commit, push and pull request'],
    ],
  },
  {
    title: 'Browse',
    rows: [
      ['All skills', 'skills/', `${tiles('skills')} pages`],
      ['All agents', 'agents/', `${tiles('agents')} pages`],
      ['All hooks', 'hooks/', `${tiles('hooks')} pages`],
    ],
  },
] as const;
const names = sections.flatMap(({ rows }) => rows.map(([name]) => name));

const dialog = (page: Page) => page.getByRole('dialog', { name: 'Search' });
const field = (page: Page) => dialog(page).getByRole('textbox');
const suggestion = (page: Page, name: string) => dialog(page).getByRole('link', { name: new RegExp(`^${name.replace('?', '\\?')}( |$)`) });
const results = (page: Page) => dialog(page).locator('.pagefind-ui__result-link');
const cancel = (page: Page) => dialog(page).locator('button[data-close-modal]');
const focusedHref = (page: Page) => page.evaluate(() => document.activeElement?.getAttribute('href') ?? null);

/** Opens the search of a page once its field exists, which the search script adds when the page is idle. */
async function open(page: Page, way: 'click' | 'shortcut' = 'click', address = '/toolkit/start/path/') {
  await page.goto(address);
  await expect(page.locator('.pagefind-ui__search-input')).toBeAttached();
  if (way === 'click') await page.getByRole('button', { name: 'Search' }).click();
  else await page.keyboard.press('Control+k');
  await expect(field(page)).toBeFocused();
}

/** Types a query that many pages answer, and waits until the last of the first five results is there. */
async function search(page: Page, query = 'commit') {
  await field(page).fill(query);
  await expect(dialog(page).locator('.pagefind-ui__result').nth(4).locator('a').first()).toBeVisible();
  await expect(dialog(page).locator('.pagefind-ui__loading')).toHaveCount(0);
}

async function box(locator: Locator) {
  const found = await locator.boundingBox();
  if (!found) throw new Error('it has no place');
  return { ...found, right: found.x + found.width, bottom: found.y + found.height };
}

/** How far a part of the dialog can scroll. */
const hidden = (locator: Locator) => locator.evaluate((each) => each.scrollHeight - each.clientHeight);

for (const way of ['click', 'shortcut'] as const) {
  test(`the empty search opened by ${way} suggests pages in three sections`, async ({ page }) => {
    await open(page, way);
    for (const { title, rows } of sections) {
      const list = dialog(page).getByRole('list', { name: title, exact: true });
      await expect(list.getByRole('link')).toHaveCount(rows.length);
      for (const [i, [name, address, about]] of rows.entries()) {
        const link = list.getByRole('link').nth(i);
        await expect(link).toBeVisible();
        await expect(link).toHaveAttribute('href', `/toolkit/${address}`);
        await expect(link).toHaveText(new RegExp(`^\\s*${name.replace('?', '\\?')}\\s*${about}\\s*$`));
      }
    }
  });
}

test('typing replaces the suggestions with results, and clearing the field brings them back', async ({ page }) => {
  await open(page);
  await field(page).fill('commit');
  await expect(suggestion(page, 'Install')).toBeHidden();
  await expect(results(page).first()).toBeVisible();
  for (const { title } of sections) await expect(dialog(page).getByText(title, { exact: true })).toBeHidden();
  await field(page).fill('');
  await expect(suggestion(page, 'Install')).toBeVisible();
  await expect(results(page)).toHaveCount(0);
  await field(page).fill('commit');
  await expect(suggestion(page, 'Install')).toBeHidden();
  await dialog(page).getByRole('button', { name: 'Clear' }).click();
  await expect(field(page)).toHaveValue('');
  await expect(suggestion(page, 'Install')).toBeVisible();
});

test('the arrow keys walk through the suggestions and back to the field, and stop at both ends', async ({ page }) => {
  await open(page);
  await page.keyboard.press('ArrowUp');
  await expect(field(page)).toBeFocused();
  for (const name of names) {
    await page.keyboard.press('ArrowDown');
    await expect(suggestion(page, name), name).toBeFocused();
  }
  await page.keyboard.press('ArrowDown');
  await expect(suggestion(page, 'All hooks')).toBeFocused();
  for (const name of [...names].reverse().slice(1)) {
    await page.keyboard.press('ArrowUp');
    await expect(suggestion(page, name), name).toBeFocused();
  }
  await page.keyboard.press('ArrowUp');
  await expect(field(page)).toBeFocused();
  await page.keyboard.press('ArrowUp');
  await expect(field(page)).toBeFocused();
  // With a modifier the key stays with the field, which selects text with it.
  await page.keyboard.press('Shift+ArrowDown');
  await expect(field(page)).toBeFocused();
});

test('the arrow keys walk through the visible results and back to the field', async ({ page }) => {
  await open(page);
  await search(page);
  const addresses = await results(page).evaluateAll((all) => all.map((each) => each.getAttribute('href')));
  expect(addresses.length).toBeGreaterThanOrEqual(5);
  for (const address of addresses) {
    await page.keyboard.press('ArrowDown');
    expect(await focusedHref(page)).toBe(address);
  }
  await page.keyboard.press('ArrowDown');
  expect(await focusedHref(page)).toBe(addresses.at(-1));
  for (const address of [...addresses].reverse().slice(1)) {
    await page.keyboard.press('ArrowUp');
    expect(await focusedHref(page)).toBe(address);
  }
  await page.keyboard.press('ArrowUp');
  await expect(field(page)).toBeFocused();
  await expect(field(page)).toHaveValue('commit');
});

test('Enter opens the focused suggestion', async ({ page }) => {
  await open(page);
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL('/toolkit/start/choose/');
});

test('Enter opens the focused result', async ({ page }) => {
  await open(page);
  await search(page);
  const address = await results(page).nth(1).getAttribute('href');
  if (!address) throw new Error('the second result has no address');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(address);
});

test('a click beside the name of a suggestion opens its page', async ({ page }) => {
  await open(page);
  await dialog(page).getByText('A change with its tests, never committed').click();
  await expect(page).toHaveURL('/toolkit/skills/develop/');
});

for (const from of ['the field', 'a suggestion'] as const) {
  test(`Escape in ${from} closes the search`, async ({ page }) => {
    await open(page);
    if (from === 'a suggestion') await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Escape');
    await expect(dialog(page)).toBeHidden();
    await expect(page.getByRole('button', { name: 'Search' })).toBeFocused();
  });
}

test('in a window of 900 px every suggestion is in view without scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page);
  const list = dialog(page).locator('.suggestions');
  await expect(suggestion(page, 'All hooks')).toBeInViewport({ ratio: 1 });
  expect(await hidden(list)).toBe(0);
  expect((await box(dialog(page))).height).toBeLessThanOrEqual(680);
});

test('in a low window the footer stays in view below the suggestions and the results', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 600 });
  await open(page);
  const keys = dialog(page).locator('.search-keys');
  await expect(keys).toHaveText(/^\s*↑\s*↓\s*Move\s*↵\s*Open\s*esc\s*Close\s*$/);
  await expect(keys).toHaveAttribute('aria-hidden', 'true');
  expect((await box(dialog(page))).height).toBeLessThanOrEqual(600 - 128);
  expect(await hidden(dialog(page).locator('.suggestions'))).toBeGreaterThan(0);
  const place = await box(keys);
  for (const name of names) await page.keyboard.press('ArrowDown').then(() => expect(suggestion(page, name)).toBeInViewport({ ratio: 1 }));
  await expect(keys).toBeInViewport({ ratio: 1 });
  expect((await box(keys)).y).toBeCloseTo(place.y, 0);
  expect((await box(suggestion(page, 'All hooks'))).bottom).toBeLessThanOrEqual(place.y);
});

for (const height of [900, 600]) {
  test(`with more results than fit ${height} px, the field and the footer stay in place`, async ({ page }) => {
    await page.setViewportSize({ width: 1280, height });
    await open(page);
    await search(page);
    const drawer = dialog(page).locator('.pagefind-ui__drawer');
    expect(await hidden(drawer)).toBeGreaterThan(0);
    const keys = dialog(page).locator('.search-keys');
    const before = { keys: (await box(keys)).y, field: (await box(field(page))).y };
    await drawer.evaluate((each) => (each.scrollTop = each.scrollHeight));
    await expect(keys).toBeInViewport({ ratio: 1 });
    await expect(field(page)).toBeInViewport({ ratio: 1 });
    expect({ keys: (await box(keys)).y, field: (await box(field(page))).y }).toEqual(before);
    expect((await box(drawer)).bottom).toBeLessThanOrEqual(before.keys + 1);
    // The button below the last result is still within reach.
    const more = dialog(page).getByRole('button', { name: 'Load more results' });
    await expect(more).toBeInViewport({ ratio: 1 });
  });
}

test('the rows, the field and the dialog have the sizes of the design', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page);
  await expect(field(page)).toHaveCSS('height', '52px');
  await expect(field(page)).toHaveCSS('outline-width', '2px');
  await expect(field(page)).toHaveCSS('outline-offset', '-1px');
  await expect(field(page)).toHaveCSS('border-radius', '10px');
  await expect(dialog(page)).toHaveCSS('border-radius', '16px');
  expect((await box(suggestion(page, 'Install'))).height).toBe(40);
  await expect(suggestion(page, 'Install').locator('.about')).toBeVisible();
});

for (const width of [320, 639, 640, 799]) {
  test(`at ${width} px the search fills the window with a whole Cancel and no sideways scroll`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await open(page);
    await expect(dialog(page)).toHaveCSS('border-top-width', '0px');
    await expect(dialog(page)).toHaveCSS('border-radius', '0px');
    expect(await box(dialog(page))).toMatchObject({ x: 0, y: 0, width, height: 700 });
    await expect(cancel(page)).toBeInViewport({ ratio: 1 });
    expect((await box(cancel(page))).right).toBe(width - 12);
    expect((await box(field(page))).right).toBeLessThanOrEqual((await box(cancel(page))).x);
    const narrow = width < 640;
    await expect(suggestion(page, 'Install').locator('.about')).toBeVisible({ visible: !narrow });
    await expect(dialog(page).locator('.search-keys')).toBeVisible({ visible: !narrow });
    expect((await box(suggestion(page, 'Install'))).height).toBe(narrow ? 44 : 40);
    for (const part of ['.dialog-frame', '.suggestions'])
      expect(await dialog(page).locator(part).evaluate((each) => each.scrollWidth - each.clientWidth), part).toBe(0);
    await search(page);
    await expect(cancel(page)).toBeInViewport({ ratio: 1 });
    for (const part of ['.dialog-frame', '.pagefind-ui__drawer', '.pagefind-ui__results-area'])
      expect(await dialog(page).locator(part).evaluate((each) => each.scrollWidth - each.clientWidth), part).toBe(0);
    await cancel(page).click();
    await expect(dialog(page)).toBeHidden();
  });
}

for (const colorScheme of ['light', 'dark'] as const) {
  test(`the open search has no axe violation, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await open(page);
    const violations = async () => {
      const found = await new AxeBuilder({ page }).include('dialog[open]').analyze();
      return found.violations.map(({ id, nodes }) => ({ id, on: nodes.map((node) => node.html) }));
    };
    expect(await violations()).toEqual([]);
    await search(page);
    expect(await violations()).toEqual([]);
  });
}

test('a dialog without a search, as in astro dev, gets no suggestions and no error', async ({ page }) => {
  await page.route('**/toolkit/start/path/', async (route) => {
    const response = await route.fetch();
    const body = await response.text();
    expect(body).toContain('id="starlight__search"');
    await route.fulfill({ response, body: body.replace('id="starlight__search"', '') });
  });
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  await page.goto('/toolkit/start/path/', { waitUntil: 'load' });
  await page.getByRole('button', { name: 'Search' }).click();
  await expect(dialog(page)).toBeVisible();
  await expect(dialog(page).getByRole('link')).toHaveCount(0);
  await page.keyboard.press('ArrowDown');
  // Pagefind has nowhere to mount and says so. The suggestions add nothing to that.
  expect(errors.filter((message) => !message.includes('#starlight__search'))).toEqual([]);
});
