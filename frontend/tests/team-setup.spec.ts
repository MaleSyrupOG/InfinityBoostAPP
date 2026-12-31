import { expect, test, type Locator, type Page } from '@playwright/test';

/** How many boosters a service or an order needs, and which roles: who writes it and who reads it. The API is mocked. */

const FIVE = { tank: 1, healer: 1, mdps: 2, rdps: 1 };
const service = (id: string, name: string, boosters: number, roles: Record<string, number> | null = null) => ({
  id, name, category: 'RAID', description: 'A run.', plain_description: null, price_eu: 500000, price_us: 400000,
  price_kr: 0, price_tw: 0, is_active: true, image_url: null, sort_order: 1, estimated_minutes: 60, options: [],
  default_boosters_required: boosters, role_template: roles, game_id: 'game-1', created_at: '2026-01-01T00:00:00',
  game: { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null },
});
const RAID = service('00000000-0000-4000-8000-000000000001', 'Heroic Raid', 5, FIVE);
const KEY = service('00000000-0000-4000-8000-000000000002', 'Weekly Key', 1);
const GAME = { ...RAID.game, is_active: true, sort_order: 1, service_count: 2, image_url: null, categories: null };
const BUNDLE = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Two runs.', image_url: null, discount_type: 'flat', discount_value: 20000,
  price: 800000, price_eu: 800000, price_us: 800000, is_active: true, starts_at: null, ends_at: null, max_purchases: null,
  times_purchased: 0, is_available: true, game_id: 'game-1', required_boosters: 5, role_template: FIVE,
  items: [{ id: 'item-1', service_id: RAID.id, service_name: RAID.name, service_description: '', quantity: 1, preset_options: null }],
};
const ORDER = {
  id: '00000000-0000-4000-8000-000000000050', order_number: 'WOW-0050', verification_code: 'PAY-ABC123', customer_id: 'user-1',
  booster_id: null, advertiser_id: null, service_id: null, service_name: '[Custom] Heroic raid with loot', status: 'pending',
  total_gold: 0, needs_price: true, paid_with_balance: false, gold_paid: 0, character_name: 'Thrall', character_realm: 'Illidan',
  character_class: null, faction: 'horde', region: 'eu', notes: 'Custom Request: Heroic raid with loot', selected_options: null,
  discord_channel_id: null, created_at: '2026-03-01T10:00:00', updated_at: '2026-03-01T10:00:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, roll_winner_id: null,
  assembly_status: null, assembly_timeout_at: null, required_boosters: 1, role_template_override: null, current_step: null,
  order_boosters: [], version: 1, reorder_from_id: null,
};
const ADMIN = {
  id: 'admin-1', discord_id: '3', discord_username: 'Admin', role: 'admin', roles: ['customer', 'admin'], is_owner: true,
  has_seen_walkthrough: true, is_guild_member: true,
};
const CUSTOMER = { ...ADMIN, id: 'user-1', role: 'customer', roles: ['customer'], is_owner: false };

type Sent = { method: string; path: string; body: Record<string, unknown> };

/** Opens a page over a small API. Returns what the page changed, in order. */
async function open(page: Page, path: string, { user = ADMIN, order = {}, bundle = {}, refuse }: {
  user?: typeof ADMIN; order?: Record<string, unknown>; bundle?: Record<string, unknown>;
  refuse?: (sent: Sent) => string | undefined;
} = {}) {
  const sent: Sent[] = [];
  const saved = { ...ORDER, ...order };
  const sold = { ...BUNDLE, ...bundle };
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (['POST', 'PUT'].includes(request.method()) && !pathname.endsWith('/price')) {
      const call = { method: request.method(), path: pathname, body: request.postDataJSON() };
      sent.push(call);
      const detail = refuse?.(call);
      if (!detail && pathname.endsWith('/team')) Object.assign(saved, call.body);
      await route.fulfill(detail ? { status: 409, json: { detail } } : { json: {
        ...ORDER, ...call.body, order_number: 'WOW-0051', total_gold: 500000, needs_price: false,
        required_boosters: call.body.required_boosters ?? 5,
      } });
      return;
    }
    const answers: Record<string, unknown> = {
      '/auth/me': user, '/games': [GAME], '/games/all': [GAME], '/services': [RAID, KEY], [`/services/${RAID.id}`]: RAID,
      [`/services/${KEY.id}`]: KEY, [`/services/${RAID.id}/price`]: { total_gold: 500000, full_price: 500000, sale_name: null },
      [`/services/${KEY.id}/price`]: { total_gold: 500000, full_price: 500000, sale_name: null },
      '/marketing/bundles': { bundles: [sold] }, '/marketing/bundles/all': { bundles: [sold] }, '/marketing/bundles/bundle-1': sold,
      '/marketing/flash-sales': { flash_sales: [] }, '/marketing/flash-sales/all': { flash_sales: [] },
      '/orders/': { orders: [saved], total: 1, page: 1, page_size: 100 }, [`/orders/${ORDER.id}`]: saved,
      '/config': { booster_earnings_rate: 0.65 },
    };
    await route.fulfill({ json: answers[pathname] ?? [] });
  });
  await page.goto(path);
  return sent;
}

const boosters = (scope: Page | Locator) => scope.getByLabel('Boosters needed');
const add = async (scope: Page | Locator, role: string, times = 1) => {
  for (let i = 0; i < times; i++) await scope.getByRole('button', { name: `Add ${role}`, exact: true }).click();
};
/** What the counters say, in their order. */
const roles = (scope: Page | Locator) => scope.getByRole('group', { name: 'Roles' }).locator('output').allTextContents();
const ANY = 'Without roles, any combination is valid.';

test.describe('A service', () => {
  const start = async (page: Page) => {
    const sent = await open(page, '/admin/catalog/services');
    await page.getByRole('button', { name: /add service/i }).click();
    const form = page.getByRole('dialog', { name: 'Create New Service' });
    await form.locator('input[name="name"]').fill('Mythic Raid');
    await form.locator('textarea[name="description"]').fill('A run');
    await form.locator('input[name="price_eu"]').fill('1000');
    return { sent, form };
  };
  const team = (sent: Sent[]) => sent.map(({ method, body }) => [method, body.default_boosters_required, body.role_template]);

  test('is created with the roles of its team, once they fill it', async ({ page }) => {
    const { sent, form } = await start(page);
    await expect(boosters(form)).toHaveValue('1');
    await expect(form.getByRole('group', { name: 'Roles' })).toHaveCount(0);

    await boosters(form).fill('5');
    await expect(form.getByText(ANY)).toBeVisible();
    await add(form, 'Tank');
    await add(form, 'Healer');
    await add(form, 'Melee DPS', 2);
    await expect(form.getByText('4 of 5')).toBeVisible();
    await expect(form.getByText(ANY)).toHaveCount(0);
    await form.getByRole('button', { name: 'Create', exact: true }).click();
    await expect(page.getByText('The roles have to add up to 5 boosters')).toBeVisible();
    expect(sent).toEqual([]);

    await add(form, 'Ranged DPS');
    await expect(form.getByText('5 of 5')).toBeVisible();
    await form.getByRole('button', { name: 'Create', exact: true }).click();

    await expect(page.getByText('Service created')).toBeVisible();
    expect(team(sent)).toEqual([['POST', 5, FIVE]]);
  });

  test('can ask for a team without roles, up to 40', async ({ page }) => {
    const { sent, form } = await start(page);

    await boosters(form).fill('41');
    await form.getByRole('button', { name: 'Create', exact: true }).click();
    expect(await boosters(form).evaluate((input: HTMLInputElement) => input.validity.rangeOverflow)).toBe(true);
    expect(sent).toEqual([]);
    await boosters(form).fill('40');
    await form.getByRole('button', { name: 'Create', exact: true }).click();

    await expect(page.getByText('Service created')).toBeVisible();
    expect(team(sent)).toEqual([['POST', 40, null]]);
  });

  test('shows its roles when it is edited, and loses them if one booster does it', async ({ page }) => {
    const sent = await open(page, '/admin/catalog/services');
    await expect(page.getByText('5 boosters')).toBeVisible();
    await expect(page.getByText('1 Tank, 1 Healer, 2 Melee DPS, 1 Ranged DPS')).toBeVisible();

    await page.getByRole('button', { name: 'Edit' }).first().click();
    const form = page.getByRole('dialog', { name: 'Edit Service' });
    await expect(boosters(form)).toHaveValue('5');
    expect(await roles(form)).toEqual(['1', '1', '2', '1']);
    // Typing 10 goes through 1: the roles are still there.
    await boosters(form).fill('1');
    await expect(form.getByRole('group', { name: 'Roles' })).toHaveCount(0);
    await boosters(form).fill('10');
    await expect(form.getByText('5 of 10')).toBeVisible();
    await boosters(form).fill('1');
    await form.getByRole('button', { name: 'Save Changes' }).click();

    await expect(page.getByText('Service updated')).toBeVisible();
    expect(team(sent)).toEqual([['PUT', 1, null]]);
  });

  test('opened after another one shows its own team', async ({ page }) => {
    await open(page, '/admin/catalog/services');
    await page.getByRole('button', { name: 'Edit' }).first().click();
    await expect(boosters(page)).toHaveValue('5');
    await page.getByRole('button', { name: 'Cancel' }).click();

    await page.getByRole('button', { name: 'Edit' }).nth(1).click();

    await expect(boosters(page)).toHaveValue('1');
  });

  test('from a file: the help says how to write its team', async ({ page }) => {
    await open(page, '/admin/catalog/services');

    await page.getByRole('button', { name: 'Import JSON' }).click();

    const help = page.getByRole('dialog', { name: 'Import Services' });
    for (const field of ['default_boosters_required', 'role_template', 'game']) {
      await expect(help.getByText(field, { exact: true })).toBeVisible();
    }
  });
});

test('A bundle says its team in the list of the admin', async ({ page }) => {
  await open(page, '/admin/catalog/bundles');

  await expect(page.getByText('1 service included · Team of 5')).toBeVisible();
});

test.describe('An order made by an admin', () => {
  const start = async (page: Page) => {
    const sent = await open(page, '/admin/orders');
    await page.getByRole('button', { name: 'Create Order' }).click();
    const form = page.getByRole('dialog', { name: 'Create Order' });
    await form.getByPlaceholder('e.g., 123456789012345678').fill('123456789012345678');
    await form.getByPlaceholder('e.g., 100000').fill('100000');
    await form.getByPlaceholder('CharacterName').fill('Thrall');
    await form.getByPlaceholder('Silvermoon').fill('Illidan');
    await form.getByLabel('Faction *').selectOption('horde');
    await form.getByLabel('Region *').selectOption('eu');
    return { sent, form, choose: form.getByRole('combobox').first() };
  };

  test('for one booster has no roles, whatever its service says', async ({ page }) => {
    const { sent, form, choose } = await start(page);
    await choose.selectOption(RAID.id);
    await boosters(form).fill('1');

    await form.getByRole('button', { name: 'Create Order' }).click();

    await expect(page.getByText('Order WOW-0051 created')).toBeVisible();
    expect(sent.map(({ body }) => [body.required_boosters, body.role_template_override])).toEqual([[1, null]]);
  });

  test('starts with the team of its service, which can be changed', async ({ page }) => {
    const { sent, form, choose } = await start(page);

    await choose.selectOption(RAID.id);
    await expect(boosters(form)).toHaveValue('5');
    expect(await roles(form)).toEqual(['1', '1', '2', '1']);
    await expect(form.getByText('13,000g')).toBeVisible();  // what each one earns
    await choose.selectOption(KEY.id);
    await expect(boosters(form)).toHaveValue('1');
    await choose.selectOption(RAID.id);
    await boosters(form).fill('6');
    await expect(form.getByRole('button', { name: 'Create Order' })).toBeDisabled();  // a place without a role
    await add(form, 'Healer');
    await form.getByRole('button', { name: 'Create Order' }).click();

    await expect(page.getByText('Order WOW-0051 created')).toBeVisible();
    expect(sent.map(({ path, body }) => [path, body.required_boosters, body.role_template_override])).toEqual([
      ['/admin/orders', 6, { tank: 1, healer: 2, mdps: 2, rdps: 1 }],
    ]);
  });
});

test.describe('The boosters needed of an order', () => {
  const PAGE = `/admin/orders/${ORDER.id}`;
  const action = (page: Page) => page.getByRole('button', { name: 'Boosters Needed' });
  const teams = (sent: Sent[]) => sent.map(({ method, path, body }) => [method, path, body]);
  const TEAM = `/admin/orders/${ORDER.id}/team`;

  test('are corrected while nobody has it', async ({ page }) => {
    const sent = await open(page, PAGE, { order: { required_boosters: 5, role_template_override: FIVE, status: 'confirmed' } });
    await expect(page.getByText('5 (1 Tank, 1 Healer, 2 Melee DPS, 1 Ranged DPS)')).toBeVisible();

    await action(page).click();
    const form = page.getByRole('form', { name: 'Boosters needed' });
    await expect(boosters(form)).toHaveValue('5');
    await boosters(form).fill('4');
    await expect(form.getByRole('button', { name: 'Save' })).toBeDisabled();
    await form.getByRole('button', { name: 'Remove Melee DPS' }).click();
    await form.getByRole('button', { name: 'Save' }).click();

    await expect(page.getByText('Boosters needed updated')).toBeVisible();
    await expect(form).toHaveCount(0);
    expect(teams(sent)).toEqual([['PUT', TEAM, {
      required_boosters: 4, role_template_override: { tank: 1, healer: 1, mdps: 1, rdps: 1 },
    }]]);
  });

  test('lose their roles when only one is needed', async ({ page }) => {
    const sent = await open(page, PAGE, { order: { required_boosters: 5, role_template_override: FIVE } });
    await action(page).click();
    const form = page.getByRole('form', { name: 'Boosters needed' });
    await boosters(form).fill('1');

    await form.getByRole('button', { name: 'Save' }).click();

    await expect(page.getByText('Boosters needed updated')).toBeVisible();
    expect(teams(sent)).toEqual([['PUT', TEAM, { required_boosters: 1, role_template_override: null }]]);
  });

  // Whoever books it already gave it a price, so the customer can say that they paid and nobody asks for the team.
  const PAID = { payment_submitted_at: '2026-03-01T11:00:00', total_gold: 700000, needs_price: false };
  for (const [name, order, said] of [
    ['one booster', PAID, 'for 1 booster. If that is wrong, change Boosters Needed first.'],
    ['a team', { ...PAID, required_boosters: 5 }, 'for 5 boosters. If that is wrong, change Boosters Needed first.'],
    ['a service', { ...PAID, service_id: RAID.id, service_name: RAID.name }, null],
  ] as const) {
    test(`are said before confirming the payment of an order with ${name}`, async ({ page }) => {
      await open(page, PAGE, { order });

      await page.getByRole('button', { name: 'Confirm Payment' }).click();

      const question = page.getByText(/Confirm that gold was received for order WOW-0050/);
      await expect(question).toBeVisible();
      if (said) await expect(question).toContainText(said);
      else await expect(question).not.toContainText('Boosters Needed');
    });
  }

  test('say why they cannot change', async ({ page }) => {
    const reason = 'The boosters needed can only change before the roll';
    await open(page, PAGE, { refuse: () => reason });
    await action(page).click();
    const form = page.getByRole('form', { name: 'Boosters needed' });
    await boosters(form).fill('4');

    await form.getByRole('button', { name: 'Save' }).click();

    await expect(page.getByText(reason)).toBeVisible();
    await expect(form).toBeVisible();
  });

  const place = { id: 'p1', order_id: ORDER.id, booster_id: 'b1', role: 'lead', payout_amount: null, payment_status: 'unpaid' };
  for (const [name, order, offered] of [
    ['a leader', { status: 'confirmed', booster_id: 'b1', roll_winner_id: 'b1' }, false],
    ['a roll', { status: 'rolling' }, false],
    ['an end', { status: 'cancelled' }, false],
    ['somebody invited', { status: 'confirmed', order_boosters: [{ ...place, status: 'invited' }] }, false],
    ['somebody who declined', { status: 'confirmed', order_boosters: [{ ...place, status: 'declined' }] }, true],
  ] as const) {
    test(`are ${offered ? '' : 'not '}offered in an order with ${name}`, async ({ page }) => {
      await open(page, PAGE, { order });
      await expect(page.getByRole('heading', { name: /WOW-0050/ })).toBeVisible();

      await expect(action(page)).toHaveCount(offered ? 1 : 0);
    });
  }

  for (const [where, path] of [['page', PAGE], ['panel', '/admin/orders']] as const) {
    const showForm = (page: Page) => page.getByRole('button', { name: where === 'panel' ? 'Confirm Payment' : 'Record Payment' }).click();
    const openPayment = async (page: Page) => {
      if (where === 'panel') await page.getByText('WOW-0050', { exact: true }).first().click();
      await showForm(page);
    };
    const pay = async (page: Page, code?: string) => {
      await page.locator('input[name="total_gold"]').fill('700000');
      await page.locator('input[name="amount"]').fill('700000');
      await page.locator('input[name="character"]').fill('Bank');
      await page.locator('input[name="realm"]').fill('Illidan');
      if (code) await page.getByLabel('Code that came with the gold').fill(code);
      else await page.getByRole('checkbox', { name: /It came without a code/ }).check();
      await page.locator('form').getByRole('button', { name: 'Confirm Payment' }).click();
    };

    test(`are asked for with the price of a custom order, in its ${where}`, async ({ page }) => {
      const sent = await open(page, path);
      await openPayment(page);
      await boosters(page).fill('3');

      await pay(page);

      await expect(page.getByText('Payment recorded')).toBeVisible();
      // The payment can confirm the order, and its roll opens at once: the team goes first.
      expect(sent.map((call) => call.path)).toEqual([TEAM, '/transactions']);
      expect(sent[0].body).toEqual({ required_boosters: 3, role_template_override: null });
      expect(sent[1].body).toMatchObject({ total_gold: 700000, gold_amount: 700000, type: 'payment' });
      expect(sent[1].body).not.toHaveProperty('team');
    });

    test(`are saved only with the code of that order, in its ${where}`, async ({ page }) => {
      const other = 'This is not the code of order WOW-0050: the gold is of another one.';
      const sent = await open(page, path, { refuse: (call) => call.body.payment_code === 'PAY-0THER0' ? other : undefined });
      await openPayment(page);
      await boosters(page).fill('3');

      await pay(page, 'PAY-0THER0');

      await expect(page.getByText(other)).toBeVisible();
      expect(sent.map((call) => call.path)).toEqual(['/transactions']);  // it was the wrong order: its team stays as it was

      await pay(page, 'pay-abc 123');
      await expect(page.getByText('Payment recorded')).toBeVisible();
      expect(sent.map((call) => call.path)).toEqual(['/transactions', TEAM, '/transactions']);
    });

    test(`that nobody touched are not sent with the price, in its ${where}`, async ({ page }) => {
      const sent = await open(page, path);
      await openPayment(page);

      await pay(page);

      await expect(page.getByText('Payment recorded')).toBeVisible();
      expect(sent.map((call) => call.path)).toEqual(['/transactions']);
    });

    test(`stop the payment if they are refused, in its ${where}`, async ({ page }) => {
      const sent = await open(page, path, { refuse: (call) => call.path === TEAM ? 'This order already has a booster' : undefined });
      await openPayment(page);
      await boosters(page).fill('3');

      await pay(page);

      await expect(page.getByText('This order already has a booster')).toBeVisible();
      expect(sent.map((call) => call.path)).toEqual([TEAM]);
    });

    test(`that were saved are shown after a payment that failed, in its ${where}`, async ({ page }) => {
      const sent = await open(page, path, { refuse: (call) => call.path === '/transactions' ? 'Order total changed' : undefined });
      await openPayment(page);
      await boosters(page).fill('3');
      await pay(page);
      await expect(page.getByText('Order total changed')).toBeVisible();

      await page.locator('form').getByRole('button', { name: 'Cancel', exact: true }).click();
      await showForm(page);

      await expect(boosters(page)).toHaveValue('3');
      expect(sent.map((call) => call.path)).toEqual([TEAM, '/transactions']);
    });

    test(`are not asked for with the payment of a service, in its ${where}`, async ({ page }) => {
      await open(page, path, { order: { service_id: RAID.id, service_name: RAID.name, total_gold: 500000, needs_price: false } });
      await openPayment(page);

      await expect(page.locator('input[name="amount"]')).toBeVisible();
      await expect(boosters(page)).toHaveCount(0);
    });
  }
});

test.describe('A customer reads that a team does it before paying', () => {
  const NOTICE = 'Team of 5 · price for the whole team';
  const ROLES = '1 Tank, 1 Healer, 2 Melee DPS, 1 Ranged DPS';

  test('in the catalogue, only where it is so', async ({ page }) => {
    await open(page, '/services?game=retail', { user: CUSTOMER });

    await expect(page.getByRole('article', { name: /Heroic Raid/ }).getByText(NOTICE)).toBeVisible();
    await expect(page.getByRole('article', { name: /Weekly Key/ })).toBeVisible();
    await expect(page.getByRole('article', { name: /Weekly Key/ }).getByText('Team of')).toHaveCount(0);
  });

  test('on the page of the service and in the order window', async ({ page }) => {
    await open(page, `/service/${RAID.id}`, { user: CUSTOMER });
    await expect(page.getByText(NOTICE)).toBeVisible();
    await expect(page.getByText(ROLES)).toBeVisible();

    await page.getByRole('button', { name: /order now/i }).click();
    const window = page.getByRole('dialog');
    await expect(window.getByText(NOTICE)).toBeVisible();
    await window.locator('#order-character-name').fill('Thrall');
    await window.locator('#order-realm').fill('Illidan');
    await window.getByRole('button', { name: 'Order for 500,000g' }).click();

    await expect(page).toHaveURL(/\/lookup\?order=/);  // its page has the team (order-page.spec.ts)
  });

  test('nothing is said of one booster', async ({ page }) => {
    await open(page, `/service/${KEY.id}`, { user: CUSTOMER });

    await page.getByRole('button', { name: /order now/i }).click();

    await expect(page.getByRole('dialog').getByRole('button', { name: 'Order for 500,000g' })).toBeVisible();
    await expect(page.getByText('Team of')).toHaveCount(0);
  });

  for (const path of ['/bundles', '/bundle/bundle-1']) {
    test(`in a bundle, at ${path}`, async ({ page }) => {
      await open(page, path, { user: CUSTOMER });

      await expect(page.getByText(NOTICE)).toBeVisible();
      await expect(page.getByText(ROLES)).toHaveCount(path === '/bundles' ? 0 : 1);
    });

    test(`but not of a bundle without a price in that region, at ${path}`, async ({ page }) => {
      await open(page, path, { user: CUSTOMER, bundle: { price: 0, price_eu: 0 } });

      await expect(page.getByText(/not available in/i)).toBeVisible();
      await expect(page.getByText('Team of')).toHaveCount(0);
    });
  }

  test('but not of a service without a price in that region', async ({ page }) => {
    await open(page, `/service/${RAID.id}?region=kr`, { user: CUSTOMER });

    await expect(page.getByText('This service is not available in the KR region')).toBeVisible();
    await expect(page.getByText('Team of')).toHaveCount(0);
  });
});

test('An advertiser who sells a bundle says which one, so that the order gets its team', async ({ page }) => {
  const sent = await open(page, '/advertiser/create', { user: { ...CUSTOMER, role: 'advertiser', roles: ['customer', 'advertiser'] } });
  const what = page.getByLabel('Service or Bundle (optional)');
  const name = page.getByPlaceholder('e.g., Heroic Raid Clear');
  const where = async () => {
    await page.getByLabel('Region *').selectOption('eu');
    await page.getByLabel('Faction *').selectOption('horde');
  };
  const book = async () => {
    await page.getByPlaceholder('123456789012345678').fill('123456789012345678');
    await page.locator('form input[required]').nth(1).fill('Thrall');
    await page.locator('form input[required]').nth(2).fill('Illidan');
    await page.locator('form input[type="number"]').fill('700000');
    await page.getByRole('button', { name: 'Book Order' }).click();
    await expect(what).toBeDisabled();  // the form is empty again
  };

  await where();
  await what.selectOption('bundle:bundle-1');
  await expect(what).toHaveValue('bundle:bundle-1');
  await expect(name).toHaveValue('[BUNDLE] Weekly Pack');
  await expect(name).toBeDisabled();
  await book();

  await where();
  await what.selectOption('bundle:bundle-1');
  await what.selectOption('');  // and it can go back to something else
  await name.fill('Heroic Raid Clear');
  await book();

  expect(sent.map(({ path, body }) => [path, body.bundle_id, body.service_id, body.service_name, body.total_gold])).toEqual([
    ['/advertiser/orders', 'bundle-1', undefined, '[BUNDLE] Weekly Pack', 700000],
    ['/advertiser/orders', undefined, undefined, 'Heroic Raid Clear', 700000],
  ]);
});
