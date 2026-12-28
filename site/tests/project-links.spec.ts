import { expect, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const changelog = { address: '/toolkit/changelog/', title: 'Changelog' };
const licence = { address: '/toolkit/licence/', title: 'MIT License' };

async function opens(page: Page, { address, title }: typeof changelog) {
  await expect(page).toHaveURL(address);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
}

// The start page has no sidebar, and its footer stands alone.
for (const from of ['/toolkit/', '/toolkit/guides/plan/']) {
  test(`the footer of ${from} leads to the changelog and the licence`, async ({ page }) => {
    for (const [name, target] of [
      ['Changelog', changelog],
      ['MIT licence', licence],
    ] as const) {
      await page.goto(from);
      await page.locator('footer.foot').getByRole('link', { name, exact: true }).click();
      await opens(page, target);
    }
  });
}

test('both changelog links of the installation page lead to the changelog', async ({ page }) => {
  const links = page.locator('main .sl-markdown-content').getByRole('link', { name: 'changelog', exact: true });
  for (const at of [0, 1]) {
    await page.goto('/toolkit/start/install/');
    await expect(links).toHaveCount(2);
    await links.nth(at).click();
    await opens(page, changelog);
  }
});

test('only the pages of the changelog and the licence link to their files on GitHub', async ({ request }) => {
  const sitemap = readFileSync(new URL('../dist/sitemap-0.xml', import.meta.url), 'utf8');
  const pages = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(([, address = '']) => new URL(address).pathname);
  const file = /href="https:\/\/github\.com\/robertgontarski\/toolkit\/blob\/[^/"]+\/(CHANGELOG\.md|LICENSE)["#?]/;
  const linking: string[] = [];
  // The sitemap never names the page 404.
  for (const address of [...pages, '/toolkit/404.html']) {
    const response = await request.get(address);
    // The server answers 404.html itself with the status 200, so a page that is missing still fails here.
    expect(response.status(), address).toBe(200);
    if (file.test(await response.text())) linking.push(address);
  }
  expect(linking.sort()).toEqual([changelog.address, licence.address]);
});
