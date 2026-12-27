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
const GAMES = [
  { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, is_active: true, sort_order: 1, service_count: 1, image_url: null },
  { id: 'game-2', name: 'Classic', slug: 'classic', subtitle: null, is_active: true, sort_order: 2, service_count: 1, image_url: null },
];
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};

/** The admin catalogue with this bundle. Returns what the form sends. `refusal` answers it. */
async function openCatalogue(page: Page, bundle: object = LIMITED, services: object[] = [SERVICE], refusal?: { status: number; json: object }) {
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
      '/services': services, '/games/all': GAMES, '/marketing/flash-sales/all': { flash_sales: [] }, '/marketing/bundles/all': { bundles: [bundle] },
    };
    if (request.method() !== 'GET') {
      sent.push(request.postDataJSON());
      if (refusal) return route.fulfill({ ...refusal, headers: cors });
    }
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

// Of a game, inactive, of another game, and one that is there twice with other options.
const MIXED = {
  ...LIMITED, game_id: 'game-1', items: [
    { id: 'i1', service_id: 's2', service_name: 'Heroic Raid', quantity: 1, preset_options: null },
    { id: 'i2', service_id: 's1', service_name: 'Mythic+ 10', quantity: 3, preset_options: { 'Key Level': '15', Timed: true } },
    { id: 'i3', service_id: 's3', service_name: 'Retired Arena', quantity: 2, preset_options: null },
    { id: 'i4', service_id: 's1', service_name: 'Mythic+ 10', quantity: 1, preset_options: { 'Key Level': '12' } },
    { id: 'i5', service_id: 's4', service_name: 'Classic Leveling', quantity: 1, preset_options: null },
  ],
};
const inGame = (service: object, game: typeof GAMES[number]) => ({ ...SERVICE, ...service, game, game_id: game.id });
const SERVICES = [
  inGame({}, GAMES[0]), inGame({ id: 's2', name: 'Heroic Raid' }, GAMES[0]),
  inGame({ id: 's3', name: 'Retired Arena', is_active: false }, GAMES[0]), inGame({ id: 's4', name: 'Classic Leveling' }, GAMES[1]),
  inGame({ id: 's5', name: 'Timewalking' }, GAMES[0]), inGame({ id: 's6', name: 'Retired and not in it', is_active: false }, GAMES[0]),
];
const itemsOf = (bundle: { items: { service_id: string; quantity: number; preset_options: object | null }[] }) =>
  bundle.items.map(({ service_id, quantity, preset_options }) => ({ service_id, quantity, preset_options }));
const quantities = (page: Page, name: string) => form(page).getByLabel(`Quantity of ${name}`);

test('changing the limit of a bundle keeps its services, their quantities, their options and their order', async ({ page }) => {
  const sent = await openCatalogue(page, MIXED, SERVICES);
  await edit(page);

  await expect(quantities(page, 'Mythic+ 10').first()).toHaveValue('3');
  await expect(quantities(page, 'Mythic+ 10').last()).toHaveValue('1');
  await expect(form(page).getByText('Key Level: 15 · Timed: Yes')).toBeVisible();
  await expect(form(page).getByText('Key Level: 12')).toBeVisible();
  // They are not offered for other bundles of this game, and taking them off is up to the admin.
  await expect(form(page).getByRole('checkbox', { name: /Retired Arena.*Inactive/ })).toBeChecked();
  await expect(form(page).getByRole('checkbox', { name: /Classic Leveling/ })).toBeChecked();
  await expect(form(page).getByText('Retired and not in it')).toHaveCount(0);

  await limit(page).fill('30');
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ max_purchases: 30, service_items: itemsOf(MIXED) });
});

test('the services of a bundle can be changed, added and taken off', async ({ page }) => {
  const sent = await openCatalogue(page, MIXED, SERVICES);
  await edit(page);
  await quantities(page, 'Mythic+ 10').first().fill('5');
  await form(page).getByRole('checkbox', { name: /Timewalking/ }).check();
  await quantities(page, 'Timewalking').fill('2');
  await form(page).getByRole('checkbox', { name: /Retired Arena/ }).uncheck();
  await expect(quantities(page, 'Retired Arena')).toHaveCount(0);
  // By mistake: it comes back as it was.
  await form(page).getByRole('checkbox', { name: /Mythic\+ 10.*Key Level: 12/ }).uncheck();
  await form(page).getByRole('checkbox', { name: /Mythic\+ 10.*Key Level: 12/ }).check();
  await save(page);

  await expect(form(page)).toHaveCount(0);
  const [raid, keys, , lower, leveling] = itemsOf(MIXED);
  expect(sent[0].service_items).toEqual([
    raid, { ...keys, quantity: 5 }, lower, leveling, { service_id: 's5', quantity: 2, preset_options: null },
  ]);
});

test('looking at the services of another game does not take off the ones of this one', async ({ page }) => {
  const sent = await openCatalogue(page, MIXED, SERVICES);
  await edit(page);
  const game = form(page).locator('select').filter({ hasText: 'No game assigned' });
  await game.selectOption('game-2');
  await expect(form(page).getByRole('checkbox', { name: /Timewalking/ })).toHaveCount(0);
  await expect(quantities(page, 'Mythic+ 10').first()).toHaveValue('3');
  await game.selectOption('game-1');
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ game_id: 'game-1', service_items: itemsOf(MIXED) });
});

test('a bundle without services is not sent', async ({ page }) => {
  const sent = await openCatalogue(page);
  await edit(page);
  await form(page).getByRole('checkbox', { name: /Mythic\+ 10/ }).uncheck();
  await save(page);

  await expect(form(page).getByRole('alert')).toHaveText('Select at least one service');
  expect(sent).toEqual([]);
});

test('the form says which value the API refuses', async ({ page }) => {
  const sent = await openCatalogue(page, LIMITED, [SERVICE], {
    status: 422, json: { detail: [
      { type: 'string_too_long', loc: ['body', 'name'], msg: 'String should have at most 100 characters' },
      { type: 'less_than_equal', loc: ['body', 'price_eu'], msg: 'Input should be less than or equal to 999999999' },
    ] },
  });
  await edit(page);
  await save(page);

  await expect(page.getByText(
    'name: String should have at most 100 characters. price_eu: Input should be less than or equal to 999999999',
  )).toBeVisible();
  await expect(form(page).locator('[name=name]')).toHaveValue('Weekly Pack'); // nothing has to be typed again
  expect(sent).toHaveLength(1);
});

test('a bundle that was sold says why it is not deleted', async ({ page }) => {
  const reason = 'This bundle was sold, and its orders take their name from it. Disable the bundle instead';
  await openCatalogue(page, LIMITED, [SERVICE], { status: 409, json: { detail: reason } });
  await page.locator('.bg-wow-accent').filter({ hasText: 'Weekly Pack' }).getByRole('button', { name: 'Delete' }).click();
  const confirm = page.getByRole('alertdialog');
  await confirm.getByRole('textbox').fill('DELETE');
  await confirm.getByRole('button', { name: 'Delete' }).click();

  await expect(page.getByText(reason)).toBeVisible();
});
