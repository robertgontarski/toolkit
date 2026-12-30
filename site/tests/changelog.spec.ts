import { expect, test } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { withoutEmptyUnreleased, withVersionAnchors } from '../src/lib/changelog';

const address = '/toolkit/changelog/';

/** The sections of CHANGELOG.md that the page shows, newest first. Unreleased only while it has entries. */
const sections = readFileSync(new URL('../../CHANGELOG.md', import.meta.url), 'utf8')
  .split(/^## /m)
  .slice(1)
  .map((section) => {
    const [heading = ''] = section.split('\n', 1);
    const title = heading.replace(/[[\]]/g, '');
    return {
      id: title === 'Unreleased' ? 'unreleased' : (title.split(' ')[0] ?? ''),
      title,
      kinds: [...section.matchAll(/^### (.+)$/gm)].map(([, kind = '']) => kind),
      entries: section.match(/^ *- /gm)?.length ?? 0,
    };
  })
  .filter(({ id, entries }) => id !== 'unreleased' || entries > 0);

/* ---------- the rules of the build, without a browser ---------- */

/** The headings of a text as the site renders them: an anchor made of the words, with a number on a repeat. */
function rendered(markdown: string) {
  const used = new Map<string, number>();
  const headings = [...markdown.matchAll(/^(##+) (.+)$/gm)].map(([, marks = '', heading = '']) => {
    const text = heading.replace(/[[\]]/g, '');
    const words = text.toLowerCase().replace(/[^\w -]/g, '').replaceAll(' ', '-');
    const count = used.get(words) ?? 0;
    used.set(words, count + 1);
    return { depth: marks.length, text, slug: count ? `${words}-${count}` : words };
  });
  const html = headings
    .map(
      ({ depth, slug, text }) =>
        `<div class="sl-heading-wrapper level-h${depth}"><h${depth} id="${slug}">${text}</h${depth}>` +
        `<a class="sl-anchor-link" href="#${slug}"><span class="sr-only">Section titled “${text}”</span></a></div>`,
    )
    .join('\n');
  return { html, metadata: { headings } };
}

/** The anchors of a changelog, after a look that each heading, its link and the list of contents agree. */
function anchorsOf(markdown: string) {
  const { html, metadata } = withVersionAnchors(rendered(markdown));
  const ids = [...html.matchAll(/<h\d id="([^"]*)"/g)].map(([, id = '']) => id);
  expect([...html.matchAll(/href="#([^"]*)"/g)].map(([, id = '']) => id)).toEqual(ids);
  expect(metadata.headings.map(({ slug }) => slug)).toEqual(ids);
  return ids;
}

test('an Unreleased without an entry goes, and with it the title and the introduction', () => {
  const links = '[Unreleased]: https://example.test/compare\n';
  const released = `## [1.0.0] - 2026-01-02\n\n### Added\n- The first.\n\n${links}`;
  const before = '# Changelog\n\nAll notable changes.\n\n## [Unreleased]\n\n';
  expect(withoutEmptyUnreleased(`${before}${released}`)).toBe(released);
  // A kind with nothing under it is no entry.
  expect(withoutEmptyUnreleased(`${before}### Added\n\n${released}`)).toBe(released);
  // Before the first release the links follow at once.
  expect(withoutEmptyUnreleased(`${before}${links}`)).toBe(links);
});

test('an Unreleased with an entry stays, with anchors of its own', () => {
  const kept = '## [Unreleased]\n\n### Fixed\n- One.\n\n## [1.0.0] - 2026-01-02\n';
  expect(withoutEmptyUnreleased(`# Changelog\n\nIntroduction.\n\n${kept}`)).toBe(kept);
  expect(anchorsOf(kept)).toEqual(['unreleased', 'unreleased-fixed', '1.0.0']);
});

test('a release as release.py makes it gets its anchor, and those of older versions stay', () => {
  const root = test.info().outputPath('repository');
  const write = (path: string, text: string) => {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), text);
  };
  const repository = 'https://example.test/one';
  const source = { source: 'git-subdir', url: `${repository}.git`, path: 'plugins/one', ref: 'v0.9.0' };
  const manifest = { name: 'one', version: '0.9.0', description: 'One.', repository };
  write('.claude-plugin/marketplace.json', JSON.stringify({ plugins: [{ name: 'one', source, version: '0.9.0' }] }));
  write('plugins/one/.claude-plugin/plugin.json', JSON.stringify(manifest));
  write('README.md', '# One\n');
  const changelog = (unreleased: string) =>
    `# Changelog\n\n## [Unreleased]\n\n${unreleased}## [0.9.0] - 2026-01-02\n\n### Added\n- The old one.\n\n` +
    `[Unreleased]: ${repository}/compare/v0.9.0...HEAD\n[0.9.0]: ${repository}/releases/tag/v0.9.0\n`;
  const older = ['0.9.0', '0.9.0-added'];
  expect(anchorsOf(withoutEmptyUnreleased(changelog('')))).toEqual(older);

  write('CHANGELOG.md', changelog('### Added\n- The new one.\n\n'));
  const script = fileURLToPath(new URL('../../scripts/release.py', import.meta.url));
  execFileSync('python3', ['-B', script, '--root', root, 'bump', 'minor']);
  const released = readFileSync(join(root, 'CHANGELOG.md'), 'utf8');
  expect(anchorsOf(withoutEmptyUnreleased(released))).toEqual(['0.10.0', '0.10.0-added', ...older]);
});

test('a kind that a version names twice gets an anchor of its own', () => {
  const text = '## [1.0.0] - 2026-01-02\n### Added\n### Changed\n### Added\n## [0.9.0] - 2026-01-01\n### Added\n';
  expect(anchorsOf(text)).toEqual(['1.0.0', '1.0.0-added', '1.0.0-changed', '1.0.0-added-1', '0.9.0', '0.9.0-added']);
});

test('a heading without a version number or a real date is named and refused', () => {
  for (const heading of [
    'Next',
    '1.0 - 2026-01-02',
    'v1.0.0 - 2026-01-02',
    '1.0.0',
    '1.0.0 - 2026-1-2',
    '1.0.0 - 2026-13-01',
    '1.0.0 - 2026-02-29',
    '1.0.0 - 2026-01-00',
    '1.0.0 - 2026-01-02 or so',
  ])
    expect(() => anchorsOf(`## ${heading}\n`), heading).toThrow(`"${heading}"`);
  // The days next to the refused ones exist.
  for (const date of ['2026-01-01', '2026-12-31', '2026-02-28', '2028-02-29'])
    expect(anchorsOf(`## 1.0.0 - ${date}\n`), date).toEqual(['1.0.0']);
});

/* ---------- the built page ---------- */

test('the page holds every version of CHANGELOG.md in order, with its date and all its entries', async ({ page }) => {
  expect(sections.length).toBeGreaterThan(10);
  await page.goto(address);
  const shown = await page.locator('main .sl-markdown-content').evaluate((content) => {
    const found: { title: string; kinds: string[]; entries: number }[] = [];
    for (const each of content.children) {
      const version = each.querySelector('h2');
      if (version) found.push({ title: version.textContent?.trim() ?? '', kinds: [], entries: 0 });
      const current = found.at(-1);
      if (!current) continue;
      const kind = each.querySelector('h3');
      if (kind) current.kinds.push(kind.textContent?.trim() ?? '');
      current.entries += each.querySelectorAll('li').length;
    }
    return found;
  });
  expect(shown).toEqual(sections.map(({ title, kinds, entries }) => ({ title, kinds, entries })));
});

test('each version has its number as address, each heading a link to itself, and no id is used twice', async ({ page }) => {
  await page.goto(address);
  const content = page.locator('main .sl-markdown-content');
  expect(await content.locator('h2').evaluateAll((all) => all.map(({ id }) => id))).toEqual(sections.map(({ id }) => id));
  await expect(content.locator('h3[id="0.10.0-added"]')).toHaveCount(1);
  const links = await content
    .locator('.sl-heading-wrapper')
    .evaluateAll((all) =>
      all.map((each) => ({
        id: each.querySelector('h2, h3')?.id,
        href: each.querySelector('a.sl-anchor-link')?.getAttribute('href'),
      })),
    );
  expect(links).toHaveLength(sections.reduce((sum, { kinds }) => sum + 1 + kinds.length, 0));
  for (const { id, href } of links) expect(href).toBe(`#${id}`);
  const ids = await page.locator('[id]').evaluateAll((all) => all.map(({ id }) => id));
  expect(ids.filter((id, i) => ids.indexOf(id) !== i)).toEqual([]);
});

test('the address of a version far down opens the page there', async ({ page }) => {
  const heading = page.locator('main h2[id="0.3.0"]');
  await page.goto(address);
  await expect(heading).not.toBeInViewport();
  await page.goto('about:blank');
  await page.goto(`${address}#0.3.0`);
  await expect(heading).toBeInViewport();
});

for (const width of [1440, 390]) {
  test(`"On this page" names every version and leads there at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.goto(address);
    const contents = page.getByRole('navigation', { name: 'On this page' });
    if (width < 800) await contents.locator('summary').click();
    const links = contents.getByRole('link');
    // Starlight puts a link to the top of the page before the headings.
    await expect(links).toHaveText(['Overview', ...sections.map(({ title }) => title)]);
    expect(await links.evaluateAll((all) => all.map((link) => link.getAttribute('href')))).toEqual([
      '#_top',
      ...sections.map(({ id }) => `#${id}`),
    ]);
  });
}

test('the page leads to CHANGELOG.md on GitHub', async ({ page }) => {
  await page.goto(address);
  await expect(page.getByRole('main').getByRole('link', { name: 'CHANGELOG.md', exact: true })).toHaveAttribute(
    'href',
    'https://github.com/robertgontarski/toolkit/blob/main/CHANGELOG.md',
  );
});

test('search finds the changelog', async ({ page }) => {
  await page.goto('/toolkit/');
  await page.getByRole('button', { name: 'Search' }).click();
  await page.getByRole('dialog').getByRole('textbox').fill('changelog');
  await expect(page.getByRole('dialog').locator(`a[href^="${address}"]`).first()).toBeVisible();
});
