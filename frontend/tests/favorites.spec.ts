import { expect, test, type Page } from '@playwright/test';

/** "Save as Favorite" in the page of an order, and ordering it again from the dashboard: it opens the window of the order, filled in and with
 *  its price, as Reorder does in My Orders. The API is mocked, with the rules and the answers of backend/tests/test_favorites.py. */

const USER = {
  id: 'u1', discord_id: '1', discord_username: 'Buyer', role: 'customer', roles: ['customer'], is_guild_member: true, has_seen_walkthrough: true,
};
const ORDER = {
  id: 'order-1', order_number: 'WOW-0042', customer_id: 'u1', booster_id: null, advertiser_id: null, service_id: '00000000-0000-0000-0000-000000000099',
  service_name: 'Mythic+ 10', bundle_id: null, status: 'completed', total_gold: 3200, needs_price: false, paid_with_balance: false, gold_paid: 3200,
  character_name: 'Peón', character_realm: "Quel'Thalas", character_class: 'Druid', faction: 'horde', region: 'us',
  selected_options: { 'Key Level': '12', 'Extra Runs': 2 }, notes: null, required_boosters: 1, created_at: '2026-12-20T10:00:00', updated_at: '2026-12-20T10:00:00',
};
const SERVICE = {
  id: ORDER.service_id, name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: 'One key.', plain_description: 'One key', price_eu: 3000, price_us: 3000, price_kr: 3000, price_tw: 3000,
  is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00', estimated_minutes: 60, game: null,
  options: [
    { id: 'o1', name: 'Key Level', option_type: 'select', choices: { items: [{ value: '10', label: '+10', price_modifier: 1 }, { value: '12', label: '+12', price_modifier: 1.1 }] }, is_required: true, min_value: null, max_value: null, sort_order: 1, price_per_unit: null, boolean_price: null },
    { id: 'o2', name: 'Extra Runs', option_type: 'number', choices: null, is_required: false, min_value: null, max_value: 5, sort_order: 2, price_per_unit: 100, boolean_price: null },
  ],
};

async function open(page: Page, path: string, { order = {}, refuse, service = {}, favorites = [] }: { order?: object; refuse?: object; service?: object; favorites?: object[] } = {}) {
  const saved: unknown[] = [];
  const ordered: any[] = [];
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
    if (pathname === '/orders/' && method === 'POST') {
      ordered.push(route.request().postDataJSON());
      return route.fulfill({ json: { ...ORDER, id: 'order-2', order_number: 'WOW-0043', status: 'pending' } });
    }
    expect(pathname).not.toContain('/reorder');  // nothing orders it by itself
    const answers: Record<string, unknown> = {
      '/auth/me': USER, '/orders/lookup/WOW-0042': { ...ORDER, ...order }, '/customer/favorites': favorites,
      '/orders/': { orders: [], total: 0, page: 1, page_size: 20 }, [`/services/${SERVICE.id}`]: { ...SERVICE, ...service },
      [`/services/${SERVICE.id}/price`]: { total_gold: 3500, full_price: 3500, sale_name: null }, '/customer/characters': [], '/orders/lookup/WOW-0043': { ...ORDER, order_number: 'WOW-0043' },
    };
    await route.fulfill(pathname in answers ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return { saved, ordered };
}

const star = (page: Page) => page.getByRole('button', { name: 'Save as Favorite' });

async function save(page: Page, name: string) {
  await star(page).click();
  await page.getByPlaceholder('Mythic+ 10 - Peón').fill(name);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
}

const reorder = (page: Page) => page.getByRole('button', { name: 'Reorder', exact: true });
const window_ = (page: Page) => page.getByRole('dialog', { name: 'Place Order' });
const FAVOURITE = {
  id: 'fav-1', name: 'My weekly key', service_id: SERVICE.id, service_name: SERVICE.name, character_name: 'Peón', character_realm: "Quel'Thalas", character_class: 'druid', faction: 'horde',
  region: 'us', selected_options: { 'Key Level': '12', 'Extra Runs': 2 }, times_used: 3, last_used_at: null, required_boosters: 1, created_at: '2026-12-27T10:00:00',
};

test('an order is saved as a favourite, and Reorder opens its window filled in and with its price', async ({ page }) => {
  const { saved, ordered } = await open(page, '/lookup?order=WOW-0042');

  await save(page, ' My weekly key ');

  await expect(page.getByRole('button', { name: 'Saved to Favorites' })).toBeVisible();
  expect(saved).toEqual([{
    name: 'My weekly key', service_id: ORDER.service_id, character_name: 'Peón', character_realm: "Quel'Thalas", character_class: 'Druid',
    faction: 'horde', region: 'us', selected_options: { 'Key Level': '12', 'Extra Runs': 2 },
  }]);

  await page.evaluate(() => { history.pushState({}, '', '/dashboard'); dispatchEvent(new PopStateEvent('popstate')); });
  await expect(page.getByText('Quick Reorder (1)')).toBeVisible();
  await expect(page.getByText('My weekly key')).toBeVisible();
  await reorder(page).click();

  await expect(page).toHaveURL(`/service/${SERVICE.id}`);
  await expect(window_(page)).toContainText('Reordering from your favorite “My weekly key”. Prices reflect current rates.');
  await expect(window_(page).getByLabel(/character name/i)).toHaveValue('Peón');
  await expect(window_(page).getByLabel(/realm/i)).toHaveValue("Quel'Thalas");
  await expect(window_(page).getByRole('radio', { name: 'US', exact: true })).toBeChecked();
  await expect(window_(page).getByRole('radio', { name: 'Horde', exact: true })).toBeChecked();
  await expect(window_(page).getByRole('button', { name: 'Order for 3,500g' })).toBeEnabled();
  expect(ordered).toEqual([]);

  await window_(page).getByRole('button', { name: 'Order for 3,500g' }).click();

  await expect(page).toHaveURL('/lookup?order=WOW-0043');
  await expect(page.getByText('Order WOW-0043 created')).toBeVisible();
  expect(ordered).toHaveLength(1);
  expect(ordered[0]).toMatchObject({
    favorite_id: 'fav-1', service_id: SERVICE.id, character_name: 'Peón', character_realm: "Quel'Thalas", faction: 'horde', region: 'us',
    selected_options: { 'Key Level': '12', 'Extra Runs': 2 }, expected_price: 3500, expected_to_pay: 3500,
  });
  expect(ordered[0].reorder_from_id).toBeUndefined();
});

test('the name of a favourite can be long and without spaces, and the window still fits a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, '/dashboard', { favorites: [{ ...FAVOURITE, name: 'K'.repeat(100) }] });
  await reorder(page).click();

  await expect(window_(page)).toContainText('K'.repeat(100));
  expect(await page.getByTestId('reorder-banner').evaluate((banner) => banner.scrollWidth <= banner.clientWidth)).toBe(true);
  expect(await window_(page).locator('.overflow-y-auto').first().evaluate((box) => box.scrollWidth <= box.clientWidth)).toBe(true);
});

test('leaving the window orders nothing, and it is not open again when the page is loaded', async ({ page }) => {
  const { ordered } = await open(page, '/dashboard', { favorites: [FAVOURITE] });
  await reorder(page).click();
  await window_(page).getByRole('button', { name: 'Close order form' }).click();

  await expect(window_(page)).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Mythic+ 10', level: 1 })).toBeVisible();
  await expect(window_(page)).toHaveCount(0);
  expect(ordered).toEqual([]);
});

test('a favourite with something that the service has no more is ordered without it, once they choose what it needs', async ({ page }) => {
  const { ordered } = await open(page, '/dashboard', { favorites: [{ ...FAVOURITE, selected_options: { 'Key Level': '15', Gone: true } }] });
  await reorder(page).click();

  await expect(window_(page).getByLabel(/character name/i)).toHaveValue('Peón');
  await expect(window_(page).getByLabel(/key level/i)).toHaveValue('');
  await window_(page).getByRole('button', { name: /^Order for/ }).click();
  await expect(window_(page)).toContainText('Key Level is required');
  expect(ordered).toEqual([]);

  await window_(page).getByLabel(/key level/i).selectOption('10');
  await window_(page).getByRole('button', { name: 'Order for 3,500g' }).click();
  await expect.poll(() => ordered.length).toBe(1);
  expect(ordered[0].selected_options).toEqual({ 'Key Level': '10' });
});

test('a favourite of a service that is not sold any more says so', async ({ page }) => {
  await open(page, '/dashboard', { favorites: [FAVOURITE], service: { is_active: false } });
  await reorder(page).click();

  await expect(page.getByRole('heading', { name: 'Service Unavailable' })).toBeVisible();
  await expect(page.getByText('The service of your favorite has been discontinued.')).toBeVisible();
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
