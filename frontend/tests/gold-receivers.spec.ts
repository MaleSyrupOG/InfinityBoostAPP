import { expect, test, type Page } from '@playwright/test';
import { sayWhere } from './shop';

/** The characters that receive the gold: the list that the admins fill, and what a customer reads of it to pay. The API is
 *  mocked, with the answers of routers/admin/gold_receivers.py. */

const ADMIN = {
  id: 'admin-1', discord_id: '100003', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'],
  is_owner: true, has_seen_walkthrough: true, is_guild_member: true,
};
const CUSTOMER = {
  id: 'user-001', discord_id: '123456789', discord_username: 'Carla', discord_avatar: null, role: 'customer', roles: ['customer'],
  is_guild_member: true,
};
const PATH = '/admin/gold-receivers';
const REGIONS = ['eu', 'us', 'kr', 'tw'];
interface Receiver { id: string; region: string; faction: string; character_name: string; character_realm: string; is_active: boolean }

interface Server {
  list: Receiver[];
  waiting: Record<string, number>;
  sent: { method: string; path: string; body?: unknown }[];
  refuse?: { status: number; detail: unknown };
  down?: number;
}

async function serve(page: Page, user: object, answers: Record<string, unknown> = {}): Promise<Server> {
  const server: Server = {
    list: [
      { id: 'r-1', region: 'eu', faction: 'horde', character_name: 'Bankalt', character_realm: 'Draenor', is_active: true },
      { id: 'r-2', region: 'eu', faction: 'horde', character_name: 'Otherbank', character_realm: 'Draenor', is_active: true },
    ],
    waiting: { 'us alliance': 3 }, sent: [],
  };
  const read = () => {
    const shown = new Set<string>();
    const receivers = server.list.map((one) => {
      const where = `${one.region} ${one.faction}`;
      const is_shown = one.is_active && !shown.has(where);
      if (is_shown) shown.add(where);
      return { ...one, is_shown };
    });
    const missing = REGIONS.flatMap((region) => ['alliance', 'horde'].map((faction) => ({ region, faction })))
      .filter(({ region, faction }) => !shown.has(`${region} ${faction}`))
      .map((one) => ({ ...one, waiting: server.waiting[`${one.region} ${one.faction}`] ?? 0 }));
    return { receivers, missing };
  };
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    const method = request.method();
    if (pathname === '/auth/me') return route.fulfill({ json: user });
    if (pathname.startsWith(PATH)) {
      if (method === 'GET') return route.fulfill(server.down ? { status: server.down, json: { detail: 'No' } } : { json: read() });
      const body = method === 'DELETE' ? undefined : request.postDataJSON();
      server.sent.push({ method, path: pathname, body });
      if (server.refuse) {
        const { status, detail } = server.refuse;
        server.refuse = undefined;
        return route.fulfill({ status, json: { detail } });
      }
      const id = pathname.slice(PATH.length + 1);
      if (method === 'POST') server.list.push({ id: `r-${server.list.length + 1}`, is_active: true, ...body });
      if (method === 'PATCH') server.list.find((one) => one.id === id)!.is_active = body.is_active;
      if (method === 'DELETE') server.list = server.list.filter((one) => one.id !== id);
      return route.fulfill({ json: { success: true } });
    }
    if (pathname in answers) return route.fulfill({ json: answers[pathname] });
    return route.fulfill({
      json: pathname === '/admin/stats' ? { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 } : [],
    });
  });
  return server;
}

async function open(page: Page, user: object = ADMIN) {
  const server = await serve(page, user);
  await page.goto('/admin/payments/receivers');
  return server;
}

const place = (page: Page, name: string) => page.getByRole('region', { name, exact: true });
const item = (page: Page, name: string) => page.getByRole('listitem').filter({ hasText: name });

for (const width of [390, 1440]) {
  test(`the list says who receives the gold of each place, and what is missing, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page);

    await expect(item(page, 'Bankalt-Draenor')).toContainText('Shown to customers');
    await expect(item(page, 'Otherbank-Draenor')).toContainText('In reserve');
    await expect(place(page, 'US Alliance')).toContainText('No character. 3 unpaid orders wait for one');
    await expect(place(page, 'KR Horde')).toContainText('No character. Its customers wait for an admin in their ticket');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

test('the menu says how many orders wait for a character', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page);

  await expect(page.getByRole('complementary').getByRole('link', { name: /Gold Receivers/ })).toContainText('3');
});

test('an admin adds a character, and the place shows it', async ({ page }) => {
  const server = await open(page);

  await place(page, 'US Alliance').getByRole('button', { name: 'Add a character for US Alliance' }).click();
  await page.getByLabel('Character name').fill('Mígüel');
  await page.getByLabel('Realm').fill("Kel'Thuzad");
  await page.getByRole('button', { name: 'Add character', exact: true }).click();

  await expect(item(page, "Mígüel-Kel'Thuzad")).toContainText('Shown to customers');
  expect(server.sent).toEqual([{
    method: 'POST', path: PATH, body: { region: 'us', faction: 'alliance', character_name: 'Mígüel', character_realm: "Kel'Thuzad" },
  }]);
  await expect(page.getByText('Every admin who manages payments has been told')).toBeVisible();
});

test('what the API refuses is read next to the form, and nothing is lost', async ({ page }) => {
  const server = await open(page);
  server.refuse = { status: 422, detail: [{ type: 'value_error', loc: ['body', 'character_name'], msg: 'Value error, The name of a character has 2 to 12 letters and nothing else. Its realm goes apart' }] };

  await place(page, 'EU Horde').getByRole('button', { name: 'Add a character for EU Horde' }).click();
  await page.getByLabel('Character name').fill('B@nk');
  await page.getByLabel('Realm').fill('Draenor');
  await page.getByRole('button', { name: 'Add character', exact: true }).click();

  await expect(page.getByRole('alert')).toContainText('The name of a character has 2 to 12 letters and nothing else. Its realm goes apart');
  await expect(page.getByLabel('Character name')).toHaveValue('B@nk');
});

test('turning one off asks first, and the next one is shown', async ({ page }) => {
  const server = await open(page);

  await item(page, 'Bankalt-Draenor').getByRole('button', { name: 'Turn off Bankalt-Draenor' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('New orders of EU Horde will be paid to Otherbank-Draenor.');
  await expect(dialog).toContainText('The orders that show it keep it');
  expect(server.sent).toEqual([]);
  await dialog.getByRole('button', { name: 'Turn off', exact: true }).click();

  await expect(item(page, 'Bankalt-Draenor')).toContainText('Off');
  await expect(item(page, 'Otherbank-Draenor')).toContainText('Shown to customers');
  expect(server.sent).toEqual([{ method: 'PATCH', path: `${PATH}/r-1`, body: { is_active: false } }]);
});

test('removing the last one says that there will be none', async ({ page }) => {
  const server = await serve(page, ADMIN);
  server.list.pop();
  await page.goto('/admin/payments/receivers');

  await item(page, 'Bankalt-Draenor').getByRole('button', { name: 'Remove Bankalt-Draenor' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('There will be none for EU Horde: the customers of new orders will wait for an admin in their ticket.');
  await dialog.getByRole('button', { name: 'Remove', exact: true }).click();

  await expect(place(page, 'EU Horde')).toContainText('No character');
  expect(server.sent).toEqual([{ method: 'DELETE', path: `${PATH}/r-1`, body: undefined }]);
});

test('a list that does not load does not look empty', async ({ page }) => {
  const server = await serve(page, ADMIN);
  server.down = 500;
  await page.goto('/admin/payments/receivers');

  await expect(page.getByText("We couldn't load the gold receivers.")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('No character')).toHaveCount(0);
});

test('an admin without the payments does not find it in the menu', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await serve(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] });
  await page.goto('/admin');

  await expect(page.getByRole('link', { name: 'All Orders' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Gold Receivers/ })).toHaveCount(0);
});

test('whoever opens its address without the payments reads why there is nothing', async ({ page }) => {
  const server = await open(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] });

  await expect(page.getByRole('alert')).toContainText("You don't have permission to manage the gold receivers");
  await expect(page.getByRole('button', { name: /Add a character/ })).toHaveCount(0);
  expect(server.sent).toEqual([]);
});

// ------------------------------------------------------------------------------------------- what a customer reads

const ORDER = {
  id: 'order-001', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 80000, gold_paid: 0,
  character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'alliance', region: 'eu',
  customer_id: CUSTOMER.id, booster_id: null, advertiser_id: null, service_id: 's-1', selected_options: null, notes: null,
  discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, payment_due_at: null, roll_ends_at: null, roll_count: 0,
  assembly_status: null, required_boosters: 1,
};
const PAY_TO = { character: 'Bankalt', realm: 'Draenor', region: 'eu', faction: 'alliance' };

test('the page of an order says which character to pay', async ({ page }) => {
  await serve(page, CUSTOMER, { '/orders/lookup/WOW-0100': { ...ORDER, pay_to: PAY_TO } });
  await page.goto('/lookup?order=WOW-0100');

  const steps = page.getByRole('listitem').filter({ hasText: 'Trade 80,000g' });
  await expect(steps).toHaveText('Trade 80,000g to Bankalt-Draenor (EU Alliance)');
  await expect(page.getByText('A screenshot is optional')).toBeVisible();
  await expect(page.getByText('designated')).toHaveCount(0);
});

test('without a character, the customer waits for an admin in the ticket', async ({ page }) => {
  await serve(page, CUSTOMER, { '/orders/lookup/WOW-0100': { ...ORDER, pay_to: null, discord_channel_id: '777' } });
  await page.goto('/lookup?order=WOW-0100');

  await expect(page.getByText('Wait for an admin in your Discord ticket: they will tell you which character receives the gold')).toBeVisible();
  await expect(page.getByText('null')).toHaveCount(0);
});

const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Heroic Raid Carry', category: 'RAID', description: 'One run.',
  plain_description: 'One run', price_eu: 80000, price_us: 80000, price_kr: 80000, price_tw: 80000, is_active: true,
  image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60, options: [], game: null,
};

for (const [name, pay_to, step] of [
  ['the character of the order', PAY_TO, 'Trade 80,000g to Bankalt-Draenor (EU Alliance)'],
  ['to wait for an admin', null, 'Wait for an admin to write to you in Discord: they will tell you which character receives the gold'],
] as const) {
  test(`whoever has just bought reads ${name}`, async ({ page }) => {
    const made = { ...ORDER, needs_price: false, paid_with_balance: false, affiliate_balance_used: 0, loyalty_discount_display: null, pay_to };
    await serve(page, { ...CUSTOMER, has_seen_walkthrough: true }, {
      [`/services/${SERVICE.id}`]: SERVICE, [`/services/${SERVICE.id}/price`]: { total_gold: 80000, full_price: 80000, sale_name: null },
      '/orders/': made, '/orders/lookup/WOW-0100': made,
    });
    await page.goto(`/service/${SERVICE.id}`);
    await page.getByRole('button', { name: /order now/i }).click();
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    await sayWhere(page);
    await page.getByRole('button', { name: /^order for/i }).click();

    await expect(page.getByRole('heading', { name: 'How to Pay:' })).toBeVisible();
    await expect(page.getByRole('listitem').filter({ hasText: step })).toHaveText(step);
  });
}

test('whoever is not the customer of an order is not told to pay it', async ({ page }) => {
  // The API leaves the code and the character out for its booster and its advertiser.
  const { verification_code: _, ...theirs } = ORDER;
  await serve(page, { ...CUSTOMER, id: 'user-002', discord_username: 'Bruno', role: 'booster', roles: ['customer', 'booster'] }, {
    '/orders/lookup/WOW-0100': theirs,
  });
  await page.goto('/lookup?order=WOW-0100');

  await expect(page.getByText('This order waits for the payment of its customer.')).toBeVisible();
  await expect(page.getByText('How to Pay:')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'I Sent the Gold' })).toHaveCount(0);
});

test('the admins see it in the order too', async ({ page }) => {
  await serve(page, ADMIN, { '/orders/order-001': { ...ORDER, pay_to: PAY_TO, order_boosters: [] }, '/orders/order-001/history': [] });
  await page.goto('/admin/orders/order-001');

  await expect(page.getByText('Bankalt-Draenor (EU Alliance)')).toBeVisible();
});

test('the admins see that an order has no character, and where to add one', async ({ page }) => {
  await serve(page, ADMIN, { '/orders/order-001': { ...ORDER, pay_to: null, order_boosters: [] }, '/orders/order-001/history': [] });
  await page.goto('/admin/orders/order-001');

  await page.getByRole('link', { name: 'None for EU Alliance: add one' }).click();
  await expect(page).toHaveURL(/\/admin\/payments\/receivers$/);
});

test('a payment that was marked as sent does not ask for a character', async ({ page }) => {
  await serve(page, ADMIN, {
    '/orders/order-001': { ...ORDER, pay_to: null, payment_submitted_at: '2026-12-26T19:00:00', order_boosters: [] },
    '/orders/order-001/history': [],
  });
  await page.goto('/admin/orders/order-001');

  await expect(page.getByText('The customer was not shown any')).toBeVisible();
  await expect(page.getByRole('link', { name: /None for/ })).toHaveCount(0);
});

test('an admin without the payments reads that there is none, without a link to what they cannot change', async ({ page }) => {
  await serve(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] }, {
    '/orders/order-001': { ...ORDER, pay_to: null, order_boosters: [] }, '/orders/order-001/history': [],
  });
  await page.goto('/admin/orders/order-001');

  await expect(page.getByText('None for EU Alliance', { exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: /None for/ })).toHaveCount(0);
});
