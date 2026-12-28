import { readFileSync } from 'node:fs';
import { AxeBuilder } from '@axe-core/playwright';
import { expect, type Page, test } from '@playwright/test';

const long = '/toolkit/changelog/'; // a long page with contents, and more of them than a low window holds
const waving = ['arm', 'eye', 'eye']; // one drawing, so one arm

test.use({ viewport: { width: 1440, height: 900 } });

const link = (page: Page) => page.locator('.to-top');

/** What the CSS animations of the page move. */
const moving = (page: Page) =>
  page.evaluate(() =>
    document
      .getAnimations()
      .filter((each) => each instanceof CSSAnimation)
      .map((each) => (each.effect as KeyframeEffect).target?.getAttribute('class')?.split(' ')[0] ?? '')
      .sort(),
  );

/** The mascot has made its movement and stands. */
async function still(page: Page) {
  await expect.poll(() => moving(page), { timeout: 5000 }).toEqual([]);
  await expect(link(page)).not.toHaveAttribute('data-moving');
}

const scrollPage = (page: Page, to: number) => page.evaluate((y) => scrollTo(0, y), to);
const scrolled = (page: Page) => page.evaluate(() => scrollY);

async function appear(page: Page) {
  await scrollPage(page, 800);
  await expect(link(page)).toBeVisible();
  await expect(link(page)).toHaveCSS('opacity', '1');
}

async function box(page: Page, selector: string) {
  const found = await page.locator(selector).boundingBox();
  if (!found) throw new Error(`${selector} has no place`);
  return { ...found, right: found.x + found.width, bottom: found.y + found.height };
}

/** Whether Tab from the last entry of the contents, which stands before the link in the page, reaches the link. */
async function tabReachesIt(page: Page) {
  await page.locator('.right-sidebar-panel starlight-toc a').last().focus();
  await page.keyboard.press('Tab');
  return page.evaluate(() => document.activeElement?.matches('.to-top') ?? false);
}

test('at the start of a page it is not there, neither to see nor for Tab', async ({ page }) => {
  await page.goto(long);
  await expect(link(page)).toHaveCount(1);
  await expect(link(page)).toBeHidden();
  expect(await tabReachesIt(page)).toBe(false);
});

test('it comes below 300 px and goes at 300 px', async ({ page }) => {
  await page.goto(long);
  await scrollPage(page, 301);
  await expect(link(page)).toBeVisible();
  await scrollPage(page, 300);
  await expect(link(page)).toBeHidden();
});

test('a page opened further down shows it', async ({ page }) => {
  await page.goto(`${long}#0.10.0`);
  expect(await scrolled(page)).toBeGreaterThan(300);
  await expect(link(page)).toBeVisible();
});

test('it stands in the lower right corner with its name, beside the text and not on it', async ({ page }) => {
  await page.goto(long);
  await appear(page);
  await expect(page.getByRole('link', { name: 'Back to top', exact: true })).toBeVisible();
  await expect(link(page)).toHaveText('Back to top');
  const [own, drawing, column, text] = await Promise.all(
    ['.to-top', '.to-top svg', '.right-sidebar', '.main-pane'].map((selector) => box(page, selector)),
  );
  expect(drawing!.width).toBeCloseTo(120, 0);
  expect(own!.right).toBeCloseTo(column!.right, 0);
  expect(own!.x).toBeGreaterThan(720);
  expect(own!.x).toBeGreaterThanOrEqual(text!.right);
  expect(900 - own!.bottom).toBeGreaterThanOrEqual(0);
  expect(900 - own!.bottom).toBeLessThanOrEqual(32);

  // also at the very end of the page, beside the footer
  await scrollPage(page, 1_000_000);
  const end = await box(page, '.to-top');
  expect(end.bottom).toBeLessThanOrEqual(900);
  expect(end.x).toBeGreaterThanOrEqual((await box(page, '.main-pane')).right);
});

test('it is the whole mascot of the banner', async ({ page }) => {
  await page.goto(long);
  await appear(page);
  await still(page);
  const markup = await page.locator('.to-top svg').evaluate((svg) => svg.outerHTML);
  const banner = readFileSync(new URL('../../assets/mascot.svg', import.meta.url), 'utf8').replace(
    /<svg[^>]*>/,
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-44 5 814 715">',
  );
  const alone = async (drawing: string) => {
    const sized = drawing.replace('<svg', '<svg style="display: block; width: 480px"');
    await page.setContent(`<body style="margin: 0; background: #fff">${sized}</body>`);
    return page.screenshot({ clip: { x: 0, y: 0, width: 480, height: 422 } });
  };
  // every part of it and their order, from the boots to the wrench
  expect((await alone(markup)).equals(await alone(banner))).toBe(true);
});

test('it is reached with Tab when it is there', async ({ page }) => {
  await page.goto(long);
  await appear(page);
  expect(await tabReachesIt(page)).toBe(true);
});

test('each time it comes it blinks and waves for less than 3 s, and the mouse repeats it', async ({ page }) => {
  await page.goto(long);
  expect(await moving(page)).toEqual([]);
  await appear(page);
  expect(await moving(page)).toEqual(waving);
  const ends = await page.evaluate(() =>
    document
      .getAnimations()
      .filter((each) => each instanceof CSSAnimation)
      .map((each) => Number(each.effect?.getComputedTiming().endTime)),
  );
  for (const end of ends) expect(end).toBeLessThanOrEqual(3000);
  await still(page);

  await page.locator('.to-top svg').hover();
  // read once: an assertion that retries would wait until a movement is over
  expect(await moving(page)).toEqual(waving);
  await still(page);

  await page.mouse.move(0, 0);
  await scrollPage(page, 0);
  await expect(link(page)).toBeHidden();
  await appear(page);
  expect(await moving(page)).toEqual(waving);
});

for (const colorScheme of ['light', 'dark'] as const) {
  test(`neither the key nor the outline is cut while it moves, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto(long);
    await appear(page);
    expect(await moving(page)).toEqual(waving);
    await page.evaluate(() => {
      for (const each of document.getAnimations()) if (each instanceof CSSAnimation) each.pause();
    });
    const drawing = await box(page, '.to-top svg');
    const clip = { x: drawing.x - 12, y: drawing.y - 12, width: drawing.width + 24, height: drawing.height + 24 };
    /** The picture around the drawing as the site draws it, or with a style of the test on top. */
    const look = async (content?: string) => {
      const style = content ? await page.addStyleTag({ content }) : undefined;
      const picture = await page.screenshot({ clip });
      await style?.evaluate((each) => (each as Element).remove());
      return picture;
    };
    let atTheEdge = 0;
    for (let time = 0; time < 2400; time += 200) {
      await page.evaluate((now) => {
        for (const each of document.getAnimations()) if (each instanceof CSSAnimation) each.currentTime = now;
      }, time);
      const seen = await look();
      const free = await look('*:has(.to-top), .to-top, .to-top * { overflow: visible !important; clip-path: none !important }');
      expect(seen.equals(free), `cut at ${time} ms`).toBe(true);
      // the key at the edge of its frame, cut on purpose
      if (!seen.equals(await look('.to-top svg { clip-path: inset(0 4px) !important }'))) atTheEdge++;
    }
    // or the pictures could not show a cut
    expect(atTheEdge).toBeGreaterThan(0);
  });

  test(`has its light outline in the dark theme only, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto(long);
    await appear(page);
    const filter = await page.locator('.to-top svg').evaluate((each) => getComputedStyle(each).filter);
    if (colorScheme === 'dark') expect(filter).toContain('drop-shadow(rgb(196, 161, 255) 2px 0px 0px)');
    else expect(filter).toBe('none');
  });

  test(`has no axe violation while it is there, ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto(long);
    await appear(page);
    // Starlight names its search button "Search" and shows the keys next to it.
    const nameRule = 'label-content-name-mismatch';
    const all = await new AxeBuilder({ page }).disableRules(nameRule).analyze();
    const own = await new AxeBuilder({ page }).withRules(nameRule).include('.to-top').analyze();
    expect([...all.violations, ...own.violations].map(({ id }) => id)).toEqual([]);
  });
}

for (const way of ['a click', 'Enter'] as const) {
  test(`${way} leads to the start of the page, and the mascot goes`, async ({ page }) => {
    await page.goto(long);
    await appear(page);
    if (way === 'Enter') await link(page).press('Enter');
    else await link(page).click();
    await expect.poll(() => scrolled(page)).toBe(0);
    await expect(page.locator('h1#_top')).toBeFocused();
    await expect(link(page)).toBeHidden();
  });
}

test('long contents scroll above the mascot and do not go below it', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 620 });
  await page.goto(long);
  const panel = page.locator('.right-sidebar-panel');
  const before = await box(page, '.right-sidebar-panel');
  await appear(page);
  const after = await box(page, '.right-sidebar-panel');
  expect(after.height, 'the contents do not jump when the mascot comes').toBe(before.height);

  const [inside, all] = await panel.evaluate((each) => [each.clientHeight, each.scrollHeight]);
  expect(all).toBeGreaterThan(inside!);
  expect(after.bottom).toBeLessThanOrEqual((await box(page, '.to-top')).y + 0.5);

  await panel.evaluate((each) => (each.scrollTop = each.scrollHeight));
  const last = panel.locator('starlight-toc a').last();
  const reached = await last.evaluate((each) => {
    const { x, y, width, height, bottom } = each.getBoundingClientRect();
    return { bottom, onTop: each.contains(document.elementFromPoint(x + width / 2, y + height / 2)) };
  });
  expect(reached.onTop).toBe(true);
  expect(reached.bottom).toBeLessThanOrEqual(after.bottom + 1); // a scroll position is a whole number of pixels
});

test('in a window too low for the mascot the contents still scroll to their end', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto(long);
  const last = page.locator('.right-sidebar-panel starlight-toc a').last();
  await expect(last).not.toBeInViewport();
  await page.locator('.right-sidebar-panel').hover();
  await page.mouse.wheel(0, 5000);
  await expect(last).toBeInViewport({ ratio: 0.9 });
});

test('it needs a window 1152 px wide and 600 px high', async ({ page }) => {
  await page.setViewportSize({ width: 1152, height: 600 });
  await page.goto(long);
  await appear(page);
  await page.setViewportSize({ width: 1151, height: 600 });
  await expect(link(page)).toBeHidden();
  await page.setViewportSize({ width: 1152, height: 600 });
  await expect(link(page)).toBeVisible();
  await page.setViewportSize({ width: 1152, height: 599 });
  await expect(link(page)).toBeHidden();
  expect(await scrolled(page), 'still far enough down').toBeGreaterThan(300);
});

for (const address of ['/toolkit/start/example/', '/toolkit/']) {
  test(`a page without contents has none: ${address}`, async ({ page }) => {
    await page.goto(address);
    await expect(page.locator('h1')).toBeVisible();
    await expect(link(page)).toHaveCount(0);
  });
}

test.describe('with reduced motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('the mascot stands, also under the mouse, and still leads to the start', async ({ page }) => {
    await page.goto(long);
    await appear(page);
    await expect(page.locator('.to-top .arm')).toHaveCount(1);
    expect(await moving(page)).toEqual([]);
    await page.locator('.to-top svg').hover();
    expect(await moving(page)).toEqual([]);
    await link(page).click();
    await expect.poll(() => scrolled(page)).toBe(0);
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('it is there from the start, stands and works', async ({ page }) => {
    await page.goto(long);
    await expect(link(page)).toBeVisible();
    expect(await scrolled(page)).toBe(0);
    expect(await moving(page)).toEqual([]);

    await page.goto(`${long}#0.10.0`);
    expect(await scrolled(page)).toBeGreaterThan(300);
    await link(page).click();
    await expect.poll(() => scrolled(page)).toBe(0);
  });
});
