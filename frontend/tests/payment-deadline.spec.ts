import { test, expect, type Page, type WebSocketRoute } from '@playwright/test';
import { sayWhere } from './shop';

// The API sends UTC without an offset. The customer reads their own clock: 18:30 UTC is 13:30 here.
test.use({ timezoneId: 'America/New_York' });

const DUE = '2126-12-27T18:30:00.123456';
// With the year, as in the Discord ticket: an order for a later date can be paid until then.
const WHEN = 'Dec 27, 2126, 01:30 PM';
const LINE = `Pay before ${WHEN}. After that the order is cancelled automatically.`;

const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Heroic Raid Carry', category: 'RAID', description: 'One run.',
  plain_description: 'One run', price_eu: 80000, price_us: 80000, price_kr: 80000, price_tw: 80000, is_active: true,
  image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60, options: [], game: null,
};

const ORDER = {
  id: 'order-001', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 80000,
  gold_paid: 0, character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'alliance',
  region: 'eu', customer_id: 'user-001', booster_id: null, advertiser_id: null, service_id: SERVICE.id,
  selected_options: null, notes: null, discord_channel_id: null, created_at: '2026-12-26T18:30:00',
  updated_at: '2026-12-26T18:30:00', completed_at: null, payment_submitted_at: null, payment_rejection_reason: null,
  payment_due_at: DUE, pay_to: { character: 'Bankalt', realm: 'Draenor', region: 'eu', faction: 'alliance' }, roll_ends_at: null, roll_count: 0, assembly_status: null, required_boosters: 1,
};

/** Answer the API as a signed-in customer whose order is `order`. Returns how to send a live message. */
async function open(page: Page, path: string, order: object) {
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const { pathname } = new URL(route.request().url());
    const answers: [string, unknown][] = [
      ['/auth/me', {
        id: 'user-001', discord_id: '123456789', discord_username: 'TestUser', discord_avatar: null, role: 'customer',
        roles: ['customer'], is_guild_member: true,
      }],
      [`/services/${SERVICE.id}`, SERVICE],
      [`/services/${SERVICE.id}/price`, { total_gold: 80000, full_price: 80000, sale_name: null }],
      ['/orders/lookup/WOW-0100', order],
      ['/orders/order-001/submit-payment', { ...order, payment_submitted_at: '2026-12-26T19:00:00', payment_due_at: undefined }],
      ['/orders/order-001/history', []],
      ['/marketing/affiliate/balance', { balance: 0, has_balance: false }],
      ['/customer/characters', []],
    ];
    if (route.request().method() === 'POST' && pathname === '/orders/') answers.unshift(['/orders/', order]);
    const answer = answers.find(([known]) => known === pathname);
    await route.fulfill(answer ? { json: answer[1] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return async (message: object) => {
    await expect.poll(() => socket !== undefined).toBe(true);
    socket!.send(JSON.stringify(message));
  };
}

const lookup = (page: Page, order: object) => open(page, '/lookup?order=WOW-0100', order);
const promise = (page: Page) => page.getByText(/Pay before|cancelled automatically/);
// The API gives neither the character nor the date: nobody receives that gold yet, so no time runs.
const NOBODY = { pay_to: null, payment_due_at: undefined };
const later = (page: Page) => page.getByText('Your time to pay starts when an admin tells you which character receives the gold.');

test('the order page says until when the order can be paid', async ({ page }) => {
  await lookup(page, ORDER);

  await expect(page.getByText('How to Pay:')).toBeVisible();
  await expect(promise(page)).toHaveText(LINE);
  await expect(page.locator(`time[datetime="${DUE}Z"]`)).toHaveText(WHEN);
});

test('it goes away when the customer marks the payment as sent', async ({ page }) => {
  await lookup(page, ORDER);
  await expect(promise(page)).toBeVisible();

  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();

  await expect(page.getByText(/sent the gold\. An admin is checking it\.$/)).toBeVisible();
  await expect(promise(page)).toHaveCount(0);
});

test('a refresh that was on its way does not undo the payment', async ({ page }) => {
  await page.clock.install();
  await lookup(page, ORDER);
  await expect(promise(page)).toBeVisible();
  await page.waitForLoadState('networkidle');

  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('**/orders/lookup/**', async (route) => {
    await held;
    await route.fulfill({ json: { ...ORDER, notes: 'Read before the payment' } });
  });
  const asked = page.waitForRequest('**/orders/lookup/**');
  await page.clock.fastForward(16000);
  await asked;
  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();
  await expect(page.getByText(/sent the gold\. An admin is checking it\.$/)).toBeVisible();

  const answered = page.waitForResponse('**/orders/lookup/**');
  answer();
  await (await answered).finished();
  await page.waitForTimeout(300);

  await expect(page.getByText(/sent the gold\. An admin is checking it\.$/)).toBeVisible();
  await expect(promise(page)).toHaveCount(0);
});

for (const heard of [true, false]) {
  test(`an open page stops asking for gold once the order is cancelled, ${heard ? 'at once' : 'even if the message is lost'}`, async ({ page }) => {
    await page.clock.install();
    const order = { ...ORDER };
    const send = await lookup(page, order);
    await expect(promise(page)).toBeVisible();
    await page.waitForLoadState('networkidle');

    const reason = 'The payment did not arrive in time';
    await page.route('**/orders/order-001/history', (route) => route.fulfill({ json: [{
      id: 'h1', order_id: order.id, transition_type: 'status', from_value: 'pending', to_value: 'cancelled', actor_type: 'system',
      reason, created_at: '2126-12-27T18:31:00',
    }] }));
    order.status = 'cancelled';
    if (heard) await send({ type: 'order_update', data: { id: order.id, order_number: order.order_number, status: 'cancelled' } });
    else await page.clock.fastForward(16000);

    await expect(page.getByText('How to Pay:')).toHaveCount(0);
    await expect(promise(page)).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'I Sent the Gold' })).toHaveCount(0);
    await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
    await expect(page.getByText(`Reason: ${reason}`)).toBeVisible();
  });
}

for (const [name, change, shown] of [
  ['the payment is marked as sent', { payment_submitted_at: '2026-12-26T19:00:00' }, /sent the gold\. An admin/],
  ['the order is partly paid', { gold_paid: 40000 }, 'How to Pay:'],
  ['the order waits for a price', { total_gold: 0, needs_price: true }, /Awaiting Quote/],
  ['the order has no deadline', { payment_due_at: undefined }, 'How to Pay:'],
  ['the payment is confirmed', { status: 'confirmed', gold_paid: 80000 }, 'Payment Confirmed'],
] as const) {
  test(`the order page promises nothing when ${name}`, async ({ page }) => {
    await lookup(page, { ...ORDER, ...change });

    // The steps that are still to come have their name in the page too
    const where = 'status' in change ? page.locator('[aria-current=step]') : page;
    await expect(where.getByText(shown).first()).toBeVisible();
    await expect(promise(page)).toHaveCount(0);
  });
}

async function checkout(page: Page, order: object) {
  await open(page, `/service/${SERVICE.id}`, order);
  await page.getByRole('button', { name: /order now/i }).click();
  await page.getByLabel(/character name/i).fill('Arthas');
  await page.getByLabel(/realm/i).fill('Silvermoon');
  await sayWhere(page);
  await page.getByRole('button', { name: /^order for/i }).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0100');
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
}

test('it says it to who has just ordered too', async ({ page }) => {
  await checkout(page, ORDER);

  await expect(promise(page)).toHaveText(LINE);
});

test('and promises them nothing without a deadline', async ({ page }) => {
  await checkout(page, { ...ORDER, payment_due_at: null });

  await expect(promise(page)).toHaveCount(0);
});

test('without a character to pay, the order page says that no time runs, and then until when', async ({ page }) => {
  let order: object = { ...ORDER, ...NOBODY };
  const send = await lookup(page, order);
  await page.route('**/orders/lookup/**', (route) => route.fulfill({ json: order }));
  await expect(later(page)).toBeVisible();
  await expect(promise(page)).toHaveCount(0);

  order = ORDER; // an admin adds one
  await send({ type: 'order_update', data: { order_id: ORDER.id, order_number: ORDER.order_number } });

  await expect(promise(page)).toHaveText(LINE);
  await expect(later(page)).toHaveCount(0);
});

test('without a character to pay, who has just ordered reads that no time runs', async ({ page }) => {
  await checkout(page, { ...ORDER, ...NOBODY });

  await expect(later(page)).toBeVisible();
  await expect(promise(page)).toHaveCount(0);
});

test('an order that costs nothing says nothing about the time to pay', async ({ page }) => {
  await checkout(page, { ...ORDER, ...NOBODY, total_gold: 0 }); // a sale took the whole price off

  await expect(later(page)).toHaveCount(0);
  await expect(promise(page)).toHaveCount(0);
});

test('nor how to pay it: it says what its ticket in Discord says', async ({ page }) => {
  await checkout(page, { ...ORDER, total_gold: 0 });

  await expect(page.getByText('The total is 0g: there is no gold to trade now. An admin will review your order.')).toBeVisible();
  await expect(page.getByText('0g', { exact: true }).first()).toBeVisible(); // its total
  await expect(page.getByText('Pending', { exact: true }).first()).toBeVisible(); // its status
  await expect(page.getByText(/How to Pay|Amount Due|Verification Code|PAY-ABC123|Whisper|Trade|Pending Payment/)).toHaveCount(0);
});

test('an order with a price still says how to pay it, with its code', async ({ page }) => {
  await checkout(page, ORDER);

  await expect(page.getByText('How to Pay:')).toBeVisible();
  await expect(page.getByText('PAY-ABC123')).toHaveCount(2);
  await expect(page.getByText('Nothing to pay:')).toHaveCount(0);
});

for (const [name, change] of [
  ['paid a part', { ...NOBODY, gold_paid: 40000 }], ['says that they paid', { ...NOBODY, payment_submitted_at: '2026-12-26T19:00:00' }],
  ['has to pay an order without a deadline', { payment_due_at: undefined }],
] as const) {
  test(`whoever ${name} reads nothing about the time`, async ({ page }) => {
    await lookup(page, { ...ORDER, ...change });

    await expect(page.getByText('WOW-0100').first()).toBeVisible();
    await expect(page.getByText(/How to Pay:|sent the gold\. An admin/).first()).toBeVisible();
    await expect(later(page)).toHaveCount(0);
    await expect(promise(page)).toHaveCount(0);
  });
}
