import { test, expect, type Page } from '@playwright/test';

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
  order_numbers: ['WOW-0500'], admin_name: 'Admin', order_id: id, booster_id: id, order_number: `WOW-${id}`, service_name: 'Heroic Raid',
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
      admin_permissions: ['*'], has_seen_walkthrough: true,
    },
    ...answers,
  };
  await page.route('http://localhost:8000/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({ status: 200, headers: cors, contentType: 'application/json', body: JSON.stringify(all[path] ?? []) });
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

  await expect(page.getByText('Available until 3/29/2027')).toBeVisible();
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

  await expect(page.getByText('just now')).toBeVisible();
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
