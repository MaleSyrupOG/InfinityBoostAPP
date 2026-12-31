/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { apiReason } from '../src/utils/apiError';
import { ORDER } from './team-page';

/** Why the API refuses something comes as a text, or as a list with one reason for each field. The list breaks a page
 *  that shows it as it comes, so every page asks apiReason for the words. The API is mocked. */

const refused = (detail: unknown) => ({ response: { data: { detail } } });

test('the reason of the API is always a text', () => {
  const field = { type: 'string_too_long', loc: ['body', 'name'], msg: 'String should have at most 100 characters' };
  const rule = { type: 'value_error', loc: ['body', 'reason'], msg: 'Value error, Write a reason' };

  expect(apiReason(refused('The order is over'), 'Failed')).toBe('The order is over');
  expect(apiReason(refused([field, rule]), 'Failed')).toBe('name: String should have at most 100 characters. Write a reason');
  expect(apiReason(refused({ message: 'No places left', available_slots: 0 }), 'Failed')).toBe('No places left');
  expect(apiReason(refused({ message: 'It overlaps another sale', conflicting_sale: { id: '1', name: 'Weekend' } }), 'Failed'))
    .toBe('It overlaps another sale: Weekend');
  for (const nothing of [refused(undefined), refused([]), refused({}), refused(''), new Error('Network Error'), null]) {
    expect(apiReason(nothing, 'Failed')).toBe('Failed');
  }
});

/** `detail` of an answer, however it is reached, and the "Request failed with status code 409" of axios in its place. */
const ALONE = /\.detail\b|\[['"]detail['"]\]|\bdetail\??:\s*(unknown|string|any)\b|\{[^}]*\bdetail\b[^}]*\}\s*=|(message: |toast\.error\(|\bset\w*Error\()(e|err|error)\.message/;

test('no page reads the refusal on its own', () => {
  for (const line of [
    "toast.error((err.response?.data as any)?.detail || 'Failed')", 'toast.error(body?.detail)', "setError(data['detail'])",
    'const { detail } = err.response.data', 'const data = err.response?.data as { detail?: string }', 'toast.error(err.message)',
    'setApiError(error.message)', "addToast({ type: 'error', message: e.message })",
  ]) expect(line).toMatch(ALONE);
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' })
    .map((file) => join('src', file)).filter((file) => /\.tsx?$/.test(file) && !file.endsWith('apiError.ts'));
  expect(sources.length).toBeGreaterThan(100);  // it does look at them

  const alone = sources.flatMap((file) => readFileSync(file, 'utf8').split('\n').flatMap(
    (line, index) => (ALONE.test(line) ? [`${file}:${index + 1}`] : []),
  ));

  expect(alone).toEqual([]);
});

const WHY = 'A text has a character that cannot be saved. Write it again';
const USER = {
  id: 'booster-1', discord_id: '900000000000000002', discord_username: 'Ana', discord_avatar: null, role: 'admin',
  roles: ['customer', 'booster', 'advertiser', 'admin'], is_owner: true, is_guild_member: true, has_seen_walkthrough: true,
};
const SOLO = { ...ORDER, required_boosters: 1, role_template_override: null, assembly_status: null };
const ROLLING = { ...SOLO, status: 'rolling', booster_id: null, order_boosters: [], roll_ends_at: new Date(Date.now() + 300_000).toISOString() };
const PLAYING = { ...SOLO, status: 'in_progress', current_step: 'waiting_completion' };
const PENDING = { ...SOLO, status: 'pending', booster_id: null, order_boosters: [], gold_paid: 0 };

/** Everything that the page tries to do is refused with a list. */
async function open(page: Page, path: string, order: { status: string }) {
  const broken: string[] = [];
  page.on('pageerror', (error) => broken.push(error.message));
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    if (route.request().method() !== 'GET') {
      return route.fulfill({ status: 422, json: { detail: [{ type: 'value_error', loc: ['body', 'x'], msg: WHY }] } });
    }
    const status = searchParams.get('status');
    const orders = !status || status === order.status ? [order] : [];
    const answers: Record<string, unknown> = {
      '/auth/me': USER, '/orders/': { orders, total: orders.length, page: 1, page_size: 20 }, '/orders/rolling/active': [order],
      '/orders/lookup/WOW-7': order, [`/orders/${ORDER.id}`]: order, '/operations/disputes/my': { disputes: [] },
      '/advertiser-payments/my-payments': { pending: [{ id: 'p-1', amount: 1, status: 'awaiting_confirmation', admin_name: 'Boss', created_at: ORDER.created_at, expires_at: ORDER.created_at }], confirmed: [], total_earned: 0 }, '/admin/partners': [],
      [`/orders/${ORDER.id}/rolls`]: [], [`/orders/${ORDER.id}/history`]: [], [`/orders/${ORDER.id}/screenshots`]: [],
      [`/orders/${ORDER.id}/tracking`]: {
        order_id: ORDER.id, order_number: 'WOW-7', current_step: 'waiting_completion', step_name: 'Waiting for Completion',
        step_description: '', step_order: 6, total_steps: 7, step_updated_at: null, started_at: null, estimated_completion: null,
        service_name: 'Heroic Raid',
      },
    };
    await route.fulfill(pathname in answers ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return broken;
}

for (const { name, path, order, act } of [
  { name: 'a roll', path: '/booster/queue', order: ROLLING, act: async (page: Page) => {
    await page.getByText('WOW-7', { exact: true }).first().click();
    await page.getByRole('button', { name: 'Tank', exact: true }).click();
  } },
  { name: 'the completion of an order', path: '/booster/orders', order: PLAYING, act: async (page: Page) => {
    await page.getByText('WOW-7', { exact: true }).first().click();
    await page.getByRole('button', { name: 'Mark Order Complete' }).click();
    await page.getByRole('button', { name: 'Complete Order', exact: true }).click();
  } },
  { name: 'a payout that an advertiser confirms', path: '/advertiser/earnings', order: SOLO, act: async (page: Page) => {
    await page.getByPlaceholder(/^e\.g\., PAY-/).fill('PAY-1');
    await page.getByRole('button', { name: 'Confirm Payout' }).click();
  } },
  { name: 'a new partner', path: '/admin/system/partners', order: SOLO, act: async (page: Page) => {
    await page.getByRole('button', { name: /partner/i }).first().click();
    const form = page.getByRole('dialog').locator('form');
    await form.locator('input[name="name"]').fill('Guild');
    await form.locator('button[type="submit"]').click();
  } },
  { name: 'a dispute', path: `/disputes?order=${ORDER.id}`, order: PLAYING, act: async (page: Page) => {
    const form = page.locator('form').filter({ hasText: 'Submit Dispute' });
    await form.getByRole('combobox').last().selectOption('timing');
    await form.locator('input[type="text"]').first().fill('It is late');
    await form.locator('textarea').fill('Nobody has started and it was for yesterday');
    await form.getByRole('button', { name: 'Submit Dispute' }).click();
  } },
  { name: 'an order that a customer cancels', path: '/lookup?order=WOW-7', order: PENDING, act: async (page: Page) => {
    await page.getByRole('button', { name: 'Cancel this order' }).click();
    await page.getByRole('button', { name: 'Yes, Cancel Order' }).click();
  } },
  { name: 'a payment that a customer sends', path: '/lookup?order=WOW-7', order: PENDING, act: async (page: Page) => {
    await page.getByRole('button', { name: 'I Sent the Gold' }).click();
    await page.getByRole('button', { name: 'Yes, I Sent It' }).click();
  } },
]) {
  test(`${name} that is refused says why`, async ({ page }) => {
    const broken = await open(page, path, order);

    await act(page);

    await expect(page.getByText(WHY).first()).toBeVisible();
    expect(broken).toEqual([]);
  });
}
