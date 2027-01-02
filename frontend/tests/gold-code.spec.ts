/// <reference path="./node.d.ts" />
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';

/** Whoever says that the gold of a customer arrived reads whose it is and writes the code that came with it, and the gold that
 *  arrives for a cancelled order is written down to give it back. The API is mocked: the rules are in
 *  backend/tests/test_payment_code.py and test_late_gold.py. */

const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true, has_seen_walkthrough: true,
};
const CUSTOMER = { ...ADMIN, id: 'user-1', discord_username: 'Leo', role: 'customer', roles: ['customer'] };
const ORDER = {
  id: 'order-1', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', customer_id: 'user-1', booster_id: null, advertiser_id: null, service_id: 'service-1',
  service_name: 'Mythic+ 10 Carry', status: 'pending', total_gold: 80000, gold_paid: 30000, needs_price: false, paid_with_balance: false, selected_options: null,
  character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'alliance', region: 'eu', notes: null, discord_channel_id: null,
  created_at: '2026-12-26T18:00:00', updated_at: '2026-12-26T18:00:00', completed_at: null, scheduled_for: null, payment_submitted_at: '2026-12-26T19:00:00',
  payment_rejection_reason: null, roll_ends_at: null, assembly_status: null, required_boosters: 1, role_template_override: null, current_step: null, version: 1,
  order_boosters: [], customer: { id: 'user-1', discord_username: 'Leo' }, booster: null, service: null, pay_to: null,
};
const CANCELLED = { ...ORDER, status: 'cancelled', gold_paid: 0, payment_submitted_at: null, refund: null };
const OTHER = 'This is not the code of order WOW-0100: the gold is of another one.';

type Sent = { path: string; body: Record<string, unknown> | null };

/** Opens a page. Returns what it sends. `order` is what the API says of the order: a test can change it. `saved` is what the order is once
 *  the next thing that is sent is saved, and its answer is lost on the way. */
async function open(page: Page, path: string, server: { order: Record<string, unknown>; refuse?: string; status?: number; history?: { list: unknown[] }; saved?: Record<string, unknown> }, user: object = { ...ADMIN, is_owner: true }) {
  const sent: Sent[] = [];
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (route.request().method() === 'POST') {
      sent.push({ path: pathname, body: route.request().postDataJSON() });
      if (server.saved) {
        server.order = server.saved;
        server.saved = undefined;
        return route.abort('connectionreset');
      }
      if (server.refuse) return route.fulfill({ status: server.status ?? 400, json: { detail: server.refuse } });
      return route.fulfill({ json: { ...server.order } });
    }
    const { verification_code: _, ...listed } = server.order;  // the lists have no code
    const known: Record<string, unknown> = {
      '/auth/me': user, '/orders/order-1': server.order, '/orders/order-1/history': server.history?.list ?? [], '/admin/boosters': [],
      '/orders/': { orders: [listed], total: 1, page: 1, page_size: 100 }, '/orders/lookup/WOW-0100': server.order,
    };
    await route.fulfill(known[pathname] ? { json: known[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return sent;
}

const whose = (page: Page) => page.getByRole('group', { name: 'Whose gold it is' });
const code = (page: Page) => page.getByLabel('Code that came with the gold');
const none = (page: Page) => page.getByRole('checkbox', { name: /It came without a code/ });

test('the window says whose the gold is, and asks for its code', async ({ page }) => {
  const sent = await open(page, '/admin/orders/order-1', { order: ORDER });
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  const dialog = page.getByRole('alertdialog');

  for (const said of ['Arthas-Silvermoon', 'Mythic+ 10 Carry', '50,000g', 'PAY-ABC123']) await expect(whose(page)).toContainText(said);
  const confirm = dialog.getByRole('button', { name: 'Confirm Payment' });
  await expect(confirm).toBeDisabled();
  await code(page).fill('   ');
  await expect(confirm).toBeDisabled();

  await code(page).fill(' pay-abc123 ');
  await confirm.click();

  await expect(dialog).toBeHidden();
  expect(sent).toEqual([{ path: '/admin/orders/order-1/confirm-payment', body: { payment_code: 'pay-abc123', left: 50000 } }]);
});

test('the code of another order is refused, and the window stays to write it again', async ({ page }) => {
  const server = { order: ORDER, refuse: OTHER as string | undefined };
  const sent = await open(page, '/admin/orders/order-1', server);
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  await code(page).fill('PAY-0THER0');
  await page.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' }).click();

  await expect(page.getByText(OTHER)).toBeVisible();
  await expect(code(page)).toHaveValue('PAY-0THER0');

  server.refuse = undefined;
  await code(page).fill('PAY-ABC123');
  await page.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' }).click();
  await expect(page.getByRole('alertdialog')).toBeHidden();
  expect(sent).toHaveLength(2);
});

test('gold without a code is confirmed only if the admin says so', async ({ page }) => {
  const sent = await open(page, '/admin/orders/order-1', { order: ORDER });
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  await code(page).fill('half of it');
  await none(page).check();

  await expect(code(page)).toBeDisabled();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' }).click();

  await expect(page.getByRole('alertdialog')).toBeHidden();
  expect(sent[0].body).toEqual({ without_code: true, left: 50000 });
});

test('a price that changed is read before the payment is confirmed, and the code is written again', async ({ page }) => {
  const why = '70,000g is left to pay of this order now, and not 50,000g. Look at it again before you confirm it.';
  const server = { order: ORDER as Record<string, unknown>, refuse: undefined as string | undefined, status: 409 };
  const sent = await open(page, '/admin/orders/order-1', server);
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  await code(page).fill('PAY-ABC123');
  const dialog = page.getByRole('alertdialog'), confirm = dialog.getByRole('button', { name: 'Confirm Payment' });
  server.order = { ...ORDER, total_gold: 100000 };
  server.refuse = why;
  await confirm.click();

  await expect(page.getByText(why)).toBeVisible();
  await expect(whose(page)).toContainText('70,000g');
  await expect(code(page)).toHaveValue('');
  await expect(confirm).toBeDisabled();
  server.refuse = undefined;
  await code(page).fill('PAY-ABC123');
  await confirm.click();

  await expect(dialog).toBeHidden();
  expect(sent.map(({ body }) => body)).toEqual([{ payment_code: 'PAY-ABC123', left: 50000 }, { payment_code: 'PAY-ABC123', left: 70000 }]);
});

test('gold that another admin wrote down meanwhile is read before more is written', async ({ page }) => {
  const why = '20,000g of this order was written down a moment ago. Look at it again before you write more.';
  const server = { order: { ...ORDER, payment_submitted_at: null } as Record<string, unknown>, refuse: undefined as string | undefined, status: 409 };
  const sent = await open(page, '/admin/orders/order-1', server);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.locator('form'), amount = form.locator('input[name="amount"]');
  const write = async () => {
    await form.locator('input[name="character"]').fill('Bank');
    await form.locator('input[name="realm"]').fill('Draenor');
    await code(page).fill('PAY-ABC123');
    await form.getByRole('button', { name: 'Record Payment' }).click();
  };
  await expect(amount).toHaveValue('50000');
  server.order = { ...server.order, gold_paid: 50000 };
  server.refuse = why;
  await write();

  await expect(page.getByText(why)).toBeVisible();
  await expect(amount).toHaveValue('30000');  // what is left now, and nothing of what they had written
  await expect(form.locator('input[name="character"]')).toHaveValue('');
  server.refuse = undefined;
  await write();

  await expect(page.getByText('Payment recorded')).toBeVisible();
  expect(sent.map(({ body }) => [body!.gold_amount, body!.arrived_before])).toEqual([[50000, 30000], [30000, 50000]]);
});

const LOST = 'No answer came, so this gold may be written down already. Look at what there is now before you write more.';

test('nobody reads that a payment failed when its answer was lost, and what is written down is there to see', async ({ page }) => {
  const order = { ...ORDER, payment_submitted_at: null };
  const sent = await open(page, '/admin/orders/order-1', { order, saved: { ...order, gold_paid: 50000 } });
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await expect(whose(page)).toContainText('30,000g');
  const form = page.locator('form');
  await form.locator('input[name="amount"]').fill('20000');
  await form.locator('input[name="character"]').fill('Bank');
  await form.locator('input[name="realm"]').fill('Draenor');
  await code(page).fill('PAY-ABC123');
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(page.getByText(LOST)).toBeVisible();
  await expect(page.getByText('Payment failed')).toHaveCount(0);
  await expect(whose(page)).toContainText('Written down already50,000g');
  await expect(form.locator('input[name="character"]')).toHaveValue('');
  expect(sent).toHaveLength(1);
});

test('the page of the order says it afterwards, and only of that payment', async ({ page }) => {
  // The words of the API, which gives the reasons only to the admins.
  const words = readFileSync('../backend/app/services/payment_confirmation.py', 'utf8').match(/^WITHOUT_CODE = "(.+?)"/m)![1];
  const change = { id: 'h1', transition_type: 'status', from_value: 'pending', to_value: 'confirmed', actor_type: 'admin', actor_id: 'admin-1', is_override: false, created_at: '2026-12-26T20:00:00' };
  const history = { list: [{ ...change, reason: words }] };
  await open(page, '/admin/orders/order-1', { order: { ...ORDER, status: 'confirmed', gold_paid: 80000 }, history });
  const paid = page.getByRole('listitem').filter({ hasText: 'Confirmed' });
  await expect(paid).toContainText(words);

  history.list = [{ ...change, reason: 'Auto-confirmed: fully paid via bot transaction' }];
  await page.reload();
  await expect(paid).toBeVisible();
  await expect(paid).not.toContainText(/code|Auto/);
});

test('a window that is opened again is empty', async ({ page }) => {
  await open(page, '/admin/orders/order-1', { order: ORDER });
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  await none(page).check();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: 'Confirm Payment' }).click();

  await expect(none(page)).not.toBeChecked();
  await expect(page.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' })).toBeDisabled();
});

for (const [name, order] of [
  ['the balance covers', { ...ORDER, total_gold: 0, gold_paid: 0, paid_with_balance: true, payment_submitted_at: null }],
  ['has all of its gold already', { ...ORDER, gold_paid: 80000 }],
] as const) {
  test(`nobody asks for the code of an order that ${name}`, async ({ page }) => {
    const sent = await open(page, '/admin/orders/order-1', { order });
    await page.getByRole('button', { name: 'Confirm Payment' }).click();

    await expect(whose(page)).toHaveCount(0);
    await page.getByRole('alertdialog').getByRole('button', { name: 'Confirm Payment' }).click();
    await expect(page.getByRole('alertdialog')).toBeHidden();
    expect(sent).toEqual([{ path: '/admin/orders/order-1/confirm-payment', body: null }]);
  });
}

test('the payment that is written by hand asks for it too', async ({ page }) => {
  const sent = await open(page, '/admin/orders/order-1', { order: { ...ORDER, payment_submitted_at: null } });
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.locator('form');
  await form.locator('input[name="character"]').fill('Bank');
  await form.locator('input[name="realm"]').fill('Draenor');
  const save = form.getByRole('button', { name: 'Record Payment' });

  for (const said of ['Arthas-Silvermoon', 'Mythic+ 10 Carry', 'PAY-ABC123']) await expect(whose(page)).toContainText(said);
  await expect(save).toBeDisabled();
  await code(page).fill('PAY-ABC123');
  await save.click();

  await expect(page.getByText('Payment recorded')).toBeVisible();
  expect(sent).toEqual([{ path: '/transactions', body: {
    order_id: 'order-1', type: 'payment', gold_amount: 50000, character_received: 'Bank', realm_received: 'Draenor', payment_code: 'PAY-ABC123', arrived_before: 30000,
  } }]);
});

// ------------------------------------------------------------------------------------------- a cancelled order

test('gold that arrives for a cancelled order is written down and then given back', async ({ page }) => {
  const server = { order: CANCELLED as Record<string, unknown> };
  const sent = await open(page, '/admin/orders/order-1', server);
  await expect(page.getByRole('region', { name: 'Order refund' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.getByRole('form', { name: 'Record Payment' });

  await expect(form).toContainText('This order is cancelled, and stays so.');
  await expect(whose(page)).toContainText('PAY-ABC123');
  await form.getByLabel('Gold that arrived').fill('45000');
  await form.getByLabel('Character that received it').fill('Bank');
  await form.getByLabel('Its realm').fill('Draenor');
  await code(page).fill('PAY-ABC123');
  server.order = { ...CANCELLED, gold_paid: 45000, refund: { status: 'pending', amount: 45000, sent_at: null, expires_at: null, confirmed_at: null } };
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(form).toHaveCount(0);
  expect(sent).toEqual([{ path: '/transactions', body: {
    order_id: 'order-1', type: 'payment', gold_amount: 45000, character_received: 'Bank', realm_received: 'Draenor', payment_code: 'PAY-ABC123', arrived_before: 0,
  } }]);
  const refund = page.getByRole('region', { name: 'Order refund' });
  await expect(refund).toContainText('45,000g');
  await expect(refund.getByRole('button', { name: 'Generate Refund Code' })).toBeVisible();
});

for (const answer of ['is lost', 'is an error of the server']) {
  test(`gold for it whose answer ${answer} may be written down already, and the form says how much is`, async ({ page }) => {
    const saved = { ...CANCELLED, gold_paid: 45000, refund: { status: 'pending', amount: 45000, sent_at: null, expires_at: null, confirmed_at: null } };
    const server = { order: CANCELLED as Record<string, unknown>, ...(answer === 'is lost' ? { saved } : { refuse: 'Internal server error', status: 500 }) };
    await open(page, '/admin/orders/order-1', server);
    await page.getByRole('button', { name: 'Record Payment' }).click();
    const form = page.getByRole('form', { name: 'Record Payment' });
    await expect(whose(page)).not.toContainText('Written down already');
    for (const [label, value] of [['Gold that arrived', '45000'], ['Character that received it', 'Bank'], ['Its realm', 'Draenor']]) await form.getByLabel(label).fill(value);
    await code(page).fill('PAY-ABC123');
    if (answer !== 'is lost') server.order = saved;
    await form.getByRole('button', { name: 'Record Payment' }).click();

    await expect(form.getByRole('alert')).toHaveText(LOST);
    await expect(whose(page)).toContainText('Written down already45,000g');
    await expect(form.getByLabel('Gold that arrived')).toHaveValue('');
  });
}

test('what the API refuses is read next to the form', async ({ page }) => {
  await open(page, '/admin/orders/order-1', { order: CANCELLED, refuse: OTHER });
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.getByRole('form', { name: 'Record Payment' });
  for (const [label, value] of [['Gold that arrived', '5'], ['Character that received it', 'Bank'], ['Its realm', 'Draenor']]) await form.getByLabel(label).fill(value);
  await code(page).fill('PAY-0THER0');
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(form.getByRole('alert')).toHaveText(OTHER);
  await expect(form.getByLabel('Gold that arrived')).toHaveValue('5');
});

for (const [name, order, user, shown] of [
  ['while a return waits for its customer', { ...CANCELLED, gold_paid: 5, refund: { status: 'awaiting_confirmation', amount: 5, sent_at: '2026-12-26T19:00:00', expires_at: '2026-12-27T19:00:00', confirmed_at: null } }, { ...ADMIN, is_owner: true }, 0],
  ['for whoever does not manage the payments', CANCELLED, { ...ADMIN, admin_permissions: ['MANAGE_ORDERS'] }, 0],
  ['in an order that goes on', { ...ORDER, status: 'confirmed' }, { ...ADMIN, is_owner: true }, 0],
  ['after a return that ended', { ...CANCELLED, refund: { status: 'refunded', amount: 5, sent_at: '2026-12-26T19:00:00', expires_at: '2026-12-27T19:00:00', confirmed_at: '2026-12-26T20:00:00' } }, { ...ADMIN, is_owner: true }, 1],
] as const) {
  test(`the button of that gold is ${shown ? '' : 'not '}there ${name}`, async ({ page }) => {
    await open(page, '/admin/orders/order-1', { order }, user);
    await expect(page.getByRole('heading', { name: /WOW-0100/ })).toBeVisible();

    await expect(page.getByRole('button', { name: 'Record Payment' })).toHaveCount(shown);
  });
}

/** A return of the gold of a cancelled order, as the API says how it goes. */
const refund = (status: string, amount: number, day = 27) => ({
  ...CANCELLED, gold_paid: status === 'refunded' ? 0 : amount, refund: {
    status, amount, sent_at: status === 'pending' ? null : '2026-12-26T19:00:00',
    expires_at: status === 'pending' ? null : `2026-12-${day}T19:00:00`, confirmed_at: status === 'refunded' ? '2026-12-26T20:00:00' : null,
  },
});

for (const [name, seen] of [['', ['refunded']], [' that it did not see end', []]] as const) {
  test(`the code of a return is not shown for the next one${name}`, async ({ page }) => {
    const server = { order: refund('pending', 45000) as Record<string, unknown> };
    let tell = () => {};
    await open(page, '/admin/orders', server);
    await page.routeWebSocket('**/ws/orders', (socket) => {
      tell = () => socket.send(JSON.stringify({ type: 'order_update', data: { order_id: 'order-1', order_number: 'WOW-0100' } }));
    });
    await page.goto('/admin/orders/order-1');
    let made = 0;
    await page.route('**/orders/order-1/refund/send', async (route) => {
      made += 1;
      server.order = refund('awaiting_confirmation', made === 1 ? 45000 : 5000, 26 + made);
      await route.fulfill({ json: { refund: server.order.refund, code: `REF-00000000000${made}` } });
    });
    const shown = page.getByRole('region', { name: 'Order refund' });
    const give = async () => {
      await shown.getByRole('checkbox').check();
      await shown.getByRole('button', { name: 'Generate Refund Code' }).click();
    };
    /** The order changes somewhere else, and the page reads it when it is told. */
    const changes = async (order: Record<string, unknown>, says: string) => {
      server.order = order;
      await expect(async () => {
        tell();
        await expect(shown).toContainText(says, { timeout: 1000 });
      }).toPass();
    };
    await give();
    await expect(shown).toContainText('REF-000000000001');
    await expect(shown).toContainText('Awaiting Confirmation');

    for (const status of seen) await changes(refund(status, 45000), 'Refunded');
    await changes(refund('pending', 5000), 'I returned 5,000g');

    await expect(shown).not.toContainText('REF-');
    await give();
    await expect(shown).toContainText('REF-000000000002');
  });
}

test('the open page of its customer says that the gold comes back', async ({ page }) => {
  const server = { order: CANCELLED as Record<string, unknown> };
  let tell = () => {};
  await open(page, '/lookup', server, CUSTOMER);
  await page.routeWebSocket('**/ws/orders', (socket) => {
    tell = () => socket.send(JSON.stringify({ type: 'order_update', data: { order_id: 'order-1', order_number: 'WOW-0100' } }));
  });
  await page.goto('/lookup?order=WOW-0100');
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Order refund' })).toHaveCount(0);

  // More gold can arrive when it was all given back. The connection can open again while the page loads: it is told until it
  // has heard it.
  for (const [order, says] of [[refund('pending', 45000), '45,000g'], [refund('refunded', 45000), 'You got 45,000g back'], [refund('pending', 5000), '5,000g']] as const) {
    server.order = order;
    await expect(async () => {
      tell();
      await expect(page.getByRole('main')).toContainText(says, { timeout: 1000 });
    }).toPass();
  }
  await expect(page.getByRole('region', { name: 'Order refund' })).toContainText('Pending Refund');
});

// ----------------------------------------------------------------------------- an order without a ticket in Discord

for (const [name, order, withTicket, without] of [
  [
    'waits for a character', { ...ORDER, gold_paid: 0, payment_submitted_at: null },
    'Wait for an admin in your Discord ticket: they will tell you which character receives the gold',
    'Wait for an admin to write to you in Discord: they will tell you which character receives the gold',
  ],
  [
    'waits for its price', { ...ORDER, gold_paid: 0, total_gold: 0, needs_price: true, payment_submitted_at: null },
    'and provide a price quote in your Discord ticket. Please check your ticket channel.', 'and write to you in Discord with its price.',
  ],
] as const) {
  test(`the page of an order that ${name} sends to its ticket only if there is one`, async ({ page }) => {
    const server = { order: { ...order, discord_channel_id: '777' } as Record<string, unknown> };
    await open(page, '/lookup?order=WOW-0100', server, CUSTOMER);
    await expect(page.getByText(withTicket)).toBeVisible();

    server.order = order;
    await page.reload();
    await expect(page.getByText(without)).toBeVisible();
    await expect(page.getByText(/your Discord ticket|your ticket channel/)).toHaveCount(0);
  });
}

for (const [name, channel, says] of [
  ['with its ticket', '777', 'Dispute opened'],
  ['without its ticket', null, 'Dispute opened. Its Discord ticket could not be opened, so an admin will write to you'],
] as const) {
  test(`whoever opens a dispute ${name} reads it`, async ({ page }) => {
    // The mock answers with the order, which has the channel too
    const sent = await open(page, '/disputes?order=order-1', { order: { ...ORDER, status: 'in_progress', discord_channel_id: channel } }, CUSTOMER);
    const form = page.locator('form').filter({ hasText: 'Submit Dispute' });
    await form.getByRole('combobox').last().selectOption('timing');
    await form.locator('input[type="text"]').first().fill('It is late');
    await form.locator('textarea').fill('Nobody has started and it was for yesterday');
    await form.getByRole('button', { name: 'Submit Dispute' }).click();

    await expect(page.getByText(says, { exact: true })).toBeVisible();
    expect(sent.map((one) => one.path)).toEqual(['/operations/disputes']);
  });
}

// ------------------------------------------------------------------------------------------- the order of the admin who looks at it

/** The words of the API, which refuses all of it (backend/tests/test_gold_of_ones_own_order.py), and says it with the order. */
const wordsOf = (name: string) => readFileSync('../backend/app/permissions.py', 'utf8').match(new RegExp(`^${name} = "(.+?)"`, 'm'))![1];
const ANOTHER = wordsOf('GOLD_OF_YOUR_OWN'), OF_WHAT_THEY_DO = wordsOf('GOLD_OF_WHAT_YOU_DO');
const BUYER = { ...ADMIN, admin_permissions: ['MANAGE_ORDERS', 'MANAGE_PAYMENTS'] };
const GOLD_BUTTONS = /Confirm Payment|Reject Payment|Record Payment|Generate Refund Code|Renew Code/;

for (const [name, order] of [
  ['waits for its payment', { ...ORDER, payment_submitted_at: null }], ['says that it was sent', ORDER], ['is cancelled', CANCELLED],
  ['has gold to give back', refund('pending', 45000)], ['waits for the receipt of its gold', refund('expired', 45000)],
] as const) {
  for (const [which, says] of [['customer_id', ANOTHER], ['advertiser_id', ANOTHER], ['booster_id', OF_WHAT_THEY_DO]]) {
    test(`an order of theirs that ${name} leaves its gold to another admin (${which})`, async ({ page }) => {
      await open(page, '/admin/orders/order-1', { order: { ...order, [which]: ADMIN.id, another_writes: says } }, BUYER);

      await expect(page.getByText(says)).toBeVisible();
      await expect(page.getByRole('button', { name: GOLD_BUTTONS })).toHaveCount(0);
    });
  }
}

for (const status of ['in_progress', 'completed']) {
  test(`one that is ${status} has nothing left to write down`, async ({ page }) => {
    await open(page, '/admin/orders/order-1', { order: { ...ORDER, status, gold_paid: 80000, customer_id: ADMIN.id, another_writes: ANOTHER } }, BUYER);
    await expect(page.getByText('Gold Paid')).toBeVisible();
    await expect(page.getByText(ANOTHER)).toHaveCount(0);
  });
}

test('nor is their order confirmed without its gold', async ({ page }) => {
  const server = { order: { ...ORDER, customer_id: ADMIN.id, another_writes: ANOTHER } as Record<string, unknown> };
  await open(page, '/admin/orders/order-1', server, BUYER);
  const statuses = page.getByLabel('New Status').getByRole('option');
  await page.getByRole('button', { name: 'Change Status' }).click();
  await expect(statuses.filter({ hasText: 'Cancelled' })).toBeAttached();
  await expect(statuses.filter({ hasText: 'Confirmed' })).toHaveCount(0);

  server.order = { ...ORDER, customer_id: ADMIN.id, another_writes: ANOTHER, gold_paid: 80000 };  // another admin wrote it down
  await page.reload();
  await page.getByRole('button', { name: 'Change Status' }).click();
  await expect(statuses.filter({ hasText: 'Confirmed' })).toBeAttached();
});

const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', seat: 'VIP', item: null, start_at: '2027-01-05T20:00:00', cancel_until: '2126-01-04T20:00:00', returned: 0, return_why: null,
};
const PLAYED = { ...ORDER, status: 'in_progress', gold_paid: 80000, booster_id: 'booster-1', payment_submitted_at: null };
for (const [name, order, whom, cancels] of [
  ['that has begun', PLAYED, BUYER, false], ['that has begun, for the owner', PLAYED, { ...ADMIN, is_owner: true }, true],
  ['that is confirmed', { ...PLAYED, status: 'confirmed' }, BUYER, true],
  ['of a seat until its limit', { ...PLAYED, status: 'confirmed', booster_id: null, seat: SEAT }, BUYER, true],
  ['of a seat after its limit', { ...PLAYED, status: 'confirmed', booster_id: null, seat: { ...SEAT, cancel_until: '2026-12-26T18:00:00' } }, BUYER, false],
] as const) {
  test(`an order of theirs ${name} is ${cancels ? 'theirs' : 'for another admin'} to cancel`, async ({ page }) => {
    await open(page, '/admin/orders/order-1', { order: { ...order, customer_id: ADMIN.id } }, whom);
    await page.getByRole('button', { name: 'Change Status' }).click();
    const statuses = page.getByLabel('New Status').getByRole('option');
    await expect(statuses.first()).toBeAttached();

    await expect(page.getByRole('button', { name: 'Cancel Order' })).toHaveCount(cancels ? 1 : 0);
    await expect(statuses.filter({ hasText: 'Cancelled' })).toHaveCount(cancels ? 1 : 0);
    await expect(page.getByText('It is your own order: another admin, or the owner, cancels it now.')).toHaveCount(cancels ? 0 : 1);
  });
}

test('whoever does an order cancels it as any other, and the owner writes its gold down too', async ({ page }) => {
  await open(page, '/admin/orders/order-1', { order: { ...PLAYED, booster_id: ADMIN.id, another_writes: OF_WHAT_THEY_DO } }, BUYER);
  await expect(page.getByRole('button', { name: 'Cancel Order' })).toBeVisible();

  await page.unrouteAll();
  await open(page, '/admin/orders/order-1', { order: { ...ORDER, booster_id: ADMIN.id, another_writes: null } });
  await expect(page.getByRole('button', { name: 'Confirm Payment' })).toBeVisible();
});

test('the owner does it, and so does whoever has an order that a balance covers', async ({ page }) => {
  await open(page, '/admin/orders/order-1', { order: { ...ORDER, customer_id: ADMIN.id } });
  await expect(page.getByRole('button', { name: 'Confirm Payment' })).toBeVisible();
  await expect(page.getByText(ANOTHER)).toHaveCount(0);

  await page.unrouteAll();
  const covered = { ...ORDER, customer_id: ADMIN.id, another_writes: ANOTHER, total_gold: 0, gold_paid: 0, paid_with_balance: true, payment_submitted_at: null };
  await open(page, '/admin/orders/order-1', { order: covered }, BUYER);
  await expect(page.getByRole('button', { name: 'Confirm Payment' })).toBeVisible();
  await expect(page.getByText(ANOTHER)).toHaveCount(0);
});

test('an order that starts paid is not made for oneself', async ({ page }) => {
  const discordId = '900000000000000801';
  await open(page, '/admin/orders', { order: ORDER }, { ...BUYER, discord_id: discordId });
  await page.getByRole('button', { name: 'Create Order' }).click();
  const panel = page.getByRole('dialog'), customer = panel.getByPlaceholder('e.g., 123456789012345678');

  await customer.fill(discordId);
  await expect(panel.getByText(ANOTHER)).toBeVisible();
  await expect(panel.getByRole('button', { name: 'Create Order' })).toBeDisabled();
  await customer.fill('900000000000000802');
  await expect(panel.getByText(ANOTHER)).toHaveCount(0);
});
