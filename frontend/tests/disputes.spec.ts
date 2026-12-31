import { expect, test, type Page } from '@playwright/test';
import { BUYER, ORDER, SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** The disputes of a customer: each one names its order, all of their own orders are there to open one, and there is one button for it. The
 *  API is mocked: what each one reads of a dispute is in backend/tests/test_customer_page.py. */

const LONG = 'Mythic+ Keystone Dungeon With Every Bonus Loot Option And A Very Long Name';
const dispute = (n: number, more: object = {}) => ({
  id: `d-${n}`, order_id: `o-${n}`, order_number: `WOW-000${n}`, service_name: LONG, can_open: true, category: 'timing', subject: 'It is late', description: 'Two days', status: 'open', priority: 1,
  resolution_type: null, resolution_notes: null, refund_amount: null, discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', resolved_at: null, ...more,
});
const MANY = Array.from({ length: 130 }, (_, n) => ({
  ...ORDER, id: `o-${n + 1}`, order_number: `WOW-${String(n + 1).padStart(4, '0')}`, service_name: n % 2 ? 'Heroic Raid' : '[BUNDLE] Weekly Pack', status: n === 0 ? 'cancelled' : n === 1 ? 'pending' : 'completed',
}));
const opens = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Open a Dispute' });
const orders = (page: Page) => page.getByLabel('Select Order *');

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`without disputes there is one button to open one, and no numbers, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [] } } });

    await expect(page.getByText('No Disputes')).toBeVisible();
    await expect(opens(page)).toHaveCount(1);
    await isOnTheScreen(opens(page));
    await expect(page.getByText(/Total Disputes|Active|Awaiting Response|^Resolved$/)).toHaveCount(0);
    await opens(page).click();
    await expect(page.getByRole('heading', { name: 'Open a Dispute' })).toBeVisible();
    expect(await fitsTheScreen(page)).toBe(true);
  });

  test(`a dispute names what its order is, in the list and in its page, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const one = dispute(1, { context: {
      timeline: [{ type: 'status', from_value: 'pending', to_value: 'confirmed', actor_type: 'admin', created_at: '2026-12-26T18:30:00' }],
      sla_breaches: [{ breach_type: 'completion', status: 'breached', time_over_minutes: 90 }],  // what an older answer still had
    } });
    await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [one, dispute(2)] }, '/operations/disputes/d-1': { ...one, resolution: null, evidence: [], messages: [] } } });
    await expect(page.getByText(LONG)).toHaveCount(2);

    await page.getByText('It is late').first().click();

    await expect(page.getByRole('heading', { name: 'It is late', level: 2 })).toBeVisible();
    await expect(page.getByText(LONG)).toHaveCount(3);
    await expect(page.getByText(/SLA|min over|Breached/)).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const [who, user] of [['a customer', BUYER], ['a booster', { ...BUYER, roles: ['customer', 'booster'] }], ['an admin', { ...BUYER, roles: ['customer', 'admin'], is_owner: true }]] as const) {
  test(`${who} opens one about any of the orders that they bought, each with its name`, async ({ page }) => {
    const asked: URLSearchParams[] = [];
    await open(page, '/disputes', { user, answers: { '/operations/disputes/my': { disputes: [] }, 'GET /orders/': (_, query) => {
      asked.push(query);
      const [number, size] = [Number(query.get('page')), Number(query.get('page_size'))];
      return { json: { orders: MANY.slice((number - 1) * size, number * size), total: MANY.length, page: number, page_size: size } };
    } } });

    await opens(page).click();

    await expect(orders(page).locator('option')).toHaveCount(1 + 128);  // not the one that is cancelled, nor the one that nobody paid
    await expect(orders(page).locator('option').nth(1)).toHaveText('WOW-0003 - [BUNDLE] Weekly Pack (Completed)');
    await expect(orders(page).locator('option').last()).toHaveText('WOW-0130 - Heroic Raid (Completed)');
    expect(asked.length).toBeGreaterThan(1);
    expect(asked.every((query) => query.get('my_orders') === 'true')).toBe(true);
  });
}

test('while the orders are read nobody is told that they have none', async ({ page }) => {
  let come = () => {};
  const read = new Promise<void>((resolve) => { come = resolve; });
  await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [] } } });
  await page.route((url) => url.port === '8000' && url.pathname === '/orders/', async (route) => { await read; await route.fulfill({ json: { orders: [], total: 0, page: 1, page_size: 100 } }); });
  await opens(page).click();
  await expect(orders(page).locator('option:checked')).toHaveText('Loading your orders...');
  await expect(page.getByText(/No eligible orders/)).toHaveCount(0);

  come();

  await expect(page.getByText(/No eligible orders/)).toBeVisible();
});

test('My Orders opens a dispute about its order, with the same words', async ({ page }) => {
  await open(page, '/dashboard', { answers: { '/operations/disputes/my': { disputes: [] }, 'GET /orders/': { orders: [MANY[4]], total: 1, page: 1, page_size: 25 } } });
  await expect(page.getByText('Report Issue')).toHaveCount(0);

  await page.getByRole('link', { name: 'Open a Dispute' }).click();

  await expect(page.getByRole('heading', { name: 'Open a Dispute' })).toBeVisible();
  await expect(orders(page)).toHaveValue('o-5');
});
