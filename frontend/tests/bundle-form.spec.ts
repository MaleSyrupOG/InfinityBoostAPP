import { test, expect, type Page } from '@playwright/test';

// A bundle can have a limit, a start and an end, and each of them can be taken off again. The API is mocked: it keeps
// UTC without a zone, and what is sent empty is taken off.
test.use({ timezoneId: 'Europe/Madrid' });

const LIMITED = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Three keys.', image_url: null, discount_type: 'flat', discount_value: 20000,
  price_eu: 120000, price_us: 108000, price_kr: 0, price_tw: 0, is_active: true, starts_at: '2027-03-27T19:00:15', ends_at: '2027-03-28T18:00:00',
  max_purchases: 25, times_purchased: 3, game_id: null, is_available: true, required_boosters: 1, role_template: null,
  items: [{ id: 'item-1', service_id: 's1', service_name: 'Mythic+ 10', quantity: 1, preset_options: null }],
};
const SERVICE = {
  id: 's1', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: 'A key', price_eu: 50000, price_us: 50000, price_kr: 0, price_tw: 0,
  is_active: true, options: [], game: null, game_id: null,
};
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};

/** The admin catalogue with this bundle. Returns what the form sends. */
async function openCatalogue(page: Page, bundle: object = LIMITED) {
  const sent: Array<Record<string, unknown>> = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const answers: Record<string, unknown> = {
      '/auth/me': {
        id: 'u1', discord_id: '1', discord_username: 'Admin', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true,
        admin_permissions: ['*'], has_seen_walkthrough: true,
      },
      '/services': [SERVICE], '/marketing/flash-sales/all': { flash_sales: [] }, '/marketing/bundles/all': { bundles: [bundle] },
    };
    if (request.method() !== 'GET') sent.push(request.postDataJSON());
    await route.fulfill({ status: 200, headers: cors, contentType: 'application/json', body: JSON.stringify(answers[path] ?? []) });
  });
  await page.goto('/admin/catalog/services');
  return sent;
}

const form = (page: Page) => page.getByRole('dialog');
const limit = (page: Page) => form(page).getByLabel(/Max Purchases/);
const start = (page: Page) => form(page).getByLabel('Start Time');
const end = (page: Page) => form(page).getByLabel('End Time');
const edit = (page: Page) => page.locator('.bg-wow-accent').filter({ hasText: 'Weekly Pack' }).getByRole('button', { name: 'Edit' }).click();
const save = (page: Page) => form(page).getByRole('button', { name: 'Save Changes' }).click();

test('the limit and the dates of a bundle can be taken off', async ({ page }) => {
  const sent = await openCatalogue(page);
  await edit(page);
  await expect(limit(page)).toHaveValue('25');
  await expect(start(page)).toHaveValue('2027-03-27T20:00'); // on the clock of the admin, and the form says it
  await expect(end(page)).toHaveValue('2027-03-28T20:00');
  await expect(form(page).getByText('Europe/Madrid')).toBeVisible();

  await limit(page).fill('0');
  await start(page).fill('');
  await end(page).fill('');
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ max_purchases: 0, starts_at: null, ends_at: null });
});

test('saving a bundle without touching them keeps its limit and does not move its dates', async ({ page }) => {
  const sent = await openCatalogue(page);
  await edit(page);
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ max_purchases: 25, starts_at: LIMITED.starts_at, ends_at: LIMITED.ends_at });
});

test('a bundle without a limit or dates shows none', async ({ page }) => {
  const sent = await openCatalogue(page, { ...LIMITED, starts_at: null, ends_at: null, max_purchases: null });
  await edit(page);
  await expect(limit(page)).toHaveValue('0');
  await expect(start(page)).toHaveValue('');
  await expect(end(page)).toHaveValue('');

  await end(page).fill('2027-10-31T20:00');
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ max_purchases: 0, starts_at: null, ends_at: '2027-10-31T19:00:00.000Z' });
});

test('a new bundle can start and end when the admin says', async ({ page }) => {
  const sent = await openCatalogue(page);
  await page.getByRole('button', { name: '+ Add Bundle' }).click();
  await form(page).locator('[name=name]').fill('Spring Pack');
  await form(page).locator('[name=description]').fill('Two keys');
  await form(page).locator('[name=discount_value]').fill('10');
  await form(page).getByRole('checkbox', { name: /Mythic\+ 10/ }).check();
  await limit(page).fill('5');
  await start(page).fill('2027-03-27T20:00');
  await end(page).fill('2027-03-28T20:00');
  await form(page).getByRole('button', { name: 'Create Bundle' }).click();

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({
    name: 'Spring Pack', max_purchases: 5, starts_at: '2027-03-27T19:00:00.000Z', ends_at: '2027-03-28T18:00:00.000Z',
  });
});

test('a bundle that ends before it starts is not sent', async ({ page }) => {
  const sent = await openCatalogue(page);
  await edit(page);
  await end(page).fill('2027-03-27T19:59');
  await save(page);

  await expect(form(page).getByRole('alert')).toHaveText('End time must be after start time');
  expect(sent).toEqual([]);

  await end(page).fill('');
  await save(page);
  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ starts_at: LIMITED.starts_at, ends_at: null });
});
