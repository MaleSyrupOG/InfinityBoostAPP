/// <reference path="./node.d.ts" />
import { readFileSync } from 'node:fs';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, isOnTheScreen, open } from './shop';

/** On a phone, a list of orders is one card for each order, with all of it on the screen: All Orders, the orders of a customer and of an
 *  advertiser, and the commissions. From a tablet on it is the table. The other tables of the admins are cards too. The API is mocked. */

const LONG = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý', SERVICE = 'Mythic+ Keystone Dungeon With Every Bonus Loot Option And A Very Long Name';
const BOSS = { ...BUYER, id: 'admin-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const SELLER = { ...BUYER, id: 'seller-1', discord_username: 'Bruno', role: 'advertiser', roles: ['customer', 'advertiser'] };
const PHONE = { width: 390, height: 844 }, TABLET = { width: 768, height: 1024 };
const order = (n: number, more: object = {}) => ({
  id: `order-${n}`, order_number: `WOW-000${n}`, status: 'pending', service_name: SERVICE, service_id: 's-1', total_gold: 125_000_000 + n, gold_paid: 0, needs_price: false, paid_with_balance: false,
  customer_discord_username: LONG, customer_discord_avatar: null, booster_id: null, order_boosters: [], required_boosters: 1, character_name: 'Áççentüatêdn', character_realm: 'Argent Dawn',
  region: 'eu', faction: 'horde', created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', ...more,
});
const listOf = (orders: object[]) => ({ orders, total: orders.length, page: 1, page_size: 25 });
const card = (page: Page, number: string) => page.getByRole('main').getByRole('listitem').filter({ hasText: number });

/** Nothing of it goes over the edge of the screen, nor of its own box. */
async function isWhole(what: Locator) {
  await what.scrollIntoViewIfNeeded();
  expect(await what.evaluate((element) => {
    const edge = element.getBoundingClientRect();
    return [element, ...element.querySelectorAll('*')].filter((part) => {
      const { left, right, width } = part.getBoundingClientRect();
      return width > 0 && (left < Math.max(0, edge.left) - 1 || right > Math.min(innerWidth, edge.right) + 1);
    }).map((part) => `${part.tagName} ${part.textContent}`);
  })).toEqual([]);
}

// --------------------------------------------------------------------------------------------------- All Orders

const ofAdmins = (orders: object[], more: object = {}) => ({ user: BOSS, answers: {
  'GET /orders/': listOf(orders), '/admin/boosters': [{ id: 'booster-1', discord_username: 'Ana', discord_avatar: null }],
  '/operations/sla/active': { total: 1, orders: [{ order_id: 'order-1', order_number: 'WOW-0001', sla_status: 'warning', breaches: [{ type: 'start', status: 'warning', percentage: 82 }] }] }, ...more,
} });

test('All Orders is a card for each order on a phone, and pressing one opens it', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/admin/orders', ofAdmins([order(1, { payment_submitted_at: '2026-12-27T18:30:00' }), order(2, { status: 'in_progress', booster_id: 'booster-1', needs_price: true })]));
  const one = card(page, 'WOW-0001'), two = card(page, 'WOW-0002');

  await expect(page.getByRole('main').getByRole('table')).toHaveCount(0);
  for (const says of [SERVICE, LONG, '125,000,001g', 'Pending', 'Payment to check', 'Unassigned', 'Dec 26']) await expect(one).toContainText(says);
  await expect(one).toContainText(/82%/);
  for (const says of ['Price TBD', 'In Progress', 'Ana']) await expect(two).toContainText(says);
  await expect(two.getByText('SLA', { exact: true })).toHaveCount(0);  // nothing to say of it
  for (const what of [one, two]) await isWhole(what);
  expect(await fitsTheScreen(page)).toBe(true);

  await two.getByText('Service', { exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Order WOW-0002' })).toBeVisible();
  await page.getByRole('button', { name: 'Close panel' }).click();
  await one.getByRole('button', { name: 'Details' }).focus();  // and with the keyboard
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog', { name: 'Order WOW-0001' })).toBeVisible();
});

test('from a tablet on All Orders is the table of always', async ({ page }) => {
  await page.setViewportSize(TABLET);
  await open(page, '/admin/orders', ofAdmins([order(1)]));

  await expect(page.getByRole('columnheader')).toHaveText(['ID', 'Service', 'Customer', 'Status', 'SLA', 'Booster', 'Date']);
  await expect(card(page, 'WOW-0001')).toHaveCount(0);
  await expect(page.getByRole('combobox', { name: 'Sort by' })).toHaveCount(0);  // its columns do it
  await page.setViewportSize(PHONE);  // somebody turns their tablet
  await expect(card(page, 'WOW-0001')).toHaveCount(1);
});

test('the cards are ordered as the table is with its columns, and the file is the same', async ({ page }) => {
  await page.setViewportSize(PHONE);
  const three = [order(1, { service_name: 'Bravo' }), order(2, { service_name: 'Charlie' }), order(3, { service_name: 'Alpha' })];
  await open(page, '/admin/orders', ofAdmins([], { 'GET /orders/': (_: unknown, query: URLSearchParams) => {  // the API puts them in order
    const by = query.get('sort') as 'service_name' | null, way = query.get('direction') === 'desc' ? -1 : 1;
    return { json: listOf(by ? [...three].sort((a, b) => way * a[by].localeCompare(b[by])) : three) };
  } }));
  const numbers = () => page.getByRole('main').getByRole('listitem').evaluateAll((all) => all.map((one) => /WOW-\d+/.exec(one.textContent!)![0]));
  const by = page.getByRole('combobox', { name: 'Sort by' });
  await expect.poll(numbers).toEqual(['WOW-0001', 'WOW-0002', 'WOW-0003']);

  await by.selectOption({ label: 'Service ↑' });
  await expect.poll(numbers).toEqual(['WOW-0003', 'WOW-0001', 'WOW-0002']);
  await by.selectOption({ label: 'Service ↓' });
  await expect.poll(numbers).toEqual(['WOW-0002', 'WOW-0001', 'WOW-0003']);
  await by.selectOption({ index: 0 });
  await expect.poll(numbers).toEqual(['WOW-0001', 'WOW-0002', 'WOW-0003']);

  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export CSV' }).click()]);
  expect(readFileSync((await file.path())!, 'utf8').split('\r\n')[0]).toBe('ID,Service,Customer,Status,SLA,Booster,Date');
});

for (const [size, viewport] of Object.entries({ 'a phone': PHONE, 'a tablet': TABLET, 'a laptop': { width: 1366, height: 768 } })) {
  test(`what an empty table says is on the screen on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    for (const [path, says] of [['/admin/orders', 'No orders found'], ['/admin/people/users', 'No users found'], ['/admin/payments/transactions', 'No transactions recorded yet']]) {
      await open(page, path, ofAdmins([], { '/admin/users': [], '/transactions': { transactions: [], total: 0 } }));
      const message = page.getByText(says, { exact: true });
      await message.scrollIntoViewIfNeeded();
      await isOnTheScreen(message);
      const box = (await message.boundingBox())!, around = (await page.locator('.card').filter({ has: message }).boundingBox())!;
      expect(Math.abs(box.x + box.width / 2 - around.x - around.width / 2)).toBeLessThan(3);  // in the middle of what is seen, and not of the whole table
    }
  });
}

// ------------------------------------------------------------------------------------------ the orders of a customer

const SEAT = {
  seat: 'Loot seat', item: 'Any Plate Helmet', start_at: '2126-12-30T20:00:00', cancel_until: '2126-12-29T20:00:00', run_status: 'scheduled', run_number: 12, run_name: 'RUN-12',
  leader: 'Ana', is_absent: false, bosses_total: null, returned: 0, can_cancel: true, can_object: false, hold: false,
};
const PICTURE = { id: 'pic-1', order_id: 'order-2', uploaded_by_id: 'b', image_url: '/logo.webp', caption: 'First boss', created_at: '2026-12-26T18:30:00' };
const MINE = [
  order(1, { loyalty_discount_gold: 0 }), order(2, { status: 'completed', booster_discord_username: LONG, booster_id: 'b', screenshot_count: 1, loyalty_discount_gold: 5000, gold_paid: 125_000_002 }),
  order(3, { seat: SEAT, status: 'confirmed' }),
];

test('My Orders is a card for each order on a phone, with its buttons, and pressing one opens the order', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/dashboard', { answers: { 'GET /orders/': listOf(MINE), '/orders/order-2/screenshots': [PICTURE], '/customer/milestones': { achievements: [], available_milestones: [], completed_orders: 0 } } });
  const [bought, done, seat] = [1, 2, 3].map((n) => card(page, `WOW-000${n}`));

  await expect(page.getByRole('main').getByRole('table')).toHaveCount(0);
  for (const says of [SERVICE, '125,000,001g', 'Pending Payment', 'Not assigned yet', 'Dec 26']) await expect(bought).toContainText(says);
  await expect(bought.getByText('Total', { exact: true }).locator('xpath=following-sibling::*')).toHaveText('125,000,001gPaid: 0g');  // no discount, and no zero for it
  for (const says of ['Completed', LONG, '-5,000g loyalty']) await expect(done).toContainText(says);
  for (const says of ['Loot seat with Any Plate Helmet', 'Cancel for your gold', 'Ana']) await expect(seat).toContainText(says);
  for (const name of ['View', 'Report Issue']) await isOnTheScreen(await seen(done.getByRole('link', { name })));
  for (const name of ['Reorder', 'Screenshots (1)']) await isOnTheScreen(await seen(done.getByRole('button', { name })));
  await isOnTheScreen(await seen(seat.getByRole('link', { name: 'Cancel seat' })));
  for (const one of [bought, done, seat]) await isWhole(one);
  expect(await fitsTheScreen(page)).toBe(true);

  await done.getByRole('button', { name: 'Screenshots (1)' }).click();  // a button does what it says, and nothing else
  await done.getByText('Progress Screenshots (1)').click();
  await done.getByRole('button', { name: 'Open First boss' }).click();
  await page.mouse.click(5, 5);  // out of the picture, which covers the page
  await expect(page).toHaveURL('/dashboard');
  await bought.getByText('Service', { exact: true }).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0001');
});

const seen = async (what: Locator) => { await what.scrollIntoViewIfNeeded(); return what; };

test('a row of My Orders opens its order on a computer too, and its buttons do their own thing', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, '/dashboard', { answers: { 'GET /orders/': listOf(MINE), '/orders/order-2/screenshots': [PICTURE] } });
  const row = page.getByRole('row').filter({ hasText: 'WOW-0002' });

  await row.getByRole('button', { name: 'Screenshots (1)' }).click();
  await expect(page.getByText('Progress Screenshots (1)')).toBeVisible();
  await page.getByText('Progress Screenshots (1)').click();
  await expect(page).toHaveURL('/dashboard');
  await row.getByText('Dec 26').click();
  await expect(page).toHaveURL('/lookup?order=WOW-0002');
});

// ------------------------------------------------------------------------- the orders and the commissions of an advertiser

const sold = (n: number, more: object = {}) => ({
  id: `sold-${n}`, order_number: `WOW-000${n}`, service_name: SERVICE, customer_name: LONG, booster_name: null, status: 'pending', total_gold: 125_000_000, gold_paid: 0, advertiser_cut: 22_500_000,
  commission_rate: 0.18, commission_rate_display: '18%', character_name: 'Áççentüatêdn', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', created_at: '2026-12-26T18:30:00', completed_at: null, hand_over: null, ...more,
});
const entry = (n: number, status: string) => ({
  order_id: `sold-${n}`, order_number: `WOW-000${n}`, service_name: SERVICE, order_gold: 125_000_000, commission_rate_bp: 1800, commission_rate_display: '18%', commission_gold: 22_500_000, status,
  created_at: '2026-12-26T18:30:00', completed_at: null,
});
const section = (entries: object[]) => ({ count: entries.length, total_commission_gold: 22_500_000 * entries.length, entries });
const OF_SELLER = {
  '/advertiser/orders': listOf([sold(1, { hand_over: { state: 'to_hand_over', is_cancelled: false, kept: 22_500_000, left: 102_500_000 } }), sold(2, { status: 'in_progress' })]),
  '/advertiser/commission-pipeline': { pending: section([entry(1, 'pending')]), confirmed: section([entry(2, 'in_progress')]), paid: section([]), current_tier: 'Silver', current_rate_display: '18%' },
};

test('the orders of an advertiser are cards on a phone, with what is to hand over', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/advertiser/orders', { user: SELLER, answers: OF_SELLER });
  const one = card(page, 'WOW-0001'), two = card(page, 'WOW-0002');

  await expect(page.getByRole('main').getByRole('table')).toHaveCount(0);
  for (const says of [SERVICE, LONG, 'Áççentüatêdn - Argent Dawn', '125,000,000g', '22,500,000g', '18%', 'Pending']) await expect(one).toContainText(says);
  await isOnTheScreen(await seen(one.getByRole('link', { name: 'Hand over 102,500,000g' })));
  await expect(two).toContainText('In Progress');
  for (const what of [one, two]) await isWhole(what);
  await one.getByRole('link', { name: 'WOW-0001' }).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0001');

  await page.setViewportSize(TABLET);
  await page.goBack();
  await expect(page.getByRole('row').filter({ hasText: 'WOW-0001' })).toBeVisible();
});

test('the card of an order has a line under it only when there is something to say of its gold', async ({ page }) => {
  await page.setViewportSize(PHONE);
  const ended = (n: number, kept: number) => sold(n, { status: 'completed', hand_over: { state: 'arrived', is_cancelled: false, kept, left: 0 } });
  await open(page, '/advertiser/orders', { user: SELLER, answers: { ...OF_SELLER, '/advertiser/orders': listOf([ended(1, 0), ended(2, 22_500_000), sold(3)]) } });
  const under = (number: string) => card(page, number).locator('dl + div');  // what is after what the order says

  await expect(under('WOW-0002')).toHaveText('Kept 22,500,000g');
  for (const number of ['WOW-0001', 'WOW-0003']) await expect(under(number)).toHaveCount(0);
});

test('the commissions are cards on a phone, where no number is over another one', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/advertiser/commissions', { user: SELLER, answers: OF_SELLER });
  for (const name of [/^Pending Commissions/, /^Confirmed Commissions/]) await page.getByRole('main').getByRole('button', { name }).click();
  const one = card(page, 'WOW-0001'), two = card(page, 'WOW-0002');

  for (const says of [SERVICE, '125,000,000g', '18%', '22,500,000g', 'Pending']) await expect(one).toContainText(says);
  await expect(two).toContainText('In Progress');
  for (const what of [one, two]) await isWhole(what);
  expect(await fitsTheScreen(page)).toBe(true);

  await page.setViewportSize(TABLET);
  await expect(one).toHaveCount(0);
  await expect(page.getByText('22,500,000g', { exact: true })).not.toHaveCount(0);
});

// ------------------------------------------------------------------------------------- the other tables of the admins

const at = '2026-12-26T18:30:00';
const application = {
  id: 'app-1', discord_id: '900000000000000009', discord_username: LONG, created_at: at, updated_at: at, reviewed_at: null, reviewed_by: null, admin_notes: null, character_name: 'Áççentüatêdn', character_realm: 'Argent Dawn',
  region: 'eu', status: 'pending', specialties: ['raid', 'mythic_plus', 'pvp'], hours_per_week: 10, experience_level: 'some_experience', languages: ['English', 'Spanish', 'French'],
};
const payout = (kind: string) => ({
  id: 'p-1', amount: 125_000_000, status: 'awaiting_confirmation', admin_name: 'Boss', [`${kind}_id`]: 'x-1', [`${kind}_name`]: LONG, order_numbers: ['WOW-0001'], orders: [{ order_number: 'WOW-0001', order_id: 'order-1', run_number: null }],
  wrong_amount: null, created_at: at, sent_at: at, confirmed_at: null, expires_at: '2126-12-27T18:30:00', payment_code: null,
});
const TABLES: [string, object, string[]][] = [
  ['/admin/orders/disputes', { '/operations/disputes': { disputes: [{ id: 'd-1', order_id: 'order-1', order_number: 'WOW-0001', customer_name: LONG, category: 'quality', subject: `Half of ${SERVICE}`, status: 'open', priority: 3, created_at: at }] } }, ['WOW-0001', LONG, 'High', 'Open']],
  ['/admin/payments/booster', {
    '/admin/booster-earnings': { booster_totals: [], orders: [{ id: 'e-1', order_id: 'order-1', order_number: 'WOW-0001', run_number: null, required_boosters: 4, service_name: SERVICE, booster_id: 'b', booster_name: LONG, booster_avatar: null, status: 'completed', payment_status: 'unpaid', payout_status: null, gold_paid: 1, booster_earnings: 2, unpaid: 65_000_000 }] },
    '/booster-payments/queue': { queue: [], active_payments: [] }, '/booster-payments': { payments: [payout('booster')], total: 1 },
  }, ['WOW-0001', LONG, '65,000,000g', '125,000,000g', 'Awaiting Confirmation']],
  ['/admin/payments/advertiser', {
    '/admin/advertiser-earnings': { advertisers: [{ id: 's-1', discord_username: LONG, completed_orders: 3, total_earnings: 180_000_000, total_paid: 90_000_000, unpaid: 90_000_000, owes: 0, had: 0, unpaid_order_ids: [], waiting: 90_000_000, waiting_order_ids: [] }] },
    '/advertiser-payments': { payments: [payout('advertiser')], total: 1 },
  }, [LONG, '180,000,000g', '125,000,000g']],
  ['/admin/payments/transactions', { '/transactions': { total: 1, transactions: [{ id: 't-1', order_id: 'order-1', type: 'payment', gold_amount: 125_000_000, character_received: 'Áççentüatêdn', realm_received: 'Argent Dawn', payment_method: 'trade', confirmed_by_discord_username: LONG, created_at: at, order_number: 'WOW-0001' }] } },
    ['WOW-0001', LONG, '125,000,000g', 'Áççentüatêdn-Argent Dawn']],
  ['/admin/people/users', { '/admin/users': [{ ...BUYER, id: 'u-1', discord_id: '900000000000000009', discord_username: LONG, roles: ['customer', 'booster', 'advertiser'], is_banned: false, created_at: at }] }, [LONG, '900000000000000009', 'Advertiser', 'Active']],
  ['/admin/people/applications', { '/admin/booster-applications': [application] }, [LONG, 'Áççentüatêdn-Argent Dawn', 'Mythic+', 'Pending']],
  ['/admin/people/applications?tab=advertisers', { '/admin/advertiser-applications': [application] }, [LONG, 'Áççentüatêdn-Argent Dawn', 'Spanish', 'Pending']],
  ['/admin/analytics/revenue', {
    '/analytics/customers': { customers: 5, average_gold: 5, average_orders: 2, average_days_between: 5, tiers: [], months: [], top_customers: [{ id: 'c-1', name: LONG, tier: 'gold', tier_name: 'Gold', total_gold_spent: 125_000_000, order_count: 5, avg_order_value: 25_000_000, first_order: '2026-10-01', last_order: '2026-12-30' }] },
  }, [LONG, 'Gold', '125,000,000g', '2026-10-01']],
  ['/admin/analytics/operations', { '/operations/sla/breaches': { breaches: [{ id: 'x-1', order_id: 'order-1', order_number: 'WOW-0001', breach_type: 'completion', expected_by: at, status: 'breached', time_over_minutes: 95, created_at: at }] } }, ['WOW-0001', 'Breached', '~1h 35m']],
  ['/admin/system/partners', { '/admin/partners': [{ id: 'g-1', name: LONG, permissions: ['orders:read', 'orders:write', 'services:read', 'price:read'], rate_limit_per_minute: 60, max_unpaid_orders: 35, is_active: true, order_count: 42, unpaid_orders: 12, last_used_at: null, created_at: at }] }, [LONG, 'price:read', '12 / 35', 'Active', 'Revoke']],
  ['/admin/system/audit', { '/admin/audit-logs': { total: 1, logs: [{ id: 'l-1', user_id: 'a', user_name: LONG, user_role: 'admin', action: 'order_status_overridden', resource_type: 'order', resource_name: SERVICE, details: { from: 'pending', reason: 'It_was_paid_by_hand_in_the_game_yesterday' }, created_at: at }] } }, [LONG, 'order status overridden', SERVICE]],
];
for (const [path, answers, says] of TABLES) {
  test(`${path} has its rows whole on a phone`, async ({ page }) => {
    await page.setViewportSize(PHONE);
    await open(page, path, { user: BOSS, answers: answers as Record<string, object> });
    const cards = page.getByRole('main').getByRole('listitem').filter({ hasText: says[0] });
    await expect(cards.first()).toBeVisible();
    const said = (await cards.allInnerTexts()).join('\n');

    for (const what of says) expect(said).toContain(what);
    for (const one of await cards.all()) await isWhole(one);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}
