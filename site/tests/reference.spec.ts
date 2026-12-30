import { expect, type Page, test } from '@playwright/test';
import { existsSync, readFileSync } from 'node:fs';

/** The groups of the sidebar behind the guides, with the label, the address and the title of each page. */
const groups = {
  Hooks: [
    ['Hooks', 'hooks', 'What the hooks do'],
    ['Try the commands', 'hooks/explorer', 'Try the commands'],
  ],
  Reference: [
    ['Components', 'reference/components', 'Components'],
    ['Settings', 'reference/settings', 'Settings'],
  ],
  Plugins: [
    ['Jira', 'plugins/jira', 'jira'],
    ['Confluence', 'plugins/confluence', 'confluence'],
    ['Local models', 'plugins/local-models', 'local-models'],
  ],
  Help: [['Troubleshooting', 'help/troubleshooting', 'Troubleshooting']],
  Project: [
    ['Timeline', 'timeline', 'Timeline'],
    ['Changelog', 'changelog', 'Changelog'],
    ['Licence', 'licence', 'MIT License'],
  ],
} as const;

/** The headings of a plugin's README in their order, without the lines in its code blocks. */
function headingsOf(plugin: string) {
  const text = readFileSync(new URL(`../../plugins/${plugin}/README.md`, import.meta.url), 'utf8');
  const prose = text.replace(/^( *)```[\s\S]*?^\1```$/gm, '');
  return [...prose.matchAll(/^#+ (.+)$/gm)].map(([, heading = '']) => heading);
}

const main = (page: Page) => page.getByRole('main');

/** A group of the book stands in the sidebar once its chapter has a list in docs/. */
const book = (label: string, chapter: string) =>
  existsSync(new URL(`../../docs/${chapter}/README.md`, import.meta.url)) ? [label] : [];

test('the sidebar leads to every page of the groups behind the guides', async ({ page }) => {
  await page.goto('/toolkit/start/install/');
  const sidebar = page.getByRole('navigation', { name: 'Documentation' });
  // Hooks is a link with a list of its own and has no summary.
  const others = Object.keys(groups).filter((group) => group !== 'Hooks');
  await expect(sidebar.locator('summary')).toHaveText([
    'Start',
    ...book('How it works', 'how-it-works'),
    'Guides',
    ...book('Workflows', 'workflows'),
    ...book('MCP servers', 'servers'),
    ...others,
  ]);
  for (const [group, entries] of Object.entries(groups)) {
    const links =
      group === 'Hooks'
        ? // Its title, and the first entry of its list, which stands there once the title has been opened
          sidebar.getByRole('link', { name: /^(Hooks|Try the commands)$/ })
        : sidebar.locator('details').filter({ has: page.getByText(group, { exact: true }) }).getByRole('link');
    if (group !== 'Hooks') await expect(links).toHaveText(entries.map(([label]) => label));
    for (const [label, address, title] of entries) {
      await links.and(page.getByRole('link', { name: label, exact: true })).click();
      await expect(page).toHaveURL(`/toolkit/${address}/`);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);
    }
    if (group === 'Hooks') await expect(links).toHaveText(entries.map(([label]) => label));
  }
});

/** What a reader types into the search, in words that fit the page of that plugin and not the others. */
const searches = [
  ['jira', 'personal access token'],
  ['confluence', 'personal access token'],
  ['local-models', 'context size Ollama'],
] as const;

for (const [plugin, words] of searches) {
  test(`the page of ${plugin} shows every heading of its README once`, async ({ page }) => {
    const headings = headingsOf(plugin);
    expect(headings).toContain('Configuration');
    await page.goto(`/toolkit/plugins/${plugin}/`);
    await expect(main(page).locator('h1, .sl-markdown-content :is(h1, h2, h3, h4)')).toHaveText(headings);
    await page.goto(`/toolkit/plugins/${plugin}/#configuration`);
    await expect(page.getByRole('heading', { name: 'Configuration', exact: true })).toBeInViewport();
  });

  test(`search finds the page of ${plugin}`, async ({ page }) => {
    await page.goto('/toolkit/');
    await page.getByRole('button', { name: 'Search' }).click();
    await page.getByRole('dialog').getByRole('textbox').fill(`${plugin} ${words}`);
    const hit = page.getByRole('dialog').locator(`a[href^="/toolkit/plugins/${plugin}/"]`).first();
    await expect(hit).toBeVisible();
  });
}

// The README, the plugins and their release notes point to these.
for (const [address, anchors] of [
  ['hooks', ['commit-push-and-pull-request', 'git', 'other-commands', 'edits', 'reviews', 'loop', 'history']],
  [
    'reference/settings',
    [
      'environment-variables',
      'commit-messages-without-an-ai-credit',
      'rules-of-your-own',
      'keep-claude-from-reading-secrets',
      'permission-to-read-the-files-of-skills',
    ],
  ],
  [
    'reference/components',
    ['skills', 'agents', 'workflows', 'the-jira-plugin', 'the-confluence-plugin', 'the-local-models-plugin'],
  ],
] as const) {
  test(`${address} has the headings that others point to`, async ({ page }) => {
    await page.goto(`/toolkit/${address}/`);
    for (const anchor of anchors) await expect(main(page).locator(`:is(h2, h3)#${anchor}`)).toHaveCount(1);
  });
}

test('the pages lead to the hooks, the settings, the help and the plugins', async ({ page }) => {
  for (const [from, targets] of Object.entries({
    'start/install': ['hooks', 'help/troubleshooting', 'plugins/jira', 'plugins/confluence', 'plugins/local-models'],
    'reference/settings': ['plugins/jira', 'plugins/confluence', 'plugins/local-models'],
    'start/path': ['hooks'],
    'guides/plan': ['hooks'],
    'guides/develop': ['hooks'],
    'guides/loop-and-flow': ['hooks', 'reference/settings'],
    'guides/pr-review': ['hooks'],
    'guides/submit': ['hooks', 'reference/settings', 'help/troubleshooting'],
    'guides/long-sessions': ['hooks', 'reference/settings'],
    'hooks/explorer': ['hooks', 'reference/settings'],
  })) {
    await page.goto(`/toolkit/${from}/`);
    for (const target of targets) {
      const link = main(page).locator(`:is(a[href="/toolkit/${target}/"], a[href^="/toolkit/${target}/#"])`);
      await expect(link.first(), `${from} to ${target}`).toBeVisible();
    }
  }
});

test('the settings are valid JSON with aligned brackets', async ({ page }) => {
  await page.goto('/toolkit/reference/settings/');
  const blocks = await main(page).locator('pre[data-language="json"]').all();
  expect(blocks).toHaveLength(5);
  for (const block of blocks) {
    const lines = await block.locator('.ec-line').allTextContents();
    expect(() => JSON.parse(lines.join('\n'))).not.toThrow();
    const open: number[] = [];
    for (const line of lines.map((text) => text.trimEnd())) {
      const indent = line.search(/\S/);
      if (/^\s*[}\]]/.test(line)) expect(indent, line).toBe(open.pop());
      if (/[{[]$/.test(line)) open.push(indent);
    }
    expect(open).toEqual([]);
  }
});

for (const [address, row] of [
  ['reference/settings', 'TOOLKIT_PROTECTED_BRANCHES'],
  ['plugins/jira', 'JIRA_CA_BUNDLE'],
] as const) {
  test(`a table of ${address} has columns where there is room, and blocks on a phone`, async ({ page }) => {
    for (const [width, beside] of [
      [1440, true],
      [320, false],
    ] as const) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(`/toolkit/${address}/`);
      const [name, meaning] = await main(page)
        .locator('tr', { hasText: row })
        .locator('td')
        .evaluateAll((cells) => cells.map((cell) => cell.getBoundingClientRect().toJSON() as DOMRect));
      if (!name || !meaning) throw new Error(`no row ${row}`);
      if (beside) expect(meaning.left).toBeGreaterThanOrEqual(name.right);
      else expect(meaning.top).toBeGreaterThanOrEqual(name.bottom);
      expect(meaning.right).toBeLessThanOrEqual(width);
    }
  });
}
