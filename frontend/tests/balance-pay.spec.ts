import { test, expect, type Page } from '@playwright/test';

// A customer can pay with gold the platform owes them. total_gold is only what is left to send, so 0 can
// also be a paid order (the API says it), and the pay of the boosters comes from the API: the web does not work it out.

const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Heroic Raid Carry', category: 'RAID', description: 'One run.',
  plain_description: 'One run', price_eu: 100000, price_us: 100000, price_kr: 100000, price_tw: 100000, is_active: true,
  image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60, options: [], game: null,
};

const ORDER = {
  id: 'order-001', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 0,
  needs_price: false, paid_with_balance: true, gold_paid: 0, character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null,
  faction: 'alliance', region: 'eu', customer_id: 'user-001', booster_id: null, advertiser_id: null,
  service_id: SERVICE.id, service_name: SERVICE.name, service_category: 'RAID', selected_options: null, notes: null,
  discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, payment_due_at: null, roll_ends_at: null, roll_count: 0,
  assembly_status: null, required_boosters: 1, estimated_minutes: 60, version: 1, reorder_from_id: null,
  affiliate_balance_used: 100000, order_boosters: [],
};
const CUSTOM = {
  ...ORDER, needs_price: true, paid_with_balance: false, service_id: null, service_name: null, affiliate_balance_used: 0,
};
// A sale took the whole price off: nobody used a balance
const FREE = { ...ORDER, paid_with_balance: false, affiliate_balance_used: 0 };
const page1 = (order: object) => ({ orders: [order], total: 1, page: 1, page_size: 20, total_pages: 1 });

/** Answer the API as a signed-in user. Returns the paths of the requests that change something. */
async function open(page: Page, role: string, path: string, answers: Record<string, unknown>) {
  const sent: string[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const { pathname } = new URL(route.request().url());
    const known: Record<string, unknown> = {
      '/auth/me': {
        id: 'user-001', discord_id: '123456789', discord_username: 'TestUser', discord_avatar: null, role,
        roles: ['customer', role], is_guild_member: true, has_seen_walkthrough: true, is_owner: role === 'admin',
      },
      '/config': { booster_earnings_rate: 0.65 },
      '/orders/order-001/history': [], '/customer/characters': [],
      ...answers,
    };
    if (route.request().method() !== 'GET') sent.push(pathname);
    await route.fulfill(pathname in known ? { json: known[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return sent;
}

for (const [name, order, shown, hidden] of [
  ['an order paid with balance', { ...ORDER, status: 'confirmed' }, 'Paid with balance', 'Price TBD'],
  ['a custom order', CUSTOM, 'Price TBD', 'Paid with balance'],
  ['an order that costs nothing', FREE, '0g', /Paid with balance|Price TBD|Your balance/],
] as const) {
  test(`the price of ${name} says why it is zero`, async ({ page }) => {
    await open(page, 'customer', '/lookup?order=WOW-0100', { '/orders/lookup/WOW-0100': order });
    await expect(page.getByText(shown, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(hidden)).toHaveCount(0);
    await expect(page.getByText('How to Pay:')).toHaveCount(0);

    await page.unrouteAll();
    await open(page, 'customer', '/dashboard', { '/orders/': page1(order) });
    await expect(page.getByText(shown, { exact: true }).first()).toBeVisible();
    await expect(page.getByText(hidden)).toHaveCount(0);
  });
}

for (const [name, order, says] of [
  ['that costs nothing', FREE, 'The total is 0g: there is no gold to trade now. An admin will review your order.'],
  ['that waits for its price', CUSTOM, /Awaiting Quote/],
  ['with a price', { ...FREE, total_gold: 5000, affiliate_balance_used: 0 }, 'How to Pay:'],
] as const) {
  const asksForIt = name === 'with a price';
  test(`the status of an order ${name} ${asksForIt ? 'asks for the payment' : 'asks for no payment'}`, async ({ page }) => {
    await open(page, 'customer', '/lookup?order=WOW-0100', { '/orders/lookup/WOW-0100': order });
    const heading = page.getByRole('heading', { name: 'WOW-0100' }).locator('../../..');
    await expect(heading.getByText(asksForIt ? 'Pending Payment' : 'Pending', { exact: true })).toBeVisible();
    await expect(page.getByText(says).first()).toBeVisible();
    // The first of its stages has the same name
    const stages = page.getByRole('list').filter({ hasText: 'Payment Confirmed' });
    await expect(stages.getByRole('listitem').first()).toHaveText(asksForIt ? 'Pending Payment' : 'Pending');
    await expect(page.getByText('Pending Payment')).toHaveCount(asksForIt ? 2 : 0);

    await page.unrouteAll();
    await open(page, 'customer', '/dashboard', { '/orders/': page1(order) });
    const row = page.getByRole('row').filter({ hasText: 'WOW-0100' });
    await expect(row.getByText(asksForIt ? 'Pending Payment' : 'Pending', { exact: true })).toBeVisible();
  });
}

for (const [name, order] of [['paid with balance', ORDER], ['that cost nothing', FREE]] as const) {
  test(`an order ${name} that goes on does not say that somebody had to pay it`, async ({ page }) => {
    await open(page, 'customer', '/lookup?order=WOW-0100', { '/orders/lookup/WOW-0100': { ...order, status: 'confirmed' } });

    await expect(page.getByRole('listitem').first()).toHaveText('Pending');
    await expect(page.getByRole('listitem').nth(1)).toHaveText('Payment Confirmed');
    await expect(page.getByText('Pending Payment')).toHaveCount(0);
  });
}

for (const [total_gold, first] of [[0, 'Pending'], [5000, 'Pending Payment']] as const) {
  test(`the history of a dispute about an order of ${total_gold}g starts with ${first}`, async ({ page }) => {
    const dispute = {
      id: 'dispute-1', order_id: ORDER.id, order_number: ORDER.order_number, category: 'timing', subject: 'It is late', description: 'Very',
      status: 'open', priority: 1, created_at: ORDER.created_at, updated_at: ORDER.created_at, evidence: [],
    };
    const change = { type: 'status', actor_type: 'system', created_at: ORDER.created_at };
    await open(page, 'customer', '/disputes', {
      '/operations/disputes/my': { disputes: [dispute] },
      '/operations/disputes/dispute-1': { ...dispute, context: {
        timeline: [{ ...change, from_value: null, to_value: 'pending' }, { ...change, from_value: 'pending', to_value: 'confirmed' }],
        payment_status: { total_gold, gold_paid: total_gold, is_paid: true },
      } },
    });
    await page.getByText('It is late').click();

    const history = page.getByText('Order Timeline', { exact: true }).locator('..');
    await expect(history.getByText(first, { exact: true })).toHaveCount(2);
    await expect(history).toContainText(`${first}→Payment Confirmed`);
  });
}

test('an order from before the rule waits for the staff and asks for no gold', async ({ page }) => {
  await open(page, 'customer', '/lookup?order=WOW-0100', { '/orders/lookup/WOW-0100': ORDER });

  await expect(page.getByText(/your balance covers this order/i)).toBeVisible();
  await expect(page.getByText(/How to Pay|Awaiting Quote/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Mark payment as submitted' })).toHaveCount(0);
});

test('an order that the balance pays whole asks for no gold', async ({ page }) => {
  await open(page, 'customer', `/service/${SERVICE.id}`, {
    [`/services/${SERVICE.id}`]: SERVICE,
    [`/services/${SERVICE.id}/price`]: { total_gold: 100000, full_price: 100000, sale_name: null },
    '/marketing/affiliate/balance': { balance: 100000, has_balance: true },
    '/orders/': { ...ORDER, status: 'confirmed' }, '/orders/lookup/WOW-0100': { ...ORDER, status: 'confirmed' },
  });
  await page.getByRole('button', { name: /order now/i }).click();
  await page.getByLabel(/character name/i).fill('Arthas');
  await page.getByLabel(/realm/i).fill('Silvermoon');
  await page.getByRole('button', { name: /^order for/i }).click();

  await expect(page).toHaveURL('/lookup?order=WOW-0100');
  await expect(page.getByText('Paid with balance', { exact: true })).toBeVisible();
  await expect(page.getByText('-100,000g')).toBeVisible();
  await expect(page.getByText(/How to Pay|Amount Due|PAY-ABC123/)).toHaveCount(0);
  await expect(page.getByText('Payment Confirmed', { exact: true }).first()).toBeVisible();
});

// The loyalty discount comes off the whole price, whatever the balance: 5% of 100,000 is always 5,000.
for (const { name, affiliate, milestones, lines } of [
  { name: 'no balance', affiliate: 0, milestones: 0, lines: ['Service price:100,000g', 'Silver discount (5%):-5,000g', 'You pay:95,000g'] },
  { name: 'part of it with affiliate balance', affiliate: 40000, milestones: 0,
    lines: ['Original price:100,000g', 'Silver discount (5%):-5,000g', 'Affiliate credit:-40,000g', 'You pay:55,000g'] },
  { name: 'affiliate balance for more than the discounted price', affiliate: 100000, milestones: 0,
    lines: ['Original price:100,000g', 'Silver discount (5%):-5,000g', 'Affiliate credit:-95,000g', 'You pay:0g'] },
  { name: 'part of it with milestone balance', affiliate: 0, milestones: 40000,
    lines: ['Service price:100,000g', 'Silver discount (5%):-5,000g', 'Milestone balance:-40,000g', 'You pay:55,000g'] },
  { name: 'more balance than the price', affiliate: 60000, milestones: 90000,
    lines: ['Original price:100,000g', 'Silver discount (5%):-5,000g', 'Affiliate credit:-60,000g', 'Milestone balance:-35,000g', 'You pay:0g'] },
]) {
  test(`the order window takes the loyalty discount off the whole price with ${name}`, async ({ page }) => {
    await open(page, 'customer', `/service/${SERVICE.id}`, {
      [`/services/${SERVICE.id}`]: SERVICE,
      [`/services/${SERVICE.id}/price`]: { total_gold: 100000, full_price: 100000, sale_name: null },
      '/customer/discount-preview': { tier: 'silver', tier_display: 'Silver', discount_percentage: 5, color: '#C0C0C0' },
      '/marketing/affiliate/balance': { balance: affiliate, has_balance: affiliate > 0 },
      '/customer/loyalty-balance': { balance: milestones, has_balance: milestones > 0 },
    });
    await page.getByRole('button', { name: /order now/i }).click();
    if (affiliate) await page.getByRole('switch', { name: /affiliate/i }).click();
    if (milestones) await page.getByRole('switch', { name: /milestone/i }).click();

    const pay = lines[lines.length - 1].split(':')[1];
    await expect(page.getByRole('button', { name: /^order for/i })).toHaveText(`Order for ${pay}`);
    const breakdown = page.getByText('You pay:').locator('../..').locator(':scope > div');
    await expect(breakdown).toHaveText(lines);
  });
}

for (const status of ['pending', 'confirmed']) {
  test(`the staff can confirm an order that a balance pays only while it is ${status}`, async ({ page }) => {
    const order = { ...ORDER, status };
    const sent = await open(page, 'admin', '/admin/orders/order-001', {
      '/orders/order-001': order, '/admin/orders/order-001/confirm-payment': { ...order, status: 'confirmed' },
    });
    await expect(page.getByText('Paid with balance').first()).toBeVisible();
    const confirm = page.getByRole('button', { name: 'Confirm Payment' });
    if (status === 'confirmed') return await expect(confirm).toHaveCount(0);

    await expect(page.getByRole('button', { name: /Reject Payment|Record Payment/ })).toHaveCount(0);
    await confirm.click();
    await page.getByRole('button', { name: 'Confirm Payment' }).last().click();
    await expect.poll(() => sent).toContain('/admin/orders/order-001/confirm-payment');
  });
}

test('the staff still sets the price of an order that costs nothing', async ({ page }) => {
  await open(page, 'admin', '/admin/orders/order-001', { '/orders/order-001': FREE });
  await expect(page.getByRole('button', { name: 'Record Payment' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Confirm Payment' })).toHaveCount(0);
  await expect(page.getByText('Paid with balance')).toHaveCount(0);
});

for (const [name, order, records] of [
  ['confirms an order that a balance pays without recording gold', ORDER, false],
  ['records the gold of any other order', { ...FREE, total_gold: 60000 }, true],
] as const) {
  test(`the panel of the orders list ${name}`, async ({ page }) => {
    const sent = await open(page, 'admin', '/admin/orders', {
      '/orders/': page1(order), '/admin/orders/order-001/confirm-payment': { ...order, status: 'confirmed' },
    });
    await page.getByText('WOW-0100').first().click();
    await page.getByRole('button', { name: 'Confirm Payment' }).click();

    if (records) {
      await expect(page.getByRole('heading', { name: 'Record Payment' })).toBeVisible();
      expect(sent).toEqual([]);
      return;
    }
    await expect.poll(() => sent).toEqual(['/admin/orders/order-001/confirm-payment']);
    await expect(page.getByRole('heading', { name: 'Record Payment' })).toHaveCount(0);
  });
}

test('the boosters read their pay from the API', async ({ page }) => {
  // 60,000 to send and 40,000 of balance: 65% of the whole price.
  const order = { ...ORDER, total_gold: 60000, paid_with_balance: false, affiliate_balance_used: 40000, my_payout: 65000 };
  const rolling = { ...order, status: 'rolling', roll_ends_at: '2126-12-26T19:00:00' };
  await open(page, 'booster', '/booster/queue', { '/orders/rolling/active': [rolling], '/orders/order-001/rolls': [] });
  await page.getByText('Heroic Raid Carry').click();
  await expect(page.getByText('65,000g')).toHaveCount(2); // the list, and "Your Payout"
  await expect(page.getByText('39,000g')).toHaveCount(0);

  for (const status of ['confirmed', 'in_progress', 'completed']) {
    await page.unrouteAll();
    const job = { order_id: order.id, order_number: 'WOW-0100', run_number: null, service_name: 'Heroic Raid Carry', character_name: 'A', character_realm: 'B', gold_amount: 65000, status: 'pending', completed_at: null, rating: null };
    await open(page, 'booster', '/booster/orders', status === 'completed'
      ? { '/orders/': { orders: [], total: 0, page: 1, page_size: 100 }, '/orders/my-completed': { jobs: [job], total: 1, page: 1, page_size: 10 } }
      : { '/orders/': page1({ ...order, status, booster_id: 'user-001' }) });
    await expect(page.getByText('65,000g').first()).toBeVisible();
    await expect(page.getByText('39,000g')).toHaveCount(0);
  }
});

test('an offered order says that it is paid', async ({ page }) => {
  await open(page, 'booster', '/booster/orders', {
    '/orders/assigned': [{ ...ORDER, status: 'confirmed', booster_id: 'user-001', payout_amount: 65000, invitation_expires_at: null }],
  });
  await page.getByText('Heroic Raid Carry').first().click();
  await expect(page.getByText('Paid with balance').first()).toBeVisible();
  await expect(page.getByText('65,000g').first()).toBeVisible();
  await expect(page.getByText('TBD')).toHaveCount(0);
});

test('the queue does not call a paid order one without a price', async ({ page }) => {
  await open(page, 'booster', '/booster/queue', {
    '/orders/queue': [{ ...ORDER, status: 'confirmed', payout_gold: 65000, required_roles: null, filled_roles: null }],
  });
  await expect(page.getByText('Paid with balance').first()).toBeVisible();
  await expect(page.getByText('65,000g').first()).toBeVisible();
  await expect(page.getByText('TBD')).toHaveCount(0);
});
