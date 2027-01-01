import { expect, test, type Page } from '@playwright/test';
import { fitsTheScreen, open } from './shop';

/** The home page says only what is true: no number, review or notice that nobody counted, wrote or did. */

const review = (n: number, comment: string, customer_name = `Customer ${n}`) => ({
  id: `r-${n}`, order_id: `o-${n}`, rating: 1 + (n % 5), comment, is_public: true, customer_name, booster_id: 'b-1', booster_name: 'Ana', team_size: 1,
  service_name: 'Mythic+ 10', created_at: '2026-12-20T10:00:00', updated_at: null, is_verified: true,
});
const reviews = (page: Page) => page.getByRole('region', { name: 'Reviews' });
const LONG = 'Ñandúàéîõü'.repeat(12);

/** As somebody who reads all of it: what appears while the page goes down, too. */
async function readAll(page: Page) {
  await expect(page.getByRole('heading', { name: 'Our Services' })).toBeAttached();
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += 300) {
      window.scrollTo(0, y);
      await new Promise(requestAnimationFrame);
    }
  });
  return page.getByRole('main').innerText();
}

test('it asks for no seasonal event, and only a page that shows the games asks for them or keeps one', async ({ page }) => {
  const { asked } = await open(page, '/', { user: null });
  await readAll(page);
  await expect.poll(() => asked.filter(({ path }) => path === '/marketing/flash-sales').length).toBeGreaterThan(0);
  const paths = () => asked.map(({ path }) => path);

  expect(paths().filter((path) => path.includes('event') || path === '/games')).toEqual([]);
  expect(await page.evaluate(() => localStorage.getItem('selectedGameId'))).toBeNull();

  await page.goto('/services');
  await expect.poll(paths).toContain('/games');
  await expect(page.getByText('Mythic+ 10').first()).toBeVisible();
});

for (const width of [390, 768, 1366]) {
  test(`without reviews nor boosters it is whole at ${width} px, and has no number that the API did not give`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await open(page, '/', { user: null });

    const text = await readAll(page);

    expect(text.match(/\d[\d.,/]*\+?/g)).toEqual(['1800']);  // "any rating from 1800 to Gladiator"
    expect(text).not.toMatch(/thousands|trust|satisfied/i);
    await expect(reviews(page)).toHaveCount(0);
    // Each part has something under its title, and none is only space
    for (const part of await page.locator('main section').all()) expect((await part.innerText()).trim().split('\n').length).toBeGreaterThan(1);
    const [above, title] = [page.getByText("We're Hiring"), page.getByRole('heading', { name: 'Our Services' })];
    expect((await title.boundingBox())!.y - (await above.boundingBox())!.y).toBeLessThan(300);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const width of [768, 1366]) {
  test(`the services have the same height, and the boosters are in the same card, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await open(page, '/', { user: null, answers: { '/customer/boosters': ['Ana', 'Bea'].map((discord_username) => ({
      id: discord_username, discord_username, discord_avatar: null, booster_bio: null, booster_specialties: [], total_completed: 1, average_rating: 5, is_available: true, badges: [],
    })) } });
    const main = page.getByRole('main'), services = main.getByRole('link').filter({ has: page.getByRole('heading', { level: 3 }) }).filter({ hasText: /Dungeons|Raid Boosts|PvP Services/ });
    const booster = main.getByRole('link').filter({ has: page.getByRole('heading', { name: 'Ana' }) });
    await expect(services).toHaveCount(3);
    await expect(booster).toBeVisible();

    const heights = await services.evaluateAll((all) => all.map((one) => Math.round(one.getBoundingClientRect().height)));
    expect(new Set(heights).size, heights.join()).toBe(1);
    const card = (one: Element) => { const { borderTopColor, borderTopWidth, backgroundColor, borderTopLeftRadius, paddingTop } = getComputedStyle(one); return { borderTopColor, borderTopWidth, backgroundColor, borderTopLeftRadius, paddingTop }; };
    expect(await booster.evaluate(card)).toEqual(await services.first().evaluate(card));
  });
}

test('it does not say that somebody has just bought something', async ({ page }) => {
  await page.clock.install();
  const { asked } = await open(page, '/', { user: null, answers: { '/orders/recent-purchases': [{ name: 'Tes***', service: 'Mythic+ 10' }] } });
  await expect(page.getByRole('heading', { name: 'Our Services' })).toBeAttached();

  // The first one came after six seconds. A jump, and not each frame of a minute: the page moves all the time
  await page.clock.fastForward(60_000);

  await expect(page.locator('[data-sonner-toast]')).toHaveCount(0);
  expect(asked.map(({ path }) => path).filter((path) => path.startsWith('/orders'))).toEqual([]);
});

for (const many of [1, 3, 8]) {
  test(`${many} real ${many === 1 ? 'review is' : 'reviews are'} read once each, and they fit`, async ({ page }) => {
    const said = [review(1, 'Fast and kind', 'Zoë Ñúñez'), review(2, LONG, LONG.slice(0, 32)), ...[3, 4, 5, 6, 7, 8].map((n) => review(n, `Said by ${n}`))].slice(0, many);
    const { asked } = await open(page, '/', { user: null, answers: { '/customer/reviews': said } });

    await expect(reviews(page).getByRole('listitem')).toHaveCount(many);
    const first = reviews(page).getByRole('listitem').first();
    await expect(first).toContainText('Fast and kind');
    await expect(first).toContainText('Zoë Ñúñez');
    await expect(first.getByRole('img', { name: '2 of 5 stars' })).toBeVisible();
    // With a few there is only what was written. With many they go round, and the ones that come again are not read again
    await expect(reviews(page).getByText('Fast and kind')).toHaveCount(many < 5 ? 1 : 4);

    for (const width of [390, 768, 1366]) {
      await page.setViewportSize({ width, height: 844 });
      expect(await fitsTheScreen(page)).toBe(true);
      if (many < 5) for (const one of await reviews(page).getByRole('listitem').all()) {
        const { x, width: wide, height } = (await one.boundingBox())!;
        expect(x).toBeGreaterThanOrEqual(0);
        expect(x + wide).toBeLessThanOrEqual(width);
        expect(height).toBeLessThan(260);  // a long one does not push the page down
      }
    }
    expect(asked.some(({ path }) => path === '/customer/reviews')).toBe(true);
  });
}

test('it asks for the reviews that say something', async ({ page }) => {
  const request = page.waitForRequest((one) => one.url().includes('/customer/reviews'));
  await open(page, '/', { user: null });

  expect(new URL((await request).url()).searchParams.get('with_text')).toBe('true');
});

for (const path of ['/service/00000000-0000-0000-0000-000000000099', '/bundle/bundle-1']) {
  test(`${path.split('/')[1] === 'service' ? 'a service' : 'a pack'} promises nothing under its button, and says where to ask`, async ({ page }) => {
    await open(page, path, { user: null });

    await expect(page.getByText('Questions?')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Ask us in Discord' })).toHaveAttribute('href', /discord/);
    await expect(page.getByText(/24\/7|Secure Payment|Fast Delivery|Support on Discord/)).toHaveCount(0);
  });
}
