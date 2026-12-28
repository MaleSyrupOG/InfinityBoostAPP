import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { ORDER } from './team-page';

/** If the server fails, a page of the panel says what it could not load. It said that there was nothing to do: an empty list,
 *  a zero or "All clear". admin-errors.spec.ts looks at the tabs that already did it. The API is mocked. */

const BOSS = {
  id: 'boss-1', discord_id: '900000000000000004', discord_username: 'Boss', discord_avatar: null, role: 'admin',
  roles: ['customer', 'admin'], admin_permissions: ['*'], is_guild_member: true, has_seen_walkthrough: true,
};
/** What the API says when it works, for what is not a list. */
const EMPTY: Record<string, unknown> = {
  '/orders/': { orders: [], total: 0, page: 1, page_size: 100 }, '/operations/sla/active': { orders: [] },
  '/admin/booster-earnings': { booster_totals: [], orders: [] }, '/admin/advertiser-earnings': { advertisers: [] },
  '/booster-payments/queue': { queue: [], active_payments: [] }, '/advertiser-payments': { payments: [] },
  '/operations/disputes/stats': { total: 0, open: 0, resolved: 0, resolution_rate: 0 },
  '/admin/booster-applications/stats': { pending: 0, reviewing: 0, approved: 0, rejected: 0, total: 0 },
  '/marketing/bundles/all': { bundles: [] }, '/marketing/flash-sales/all': { flash_sales: [] }, '/admin/reviews': { reviews: [], stats: null },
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
  ['the orders', '/admin/orders', ['the orders'], ['No orders found']],
  ['the users', '/admin/people/users', ['the users'], ['No users found', 'Users (0)']],
  ['the applications', '/admin/people/applications', ['the booster applications', 'the advertiser applications'],
    ['No booster applications', 'No advertiser applications']],
  ['the reviews', '/admin/people/reviews', ['the reviews'], ['No reviews yet']],
  ['the services', '/admin/catalog/services', ['the services', 'the bundles', 'the flash sales'],
    ['No services created yet', 'No bundles created yet', 'No flash sales created yet']],
  ['the games', '/admin/catalog/games', ['the games'], ['No games yet. Add your first game to start organizing services.']],
  ['the webhooks', '/admin/system/webhooks', ['the webhooks'], ['No webhooks configured. Create one to receive real-time events.']],
  ['the partners', '/admin/system/partners', ['the API partners'], ['No API partners']],
  ['the operations', '/admin/analytics/operations', ['the SLA figures', 'the SLA rules', 'the SLA breaches', 'the disputes', 'the booster shifts'],
    ['No SLA rules configured. Add one to start monitoring.', 'No SLA breaches', 'No disputes found', 'No shifts scheduled']],
  ['the pays of the advertisers', '/admin/payments/advertiser', ['the advertiser earnings', 'the advertiser payments'],
    ['No unpaid advertisers in the queue', 'No advertiser earnings yet', 'No advertiser payments yet', '0g']],
  ['the analytics', '/admin/analytics/revenue', ['the order volume', 'the revenue', 'the services by revenue', 'the peak hours',
    'the customer retention', 'the customer lifetime value', 'the advertiser analytics', 'the booster performance'], ['No boosters found']],
] as const) {
  test(`${name}: a failed load says so, and can be tried again`, async ({ page }) => {
    const state = await open(page, path);

    for (const what of whats) await expect(failed(page, what).first()).toBeVisible({ timeout: 15_000 });
    const main = page.locator('main');
    for (const lie of lies) await expect(main.getByText(lie, { exact: true })).toHaveCount(0);

    state.fails = 200;
    await failed(page, whats[0]).first().getByRole('button', { name: 'Try again' }).click();
    await expect(failed(page, whats[0])).toHaveCount(0);
  });
}

test('the first page of the panel does not say that all is clear when it cannot know it', async ({ page }) => {
  const state = await open(page, '/admin');
  const cards = page.locator('[data-walkthrough="command-center"]');

  await expect(cards.getByText('Could not be loaded')).toHaveCount(6, { timeout: 15_000 });
  await expect(cards.getByText('—', { exact: true })).toHaveCount(6);
  await expect(cards.getByText(/All clear|No new payouts/)).toHaveCount(0);

  state.fails = 200;
  await page.reload();
  await expect(cards.getByText('All clear')).toHaveCount(5);
  await expect(cards.getByText('0', { exact: true })).toHaveCount(6);
  await expect(cards.getByText('Could not be loaded')).toHaveCount(0);
});

for (const [name, path, asked, answer, shown, message] of [
  ['the orders', '/admin/orders', '/orders/', { orders: [ORDER], total: 1, page: 1, page_size: 100 }, 'WOW-7',
    { type: 'new_order', data: { order_number: 'WOW-8' } }],
  ['the first page', '/admin', '/booster-payments/queue',
    { queue: [{ booster_id: 'booster-1', booster_name: 'Ana', total_unpaid_gold: 13000 }], active_payments: [] }, 'Ana',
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

test('an order that could not be read is not one that does not exist', async ({ page }) => {
  await open(page, `/admin/orders/${ORDER.id}`);

  await expect(failed(page, 'this order')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('Order not found')).toHaveCount(0);
});

for (const status of [404, 422]) {
  test(`an order that does not exist says so: ${status}`, async ({ page }) => {
    await open(page, `/admin/orders/${ORDER.id}`, status);

    await expect(page.getByText('Order not found')).toBeVisible();
    await expect(failed(page, 'this order')).toHaveCount(0);
  });
}
