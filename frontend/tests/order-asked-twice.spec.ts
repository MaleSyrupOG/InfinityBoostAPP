import { expect, test, type Page, type Request } from '@playwright/test';
import { sayWhere } from './shop';

/** The answer to an order can be lost on its way. The page asks again with the same name for the order, and the API gives
 *  the one that it made: also after the customer looks at another service, leaves the page or loads it again. Something else
 *  that is asked for after that is another order. Covers every form of the web that makes an order. The API is mocked. */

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
  payment_due_at: null, required_boosters: 1, customer_id: 'user-1', service_name: 'Heroic Raid Carry', character_name: 'Arthas',
  character_realm: 'Silvermoon', faction: 'alliance', region: 'eu', created_at: '2026-12-28T10:00:00', booster_names: [],
};
const BUYER = {
  id: 'user-1', discord_id: '1', discord_username: 'Eva', role: 'customer', roles: ['customer'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const SELLER = { ...BUYER, id: 'user-2', role: 'advertiser', roles: ['customer', 'advertiser'] };
const ADMIN = { ...BUYER, id: 'user-3', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_ORDERS'] };
const FAVOURITE = {
  id: 'fav-1', name: 'My weekly key', service_id: SERVICE.id, service_name: SERVICE.name, character_name: 'Arthas',
  character_realm: 'Silvermoon', character_class: null, faction: 'alliance', region: 'eu', selected_options: null, times_used: 1,
  last_used_at: null, required_boosters: 1, created_at: '2026-12-27T10:00:00',
};
/** Where the forms send an order. */
const ORDERS = ['/orders/', '/advertiser/orders', '/admin/orders'];
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

/** `answers` is what happens to each order that the page sends: its answer is lost, or it is refused or made. */
async function open(page: Page, path: string, answers: ('lost' | 'refused' | 'made')[], user: object = BUYER) {
  const names: (string | null)[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    if (ORDERS.includes(pathname) && route.request().method() === 'POST') {
      names.push(route.request().postDataJSON()?.order_id ?? searchParams.get('order_id'));
      const answer = answers[names.length - 1];
      if (answer === 'lost') return route.abort('connectionreset');
      return route.fulfill(answer === 'made' ? { json: MADE } : { status: 409, json: { detail: 'The price is now 90,000g' } });
    }
    // The first order was made, and what the page reads after it is not the same: it is still that order.
    const since = names.length;
    const known: Record<string, unknown> = {
      '/auth/me': user, '/customer/favorites': [{ ...FAVOURITE, times_used: 1 + since }], '/customer/referral': { reward: null, referrals: [], used: null },
      '/orders/lookup/WOW-0100': MADE, '/services/all': [SERVICE, OTHER], '/orders/': { orders: [], total: 0, page: 1, page_size: 20 },
      '/services': [SERVICE, OTHER], [`/services/${SERVICE.id}`]: SERVICE, '/games': [GAME], '/marketing/bundles/bundle-1': BUNDLE,
      [`/services/${SERVICE.id}/price`]: { total_gold: 100000 - since, full_price: 100000, sale_name: null }, '/customer/characters': [],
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

/** The API made it: they are at its page. */
async function isMade(page: Page) {
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  await expect(page).toHaveURL('/lookup?order=WOW-0100');
}

/** The same window, which two pages open. */
const orderWindow = (path: string, show: (page: Page) => Promise<void>) => ({
  path,
  show,
  fill: async (page: Page) => {
    await show(page);
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    await sayWhere(page);
  },
  change: (page: Page) => page.getByLabel(/character name/i).fill('Jaina'),
  send: (page: Page) => page.getByRole('button', { name: /^order for/i }).click(),
});

const WINDOWS = {
  'the window of a service': orderWindow(
    `/service/${SERVICE.id}`, (page) => page.getByRole('button', { name: /order now/i }).click(),
  ),
  'the window of the catalogue': orderWindow('/services?game=game-1', (page) => orderCard(page, SERVICE.name)),
};

const field = (page: Page, label: string) => (
  page.locator('div').filter({ has: page.locator(`> label:text-is("${label}")`) }).locator('input').first()
);

interface Form {
  path: string;
  user?: object;
  fill: (page: Page) => Promise<void>;
  /** Write something else. */
  change?: (page: Page) => Promise<void>;
  send: (page: Page) => Promise<void>;
}

const FORMS: Record<string, Form> = {
  ...WINDOWS,
  'a favourite': {
    path: '/dashboard',
    fill: async (page) => {
      await page.getByRole('button', { name: 'Reorder', exact: true }).click();
      await expect(page.getByLabel(/character name/i)).toHaveValue('Arthas');
    },
    change: (page) => page.getByLabel(/character name/i).fill('Jaina'),
    send: (page) => page.getByRole('button', { name: /^order for/i }).click(),
  },
  'the form of an advertiser': {
    path: '/advertiser/create',
    user: SELLER,
    fill: async (page) => {
      await field(page, 'Customer Discord ID *').fill('900000000000000555');
      await page.getByLabel('Region *').selectOption('eu');
      await page.getByLabel('Faction *').selectOption('horde');
      await field(page, 'Character Name *').fill('Arthas');
      await field(page, 'Realm *').fill('Silvermoon');
      await field(page, 'Total Gold *').fill('70000');
    },
    change: (page) => field(page, 'Total Gold *').fill('80000'),
    send: (page) => page.getByRole('button', { name: 'Book Order' }).click(),
  },
  'the form of an admin': {
    path: '/admin/orders',
    user: ADMIN,
    fill: async (page) => {
      await page.getByRole('button', { name: 'Create Order' }).click();
      const form = page.getByRole('dialog', { name: 'Create Order' });
      await form.getByPlaceholder('e.g., 123456789012345678').fill('900000000000000555');
      await form.getByRole('combobox').first().selectOption(SERVICE.id);
      await form.getByPlaceholder('e.g., 100000').fill('100000');
      await form.getByPlaceholder('CharacterName').fill('Arthas');
      await form.getByPlaceholder('Silvermoon').fill('Silvermoon');
      await form.getByLabel('Faction *').selectOption('horde');
      await form.getByLabel('Region *').selectOption('eu');
    },
    change: (page) => page.getByRole('dialog').getByPlaceholder('CharacterName').fill('Jaina'),
    send: (page) => page.getByRole('dialog').getByRole('button', { name: 'Create Order' }).click(),
  },
  'the page of a bundle': {
    path: '/bundle/bundle-1',
    fill: async (page: Page) => {
      await page.getByRole('button', { name: 'Order This Bundle' }).click();
      await page.getByPlaceholder('Your character name').fill('Arthas');
      await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Silvermoon');
      await sayWhere(page);
    },
    change: (page: Page) => page.getByPlaceholder('Your character name').fill('Jaina'),
    send: (page: Page) => page.getByRole('button', { name: 'Order for 120,000g' }).click(),
  },
  'a custom request': {
    path: '/services?game=game-1&category=custom_order',
    fill: async (page: Page) => {
      const form = page.locator('form').filter({ hasText: 'Submit Custom Order' });
      await form.getByRole('textbox', { name: 'What You Need' }).fill('A raid');
      await form.getByRole('combobox', { name: 'Category' }).selectOption('RAID');
      await sayWhere(form);
      await form.locator('textarea').fill('Heroic, with loot');
    },
    change: (page: Page) => page.locator('form').filter({ hasText: 'Submit Custom Order' }).locator('textarea').fill('Mythic, with loot'),
    send: (page: Page) => page.getByRole('button', { name: 'Submit Custom Order' }).click(),
  },
};

for (const [name, form] of Object.entries(FORMS)) {
  test(`${name} asks for the same order until it is answered`, async ({ page }) => {
    const names = await open(page, form.path, ['lost', 'refused', 'made'], form.user);
    await form.fill(page);

    for (const times of [1, 2, 3]) {
      await form.send(page);
      await expect.poll(() => names.length).toBe(times);
    }

    expect(names[0]).toMatch(UUID);
    expect(new Set(names).size).toBe(1);  // a refusal makes no order: its name is still free
  });

  // The API says that the name is of an order that has gone on, and to load the page again: what comes after a refusal is another order too
  for (const answers of [['lost', 'made', 'lost'], ['lost', 'refused', 'made']] as const) test(`${name} asks for the same order after the page is loaded again, until it is ${answers[1]}`, async ({ page }) => {
    const names = await open(page, form.path, [...answers], form.user);
    const isOrder = (request: Request) => request.method() === 'POST' && ORDERS.includes(new URL(request.url()).pathname);

    for (const answer of answers) {
      await page.goto(form.path);
      await form.fill(page);
      const answered = answer === 'lost' ? page.waitForEvent('requestfailed', isOrder)
        : page.waitForResponse((response) => isOrder(response.request()));
      await form.send(page);
      await answered;
      await page.evaluate(() => new Promise(requestAnimationFrame));  // the page has read the answer
    }

    expect(names.map((one) => names.indexOf(one))).toEqual([0, 0, 2]);
  });

  const { change } = form;
  if (!change) continue;

  test(`${name} with something else is another order once the page is loaded again`, async ({ page }) => {
    const names = await open(page, form.path, ['lost', 'refused', 'lost', 'made'], form.user);
    const press = async () => {
      const times = names.length + 1;
      await form.send(page);
      await expect.poll(() => names.length).toBe(times);
      await expect(page.getByText(/Failed to|The price is now/).first()).toBeVisible();  // the page has read the answer
    };
    await form.fill(page);
    await press();
    await change(page);
    await press();  // corrected without loading it: the API says that the first one is there, by its name
    expect(names[1]).toBe(names[0]);

    await page.goto(form.path);
    await form.fill(page);
    await press();
    await page.goto(form.path);
    await form.fill(page);
    await change(page);
    await form.send(page);  // nobody has to write it twice
    await expect.poll(() => names.length).toBe(4);

    expect(names[3]).toMatch(UUID);
    expect(new Set(names).size).toBe(3);
  });
}

test('the order of a service keeps its name while the customer orders another one', async ({ page }) => {
  const { path, send } = WINDOWS['the window of the catalogue'];
  const names = await open(page, path, ['lost', 'made', 'made']);

  for (const [service, isLost] of [[SERVICE, true], [OTHER, false], [SERVICE, false]] as const) {
    await orderCard(page, service.name);
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    await sayWhere(page);
    await send(page);
    if (isLost) {
      await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();
      await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
    } else {
      await isMade(page);
      await page.goBack();
    }
  }

  expect(names.map((one) => names.indexOf(one))).toEqual([0, 1, 0]);
});

test('the name of an order is not used by another account of the same browser', async ({ page }) => {
  const { path, fill, send } = WINDOWS['the window of a service'];
  const names = await open(page, path, ['lost', 'made']);
  await fill(page);
  await send(page);
  await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();

  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: { ...BUYER, id: 'user-9' } }));
  await page.goto(path);
  await fill(page);
  await send(page);

  await isMade(page);
  expect(names[1]).toMatch(UUID);
  expect(names[1]).not.toBe(names[0]);
});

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
  await page.getByLabel(/code \(optional\)$/).fill('FRIENDLY');
  await expect(page.getByText(gives)).toBeVisible();
  await send(page);
  await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();

  await context.setOffline(true);  // what lost the answer
  const back = page.waitForRequest((request) => request.url().endsWith('/customer/loyalty-balance'));
  await context.setOffline(false);
  await back;  // the page has asked again for what it shows
  await send(page);

  await isMade(page);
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

for (const [name, { path, fill, send }] of Object.entries(WINDOWS)) {
  test(`${name} that is closed after a lost answer asks for the same order, and then for another one`, async ({ page }) => {
    const names = await open(page, path, ['lost', 'made', 'made']);
    await fill(page);
    await send(page);
    await expect(page.getByText('Failed to create order. Please try again.')).toBeVisible();
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();

    await fill(page);
    await send(page);
    await isMade(page);
    await page.goBack();
    await fill(page);
    await send(page);
    await isMade(page);

    expect(names.map((one) => names.indexOf(one))).toEqual([0, 0, 2]);
  });

  test(`${name} that is closed before the answer goes to the order when it comes`, async ({ page }) => {
    await open(page, path, []);
    const answer = await slowly(page);
    const saved = page.waitForRequest((request) => request.url().endsWith('/customer/characters') && request.method() === 'POST');
    await fill(page);
    await send(page);
    await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
    await answer();

    // Closing it empties the form, and the order is the one that was sent.
    expect((await saved).postDataJSON()).toMatchObject({ name: 'Arthas', realm: 'Silvermoon' });
    await isMade(page);
  });
}
