import { expect, test, type Page } from '@playwright/test';

/** "Save as Favorite" in the page of an order, and ordering it again from the dashboard. The API is mocked, with the
 *  rules and the answers of backend/tests/test_favorites.py. */

const USER = {
  id: 'u1', discord_id: '1', discord_username: 'Buyer', role: 'customer', roles: ['customer'], is_guild_member: true, has_seen_walkthrough: true,
};
const ORDER = {
  id: 'order-1', order_number: 'WOW-0042', customer_id: 'u1', booster_id: null, advertiser_id: null, service_id: '00000000-0000-0000-0000-000000000099',
  service_name: 'Mythic+ 10', bundle_id: null, status: 'completed', total_gold: 3200, needs_price: false, paid_with_balance: false, gold_paid: 3200,
  character_name: 'Peón', character_realm: "Quel'Thalas", character_class: 'Druid', faction: 'horde', region: 'us',
  selected_options: { 'Key Level': '12', 'Extra Runs': 2 }, notes: null, required_boosters: 1, created_at: '2026-12-20T10:00:00', updated_at: '2026-12-20T10:00:00',
};

async function open(page: Page, path: string, { order = {}, refuse }: { order?: object; refuse?: object } = {}) {
  const favorites: Record<string, unknown>[] = [];
  const saved: unknown[] = [];
  const reordered: string[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const method = route.request().method();
    if (pathname === '/customer/favorites' && method === 'POST') {
      const body = route.request().postDataJSON();
      saved.push(body);
      if (refuse) return route.fulfill({ status: 400, json: refuse });
      favorites.push({ ...body, id: 'fav-1', service_name: 'Mythic+ 10', times_used: 0, last_used_at: null, required_boosters: 1, created_at: '2026-12-27T10:00:00' });
      return route.fulfill({ json: favorites[0] });
    }
    if (pathname === '/customer/favorites/fav-1/reorder' && method === 'POST') {
      reordered.push(pathname);
      return route.fulfill({ json: { success: true, order_id: 'order-2', order_number: 'WOW-0043', total_gold: 3200 } });
    }
    const answers: Record<string, unknown> = {
      '/auth/me': USER, '/orders/lookup/WOW-0042': { ...ORDER, ...order }, '/customer/favorites': favorites,
      '/orders/': { orders: [], total: 0, page: 1, page_size: 20 },
    };
    await route.fulfill(pathname in answers ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return { saved, reordered };
}

const star = (page: Page) => page.getByRole('button', { name: 'Save as Favorite' });

async function save(page: Page, name: string) {
  await star(page).click();
  await page.getByPlaceholder('Mythic+ 10 - Peón').fill(name);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
}

test('an order is saved as a favourite and ordered again', async ({ page }) => {
  const { saved, reordered } = await open(page, '/lookup?order=WOW-0042');

  await save(page, ' My weekly key ');

  await expect(page.getByRole('button', { name: 'Saved to Favorites' })).toBeVisible();
  expect(saved).toEqual([{
    name: 'My weekly key', service_id: ORDER.service_id, character_name: 'Peón', character_realm: "Quel'Thalas", character_class: 'Druid',
    faction: 'horde', region: 'us', selected_options: { 'Key Level': '12', 'Extra Runs': 2 },
  }]);

  await page.evaluate(() => { history.pushState({}, '', '/dashboard'); dispatchEvent(new PopStateEvent('popstate')); });
  await expect(page.getByText('Quick Reorder (1)')).toBeVisible();
  await expect(page.getByText('My weekly key')).toBeVisible();
  await page.getByRole('button', { name: 'Reorder', exact: true }).click();

  await expect(page).toHaveURL('/lookup?order=WOW-0043');
  await expect(page.getByText('Order WOW-0043 created')).toBeVisible();
  expect(reordered).toHaveLength(1);
});

test('the customer reads why it was not saved', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { refuse: { detail: 'Maximum 20 favorites allowed' } });

  await save(page, 'One more');

  await expect(page.getByText('Maximum 20 favorites allowed')).toBeVisible();
  await expect(page.getByText('Please try again')).toHaveCount(0);
});

const BUNDLE_NOTES = '[BUNDLE ORDER: Weekly pack]\n\nIncluded services:\n- 1x Mythic+ 10';

for (const [name, order] of Object.entries({
  'an order of a bundle': { bundle_id: 'bundle-1', notes: BUNDLE_NOTES },
  // Made before the orders kept their bundle, or the bundle was deleted later.
  'an order of a bundle that only its notes say': { bundle_id: null, notes: BUNDLE_NOTES },
})) {
  test(`${name} is not offered: a favourite is one service, at its own price`, async ({ page }) => {
    await open(page, '/lookup?order=WOW-0042', { order: { ...order, selected_options: null } });

    await expect(page.getByRole('heading', { name: 'WOW-0042' })).toBeVisible();
    await expect(star(page)).toHaveCount(0);
  });
}

test('the notes of a customer do not stop an order from being saved', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { order: { notes: 'After 20:00, please' } });

  await expect(star(page)).toBeVisible();
});
