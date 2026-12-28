import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';

interface Example {
  id: string;
  group: string;
  input: string;
  scene: string;
  outcome: 'refused' | 'asks' | 'silent';
  hooks: string[];
  reason: string;
  final: boolean;
}

const read = (file: string) => readFileSync(new URL(file, import.meta.url), 'utf8');
const { version, examples } = JSON.parse(read('../src/data/hooks.json')) as { version: string; examples: Example[] };
const gaps = examples.filter(({ group }) => group === 'gaps');
const listed = examples.filter(({ group }) => group !== 'gaps');

const explorer = '/toolkit/hooks/explorer/';
const labels = { refused: 'Refused', asks: 'Asks you', silent: 'No objection' };
const silence = 'The hooks stay silent. Your permission mode decides.';

const idsOf = (outcome: Example['outcome']) =>
  listed.filter((example) => example.outcome === outcome).map(({ id }) => id);
const row = (page: Page, id: string) => page.locator(`details#${id}`);
const filter = (page: Page, name: string) => page.getByRole('radio', { name, exact: true });
const visibleRows = (page: Page) =>
  page.locator('.ledger details').evaluateAll((rows) => rows.filter((each) => each.checkVisibility()).map(({ id }) => id));
const top = (element: Locator) => element.evaluate((each) => each.getBoundingClientRect().top);

/** What an open row says, compared with the recorded answer of the hooks. */
async function expectAnswer(page: Page, { id, outcome, reason, hooks, scene }: Example) {
  const summary = row(page, id).locator('summary');
  await expect(summary).toContainText(scene);
  await expect(summary).toContainText(labels[outcome]);
  if (outcome === 'silent') {
    await expect(row(page, id)).toContainText(silence);
    await expect(row(page, id).locator('dl')).toHaveCount(0);
    return;
  }
  await expect(row(page, id).locator('dt')).toHaveText(
    outcome === 'refused' ? 'What Claude is told' : 'What you are asked',
  );
  await expect(row(page, id).locator('dd')).toHaveText(reason.replaceAll('`', ''), { useInnerText: true });
  await expect(row(page, id).locator('dd code')).toHaveText([...reason.matchAll(/`([^`]+)`/g)].map(([, code = '']) => code));
  await expect(row(page, id)).toContainText(`Hook: ${hooks.join(', ')}`);
}

test('the header leads to the explorer, which names the recorded version', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('navigation', { name: 'Main', exact: true }).getByRole('link', { name: 'What the hooks stop' }).click();
  await expect(page).toHaveURL(explorer);
  await expect(page.getByRole('main')).toContainText(`version ${version}`);
});

for (const id of ['push-force', 'commit', 'compose-down']) {
  const example = listed.find((each) => each.id === id);
  if (!example) throw new Error(`hooks.json has no example "${id}"`);
  test(`the ${example.outcome} example ${id} shows the recorded answer`, async ({ page }) => {
    await page.goto(explorer);
    await expect(row(page, id)).not.toHaveAttribute('open');
    await row(page, id).locator('summary').click();
    await expect(row(page, id)).toHaveAttribute('open');
    await expectAnswer(page, example);
  });
}

test('the text above the list is true for every refusal', async ({ page }) => {
  const stop = /^STOP = "(.+)"$/m.exec(read('../../plugins/toolkit/scripts/common.py'))?.[1];
  if (!stop) throw new Error('common.py has no STOP');
  await page.goto(explorer);
  const main = page.getByRole('main');
  await expect(main).toContainText(stop);
  const exceptions = main.locator('p a[href^="#"]');
  const refusedWithAnotherWay = listed.filter(({ outcome, final }) => outcome === 'refused' && !final);
  expect(await exceptions.evaluateAll((links) => links.map((link) => link.getAttribute('href')?.slice(1)))).toEqual(
    refusedWithAnotherWay.map(({ id }) => id),
  );
});

test('the filter works by arrow keys, counts the rows and hides empty groups', async ({ page }) => {
  await page.goto(explorer);
  const count = page.getByRole('main').getByRole('status');
  await expect(count).toHaveText(`${listed.length} answers`);
  expect(await visibleRows(page)).toEqual(listed.map(({ id }) => id));

  await filter(page, 'All').focus();
  for (const [name, outcome] of [
    ['Refused', 'refused'],
    ['Asks you', 'asks'],
    ['No objection', 'silent'],
  ] as const) {
    await page.keyboard.press('ArrowRight');
    await expect(filter(page, name)).toBeChecked();
    await expect(filter(page, name)).toBeFocused();
    await expect(count).toHaveText(`${idsOf(outcome).length} of ${listed.length} answers`);
    expect(await visibleRows(page)).toEqual(idsOf(outcome));
    // No example of the group Git is asked about, so its heading and its line in the contents go as well.
    const hasGit = listed.some((example) => example.group === 'git' && example.outcome === outcome);
    await expect(page.getByRole('heading', { name: 'Git', exact: true })).toBeVisible({ visible: hasGit });
    await expect(page.locator('main, aside').getByRole('link', { name: 'Git', exact: true })).toHaveCount(hasGit ? 1 : 0);
  }
  await page.keyboard.press('ArrowRight');
  await expect(count).toHaveText(`${listed.length} answers`);
});

test('an address with the id of an example opens its row', async ({ page }) => {
  await page.goto(`${explorer}#edit-env`);
  await expect(row(page, 'edit-env')).toHaveAttribute('open');
  await expect(row(page, 'edit-env').locator('summary')).toBeInViewport();
  await expect(row(page, 'edit-lock-file')).not.toHaveAttribute('open');
});

test('a link to a row that the filter hides shows all rows again', async ({ page }) => {
  await page.goto(explorer);
  await filter(page, 'Asks you').check();
  await expect(row(page, 'edit-on-main')).toBeHidden();
  await page.locator('main p a[href="#edit-on-main"]').click();
  await expect(filter(page, 'All')).toBeChecked();
  await expect(row(page, 'edit-on-main')).toHaveAttribute('open');
  await expect(row(page, 'edit-on-main').locator('summary')).toBeInViewport();
  await expect(page.getByRole('main').getByRole('status')).toHaveText(`${listed.length} answers`);
});

test('every row has a link to itself', async ({ page }) => {
  await page.goto(explorer);
  const links = await page
    .locator('.ledger details a')
    .evaluateAll((all) => all.map((link) => [link.closest('details')?.id, link.getAttribute('href')]));
  expect(links).toEqual(listed.map(({ id }) => [id, `#${id}`]));

  await row(page, 'compose-down').locator('summary').click();
  await page.getByRole('link', { name: 'Link to docker compose down, in the project shop', exact: true }).click();
  await expect(page).toHaveURL(`${explorer}#compose-down`);
  await expect(row(page, 'compose-down')).toHaveAttribute('open');
});

test('two rows can be open at once', async ({ page }) => {
  await page.goto(explorer);
  await row(page, 'drop-table').locator('summary').click();
  await row(page, 'terraform-apply').locator('summary').click();
  await expect(row(page, 'drop-table').locator('dd')).toBeVisible();
  await expect(row(page, 'terraform-apply').locator('dd')).toBeVisible();
});

for (const [width, height] of [
  [1440, 900],
  [768, 1024],
  [390, 844],
  [1440, 2200],
] as const) {
  test(`the filter stays under the pointer at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(explorer);
    const bar = page.locator('.filter');
    // Before the list, in the middle of it and at its end, where the most rows go.
    for (const start of ['reset-with-changes', 'compose-down', 'pr-view']) {
      await filter(page, 'All').check();
      for (const name of ['Asks you', 'Refused', 'No objection', 'All']) {
        await row(page, start).evaluate((each) => {
          if (each.checkVisibility()) each.scrollIntoView({ block: 'center', behavior: 'instant' });
        });
        const before = await top(bar);
        await page.locator('.filter label', { hasText: name }).click();
        await expect(filter(page, name)).toBeChecked();
        await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
        expect(Math.abs((await top(bar)) - before), `${name}, from ${start}`).toBeLessThanOrEqual(1);
      }
    }
  });
}

for (const width of [1440, 390]) {
  test(`a focused row never hides below the filter at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await page.goto(explorer);
    await row(page, 'pr-view').locator('summary').focus();
    const bar = page.locator('.filter');
    const reached: string[] = [];
    // Backwards the browser scrolls up to the next element. Between the rows are links, in open rows and headings.
    while (reached.at(-1) !== listed[0]?.id) {
      expect(reached.length, 'elements before the first row').toBeLessThan(2 * listed.length);
      await page.keyboard.press('Shift+Tab');
      const focused = page.locator(':focus');
      reached.push(await focused.evaluate((each) => (each.matches('summary') && each.closest('details')?.id) || 'link'));
      const end = await bar.evaluate((each) => each.getBoundingClientRect().bottom);
      expect(await top(focused), reached.at(-1)).toBeGreaterThanOrEqual(end);
    }
    expect(reached.filter((id) => id !== 'link')).toEqual(listed.map(({ id }) => id).slice(0, -1).reverse());
  });
}

test('a group whose first row is filtered out shows one line at its top', async ({ page }) => {
  await page.goto(explorer);
  await filter(page, 'Asks you').check();
  const second = row(page, 'drop-table-test');
  await expect(second).toBeVisible();
  const lines = await second.evaluate((each) => {
    const ledger = each.parentElement;
    if (!ledger) throw new Error('a row stands in a ledger');
    const inside = ledger.getBoundingClientRect().top + ledger.clientTop;
    return { firstOfGroup: ledger.firstElementChild === each, ownLineBelowEdge: each.getBoundingClientRect().top + each.clientTop - inside };
  });
  expect(lines.firstOfGroup).toBe(false);
  expect(lines.ownLineBelowEdge).toBeLessThanOrEqual(0);
});

test('the selected filter stays visible in forced colours', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  await page.goto(explorer);
  await filter(page, 'Refused').check();
  const background = (name: string) =>
    page.locator('.filter label', { hasText: name }).evaluate((label) => getComputedStyle(label).backgroundColor);
  expect(await background('Refused')).not.toBe(await background('Asks you'));
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('every reason is readable', async ({ page }) => {
    await page.goto(explorer);
    for (const example of listed) {
      if ((await row(page, example.id).getAttribute('open')) === null) {
        await row(page, example.id).locator('summary').click();
      }
      await expect(row(page, example.id).locator('dd, .silence')).toBeVisible();
      await expectAnswer(page, example);
    }
  });

  test('the filter still works, and stays where it is', async ({ page }) => {
    await page.goto(explorer);
    const before = await top(page.locator('.filter'));
    await filter(page, 'Asks you').check();
    expect(await visibleRows(page)).toEqual(idsOf('asks'));
    await expect(page.getByRole('heading', { name: 'Git', exact: true })).toBeHidden();
    expect(await top(page.locator('.filter'))).toBe(before);
  });
});

/** Permission rules as https://code.claude.com/docs/en/permissions describes them: " *" at the end also fits nothing. */
function covers(rule: string, command: string) {
  const [, tool, pattern = ''] = /^(\w+)\((.+)\)$/.exec(rule) ?? [];
  if (tool === 'Bash' && pattern.endsWith(' *')) return `${command} `.startsWith(pattern.slice(0, -1));
  // Claude Code recognizes "cat" as a command that reads a file.
  if (tool === 'Read' && pattern.startsWith('//**/')) return command === `cat ${pattern.slice('//**/'.length)}`;
  return false;
}

test('the gaps show their commands and rules that cover each of them', async ({ page }) => {
  await page.goto(explorer);
  await expect(page.getByRole('heading', { name: 'What the hooks do not see' })).toBeVisible();
  expect(gaps.length).toBeGreaterThan(0);
  for (const { id, input } of gaps) await expect(page.locator(`#${id}`)).toHaveText(input);

  const text = await page.locator('main pre').innerText();
  const { permissions } = JSON.parse(text) as { permissions: { ask: string[]; deny: string[] } };
  const rules = [...permissions.ask, ...permissions.deny];
  for (const { input } of gaps) expect(rules.filter((rule) => covers(rule, input)), input).toHaveLength(1);
  expect(rules).toHaveLength(gaps.length);
});
