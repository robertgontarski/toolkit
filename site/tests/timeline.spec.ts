import { expect, type Page, test } from '@playwright/test';
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// What src/data/timeline.sample.json holds. The build under test has no TIMELINE_DATA, so it shows the sample.
const address = '/toolkit/timeline/';
const web = 'https://github.com/robertgontarski/toolkit';
const hostileTitle =
  `<script>window.ran='title'</script> <img src=x onerror="window.ran='title'"> **bold** [link](https://example.com)`;
const hostileDescription =
  `<script>window.ran = 'description'</script> <img src=x onerror="window.ran = 'description'"> ` +
  '**bold** and [a link](https://example.com)';

const content = (page: Page) => page.locator('main .sl-markdown-content');
/** One version with its heading, facts and issues. */
const version = (page: Page, name: string) =>
  content(page)
    .locator('.timeline > section > ol > li')
    .filter({ has: page.getByRole('heading', { level: 3, name, exact: true }) });
/** The addresses of the links of a version that are no issues, by their names. */
const links = (page: Page, name: string) =>
  version(page, name)
    .locator('.links a')
    .evaluateAll((all) => all.map((a) => [a.textContent?.trim().replace(/\s+/g, ' '), a.getAttribute('href')]));
const ran = (page: Page) => page.evaluate(() => (window as { ran?: string }).ran ?? 'nothing');

test('the three parts stand in order, and "On this page" lists their versions', async ({ page }) => {
  await page.goto(address);
  await expect(content(page).getByRole('heading', { level: 2 })).toHaveText(['In work', 'Planned', 'Released']);
  await expect(content(page).getByRole('heading', { level: 3 })).toHaveText([
    '0.12.0',
    '0.13.0',
    '1.0.0',
    '0.11.0',
    '0.10.0',
    '0.9.0',
    '0.8.0',
  ]);
  const contents = page.getByRole('navigation', { name: 'On this page' }).last();
  for (const [name, anchor] of [
    ['0.12.0', 'v0-12-0'],
    ['1.0.0', 'v1-0-0'],
    ['0.8.0', 'v0-8-0'],
  ] as const) {
    await expect(contents.getByRole('link', { name, exact: true })).toHaveAttribute('href', `#${anchor}`);
    await expect(content(page).locator(`h3#${anchor}`)).toHaveText(name);
  }
  await expect(content(page).getByText('Sample data', { exact: true })).toBeVisible();
});

test('a released version has its date, a link to GitHub and one to its changelog', async ({ page }) => {
  await page.goto(address);
  for (const [name, day, written] of [
    ['0.11.0', '2026-12-27', 'Released 27 December 2026'],
    ['0.10.0', '2026-12-25', 'Released 25 December 2026'],
    ['0.9.0', '2026-12-20', 'Released 20 December 2026'],
    ['0.8.0', '2026-12-02', 'Released 2 December 2026'],
  ] as const) {
    await expect(version(page, name).locator('time')).toHaveAttribute('datetime', day);
    await expect(version(page, name).locator('.date')).toHaveText(written);
  }
  expect(await links(page, '0.11.0')).toEqual([
    ['Changelog of 0.11.0', `${web}/releases/tag/v0.11.0`],
    ['Milestone 0.11.0 on GitHub', `${web}/milestone/4`],
  ]);
  // Without a milestone the release is both.
  expect(await links(page, '0.9.0')).toEqual([['Changelog of 0.9.0 on GitHub', `${web}/releases/tag/v0.9.0`]]);
  await expect(version(page, '0.9.0').locator('details, ul, .progress, .description')).toHaveCount(0);
});

test('a version in work or planned has a date only when its milestone has one', async ({ page }) => {
  await page.goto(address);
  await expect(version(page, '0.12.0').locator('.date')).toHaveText('Planned for 31 January 2027');
  await expect(version(page, '0.12.0').locator('time')).toHaveAttribute('datetime', '2027-01-31');
  await expect(version(page, '1.0.0').locator('.date')).toHaveText('Planned for 30 June 2027');
  await expect(version(page, '0.13.0').locator('time, .date')).toHaveCount(0);
  expect(await links(page, '0.13.0')).toEqual([['Milestone 0.13.0 on GitHub', `${web}/milestone/6`]]);
});

test('the planned versions are said to be plans', async ({ page }) => {
  await page.goto(address);
  const planned = content(page)
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Planned', exact: true }) });
  await expect(planned).toContainText('These are plans. What they describe does not work yet.');
});

test('a milestone shows its description, its progress and every issue with type and state in words', async ({ page }) => {
  await page.goto(address);
  const inWork = version(page, '0.12.0');
  await expect(inWork.locator('.progress')).toHaveText('1 of 3 issues closed');
  await expect(inWork.locator('li .state')).toHaveText(['Closed', 'Open', 'Open', 'Not planned']);
  await expect(inWork.locator('li .state svg')).toHaveCount(4);
  const first = inWork.getByRole('listitem').first();
  await expect(first.getByRole('link')).toHaveText('#71 Show milestones and issues as a timeline');
  await expect(first.getByRole('link')).toHaveAttribute('href', `${web}/issues/71`);
  await expect(first.locator('.type')).toHaveText('Feature');
  await expect(inWork.getByRole('listitem').nth(2).locator('.type')).toHaveCount(0);
  await expect(version(page, '0.13.0').locator('.description')).toHaveText('Faster checks of the hooks.');
  await expect(version(page, '0.13.0').locator('.progress')).toHaveText('0 of 2 issues closed');
  await expect(version(page, '0.11.0').locator('.progress')).toHaveText('2 of 2 issues closed');
  await expect(version(page, '0.10.0').locator('.progress')).toHaveText('1 of 1 issue closed');
  await expect(version(page, '1.0.0')).toContainText('No issues in this milestone.');
  await expect(version(page, '1.0.0').locator('.progress')).toHaveCount(0);
});

test('HTML and Markdown from GitHub show as text and run nothing', async ({ page }) => {
  await page.goto(address);
  const inWork = version(page, '0.12.0');
  await expect(inWork.locator('.description')).toHaveText(hostileDescription);
  await expect(inWork.getByRole('listitem').nth(1).getByRole('link')).toHaveText(`#72 ${hostileTitle}`);
  await expect(content(page).locator('script, img, strong, em, a[href*="example.com"]')).toHaveCount(0);
  await page.waitForLoadState('networkidle');
  expect(await ran(page)).toBe('nothing');
});

test('the search shows a hostile title as text and runs nothing', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('button', { name: 'Search' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('textbox').fill('window.ran');
  await expect(dialog.locator(`a[href^="${address}"]`).first()).toBeVisible();
  await expect(dialog).toContainText('<script>');
  await expect(dialog.locator('script, img[src="x"]')).toHaveCount(0);
  expect(await ran(page)).toBe('nothing');
});

test('opening the page asks no other server', async ({ page }) => {
  const asked: string[] = [];
  page.on('request', (request) => asked.push(request.url()));
  await page.goto(address, { waitUntil: 'networkidle' });
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Timeline');
  await expect(content(page).locator('summary')).toHaveCount(2);
  for (const summary of await content(page).locator('summary').all()) await summary.click();
  await page.waitForLoadState('networkidle');
  const own = new URL(page.url()).origin;
  expect(asked.length).toBeGreaterThan(1);
  expect(asked.filter((url) => !url.startsWith('data:') && new URL(url).origin !== own)).toEqual([]);
});

test('the issues of a released version open by keyboard', async ({ page }) => {
  await page.goto(address);
  const released = version(page, '0.11.0');
  const issue = released.getByRole('link', { name: '#60 Run the review of a change in a workflow' });
  const summary = released.locator('summary');
  await expect(summary).toHaveText('Issues of 0.11.0 (3)');
  await expect(issue).toBeHidden();
  await summary.focus();
  await page.keyboard.press('Enter');
  await expect(issue).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(issue).toBeFocused();
  await expect(version(page, '0.12.0').locator('details')).toHaveCount(0);
});

test('nothing on the page moves', async ({ page }) => {
  await page.goto(address);
  await expect(content(page).locator('.timeline')).toBeVisible();
  const moving = await content(page).evaluate((root) => {
    for (const details of root.querySelectorAll('details')) details.open = true;
    const found: string[] = [];
    for (const each of [root, ...root.querySelectorAll('*')]) {
      for (const part of [null, '::before', '::after']) {
        const style = getComputedStyle(each, part);
        const transition = style.transitionDuration.split(',').some((time) => Number.parseFloat(time) > 0);
        if (transition || style.animationName !== 'none') found.push(`${each.outerHTML.slice(0, 80)} ${part ?? ''}`);
      }
    }
    return found;
  });
  expect(moving).toEqual([]);
});

/* ---------- builds with a file of data: one after another, because Astro keeps its content in one cache ---------- */

const site = fileURLToPath(new URL('..', import.meta.url));

test.describe.serial('built from a file that TIMELINE_DATA names', () => {
  test.describe.configure({ timeout: 180_000 });
  let folder = '';

  test.beforeAll(async () => {
    folder = await mkdtemp(join(tmpdir(), 'timeline-'));
  });
  test.afterAll(async () => {
    await rm(folder, { recursive: true, force: true });
  });

  /** `astro build` into the temporary folder, and not `npm run build`, which writes hooks.json and dist. */
  const build = (data: string) =>
    new Promise<{ code: number; output: string }>((done) => {
      execFile(
        process.execPath,
        [join(site, 'node_modules/astro/bin/astro.mjs'), 'build', '--outDir', join(folder, 'dist')],
        { cwd: site, env: { ...process.env, TIMELINE_DATA: data, FORCE_COLOR: '0' }, maxBuffer: 20 * 1024 * 1024 },
        (error, stdout, stderr) => done({ code: error ? 1 : 0, output: stdout + stderr }),
      );
    });

  interface Data {
    sample: boolean;
    inWork: Record<string, unknown> & { issues: Record<string, unknown>[] };
    planned: unknown[];
  }

  /** The sample with one change, written as a file of its own. */
  async function file(name: string, change: (data: Data) => void) {
    const data = JSON.parse(await readFile(join(site, 'src/data/timeline.sample.json'), 'utf8')) as Data;
    change(data);
    await writeFile(join(folder, name), JSON.stringify(data));
    return join(folder, name);
  }

  test('with nothing in work and nothing planned the page says so and shows the releases', async ({ page }) => {
    const data = await file('nothing.json', (each) => {
      Object.assign(each, { sample: false, inWork: null, planned: [] });
    });
    const { code, output } = await build(data);
    expect(code, output).toBe(0);
    const html = await readFile(join(folder, 'dist/timeline/index.html'), 'utf8');
    await page.route(`**${address}`, (route) => route.fulfill({ contentType: 'text/html', body: html }));
    await page.goto(address);
    await expect(content(page).getByRole('heading', { level: 2 })).toHaveText(['In work', 'Planned', 'Released']);
    await expect(content(page)).toContainText('Nothing is in work right now.');
    await expect(content(page)).toContainText('Nothing is planned yet.');
    await expect(content(page)).not.toContainText('These are plans');
    await expect(content(page).getByRole('heading', { level: 3 })).toHaveText(['0.11.0', '0.10.0', '0.9.0', '0.8.0']);
    await expect(content(page)).not.toContainText('Sample data');
  });

  for (const { title, change, says } of [
    {
      title: 'a missing field',
      change: (data: Data) => delete data.inWork.due,
      says: /inWork\.due/,
    },
    {
      title: 'an unknown state of an issue',
      change: (data: Data) => Object.assign(data.inWork.issues[0]!, { state: 'blocked' }),
      says: /inWork\.issues\.0\.state/,
    },
    {
      title: 'a link that leads away from GitHub',
      change: (data: Data) => Object.assign(data.inWork.issues[0]!, { url: 'javascript:alert(1)' }),
      says: /inWork\.issues\.0\.url/,
    },
  ]) {
    test(`the build fails with ${title}`, async () => {
      const { code, output } = await build(await file('refused.json', change));
      expect(code, output).not.toBe(0);
      expect(output).toMatch(says);
    });
  }

  test('the build fails with a file that is not there', async () => {
    const { code, output } = await build(join(folder, 'gone.json'));
    expect(code, output).not.toBe(0);
    expect(output).toMatch(/ENOENT.*gone\.json/);
  });
});
