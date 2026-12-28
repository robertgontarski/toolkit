import { expect, type Page, test } from '@playwright/test';

const home = '/toolkit/';
const pathPage = '/toolkit/start/path/';

/** What the README says of the four skills. */
const steps = [
  {
    id: 'plan',
    get: /A plan in docs\/plans\/ with steps/,
    asks: ['open questions', 'the goal, before anything is planned', 'findings that are left', 'how to go on'],
  },
  {
    id: 'develop',
    get: /The change with its tests.+Never committed\./,
    asks: [
      'before the first edit',
      'the way of working',
      'the branch',
      'every decision on the way',
      'a check that stays red',
      'findings that are left',
    ],
  },
  {
    id: 'pr-review',
    get: /findings from four to six specialist reviewers/,
    asks: [
      'what to review, when that is open',
      'running foreign code',
      'the way to go on when you refuse its workflow',
      'how to go on',
      'the text of a comment',
    ],
  },
  {
    id: 'submit',
    get: /Commits, a pushed branch and a pull request\./,
    asks: ['the commit with its message', 'the push', 'the pull request with its text'],
  },
];

/** Every option of the question about a commit in plugins/toolkit/skills/submit, and what follows from it. */
const answers = [
  ['Commit it (Recommended)', /exactly this commit/],
  ['Change the message or the files', /asks again/],
  ['Leave it uncommitted', /Nothing happens/],
  ['Talk it through', /until you two agree/],
] as const;

const tab = (page: Page, id: string) => page.getByRole('tab', { name: `/toolkit:${id}`, exact: true });
const option = (page: Page, name: string) => page.getByRole('radio', { name, exact: true });
const twoFrames = (page: Page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));

/** This step is chosen, says what it gives and where it stops, and no other one shows. */
async function expectStep(page: Page, id: string) {
  const step = steps.find((each) => each.id === id);
  if (!step) throw new Error(`no step "${id}"`);
  await expect(tab(page, id)).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('tab', { selected: true })).toHaveCount(1);
  const panel = page.getByRole('tabpanel');
  await expect(panel).toHaveCount(1);
  await expect(panel).toHaveAccessibleName(`/toolkit:${id}`);
  await expect(panel).toContainText(step.get);
  await expect(panel.getByRole('listitem')).toHaveText(step.asks);
}

/** The only visible line below the options. */
async function expectOutcome(page: Page, text: RegExp) {
  const lines = page.locator('.outcome > p');
  await expect(lines.filter({ visible: true })).toHaveCount(1);
  await expect(lines.filter({ visible: true })).toHaveText(text);
}

test('the start page says what toolkit does and shows both commands and the question', async ({ page }) => {
  await page.goto(home);
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { level: 1 })).toHaveText('Claude Code plugins that ask before they commit');
  await expect(main).toContainText('Nothing is committed or pushed without your yes.');
  await expect(main.getByText('/plugin marketplace add robertgontarski/toolkit')).toBeVisible();
  await expect(main.getByText('/plugin install toolkit@robertgontarski')).toBeVisible();
  // A picture of the dialog: a screen reader must not take it for one that waits for an answer.
  const question = main.getByRole('group', { name: 'Commit these 3 files on feature/rate-limit?' });
  await expect(question).toBeVisible();
  // As the skill submit asks: the files, the tests among them, and what stays out.
  await expect(question.locator('.part li').first()).toHaveText('src/limit.js (new), src/server.js, test/limit.test.js (new)');
  await expect(question).toContainText('Stays out: docs/plans/rate-limit.md, only the plan');
  await expect(page.locator('main [role="dialog"], main dialog')).toHaveCount(0);
  await main.getByRole('link', { name: 'Install toolkit' }).click();
  await expect(page).toHaveURL('/toolkit/start/install/');
});

test('each command is copied', async ({ context, page }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(home);
  const buttons = page.getByRole('main').getByRole('button', { name: /^Copy the command of/ });
  await expect(buttons).toHaveCount(2);
  for (const [i, command] of [
    '/plugin marketplace add robertgontarski/toolkit',
    '/plugin install toolkit@robertgontarski',
  ].entries()) {
    const item = page.getByRole('main').getByRole('listitem').filter({ hasText: command });
    await item.getByRole('button').click();
    await expect(item.getByRole('button', { name: 'Copied' })).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText()), `command ${i + 1}`).toBe(command);
  }
});

test('each option changes the line below, and the question keeps its size', async ({ page }) => {
  await page.goto(home);
  const height = () => page.locator('.dialog').evaluate((each) => each.getBoundingClientRect().height);
  const before = await height();
  await expect(option(page, answers[0][0])).toBeChecked();
  await expectOutcome(page, answers[0][1]);

  for (const [name, outcome] of [...answers].reverse()) {
    await page.locator('.dialog label', { hasText: name }).click();
    await expect(option(page, name)).toBeChecked();
    await expectOutcome(page, outcome);
    expect(await height(), name).toBe(before);
  }

  await option(page, answers[0][0]).focus();
  for (const [name, outcome] of [...answers.slice(1), answers[0]]) {
    await page.keyboard.press('ArrowDown');
    await expect(option(page, name)).toBeFocused();
    await expect(option(page, name)).toBeChecked();
    await expectOutcome(page, outcome);
  }
});

for (const [width, height] of [
  [1440, 900],
  [1280, 800],
  [1024, 768],
  [390, 844],
] as const) {
  test(`the main action lies on the first screen at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(home);
    await expect(page.getByRole('main').getByRole('link', { name: 'Install toolkit' })).toBeInViewport({ ratio: 1 });
    // Beside the text the whole question fits too, below it on a phone it does not.
    if (width >= 960) await expect(page.locator('main .dialog')).toBeInViewport({ ratio: 1 });
    expect(await page.evaluate(() => scrollY)).toBe(0);
  });
}

test('the second action leads to the example session, and the main one stays on the first screen', async ({ page }) => {
  for (const [width, height] of [
    [1440, 900],
    [1280, 800],
    [1024, 768],
    [390, 844],
    [320, 640],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.goto(home);
    const actions = page.locator('main .actions').getByRole('link');
    await expect(actions).toHaveText(['Install toolkit', 'See a whole session']);
    if (width > 320) await expect(actions.first()).toBeInViewport({ ratio: 1 });
    const boxes = await actions.evaluateAll((all) => all.map((each) => each.getBoundingClientRect().height));
    for (const each of boxes) expect(each, `${width}`).toBe(52); // no label breaks into two lines
  }
  await page.getByRole('main').getByRole('link', { name: 'See a whole session' }).click();
  await expect(page).toHaveURL('/toolkit/start/example/');
});

for (const address of [home, pathPage]) {
  test.describe(`the path on ${address}`, () => {
    test('shows each step by click, and its height stays', async ({ page }) => {
      await page.goto(address);
      await expectStep(page, 'plan');
      const place = () =>
        page.evaluate(() => ({
          height: document.querySelector('.band')?.getBoundingClientRect().height,
          command: document.querySelector('.panel.is-on .plate')?.getBoundingClientRect().top,
        }));
      const before = await place();
      const scrolled = await page.evaluate(() => scrollY);
      for (const id of ['submit', 'develop', 'pr-review', 'plan']) {
        await tab(page, id).click();
        await expectStep(page, id);
        const by = (await page.evaluate(() => scrollY)) - scrolled;
        const { height, command = NaN } = await place();
        expect({ height, command: command + by }, id).toEqual(before);
      }
    });

    test('shows each step by arrow keys, Home and End', async ({ page }) => {
      await page.goto(address);
      await tab(page, 'plan').focus();
      for (const [key, id] of [
        ['ArrowRight', 'develop'],
        ['ArrowDown', 'pr-review'],
        ['ArrowRight', 'submit'],
        ['ArrowRight', 'plan'],
        ['ArrowLeft', 'submit'],
        ['ArrowUp', 'pr-review'],
        ['Home', 'plan'],
        ['End', 'submit'],
      ] as const) {
        await page.keyboard.press(key);
        await expect(tab(page, id)).toBeFocused();
        await expectStep(page, id);
      }
      // One stop for the whole list, then the panel.
      await page.keyboard.press('Tab');
      await expect(page.getByRole('tabpanel')).toBeFocused();
    });

    test('opens the step that the address names', async ({ page }) => {
      await page.goto(`${address}#develop`);
      await expectStep(page, 'develop');
      await expect(page.getByRole('tabpanel')).toBeInViewport();
      await expect(tab(page, 'develop')).toBeInViewport({ ratio: 1 });
      await page.evaluate(() => {
        location.hash = 'submit';
      });
      await expectStep(page, 'submit');
    });

    test('shows every stop of the path at 320 px', async ({ page }) => {
      await page.setViewportSize({ width: 320, height: 640 });
      await page.goto(address);
      const track = await page.locator('.track').boundingBox();
      const stops = await page.locator('.stops').evaluateAll((all) => all.map((each) => each.getBoundingClientRect().right));
      expect(stops).toHaveLength(steps.length);
      expect(Math.max(...stops)).toBeLessThanOrEqual((track?.x ?? 0) + (track?.width ?? 0) + 0.5);
    });

    test('has no id twice', async ({ page }) => {
      await page.goto(address);
      const ids = await page.locator('[id]').evaluateAll((all) => all.map(({ id }) => id));
      expect(ids.filter((id, i) => ids.indexOf(id) !== i)).toEqual([]);
    });

    test.describe('without JavaScript', () => {
      test.use({ javaScriptEnabled: false });

      test('shows all four steps below each other', async ({ page }) => {
        await page.goto(address);
        await expect(page.getByRole('tab')).toHaveCount(0);
        let end = 0;
        for (const { id, get, asks } of steps) {
          const step = page.locator(`#${id}`);
          await expect(step).toBeVisible();
          await expect(step).toContainText(`/toolkit:${id}`);
          await expect(step).toContainText(get);
          await expect(step.getByRole('listitem')).toHaveText(asks);
          const box = await step.boundingBox();
          expect(box?.y, id).toBeGreaterThanOrEqual(end);
          end = (box?.y ?? 0) + (box?.height ?? 0);
        }
      });
    });
  });
}

test('without JavaScript every answer says what follows', async ({ browser }) => {
  const page = await browser.newPage({ javaScriptEnabled: false });
  await page.goto(home);
  for (const [name, outcome] of answers) {
    await expect(page.locator('.outcome > p', { hasText: name.replace(' (Recommended)', '') })).toHaveText(outcome);
  }
  await page.close();
});

test('a quick series of clicks ends on the last step', async ({ page }) => {
  await page.goto(home);
  await page.evaluate(() => {
    const tabs = [...document.querySelectorAll<HTMLElement>('[role="tab"]')];
    for (const i of [1, 3, 0, 2, 3, 1, 2]) tabs[i]?.click();
  });
  await expectStep(page, 'pr-review');
  const [cube, stop] = await Promise.all(
    ['.marker', '#tab-pr-review'].map(async (selector) => {
      const element = page.locator(selector);
      await element.evaluate((each) => Promise.all(each.getAnimations().map(({ finished }) => finished)));
      return element.boundingBox();
    }),
  );
  expect(cube?.x).toBeCloseTo(stop?.x ?? NaN, 0);
});

test.describe('motion', () => {
  /** The properties that ran a transition inside the path since the page was opened. */
  const moved = (page: Page) => page.evaluate(() => (window as unknown as { moved: string[] }).moved);

  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      const seen: string[] = [];
      Object.assign(window, { moved: seen });
      addEventListener(
        'transitionrun',
        ({ target, propertyName }) => {
          if (target instanceof Element && target.closest('.band')) seen.push(propertyName);
        },
        true,
      );
    });
  });

  test('the cube and the panel move after a click, never by themselves', async ({ page }) => {
    await page.goto(`${home}#submit`);
    await expectStep(page, 'submit');
    await twoFrames(page);
    expect(await moved(page)).toEqual([]);
    await tab(page, 'develop').click();
    await expect.poll(() => moved(page)).toEqual(expect.arrayContaining(['transform', 'opacity']));
  });

  test('nothing moves by keyboard', async ({ page }) => {
    await page.goto(home);
    await tab(page, 'plan').focus();
    await page.keyboard.press('ArrowRight');
    await expectStep(page, 'develop');
    await twoFrames(page);
    expect(await moved(page)).toEqual([]);
  });

  test('nothing moves with reduced motion', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(home);
    await tab(page, 'submit').click();
    await expectStep(page, 'submit');
    await twoFrames(page);
    expect(await moved(page)).not.toContain('transform');
  });
});

test.describe('the hook rows of the start page', () => {
  const rows = [
    'reset-with-changes',
    'reset-clean',
    'commit',
    'push-force',
    'push',
    'compose-down-volumes',
    'compose-down',
    'terraform-apply',
    'rm-documents',
    'curl-bash',
  ];

  test('are ten, can be filtered, and lead to all of them', async ({ page }) => {
    await page.goto(home);
    const shown = page.locator('main details.row').filter({ visible: true });
    expect(await shown.evaluateAll((all) => all.map(({ id }) => id))).toEqual(rows);
    await option(page, 'Asks you').check();
    expect(await shown.evaluateAll((all) => all.map(({ id }) => id))).toEqual(['commit', 'push', 'terraform-apply']);
    await page.getByRole('main').getByRole('link', { name: /^See all \d+ answers$/ }).click();
    await expect(page).toHaveURL('/toolkit/hooks/explorer/');
  });

  test('open by their address and leave the path alone', async ({ page }) => {
    await page.goto(`${home}#push`);
    await expect(page.locator('#push')).toHaveAttribute('open');
    await expect(page.locator('#push summary')).toBeInViewport();
    await expectStep(page, 'plan');
  });

  for (const [width, height] of [
    [1440, 900],
    [390, 844],
  ] as const) {
    test(`stay put when their filter changes at ${width}x${height}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await page.goto(home);
      const filter = page.locator('.filter');
      const top = () => filter.evaluate((each) => each.getBoundingClientRect().top);
      for (const block of ['end', 'center', 'start'] as const) {
        await option(page, 'All').check();
        await filter.evaluate((each, at) => each.scrollIntoView({ block: at, behavior: 'instant' }), block);
        const before = await top();
        for (const name of ['Asks you', 'Refused', 'No objection', 'All']) {
          await page.locator('.filter label', { hasText: name }).click();
          await expect(option(page, name)).toBeChecked();
          await twoFrames(page);
          expect(Math.abs((await top()) - before), `${name}, ${block}`).toBeLessThanOrEqual(1);
        }
      }
    });
  }
});

test('the page of the path stands in the sidebar and names the four ways of working', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  await page.getByRole('navigation', { name: 'Documentation' }).getByRole('link', { name: 'From task to pull request' }).click();
  await expect(page).toHaveURL(pathPage);
  const ways = page.getByRole('main').getByRole('list').last().getByRole('listitem');
  await expect(ways).toHaveText([/^In the conversation/, /^An agent for each step/, /^--loop/, /^--flow/]);
});
