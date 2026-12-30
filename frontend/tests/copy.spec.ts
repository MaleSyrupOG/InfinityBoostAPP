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
  await page.route('**/advertiser-payments/initiate', (route) => json(route, { payment_code: 'ADV-TEST42' }));

  await page.goto('/admin/payments/advertiser');
  await page.getByRole('button', { name: 'Pay Now' }).click();
  await page.getByRole('button', { name: 'Generate Code' }).click();

  const instructions = page.getByRole('list').filter({ hasText: 'Trade the gold to the advertiser in-game' });
  await expect(instructions).toContainText(
    'Ask them to confirm it in their Advertiser Dashboard, under Payouts, with code ADV-TEST42',
  );
  // The bot has no such command; the only way to confirm is the dashboard.
  await expect(instructions).not.toContainText('/confirm-payment');
  await expect(instructions.getByRole('listitem')).toHaveCount(2);
});
