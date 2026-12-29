import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import sharp from 'sharp';

const home = '/toolkit/';
const sitemap = readFileSync(new URL('../dist/sitemap-0.xml', import.meta.url), 'utf8');
const pages = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(([, address = '']) =>
  new URL(address).pathname.replace(/\/?$/, '/'),
);
if (!pages.includes(home)) throw new Error('The sitemap of the built site does not name the start page');
pages.push('/toolkit/404.html');

const twoFrames = (page: Page) =>
  page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));

/* ---------- head ---------- */

test('every page has a title and a description of its own', async ({ page }) => {
  await page.goto(home);
  const heads = await page.evaluate(
    (addresses) =>
      Promise.all(
        addresses.map(async (address) => {
          const { head } = new DOMParser().parseFromString(await (await fetch(address)).text(), 'text/html');
          const texts = (selector: string) =>
            [...head.querySelectorAll(selector)].map((each) => (each.getAttribute('content') ?? each.textContent ?? '').trim());
          return { address, titles: texts('title'), descriptions: texts('meta[name="description"]') };
        }),
      ),
    pages,
  );
  for (const { address, titles, descriptions } of heads) {
    expect(titles, address).toEqual([expect.stringMatching(/^\S.+ \| toolkit$/)]);
    expect(descriptions, address).toEqual([expect.stringMatching(/^\S.{38,158}\S$/)]);
    // What Starlight falls back to, the description of the whole site
    expect(descriptions, address).not.toEqual(['Claude Code plugins that ask before they commit.']);
  }
  for (const key of ['titles', 'descriptions'] as const) {
    const all = heads.flatMap((each) => each[key]);
    expect(all.filter((text, i) => all.indexOf(text) !== i), `${key} used twice`).toEqual([]);
  }
});

test('the bar of the browser has the colour of the page, also after a change of the theme', async ({ page }) => {
  /** The canvas turns the names and notations of both colours into the same one. */
  const colours = () =>
    page.evaluate(() => {
      const pen = document.createElement('canvas').getContext('2d');
      const written = (colour: string) => {
        if (!pen) throw new Error('no canvas');
        pen.fillStyle = '#123456';
        pen.fillStyle = colour;
        return pen.fillStyle;
      };
      const metas = [...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')];
      return { bar: metas.map((meta) => written(meta.content)), ground: [written(getComputedStyle(document.body).backgroundColor)] };
    });
  const seen = new Set<string>();
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    await page.goto(home);
    for (const press of [false, true, true]) {
      if (press) await page.locator('.theme').click();
      const { bar, ground } = await colours();
      expect(bar).toEqual(ground);
      seen.add(ground.join());
    }
    await page.evaluate(() => localStorage.clear());
  }
  expect(seen.size).toBe(2);
});

/* ---------- forced colours: measured on the picture, because a computed style may be there and not be drawn ---------- */

type Colour = [number, number, number];
interface Picture {
  width: number;
  height: number;
  at: (x: number, y: number) => Colour;
}

async function picture(png: Buffer): Promise<Picture> {
  const { data, info } = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const at = (x: number, y: number): Colour => {
    const i = (Math.floor(y) * info.width + Math.floor(x)) * info.channels;
    return [data[i] ?? 0, data[i + 1] ?? 0, data[i + 2] ?? 0];
  };
  return { width: info.width, height: info.height, at };
}

const luminance = (colour: Colour) => {
  const [r = 0, g = 0, b = 0] = colour.map((value) => {
    const part = value / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (one: Colour, other: Colour) => {
  const [a, b] = [luminance(one), luminance(other)];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
};

/** How many of the points of a picture stand out from the colour at its first one. */
function standingOut({ width, height, at }: Picture, left = 0, right = width) {
  let count = 0;
  for (let y = 0; y < height; y++) for (let x = left; x < right; x++) if (contrast(at(x, y), at(left, 0)) >= 3) count++;
  return count;
}

test.describe('in forced colours', () => {
  test.use({ contextOptions: { forcedColors: 'active', reducedMotion: 'reduce' } });

  for (const colorScheme of ['light', 'dark'] as const) {
    test.describe(colorScheme, () => {
      test.use({ colorScheme });

      test('each verdict keeps its frame, its icon and its word', async ({ page }) => {
        await page.goto('/toolkit/hooks/explorer/');
        for (const name of ['Refused', 'Asks you', 'No objection']) {
          const verdict = page.locator('main .verdict', { hasText: name }).first();
          const icon = await picture(await verdict.locator('svg').screenshot());
          expect(standingOut(icon), `icon of ${name}`).toBeGreaterThan(20);
          const label = await picture(await verdict.screenshot());
          const inside = label.at(5, label.height / 2);
          expect(contrast(label.at(0, label.height / 2), inside), `frame of ${name}`).toBeGreaterThanOrEqual(3);
          let word = 0;
          for (let y = 5; y < label.height - 5; y++)
            for (let x = 32; x < label.width - 5; x++) if (contrast(label.at(x, y), inside) >= 4.5) word++;
          expect(word, `word ${name}`).toBeGreaterThan(100);
        }
      });

      test('the chosen answer is marked, and the others are not', async ({ page }) => {
        /** Between the dot in the middle of a radio and the space around it, inside its ring. */
        const dot = async (radio: Locator) => {
          const { width, height, at } = await picture(await radio.screenshot());
          return contrast(at(width / 2, height / 2), at(width * 0.82, height / 2));
        };
        const both = async (chosen: Locator, other: Locator, what: string) => {
          expect(await dot(chosen), `chosen: ${what}`).toBeGreaterThanOrEqual(3);
          expect(await dot(other), `not chosen: ${what}`).toBeLessThan(1.1);
        };
        await page.goto(home);
        const answers = page.locator('.dialog .radio');
        await both(answers.nth(0), answers.nth(1), 'the question of the start page');
        await page.locator('.dialog label').nth(1).click();
        await both(answers.nth(1), answers.nth(0), 'another answer');

        await page.goto('/toolkit/start/example/#step-10');
        const step = page.locator('#step-10');
        await both(
          step.locator('[data-chosen="true"] .radio').first(),
          step.locator('.option:not([data-chosen="true"]) .radio').first(),
          'the question of the session',
        );
        await page.goto('/toolkit/start/choose/');
        const wants = page.locator('.chooser .choice input');
        await both(wants.nth(1), wants.nth(0), 'the chooser');

        await page.goto('/toolkit/hooks/explorer/');
        const label = (name: string) => page.locator('hook-explorer label', { hasText: name });
        const ground = async (name: string) => (await picture(await label(name).screenshot())).at(6, 6);
        expect(contrast(await ground('All'), await ground('Refused')), 'the filter').toBeGreaterThanOrEqual(3);
      });

      test('the focus is drawn', async ({ page }) => {
        const stops: [address: string, focused: string, drawnOn?: string][] = [
          [home, '.actions .button'],
          [home, '.actions .button.second'],
          [home, 'copy-command button'],
          [home, '.theme'],
          [home, '.dialog input:checked', '.dialog label:has(:checked)'],
          [home, '[role="tab"][aria-selected="true"]'],
          [home, 'details.row summary'],
          ['/toolkit/hooks/explorer/', 'hook-explorer input:checked', 'hook-explorer label:has(:checked)'],
          ['/toolkit/start/choose/', '.chooser input:checked', '.choice:has(:checked)'],
          ['/toolkit/start/example/', '[data-go="1"]'],
          ['/toolkit/start/example/', '.sidebar-content a[aria-current]'],
          ['/toolkit/start/install/', '.sl-markdown-content p a'],
          ['/toolkit/skills/', '.tiles a', '.tiles li'],
        ];
        let at = '';
        for (const [address, focused, drawnOn = focused] of stops) {
          if (address !== at) await page.goto(address);
          at = address;
          const target = page.locator(focused).first();
          const place = page.locator(drawnOn).first();
          const look = async () => {
            const box = await place.boundingBox();
            if (!box) throw new Error(`${focused} has no place`);
            const clip = { x: box.x - 8, y: box.y - 8, width: box.width + 16, height: box.height + 16 };
            return picture(await page.screenshot({ clip }));
          };
          // The last key decides whether the browser draws a focus that a script sets.
          await page.keyboard.press('Shift');
          await target.focus();
          await place.scrollIntoViewIfNeeded();
          const on = await look();
          await target.blur();
          const off = await look();
          let changed = 0;
          for (let y = 0; y < Math.min(on.height, off.height); y++)
            for (let x = 0; x < Math.min(on.width, off.width); x++) if (contrast(on.at(x, y), off.at(x, y)) >= 3) changed++;
          // A line of two pixels around the whole place
          expect(changed, `${address} ${focused}`).toBeGreaterThan(2 * (on.width + on.height - 32));
        }
      });
    });
  }
});

/* ---------- larger text ---------- */

/** Shows what one click hides. The menu of the header lies over the page, so it stays closed. */
async function openEverything(page: Page) {
  const all = page.getByRole('button', { name: 'Show all', exact: true });
  if (await all.count()) await all.click();
  const everything = page.getByRole('radio', { name: 'Show everything' });
  if (await everything.count()) await everything.check({ force: true });
  await page.evaluate(() => {
    for (const details of document.querySelectorAll<HTMLDetailsElement>('details:not(.menu)')) details.open = true;
    scrollTo(0, 0);
  });
  await twoFrames(page);
}

/** Texts that leave the window, a box that cuts them or the frame drawn around them, and texts that lie on others. */
const damage = (page: Page) =>
  page.evaluate(async () => {
    // A panel that still slides in stands a few pixels beside its place. What counts is where it comes to rest.
    await Promise.allSettled(document.getAnimations().map(({ finished }) => finished));
    const found = new Set<string>();
    const lines: { text: string; block: Element; top: number; bottom: number; left: number; right: number }[] = [];
    const wide = document.documentElement.clientWidth;
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const parent = node.parentElement;
      const text = node.textContent?.trim().slice(0, 50) ?? '';
      if (!text || !parent || parent.closest('script, style, .sr-only, .sl-skip-link, .sl-anchor-link')) continue;
      if (!parent.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const { fontSize } = getComputedStyle(parent);
      const rects = [...range.getClientRects()]
        .filter((rect) => rect.width > 1)
        .map((rect) => {
          // From the top of a capital letter to the line it stands on, whatever the height of the line
          const middle = (rect.top + rect.bottom) / 2;
          const half = Number.parseFloat(fontSize) * 0.36;
          return { top: middle - half, bottom: middle + half, left: rect.left, right: rect.right };
        });
      let block: Element = parent;
      let clipped = false; // hidden on purpose, for screen readers only
      let floats = false;
      const boxes: { box: DOMRect; how: string; x: boolean; y: boolean }[] = [];
      const scrollers: DOMRect[] = [];
      for (let each: Element | null = parent; each && each !== document.body; each = each.parentElement) {
        const style = getComputedStyle(each);
        const box = each.getBoundingClientRect();
        if (box.width <= 1 || box.height <= 1) clipped ||= style.overflow !== 'visible';
        if (style.position === 'fixed') floats = true;
        if (style.display === 'inline' || style.display === 'contents') continue;
        if (block === parent && getComputedStyle(parent).display === 'inline') block = each;
        if (/auto|scroll/.test(style.overflowY)) scrollers.push(box);
        // What scrolls does not cut: the reader gets there.
        const cutsX = /hidden|clip/.test(style.overflowX);
        const cutsY = /hidden|clip/.test(style.overflowY);
        const drawn = Number.parseFloat(style.borderTopWidth) > 0 && Number.parseFloat(style.borderLeftWidth) > 0;
        const ground = !['rgba(0, 0, 0, 0)', 'transparent'].includes(style.backgroundColor);
        const frame = drawn || (ground && !/auto|scroll/.test(style.overflowX + style.overflowY));
        const x = cutsX || frame;
        const y = cutsY || frame;
        if (x || y) boxes.push({ box, x, y, how: `${cutsX || cutsY ? 'cut by' : 'out of'} .${each.className || each.tagName}` });
      }
      if (clipped) continue;
      for (const rect of rects) {
        if (rect.left < -1 || rect.right > wide + 1) found.add(`${text}: out of the window`);
        for (const { box, x, y, how } of boxes)
          if (
            (x && (rect.left < box.left - 1 || rect.right > box.right + 1)) ||
            (y && (rect.top < box.top - 1 || rect.bottom > box.bottom + 1))
          )
            found.add(`${text}: ${how}`);
        // What a box has scrolled out of sight lies on nothing, so only the part it shows is compared with other texts.
        const shown = scrollers.reduce(
          (part, box) => ({
            top: Math.max(part.top, box.top),
            bottom: Math.min(part.bottom, box.bottom),
            left: Math.max(part.left, box.left),
            right: Math.min(part.right, box.right),
          }),
          rect,
        );
        if (!floats && shown.bottom > shown.top && shown.right > shown.left) lines.push({ text, block, ...shown });
      }
    }
    lines.sort((a, b) => a.top - b.top);
    lines.forEach((one, i) => {
      for (const other of lines.slice(i + 1)) {
        if (other.top > one.bottom - 2) break;
        if (Math.min(one.right, other.right) - Math.max(one.left, other.left) > 2) found.add(`${one.text}: lies on "${other.text}"`);
      }
    });
    if (document.documentElement.scrollWidth > innerWidth) found.add('the page scrolls sideways');
    // What stays in place while the page scrolls leaves at least half of the window to it.
    for (const each of document.querySelectorAll('body *')) {
      const { position, visibility } = getComputedStyle(each);
      const box = each.getBoundingClientRect();
      const stays = position === 'fixed' || (position === 'sticky' && box.width > wide * 0.6);
      if (stays && visibility === 'visible' && box.width > 1 && box.height > innerHeight / 2) found.add(`.${each.className}: covers the window`);
    }
    return [...found];
  });

test.describe('at 200 % zoom', () => {
  // What the zoom of a browser does with a window of 1280 x 800: half of the CSS pixels, each twice as large.
  test.use({ viewport: { width: 640, height: 400 }, deviceScaleFactor: 2 });

  for (const address of pages) {
    test(`nothing is cut on ${address}`, async ({ page }) => {
      await page.goto(address);
      expect(await page.evaluate(() => [innerWidth, devicePixelRatio])).toEqual([640, 2]);
      expect(await damage(page)).toEqual([]);
      await openEverything(page);
      expect(await damage(page)).toEqual([]);
      for (const tab of await page.getByRole('tab').all()) {
        await tab.click();
        expect(await damage(page), (await tab.textContent()) ?? '').toEqual([]);
      }
    });
  }
});

test.describe('with the text spacing of WCAG 1.4.12', () => {
  for (const address of pages) {
    test(`nothing is cut on ${address}`, async ({ page }) => {
      await page.goto(address);
      await page.addStyleTag({
        content: `* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; }
          p { margin-bottom: 2em !important; }`,
      });
      expect(await page.locator('h1').evaluate((h1) => Number.parseFloat(getComputedStyle(h1).letterSpacing))).toBeGreaterThan(3);
      for (const [width, height] of [
        [1280, 800],
        [768, 1024],
        [390, 844],
      ] as const) {
        await page.setViewportSize({ width, height });
        await openEverything(page);
        expect(await damage(page), `${width} px`).toEqual([]);
      }
    });
  }
});

/* ---------- code in a sentence ---------- */

for (const width of [320, 390, 768, 1024, 1440]) {
  test(`an option such as --hard stays on one line at ${width} px`, async ({ page }) => {
    // It visits one page after the other, so its time grows with their number: a second each leaves a slow runner room.
    test.setTimeout(pages.length * 1_000);
    await page.setViewportSize({ width, height: 900 });
    let seen = 0;
    for (const address of pages) {
      await page.goto(address);
      await openEverything(page);
      const { options, torn } = await page.locator('main').evaluate((main) => {
        const torn: string[] = [];
        let options = 0;
        const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const node = walker.currentNode;
          // A block of code is a file, which breaks where it must.
          if (!node.parentElement?.closest('code, .hint') || node.parentElement.closest('pre')) continue;
          for (const { 0: option, index } of (node.textContent ?? '').matchAll(/(?<![\w-])--?[a-z][\w-]*/g)) {
            const range = document.createRange();
            range.setStart(node, index);
            range.setEnd(node, index + option.length);
            const rects = [...range.getClientRects()].filter((rect) => rect.width > 0);
            if (rects.length) options++;
            if (new Set(rects.map((rect) => Math.round(rect.top))).size > 1) torn.push(option);
          }
        }
        return { options, torn };
      });
      seen += options;
      expect(torn, address).toEqual([]);
    }
    expect(seen).toBeGreaterThan(40);
  });
}

/* ---------- loading the start page ---------- */

for (const [width, height] of [
  [1440, 900],
  [768, 1024],
  [390, 844],
] as const) {
  test(`nothing moves at ${width} px while the start page loads and its fonts come late`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.addInitScript(() => {
      const shifts: number[] = [];
      Object.assign(window, { shifts });
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) shifts.push((entry as PerformanceEntry & { value: number }).value);
      }).observe({ type: 'layout-shift', buffered: true });
    });
    let release = () => {};
    const painted = new Promise<void>((done) => (release = done));
    let held = 0;
    await page.route('**/*.woff2', async (route) => {
      held++;
      await painted;
      await route.continue();
    });
    await page.goto(home, { waitUntil: 'commit' });
    // The reader sees the page in the fallback fonts first.
    await page.waitForFunction(() => performance.getEntriesByName('first-contentful-paint').length > 0);
    await expect(page.locator('footer').last()).toBeVisible();
    await twoFrames(page);
    const loaded = () =>
      page.evaluate(() => [...document.fonts].filter(({ status }) => status === 'loaded').map(({ family }) => family));
    expect((await loaded()).join()).not.toMatch(/Schibsted Grotesk-\w+(,|$)/);
    expect(held).toBeGreaterThan(0);
    release();
    await page.waitForLoadState('load');
    await expect.poll(async () => (await loaded()).join()).toMatch(/Schibsted.*JetBrains|JetBrains.*Schibsted/);
    await twoFrames(page);
    const shift = await page.evaluate(() =>
      (window as unknown as { shifts: number[] }).shifts.reduce((sum, value) => sum + value, 0),
    );
    test.info().annotations.push({ type: 'layout shift', description: shift.toFixed(4) });
    expect(shift).toBeLessThan(0.02);
  });
}

test('the start page weighs less than 400 KB with its fonts, all from this site', async ({ page }) => {
  const client = await page.context().newCDPSession(page);
  const sent = new Map<string, { url: string; bytes: number }>();
  const cached: string[] = [];
  client.on('Network.requestWillBeSent', ({ requestId, request }) => sent.set(requestId, { url: request.url, bytes: 0 }));
  client.on('Network.requestServedFromCache', ({ requestId }) => cached.push(requestId));
  client.on('Network.loadingFinished', ({ requestId, encodedDataLength }) => {
    const request = sent.get(requestId);
    if (request) request.bytes = encodedDataLength;
  });
  await client.send('Network.enable');
  await client.send('Network.setCacheDisabled', { cacheDisabled: true });
  // Until the search has loaded too, which starts when the page is idle
  await page.goto(home, { waitUntil: 'networkidle' });
  const requests = [...sent.values()].filter(({ url }) => !url.startsWith('data:'));
  const urls = requests.map(({ url }) => url);
  expect(cached).toEqual([]);
  expect(urls.filter((url) => url.endsWith('.woff2'))).toHaveLength(2);
  expect(urls.filter((url) => new URL(url).origin !== new URL(page.url()).origin)).toEqual([]);
  expect(requests.filter(({ bytes }) => bytes === 0)).toEqual([]);
  const weight = requests.reduce((sum, { bytes }) => sum + bytes, 0);
  test.info().annotations.push({ type: 'weight', description: `${weight} bytes in ${requests.length} requests` });
  expect(weight).toBeLessThan(400_000);
});
