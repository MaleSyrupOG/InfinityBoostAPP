/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test, expect, type Page } from '@playwright/test';

// The day of a date filter is the one of whoever looks, and not the one of UTC: in Spain that one is the day before until one or
// two in the morning, and in Los Angeles it is the next day from the afternoon on.
const PLACES = [
  // Half past midnight of the 30th in Madrid, and the 29th in UTC
  { timezoneId: 'Europe/Madrid', now: '2026-12-29T23:30:00Z', today: '2026-12-30', weekAgo: '2026-12-23', fourWeeks: '2026-12-02', threeMonths: '2026-09-30' },
  // Six in the afternoon of the 29th in Los Angeles, and the 30th in UTC
  { timezoneId: 'America/Los_Angeles', now: '2026-12-30T02:00:00Z', today: '2026-12-29', weekAgo: '2026-12-22', fourWeeks: '2026-12-01', threeMonths: '2026-09-29' },
];
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};
const FIGURES = { completions_delta: null, rating_delta: null, response_time_delta: null, earnings_delta: null };

/** Open a page. It gives the days that the trends are asked for, in order. */
async function open(page: Page, now: string, role: string, path: string): Promise<string[]> {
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
    '/services/export': { services: [] },
  };
  await page.route('http://localhost:8000/**', async (route) => {
    if (route.request().method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const { pathname, searchParams } = new URL(route.request().url());
    if (pathname.endsWith('/trends')) asked.push(`${searchParams.get('start_date')} ${searchParams.get('end_date')}`);
    await route.fulfill({ headers: cors, contentType: 'application/json', body: JSON.stringify(answers[pathname] ?? []) });
  });
  await page.goto(path);
  return asked;
}

for (const { timezoneId, now, today, weekAgo, fourWeeks, threeMonths } of PLACES) {
  test.describe(timezoneId, () => {
    test.use({ timezoneId });

    test('the filter of the admins says the day of whoever looks', async ({ page }) => {
      await open(page, now, 'admin', '/admin/payments/booster');
      const from = page.getByLabel('From').first();
      const to = page.getByLabel('To', { exact: true }).first();

      for (const [button, since] of [['Today', today], ['Last 7 days', weekAgo], ['This month', '2026-12-01']]) {
        await page.getByRole('button', { name: button }).first().click();
        await expect(from).toHaveValue(since);
        await expect(to).toHaveValue(today);
      }
    });

    test('a day that is written in the filter of the admins stays as it is', async ({ page }) => {
      await open(page, now, 'admin', '/admin/payments/booster');
      const from = page.getByLabel('From').first();

      await from.pressSequentially('07072026');  // with the keyboard: the year is 2, 20 and 202 before it is 2026
      await page.getByLabel('To', { exact: true }).first().fill('2026-07-08');

      await expect(from).toHaveValue('2026-07-07');
      await expect(page.getByText('2026-07-07 - 2026-07-08')).toBeVisible();
    });

    test('the trends of a booster go from day to day of theirs', async ({ page }) => {
      const asked = await open(page, now, 'booster', '/booster/performance?tab=trends');
      const [from, to] = [page.locator('input[type="date"]').first(), page.locator('input[type="date"]').last()];
      await expect(to).toHaveValue(today);
      const last = () => asked[asked.length - 1] ?? '';
      await expect.poll(() => last().split(' ')[1]).toBe(today);

      for (const [button, since] of [['Last 4 Weeks', fourWeeks], ['Last 3 Months', threeMonths], ['Year to Date', '2026-01-01']]) {
        await page.getByRole('button', { name: button }).click();
        await expect(from).toHaveValue(since);
        await expect.poll(last).toBe(`${since} ${today}`);
      }
    });

    test('the file with the services has the day in its name', async ({ page }) => {
      await open(page, now, 'admin', '/admin/catalog/services');
      const saving = page.waitForEvent('download');

      await page.getByRole('button', { name: 'Export JSON' }).click();

      expect((await saving).suggestedFilename()).toBe(`services_export_${today}.json`);
    });
  });
}

test('no page makes a day with the clock of UTC', () => {
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /\.tsx?$/.test(name));

  expect(files.length).toBeGreaterThan(100);
  // dayOf (utils/format.ts) says the day of whoever looks
  expect(files.filter((name) => /toISOString\(\)\s*\.(split|substr|slice\(0, ?10\))/.test(readFileSync(join('src', name), 'utf8')))).toEqual([]);
});
