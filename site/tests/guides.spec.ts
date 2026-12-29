import { expect, type Locator, type Page, test } from '@playwright/test';
import { existsSync } from 'node:fs';

/** Every guide in the order of the sidebar: its label there, its title, and what its note has to name. */
const guides = [
  { slug: 'plan', label: 'Plan', title: 'Plan a change', asks: ['the goal', 'blockers', 'how to go on'] },
  {
    slug: 'develop',
    label: 'Develop',
    title: 'Carry out a change',
    asks: ['before it changes your code', 'way of working', 'branch', 'decision', 'check that stays red', 'blockers'],
  },
  {
    slug: 'loop-and-flow',
    label: 'Loop and flow',
    title: 'Loop and flow',
    asks: ['needs a person', 'three attempts', 'second time', 'decision'],
  },
  {
    slug: 'pr-review',
    label: 'Review',
    title: 'Review a change',
    asks: ['what to review', 'foreign code', 'how to go on', 'comment'],
  },
  {
    slug: 'submit',
    label: 'Submit',
    title: 'Commit, push and pull request',
    asks: ['the commit with its message', 'the push', 'the pull request with its text'],
  },
  { slug: 'long-sessions', label: 'Long sessions', title: 'Long sessions', asks: ['saves the recap'] },
  {
    slug: 'own-skills',
    label: 'Your own skills',
    title: 'Use your own skills',
    asks: ['as always', 'no question', 'no review'],
  },
];
const address = (slug: string) => `/toolkit/guides/${slug}/`;
/** A group of the book stands in the sidebar once its chapter has a list in docs/. */
const book = (label: string, chapter: string) =>
  existsSync(new URL(`../../docs/${chapter}/README.md`, import.meta.url)) ? [label] : [];
const groups = [
  'Start',
  ...book('How it works', 'how-it-works'),
  'Guides',
  ...book('Skills', 'skills'),
  ...book('Agents', 'agents'),
  ...book('Workflows', 'workflows'),
  'Hooks',
  ...book('Each hook', 'hooks'),
  ...book('MCP servers', 'servers'),
  'Reference',
  'Plugins',
  'Help',
  'Project',
];

/** The boxes of every flow in the order in which they have to be read, with the side way behind the box it leaves. */
const flows = [
  {
    slug: 'loop-and-flow',
    name: 'The loop',
    reads: [
      'You choose the loop',
      'A fresh agent does the next step',
      'Your conversation runs the checks and ticks the step',
      'back to the agent while steps are open',
      'The reviewer judges the finished work',
      'Approved: the loop ends',
    ],
    side: 0,
  },
  {
    slug: 'loop-and-flow',
    name: 'A review',
    reads: [
      'Claude finishes the plan or the work',
      'Independent reviewers judge it',
      'Changes asked',
      'Claude corrects it',
      'Second round',
      'Approved, or',
      'Blockers are left: you decide',
      'Approved',
    ],
    side: 4,
  },
  {
    slug: 'plan',
    name: 'The review of a plan',
    reads: [
      'Claude finishes the plan',
      'Two independent reviewers judge it',
      'Changes asked',
      'Claude corrects the plan',
      'Second round',
      'Approved, or',
      'Blockers are left: you decide',
      'Approved',
    ],
    side: 4,
  },
  {
    slug: 'develop',
    name: 'The review of the work',
    reads: [
      'Claude finishes the work',
      'An independent reviewer judges it',
      'Changes asked',
      'Claude repairs it',
      'Second round',
      'Approved, or',
      'Blockers are left: you decide',
      'Approved',
    ],
    side: 4,
  },
  {
    slug: 'submit',
    name: 'The approval of a commit',
    reads: [
      'Dialog with the exact text',
      'Your yes is stored',
      'Text, branch, last commit or a file changed',
      'The hook asks you itself',
      'The command runs',
    ],
    side: 2,
  },
];

const flow = (page: Page, name: string) => page.getByRole('list', { name, exact: true });
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
const boxes = (list: Locator, selector: string) =>
  list.locator(selector).evaluateAll((all) =>
    all.map((each) => {
      const { top, bottom, left, right } = each.getBoundingClientRect();
      return { top, bottom, left, right };
    }),
  );

test('the sidebar leads to every guide, in its group before Hooks', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  const sidebar = page.getByRole('navigation', { name: 'Documentation' });
  await expect(sidebar.locator('summary')).toHaveText(groups);
  const group = sidebar.locator('details').filter({ has: page.getByText('Guides', { exact: true }) });
  await expect(group.getByRole('link')).toHaveText(guides.map(({ label }) => label));
  for (const { slug, label, title } of guides) {
    await sidebar.getByRole('link', { name: label, exact: true }).click();
    await expect(page).toHaveURL(address(slug));
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
  }
});

for (const { slug, asks } of guides) {
  test(`the guide ${slug} says where it asks`, async ({ page }) => {
    await page.goto(address(slug));
    const note = page.getByRole('main').getByRole('complementary', { name: 'Where it asks you' });
    await expect(note).toHaveCount(1);
    // Yellow is never alone: the words and the question mark say it too.
    await expect(note).toContainText(/^\s*It asks you/);
    await expect(note.locator('svg')).toBeVisible();
    for (const stop of asks) await expect(note).toContainText(stop);
  });
}

test('the settings in the guides are valid JSON', async ({ page }) => {
  let found = 0;
  for (const { slug } of guides) {
    await page.goto(address(slug));
    for (const block of await page.locator('pre[data-language="json"]').all()) {
      const lines = await block.locator('.ec-line').allTextContents();
      expect(() => JSON.parse(lines.join('\n')), slug).not.toThrow();
      found += 1;
    }
  }
  expect(found).toBe(3);
});

for (const { slug, name, reads, side } of flows) {
  test.describe(`the flow "${name}" of ${slug}`, () => {
    test('is a list that reads in the right order without CSS', async ({ page }) => {
      await page.goto(address(slug));
      const list = flow(page, name);
      expect(await list.evaluate((each) => each.tagName)).toBe('OL');
      await expect(list.getByRole('list')).toHaveCount(side ? 1 : 0);
      if (side) await expect(list.getByRole('list').getByRole('listitem')).toHaveCount(side);
      await page.evaluate(() => {
        for (const style of document.querySelectorAll('style, link[rel="stylesheet"]')) style.remove();
      });
      const lines = await list.evaluate((each) => (each as HTMLElement).innerText.split('\n'));
      expect(lines.map((line) => line.trim()).filter(Boolean)).toEqual(reads);
    });

    for (const width of [390, 320]) {
      test(`stands below each other at ${width} px`, async ({ page }) => {
        await page.setViewportSize({ width, height: 844 });
        await page.goto(address(slug));
        const found = await boxes(flow(page, name), '.box');
        expect(found.length).toBeGreaterThan(4);
        found.forEach((box, i) => {
          expect(box.right, `box ${i}`).toBeLessThanOrEqual(width);
          if (i) expect(box.top, `box ${i}`).toBeGreaterThan(found[i - 1]?.bottom ?? NaN);
        });
        expect(await overflow(page)).toBeLessThanOrEqual(0);
      });
    }

    test('has its side way beside it from 640 px on', async ({ page }) => {
      for (const width of [640, 800, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await page.goto(address(slug));
        const main = await boxes(flow(page, name), ':scope > li > .box');
        const beside = await boxes(flow(page, name), 'ol .box, .back');
        expect(beside).toHaveLength(side || 1);
        for (const box of beside) expect(box.left, `${width}`).toBeGreaterThan(Math.max(...main.map(({ right }) => right)));
        for (const all of [main, beside]) {
          all.forEach((box, i) => i && expect(box.top, `${width}, ${i}`).toBeGreaterThan(all[i - 1]?.bottom ?? NaN));
        }
        expect(await overflow(page), `${width}`).toBeLessThanOrEqual(0);
      }
    });

    test('keeps its lines, and what waits for the user, in forced colours', async ({ page }) => {
      await page.emulateMedia({ forcedColors: 'active' });
      await page.goto(address(slug));
      expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);
      const list = flow(page, name);
      // A background would vanish here, so the line has to be a border.
      const line = await list.evaluate((each) => {
        const { borderLeftWidth, borderLeftStyle, borderLeftColor } = getComputedStyle(each, '::before');
        const ground = getComputedStyle(document.body).backgroundColor;
        return { borderLeftWidth, borderLeftStyle, seen: borderLeftColor !== ground };
      });
      expect(line).toEqual({ borderLeftWidth: '2px', borderLeftStyle: 'solid', seen: true });
      const waits = list.locator('.waits');
      await expect(waits).not.toHaveCount(0);
      for (const box of await waits.all()) await expect(box.locator('svg')).toBeVisible();
    });
  });
}

test('the four ways of working lead to their guides', async ({ page }) => {
  await page.goto('/toolkit/start/path/');
  const ways = page.getByRole('main').getByRole('list').last().getByRole('listitem');
  for (const [i, [way, target, heading]] of [
    ['In the conversation', 'develop/#with-a-plan-file', 'With a plan file'],
    ['An agent for each step', 'develop/#with-a-plan-file', 'With a plan file'],
    ['--loop', 'loop-and-flow/#how-the-loop-goes-round', 'How the loop goes round'],
    ['--flow', 'loop-and-flow/#the-workflow', 'The workflow'],
  ].entries()) {
    await ways.nth(i).getByRole('link', { name: way }).click();
    await expect(page).toHaveURL(`/toolkit/guides/${target}`);
    await expect(page.getByRole('heading', { level: 2, name: heading })).toBeInViewport();
    await page.goBack();
  }
});
