/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test, expect, type Page } from '@playwright/test';

// The day of a date filter is the one of whoever looks, and not the one of UTC: in Spain that one is the day before until one or
// two in the morning, and in Los Angeles it is the next day from the afternoon on.
const PLACES = [
  // Half past midnight of the 30th in Madrid, and the 29th in UTC
  { timezoneId: 'Europe/Madrid', now: '2026-12-29T23:30:00Z', today: '2026-12-30', weekAgo: '2026-12-23', fourWeeks: '2026-12-02', threeMonths: '2026-09-30', winter: -1, summer: -2 },
  // Six in the afternoon of the 29th in Los Angeles, and the 30th in UTC
  { timezoneId: 'America/Los_Angeles', now: '2026-12-30T02:00:00Z', today: '2026-12-29', weekAgo: '2026-12-22', fourWeeks: '2026-12-01', threeMonths: '2026-09-29', winter: 8, summer: 7 },
];
/** When a day begins there, as the API is asked: `later` 1 is when it ends. `winter` and `summer` are the hours of UTC. */
const begins = ({ winter, summer }: { winter: number; summer: number }, day: string, later = 0) =>
  new Date(Date.parse(`${day}T00:00:00Z`) + later * 86_400_000 + (/-0[4-9]-/.test(day) ? summer : winter) * 3_600_000).toISOString();
/** The two moments of some days in a row. */
const days = (place: { winter: number; summer: number }, from: string, to: string) => `${begins(place, from)} ${begins(place, to, 1)}`;
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};
const ORDER = {
  id: 'o-1', order_number: 'WOW-0001', status: 'completed', service_name: 'Mythic+ 10', service_id: 's-1', total_gold: 80000, gold_paid: 80000, needs_price: false, paid_with_balance: false, required_boosters: 1,
  character_name: 'Arthas', character_realm: 'Draenor', region: 'eu', faction: 'horde', created_at: '2026-06-01T10:00:00',
};
const PAYOUT = { id: 'p-1', amount: 5000, status: 'confirmed', admin_name: 'Carla', created_at: '2026-06-01T10:00:00', confirmed_at: '2026-06-01T10:00:00', expires_at: '2026-06-02T10:00:00', payment_code: 'PAY-1' };
const FIGURES = { completions_delta: null, rating_delta: null, response_time_delta: null, earnings_delta: null };

/** Open a page. It gives the days that something with days is asked for, in order. */
async function open(page: Page, now: string, role: string, path: string, more: Record<string, unknown> = {}): Promise<string[]> {
  const asked: string[] = [];
  await page.clock.setFixedTime(new Date(now));
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  const answers: Record<string, unknown> = {
    '/auth/me': {
      id: 'u1', discord_id: '1', discord_username: 'Someone', role, roles: ['customer', role], is_guild_member: true, is_owner: true,
      has_seen_walkthrough: true,
    },
    '/booster-payments': { payments: [], total: 0 }, '/admin/booster-earnings': { orders: [], booster_totals: [] },
    '/orders/my-performance/trends': { data: [], comparison: FIGURES, start_date: '', end_date: '', granularity: 'week' },
    '/orders/my-performance': { total_completions: 4, average_rating: null, review_count: 0, avg_response_time_minutes: null, acceptance_rate: null },
    '/services/export': { services: [] }, '/orders/': { orders: [ORDER], total: 1 }, '/booster-payments/my-history': { payments: [PAYOUT], total: 1 },  // an empty list has no filters
    '/admin/audit-logs': { logs: [], total: 0 }, '/admin/audit-logs/actions': { actions: [] },
    ...more,
  };
  await page.route('http://localhost:8000/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const { pathname, searchParams } = new URL(route.request().url());
    const [from, to] = [['start_date', 'date_from', 'from_date'], ['end_date', 'date_to', 'to_date']].map(
      (names) => names.map((name) => searchParams.get(name)).find(Boolean),
    );
    const said = [from, to, searchParams.get('time_zone')].filter(Boolean).join(' ');
    if (said) asked.push(said);
    if (pathname.startsWith('/customer/') && !(pathname in answers)) return route.fulfill({ status: 404, headers: cors });
    await route.fulfill({ headers: cors, contentType: 'application/json', body: JSON.stringify(pathname in answers ? answers[pathname] : []) });
  });
  await page.goto(path);
  return asked;
}

for (const place of PLACES) {
  const { timezoneId, now, today, weekAgo, fourWeeks, threeMonths } = place;
  test.describe(timezoneId, () => {
    test.use({ timezoneId });

    test('the filter of the admins says the day of whoever looks', async ({ page }) => {
      await open(page, now, 'admin', '/admin/payments/booster?tab=history');
      const from = page.getByLabel('From').first();
      const to = page.getByLabel('To', { exact: true }).first();

      for (const [button, since] of [['Today', today], ['Last 7 Days', weekAgo], ['This Month', '2026-12-01']]) {
        await page.getByRole('button', { name: button }).first().click();
        await expect(from).toHaveValue(since);
        await expect(to).toHaveValue(today);
      }
    });

    test('a day that is written in the filter of the admins stays as it is', async ({ page }) => {
      await open(page, now, 'admin', '/admin/payments/booster?tab=history');
      const from = page.getByLabel('From').first();

      await from.pressSequentially('07072026');  // with the keyboard: the year is 2, 20 and 202 before it is 2026
      await page.getByLabel('To', { exact: true }).first().fill('2026-07-08');

      await expect(from).toHaveValue('2026-07-07');
      await expect(page.getByText('Jul 7, 2026 - Jul 8, 2026')).toBeVisible();
    });

    test('a day that is written in the audit log stays as it is, and is what is asked for', async ({ page }) => {
      const asked = await open(page, now, 'admin', '/admin/system/audit');
      const [from, to] = [page.getByLabel('From', { exact: true }), page.getByLabel('To', { exact: true })];

      // The address has it a moment later, and the browser forgot what was half written. Whether the month or the day goes first, these are the same
      for (const [month, delay] of [['05', 0], ['06', 60], ['07', 150]] as const) {
        const since = `2026-${month}-${month}`;
        await from.pressSequentially(`${month}${month}2026`, { delay });
        await to.pressSequentially('08082026', { delay });
        await expect.poll(() => asked[asked.length - 1]).toBe(days(place, since, '2026-08-08'));
        await expect(page).toHaveURL(`/admin/system/audit?from=${since}&to=2026-08-08`);
        await expect(from).toHaveValue(since);
        await expect(to).toHaveValue('2026-08-08');

        await page.getByRole('button', { name: 'Clear Filters' }).click();
        await expect(page).toHaveURL('/admin/system/audit');
        for (const box of [from, to]) await expect(box).toHaveValue('');
      }
    });

    test('the trends of a booster go from day to day of theirs', async ({ page }) => {
      const asked = await open(page, now, 'booster', '/booster/performance?tab=trends');
      const [from, to] = [page.locator('input[type="date"]').first(), page.locator('input[type="date"]').last()];
      await expect(to).toHaveValue(today);
      const last = () => asked[asked.length - 1] ?? '';
      await expect.poll(() => last().split(' ')[1]).toBe(begins(place, today, 1));

      for (const [button, since] of [['Last 4 Weeks', fourWeeks], ['Last 3 Months', threeMonths], ['Year to Date', '2026-01-01']]) {
        await page.getByRole('button', { name: button }).click();
        await expect(from).toHaveValue(since);
        await expect.poll(last).toBe(`${days(place, since, today)} ${timezoneId}`);  // the weeks and the months are theirs too
      }
    });

    test('the weeks of the trends that an admin reads are theirs too', async ({ page }) => {
      const nothing = Object.fromEntries(
        ['orders', 'revenue', 'services', 'peak-hours', 'customers', 'advertiser-performance'].map((name) => [`/analytics/${name}`, null]),
      );
      const asked = await open(page, now, 'admin', '/admin/analytics/revenue', {
        ...nothing, '/analytics/booster-performance': [{
          id: 'b-1', name: 'Bruno', avatar: null, total_completed: 3, average_rating: null, avg_response_minutes: null, acceptance_rate: null,
          active_orders: 0, specialties: [], is_available: true,
        }],
        '/analytics/booster-performance/b-1/trends': { data: [], start_date: '', end_date: '', granularity: 'week' },
      });

      await page.getByRole('row').filter({ hasText: 'Bruno' }).click();

      await expect(page.getByText('No trends of Bruno yet')).toBeVisible();
      expect(asked).toContain(timezoneId);
    });

    for (const [what, role, path, first, last] of [
      ['the orders of a customer', 'customer', '/dashboard', '#orders-from', '#orders-until'],
      ['the payouts of a booster', 'booster', '/booster/earnings', 'input[type="date"] >> nth=0', 'input[type="date"] >> nth=1'],
      ['the audit log', 'admin', '/admin/system/audit', 'input[type="date"] >> nth=0', 'input[type="date"] >> nth=1'],
    ]) {
      test(`${what}: a day of the filter begins and ends when it does for whoever looks`, async ({ page }) => {
        const asked = await open(page, now, role, path);

        await page.locator(first).fill('2026-07-07');
        await page.locator(last).fill(today);

        await expect.poll(() => asked[asked.length - 1]).toBe(days(place, '2026-07-07', today));
      });
    }

    for (const [who, path] of [['booster', '/admin/payments/booster?tab=history'], ['advertiser', '/admin/payments/advertiser?tab=history']]) {
      test(`today is the whole day in ${path}`, async ({ page }) => {
        const later = new Date(Date.parse(now) + 5 * 60_000).toISOString().replace('Z', '');  // after the click
        const row = {
          id: 'p-1', [`${who}_id`]: 'b-1', [`${who}_name`]: 'Bruno', admin_id: 'u1', admin_name: 'Someone', amount: 32500, status: 'confirmed',
          created_at: later, sent_at: later, confirmed_at: later, expires_at: later, notes: null, order_numbers: ['WOW-1'], orders: [{ order_number: 'WOW-1', order_id: 'order-1', run_number: null }],
        };
        await open(page, now, 'admin', path, {
          [`/${who}-payments`]: { payments: [row], total: 1 }, '/booster-payments/queue': { queue: [], active_payments: [] },
          '/admin/advertiser-earnings': { orders: [], advertisers: [] },
        });
        const paid = page.getByRole('row').filter({ hasText: '32,500g' });
        await expect(paid).toHaveCount(1);

        for (const button of await page.getByRole('button', { name: 'Today' }).all()) await button.click();
        await expect(paid).toHaveCount(1);
        await page.getByLabel('To', { exact: true }).last().fill(weekAgo);
        await expect(paid).toHaveCount(0);
      });
    }

    test('the file with the services has the day in its name', async ({ page }) => {
      await open(page, now, 'admin', '/admin/catalog/services');
      const saving = page.waitForEvent('download');

      await page.getByRole('button', { name: 'Export JSON' }).click();

      expect((await saving).suggestedFilename()).toBe(`services_export_${today}.json`);
    });
  });
}

test.describe('where the clock changes at midnight', () => {
  test.use({ timezoneId: 'Africa/Cairo' });

  test('a day ends when the next one begins', async ({ page }) => {
    const asked = await open(page, '2026-05-01T10:00:00Z', 'customer', '/dashboard');
    const [first, last] = [page.getByLabel('Ordered from'), page.getByLabel('Ordered until')];

    // The 24th of April of 2026 begins at one there, and it has 23 hours
    for (const [day, begin, end] of [
      ['2026-04-24', '2026-04-23T22:00:00.000Z', '2026-04-24T21:00:00.000Z'], ['2026-04-25', '2026-04-24T21:00:00.000Z', '2026-04-25T21:00:00.000Z'],
    ]) {
      await first.fill(day);
      await last.fill(day);
      await expect.poll(() => asked[asked.length - 1]).toBe(`${begin} ${end}`);
    }
  });
});

test('no page makes a day with the clock of UTC', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name));

  expect(files.length).toBeGreaterThan(100);
  // dayOf (utils/format.ts) says the day of whoever looks
  expect(files.filter((name) => /toISOString\(\)\s*\.(split|substr|slice\(0, ?10\))/.test(readFileSync(join('src', name), 'utf8')))).toEqual([]);
});
