import { expect, test, type Page } from '@playwright/test';

/** The answer to an order can be lost on its way. The page asks again with the same name for the order, and the API gives
 *  the one that it made. The API is mocked. */

const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Heroic Raid Carry', category: 'RAID', description: 'One run.',
  plain_description: 'One run', price_eu: 100000, price_us: 100000, price_kr: 100000, price_tw: 100000, is_active: true,
  image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60, options: [], game: null,
};
const OTHER = { ...SERVICE, id: '00000000-0000-0000-0000-000000000098', name: 'Mythic Dungeon' };
const BUNDLE = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Three keys.', image_url: null, discount_type: 'percentage', discount_value: 10,
  price: 120000, is_active: true, starts_at: null, ends_at: null, max_purchases: null, times_purchased: 1, is_available: true,
  game_id: null, required_boosters: 1, role_template: null, items: [],
};
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, is_active: true, sort_order: 1, service_count: 1, image_url: null };
const MADE = {
  id: 'order-1', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 100000,
  needs_price: false, paid_with_balance: false, gold_paid: 0, affiliate_balance_used: 0, loyalty_discount_display: null,
  payment_due_at: null, required_boosters: 1,
};
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** `answers` is what happens to each order that the page sends: its answer is lost, or it is refused or made. */
async function open(page: Page, path: string, answers: ('lost' | 'refused' | 'made')[]) {
  const names: string[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/orders/' && route.request().method() === 'POST') {
      names.push(route.request().postDataJSON().order_id);
      const answer = answers[names.length - 1];
      if (answer === 'lost') return route.abort('connectionreset');
      return route.fulfill(answer === 'made' ? { json: MADE } : { status: 409, json: { detail: 'The price is now 90,000g' } });
    }
    const known: Record<string, unknown> = {
      '/auth/me': {
        id: 'user-1', discord_id: '1', discord_username: 'Eva', role: 'customer', roles: ['customer'], is_guild_member: true,
        has_seen_walkthrough: true,
      },
      '/services': [SERVICE, OTHER], [`/services/${SERVICE.id}`]: SERVICE, '/games': [GAME], '/marketing/bundles/bundle-1': BUNDLE,
      [`/services/${SERVICE.id}/price`]: { total_gold: 100000, full_price: 100000, sale_name: null }, '/customer/characters': [],
      [`/services/${OTHER.id}/price`]: { total_gold: 100000, full_price: 100000, sale_name: null },
    };
    await route.fulfill(pathname in known ? { json: known[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return names;
}

const orderCard = (page: Page, name: string) => (
  page.getByRole('article').filter({ hasText: name }).getByRole('button', { name: 'Order', exact: true }).click()
);

/** The same window, which two pages open. */
const orderWindow = (path: string, show: (page: Page) => Promise<void>) => ({
  path,
  show,
  fill: async (page: Page) => {
    await show(page);
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
  },
  send: (page: Page) => page.getByRole('button', { name: /^order for/i }).click(),
});

const WINDOWS = {
  'the window of a service': orderWindow(
    `/service/${SERVICE.id}`, (page) => page.getByRole('button', { name: /order now/i }).click(),
  ),
  'the window of the catalogue': orderWindow('/services?game=game-1', (page) => orderCard(page, SERVICE.name)),
};

const FORMS = {
  ...WINDOWS,
  'the page of a bundle': {
    path: '/bundle/bundle-1',
    fill: async (page: Page) => {
      await page.getByRole('button', { name: 'Order This Bundle' }).click();
      await page.getByPlaceholder('Your character name').fill('Arthas');
      await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Silvermoon');
    },
    send: (page: Page) => page.getByRole('button', { name: 'Order for 120,000g' }).click(),
  },
  'a custom request': {
    path: '/services?game=game-1&category=custom_order',
    fill: async (page: Page) => {
      const form = page.locator('form').filter({ hasText: 'Submit Custom Order' });
      await form.locator('input[required]').first().fill('A raid');
      await form.locator('textarea').fill('Heroic, with loot');
    },
    send: (page: Page) => page.getByRole('button', { name: 'Submit Custom Order' }).click(),
  },
};

for (const [name, form] of Object.entries(FORMS)) {
  test(`${name} asks for the same order until it is answered`, async ({ page }) => {
    const names = await open(page, form.path, ['lost', 'refused', 'made']);
    await form.fill(page);

    for (const times of [1, 2, 3]) {
      await form.send(page);
      await expect.poll(() => names.length).toBe(times);
    }

    expect(names[0]).toMatch(UUID);
    expect(new Set(names).size).toBe(1);  // a refusal makes no order: its name is still free
  });
}

test('an order whose answer was lost is asked for again with the code that it used up', async ({ page, context }) => {
  const names = await open(page, WINDOWS['the window of a service'].path, ['lost', 'made']);
  const gives = 'The code of a friend: 10% of the first order that you make yourself, for each of you, up to 50,000g';
  let checks = 0;
  await page.route((url) => url.pathname === '/customer/referral/check', (route) => {
    checks += 1;
    // The order was made, so the code is of that one now.
    return route.fulfill(names.length ? { status: 400, json: { detail: 'You already used the code of a friend' } }
      : { json: { kind: 'friend', message: gives } });
  });
  const { fill, send } = WINDOWS['the window of a service'];
  await fill(page);
  await page.locator('#order-referral').fill('FRIENDLY');
  await expect(page.getByText(gives)).toBeVisible();
  await send(page);
  await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();

  await context.setOffline(true);  // what lost the answer
  const back = page.waitForRequest((request) => request.url().endsWith('/customer/loyalty-balance'));
  await context.setOffline(false);
  await back;  // the page has asked again for what it shows
  await send(page);

  await expect(page.getByText('Order Created!')).toBeVisible();
  expect([names[1], checks]).toEqual([names[0], 1]);
});

/** The API takes its time to answer the order. Returns how to let the answer come. */
async function slowly(page: Page) {
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('http://localhost:8000/orders/', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback();
    await held;
    await route.fulfill({ json: MADE });
  });
  return async () => {
    const answered = page.waitForResponse((response) => response.url().endsWith('/orders/') && response.request().method() === 'POST');
    answer();
    await (await answered).finished();
  };
}

for (const [name, { path, show, fill, send }] of Object.entries(WINDOWS)) {
  test(`${name} that is closed after a lost answer asks for the same order, and then for another one`, async ({ page }) => {
    const names = await open(page, path, ['lost', 'made', 'made']);
    await fill(page);
    await send(page);
    await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();

    await fill(page);
    await send(page);
    await expect(page.getByText('Order Created!')).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: /close|done/i }).first().click();
    await fill(page);
    await send(page);
    await expect(page.getByText('Order Created!')).toBeVisible();

    expect(names.map((one) => names.indexOf(one))).toEqual([0, 0, 2]);
  });

  test(`${name} that is closed before the answer shows the order when it opens again`, async ({ page }) => {
    await open(page, path, []);
    const answer = await slowly(page);
    const saved = page.waitForRequest((request) => request.url().endsWith('/customer/characters') && request.method() === 'POST');
    await fill(page);
    await send(page);
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
    await answer();

    // Closing it empties the form, and the order is the one that was sent.
    expect((await saved).postDataJSON()).toMatchObject({ name: 'Arthas', realm: 'Silvermoon' });
    await show(page);
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByText('Order Created!')).toBeVisible();
    await expect(dialog.getByText('Arthas', { exact: true })).toBeVisible();
    await expect(dialog.getByText('Silvermoon', { exact: true })).toBeVisible();
  });
}

test('the order of a service is not shown as the one of another', async ({ page }) => {
  const { path, fill, send } = WINDOWS['the window of the catalogue'];
  await open(page, path, []);
  const answer = await slowly(page);
  await fill(page);
  await send(page);
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await answer();

  await orderCard(page, OTHER.name);

  await expect(page.getByRole('dialog').getByRole('heading', { name: 'Place Order' })).toBeVisible();
  await expect(page.getByText('Order Created!')).toHaveCount(0);
});
