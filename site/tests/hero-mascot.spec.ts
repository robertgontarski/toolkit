import { expect, type Page, test } from '@playwright/test';

const home = '/toolkit/';
const waving = ['arm', 'arm', 'eye', 'eye']; // the arm in both layers, the two eyes behind the question

/** What the CSS animations of the page move. The transitions of the question are not among them. */
const moving = (page: Page) =>
  page.evaluate(() =>
    document
      .getAnimations()
      .filter((each) => each instanceof CSSAnimation)
      .map((each) => (each.effect as KeyframeEffect).target?.getAttribute('class')?.split(' ')[0] ?? '')
      .sort(),
  );

/** The drawings have made their movement and stand. */
async function still(page: Page) {
  await expect.poll(() => moving(page), { timeout: 5000 }).toEqual([]);
  await expect(page.locator('.held')).not.toHaveAttribute('data-moving');
}

/** The turn of the arm in both layers, read at one moment in the middle of the movement. */
const turns = (page: Page) =>
  page
    .waitForFunction(() => {
      const read = [...document.querySelectorAll('.held .arm')].map((arm) => {
        const { a, b } = new DOMMatrix(getComputedStyle(arm).transform);
        return (Math.atan2(b, a) * 180) / Math.PI;
      });
      return read.some((turn) => Math.abs(turn) > 3) && read;
    })
    .then((handle) => handle.jsonValue() as Promise<number[]>);

test('on arrival the eyes blink twice, the arm waves, and all is over within 3 s', async ({ page }) => {
  await page.goto(home, { waitUntil: 'domcontentloaded' });
  expect(await moving(page)).toEqual(waving);

  const seen = await page.evaluate(() => {
    const animations = document.getAnimations().filter((each) => each instanceof CSSAnimation);
    const ends = animations.map((each) => Number(each.effect?.getComputedTiming().endTime));
    const arm = document.querySelector<SVGGElement>('.behind .arm')!;
    const eyes = [...document.querySelectorAll('.behind .eye')];
    // where the shoulder of the drawing lands, with and without the turn of the arm
    const shoulder = (group: SVGGraphicsElement) => new DOMPoint(455, 455).matrixTransform(group.getScreenCTM()!);
    const open = eyes.map((eye) => eye.getBoundingClientRect().height);
    const turn: number[] = [];
    const lids: number[][] = eyes.map(() => []);
    let drift = 0;
    for (const each of animations) each.pause();
    for (let time = 0; time < Math.max(...ends); time += 20) {
      for (const each of animations) each.currentTime = time;
      const { a, b } = new DOMMatrix(getComputedStyle(arm).transform);
      turn.push((Math.atan2(b, a) * 180) / Math.PI);
      eyes.forEach((eye, i) => lids[i]!.push(eye.getBoundingClientRect().height / open[i]!));
      const [turned, resting] = [shoulder(arm), shoulder(arm.parentNode as SVGGraphicsElement)];
      drift = Math.max(drift, Math.hypot(turned.x - resting.x, turned.y - resting.y));
    }
    return { ends, turn, lids, drift };
  });

  for (const end of seen.ends) expect(end).toBeLessThanOrEqual(3000);
  // where the arm starts, turns back and stops
  const turning = seen.turn
    .map((turn) => Math.round(turn) || 0) // never -0
    .filter((turn, i, all) => turn !== all[i - 1])
    .filter((turn, i, all) => i === 0 || i === all.length - 1 || (turn - all[i - 1]!) * (all[i + 1]! - turn) < 0);
  expect(turning).toEqual([0, -10, 5, -10, 0]);
  expect(seen.drift, 'the arm turns around the shoulder').toBeLessThan(0.5);
  for (const lid of seen.lids) {
    expect(Math.min(...lid)).toBeCloseTo(0.1, 1);
    expect(lid.filter((open, i) => open < 0.5 && lid[i - 1]! >= 0.5), 'blinks').toHaveLength(2);
  }
});

test('after the movement nothing moves any more', async ({ page }) => {
  await page.goto(home, { waitUntil: 'domcontentloaded' });
  expect(await moving(page)).toEqual(waving);
  await still(page);
  const look = () => page.locator('.held').screenshot();
  const before = await look();
  await page.waitForTimeout(500);
  expect((await look()).equals(before)).toBe(true);
});

test('the mouse on the drawing repeats the movement, on an answer of the question it does not', async ({ page }) => {
  await page.goto(home);
  await still(page);

  await page.locator('.dialog label').nth(1).hover();
  await page.locator('.dialog label').nth(1).click();
  // read once: an assertion that retries would wait until a movement is over
  expect(await moving(page)).toEqual([]);

  await page.locator('.held .behind').hover();
  expect(await moving(page)).toEqual(waving);
  const [behind, front] = await turns(page);
  expect(front).toBeCloseTo(behind!, 3);
  await still(page);
});

test('both layers of the arm turn together on arrival', async ({ page }) => {
  await page.goto(home, { waitUntil: 'domcontentloaded' });
  const [behind, front] = await turns(page);
  expect(front).toBeCloseTo(behind!, 3);
});

test.describe('on a touch screen', () => {
  test.use({ hasTouch: true });

  test('a tap on the drawing does not repeat the movement', async ({ page }) => {
    await page.goto(home, { waitUntil: 'domcontentloaded' });
    expect(await moving(page)).toEqual(waving);
    await still(page);
    await page.locator('.held .behind').tap();
    expect(await moving(page)).toEqual([]);
  });
});

test('a script that comes after the movement still lets the mouse repeat it', async ({ page }) => {
  let held = 0;
  await page.route(`**${home}`, async (route) => {
    const response = await route.fetch();
    // Every script of the page starts later than the movement ends.
    const body = (await response.text()).replaceAll(/<script type="module"([^>]*)>/g, (_, rest: string) => {
      held++;
      return `<script type="module"${rest}>await new Promise((done) => setTimeout(done, 3500));`;
    });
    await route.fulfill({ response, body });
  });
  await page.goto(home);
  expect(held).toBeGreaterThan(0);
  await still(page);
  await page.locator('.held .behind').hover();
  expect(await moving(page)).toEqual(waving);
});

test('in the dark theme the drawing behind the question keeps its light outline', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto(home);
  const filter = (layer: string) => page.locator(`.held .${layer}`).evaluate((each) => getComputedStyle(each).filter);
  expect(await filter('behind')).toContain('drop-shadow(rgb(196, 161, 255) 2px 0px 0px)');
  expect(await filter('front')).toBe('none');
});

test.describe('with reduced motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' } });

  test('the drawing stands, also under the mouse', async ({ page }) => {
    await page.goto(home, { waitUntil: 'domcontentloaded' });
    await expect(page.locator('.held .arm')).toHaveCount(2);
    await expect(page.locator('.held .eye')).toHaveCount(2);
    expect(await moving(page)).toEqual([]);
    await page.locator('.held .behind').hover();
    expect(await moving(page)).toEqual([]);
  });
});

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false });

  test('the drawing moves on arrival too', async ({ page }) => {
    await page.goto(home, { waitUntil: 'domcontentloaded' });
    expect(await moving(page)).toEqual(waving);
  });
});

test('the page does not scroll sideways at 320 px while the drawing moves', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto(home, { waitUntil: 'domcontentloaded' });
  expect(await moving(page)).toEqual(waving);
  const widest = await page.evaluate(() => {
    const animations = document.getAnimations().filter((each) => each instanceof CSSAnimation);
    for (const each of animations) each.pause();
    let widest = 0;
    for (let time = 0; time < 2400; time += 50) {
      for (const each of animations) each.currentTime = time;
      widest = Math.max(widest, document.documentElement.scrollWidth - innerWidth);
    }
    return widest;
  });
  expect(widest).toBeLessThanOrEqual(0);
});

test('behind the question it has neither legs nor a belt', async ({ page }) => {
  await page.goto(home);
  await expect(page.locator('.held .mascot')).toHaveCount(2);
  const brown = await page.locator('.held .mascot [fill="#B5652B"], .held .mascot [fill="#8A4B1F"]').count();
  expect(brown).toBe(0);
});
