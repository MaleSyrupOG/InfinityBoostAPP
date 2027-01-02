import { expect, test, type Page } from '@playwright/test';
import { sayWhere } from './shop';

/** A bundle has a price for each region, and is not sold where it has none or when it is over. Its page says what it
 *  has and orders it at the price that it shows. The API is mocked. */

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

async function open(page: Page, path: string, { soldOut = false, bundle: changes = {}, newPrice }: {
  soldOut?: boolean; bundle?: object; newPrice?: number;
} = {}) {
  const sent: Record<string, unknown>[] = [];
  let left = true;
  let price: number | undefined;
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    // As the API: the price is the one of the region that was asked for.
    const asked = PRICES[searchParams.get('region') ?? 'eu'];
    const bundle = { ...BUNDLE, regular_price: asked ? asked + 20000 : null, ...changes, price: price ?? asked, is_available: left };
    const isOrder = pathname === '/orders/' && route.request().method() === 'POST';
    if (isOrder) sent.push(route.request().postDataJSON());
    if (isOrder && newPrice && !price) {
      price = newPrice;
      await route.fulfill({ status: 409, json: { detail: `The price is now ${newPrice.toLocaleString('en-US')}g. Please check it and order again.` } });
      return;
    }
    if (soldOut && isOrder) {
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
  return sent;
}

async function fillCharacter(page: Page) {
  await order(page).click();
  await page.getByPlaceholder('Your character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Illidan');
  await sayWhere(page);
}

const region = (page: Page, name: string) => page.getByRole('button', { name: `${name} region` });
const order = (page: Page) => page.getByRole('button', { name: /Order This Bundle|Order for/ });
const NO_PRICE = /(?<![\d,])0g/;
/** What search engines read of the bundle. The gold of the game is no currency, so it has no price. */
const forSearch = async (page: Page) =>
  (await page.locator('script[type="application/ld+json"]').allTextContents()).map((text) => JSON.parse(text)).filter((data) => data['@type'] === 'Product');

test('the page of a bundle says where it is not sold, instead of 0g', async ({ page }) => {
  await open(page, '/bundle/bundle-1?region=kr');

  await expect(page.getByText('This bundle is not available in the KR region')).toBeVisible();
  await expect(order(page)).toHaveCount(0);
  await expect(page.getByText(NO_PRICE)).toHaveCount(0);
  await expect(page.getByText(/save|Regular Price|at checkout/i)).toHaveCount(0);

  await region(page, 'US').click();

  await expect(page.getByText('108,000g', { exact: true })).toBeVisible();
  await expect(page.getByText('104,760g', { exact: true })).toBeVisible();  // what this customer pays: their tier takes 3% off
  await expect(page.getByText('Save 20,000g', { exact: true })).toBeVisible();
  await expect(order(page)).toBeEnabled();
  await expect(page.getByText('not available')).toHaveCount(0);
  const [read, ...more] = await forSearch(page);
  expect([read.name, typeof read.description, more]).toEqual([BUNDLE.name, 'string', []]);
  expect(JSON.stringify(read)).not.toMatch(/offers|price|currency|XAU|108000/i);
});

test('a form that was open cannot order in a region without a price', async ({ page }) => {
  await open(page, '/bundle/bundle-1');
  await order(page).click();
  await page.getByPlaceholder('Your character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Illidan');
  await sayWhere(page);
  await expect(order(page)).toBeEnabled();

  await page.getByRole('radio', { name: 'TW', exact: true }).click();  // the form asks for it, and goes away with it

  await expect(page.getByText('This bundle is not available in the TW region')).toBeVisible();
  await expect(order(page)).toHaveCount(0);

  // What was written is still there when the customer goes back.
  await region(page, 'EU').click();
  await expect(page.getByPlaceholder('Your character name')).toHaveValue('Thrall');
  await expect(page.getByRole('button', { name: 'Order for 116,400g' })).toBeEnabled();
});

test('a bundle that somebody else bought while the form was open is no longer offered', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { soldOut: true });
  await order(page).click();
  await page.getByPlaceholder('Your character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Illidan');
  await sayWhere(page);
  await order(page).click();

  await expect(page.getByText('Failed to create order: This bundle is sold out')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Currently Unavailable' })).toBeDisabled();
  await expect(order(page)).toHaveCount(0);
});

for (const { discount, saves } of [
  { discount: { discount_type: 'flat', discount_value: 20000 }, saves: 'Save 20,000g' },
  { discount: { discount_type: 'percentage', discount_value: 20, regular_price: 150000 }, saves: 'Save 20%' },
  // What the admin wrote is not what its services cost one by one
  { discount: { discount_type: 'percentage', discount_value: 50, regular_price: 150000 }, saves: 'Save 20%' },
  { discount: { discount_type: 'flat', discount_value: 90000, regular_price: 150000 }, saves: 'Save 30,000g' },
]) {
  test(`the page says a ${discount.discount_type} discount of ${discount.discount_value} as what it is`, async ({ page }) => {
    await open(page, '/bundle/bundle-1', { bundle: discount });

    await expect(page.getByText(/^Save /)).toHaveText([saves]);  // once
    await expect(page.getByText('Regular Price').locator('..')).toContainText(`${('regular_price' in discount ? 150000 : 140000).toLocaleString('en-US')}g`);
  });
}

for (const path of ['/bundle/bundle-1', '/bundles']) {
  test(`without a price for each of its services, ${path} says no regular price and no saving`, async ({ page }) => {
    await open(page, path, { bundle: { regular_price: null } });

    await expect(page.getByText('120,000g', { exact: true }).first()).toBeVisible();
    await expect(page.getByText(/^Save |You save|Regular Price/)).toHaveCount(0);
  });
}

test('the page says how many are left, until when, and how many were sold', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { bundle: { max_purchases: 9, times_purchased: 6, ends_at: '2099-01-15T12:00:00' } });

  await expect(page.getByText('Only 3 of 9 bundles left.')).toBeVisible();
  await expect(page.getByText('Available until Jan 15, 2099')).toBeVisible();
  await expect(page.getByText('Bought 6 times')).toBeVisible();
});

test('a limit that was lowered under what was sold does not say less than none', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { bundle: { max_purchases: 4, times_purchased: 6 } });

  await expect(page.getByText('Only 0 of 4 bundles left.')).toBeVisible();
  await page.goto('/bundles');
  await expect(page.getByText('0 of 4 left')).toBeVisible();
});

test('a price that changed while the form was open is told, not charged', async ({ page }) => {
  const sent = await open(page, '/bundle/bundle-1', { newPrice: 130000 });
  await fillCharacter(page);
  await page.getByRole('button', { name: 'Order for 116,400g' }).click();

  await expect(page.getByText('The price is now 130,000g. Please check it and order again.')).toBeVisible();
  await page.getByRole('button', { name: 'Order for 126,100g' }).click();

  await expect.poll(() => sent.map(({ bundle_id, expected_price }) => [bundle_id, expected_price])).toEqual([
    ['bundle-1', 120000], ['bundle-1', 130000],
  ]);
});

for (const path of ['/bundles', '/services?game=game-1&category=bundles']) {
  test(`its card in ${path.split('?')[0]} has the price of the chosen region`, async ({ page }) => {
    await open(page, path);
    const card = page.locator('.card').filter({ hasText: 'Weekly Pack' });
    // What this customer pays, as on its page: their tier takes 3% off
    await expect(card.getByText('116,400g', { exact: true })).toBeVisible();

    await region(page, 'US').click();
    await expect(card.getByText('104,760g', { exact: true })).toBeVisible();
    await expect(card).toContainText('Save 20,000g');
    await expect(card).toContainText('Silver -3%');

    // The page of the bundle opens in the same region.
    await card.getByRole('link', { name: 'View Bundle' }).click();
    await expect(page.getByText('104,760g', { exact: true })).toBeVisible();
    await page.goBack();

    // Where it is not sold it is not in the shop
    await region(page, 'KR').click();
    await expect(page.getByRole('heading', { name: 'No Bundles in KR Yet' })).toBeVisible();
    await expect(card).toHaveCount(0);
  });
}
