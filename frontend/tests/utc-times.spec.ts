/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test, expect, type Page } from '@playwright/test';
import { apiReason } from '../src/utils/apiError';
import { formatMoment } from '../src/utils/format';

// The API sends UTC times without a zone. In Spain the browser would read them one or two hours early.
test.use({ timezoneId: 'Europe/Madrid' });

const NOW = new Date('2026-12-27T10:00:00Z');
const at = (minutes: number) => new Date(NOW.getTime() + minutes * 60000).toISOString().slice(0, -1);
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};
const ORDER_ID = '00000000-0000-0000-0000-0000000000b1';
const ORDER = {
  id: ORDER_ID, order_number: 'WOW-0500', verification_code: 'PAY-AAAA1111', customer_id: 'c1', booster_id: 'b1', advertiser_id: null,
  service_id: 's1', service_name: 'Heroic Raid', status: 'confirmed', total_gold: 100000, gold_paid: 100000, selected_options: null,
  character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'horde', region: 'eu', notes: null,
  discord_channel_id: null, created_at: at(-5), updated_at: at(-5), completed_at: null, payment_submitted_at: null,
  payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, assembly_status: 'assembling', required_boosters: 3,
  role_template_override: null, current_step: null, version: 1, reorder_from_id: null, order_boosters: [],
  customer: { id: 'c1', discord_username: 'Buyer', email: null }, booster: null, service: null,
};
const TEAM = { leader: false, manager: true, admin: true, required: 3, status: 'assembling', free: null, candidates: [], members: [] };
const SALE = {
  id: 'sale-1', name: 'Last minutes', description: null, banner_image_url: null, discount_type: 'percentage', discount_value: 20,
  applies_to: 'all', category: null, service_ids: null, starts_at: at(-60), ends_at: at(30), is_active: true, max_uses: null,
  times_used: 0, show_on_homepage: true, homepage_priority: 0, time_remaining_seconds: 1800, is_available: true, created_at: at(-60),
};
const SERVICE = {
  id: 's1', name: 'Heroic Raid', category: 'RAID', description: 'A raid.', plain_description: null, price_eu: 1000, price_us: 1000,
  price_kr: 0, price_tw: 0, is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1, game_id: 'game-1',
  created_at: at(-9000), estimated_minutes: 60, options: [], game: { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null },
};
const paid = (id: string, minutes: number) => ({
  id, payment_id: id, created_at: at(minutes), status: 'confirmed', amount: 5000, booster_name: `Name ${id}`, advertiser_name: `Name ${id}`,
  order_numbers: ['WOW-0500'], orders: [{ order_number: 'WOW-0500', order_id: id, run_number: null }], admin_name: 'Admin', order_id: id, booster_id: id, order_number: `WOW-${id}`, service_name: 'Heroic Raid',
  payment_status: 'unpaid', sent_at: null, confirmed_at: null, gold_paid: 8000, booster_earnings: 5000,
  paid_out: 0, unpaid: 5000, required_boosters: 1, completed_at: null,
});

async function mockApi(page: Page, role: string, answers: Record<string, unknown>) {
  await page.clock.setFixedTime(NOW);
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  const all: Record<string, unknown> = {
    '/auth/me': {
      id: 'u1', discord_id: '1', discord_username: 'Someone', role, roles: ['customer', role], is_guild_member: true,
      is_owner: true, has_seen_walkthrough: true,
    },
    ...answers,
  };
  await page.route('http://localhost:8000/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const path = new URL(route.request().url()).pathname;
    // The cards of a customer that are not told here hide themselves: an empty list is not one of their answers
    const status = path.startsWith('/customer/') && !all[path] ? 404 : 200;
    await route.fulfill({ status, headers: cors, contentType: 'application/json', body: JSON.stringify(all[path] ?? []) });
  });
}

test('a team with time left says how much', async ({ page }) => {
  await mockApi(page, 'admin', { [`/orders/${ORDER_ID}`]: ORDER, [`/orders/${ORDER_ID}/team`]: { ...TEAM, deadline: at(30) } });
  await page.goto(`/admin/orders/${ORDER_ID}`);

  await expect(page.getByText('Time left to complete the team: 30:00')).toBeVisible();
  await expect(page.getByText('The time to complete the team ran out')).toHaveCount(0);
});

test('a team whose time is over says it', async ({ page }) => {
  await mockApi(page, 'admin', { [`/orders/${ORDER_ID}`]: ORDER, [`/orders/${ORDER_ID}/team`]: { ...TEAM, deadline: at(-1) } });
  await page.goto(`/admin/orders/${ORDER_ID}`);

  await expect(page.getByText('The time to complete the team ran out')).toBeVisible();
});

test('a sale keeps its price and its countdown until it ends', async ({ page }) => {
  await mockApi(page, 'customer', {
    '/services': [SERVICE], '/services/s1': SERVICE, '/games': [{ ...SERVICE.game, is_active: true, sort_order: 1, service_count: 1 }],
    '/marketing/flash-sales': { flash_sales: [SALE] }, '/marketing/flash-sales/for-service/s1': { has_sale: true, sale: SALE },
  });
  await page.goto('/services?game=game-1');
  await expect(page.getByText('800 gold')).toBeVisible();

  await page.goto('/service/s1');
  await expect(page.locator('.font-mono').filter({ hasText: '30' })).toHaveText(/00\s*:?\s*30\s*:?\s*00/);
});

test('a bundle says the day on which it ends in Spain', async ({ page }) => {
  await mockApi(page, 'customer', { '/marketing/bundles/bundle-1': {
    id: 'bundle-1', name: 'Weekly Pack', description: 'Two keys.', discount_type: 'flat', discount_value: 100, price: 1000, price_eu: 1000,
    price_us: 1000, price_kr: 0, price_tw: 0, image_url: null, is_active: true, starts_at: null, ends_at: '2027-03-28T22:30:00',
    max_purchases: null, times_purchased: 0, items: [], is_available: true, game_id: null,
  } });
  await page.goto('/bundle/bundle-1');

  await expect(page.getByText('Available until Mar 29, 2027')).toBeVisible();
});

test('a sale that is running is active in the admin catalog', async ({ page }) => {
  await mockApi(page, 'admin', { '/services': [SERVICE], '/marketing/flash-sales/all': { flash_sales: [SALE] }, '/marketing/bundles/all': { bundles: [] } });
  await page.goto('/admin/catalog/services');

  const card = page.locator('.bg-wow-accent').filter({ hasText: 'Last minutes' });
  await expect(card.getByText('Active', { exact: true })).toBeVisible();
});

test('a notification says how long ago it came', async ({ page }) => {
  await mockApi(page, 'booster', {
    '/notifications/unread-count': { unread_count: 1 },
    '/notifications': { notifications: [{ id: 'n1', title: 'Paid', message: 'Thanks', type: 'order_confirmed', is_read: false, created_at: at(-5) }] },
    '/notifications/': { notifications: [{ id: 'n1', title: 'Paid', message: 'Thanks', type: 'order_confirmed', is_read: false, created_at: at(-5) }] },
  });
  await page.goto('/booster/queue');
  await page.getByRole('button', { name: 'Notifications' }).first().click();

  await expect(page.getByText('5m ago')).toBeVisible();
});

test('the queue says how long an order has waited', async ({ page }) => {
  await mockApi(page, 'booster', {
    '/orders/queue': [{ ...ORDER, payout_gold: 65000, service_category: 'RAID', estimated_minutes: 60, required_roles: null, filled_roles: null }],
  });
  await page.goto('/booster/queue');

  await expect(page.getByText('5m ago').first()).toBeVisible();
});

test('the command center does not age a new order', async ({ page }) => {
  await mockApi(page, 'admin', { '/orders/': { orders: [{ ...ORDER, status: 'pending' }], total: 1, page: 1, page_size: 20 } });
  await page.goto('/admin');

  await expect(page.getByText('5m ago')).toBeVisible();
});

for (const { name, path, answers, tab } of [
  { name: 'booster payments', path: '/admin/payments/booster', tab: 1, answers: { '/booster-payments': { payments: [paid('1001', -630), paid('1002', -690)], total: 2 } } },
  { name: 'booster earnings', path: '/admin/payments/booster', tab: 0, answers: { '/admin/booster-earnings': { orders: [paid('1001', -630), paid('1002', -690)], booster_totals: [] } } },
  { name: 'advertiser payments', path: '/admin/payments/advertiser', tab: 1, answers: { '/advertiser-payments': { payments: [paid('1001', -630), paid('1002', -690)], total: 2 } } },
]) {
  test(`"Today" starts at midnight in Spain in the ${name}`, async ({ page }) => {
    // 23:30 UTC is already today in Madrid; 22:30 is still yesterday.
    await mockApi(page, 'admin', answers);
    await page.goto(path);
    const row = (id: string) => page.getByText(new RegExp(`(Name |WOW-)${id}`)).first();
    await expect(row('1001')).toBeVisible();

    await page.getByRole('button', { name: 'Today' }).nth(tab).click();

    await expect(row('1002')).toHaveCount(0);
    await expect(row('1001')).toBeVisible();
  });
}

// 23:30 of the 26th in UTC. In Madrid it is the 27th already, half an hour after midnight.
const LATE = '2026-12-26T23:30:00.123456';
const DONE = { ...ORDER, status: 'completed', created_at: LATE, completed_at: LATE, assembly_status: null, required_boosters: 1, current_step: 'completed' };
const TIER_CHANGE = { id: 't1', old_tier: 'bronze', new_tier: 'silver', change_type: 'auto', reason: null, created_at: LATE };
const LEVEL = {
  current_tier: 'gold', current_tier_display: 'Gold', current_discount: 5, current_color: '#FFD700', completed_orders: 20, next_tier: 'platinum',
  next_tier_display: 'Platinum', next_tier_orders_required: 30, orders_progress_pct: 33.3, tier_benefits: [],
};
const PERSON = {
  id: 'u9', discord_id: '9', discord_username: 'Somebody', discord_avatar: null, role: 'customer', roles: ['customer'], is_available: true, is_banned: false,
  is_guild_member: true, total_completed: 0, average_rating: null, advertiser_tier: null, total_advertised_gold: 0, battle_tag: null, email: null,
  created_at: LATE, admin_permissions: null,
};
const PAYOUT = { ...paid('1003', 0), payment_code: null, created_at: LATE, sent_at: LATE, confirmed_at: LATE };
const DISPUTE = {
  id: 'd1', order_id: ORDER_ID, order_number: 'WOW-0500', status: 'open', priority: 1, category: 'other', subject: 'Late', description: 'It was late',
  created_at: LATE, updated_at: LATE, resolved_at: null, resolution_type: null, refund_amount: null,
};
const REVIEW = {
  id: 'r1', order_id: ORDER_ID, order_number: 'WOW-0500', rating: 5, comment: 'Great', customer_name: 'Buyer', booster_name: 'Boo', is_public: true,
  created_at: LATE, updated_at: null, service_name: 'Heroic Raid',
};
const REFUNDED = { ...DONE, status: 'cancelled', completed_at: null, refund: { status: 'refunded', amount: 100000, confirmed_at: LATE, expires_at: null, returned_at: LATE } };
const PARTNER = {
  id: 'k1', name: 'Shop', key_prefix: 'ib_1234', permissions: [], rate_limit_per_minute: 60, is_active: true, created_at: LATE, last_used_at: LATE, revoked_at: null,
};

for (const { name, role, path, answers, says, first } of [
  { name: 'the dashboard', role: 'customer', path: '/dashboard', answers: { '/orders/': { orders: [DONE], total: 1, page: 1, page_size: 25 }, '/customer/tier': LEVEL }, says: 'Dec 27, 12:30 AM' },
  { name: 'the page of an order', role: 'customer', path: '/lookup?order=WOW-0500', answers: { '/orders/lookup/WOW-0500': DONE }, says: 'Dec 27, 2026, 12:30 AM' },
  { name: 'the timeline of an order', role: 'customer', path: '/lookup?order=WOW-0500', answers: { '/orders/lookup/WOW-0500': DONE }, says: 'Dec 27, 12:30 AM' },
  {
    name: 'an order of the queue', role: 'booster', path: '/booster/queue', says: 'Dec 27, 12:30 AM', first: 'WOW-0500',
    answers: { '/orders/queue': [{ ...ORDER, created_at: LATE, payout_gold: 65000, service_category: 'RAID', estimated_minutes: 60, required_roles: null, filled_roles: null }] },
  },
  { name: 'the payouts of a booster', role: 'booster', path: '/booster/earnings', answers: { '/booster-payments/my-history': { payments: [PAYOUT], total: 1 } }, says: 'Dec 27, 2026' },
  { name: 'the disputes', role: 'customer', path: '/disputes', answers: { '/operations/disputes/my': { disputes: [DISPUTE] } }, says: 'Dec 27, 2026' },
  { name: 'the levels of a customer', role: 'customer', path: '/dashboard/tier/history', answers: { '/customer/tier/history': { items: [TIER_CHANGE], total: 1, page: 1, page_size: 20 } }, says: 'Dec 27, 2026, 12:30 AM' },
  { name: 'the levels of an advertiser', role: 'advertiser', path: '/advertiser/tier/history', answers: { '/advertiser/tier/history': { items: [TIER_CHANGE], total: 1, page: 1, page_size: 20 } }, says: 'Dec 27, 2026, 12:30 AM' },
  { name: 'the users', role: 'admin', path: '/admin/people/users', answers: { '/admin/users': [PERSON] }, says: 'Dec 27, 12:30 AM' },
  { name: 'the orders of the admins', role: 'admin', path: '/admin/orders', answers: { '/orders/': { orders: [DONE], total: 1, page: 1, page_size: 100 } }, says: 'Dec 27, 12:30 AM' },
  // The same order: its page had the hour of UTC for the admins, and the list the one of who looks
  { name: 'the page of an order of the admins', role: 'admin', path: `/admin/orders/${ORDER_ID}`, answers: { [`/orders/${ORDER_ID}`]: DONE }, says: 'Dec 27, 2026, 12:30 AM' },
  {
    name: 'the panel of an order of the admins', role: 'admin', path: '/admin/orders', first: 'WOW-0500', says: 'Dec 27, 2026, 12:30 AM',
    answers: { '/orders/': { orders: [{ ...DONE, scheduled_for: LATE }], total: 1, page: 1, page_size: 100 }, [`/orders/${ORDER_ID}`]: { ...DONE, scheduled_for: LATE } },
  },
  { name: 'the receipt of a refund', role: 'customer', path: '/lookup?order=WOW-0500', answers: { '/orders/lookup/WOW-0500': REFUNDED }, says: 'Receipt confirmed · Dec 27, 2026, 12:30 AM' },
  { name: 'the partners', role: 'admin', path: '/admin/system/partners', answers: { '/admin/partners': [PARTNER] }, says: 'Dec 27, 2026' },
  { name: 'the reviews', role: 'admin', path: '/admin/people/reviews', answers: { '/admin/reviews': { reviews: [REVIEW] } }, says: 'Dec 27, 2026' },
] as { name: string; role: string; path: string; answers: Record<string, unknown>; says: string; first?: string }[]) {
  test(`${name}: a time of the API is on the clock of whoever reads it`, async ({ page }) => {
    await mockApi(page, role, answers);
    await page.goto(path);
    if (first) await page.getByText(first).first().click();

    await expect(page.getByText(says).first()).toBeVisible();
    await expect(page.getByText(/Dec 26|12\/2[67]\/2026|2026-12-2[67]| UTC/)).toHaveCount(0);
  });
}

test('no page reads a time of the API by itself', () => {
  // The browser reads a time without a zone as its own. utcDate (utils/format.ts) reads it as what it is.
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name));
  const alone = files.map((name) => name.replace(/\\/g, '/'))
    .filter((name) => /new Date\(\s*[^\s)]/.test(readFileSync(join('src', name), 'utf8')));

  expect(files.length).toBeGreaterThan(100);
  // What these ones read is of the browser: what somebody chose in a field, or when they closed a notice.
  expect(alone.sort()).toEqual([
    'components/InstallPrompt.tsx', 'components/NotificationPrompt.tsx', 'components/admin/shared/DateRangePicker.tsx',
    'components/booster/DateRangeFilter.tsx', 'pages/admin/tabs/fieldTime.ts', 'pages/booster/PerformancePage.tsx', 'utils/format.ts',
  ]);
});

test('no page has its own way of writing a date, nor how long something lasts', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name)).map((name) => name.replace(/\\/g, '/'));
  // A date of the browser, the hour of UTC, "5m ago", and "~45m", "3h" or "~45 minutes" by hand
  const own = /toLocale(?:Date|Time)?String\(|' UTC'|[mhd] ago[`']|\}(?:m|h| ?min)`|\}(?:m| ?min)<|~\{/;
  const found = files.filter((name) => name !== 'utils/format.ts').flatMap((name) => readFileSync(join('src', name), 'utf8').split('\n')
    .flatMap((line, index) => (own.test(line) ? [`${name}:${index + 1} ${line.trim()}`] : [])));

  for (const before of ["new Date(at).toLocaleDateString('en-US')", "value.slice(0, 16) + ' UTC'", '`${minutes}m ago`', '`~${minutes}m`', '~{eta.remaining} minutes']) expect(before).toMatch(own);
  expect(files.length).toBeGreaterThan(100);
  expect(found).toEqual([]);
});

test('an hour in what the API refuses is on the clock of whoever reads it', () => {
  const refusal = { response: { data: { detail: 'You have had the gold of WOW-0012 since <t:4071067200:f>. Hand it over before you collect another order.' } } };

  expect(apiReason(refusal, '')).toBe(`You have had the gold of WOW-0012 since ${formatMoment('2099-01-02T20:00:00')}. Hand it over before you collect another order.`);
});
