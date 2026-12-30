import { expect, test, type Locator, type Page } from '@playwright/test';
import { ORDER, open } from './team-page';

/** The number of an order opens it, in every list that names it: for the admins its page of the panel, and for whoever is in it the one of
 *  the customer. An admin who cannot open it reads the number, and a raid run opens its own page. The API is mocked. */

const ID = ORDER.id, NUMBER = 'WOW-0023', AT = ORDER.created_at;
const RUN = 'RUN-12 (8 seats)';
const paid = { orders: [{ order_number: NUMBER, order_id: ID, run_number: null }, { order_number: RUN, order_id: null, run_number: 12 }] };
const payout = {
  id: 'p-1', booster_id: 'b-1', booster_name: 'Áña', admin_id: 'admin-9', admin_name: 'Boss', amount: 5000, status: 'awaiting_confirmation', created_at: AT, sent_at: AT,
  confirmed_at: null, expires_at: '2126-12-27T18:30:00', order_numbers: [NUMBER, RUN], ...paid, wrong_amount: null,
};
const earning = {
  order_id: ID, order_booster_id: 'e-1', order_number: NUMBER, run_number: null, status: 'completed', service_name: 'Heroic Raid', booster_id: 'b-1', booster_name: 'Áña',
  booster_avatar: null, gold_paid: 8000, booster_earnings: 5000, paid_out: 0, unpaid: 5000, payment_status: 'unpaid', payout_status: null, required_boosters: 1, created_at: AT,
  completed_at: AT,
};
const dispute = {
  id: 'd-1', order_id: ID, order_number: NUMBER, customer_id: 'user-1', customer_name: 'Eva', booster_id: null, booster_name: null, category: 'behavior', subject: 'About it',
  description: 'It was late', status: 'open', priority: 1, assigned_to: null, assigned_name: null, resolution_type: null, created_at: AT, updated_at: AT, resolved_at: null,
  evidence_count: 0, message_count: 0, team: null, can_open: true,
};
const answers = {
  '/transactions': { transactions: [{
    id: 't-1', order_id: ID, order_number: NUMBER, type: 'payment', gold_amount: 5000, character_received: 'Bank', realm_received: 'Draenor', created_at: AT, confirmed_at: AT,
  }], total: 1 },
  '/booster-payments/queue': {
    queue: [{ booster_id: 'b-1', booster_name: 'Áña', booster_discord_id: '1', total_unpaid_gold: 5000, order_count: 2, problem: null, unpaid_orders: [
      { order_ids: [ID], order_number: NUMBER, run_number: null, payout_amount: 2000, completed_at: AT },
      { order_ids: ['s-1', 's-2'], order_number: RUN, run_number: 12, payout_amount: 3000, completed_at: AT },
    ] }],
    active_payments: [payout],
  },
  '/booster-payments': { payments: [payout], total: 1 },
  '/admin/booster-earnings': { orders: [earning, { ...earning, order_booster_id: 'e-2', order_number: RUN, run_number: 12 }], booster_totals: [] },
  '/admin/advertiser-earnings': { advertisers: [] },
  '/advertiser-payments': { payments: [{ ...payout, advertiser_id: 'a-1', advertiser_name: 'Dario', status: 'confirmed', kind: 'kept', kept_order_number: NUMBER, kept_order_id: ID }], total: 1 },
  '/admin/reviews': { stats: null, reviews: [{
    id: 'r-1', order_id: ID, order_number: NUMBER, customer_id: 'c-1', customer_name: 'Eva', booster_id: 'b-1', booster_name: 'Áña', team_size: 1, service_name: 'Heroic Raid', rating: 5,
    comment: 'Good', is_public: true, created_at: AT, updated_at: null, would_recommend: true,
  }] },
  '/operations/disputes': { disputes: [dispute] },
  '/operations/disputes/stats': { total: 1, open: 1, resolved: 0, resolution_rate: 0, by_category: {} },
  '/operations/disputes/d-1': { ...dispute, customer: { id: 'user-1', name: 'Eva', avatar: null }, booster: null, resolution: null, evidence: [], messages: [] },
  '/operations/sla/breaches': { breaches: [{ id: 'b-1', order_id: ID, order_number: NUMBER, breach_type: 'start', expected_by: AT, status: 'breached', time_over_minutes: 125, created_at: AT }] },
  '/operations/shifts': { shifts: [] },
  '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
};
const link = (where: Page | Locator, name = NUMBER) => where.getByRole('link', { name, exact: true });

for (const [name, path, places, runs] of [
  ['Transactions', '/admin/payments/transactions', 1, 0], ['Booster Payouts', '/admin/payments/booster', 4, 4], ['Advertiser Payouts', '/admin/payments/advertiser', 1, 0],
  ['Reviews', '/admin/people/reviews', 1, 0], ['Disputes', '/admin/orders/disputes', 1, 0], ['Operations & SLA', '/admin/analytics/operations', 1, 0],
] as const) {
  test(`the number of an order opens it in ${name}`, async ({ page }) => {
    await open(page, 'admin', path, { answers });
    const main = page.locator('main');

    await expect(link(main)).toHaveCount(places);
    for (const one of await link(main).all()) await expect(one).toHaveAttribute('href', `/admin/orders/${ID}`);
    await expect(link(main, RUN)).toHaveCount(runs);
    for (const one of await link(main, RUN).all()) await expect(one).toHaveAttribute('href', '/admin/raids/12');

    // The row opens a panel, and its number the order: with the keyboard too
    await link(main).last().focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(`/admin/orders/${ID}`);
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

  if (name !== 'Operations & SLA') test(`the panel of a row of ${name} opens the order too`, async ({ page }) => {  // the rows of that one open nothing
    await open(page, 'admin', path, { answers });
    await expect(link(page.locator('main'))).toHaveCount(places);  // all of its lists are here: the last row is the one that is pressed
    await page.locator('main').getByText(name === 'Disputes' ? 'About it' : name === 'Reviews' ? 'Good' : /^5,000g$/).last().click();

    await link(page.getByRole('dialog')).click();

    await expect(page).toHaveURL(`/admin/orders/${ID}`);
  });
}

test('an admin who cannot open the orders reads their numbers', async ({ page }) => {
  await open(page, 'admin', '/admin/payments/transactions', { answers: {
    ...answers, '/auth/me': {
      id: 'admin-1', discord_id: '1', discord_username: 'Cash', discord_avatar: null, role: 'admin', roles: ['customer', 'admin'], is_owner: false, is_guild_member: true,
      is_banned: false, has_seen_walkthrough: true, admin_permissions: ['MANAGE_PAYMENTS'],
    },
  } });
  await expect(page.getByRole('row').filter({ hasText: NUMBER })).toBeVisible();
  await expect(link(page)).toHaveCount(0);

  await page.locator('aside').getByRole('link', { name: 'Booster Payouts' }).filter({ visible: true }).click();
  await expect(page.getByRole('region', { name: 'Active Payouts' })).toContainText(`${NUMBER}, ${RUN}`);
  await expect(link(page)).toHaveCount(0);
  await expect(link(page, RUN)).toHaveCount(0);
});

test('a booster who cannot open the order of a dispute reads its number', async ({ page }) => {
  // It is about a seat of a raid run where they boosted: its page says what the customer paid
  const theirs = { ...dispute, can_open: false };
  await open(page, 'booster', '/disputes', { answers: {
    '/operations/disputes/my': { disputes: [theirs] }, '/operations/disputes/d-1': { ...theirs, resolution: null, evidence: [], messages: [] },
  } });
  await expect(page.locator('main').getByText(NUMBER, { exact: true })).toBeVisible();
  await page.getByText('About it').click();
  await expect(page.getByRole('heading', { name: 'About it', level: 2 })).toBeVisible();

  await expect(page.getByText(NUMBER, { exact: true })).toHaveCount(2);
  await expect(link(page)).toHaveCount(0);
});

const booked = {
  id: ID, order_number: NUMBER, service_name: 'Heroic Raid', customer_name: 'Eva', status: 'completed', total_gold: 5000, advertiser_cut: 1000, commission_rate_display: '20%',
  character_name: 'Thrall', character_realm: 'Illidan', created_at: AT, hand_over: null,
};
const commissions = { count: 1, total_commission_gold: 1000, entries: [{
  order_id: ID, order_number: NUMBER, service_name: 'Heroic Raid', order_gold: 5000, commission_rate_display: '20%', commission_gold: 1000, status: 'completed',
}] };
for (const { name, role, path, before } of [
  { name: 'My Orders of an advertiser', role: 'advertiser', path: '/advertiser/orders' },
  { name: 'their Commissions', role: 'advertiser', path: '/advertiser/commissions', before: 'Paid Commissions' },
  { name: 'their Payouts', role: 'advertiser', path: '/advertiser/earnings' },
  { name: 'My Orders of a customer', role: 'customer', path: '/dashboard' },
  { name: 'the disputes of a customer', role: 'customer', path: '/disputes' },
]) {
  test(`the number of an order opens its page in ${name}`, async ({ page }) => {
    await open(page, role, path, { answers: {
      '/advertiser/orders': { orders: [booked], total: 1 }, '/advertiser/earnings': { owes: 0, unpaid: 0, to_hand_over: { gold: 0, orders: 0 } },
      '/advertiser/commission-pipeline': {
        current_tier: 'Silver', current_rate_display: '20%', paid: commissions, pending: { ...commissions, count: 0, entries: [] }, confirmed: { ...commissions, count: 0, entries: [] },
      },
      '/advertiser-payments/my-payments': { total_earned: 0, pending: [], confirmed: [{ ...payout, status: 'confirmed', kind: 'kept', kept_order_number: NUMBER, kept_order_cancelled: true }] },
      '/orders/': { orders: [{ ...ORDER, order_number: NUMBER }], total: 1, page: 1, page_size: 25 },
      '/operations/disputes/my': { disputes: [dispute] },
      [`/orders/lookup/${NUMBER}`]: { ...ORDER, order_number: NUMBER },
    }, before: async () => { await page.route(/:8000\/customer\//, (route) => route.fulfill({ status: 404, json: {} })); } });  // the cards of a customer hide
    if (before) await page.getByRole('button', { name: before }).click();

    await link(page.locator('main')).click();

    await expect(page).toHaveURL(`/lookup?order=${NUMBER}`);
  });
}
