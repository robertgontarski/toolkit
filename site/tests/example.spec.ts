import { AxeBuilder } from '@axe-core/playwright';
import { expect, type Locator, type Page, test } from '@playwright/test';

const example = '/toolkit/start/example/';

/** Every step in its order: who speaks, the skill it belongs to and what it says. */
const steps = [
  ['You', 'plan', '/toolkit:plan One client can slow the API down for everyone.'],
  ['Claude asks you', 'plan', 'How many requests per minute may one IP send?'],
  ['Claude asks you', 'plan', 'Approve and plan it (Recommended)'],
  ['Result', 'plan', 'Two independent reviewers read the plan.'],
  ['You', 'develop', '/toolkit:develop docs/plans/rate-limit.md'],
  ['Claude asks you', 'develop', 'Yes, with step 1 (Recommended)'],
  ['Result', 'develop', '101 real requests sent: the last one gets 429.'],
  ['Result', 'develop', 'An independent reviewer judges the work: approve.'],
  ['You', 'submit', '/toolkit:submit'],
  ['Claude asks you', 'submit', 'Commit these 3 files on feature/rate-limit?'],
  ['Claude asks you', 'submit', 'Push 1 commit to origin/feature/rate-limit?'],
  ['Claude asks you', 'submit', 'Create this pull request into main?'],
] as const;
const last = steps.length;

const button = (page: Page, name: string) => page.getByRole('main').getByRole('button', { name, exact: true });
const step = (page: Page, n: number) => page.locator(`#step-${n}`);
const shown = (page: Page) => page.locator('[id^="step-"]').filter({ visible: true });
const status = (page: Page) => page.getByRole('main').getByRole('status');
const cards = (page: Page) => page.getByRole('navigation', { name: 'Previous and next page' });
const place = (element: Locator) =>
  element.evaluate((each) => {
    const { x, y } = each.getBoundingClientRect();
    return { x: Math.round(x), y: Math.round(y) };
  });
const twoFrames = (page: Page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));

/** This step shows and no other, and the status, the path and the ends of the row agree with it. */
async function expectStep(page: Page, n: number) {
  const [who, skill, text] = steps[n - 1] ?? [];
  if (!text) throw new Error(`no step ${n}`);
  await expect(status(page)).toHaveText(`Step ${n} of ${last}: ${who}`);
  await expect(shown(page)).toHaveCount(1);
  await expect(step(page, n)).toBeVisible();
  await expect(step(page, n)).toContainText(text);
  await expect(page.getByRole('main').locator('[aria-current="step"]')).toHaveText(`/toolkit:${skill}`);
  await expect(button(page, 'Previous')).toHaveAttribute('aria-disabled', String(n === 1));
  await expect(button(page, 'Next')).toHaveAttribute('aria-disabled', String(n === last));
  await expect(cards(page)).toBeVisible({ visible: n === last });
}

test('the sidebar leads to the page between the path and the choice, and it says what it is', async ({ page }) => {
  await page.goto('/toolkit/start/path/');
  const links = page.getByRole('navigation', { name: 'Documentation' }).getByRole('link');
  const names = await links.allTextContents();
  const at = names.findIndex((name) => name.trim() === 'An example session');
  expect(names.slice(at - 1, at + 2).map((name) => name.trim())).toEqual([
    'From task to pull request',
    'An example session',
    'Which skill do I need?',
  ]);
  await links.nth(at).click();
  await expect(page).toHaveURL(example);
  await expect(page.getByRole('main')).toContainText('written by hand and shortened');
});

test('Next and Previous move one step, keep the focus and end at the first and the last step', async ({ page }) => {
  await page.goto(example);
  await expectStep(page, 1);
  // It takes the click and does nothing, so that it keeps the focus. Playwright would wait until it is enabled.
  await button(page, 'Previous').click({ force: true });
  await expectStep(page, 1);
  for (let n = 2; n <= last; n++) {
    await button(page, 'Next').click();
    await expectStep(page, n);
    await expect(button(page, 'Next')).toBeFocused();
    await expect(page).toHaveURL(`${example}#step-${n}`);
  }
  await button(page, 'Next').click({ force: true });
  await expectStep(page, last);
  await expect(button(page, 'Next')).toBeFocused();
  for (let n = last - 1; n >= 1; n--) {
    await button(page, 'Previous').click();
    await expectStep(page, n);
    await expect(button(page, 'Previous')).toBeFocused();
  }
});

test('the whole session works by keyboard alone', async ({ page }) => {
  await page.goto(example);
  await button(page, 'Next').focus();
  for (let n = 2; n <= last; n++) {
    await page.keyboard.press(n % 2 ? 'Enter' : 'Space');
    await expectStep(page, n);
    await expect(button(page, 'Next')).toBeFocused();
  }
  await page.keyboard.press('Tab');
  await expect(button(page, 'Show all')).toBeFocused();
  await page.keyboard.press('Space');
  await expect(shown(page)).toHaveCount(last);
  await expect(button(page, 'Show all')).toBeFocused();
});

test('"Show all" shows every step, and one step again after it', async ({ page }) => {
  await page.goto(`${example}#step-6`);
  await expectStep(page, 6);
  await button(page, 'Show all').click();
  await expect(button(page, 'Show all')).toHaveAttribute('aria-pressed', 'true');
  await expect(shown(page)).toHaveCount(last);
  for (const [i, [, , text]] of steps.entries()) await expect(shown(page).nth(i)).toContainText(text);
  await expect(step(page, 6)).toBeInViewport();
  await expect(cards(page)).toBeVisible();
  await expect(button(page, 'Next')).toBeHidden();
  // The path goes along with the reader.
  await cards(page).scrollIntoViewIfNeeded();
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
  await expect(page.getByRole('main').locator('[aria-current="step"]')).toHaveText('/toolkit:submit');
  await button(page, 'Show all').click();
  await expect(button(page, 'Show all')).toHaveAttribute('aria-pressed', 'false');
  await expectStep(page, last);
});

test('nothing changes during three seconds without input', async ({ page }) => {
  await page.clock.install();
  await page.goto(`${example}#step-2`);
  await expectStep(page, 2);
  await page.evaluate(() => {
    const seen: string[] = [];
    Object.assign(window, { seen });
    const watch = { subtree: true, childList: true, attributes: true, characterData: true };
    new MutationObserver((all) => seen.push(...all.map(({ type }) => type))).observe(document.body, watch);
    for (const event of ['scroll', 'transitionrun', 'animationstart']) addEventListener(event, () => seen.push(event), true);
  });
  // Runs every timer and every frame of these seconds.
  await page.clock.runFor(3000);
  expect(await page.evaluate(() => (window as unknown as { seen: string[] }).seen)).toEqual([]);
  expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
  await expectStep(page, 2);
});

for (const [width, height] of [
  [1440, 900],
  [1440, 700],
  [390, 844],
] as const) {
  test(`an address with a step opens it at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(`${example}#step-10`);
    await expectStep(page, 10);
    await expect(step(page, 10).getByRole('heading', { level: 2 })).toBeInViewport({ ratio: 1 });
    await page.evaluate(() => {
      location.hash = 'step-3';
    });
    await expectStep(page, 3);
    await expect(step(page, 3).getByRole('heading', { level: 2 })).toBeInViewport({ ratio: 1 });
  });
}

test('an address without such a step opens the first one', async ({ page }) => {
  await page.goto(`${example}#step-13`);
  await expectStep(page, 1);
});

test('the commands on the path open their first step', async ({ page }) => {
  await page.goto(example);
  const path = page.getByRole('navigation', { name: 'The four commands' });
  for (const [skill, n] of [
    ['submit', 9],
    ['develop', 5],
    ['plan', 1],
  ] as const) {
    await path.getByRole('link', { name: `/toolkit:${skill}` }).click();
    await expectStep(page, n);
  }
  // This session goes without a review by the panel, so there is nothing to open.
  await expect(path).toContainText('/toolkit:pr-review');
  await expect(path.getByRole('link')).toHaveCount(3);
});

for (const [width, height, fixed] of [
  [1440, 900, false],
  [1152, 900, false],
  [1440, 899, true],
  [1440, 700, true],
  [1151, 1000, true],
  [768, 1024, true],
  [390, 844, true],
  [320, 640, true],
] as const) {
  test(`Next stays under the pointer at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(example);
    const next = button(page, 'Next');
    await expect(next).toBeInViewport({ ratio: 1 });
    const before = await place(next);
    for (let n = 2; n <= last; n++) {
      await next.click();
      await expectStep(page, n);
      expect(await place(next), `step ${n}`).toEqual(before);
    }
    for (let n = last - 1; n >= 1; n--) {
      await button(page, 'Previous').click();
      await expectStep(page, n);
      expect(await place(next), `back at step ${n}`).toEqual(before);
    }
    // Fixed at the bottom, the row stays there also at the end of the page.
    await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
    if (fixed) expect(await place(next)).toEqual(before);
    const end = await page.locator('.foot').boundingBox();
    const row = await next.boundingBox();
    if (fixed) expect((end?.y ?? NaN) + (end?.height ?? NaN)).toBeLessThanOrEqual(row?.y ?? NaN);
  });
}

test('Next stays under the pointer when the reader has scrolled', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${example}#step-6`);
  await expectStep(page, 6);
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
  const next = button(page, 'Next');
  const before = await place(next);
  // The pointer rests on one point. A click by Playwright on the button would scroll the page itself.
  await page.mouse.move(before.x + 9, before.y + 9);
  for (let n = 7; n <= last; n++) {
    await page.mouse.down();
    await page.mouse.up();
    await expectStep(page, n);
    expect(await place(next), `step ${n}`).toEqual(before);
    await expect(step(page, n).getByRole('heading', { level: 2 })).toBeInViewport({ ratio: 1 });
  }
});

test('the question about the commit is the one of the start page, with the chosen answer marked', async ({ page }) => {
  const words = (dialog: Locator) =>
    dialog.evaluate((each) => ({
      question: each.querySelector('.question')?.textContent,
      message: each.querySelector('.message')?.textContent,
      labels: [...each.querySelectorAll('dt')].map((label) => label.textContent?.trim()),
      facts: [...each.querySelectorAll('.part li')].map((line) => line.textContent?.trim()),
      options: [...each.querySelectorAll('.option')].map((option) => option.textContent?.trim().replace(', chosen', '')),
    }));
  await page.goto('/toolkit/');
  const asked = await words(page.locator('.dialog'));
  expect(asked.facts).toContain('Secrets: none found');
  await page.goto(`${example}#step-10`);
  expect(await words(step(page, 10).locator('.dialog'))).toEqual(asked);
  const options = step(page, 10).getByRole('list', { name: 'Answers' }).getByRole('listitem');
  await expect(options).toHaveText([
    /^Commit it \(Recommended\)\s*, chosen$/,
    'Change the message or the files',
    'Leave it uncommitted',
    'Talk it through',
  ]);
  // A picture of dialogs: nothing here waits for an answer.
  await expect(page.locator('main :is([role="dialog"], dialog, input)')).toHaveCount(0);
});

test('every question of the session has one chosen answer', async ({ page }) => {
  await page.goto(example);
  await button(page, 'Show all').click();
  const lists = page.getByRole('list', { name: 'Answers' });
  await expect(lists).toHaveCount(9);
  for (const list of await lists.all()) await expect(list.getByText(', chosen')).toHaveCount(1);
});

for (const colorScheme of ['light', 'dark'] as const) {
  test(`all steps together have no axe violation, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' });
    await page.goto(example);
    await button(page, 'Show all').click();
    await expect(shown(page)).toHaveCount(last);
    const { violations } = await new AxeBuilder({ page }).include('main').analyze();
    expect(violations.map(({ id, nodes }) => ({ id, on: nodes.map(({ html }) => html) }))).toEqual([]);
  });
}

test('the chosen answer can be seen in forced colours', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  await page.goto(`${example}#step-10`);
  const dots = await step(page, 10)
    .locator('.radio')
    .evaluateAll((all) =>
      all.map((each) => ({
        dot: getComputedStyle(each, '::before').backgroundColor,
        ground: getComputedStyle(each).backgroundColor,
      })),
    );
  expect(dots).toHaveLength(4);
  const transparent = /^rgba.*, 0\)$/;
  expect(dots[0]?.dot).not.toMatch(transparent);
  expect(dots[0]?.dot).not.toBe(dots[0]?.ground);
  for (const { dot } of dots.slice(1)) expect(dot).toMatch(transparent);
});

test('a click moves the step and the cube, the keyboard and an address do not', async ({ page }) => {
  await page.addInitScript(() => {
    const seen: string[] = [];
    Object.assign(window, { moved: seen });
    addEventListener(
      'transitionrun',
      ({ target, propertyName }) => {
        if (target instanceof Element && target.matches('.step, .marker')) seen.push(propertyName);
      },
      true,
    );
  });
  const moved = () => page.evaluate(() => (window as unknown as { moved: string[] }).moved);
  await page.goto(`${example}#step-3`);
  await expectStep(page, 3);
  await button(page, 'Next').focus();
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');
  await expectStep(page, 5);
  await twoFrames(page);
  expect(await moved()).toEqual([]);
  await button(page, 'Previous').click();
  await expect.poll(moved).toEqual(expect.arrayContaining(['opacity', 'transform']));

  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/toolkit/');
  await page.goto(example);
  await button(page, 'Next').click();
  await expectStep(page, 2);
  await twoFrames(page);
  expect(await moved()).not.toContain('transform');
});

for (const width of [1440, 390, 320]) {
  test.describe(`without JavaScript at ${width} px`, () => {
    test.use({ javaScriptEnabled: false, viewport: { width, height: 844 } });

    test('all steps can be read in order, without dead buttons', async ({ page }) => {
      await page.goto(example);
      await expect(shown(page)).toHaveCount(last);
      let end = 0;
      for (const [i, [, , text]] of steps.entries()) {
        await expect(shown(page).nth(i)).toContainText(text);
        const box = await shown(page).nth(i).boundingBox();
        expect(box?.y, `step ${i + 1}`).toBeGreaterThanOrEqual(end);
        end = (box?.y ?? NaN) + (box?.height ?? NaN);
      }
      await expect(page.getByRole('main').getByRole('button')).toHaveCount(0);
      await expect(page.getByRole('main').getByRole('status')).toHaveCount(0);
      await expect(cards(page)).toBeVisible();
      const path = page.getByRole('navigation', { name: 'The four commands' });
      await path.getByRole('link', { name: '/toolkit:submit' }).click();
      await expect(step(page, 9)).toBeInViewport();
    });
  });
}
