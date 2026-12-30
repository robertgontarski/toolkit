import { expect, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

/** The pages that got a new name: installed plugins and bookmarks keep the old address. */
const moved = [
  ['skills/jira', 'skills/issues'],
  ['skills/confluence', 'skills/pages'],
] as const;

/** The title of a page of the book, which is the first line of its file. */
const titleOf = (address: string) => {
  const [heading = ''] = readFileSync(new URL(`../../docs/${address}.md`, import.meta.url), 'utf8').split('\n');
  return heading.replace(/^# /, '');
};

for (const [old, address] of moved) {
  test(`/toolkit/${old}/ leads to /toolkit/${address}/`, async ({ page }) => {
    await page.goto(`/toolkit/${old}/`);
    await expect(page).toHaveURL(`/toolkit/${address}/`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(titleOf(address));
  });
}
