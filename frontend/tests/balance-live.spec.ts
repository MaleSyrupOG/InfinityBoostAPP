import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { sayWhere } from './shop';

// The balance is one for the web and for Discord, so an open page changes when an order of the other side uses it or
// gives it back. The API sends `balance_update` after both (backend/tests/test_discord_balance.py), without a figure:
// each page asks for the one it shows.

const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Heroic Raid Carry', category: 'RAID', description: 'One run.',
  plain_description: 'One run', price_eu: 100000, price_us: 100000, price_kr: 100000, price_tw: 100000, is_active: true,
  image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60, options: [], game: null,
};
const CREATED = {
  id: 'order-001', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 40000, gold_paid: 0,
  needs_price: false, paid_with_balance: false, affiliate_balance_used: 40000, loyalty_balance_used: 20000, required_boosters: 1,
  customer_id: 'user-001', service_id: SERVICE.id, service_name: SERVICE.name, character_name: 'Arthas', character_realm: 'Silvermoon',
  faction: 'alliance', region: 'eu', created_at: '2026-12-28T10:00:00', booster_names: [],
};
const CHANGED = 'What is left to pay has changed: 100,000g - 20,000g milestone balance = 80,000g. '
  + 'Nothing was ordered. Please check it and order again.';

/** A signed-in customer with an open page. What they have can change at any time, as when Discord spends it. */
async function open(page: Page, path: string, discount = 0) {
  const has = { affiliate: 40000, milestones: 20000, discount };
  const orders: Record<string, unknown>[] = [];
  const state = { order: { json: CREATED } as { json: object; status?: number } };
  const sockets: WebSocketRoute[] = [];
  await page.routeWebSocket('**/ws/orders', (ws) => {
    sockets.push(ws);
    ws.onMessage(() => ws.send(JSON.stringify({ type: 'connected' })));
  });
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname === '/orders/' && request.method() === 'POST') {
      orders.push(request.postDataJSON());
      return route.fulfill(state.order);
    }
    const known: Record<string, unknown> = {
      '/auth/me': {
        id: 'user-001', discord_id: '123456789', discord_username: 'TestUser', discord_avatar: null, role: 'customer',
        roles: ['customer'], is_guild_member: true, has_seen_walkthrough: true,
      },
      [`/services/${SERVICE.id}`]: SERVICE,
      [`/services/${SERVICE.id}/price`]: { total_gold: 100000, full_price: 100000, sale_name: null },
      '/customer/characters': [], '/orders/lookup/WOW-0100': CREATED,
      '/customer/discount-preview': { discount_percentage: has.discount, tier_display: 'Gold', color: '#FFD700' },
      '/marketing/affiliate/balance': { balance: has.affiliate, has_balance: has.affiliate > 0 },
      '/customer/loyalty-balance': { balance: has.milestones, has_balance: has.milestones > 0 },
      '/marketing/affiliate/me': {
        enrolled: true, recent_earnings: [], referrals: [], conversion_rate: 0,
        affiliate: {
          id: 'affiliate-1', referral_code: 'ABC', custom_code: null, active_code: 'ABC', tier: 'bronze',
          tier_info: { name: 'Bronze', commission_rate: 5 }, next_tier: null, total_referrals: 0, successful_referrals: 0,
          total_gold_generated: 0, total_earnings: 0, available_balance: has.affiliate, lifetime_payouts: 0,
          is_active: true, is_verified: true, referral_link: '/?ref=ABC',
        },
      },
    };
    return route.fulfill(pathname in known ? { json: known[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  await expect.poll(() => sockets.length).toBeGreaterThan(0);
  const hear = (type: string, data: object = {}) => sockets[sockets.length - 1].send(JSON.stringify({ type, data }));
  return { has, orders, state, sockets, hear };
}

async function openWindow(page: Page, discount = 0) {
  const live = await open(page, `/service/${SERVICE.id}`, discount);
  await page.getByRole('button', { name: /order now/i }).click();
  await expect(page.getByText('Use my affiliate balance (40,000g)')).toBeVisible();
  return live;
}

const submit = (page: Page) => page.getByRole('button', { name: /^order for/i });

async function send(page: Page) {
  await page.getByLabel(/character name/i).fill('Arthas');
  await page.getByLabel(/realm/i).fill('Silvermoon');
  await sayWhere(page);
  await submit(page).click();
}

test('the open order window follows an order of Discord and its cancellation', async ({ page }) => {
  const { has, hear } = await openWindow(page);
  await page.getByRole('checkbox', { name: /affiliate/i }).check();
  await page.getByRole('checkbox', { name: /milestone/i }).check();
  await expect(submit(page)).toHaveText('Order for 40,000g');

  Object.assign(has, { affiliate: 0, milestones: 5000 });
  hear('balance_update');
  await expect(submit(page)).toHaveText('Order for 95,000g');
  await expect(page.getByRole('checkbox', { name: /affiliate/i })).toHaveCount(0);
  await expect(page.getByText('Use my milestone balance (5,000g)')).toBeVisible();
  // The rest of the sum stays on the screen without the balance that is gone.
  await expect(page.getByRole('group', { name: 'Price' }).locator('dl > div'))
    .toHaveText(['Service100,000g', 'Milestone balance−5,000g', 'You pay95,000g']);

  Object.assign(has, { affiliate: 40000, milestones: 20000 });
  hear('balance_update');
  await expect(page.getByText('Use my affiliate balance (40,000g)')).toBeVisible();
  await expect(page.getByText('Use my milestone balance (20,000g)')).toBeVisible();
});

test('the open affiliate page follows them too', async ({ page }) => {
  const { has, hear } = await open(page, '/affiliate');
  const balance = page.getByText('Balance', { exact: true }).locator('../..');
  await expect(balance).toContainText('40,000g');

  has.affiliate = 0;
  hear('balance_update');
  await expect(balance).toContainText(/Balance0g/);

  has.affiliate = 40000;
  hear('balance_update');
  await expect(balance).toContainText('40,000g');
});

test('a page that lost the connection reads the balance when it is back', async ({ page }) => {
  const { has, sockets } = await openWindow(page);
  has.affiliate = 10000;
  const before = sockets.length;  // the dev server mounts the page twice, and drops its first connection
  await sockets[before - 1].close();
  await expect.poll(() => sockets.length).toBeGreaterThan(before);
  await expect(page.getByText('Use my affiliate balance (10,000g)')).toBeVisible();
});

test('the gold of a milestone is in the open order window', async ({ page }) => {
  const { has, hear } = await openWindow(page);
  const early = page.waitForResponse('**/customer/loyalty-balance');
  hear('milestone', { label: 'Regular!', reward_type: 'bonus_gold', reward_value: 25000 });
  await early;  // the API says it before it saves it, so the first answer can be the old balance
  has.milestones = 45000;
  await expect(page.getByText('Use my milestone balance (45,000g)')).toBeVisible();
});

test('an order sends what it showed and its page keeps it', async ({ page }) => {
  const { has, orders, hear } = await openWindow(page);
  await page.getByRole('checkbox', { name: /affiliate/i }).check();
  await page.getByRole('checkbox', { name: /milestone/i }).check();
  await send(page);

  await expect(page).toHaveURL('/lookup?order=WOW-0100');
  expect(orders).toHaveLength(1);
  expect(orders[0]).toMatchObject({
    expected_price: 100000, expected_to_pay: 40000, use_affiliate_balance: true, affiliate_balance_amount: 40000,
    use_loyalty_balance: true, loyalty_balance_amount: 20000,
  });

  // The balance is spent now. What this order took from it does not change.
  Object.assign(has, { affiliate: 0, milestones: 0 });
  hear('balance_update');
  await expect(page.getByText('Affiliate balance', { exact: true }).locator('..')).toContainText('-40,000g');
  await expect(page.getByText('Milestone balance', { exact: true }).locator('..')).toContainText('-20,000g');
});

test('an order refused because the balance changed shows the new figures', async ({ page }) => {
  const { has, orders, state } = await openWindow(page);
  await page.getByRole('checkbox', { name: /affiliate/i }).check();
  await page.getByRole('checkbox', { name: /milestone/i }).check();
  has.affiliate = 0;  // Discord spent it and this page has not heard yet
  state.order = { status: 409, json: { detail: CHANGED } };
  await send(page);

  await expect(page.getByText(CHANGED)).toBeVisible();
  await expect(submit(page)).toHaveText('Order for 80,000g');

  state.order = { json: { ...CREATED, total_gold: 80000, affiliate_balance_used: 0 } };
  await submit(page).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0100');
  expect(orders[1]).toMatchObject({ expected_to_pay: 80000, use_affiliate_balance: false, loyalty_balance_amount: 20000 });
});

test('an order refused because the discount is lower shows the new sum and can be sent again', async ({ page }) => {
  const { has, orders, state } = await openWindow(page, 5);
  await page.getByRole('checkbox', { name: /affiliate/i }).check();
  await expect(submit(page)).toHaveText('Order for 55,000g');
  has.discount = 0;  // the page reads the discount again only every five minutes
  state.order = { status: 409, json: { detail: CHANGED } };
  await send(page);
  await expect(submit(page)).toHaveText('Order for 60,000g');

  state.order = { json: { ...CREATED, total_gold: 60000 } };
  await submit(page).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0100');
  expect(orders.map((order) => order.expected_to_pay)).toEqual([55000, 60000]);
});
