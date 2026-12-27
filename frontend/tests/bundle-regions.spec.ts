import { expect, test, type Page } from '@playwright/test';

/** A bundle has a price for each region, and is not sold where it has none or when it is over. The API is mocked. */

const PRICES: Record<string, number> = { eu: 120000, us: 108000, kr: 0, tw: 0 };
const BUNDLE = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Three keys.', image_url: null, discount_type: 'flat', discount_value: 20000,
  price_eu: PRICES.eu, price_us: PRICES.us, is_active: true, starts_at: null, ends_at: null, max_purchases: null, times_purchased: 6,
  is_available: true, game_id: 'game-1',
  items: [{ id: 'item-1', service_id: 's1', service_name: 'Mythic+ 10', service_description: '', quantity: 3, preset_options: null }],
};
const USER = {
  id: 'u1', discord_id: '1', discord_username: 'Buyer', role: 'customer', roles: ['customer'], is_guild_member: true, has_seen_walkthrough: true,
};
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, is_active: true, sort_order: 1, service_count: 1, image_url: null };

async function open(page: Page, path: string, { soldOut = false } = {}) {
  let left = true;
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    // As the API: the price is the one of the region that was asked for.
    const bundle = { ...BUNDLE, price: PRICES[searchParams.get('region') ?? 'eu'], is_available: left };
    if (soldOut && pathname === '/orders/' && route.request().method() === 'POST') {
      left = false;
      await route.fulfill({ status: 400, json: { detail: 'This bundle is sold out' } });
      return;
    }
    const answers: Record<string, unknown> = {
      '/auth/me': USER, '/games': [GAME], '/marketing/bundles': { bundles: [bundle] }, '/marketing/bundles/bundle-1': bundle,
      '/marketing/flash-sales': { flash_sales: [] },
      '/customer/discount-preview': { discount_percentage: 3, tier_display: 'Silver', color: '#C0C0C0' },
    };
    await route.fulfill({ json: answers[pathname] ?? [] });
  });
  await page.goto(path);
}

const region = (page: Page, name: string) => page.getByRole('button', { name: `${name} region` });
const order = (page: Page) => page.getByRole('button', { name: /Order This Bundle|Order for/ });
const NO_PRICE = /(?<![\d,])0g/;
/** The price that search engines read, if the page gives one. */
const pricesForSearch = async (page: Page) =>
  (await page.locator('script[type="application/ld+json"]').allTextContents())
    .map((text) => JSON.parse(text)).filter((data) => data['@type'] === 'Product').map((data) => data.offers?.price ?? null);

test('the page of a bundle says where it is not sold, instead of 0g', async ({ page }) => {
  await open(page, '/bundle/bundle-1?region=kr');

  await expect(page.getByText('This bundle is not available in the KR region')).toBeVisible();
  await expect(order(page)).toHaveCount(0);
  await expect(page.getByText(NO_PRICE)).toHaveCount(0);
  await expect(page.getByText(/You save|SAVE|Regular Price|at checkout/)).toHaveCount(0);
  expect(await pricesForSearch(page)).toEqual([null]);

  await region(page, 'US').click();

  await expect(page.getByText('108,000g', { exact: true })).toBeVisible();
  await expect(page.getByText('SAVE 20,000g', { exact: true })).toBeVisible();
  await expect(order(page)).toBeEnabled();
  await expect(page.getByText('not available')).toHaveCount(0);
  expect(await pricesForSearch(page)).toEqual(['108000']);
});

test('a form that was open cannot order in a region without a price', async ({ page }) => {
  await open(page, '/bundle/bundle-1');
  await order(page).click();
  await page.getByPlaceholder('Your character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Illidan');
  await expect(order(page)).toBeEnabled();

  await region(page, 'TW').click();

  await expect(page.getByText('This bundle is not available in the TW region')).toBeVisible();
  await expect(order(page)).toHaveCount(0);

  // What was written is still there when the customer goes back.
  await region(page, 'EU').click();
  await expect(page.getByPlaceholder('Your character name')).toHaveValue('Thrall');
  await expect(page.getByRole('button', { name: 'Order for 120,000g' })).toBeEnabled();
});

test('a bundle that somebody else bought while the form was open is no longer offered', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { soldOut: true });
  await order(page).click();
  await page.getByPlaceholder('Your character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Illidan');
  await order(page).click();

  await expect(page.getByText('Failed to create order: This bundle is sold out')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Currently Unavailable' })).toBeDisabled();
  await expect(order(page)).toHaveCount(0);
});

for (const path of ['/bundles', '/services?game=game-1&category=bundles']) {
  test(`its card in ${path.split('?')[0]} has the price of the chosen region`, async ({ page }) => {
    await open(page, path);
    const card = page.locator('.card').filter({ hasText: 'Weekly Pack' });
    await expect(card.getByText('120,000g', { exact: true })).toBeVisible();

    await region(page, 'US').click();
    await expect(card.getByText('108,000g', { exact: true })).toBeVisible();
    await expect(card).toContainText('SAVE 20,000g');

    await region(page, 'KR').click();
    await expect(card.getByText('Not available in KR')).toBeVisible();
    await expect(card.getByText(NO_PRICE)).toHaveCount(0);
    await expect(card).not.toContainText('SAVE');
    await expect(card.getByRole('link', { name: 'View Bundle' })).toBeVisible();

    // The page of the bundle opens in the same region.
    await card.getByRole('link', { name: 'View Bundle' }).click();
    await expect(page.getByText('This bundle is not available in the KR region')).toBeVisible();
  });
}
