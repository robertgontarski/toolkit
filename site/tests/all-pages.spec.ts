import { AxeBuilder } from '@axe-core/playwright';
import { expect, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

// Every page that a later change adds is in the sitemap, the start page without its last slash. The page 404 never is.
const sitemap = readFileSync(new URL('../dist/sitemap-0.xml', import.meta.url), 'utf8');
const pages = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(([, address = '']) =>
  new URL(address).pathname.replace(/\/?$/, '/'),
);
if (!pages.includes('/toolkit/')) throw new Error('The sitemap of the built site does not name the start page');
pages.push('/toolkit/404.html');

const searchButton = 'button[data-open-modal]';

async function violations(page: Page) {
  const nameRule = 'label-content-name-mismatch';
  const all = await new AxeBuilder({ page }).disableRules(nameRule).analyze();
  // Starlight names its search button "Search" and shows the keys next to it.
  const names = await new AxeBuilder({ page }).withRules(nameRule).exclude(searchButton).analyze();
  return [...all.violations, ...names.violations].map(({ id, nodes }) => ({ id, on: nodes.map((node) => node.html) }));
}

/** The chooser starts with one answer, and axe does not look at hidden ones. */
async function showEverything(page: Page) {
  await page.getByRole('radio', { name: 'Show everything' }).check();
  await expect(page.locator('.answer').filter({ visible: false })).toHaveCount(0);
  // Half-transparent text has another contrast, so wait until the answers have faded in.
  await expect(page.locator('.answer').last()).toHaveCSS('opacity', '1');
}

const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);

for (const address of pages) {
  test.describe(address, () => {
    for (const colorScheme of ['light', 'dark'] as const) {
      test(`has no axe violation, ${colorScheme}`, async ({ page }) => {
        await page.emulateMedia({ colorScheme });
        await page.goto(address);
        await expect(page.locator('html')).toHaveAttribute('data-theme', colorScheme);
        if (address === '/toolkit/start/choose/') await showEverything(page);
        expect(await violations(page)).toEqual([]);
        await page.setViewportSize({ width: 320, height: 640 });
        expect(await violations(page)).toEqual([]);
      });
    }

    test('has one h1 and does not scroll sideways at 320 px', async ({ page }) => {
      await page.setViewportSize({ width: 320, height: 640 });
      await page.goto(address);
      await expect(page.locator('h1')).toHaveCount(1);
      expect(await overflow(page)).toBeLessThanOrEqual(0);
    });

    test.describe('without JavaScript', () => {
      test.use({ javaScriptEnabled: false, viewport: { width: 320, height: 640 } });

      test('shows every text and does not scroll sideways', async ({ page }) => {
        await page.goto(address);
        const hidden = await page.locator('main').evaluate((main) => {
          // What stands in a closed <details> is one click away, also without JavaScript.
          for (const details of main.querySelectorAll('details')) details.open = true;
          const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
          const texts: string[] = [];
          while (walker.nextNode()) {
            const text = walker.currentNode.textContent?.trim();
            const parent = walker.currentNode.parentElement;
            // Controls that do nothing without a script carry data-needs-js. The link icon of a heading shows on hover.
            if (!text || !parent || parent.closest('script, style, [data-needs-js], .sl-anchor-link')) continue;
            if (!parent.checkVisibility({ opacityProperty: true, visibilityProperty: true })) texts.push(text);
          }
          return texts;
        });
        expect(hidden).toEqual([]);
        expect(await overflow(page)).toBeLessThanOrEqual(0);
      });
    });
  });
}
