import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { didNotDownload } from '../src/utils/download';
import { ORDER } from './team-page';

/** If the server fails, a page of the panel says what it could not load. It said that there was nothing to do: an empty list,
 *  a zero or "All clear". admin-errors.spec.ts looks at the tabs that already did it. The API is mocked. */

const BOSS = {
  id: 'boss-1', discord_id: '900000000000000004', discord_username: 'Boss', discord_avatar: null, role: 'admin',
  roles: ['customer', 'admin'], is_owner: true, is_guild_member: true, has_seen_walkthrough: true,
};
/** What the API says when it works, for what is not a list. */
const EMPTY: Record<string, unknown> = {
  '/orders/': { orders: [], total: 0, page: 1, page_size: 100 }, '/operations/sla/active': { orders: [] },
  '/admin/booster-earnings': { booster_totals: [], orders: [] }, '/admin/advertiser-earnings': { advertisers: [] },
  '/booster-payments/queue': { queue: [], active_payments: [] }, '/advertiser-payments': { payments: [] },
  '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
  '/operations/disputes/stats': { total: 0, open: 0, resolved: 0, resolution_rate: 0 },
  '/admin/booster-applications/stats': { pending: 0 },
  '/analytics/orders': { total_orders: 0, completion_rate: null, cancellation_rate: 0, orders_change_percent: null, completion_rate_change: null, daily: [] },
  '/analytics/revenue': { total_revenue: 0, total_orders: 0, average_order_value: 0, revenue_change_percent: null, daily: [] },
  '/analytics/services': { services: [], by_category: [] }, '/analytics/peak-hours': { heatmap: [], peak_hour: null, peak_day: null },
  '/analytics/customers': { customers: 0, tiers: [], months: [], top_customers: [] },
  '/analytics/advertiser-performance': {
    advertisers: [], tier_summary: [], summary: { total_sourced_orders: 0, completed_orders: 0, conversion_rate: 0, total_commission_gold: 0, avg_commission_per_order: 0 },
  },
  '/marketing/bundles/all': { bundles: [] }, '/marketing/flash-sales/all': { flash_sales: [] }, '/admin/reviews': { reviews: [], stats: null },
  '/admin/referral-reward': {
    id: 'reward', rate_bp: 1000, max_gold: 50000, is_active: true, booster_rate_bp: 6500, affiliate_rate_bp: 1500, updated_at: '2026-12-28T10:00:00',
  },
};

/** Opens a page of the panel. `state.fails` is how the API answers from then on: 200 is with nothing in it, or with `answers`.
 *  `state.failed` are the paths that it did not give. */
async function open(page: Page, path: string, fails = 500, answers: Record<string, unknown> = {}) {
  const state = { fails, failed: [] as string[], socket: undefined as WebSocketRoute | undefined };
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { state.socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/auth/me') { await route.fulfill({ json: BOSS }); return; }
    if (state.fails !== 200) {
      state.failed.push(pathname);
      await route.fulfill({ status: state.fails, json: { detail: 'Request failed' } });
      return;
    }
    await route.fulfill({ json: answers[pathname] ?? EMPTY[pathname] ?? [] });
  });
  await page.goto(path);
  return state;
}

const failed = (page: Page, what: string) => page.getByRole('alert').filter({ hasText: `We couldn't load ${what}.` });

for (const [name, path, whats, lies] of [
  ['the orders', '/admin/orders', ['the orders'], ['No orders yet']],
  ['the users', '/admin/people/users', ['the users'], ['No users yet']],
  ['the applications of the boosters', '/admin/people/applications', ['the booster applications'], ['No booster applications yet', '0 pending']],
  ['the applications of the advertisers', '/admin/people/applications?tab=advertisers', ['the advertiser applications'], ['No advertiser applications yet', '0 pending']],
  ['the reviews', '/admin/people/reviews', ['the reviews'], ['No Reviews Yet']],
  ['the services', '/admin/catalog/services', ['the services'], ['No Services Yet']],
  ['the bundles and the sales', '/admin/catalog/bundles', ['the bundles', 'the flash sales'], ['No bundles yet', 'No flash sales yet']],
  ['the games', '/admin/catalog/games', ['the games'], ['No Games Yet']],
  ['the partners', '/admin/system/partners', ['the partners'], ['No partners yet']],
  ['the operations', '/admin/analytics/operations', ['the figures of the late orders', 'the time limits', 'the late orders', 'how the boosters are ranked'],
    ['No time limits yet', 'No late orders', 'No boosters available']],
  ['the disputes', '/admin/orders/disputes', ['the disputes', 'the figures of the disputes'], ['No disputes yet']],
  ['the payouts of the advertisers', '/admin/payments/advertiser', ['what the advertisers are owed', 'the gold with advertisers'],
    ['No advertisers to pay', 'No advertiser earnings yet', '0g']],
  ['the history of those payouts', '/admin/payments/advertiser?tab=history', ['the advertiser payouts'], ['No advertiser payouts yet']],
  ['the refunds', '/admin/payments/transactions', ['the refunds', 'the transactions'], ['No refunds to send', 'No transactions yet']],
  ['the analytics', '/admin/analytics/revenue', ['the order volume', 'the revenue', 'the services by revenue', 'the peak hours',
    'the customers', 'the advertiser analytics', 'the booster performance'], ['No boosters yet', 'Nobody has a completed order yet']],
] as const) {
  test(`${name}: a failed load says so, and can be tried again`, async ({ page }) => {
    const state = await open(page, path);

    for (const what of whats) await expect(failed(page, what).first()).toBeVisible({ timeout: 15_000 });
    const main = page.locator('main');
    for (const lie of lies) await expect(main.getByText(lie, { exact: true })).toHaveCount(0);

    state.fails = 200;
    await failed(page, whats[0]).first().getByRole('button', { name: 'Try again' }).click();
    await expect(failed(page, whats[0])).toHaveCount(0);

    // It is what the page says when there is really nothing: with other words, nobody would know that a failure says it
    await page.reload();
    for (const lie of lies) await expect(main.getByText(lie, { exact: true }).first(), lie).toBeVisible();
  });
}

test('the first page of the panel does not say that all is clear when it cannot know it', async ({ page }) => {
  const state = await open(page, '/admin');
  const cards = page.locator('[data-walkthrough="command-center"]');

  await expect(cards.getByText('Could not be loaded')).toHaveCount(6, { timeout: 15_000 });
  await expect(cards.getByText('—', { exact: true })).toHaveCount(6);
  await expect(cards.getByText(/All clear|Nobody waits/)).toHaveCount(0);

  state.fails = 200;
  await page.reload();
  await expect(cards.getByText('All clear')).toHaveCount(4);
  await expect(cards.getByText('Nobody waits for gold')).toHaveCount(2);
  await expect(cards.getByText('0', { exact: true })).toHaveCount(6);
  await expect(cards.getByText('Could not be loaded')).toHaveCount(0);
});

for (const [name, path, asked, answer, shown, message] of [
  ['the orders', '/admin/orders', '/orders/', { orders: [ORDER], total: 1, page: 1, page_size: 100 }, 'WOW-7',
    { type: 'new_order', data: { order_number: 'WOW-8' } }],
  ['the first page', '/admin', '/admin/owed', {
    boosters: { waiting: [{ id: 'booster-1', name: 'Ana', gold: 13000, since: '2026-12-20T10:00:00' }], started: { payouts: 0, gold: 0, to_send: 0 } },
    advertisers: { waiting: [], started: { payouts: 0, gold: 0, to_send: 0 } },
  }, 'Ana',
    { type: 'payout_update', data: {} }],
] as const) {
  test(`${name}: what was read stays when only its refresh fails`, async ({ page }) => {
    const state = await open(page, path, 200, { [asked]: answer });
    const main = page.locator('main');
    await expect(main.getByText(shown, { exact: true }).first()).toBeVisible({ timeout: 15_000 });
    await expect.poll(() => state.socket !== undefined).toBe(true);

    state.fails = 500;
    state.socket!.send(JSON.stringify(message));
    await expect.poll(() => state.failed.filter((path) => path === asked).length, { timeout: 15_000 }).toBeGreaterThan(1);  // it tries twice
    await page.waitForTimeout(500);  // the page takes a moment to know it

    await expect(main.getByText(shown, { exact: true }).first()).toBeVisible();
    await expect(main.getByText(/could not be loaded|couldn't load/i)).toHaveCount(0);
  });
}

/** What the audit log, the transactions, the statistics, the receivers and the rates say when it works. */
const TIER = {
  id: 'silver', tier_level: 'silver', display_name: 'Silver', min_orders_30d: 10, min_completion_rate: 0.8, how_to_reach: '10 completed orders in 30 days',
  commission_rate_bp: 2000, commission_rate_display: '20%', booster_rate_bp: 6500, platform_rate_bp: 1500, color: '#C0C0C0', sort_order: 1,
  is_active: true, updated_at: '2026-12-28T10:00:00.123456',
};
for (const [name, path, asked, answer, shown] of [
  ['the audit log', '/admin/system/audit', '/admin/audit-logs', { total: 1, logs: [{
    id: 'log-1', user_id: 'admin-1', user_name: 'Auditor', user_role: 'admin', action: 'order_updated', resource_type: 'order', resource_id: ORDER.id,
    resource_name: 'WOW-0077', details: {}, ip_address: null, created_at: '2026-12-20T10:00:00',
  }] }, 'WOW-0077'],
  ['the transactions', '/admin/payments/transactions', '/transactions', { total: 1, transactions: [{
    id: 'tx-1', order_id: ORDER.id, type: 'payment', type_name: 'Payment', received_by: 'The platform', received_with: null, gold_amount: 8125, payment_method: 'trade', confirmed_by_discord_username: 'Boss', notes: null,
    paid_by_character: null, paid_by_realm: null, character_received: null, realm_received: null, confirmed_at: '2026-12-20T10:05:00',
    created_at: '2026-12-20T10:00:00', order_number: 'WOW-0078', service_name: 'Mythic+ 10',
  }] }, 'WOW-0078'],
  ['the statistics', '/admin', '/admin/stats', { total_orders: 3, orders_by_status: { completed: 2 }, total_gold_earned: 40625, orders_today: 1 },
    '40,625g'],
  ['the gold receivers', '/admin/payments/receivers', '/admin/gold-receivers', { missing: [], receivers: [{
    id: 'r-1', region: 'eu', faction: 'horde', character_name: 'Bankalt', character_realm: 'Draenor', is_active: true, is_shown: true,
  }] }, /Bankalt/],
  ['the rates', '/admin/payments/rates', '/admin/tiers', [TIER], /^10 completed orders in 30 days/],
] as const) {
  test(`${name}: what was read stays when it is read again and fails`, async ({ page }) => {
    await page.clock.install();
    const state = await open(page, path, 200, { [asked]: answer });
    const main = page.locator('main');
    await expect(main.getByText(shown).first()).toBeVisible({ timeout: 15_000 });
    await page.waitForLoadState('networkidle');

    state.fails = 500;
    await page.clock.fastForward(61_000);  // what was read is not fresh any more
    await page.evaluate(() => {  // the computer wakes up, and the page reads again what it shows
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    const asks = () => state.failed.filter((path) => path === asked).length;
    await expect.poll(async () => { await page.clock.runFor(1000); return asks(); }, { timeout: 15_000 }).toBeGreaterThan(1);  // it tries twice
    await page.clock.runFor(2000);  // the page takes a moment to know it

    await expect(main.getByText(shown).first()).toBeVisible();
    await expect(main.getByText(/couldn't load/i)).toHaveCount(0);
  });
}

test('an order that could not be read is not one that does not exist', async ({ page }) => {
  await open(page, `/admin/orders/${ORDER.id}`);

  await expect(failed(page, 'this order')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('Order Not Found')).toHaveCount(0);
});

for (const status of [404, 422]) {
  test(`an order that does not exist says so: ${status}`, async ({ page }) => {
    await open(page, `/admin/orders/${ORDER.id}`, status);

    await expect(page.getByText('Order Not Found')).toBeVisible();
    await expect(failed(page, 'this order')).toHaveCount(0);
  });
}

/** What the page remembers until it is loaded again. */
const remember = (page: Page) => page.evaluate(() => { (window as unknown as { same: boolean }).same = true; });
const isTheSame = (page: Page) => page.evaluate(() => (window as unknown as { same?: boolean }).same === true);
const broken = (page: Page) => failed(page, 'this page');

test('a page whose file did not download once is there after Try again', async ({ page }) => {
  // The browser keeps what an import gave, also when it failed, so only a new load of the page asks for the file again
  let asked = 0;
  await page.route(/\/OrdersTab[-.][^/]*$/, (route) => (asked++ ? route.continue() : route.abort('failed')));
  await open(page, '/admin/orders', 200);
  await expect(broken(page)).toBeVisible({ timeout: 15_000 });
  await remember(page);

  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(page.locator('main').getByText('No orders yet')).toBeVisible({ timeout: 15_000 });
  await expect(broken(page)).toHaveCount(0);
  expect(await isTheSame(page)).toBe(false);
});

test('each browser says in its own words that a file did not download', () => {
  for (const [says, isIt] of [
    ['Failed to fetch dynamically imported module: https://x.test/assets/OrdersTab-1a2b.js', true],  // Chrome
    ['error loading dynamically imported module: https://x.test/assets/OrdersTab-1a2b.js', true],  // Firefox
    ['Importing a module script failed.', true], ["'text/html' is not a valid JavaScript MIME type.", true],  // Safari
    ['Unable to preload CSS for /assets/OrdersTab-1a2b.css', true],  // Vite
    ["Cannot read properties of null (reading 'name')", false], ['Failed to fetch', false], ['', false],
  ] as const) expect(didNotDownload(new Error(says)), says).toBe(isIt);
  expect(didNotDownload(null)).toBe(false);
});

test('any other error of a page is tried again without loading it all', async ({ page }) => {
  await open(page, '/admin/system/partners', 200, { '/admin/partners': [null] });  // something that the page cannot show
  await expect(broken(page)).toBeVisible({ timeout: 15_000 });
  await remember(page);

  await page.getByRole('link', { name: 'All Orders' }).click();
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(page.locator('main').getByText('No orders yet')).toBeVisible({ timeout: 15_000 });
  expect(await isTheSame(page)).toBe(true);
});
