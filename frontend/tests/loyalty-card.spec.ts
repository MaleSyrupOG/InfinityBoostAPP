import { expect, test, type Page } from '@playwright/test';

/** What a customer reads about their loyalty tier in the dashboard. */

const CUSTOMER = {
  id: 'c-1', discord_id: '100001', discord_username: 'Buyer', role: 'customer', roles: ['customer'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const GOLD = {
  current_tier: 'gold', current_tier_display: 'Gold', current_discount: 5, current_color: '#FFD700', completed_orders: 20,
  next_tier: 'platinum', next_tier_display: 'Platinum', next_tier_orders_required: 30, orders_progress_pct: 33.3, tier_benefits: [],
};
const DIAMOND = {
  ...GOLD, current_tier: 'diamond', current_tier_display: 'Diamond', current_discount: 12, completed_orders: 60,
  next_tier: null, next_tier_display: null, next_tier_orders_required: null, orders_progress_pct: 100,
};

async function open(page: Page, tier: object) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const answers: Record<string, unknown> = {
      '/auth/me': CUSTOMER, '/customer/tier': tier, '/orders/': { orders: [], total: 0, page: 1, page_size: 25 },
    };
    const { pathname } = new URL(route.request().url());
    await route.fulfill(answers[pathname] ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not here' } });
  });
  await page.goto('/dashboard');
  return page.getByRole('region', { name: 'Your loyalty tier status' });
}

test('a customer reads how many orders are left for the next tier', async ({ page }) => {
  const card = await open(page, GOLD);

  await expect(card).toContainText('20 of 30 orders');
  await expect(card.getByRole('meter')).toHaveCount(1);
  await expect(card).toContainText('Next tier: Platinum');
});

test('in the highest tier there is nothing left to count', async ({ page }) => {
  const card = await open(page, DIAMOND);

  await expect(card).toContainText('You have reached the highest loyalty tier.');
  await expect(card.getByRole('meter')).toHaveCount(0);
  await expect(card).not.toContainText('of 0 orders');
});
