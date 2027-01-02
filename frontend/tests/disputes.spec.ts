import { expect, test, type Page } from '@playwright/test';
import { BUYER, ORDER, SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

declare const Buffer: { from(text: string): any };

/** The disputes of a customer: each one names its order, all of their own orders are there to open one, and there is one button for it. How the
 *  order goes is on its page, which its number opens. The API is mocked: what each one reads of a dispute is in
 *  backend/tests/test_customer_page.py. */

const LONG = 'Mythic+ Keystone Dungeon With Every Bonus Loot Option And A Very Long Name';
const dispute = (n: number, more: object = {}) => ({
  id: `d-${n}`, order_id: `o-${n}`, order_number: `WOW-000${n}`, service_name: LONG, can_open: true, category: 'timing', subject: 'It is late', description: 'Two days', status: 'open',
  resolution_type: null, resolution_notes: null, refund_amount: null, discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', resolved_at: null, ...more,
});
const MANY = Array.from({ length: 130 }, (_, n) => ({
  ...ORDER, id: `o-${n + 1}`, order_number: `WOW-${String(n + 1).padStart(4, '0')}`, service_name: n % 2 ? 'Heroic Raid' : '[BUNDLE] Weekly Pack', status: n === 0 ? 'cancelled' : n === 1 ? 'pending' : 'completed',
}));
const opens = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Open a Dispute' });
const orders = (page: Page) => page.getByLabel('Order *');

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`without disputes there is one button to open one, and no numbers, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [] } } });

    await expect(page.getByText('No Disputes Yet')).toBeVisible();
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

test('a long word in what a dispute is about does not push its close button out of a phone', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  const one = dispute(1, { subject: 'Ñandúàéîõü'.repeat(3) });
  await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [one] }, '/operations/disputes/d-1': { ...one, resolution: null, evidence: [], messages: [] } } });
  await page.getByText(one.subject).click();
  const heading = page.getByRole('heading', { name: one.subject, level: 2 });

  await expect(heading).toBeVisible();
  await isOnTheScreen(page.getByRole('dialog').getByRole('button', { name: 'Close' }));
  expect(await page.getByRole('dialog').evaluate((card) => card.scrollWidth <= card.clientWidth)).toBe(true);
});

for (const [who, can_open] of [['who has its order', true], ['who boosted in its run', false]] as const) {
  test(`a dispute does not tell the steps of its order again to ${who}: the page of the order has them`, async ({ page }) => {
    const change = { actor_type: 'admin', created_at: '2026-12-26T18:30:00' };
    const one = dispute(1, { order_number: ORDER.order_number, can_open, context: {
      timeline: [{ ...change, type: 'status', from_value: 'pending', to_value: 'confirmed' }, { ...change, type: 'step', from_value: 'waiting', to_value: 'final_stage' }],
      payment_status: { total_gold: 80_000, gold_paid: 80_000, is_paid: true }, reassignment_history: [{ created_at: '2026-12-26T19:30:00' }],
    } });
    await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [one] }, '/operations/disputes/d-1': { ...one, resolution: null, evidence: [], messages: [] } } });
    await page.getByText('It is late').click();

    await expect(page.getByText('Paid when it was opened: 80,000g of 80,000g')).toBeVisible();  // what else was saved of it when it was opened is there
    await expect(page.getByText('Reassignment History')).toBeVisible();
    await expect(page.getByText(/Order Timeline|→|by admin|Final Stage|Payment Confirmed/)).toHaveCount(0);
    const number = page.locator('.fixed').getByText(ORDER.order_number, { exact: true });
    await expect(number).toBeVisible();
    if (!can_open) return expect(page.getByRole('link', { name: ORDER.order_number })).toHaveCount(0);
    await number.click();
    await expect(page).toHaveURL(`/lookup?order=${ORDER.order_number}`);
    await expect(page.getByRole('listitem').filter({ hasText: 'Booster Assigned' })).toBeVisible();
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
  await expect(page.getByText(/You have no order to open one about/)).toHaveCount(0);

  come();

  await expect(page.getByText(/You have no order to open one about/)).toBeVisible();
});

test('My Orders opens a dispute about its order, with the same words', async ({ page }) => {
  await open(page, '/dashboard', { answers: { '/operations/disputes/my': { disputes: [] }, 'GET /orders/': { orders: [MANY[4]], total: 1, page: 1, page_size: 25 } } });
  await expect(page.getByText('Report Issue')).toHaveCount(0);

  await page.getByRole('link', { name: 'Open a Dispute' }).click();

  await expect(page.getByRole('heading', { name: 'Open a Dispute' })).toBeVisible();
  await expect(orders(page)).toHaveValue('o-5');
});

test('a new dispute takes twenty files, and says so when somebody chooses more', async ({ page }) => {
  await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [] }, 'GET /orders/': { orders: [MANY[4]], total: 1, page: 1, page_size: 100 } } });
  await opens(page).click();
  const choose = (...names: string[]) => page.locator('input[type=file]').first().setInputFiles(names.map((name) => ({ name, mimeType: 'image/png', buffer: Buffer.from('png') })));
  const files = page.getByRole('button', { name: /^Remove / });
  const tooMany = page.getByText('A dispute takes 20 files at most');

  await choose(...Array.from({ length: 18 }, (_, n) => `first-${n}.png`));
  await expect(files).toHaveCount(18);
  await expect(tooMany).toHaveCount(0);

  await choose('second-1.png', 'second-2.png', 'second-3.png');

  await expect(tooMany).toBeVisible();
  await expect(files).toHaveCount(20);
  await expect(page.getByText(/^second-/)).toHaveText([/^second-1/, /^second-2/]);

  await files.first().click();
  await choose('third.png');
  await expect(page.getByText(/^third/)).toBeVisible();
  await expect(files).toHaveCount(20);
});

test('a file that is refused with a new dispute says why, and the others are sent', async ({ page }) => {
  let files = 0;
  await open(page, '/disputes', { answers: {
    '/operations/disputes/my': { disputes: [] }, 'GET /orders/': { orders: [MANY[4]], total: 1, page: 1, page_size: 100 },
    'POST /operations/disputes': { message: 'Dispute created', id: 'd-1', status: 'open', discord_channel_id: '1' },
  } });
  await page.route((url) => url.port === '8000' && url.pathname === '/operations/disputes/d-1/evidence', async (route) => {
    files += 1;
    await route.fulfill(files === 1 ? { status: 400, json: { detail: 'Maximum 20 files per dispute' } } : { json: { id: 'e-1' } });
  });
  await opens(page).click();
  await orders(page).selectOption('o-5');
  await page.locator('select').filter({ hasText: 'Choose a category' }).selectOption('timing');
  await page.getByPlaceholder('Brief summary of the issue').fill('It is late');
  await page.getByPlaceholder('What happened, and when').fill('Two days later than it said');
  await page.locator('input[type=file]').first().setInputFiles(['a', 'b'].map((name) => ({ name: `${name}.png`, mimeType: 'image/png', buffer: Buffer.from('png') })));

  await page.getByRole('button', { name: 'Submit Dispute' }).click();

  await expect(page.getByText('a.png: Maximum 20 files per dispute')).toBeVisible();
  await expect(page.getByText('Dispute opened')).toBeVisible();
  expect(files).toBe(2);
});

test('nobody chooses a priority, nor reads one', async ({ page }) => {
  const one = { ...dispute(1), priority: 3 };  // what an older answer still had
  const { asked } = await open(page, '/disputes', { answers: {
    '/operations/disputes/my': { disputes: [one] }, '/operations/disputes/d-1': { ...one, resolution: null, evidence: [], messages: [] }, 'GET /orders/': { orders: [MANY[4]], total: 1, page: 1, page_size: 100 },
    'POST /operations/disputes': { message: 'Dispute created', id: 'd-2', status: 'open', discord_channel_id: '1' },
  } });
  await expect(page.getByText('It is late')).toBeVisible();
  await expect(page.getByText(/priority/i)).toHaveCount(0);
  await opens(page).click();
  await expect(page.getByRole('radio')).toHaveCount(0);
  await expect(page.getByText(/priority/i)).toHaveCount(0);

  await orders(page).selectOption('o-5');
  await page.locator('select').filter({ hasText: 'Choose a category' }).selectOption('timing');
  await page.getByPlaceholder('Brief summary of the issue').fill('It is late');
  await page.getByPlaceholder('What happened, and when').fill('Two days later than it said');
  await page.getByRole('button', { name: 'Submit Dispute' }).click();

  await expect(page.getByText('Dispute opened')).toBeVisible();
  expect(asked.filter(({ method }) => method === 'POST').map(({ body }) => body)).toEqual([
    { order_id: 'o-5', category: 'timing', subject: 'It is late', description: 'Two days later than it said' },
  ]);
});

test('the notice of a dispute that an admin opened for them opens it, and they answer it as one of theirs', async ({ page }) => {
  const one = dispute(1, { discord_channel_id: '1' });
  let files = 0;
  await open(page, '/disputes?dispute=d-1', { answers: {
    '/operations/disputes/my': { disputes: [one] }, '/operations/disputes/d-1': { ...one, resolution: null, evidence: [], messages: [], opened_by: null },
  } });
  await page.route((url) => url.port === '8000' && url.pathname === '/operations/disputes/d-1/evidence', async (route) => { files += 1; await route.fulfill({ json: { id: 'e-1' } }); });

  await expect(page.getByRole('heading', { name: 'It is late', level: 2 })).toBeVisible();
  await expect(page.getByText('Continue on Discord')).toBeVisible();
  await page.locator('.fixed input[type=file]').setInputFiles([{ name: 'a.png', mimeType: 'image/png', buffer: Buffer.from('png') }]);

  await expect(page.getByText('Evidence uploaded', { exact: true })).toBeVisible();
  expect(files).toBe(1);
});

test('an old dispute that suspended a booster still says so', async ({ page }) => {
  const one = dispute(1, { status: 'resolved', resolution_type: 'booster_suspended', resolution_notes: 'They were rude', resolved_at: '2026-12-27T10:00:00' });
  await open(page, '/disputes', { answers: { '/operations/disputes/my': { disputes: [one] } } });

  await expect(page.getByText('Booster Suspended')).toBeVisible();
});
