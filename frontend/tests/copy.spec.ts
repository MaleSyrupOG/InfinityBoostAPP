import { test, expect, type Route } from '@playwright/test';
import { BOOST_STEPS } from '../src/utils/boostSteps';

const MOCK_ADMIN = {
  id: 'admin-001',
  discord_id: '100003',
  discord_username: 'TestAdmin',
  discord_avatar: null,
  role: 'admin',
  roles: ['customer', 'admin'],
  is_owner: true,
  has_seen_walkthrough: true,
  is_guild_member: true,
};

const MOCK_ADVERTISER = {
  id: 'adv-001',
  discord_username: 'TestAdvertiser',
  completed_orders: 2,
  total_earnings: 8000,
  total_paid: 0,
  unpaid: 8000,
  unpaid_order_ids: [],
  waiting: 8000,
  waiting_order_ids: [],
};

function isApiRequest(route: Route): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

function json(route: Route, body: unknown) {
  return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
}

test('the last booster step does not say only an admin can finish it', () => {
  // Boosters mark their own orders complete from this step.
  const step = BOOST_STEPS.find((candidate) => candidate.value === 'waiting_completion');
  expect(step?.description).toBe('Ready to be marked complete');
});

test('payout instructions point the advertiser to where they can confirm', async ({ page }) => {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-admin-token');
  });
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await json(route, MOCK_ADMIN);
  });
  await page.route('**/admin/advertiser-earnings', (route) => json(route, { advertisers: [MOCK_ADVERTISER] }));
  await page.route(/\/advertiser-payments(\?.*)?$/, (route) => json(route, { payments: [] }));
  await page.route('**/advertiser-payments/open', (route) => json(route, { total: 1, payments: [{
    id: 'pay-1', advertiser_id: MOCK_ADVERTISER.id, advertiser_name: 'Seller', admin_id: 'admin-1', admin_name: 'Boss', amount: 5000, status: 'pending', created_at: '2026-12-26T10:00:00', sent_at: null, confirmed_at: null,
  }] }));
  await page.route('**/advertiser-payments/initiate', (route) => json(route, { id: 'pay-1', payment_code: 'ADV-TEST42' }));

  await page.goto('/admin/payments/advertiser');
  await page.getByRole('button', { name: 'Start Payout' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Start Payout' }).click();

  const next = page.getByRole('dialog', { name: 'Payout Detail' });
  await expect(next).toContainText('ADV-TEST42');
  await expect(next).toContainText('Give the gold in the game once, and then mark it as sent. Give them the code: they confirm it in Payouts, in their Advertiser Dashboard.');
  // The bot has no such command; the only way to confirm is the dashboard.
  await expect(next).not.toContainText('/confirm-payment');
});
