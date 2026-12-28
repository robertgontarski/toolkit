import { expect, type Page, test } from '@playwright/test';

const install = '/toolkit/start/install/';
const light = 'rgb(246, 242, 255)';
const dark = 'rgb(22, 10, 46)';

test.describe('a command', () => {
  test('is copied, and the button says so', async ({ context, page }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.goto(install);
    const step = page.getByRole('listitem').filter({ hasText: '/plugin marketplace add' });
    await step.getByRole('button', { name: 'Copy the command of step 1', exact: true }).click();
    await expect(step.getByRole('button', { name: 'Copied' })).toBeVisible();
    await expect(page.getByRole('status')).toHaveText('Copied');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
      '/plugin marketplace add robertgontarski/toolkit',
    );
    await expect(step.getByRole('button', { name: 'Copy the command of step 1', exact: true })).toBeVisible();
  });

  test('is selected when the browser refuses to copy', async ({ page }) => {
    await page.addInitScript(() => {
      navigator.clipboard.writeText = () => Promise.reject(new DOMException('no', 'NotAllowedError'));
    });
    await page.goto(install);
    await page.getByRole('button', { name: 'Copy the command of step 2', exact: true }).click();
    await expect(page.getByRole('status')).toHaveText('Copying was refused. The command is selected.');
    await expect(page.getByRole('button', { name: 'Copied' })).toHaveCount(0);
    expect(await page.evaluate(() => getSelection()?.toString())).toBe('/plugin install toolkit@robertgontarski');
  });
});

test('the theme button changes the theme, and the choice survives a reload', async ({ page }) => {
  await page.goto(install);
  const body = page.locator('body');
  await expect(body).toHaveCSS('background-color', light);
  await page.getByRole('button', { name: 'Switch to the dark theme' }).click();
  await expect(body).toHaveCSS('background-color', dark);
  await page.reload();
  await expect(body).toHaveCSS('background-color', dark);
  await page.getByRole('button', { name: 'Switch to the light theme' }).click();
  await expect(body).toHaveCSS('background-color', light);
  await page.reload();
  await expect(body).toHaveCSS('background-color', light);
});

/** Presses Tab until the element has the focus, so the test also fails when the keyboard cannot reach it. */
async function tabTo(page: Page, name: string, role: 'button' | 'link' | 'summary') {
  const target = (role === 'summary' ? page.locator('summary', { hasText: name }) : page.getByRole(role, { name })).first();
  await expect(target).toBeVisible();
  for (let presses = 0; presses < 40; presses++) {
    await page.keyboard.press('Tab');
    if (await target.evaluate((element) => element === document.activeElement)) return target;
  }
  throw new Error(`Tab does not reach ${role} "${name}"`);
}

test('the header menu opens and closes by keyboard on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(install);
  const menu = page.getByRole('navigation', { name: 'Main, small screens' });
  await expect(menu).toBeHidden();
  const summary = await tabTo(page, 'Menu', 'summary');
  await page.keyboard.press('Enter');
  await expect(menu.getByRole('link', { name: 'Docs' })).toBeVisible();
  await page.keyboard.press('Enter');
  await expect(menu).toBeHidden();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  await expect(menu.getByRole('link', { name: 'Docs' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await expect(summary).toBeFocused();
});

test('search finds the page Install below /toolkit/', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.getByRole('dialog').getByRole('textbox').fill('install');
  // The page itself comes before its sections.
  const hit = page.getByRole('dialog').getByRole('link', { name: 'Install', exact: true }).first();
  await expect(hit).toHaveAttribute('href', /^\/toolkit\/start\/install\//);
  await hit.click();
  await expect(page).toHaveURL(/\/toolkit\/start\/install\/$/);
});

test('the skip link puts the focus into the content', async ({ page }) => {
  await page.goto(install);
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to the content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeFocused();
});

test('the fonts load, and nothing comes from another server', async ({ page }) => {
  const others: string[] = [];
  page.on('request', (request) => {
    if (new URL(request.url()).host !== 'localhost:4329') others.push(request.url());
  });
  await page.goto(install, { waitUntil: 'networkidle' });
  expect(others).toEqual([]);
  const fonts = await page.evaluate(() =>
    [...document.fonts].filter(({ status }) => status === 'loaded').map(({ family }) => family),
  );
  for (const name of ['Schibsted Grotesk', 'JetBrains Mono']) {
    expect(fonts).toContainEqual(expect.stringMatching(new RegExp(`^"?${name}(?!.*fallback)`)));
  }
});

test.describe('without JavaScript at 320 px', () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 320, height: 640 } });

  // Playwright's own functions still run in the page, only the scripts of the site do not.
  test('the header menu opens by keyboard, and its link leads to the page', async ({ page }) => {
    await page.goto('/toolkit/');
    await tabTo(page, 'Menu', 'summary');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('navigation', { name: 'Main, small screens' })).toBeVisible();
    await tabTo(page, 'Docs', 'link');
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(install);
    await expect(page.getByRole('heading', { level: 1, name: 'Install' })).toBeVisible();
  });

  test('the sidebar opens by keyboard, and its link leads to the page', async ({ page }) => {
    await page.goto(`${install}#updating-and-removing`);
    const sidebar = page.getByRole('navigation', { name: 'Documentation' });
    const link = sidebar.getByRole('link', { name: 'Install' });
    await expect(link).toBeHidden();
    await tabTo(page, 'All pages', 'button');
    await page.keyboard.press('Enter');
    await expect(link).toBeVisible();
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    await expect(link).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(install);
  });
});
