import { expect, type Locator, type Page, test } from '@playwright/test';

const home = '/toolkit/';
const example = '/toolkit/start/example/';

/** The dialogs of the example session by their step, with the labels of their parts in order. */
const dialogs = [
  [2, []], // two short questions stay plain
  [3, ['Goal', 'For whom', 'In scope', 'Out of scope', 'Criteria', 'Assumptions']],
  [6, ['Steps']],
  [10, ['Message', 'Files', 'Checks']],
  [11, ['Commits']],
  [12, ['Title and text', 'Branch', 'Open points']],
] as const;

const dialog = (page: Page, step: number) => page.locator(`#step-${step} .dialog`);

/** What is drawn on both sides of each label, and what a screen reader could take from it. */
const lines = (labels: Locator) =>
  labels.evaluateAll((all) =>
    all.map((label) =>
      ['::before', '::after'].map((side) => {
        const { content, borderTopStyle, borderTopWidth, width } = getComputedStyle(label, side);
        return { content, borderTopStyle, drawn: parseFloat(borderTopWidth) >= 1 && parseFloat(width) >= 8 };
      }),
    ),
  );

async function expectParts(asked: Locator, labels: readonly string[]) {
  const terms = asked.getByRole('term');
  await expect(terms).toHaveText([...labels]);
  await expect(asked.getByRole('definition')).toHaveCount(labels.length);
  const line = { content: '""', borderTopStyle: 'solid', drawn: true };
  expect(await lines(terms)).toEqual(labels.map(() => [line, line]));
  // Neither the characters of the terminal nor Markdown stand in the text.
  expect(await asked.innerText()).not.toMatch(/─|\*\*/);
}

test('every dialog of the session shows its parts under lines with labels, a short question none', async ({ page }) => {
  await page.goto(example);
  await page.getByRole('button', { name: 'Show all', exact: true }).click();
  await expect(page.locator('.dialog')).toHaveCount(dialogs.length);
  for (const [step, labels] of dialogs) await expectParts(dialog(page, step), labels);
});

test('the question on the start page shows its parts under lines with labels', async ({ page }) => {
  await page.goto(home);
  await expectParts(page.locator('.dialog'), ['Message', 'Files', 'Checks']);
});

test('a list has a bullet for each item, a criterion and a step keep their number instead', async ({ page }) => {
  await page.goto(example);
  await page.getByRole('button', { name: 'Show all', exact: true }).click();
  const bullets = (step: number, label: string) =>
    dialog(page, step)
      .locator('.part', { has: page.getByText(label, { exact: true }) })
      .getByRole('listitem')
      .evaluateAll((all) => all.map((item) => getComputedStyle(item, '::before').content.startsWith('"•"')));
  expect(await bullets(3, 'In scope')).toEqual([true]);
  expect(await bullets(3, 'Criteria')).toEqual([false]);
  expect(await bullets(3, 'Goal')).toEqual([]); // a text, no list
  expect(await bullets(6, 'Steps')).toEqual([false, false]);
  expect(await bullets(10, 'Files')).toEqual([true, true]);
  expect(await bullets(10, 'Checks')).toEqual([true, true, true]);
});

for (const address of [home, example]) {
  test(`no dialog overflows at 320 px on ${address}`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto(address);
    if (address === example) await page.getByRole('button', { name: 'Show all', exact: true }).click();
    // The card cuts off what is too wide, so the page itself would not scroll.
    const tooWide = await page.locator('.dialog, .dialog :is(.body, .part, dt, dd, li, pre)').evaluateAll((all) =>
      all.filter((each) => each.scrollWidth > each.clientWidth).map((each) => each.outerHTML.slice(0, 80)),
    );
    expect(tooWide).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  });
}
