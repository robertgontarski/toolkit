import { readFileSync } from 'node:fs';
import { expect, type Page, test } from '@playwright/test';
import sharp from 'sharp';

const home = '/toolkit/';

type Colour = [number, number, number];
const white: Colour = [255, 255, 255];
const yellow: Colour = [255, 194, 26]; // the hard hat
const violet: Colour = [157, 92, 255]; // the front of the cube, which is the face
const dark: Colour = [11, 7, 18]; // the eyes and the outline

const near = (one: Colour, other: Colour) => one.every((part, i) => Math.abs(part - (other[i] ?? 0)) <= 24);

/** Shows one drawing alone in the corner of a white page, and reads its points. */
async function alone(page: Page, markup: string, width: number, height: number) {
  await page.setContent(`<body style="margin: 0; background: #fff">${markup}</body>`);
  await page.locator('img').evaluateAll((images: HTMLImageElement[]) => Promise.all(images.map((image) => image.decode())));
  const png = await page.screenshot({ clip: { x: 0, y: 0, width: Math.ceil(width), height: Math.ceil(height) } });
  const { data, info } = await sharp(png).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const points = Array.from({ length: info.width * info.height }, (_, i) => {
    const at = i * info.channels;
    const colour: Colour = [data[at] ?? 0, data[at + 1] ?? 0, data[at + 2] ?? 0];
    return { x: i % info.width, y: Math.floor(i / info.width), colour };
  });
  return { width: info.width, height: info.height, points };
}

/** The edges of a picture on which something is drawn. */
function touched({ width, height, points }: Awaited<ReturnType<typeof alone>>) {
  const drawn = points.filter(({ colour }) => colour.some((part) => part !== 255));
  return [
    drawn.some(({ x }) => x === 0) && 'left',
    drawn.some(({ y }) => y === 0) && 'top',
    drawn.some(({ x }) => x === width - 1) && 'right',
    drawn.some(({ y }) => y === height - 1) && 'bottom',
  ].filter(Boolean);
}

/** The mascot of the banner, cut to the frame that the site gives it. */
const banner = readFileSync(new URL('../../assets/mascot.svg', import.meta.url), 'utf8').replace(
  /<svg[^>]*>/,
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-44 5 814 715">',
);

for (const { where, logo } of [
  { where: 'header', logo: '.top .brand svg' },
  { where: 'footer', logo: '.foot .brand svg' },
]) {
  for (const { window, width, height } of [
    { window: 1440, width: 58, height: 51 },
    { window: 375, width: 50, height: 44 },
    { window: 374, width: 44, height: 39 },
    { window: 320, width: 44, height: 39 },
  ]) {
    test(`the logo in the ${where} is the whole mascot of the banner, window ${window} px wide`, async ({ page }) => {
      await page.setViewportSize({ width: window, height: 900 });
      await page.goto(home);
      const shown = await page.locator(logo).evaluate((svg: SVGSVGElement) => {
        const { width, height } = svg.getBoundingClientRect();
        return { markup: svg.outerHTML, width: Math.round(width), height: Math.round(height) };
      });
      expect([shown.width, shown.height]).toEqual([width, height]);

      const sized = (markup: string) =>
        markup.replace('<svg', `<svg style="display: block; width: ${width}px; height: ${height}px"`);
      const picture = await alone(page, sized(shown.markup), width, height);
      expect(picture.points.filter(({ colour }) => !near(colour, white)).length).toBeGreaterThan(200);
      expect(touched(picture)).toEqual([]);
      // every part of it and their order, from the boots to the wrench
      const wanted = await alone(page, sized(banner), width, height);
      expect(picture.points).toEqual(wanted.points);
    });
  }
}

for (const { window, brand } of [
  { window: 320, brand: 44 },
  { window: 390, brand: 44 },
  { window: 800, brand: 44 },
  { window: 1440, brand: 51 },
]) {
  test(`the logo does not make the header higher, ${window} px wide`, async ({ page }) => {
    await page.setViewportSize({ width: window, height: 900 });
    await page.goto(home);
    const height = (selector: string) => page.locator(selector).evaluate((each) => each.getBoundingClientRect().height);
    expect(await height('.top')).toBe(68);
    expect(await height('.top .brand')).toBeCloseTo(brand, 0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0);
  });
}

/** The icon that the start page names for its tab, as large as a tab draws it. */
async function tabIcon(page: Page) {
  await page.goto(home);
  const address = await page.locator('link[rel="shortcut icon"]').getAttribute('href');
  return alone(page, `<img src="${address}" width="16" height="16" alt="" style="display: block">`, 16, 16);
}

test('the icon of the tab stays clear of every edge at 16 px', async ({ page }) => {
  expect(touched(await tabIcon(page))).toEqual([]);
});

test('the icon of the tab shows the hard hat, the face and two eyes at 16 px', async ({ page }) => {
  const { width, points } = await tabIcon(page);
  const count = (wanted: Colour, from: number, to: number) =>
    points.filter(({ y, colour }) => y >= from && y < to && near(colour, wanted)).length;
  expect(count(yellow, 0, 8), 'points of the hard hat').toBeGreaterThanOrEqual(16);
  expect(count(violet, 8, 16), 'points of the face').toBeGreaterThanOrEqual(16);

  // An eye is a dark field with nothing but face around it, so two that ran together would count once.
  const seen = new Set<number>();
  const eyes: number[] = [];
  points.forEach(({ colour }, start) => {
    if (seen.has(start) || !near(colour, dark)) return;
    seen.add(start);
    const field = [start];
    let inFace = true;
    // The loop also walks over the points it adds.
    for (const i of field) {
      for (const next of [i - width, i + width, i % width ? i - 1 : -1, (i + 1) % width ? i + 1 : -1]) {
        const other = points[next];
        if (!other) inFace = false;
        else if (near(other.colour, dark)) {
          if (!seen.has(next)) field.push(next);
          seen.add(next);
        } else if (!near(other.colour, violet)) inFace = false;
      }
    }
    if (inFace) eyes.push(field.length);
  });
  expect(eyes, 'points of each eye').toHaveLength(2);
  for (const size of eyes) expect(size).toBeGreaterThanOrEqual(4);
});
