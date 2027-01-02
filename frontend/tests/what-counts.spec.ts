import { expect, test, type Page } from '@playwright/test';
import { ADMIN, nothingYet } from './panel-lists-data';
import { BUYER, SCREENS, fitsTheScreen, open } from './shop';

/** Which orders count for a tier and for a milestone is said wherever somebody reads how many are left, in the words of the API: it is one
 *  number, in one place (backend/tests/test_what_counts.py). The API is mocked, with another number, so nothing here can be written by hand. */

const SAYS = 'Orders of 12,500g or more count';
const CONFIG = { booster_earnings_rate: 0.65, schedule_max_days: 60, friend_reward: null, what_counts: SAYS, advertiser_rates: [
  { tier: 'bronze', name: 'Bronze', rate_display: '15%', how_to_reach: 'From the start' }, { tier: 'silver', name: 'Silver', rate_display: '20%', how_to_reach: '10 completed orders in 30 days' },
] };
const AT = '2026-12-26T10:00:00';
const benefits = (more: object) => ['Bronze', 'Silver'].map((display_name, n) => ({ tier: display_name.toLowerCase(), display_name, color: '#CD7F32', is_current: !n, is_next: !!n, ...more }));
const CUSTOMER = {
  '/customer/tier': {
    current_tier: 'bronze', current_tier_display: 'Bronze', current_color: '#CD7F32', current_discount: 0, total_orders: 9, completed_orders: 9, orders_that_count: 2, total_gold_spent: 90_000, next_tier: 'silver',
    next_tier_display: 'Silver', next_tier_orders_required: 5, orders_left: 3, orders_progress_pct: 40, tier_benefits: benefits({ min_completed_orders: 5, discount_percentage: 3 }),
  },
  '/customer/milestones': { achievements: [], orders_that_count: 2, available_milestones: [{
    milestone: 'fifth_order', label: 'Regular!', icon: '🏅', order_threshold: 5, reward_type: 'bonus_gold', reward_value: 500, description: null, is_achieved: false, achieved_at: null, orders_remaining: 3,
  }] },
  '/customer/loyalty-balance': { balance: 0, has_balance: false }, '/customer/favorites': [],
};
const SELLER = {
  '/advertiser/tier/history': { items: [], total_count: 0, page: 1, page_size: 20 },
  '/advertiser/tier': {
    current_tier: 'bronze', current_tier_display: 'Bronze', current_rate_bp: 1500, current_rate_display: '15%', current_color: '#CD7F32', orders_30d: 4, completion_rate: 1, completion_rate_display: '100%',
    next_tier: 'silver', next_tier_display: 'Silver', next_tier_orders_required: 10, next_tier_completion_required: 0, orders_progress_pct: 40, completion_progress_pct: 100,
    tier_benefits: benefits({ commission_rate_display: '15%', how_to_reach: '10 completed orders in 30 days' }),
  },
};
const RATES = {
  '/admin/tiers': [{ id: 't', tier_level: 'bronze', display_name: 'Bronze', min_orders_30d: 0, min_completion_rate: 0, how_to_reach: 'From the start', commission_rate_bp: 1500, commission_rate_display: '15%', booster_rate_bp: 6500, platform_rate_bp: 2000, color: '#CD7F32', sort_order: 1, is_active: true, updated_at: AT }],
  '/admin/loyalty-tiers': [{ id: 'l', tier_level: 'bronze', display_name: 'Bronze', min_completed_orders: 0, discount_percentage: 0, color: '#CD7F32', sort_order: 1, is_active: true, updated_at: AT }],
  '/admin/milestone-configs': [{ id: 'm', milestone: 'first_order', label: 'First!', order_threshold: 1, reward_type: 'recognition', reward_value: 0, description: 'Hello', icon: null, is_active: true, retroactive: false, created_at: AT, updated_at: AT }],
};
const said = (page: Page, more = '') => page.getByRole('main').getByText(new RegExp(`${SAYS}${more}\\.`));

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const [who, path, user, answers, times, more] of [
    ['a customer, with their rewards', '/dashboard', BUYER, CUSTOMER, 1],
    ['an advertiser, with their next tier', '/advertiser/tier/history', { ...BUYER, role: 'advertiser', roles: ['customer', 'advertiser'] }, SELLER, 1],
    ['somebody who thinks about being one', '/join-team?as=advertiser', null, {}, 1, ' for your tier, and a smaller one pays you the same rate'],
    ['an admin, over each table that asks for orders', '/admin/payments/rates', ADMIN, { ...nothingYet(), ...RATES }, 3],
  ] as const) {
    test(`${who}, reads which orders count, on ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await open(page, path, { user, answers: { '/config': CONFIG, ...answers } });

      await expect(said(page, more)).toHaveCount(times);
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }
}

test('the figure of a customer has all of their orders, a milestone only the ones that count, and how many those are is said', async ({ page }) => {
  await open(page, '/dashboard', { answers: { '/config': CONFIG, ...CUSTOMER } });
  const rewards = page.getByRole('region', { name: 'Rewards' });

  await expect(rewards).toContainText('9 completed orders, worth 90,000g');
  await expect(rewards).toContainText(`${SAYS}. You have 2 of them.`);
  await expect(rewards).toContainText('3 more completed orders to the Silver tier');
  await expect(rewards.getByRole('meter', { name: 'Progress to Regular!' })).toHaveAttribute('aria-valuenow', '40');
});

for (const [what, count, says] of [['none of them counts', 0, `${SAYS}. You have none of them.`], ['all of them count', 9, `${SAYS}.`]] as const) {
  test(`when ${what}`, async ({ page }) => {
    await open(page, '/dashboard', { answers: { '/config': CONFIG, ...CUSTOMER, '/customer/tier': { ...CUSTOMER['/customer/tier'], orders_that_count: count } } });

    await expect(said(page)).toHaveText(says);
  });
}

test('until the API says it nothing is said', async ({ page }) => {
  await open(page, '/dashboard', { answers: CUSTOMER });

  await expect(page.getByRole('region', { name: 'Rewards' })).toContainText('3 more completed orders to the Silver tier');
  await expect(page.getByText(/or more count/)).toHaveCount(0);
});
