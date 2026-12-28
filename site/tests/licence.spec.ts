import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const address = '/toolkit/licence/';

/** The blocks of LICENSE between its empty lines, of which the first is its title. Only the line breaks are free. */
const blocks = readFileSync(new URL('../../LICENSE', import.meta.url), 'utf8')
  .trim()
  .split('\n\n')
  .map((block) => block.replaceAll('\n', ' '));

test('the title and the paragraphs hold every character of LICENSE', async ({ page }) => {
  expect(blocks.length).toBeGreaterThan(4);
  await page.goto(address);
  // Every element of the text, so that nothing but its paragraphs stands among them.
  const shown = await page.locator('main h1, main .licence > *').evaluateAll((all) =>
    all.map((each) => each.textContent?.replaceAll('\n', ' ')),
  );
  expect(shown).toEqual(blocks);
  await expect(page.locator('main .licence > :not(p)')).toHaveCount(0);
});

test('the page leads to LICENSE on GitHub, outside the text of the licence', async ({ page }) => {
  await page.goto(address);
  await expect(page.getByRole('main').getByRole('link', { name: 'LICENSE', exact: true })).toHaveAttribute(
    'href',
    'https://github.com/robertgontarski/toolkit/blob/main/LICENSE',
  );
  await expect(page.locator('main .licence a')).toHaveCount(0);
});

// The sidebar spells it one way and the file the other, and a reader may type either.
for (const words of ['licence', 'MIT license']) {
  test(`search finds the page by "${words}"`, async ({ page }) => {
    await page.goto('/toolkit/');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.getByRole('dialog').getByRole('textbox').fill(words);
    await expect(page.getByRole('dialog').locator(`a[href^="${address}"]`).first()).toBeVisible();
  });
}
