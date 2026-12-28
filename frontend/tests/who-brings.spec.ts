import { expect, test, type Page } from '@playwright/test';

/** Who is paid for bringing a customer: an affiliate for the orders that the customer makes, and only the advertiser for the ones
 *  that an advertiser books. The page of the affiliates says it in its three forms, and the terms too. The API is mocked. */

const RULE = 'An order that an advertiser books for them pays the advertiser for the customer, and gives you no commission.';
const TIER = { name: 'Bronze', min_referrals: 0, min_total_gold: 0, commission_rate: 5, color: '#CD7F32', perks: [] };
const ENROLLED = {
  enrolled: true, conversion_rate: 50, pending_earnings: 2500, confirmed_earnings: 0, recent_earnings: [],
  affiliate: {
    id: 'a1', referral_code: 'PARTNER', custom_code: null, active_code: 'PARTNER', tier: 'bronze', tier_info: TIER, next_tier: null,
    total_referrals: 2, successful_referrals: 1, total_gold_generated: 50000, total_earnings: 2500, available_balance: 2500,
    lifetime_payouts: 0, is_active: true, is_verified: false, referral_link: '?ref=PARTNER',
  },
  referrals: [
    { id: 'r1', customer_name: 'Leo***', created_at: '2026-12-20T10:00:00', has_purchased: true, total_purchases: 1, total_gold_spent: 50000 },
    { id: 'r2', customer_name: 'Ana***', created_at: '2026-12-21T10:00:00', has_purchased: false, total_purchases: 0, total_gold_spent: 0 },
  ],
};

async function open(page: Page, path: string, mine?: object) {
  if (mine) await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.route((url) => url.origin === 'http://localhost:8000', (route) => {
    const { pathname } = new URL(route.request().url());
    const answers: Record<string, unknown> = {
      '/auth/me': {
        id: 'u1', discord_id: '1', discord_username: 'Partner', discord_avatar: null, role: 'customer', roles: ['customer'],
        is_guild_member: true, has_seen_walkthrough: true,
      },
      '/marketing/affiliate/me': mine, '/config': { booster_earnings_rate: 0.65 },
    };
    return route.fulfill(answers[pathname] ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
}

for (const width of [390, 1440]) {
  for (const [who, mine] of [
    ['a visitor', undefined], ['a customer who can join', { enrolled: false }], ['an affiliate', ENROLLED],
  ] as const) {
    test(`${who} reads which orders give a commission, at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await open(page, '/affiliate', mine);

      const main = page.getByRole('main');
      await expect(main).toContainText(RULE);
      await expect(main).toContainText(/orders? that (your friends|your customers|they) make themselves/);
      await expect(main).not.toContainText(/every (order your friends place|referral order|purchase)/i);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    });
  }
}

test('the history of an affiliate says which orders it counts', async ({ page }) => {
  await open(page, '/affiliate', ENROLLED);

  await expect(page.getByText('It counts the orders that gave you a commission.')).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'Leo***' })).toContainText('50,000g');
});

test('the terms say who is paid for bringing a customer', async ({ page }) => {
  await open(page, '/terms');

  const main = page.getByRole('main');
  await expect(main).toContainText('The reward for bringing a friend is for the first completed order that the friend makes themselves');
  await expect(main).toContainText('an affiliate earns a commission on the orders that their customers make themselves');
  await expect(main).toContainText('An order that an advertiser books pays only the advertiser for bringing the customer.');
});
