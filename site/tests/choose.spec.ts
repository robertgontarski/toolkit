import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

const choose = '/toolkit/start/choose/';

/** Every choice in its order: the anchor, the question and the skill that does it. A typo needs none. */
const choices = [
  ['build', 'Build, fix or change something', 'develop'],
  ['plan', 'Agree on the goal and the steps first', 'plan'],
  ['discover', 'Think through an unclear need', 'discover'],
  ['decide', 'Choose between options', 'decide'],
  ['explain', 'Understand a part of the code', 'explain'],
  ['tests', 'Add tests', 'write-tests'],
  ['review', 'Know whether it can be merged', 'pr-review'],
  ['tour', 'Understand my change before the pull request', 'tour'],
  ['submit', 'Commit, push or open a pull request', 'submit'],
  ['recap', 'Leave a long conversation', 'recap'],
  ['agents', 'Set up AGENTS.md or CLAUDE.md', 'agents-md'],
  ['doctor', 'Find out why something does not work', 'doctor'],
  ['typo', 'Fix a typo', undefined],
] as const;
const everything = 'Show everything';

/** The frontmatter of a skill, which is what Claude Code shows its users. A skill that does not exist throws. */
function hintOf(skill: string) {
  const file = readFileSync(new URL(`../../plugins/toolkit/skills/${skill}/SKILL.md`, import.meta.url), 'utf8');
  const [, front = ''] = file.split(/^---$/m);
  expect(front).toMatch(new RegExp(`^name: ${skill}$`, 'm'));
  expect(front).not.toMatch(/^user-invocable: false$/m);
  return /^argument-hint: "?(.+?)"?$/m.exec(front)?.[1] ?? '';
}

const question = (page: Page, name: string) => page.getByRole('radio', { name, exact: true });
const line = (page: Page, name: string) => page.locator('label.choice', { hasText: name });
const answers = (page: Page) => page.locator('.answer').filter({ visible: true });
const top = (element: Locator) => element.evaluate((each) => each.getBoundingClientRect().top);
/** A turned window tells the page with a frame that it draws. Without the wait, what has to stay is read too early. */
const painted = (page: Page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));

/** Serves the page with this choice already checked, as a browser that restores the earlier one would have it. */
const restore = (page: Page, id: string) =>
  page.route(`**${choose}`, async (route) => {
    const response = await route.fetch();
    const body = (await response.text()).replace(`value="${id}"`, `value="${id}" checked`);
    await route.fulfill({ response, body });
  });

/** This answer shows its command as it is typed and what may follow it, and no other answer shows. */
async function expectAnswer(page: Page, [, name, skill]: (typeof choices)[number]) {
  await expect(question(page, name)).toBeChecked();
  await expect(answers(page)).toHaveCount(1);
  if (!skill) {
    await expect(answers(page)).toContainText('no command');
    await expect(answers(page)).not.toContainText('/toolkit:');
    return;
  }
  await expect(answers(page).locator('.plate code')).toHaveText(`/toolkit:${skill}`);
  await expect(answers(page).locator('.hint')).toHaveText(hintOf(skill) ? [hintOf(skill)] : []);
}

test('the header and the sidebar lead to the page', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('navigation', { name: 'Main', exact: true }).getByRole('link', { name: 'Which skill?' }).click();
  await expect(page).toHaveURL(choose);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Which skill do I need?');
  const sidebar = page.getByRole('navigation', { name: 'Documentation' });
  await expect(sidebar.getByRole('link', { name: 'Which skill do I need?' })).toHaveAttribute('aria-current', 'page');
});

test('each choice shows its command, and only that one', async ({ page }) => {
  await page.goto(choose);
  await expect(page.getByRole('radio')).toHaveCount(choices.length + 1);
  for (const choice of choices) {
    await line(page, choice[1]).click();
    await expectAnswer(page, choice);
  }
});

for (const width of [1440, 640]) {
  test(`a wide window starts with the first choice, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto(choose);
    await expectAnswer(page, choices[0]);
  });
}

test('at 639 px nothing is chosen at the start, as on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 639, height: 844 });
  await page.goto(choose);
  await expect(page.getByRole('radio', { checked: true })).toHaveCount(0);
  await expect(answers(page)).toHaveCount(0);
});

test('a choice that was restored before the script runs stays', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 844 });
  await restore(page, 'tests');
  await page.goto(choose);
  await expectAnswer(page, choices[5]);
});

test('"Show everything" is the first choice and shows all', async ({ page }) => {
  await page.goto(choose);
  await expect(page.getByRole('radio').first()).toHaveAccessibleName(everything);
  await line(page, everything).click();
  await expect(question(page, everything)).toBeChecked();
  await expect(answers(page)).toHaveCount(choices.length);
  await line(page, 'Add tests').click();
  await expect(answers(page)).toHaveCount(1);
  await line(page, everything).click();
  await expect(answers(page)).toHaveCount(choices.length);
});

test('an unclear need leads to discover, and known options to decide', async ({ page }) => {
  await page.goto(choose);
  await line(page, 'Think through an unclear need').click();
  await expectAnswer(page, choices[2]);
  await expect(answers(page).locator('.not code')).toHaveText(['/toolkit:decide']);
  await line(page, 'Choose between options').click();
  await expectAnswer(page, choices[3]);
});

test('every command named in an answer exists', async ({ page }) => {
  await page.goto(choose);
  await line(page, everything).click();
  const named = (await page.locator('main').innerText()).match(/\/toolkit:[a-z-]+/g) ?? [];
  expect(named).toContain('/toolkit:adr');
  for (const command of new Set(named)) hintOf(command.replace('/toolkit:', ''));
});

test('the ways of working have a row each, with their flags as they are typed', async ({ page }) => {
  await page.goto(choose);
  await expect(page.getByRole('table').getByRole('rowheader')).toHaveText([
    'In the conversation',
    'An agent for each step',
    '--loop',
    '--flow',
  ]);
});

test('a command is copied without what follows it', async ({ context, page }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(choose);
  await line(page, 'Add tests').click();
  await answers(page).getByRole('button', { name: /^Copy the command of/ }).click();
  await expect(answers(page).getByRole('button', { name: 'Copied' })).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('/toolkit:write-tests');
});

test('arrow keys choose', async ({ page }) => {
  await page.goto(choose);
  await question(page, everything).focus();
  for (const choice of choices) {
    await page.keyboard.press('ArrowDown');
    await expect(question(page, choice[1])).toBeFocused();
    await expect(line(page, choice[1])).toBeInViewport({ ratio: 0.95 });
    await expectAnswer(page, choice);
  }
  await page.keyboard.press('ArrowDown');
  await expect(answers(page)).toHaveCount(choices.length);
  await page.keyboard.press('ArrowUp');
  await expectAnswer(page, ['typo', 'Fix a typo', undefined]);
});

for (const [width, height] of [
  [1440, 600],
  [390, 700],
] as const) {
  test(`an address that names a choice opens it at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(`${choose}#review`);
    await expectAnswer(page, choices[6]);
    await expect(line(page, choices[6][1])).toBeInViewport({ ratio: 1 });
    await expect(answers(page).locator('.plate')).toBeInViewport({ ratio: 1 });
    await page.evaluate(() => {
      location.hash = 'doctor';
    });
    await expectAnswer(page, choices[11]);
    await expect(line(page, choices[11][1])).toBeInViewport({ ratio: 1 });
  });

  test(`the chosen line stays under the pointer, and its command is in view at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(choose);
    // Where there is room only one answer shows at the start, and then none above a line could shrink.
    if (width >= 640) await line(page, everything).click();
    // Lines so far down that the page can scroll as far as the answers above them shrink.
    for (const [, name] of [choices[10], choices[12], choices[9], choices[11]]) {
      const chosen = line(page, name);
      await chosen.evaluate((each) => each.scrollIntoView({ block: 'center', behavior: 'instant' }));
      const before = await top(chosen);
      await chosen.click();
      await expect(question(page, name)).toBeChecked();
      expect(Math.abs((await top(chosen)) - before), name).toBeLessThanOrEqual(1);
      await expect(answers(page).locator('.plate')).toBeInViewport({ ratio: 1 });
    }
  });
}

test('on a phone only the questions show at first, and an answer opens below its question', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(choose);
  for (const name of [everything, ...choices.map(([, each]) => each)]) await expect(line(page, name)).toBeVisible();
  await expect(answers(page)).toHaveCount(0);
  await expect(page.getByRole('radio', { checked: true })).toHaveCount(0);

  for (const choice of [choices[5], choices[0]]) {
    await line(page, choice[1]).click();
    await expectAnswer(page, choice);
    const [asked, answer] = await Promise.all([line(page, choice[1]).boundingBox(), answers(page).boundingBox()]);
    const end = (asked?.y ?? NaN) + (asked?.height ?? NaN);
    expect(answer?.y).toBeGreaterThanOrEqual(end);
    expect(answer?.y).toBeLessThan(end + 16);
  }
  await line(page, everything).click();
  await expect(answers(page)).toHaveCount(choices.length);
});

test('a phone that is turned shows the first answer until something is chosen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(choose);
  await expect(answers(page)).toHaveCount(0);
  await page.setViewportSize({ width: 844, height: 390 });
  await expectAnswer(page, choices[0]);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(answers(page)).toHaveCount(0);
  await expect(page.getByRole('radio', { checked: true })).toHaveCount(0);
  await line(page, 'Add tests').click();
  await page.setViewportSize({ width: 844, height: 390 });
  await expectAnswer(page, choices[5]);
});

test('a phone that is turned keeps the first answer that was clicked while already chosen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(choose);
  await page.setViewportSize({ width: 844, height: 390 });
  await expectAnswer(page, choices[0]);
  await line(page, choices[0][1]).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await painted(page);
  await expectAnswer(page, choices[0]);
});

test('the answer stands beside the questions where there is room, and the questions keep their place', async ({ page }) => {
  await page.goto(choose);
  await line(page, choices[0][1]).click();
  const place = () => line(page, choices[12][1]).evaluate((each) => each.getBoundingClientRect().top + scrollY);
  const before = await place();
  for (const [, name] of [choices[6], choices[11]]) {
    await line(page, name).click();
    const [asked, answer] = await Promise.all([line(page, name).boundingBox(), answers(page).boundingBox()]);
    expect(answer?.x).toBeGreaterThan((asked?.x ?? NaN) + (asked?.width ?? NaN));
    expect(await place(), name).toBe(before);
  }
});

test('nothing fades in by keyboard, and a click fades only the answer', async ({ page }) => {
  await page.addInitScript(() => {
    const seen: string[] = [];
    Object.assign(window, { faded: seen });
    addEventListener('transitionrun', ({ target, propertyName }) => {
      if (target instanceof Element && target.matches('.answer')) seen.push(propertyName);
    });
  });
  const faded = () => page.evaluate(() => (window as unknown as { faded: string[] }).faded);
  await page.goto(`${choose}#plan`);
  await expectAnswer(page, choices[1]);
  await question(page, choices[1][1]).focus();
  await page.keyboard.press('ArrowDown');
  await expectAnswer(page, choices[2]);
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
  expect(await faded()).toEqual([]);
  await line(page, choices[4][1]).click();
  await expect.poll(faded).toEqual(['opacity']);
});

test('the choice can be seen in forced colours', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  await page.goto(choose);
  await line(page, 'Add tests').click();
  const dot = (name: string) =>
    question(page, name).evaluate((each) => getComputedStyle(each, '::before').backgroundColor);
  const ground = await question(page, 'Fix a typo').evaluate((each) => getComputedStyle(each).backgroundColor);
  const transparent = /^rgba.*, 0\)$/;
  expect(await dot('Fix a typo')).toMatch(transparent);
  expect(await dot('Add tests')).not.toMatch(transparent);
  expect(await dot('Add tests')).not.toBe(ground);
});

for (const width of [1440, 390]) {
  test.describe(`without JavaScript at ${width} px`, () => {
    test.use({ javaScriptEnabled: false, viewport: { width, height: 844 } });

    test('every answer can be read, and a choice still works', async ({ page }) => {
      await page.goto(choose);
      await expect(answers(page)).toHaveCount(choices.length);
      for (const [i, [, , skill]] of choices.entries()) {
        await expect(answers(page).nth(i)).toContainText(skill ? `/toolkit:${skill}` : 'no command');
      }
      await question(page, choices[9][1]).check();
      await expectAnswer(page, choices[9]);
    });
  });
}

test.describe('the header', () => {
  /** The visible parts of the header with their places, as the reader sees them. */
  const parts = (page: Page) =>
    page.locator('.top > *').evaluateAll((all) =>
      all
        .filter((each) => each.checkVisibility())
        .map((each) => (each.querySelector(':scope > summary, :scope button') ?? each).getBoundingClientRect())
        .map(({ left, right, top, height, width }) => ({ left, right, middle: top + height / 2, height, width })),
    );

  for (const width of [320, 359, 360, 374, 375, 390, 899, 900, 1024, 1440]) {
    test(`fits in one row at ${width} px on a page without a sidebar`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/toolkit/');
      const found = await parts(page);
      expect(found).toHaveLength(4); // brand, search, theme, and the menu or the links
      const row = [...found].sort((a, b) => a.left - b.left);
      for (const [i, { left, right, middle, height, width: wide }] of row.entries()) {
        expect(middle).toBeCloseTo(row[0]?.middle ?? NaN, 0);
        expect(left).toBeGreaterThanOrEqual(row[i - 1]?.right ?? 0);
        expect(right).toBeLessThanOrEqual(width);
        expect(height).toBeGreaterThanOrEqual(44);
        expect(wide).toBeGreaterThanOrEqual(44);
      }
      if (width < 900) {
        // The same letters are a little wider on another system, where a row without room breaks.
        const gap = await page.locator('.top').evaluate((each) => parseFloat(getComputedStyle(each).columnGap));
        expect((row[1]?.left ?? 0) - (row[0]?.right ?? 0) - gap, 'room to spare').toBeGreaterThanOrEqual(8);
      }
      const brand = page.getByRole('banner').getByRole('link', { name: 'toolkit', exact: true });
      await expect(brand).toBeVisible();
      if (width < 900) {
        await page.locator('.menu > summary').click();
        const names = page.getByRole('navigation', { name: 'Main, small screens' }).getByRole('link');
        await expect(names).toHaveText(['Docs', 'Which skill?', 'What the hooks stop', 'GitHub']);
      } else {
        const links = page.getByRole('navigation', { name: 'Main', exact: true }).getByRole('link');
        await expect(links).toHaveText(['Docs', 'Which skill?', 'What the hooks stop', 'GitHub']);
        const heights = await links.evaluateAll((all) => all.map((each) => each.getBoundingClientRect().height));
        expect(new Set(heights)).toEqual(new Set([44])); // no name breaks into two lines
      }
    });
  }
});
