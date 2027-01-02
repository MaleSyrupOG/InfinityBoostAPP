/// <reference path="./node.d.ts" />
import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LONG, manyOfEach, nothingYet, order, payout } from './panel-lists-data';
import { BUYER, ORDER, SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** An order has one place to act on it, its page, and the pages of the gold say first what has to be done now. Who only manages the payments gives
 *  back the gold of the customers from Transactions. The API is mocked: its rules are in backend/tests/test_transactions_page.py. */

const main = (page: Page) => page.getByRole('main');
const rows = (page: Page) => main(page).locator('tbody').getByRole('row');
/** The row with these words: a table has empty ones while it is read, and the first of them opens nothing. */
const rowWith = (page: Page, says: string) => rows(page).filter({ hasText: says });
const go = (page: Page, path: string, more: object = {}, user: object = ADMIN) => open(page, path, { user, answers: { ...manyOfEach().answers, ...more } });
const CLERK = { ...ADMIN, id: 'clerk-1', discord_username: 'Clerk', admin_permissions: ['MANAGE_PAYMENTS'] };
/** The blocks of a page from top to bottom, by their headings and their tabs. */
const blocks = (page: Page) => main(page).locator('h2, [role=tablist]').evaluateAll((all) => all.map((one) => one.getAttribute('aria-label') ?? one.textContent));

const place = (name: string, more: object = {}) => ({
  id: `place-${name}`, booster_id: `b-${name}`, role: 'member', plays: null, status: 'active', payment_status: 'unpaid', payout_amount: 32500, booster_discord_username: name, booster_discord_avatar: null, ...more,
});
const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Raid', start_at: '2126-12-30T20:00:00', cancel_until: '2126-12-29T20:00:00', seat: 'VIP', item: null, returned: 0, return_why: '',
};
const withOne = (one: ReturnType<typeof order>, more: object = {}) => ({
  'GET /orders/': { orders: [one], total: 1, page: 1, page_size: 25 }, [`/orders/${one.id}`]: one, [`/orders/${one.id}/history`]: [], [`/orders/${one.id}/screenshots`]: [], ...more,
});

// ------------------------------------------------------------------------------------- the panel is to look

const LOOKS: [string, object, (string | RegExp)[]][] = [
  ['waits for its payment', { status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T18:30:00' }, ['Pending', 'Payment to Check', /Remaining\s*50,000g/, /Booster\s*Unassigned/]],
  ['is being done', { status: 'in_progress', current_step: 'in_progress', booster_id: 'b-Bea', booster_discord_username: 'Bea' }, ['In Progress', /Gold Paid\s*50,000g/, 'Bea']],
  ['is of a team', { status: 'rolling', required_boosters: 3, assembly_status: 'assembling', order_boosters: [place('Bea', { role: 'lead' }), place(LONG)] }, ['Rolling', '2/3 boosters', LONG]],
  ['is cancelled, and its gold goes back', { status: 'cancelled', refund: { status: 'pending', amount: 50000 } }, ['Cancelled', 'Pending Refund', /Net Gold Paid\s*50,000g/]],
  ['is with its advertiser', { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: { state: 'to_hand_over', left: 40000, kept: 0 } }, ['50,000g, to Bruno', /Left to Hand Over\s*40,000g/]],
  ['is a seat of a run', { status: 'confirmed', seat: SEAT }, ['VIP', 'See RUN-12']],
];
for (const [name, values, says] of LOOKS) {
  test(`the panel of an order says who, what, how it is, the gold and who does it, and does nothing: one that ${name}`, async ({ page }) => {
    const one = order(1, { customer_discord_username: LONG, service_name: 'Mythic+ 10', ...values });
    await go(page, '/admin/orders', withOne(one));
    await rowWith(page, 'WOW-0001').click();
    const panel = page.getByRole('dialog', { name: 'Order WOW-0001' });

    for (const what of [LONG, 'Mythic+ 10', 'Árthás-Argent Dawn', 'EU Alliance', /Total\s*50,000g/, ...says]) await expect(panel).toContainText(what);
    await expect(panel.getByRole('button')).toHaveCount(1);  // to close it
    await expect(panel.locator('input, textarea, select, form')).toHaveCount(0);
    await expect(panel.getByRole('link', { name: 'Open Order' })).toHaveAttribute('href', `/admin/orders/${one.id}`);
  });
}

test('the panel says how the order is now, also when it leaves the list', async ({ page }) => {
  let now: any = order(1, { status: 'pending', gold_paid: 0 });
  const { tells } = await go(page, '/admin/orders?status=pending', {
    ...withOne(now), 'GET /orders/': () => ({ json: { orders: now.status === 'pending' ? [now] : [], total: now.status === 'pending' ? 1 : 0, page: 1, page_size: 25 } }), [`/orders/${now.id}`]: () => ({ json: now }),
  });
  await rowWith(page, 'WOW-0001').click();
  const panel = page.getByRole('dialog', { name: 'Order WOW-0001' });
  await expect(panel).toContainText('Pending');

  now = { ...now, status: 'confirmed', gold_paid: 50000 };
  await tells('order_update', { order_id: now.id, order_number: now.order_number, status: 'confirmed' });

  await expect(panel.getByText('Confirmed', { exact: true })).toBeVisible();
  await expect(panel).not.toContainText('Remaining');
  await expect(rows(page)).toHaveCount(0);
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`coming back from the page of an order, the list is where it was, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await go(page, '/admin/orders?size=50');
    const list = main(page), third = list.getByText('WOW-0091', { exact: true }).first();

    for (const back of [() => page.goBack(), () => page.getByRole('link', { name: '← All Orders' }).click()]) {
      await third.scrollIntoViewIfNeeded();
      const before = await list.evaluate((one) => Math.round(one.scrollTop));
      expect(before).toBeGreaterThan(300);
      await third.click();
      await page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();
      await expect(page).toHaveURL(/\/admin\/orders\/00000000/);
      await isOnTheScreen(page.getByRole('link', { name: '← All Orders' }));  // it begins at its top
      await back();
      await expect(page).toHaveURL('/admin/orders?size=50');
      await expect.poll(() => list.evaluate((one) => Math.round(one.scrollTop))).toBe(before);
      await expect(third).toBeInViewport();
      await expect(page.getByRole('dialog')).toHaveCount(0);
    }
    // From the menu it begins at the top
    if (size === 'a laptop') {
      await page.getByRole('link', { name: 'Reviews' }).click();
      await expect(page.getByRole('heading', { name: 'Reviews', level: 1 })).toBeVisible();  // before that, the list was never left
      await page.getByRole('link', { name: /All Orders/ }).click();
      await expect(rows(page)).toHaveCount(25);
      expect(await list.evaluate((one) => one.scrollTop)).toBe(0);
    }
  });
}

// ------------------------------------------------------------------------------------- the page has everything

test('the page of an order says who the customer is, and its booster once', async ({ page }) => {
  const one = order(1, { status: 'in_progress', customer_discord_username: LONG, booster_id: 'b-Bea', booster_discord_username: 'Bea', order_boosters: [place('Bea', { role: 'lead' })] });
  await go(page, `/admin/orders/${one.id}`, withOne(one));

  await expect(main(page)).toContainText(`Customer${LONG}`);
  await expect(main(page).getByText('Bea', { exact: true })).toHaveCount(1);
  await expect(main(page).getByText('Booster', { exact: true })).toHaveCount(1);
  expect(await fitsTheScreen(page)).toBe(true);

  const nobody = order(2, { status: 'confirmed' });
  await go(page, `/admin/orders/${nobody.id}`, withOne(nobody));
  await expect(main(page)).toContainText('BoosterUnassigned');
});

const change = (from_value: string | null, to_value: string, hour: string) => ({
  id: hour, order_id: 'o', transition_type: 'status', from_value, to_value, actor_type: 'admin', reason: null, created_at: `2026-12-26T${hour}`,
});

test('each thing of an order has one name and one hour', async ({ page }) => {
  const one = order(1, { status: 'completed', completed_at: '2026-12-26T19:00:01', created_at: '2026-12-26T10:00:00' });
  // It went back to wait for its payment, and was confirmed again
  const history = [
    change('pending', 'confirmed', '16:14:00'), change('confirmed', 'pending', '16:14:30'), change('pending', 'confirmed', '16:45:00'), change('confirmed', 'in_progress', '17:00:00'),
    change('in_progress', 'completed', '19:00:00'),
  ];
  await go(page, `/admin/orders/${one.id}`, withOne(one, { [`/orders/${one.id}/history`]: history }));
  const progress = main(page).getByRole('list').first();

  await expect(progress.getByRole('listitem').filter({ hasText: 'Confirmed' }).locator('time')).toHaveAttribute('datetime', '2026-12-26T16:45:00Z');
  await expect(progress.getByRole('listitem').filter({ hasText: 'Completed' }).locator('time')).toHaveCount(1);
  await expect(main(page).getByText('Completed', { exact: true })).toHaveCount(2);  // how it is, and when: not again in its details

  const waits = order(2, { status: 'pending', gold_paid: 0 });
  await go(page, `/admin/orders/${waits.id}`, withOne(waits));
  await expect(page.getByRole('button', { name: 'Cancel Order', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await expect(page.locator('#order-form').getByRole('button', { name: 'Record Payment' })).toBeVisible();
  await expect(page.locator('#order-form').getByRole('button', { name: 'Confirm Payment' })).toHaveCount(0);
});

// The roll ends in confirmed too, and so does a team that has to be built again. An order that an admin created already paid was never pending
for (const [name, first, from] of [['was paid', [change(null, 'pending', '16:00:00'), change('pending', 'confirmed', '16:14:00')], '16:14:00'], ['was created already paid', [change(null, 'confirmed', '16:14:00')], '16:14:00']] as const) {
  test(`the hour of the payment is not the one of the roll, for an order that ${name}`, async ({ page }) => {
    const history = [
      ...first, change('confirmed', 'rolling', '16:15:00'), change('rolling', 'confirmed', '16:20:00'), change('confirmed', 'in_progress', '16:30:00'), change('in_progress', 'confirmed', '17:00:00'),
      change('confirmed', 'rolling', '17:05:00'), change('rolling', 'confirmed', '17:10:00'),
    ];
    const one = order(1, { status: 'confirmed', required_boosters: 3 }), theirs = { ...ORDER, status: 'confirmed', gold_paid: 80000, required_boosters: 3 };
    const says = async (paid: string, rolls: string) => {
      await expect(page.getByRole('listitem').filter({ hasText: paid }).locator('time')).toHaveAttribute('datetime', `2026-12-26T${from}Z`);
      await expect(page.getByRole('listitem').filter({ hasText: rolls }).locator('time')).toHaveAttribute('datetime', '2026-12-26T17:05:00Z');
    };

    await go(page, `/admin/orders/${one.id}`, withOne(one, { [`/orders/${one.id}/history`]: history }));
    await says('Confirmed', 'Rolling');
    await open(page, `/lookup?order=${ORDER.order_number}`, { user: BUYER, answers: { [`/orders/lookup/${ORDER.order_number}`]: theirs, [`/orders/${ORDER.id}/history`]: history } });
    await says('Payment Confirmed', 'Finding Booster');
  });
}

test('what arrived of a payment that its customer marked as sent is written down on the page', async ({ page }) => {
  let now: any = order(1, { status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T18:30:00' });
  const { asked } = await go(page, `/admin/orders/${now.id}`, {
    ...withOne(now), [`/orders/${now.id}`]: () => ({ json: now }),
    'POST /transactions': () => { now = { ...now, gold_paid: 20000, payment_submitted_at: null, version: 2 }; return { json: {} }; },
  });
  const button = (name: string) => main(page).getByRole('button', { name, exact: true }), form = page.locator('#order-form');
  for (const name of ['Confirm Payment', 'Reject Payment']) await expect(button(name)).toBeVisible();

  await button('Record Payment').click();
  await form.locator('[name=amount]').fill('20000');
  await form.locator('[name=character]').fill('Bankalt');
  await form.locator('[name=realm]').fill('Draenor');
  await form.getByPlaceholder(/PAY-/).fill('PAY-ABC123XY');
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(main(page)).toContainText(/Gold Paid\s*20,000g/);
  await expect(main(page)).toContainText(/Remaining\s*30,000g/);
  expect(asked.find(({ method, path }) => method === 'POST' && path === '/transactions')!.body).toMatchObject({ order_id: now.id, gold_amount: 20000, character_received: 'Bankalt', payment_code: 'PAY-ABC123XY' });
  for (const name of ['Confirm Payment', 'Reject Payment']) await expect(button(name)).toHaveCount(0);
  await expect(button('Record Payment')).toBeVisible();  // for the rest
});

// ------------------------------------------------------------------------------------- the payouts

test('Booster Payouts begins with what has to be paid now, and has three tabs to look', async ({ page }) => {
  await go(page, '/admin/payments/booster', { '/admin/booster-earnings': {
    booster_totals: [{ booster_id: 'b-1', booster_name: LONG, booster_avatar: null, total_earnings: 5, total_paid: 0, total_unpaid: 5, pending_payout: 0, order_count: 1, unpaid_order_ids: [] }],
    orders: [{ order_id: 'o-9', order_booster_id: 'ob-9', order_number: 'WOW-0009', status: 'completed', service_name: 'Mythic+ 10', booster_id: 'b-1', booster_name: LONG, booster_avatar: null, gold_paid: 9, booster_earnings: 5, paid_out: 0, unpaid: 5, payment_status: 'unpaid', required_boosters: 1, created_at: '2026-12-26T10:00:00', completed_at: null }],
  } });
  await expect.poll(() => blocks(page)).toEqual(['Payout Queue', 'Active Payouts', 'What to look at']);
  const tab = (name: string) => page.getByRole('tab', { name }), panel = page.getByRole('tabpanel');

  await expect(tab('By Booster')).toHaveAttribute('aria-selected', 'true');
  await expect(panel).toContainText('Unpaid5g');
  await tab('By Order').click();
  await expect(page).toHaveURL('/admin/payments/booster?tab=orders');
  await expect(panel.getByText('WOW-0009')).toBeVisible();
  await expect(panel.getByText('Unpaid5g')).toHaveCount(0);
  await tab('History').focus();  // and with the keyboard
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL('/admin/payments/booster?tab=history');
  await expect(page.getByText('These are the last 50 of 132')).toBeVisible();
  await page.reload();
  await expect(tab('History')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('These are the last 50 of 132')).toBeVisible();
  await tab('By Booster').click();
  await expect(page).toHaveURL('/admin/payments/booster');
});

const SENT = payout(3, { status: 'expired', confirmed_at: null, advertiser_name: 'Eva', amount: 1_250_000 });
const PREPARED = payout(2, { status: 'pending', sent_at: null, confirmed_at: null, advertiser_id: 'a-1' });
const open_ = (...payments: object[]) => ({ '/advertiser-payments/open': { payments, total: payments.length } });

test('Advertiser Payouts has the same order, and what was sent is in Active Payouts and not in the queue', async ({ page }) => {
  await go(page, '/admin/payments/advertiser', open_(PREPARED, SENT));
  await expect.poll(() => blocks(page)).toEqual(['Payout Queue', 'Active Payouts', 'Gold With Advertisers', 'What to look at']);
  const queue = page.getByRole('list', { name: 'Payout Queue' }), active = page.getByRole('region', { name: 'Active Payouts' });

  await expect(queue).not.toContainText('Eva');
  await expect(queue.getByRole('listitem').filter({ hasText: 'Bruno' })).toContainText('A payout of 20,000g is started and not sent: it is in Active Payouts.');
  await expect(active).toContainText(/Eva\s*Expired\s*1,250,000g/);
  await expect(active.getByRole('button', { name: 'Manage' })).toHaveCount(2);

  // The history has its own filter, which changes nothing of the above. The earnings have none: they are of always
  const figures = main(page).locator('.grid').first(), before = await figures.textContent();
  await expect(page.getByRole('tabpanel').getByRole('button', { name: 'All Time' })).toHaveCount(0);
  await page.getByRole('tab', { name: 'History' }).click();
  await expect(page).toHaveURL('/admin/payments/advertiser?tab=history');
  await page.getByRole('tabpanel').getByRole('button', { name: 'Last 7 Days' }).click();
  await expect(page.getByRole('tabpanel').getByText('No results match your filters')).toBeVisible();  // there are, but not of these days
  expect(await figures.textContent()).toBe(before);
  await expect(active.getByRole('button', { name: 'Manage' })).toHaveCount(2);
});

test('a payout of an advertiser that was sent and whose code ran out gets another one, however old it is', async ({ page }) => {
  let one: any = SENT;
  const { asked } = await go(page, '/admin/payments/advertiser', {
    '/advertiser-payments/open': () => ({ json: { payments: [one], total: 1 } }), '/advertiser-payments': { payments: [], total: 0 },
    [`POST /advertiser-payments/${SENT.id}/renew-code`]: () => { one = { ...one, status: 'awaiting_confirmation' }; return { json: { payment_code: 'PAY-NEWCODE1', expires_at: '2126-12-31T10:00:00' } }; },
  });
  await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click();
  const panel = page.getByRole('dialog', { name: 'Payout Detail' });
  await expect(panel).toContainText('Do not send gold again');
  await expect(panel.getByRole('button', { name: 'Mark as Sent' })).toHaveCount(0);

  await panel.getByRole('button', { name: 'Renew Code' }).click();

  await expect(panel.getByText('PAY-NEWCODE1')).toBeVisible();
  await expect(panel).toContainText('Awaiting Confirmation');
  await expect(panel.getByRole('button', { name: 'Renew Code' })).toHaveCount(0);
  expect(asked.filter(({ method }) => method === 'POST').map(({ path }) => path)).toEqual([`/advertiser-payments/${SENT.id}/renew-code`]);
});

test('only who started a payout has its code, as for the boosters', async ({ page }) => {
  await go(page, '/admin/payments/advertiser', open_({ ...SENT, admin_id: 'admin-2', admin_name: LONG }, { ...PREPARED, admin_id: 'admin-2', admin_name: LONG }));
  const active = page.getByRole('region', { name: 'Active Payouts' }), panel = page.getByRole('dialog', { name: 'Payout Detail' });

  await active.getByRole('listitem').filter({ hasText: 'Eva' }).getByRole('button', { name: 'Manage' }).click();
  await expect(panel).toContainText(`${LONG} can make another one.`);
  for (const name of ['Renew Code', 'View Code']) await expect(panel.getByRole('button', { name })).toHaveCount(0);
  await expect(panel.getByRole('button', { name: 'Cancel Payout' })).toBeVisible();  // if its gold never arrived, anybody of the payments can
  await panel.getByRole('button', { name: 'Close', exact: true }).click();
  await active.getByRole('listitem').filter({ hasText: 'Bruno' }).getByRole('button', { name: 'Manage' }).click();
  await expect(panel.getByRole('button', { name: 'View Code' })).toHaveCount(0);
  await expect(panel.getByRole('button', { name: 'Mark as Sent' })).toBeVisible();
});

test('the notice of a hand-over opens the page where it is written down', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await go(page, '/admin/payments/advertiser#gold-with-advertisers', open_(PREPARED, SENT));

  await isOnTheScreen(page.getByRole('heading', { name: 'Gold With Advertisers' }));
});

// ------------------------------------------------------------------------------------- the transactions

const FIGURES = {
  total_payments_received: 900000, total_refunds: 40000, total_payouts: 500000, total_advertiser_payouts: 60000, net_gold: 300000, pending_refunds: 0, top_receiving_characters: [],
};
const line = (n: number, type: string, type_name: string, received_by: string, more: object = {}) => ({
  id: `t-${n}`, order_id: 'o-1', order_number: 'WOW-0001', type, type_name, received_by, received_with: null, gold_amount: 5000 * n, paid_by_discord_id: null, paid_by_character: null, paid_by_realm: null,
  character_received: 'Bankalt', realm_received: 'Draenor', payment_method: 'trade', confirmed_by_discord_id: null, confirmed_by_discord_username: 'Boss', confirmed_at: '2026-12-26T10:00:00', notes: null,
  created_at: '2026-12-26T10:00:00', service_name: 'Mythic+ 10', ...more,
});
const LINES = [
  line(1, 'payment', 'Payment', 'Bankalt-Draenor'), line(2, 'refund', 'Refund', LONG, { received_with: 'Árthás-Argent Dawn' }), line(3, 'payout', 'Booster Payout', 'Bea', { character_received: 'Booster Payout', realm_received: 'N/A' }),
  line(4, 'advertiser_payout', 'Advertiser Payout', 'Bruno', { order_id: null, order_number: null, realm_received: 'N/A' }), line(5, 'commission_kept', 'Commission Kept', 'Bruno', { realm_received: 'N/A' }),
  line(6, 'paid_back', 'Paid Back', 'The platform, from Bruno', { gold_amount: -5000, realm_received: 'N/A' }),
];

test('Transactions has five figures, and each row says in words what it is and who received it', async ({ page }) => {
  const list = (figures: object) => ({ '/transactions/stats/summary': figures, '/transactions': { transactions: LINES, total: 6, page: 1, page_size: 25 } });
  await go(page, '/admin/payments/transactions', list(FIGURES));
  const figures = page.getByRole('group', { name: 'The gold of the platform' });

  await expect(figures.locator(':scope > * > *')).toHaveText([/Payments Received\s*900,000g/, /Refunds\s*40,000g/, /Booster Payouts\s*500,000g/, /Advertiser Payouts\s*60,000g/, /^Net Gold\s*300,000gIncludes unfinished orders/]);
  for (const [n, says] of [[1, ['Refund', LONG, 'Árthás-Argent Dawn']], [2, ['Booster Payout', 'Bea']], [3, ['Advertiser Payout', 'Bruno']], [4, ['Commission Kept', 'Bruno']], [5, ['Paid Back', 'The platform, from Bruno', '-5,000g']]] as const) {
    for (const what of says) await expect(rows(page).nth(n)).toContainText(what);
  }
  await expect(main(page)).not.toContainText('N/A');

  await rows(page).nth(2).click();
  const panel = page.getByRole('dialog', { name: 'Transaction Detail' });
  await expect(panel).toContainText(/Received By\s*Bea/);
  await expect(panel).not.toContainText('N/A');
  await panel.getByRole('button', { name: 'Close panel' }).click();
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  const file = readFileSync(await (await download).path(), 'utf8').split('\r\n');
  expect(file[3]).toContain('Booster Payout,15000,Bea,');
  expect(file[2]).toContain(`Refund,10000,${LONG} (Árthás-Argent Dawn),`);

  // What is of the customers is still in the net gold, so it is said under it
  await go(page, '/admin/payments/transactions', list({ ...FIGURES, pending_refunds: 12000 }));
  await expect(figures.locator(':scope > * > *').nth(4)).toContainText('12,000g of it goes back to customers');
});

// ------------------------------------------------------------------------------------- the refunds

const refund = (n: number, how: string, more: object = {}) => ({
  id: `o-${n}`, order_number: `WOW-010${n}`, status: 'cancelled', service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', customer: n === 1 ? LONG : `Buyer ${n}`,
  customer_id: `c-${n}`, advertiser_id: null, advertiser: null, gold: 10000 * n, since: `2026-12-2${n}T10:00:00`, how, refund: how === 'receipt' ? { status: 'pending', amount: 10000 * n, sent_at: null, expires_at: null, confirmed_at: null } : null,
  gold_to_give: how === 'by_hand' ? 10000 * n : 0, gold_paid: 50000, seat: null, ...more,
});
const block = (page: Page) => page.getByRole('region', { name: 'Refunds to Send' });
const rowOf = (page: Page, number: string) => block(page).getByRole('listitem').filter({ hasText: number });

test('who only manages the payments gives the gold back from the list, and gets the code of its receipt', async ({ page }) => {
  let all: any[] = [refund(1, 'receipt'), refund(2, 'receipt'), refund(3, 'by_hand', { status: 'completed' })];
  const { asked } = await go(page, '/admin/payments/transactions', {
    '/admin/refunds': () => ({ json: { refunds: all } }),
    'POST /orders/o-1/refund/send': () => {
      const sent = { status: 'awaiting_confirmation', amount: 10000, sent_at: '2026-12-30T10:00:00', expires_at: '2126-12-31T10:00:00', confirmed_at: null };
      all = [{ ...all[0], refund: sent }, ...all.slice(1)];
      return { json: { refund: sent, code: 'REF-ABCDEF123456' } };
    },
    'POST /transactions': ({ gold_amount }: { gold_amount: number }) => {
      const left = all[2].gold - gold_amount;
      all = left ? [...all.slice(0, 2), { ...all[2], gold: left, gold_to_give: left, gold_paid: all[2].gold_paid - gold_amount }] : all.slice(0, 2);
      return { json: {} };
    },
  }, CLERK);
  const first = rowOf(page, 'WOW-0101'), third = rowOf(page, 'WOW-0103');

  for (const what of [LONG, '10,000g', 'Árthás-Argent Dawn (EU Horde)', 'Mythic+ 10', 'Pending Refund']) await expect(first).toContainText(what);
  await expect(first.getByRole('link')).toHaveCount(0);  // the page of an order is not for them
  await first.getByRole('button', { name: 'Give It Back' }).click();
  await first.getByRole('checkbox').check();
  await first.getByRole('button', { name: 'Generate Refund Code' }).click();
  await expect(first.getByText('REF-ABCDEF123456')).toBeVisible();
  await expect(first).toContainText('Awaiting Confirmation');
  await expect(block(page).getByRole('listitem').first()).toContainText('WOW-0101');  // it stays where it was: the code is only there once
  await first.getByRole('button', { name: 'Close' }).click();
  await expect(first.getByText('REF-ABCDEF123456')).toBeHidden();
  await first.getByRole('button', { name: 'Another Code' }).click();
  await expect(first.getByText('REF-ABCDEF123456')).toBeVisible();  // nor does it go with its form
  expect(asked.find(({ path }) => path.endsWith('/refund/send'))!.body).toEqual({ amount: 10000, reissue: false });

  await third.getByRole('button', { name: 'Give It Back' }).click();
  await third.getByLabel('Gold that you gave').fill('10000');
  await third.getByRole('button', { name: 'Write Down the Refund' }).click();
  await expect(third).toContainText('20,000g');
  await third.getByRole('button', { name: 'Write Down the Refund' }).click();
  await expect(third).toHaveCount(0);
  const refunded = { order_id: 'o-3', type: 'refund', character_received: 'Árthás', realm_received: 'Argent Dawn' };
  expect(asked.filter(({ method, path }) => method === 'POST' && path === '/transactions').map(({ body }) => body)).toEqual([
    { ...refunded, gold_amount: 10000, arrived_before: 50000 }, { ...refunded, gold_amount: 20000, arrived_before: 40000 },
  ]);
  expect(await fitsTheScreen(page)).toBe(true);
});

test('a refund of an order whose gold nobody wrote down records that first, and then it is given as any other', async ({ page }) => {
  const waits = { ...refund(1, 'unwritten', { status: 'completed', gold_paid: 0 }), to_write: { total_gold: 80000, verification_code: 'PAY-WAITS01' } };
  let all: any[] = [waits, { ...refund(2, 'unwritten', { status: 'completed', gold_paid: 0, another_writes: 'You do this order, or rolled for it' }), to_write: waits.to_write }];
  const { asked } = await go(page, '/admin/payments/transactions', {
    '/admin/refunds': () => ({ json: { refunds: all } }),
    'POST /transactions': () => { all = [refund(1, 'by_hand', { status: 'completed', gold_paid: 80000 }), all[1]]; return { json: {} }; },
  }, CLERK);
  const row = rowOf(page, 'WOW-0101'), says = 'Nobody has written down the gold of this order, which costs 80,000g.';
  await expect(row).toContainText(`${says} Record it first, and then give this back.`);
  await expect(row.getByRole('button')).toHaveText(['Record Payment']);
  await expect(rowOf(page, 'WOW-0102')).toContainText('You do this order, or rolled for it');
  await expect(rowOf(page, 'WOW-0102').getByRole('button')).toHaveCount(0);

  await row.getByRole('button', { name: 'Record Payment' }).click();
  await expect(row).toContainText('PAY-WAITS01');  // also for who cannot open the order
  await expect(row).not.toContainText('This order is cancelled');
  await row.getByLabel('Gold that arrived').fill('80000');
  await row.getByLabel('Character that received it').fill('Bank');
  await row.getByLabel('Its realm').fill('Draenor');
  await row.getByLabel('Code that came with the gold').fill('PAY-WAITS01');
  await row.getByRole('button', { name: 'Record Payment' }).click();

  await expect(row.getByRole('button')).toHaveText(['Give It Back']);
  await expect(row).not.toContainText(says);
  expect(asked.find(({ method, path }) => method === 'POST' && path === '/transactions')!.body).toMatchObject({
    order_id: 'o-1', type: 'payment', gold_amount: 80000, payment_code: 'PAY-WAITS01', arrived_before: 0, given_by: 'customer' });
  expect(await fitsTheScreen(page)).toBe(true);
});

test('the fields of a refund are its own when another one is open too', async ({ page }) => {
  await go(page, '/admin/payments/transactions', { '/admin/refunds': { refunds: [refund(1, 'by_hand', { status: 'completed' }), refund(2, 'by_hand', { status: 'completed' })] } }, CLERK);
  const [first, second] = ['WOW-0101', 'WOW-0102'].map((number) => rowOf(page, number));
  for (const row of [first, second]) await row.getByRole('button', { name: 'Give It Back' }).click();

  await second.getByText('Gold that you gave').click();

  await expect(second.locator('[name=amount]')).toBeFocused();
  await second.getByLabel('Gold that you gave').fill('7');
  await expect(first.locator('[name=amount]')).toHaveValue('10000');
});

test('what nobody can give from there says why, and nobody gives the gold of an order of theirs, or that they do', async ({ page }) => {
  await go(page, '/admin/payments/transactions', { '/admin/refunds': { refunds: [
    refund(1, 'advertiser', { advertiser_id: 'a-1', advertiser: 'Bruno' }), refund(2, 'after_run', { status: 'in_progress', seat: SEAT }), refund(3, 'receipt', { another_writes: 'It is your own order: another admin, or the owner, writes down its gold and its price.' }),
    refund(4, 'by_hand', { another_writes: 'You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price.', status: 'completed' }), refund(5, 'receipt', { status: 'completed', seat: { ...SEAT, return_why: 'The item did not drop' } }),
  ] } }, CLERK);

  await expect(rowOf(page, 'WOW-0101').getByRole('link', { name: 'Gold With Advertisers' })).toHaveAttribute('href', '/admin/payments/advertiser#gold-with-advertisers');
  await expect(rowOf(page, 'WOW-0101')).toContainText('Bruno collected it');
  await expect(rowOf(page, 'WOW-0102')).toContainText('It is given once RUN-12 is closed.');
  await expect(rowOf(page, 'WOW-0103')).toContainText('It is your own order: another admin, or the owner, writes down its gold and its price.');
  await expect(rowOf(page, 'WOW-0104')).toContainText('You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price.');
  await expect(block(page).getByRole('button', { name: 'Give It Back' })).toHaveCount(1);
  await rowOf(page, 'WOW-0105').getByRole('button', { name: 'Give It Back' }).click();
  await expect(rowOf(page, 'WOW-0105')).toContainText('a part of this seat. The item did not drop.');
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`the notice of a refund opens it, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const refunds = Array.from({ length: 9 }, (_, i) => refund(i + 1, 'receipt', i > 6 ? { seat: SEAT } : {}));
    await go(page, '/admin/payments/transactions?refund=WOW-0106', { '/admin/refunds': { refunds } }, CLERK);
    await isOnTheScreen(rowOf(page, 'WOW-0106').getByRole('button', { name: 'Generate Refund Code' }));
    await expect(block(page).getByRole('button', { name: 'Generate Refund Code' })).toHaveCount(1);
    expect(await fitsTheScreen(page)).toBe(true);

    // The one of a run has several, and one that was given is not there any more
    await go(page, '/admin/payments/transactions?refund=RUN-12', { '/admin/refunds': { refunds } }, CLERK);
    await expect(rowOf(page, 'WOW-0108')).toBeInViewport();
    await expect(block(page).getByRole('button', { name: 'Generate Refund Code' })).toHaveCount(0);
    await go(page, '/admin/payments/transactions?refund=WOW-0099', { '/admin/refunds': { refunds } }, CLERK);
    await expect(block(page)).toContainText('WOW-0099 does not wait for a refund any more.');
  });
}

test('the notice of a refund opens it on the page itself too, also one that the page did not know of', async ({ page }) => {
  let all = [refund(1, 'receipt'), refund(2, 'receipt')], answers = () => {}, held: Promise<void> | null = null;
  const note = (which: string) => ({ id: `n-${which}`, type: 'progress_update', title: which, message: 'Give it back', is_read: true, order_number: null, url: `/admin/payments/transactions?refund=${which}`, created_at: '2026-12-26T10:00:00' });
  await go(page, '/admin/payments/transactions', { '/notifications': { notifications: ['WOW-0102', 'WOW-0103', 'WOW-0104'].map(note), total: 3 } }, CLERK);
  await page.route('**/admin/refunds', async (route) => {
    await held;
    await route.fulfill({ json: { refunds: all } });
  });
  await page.reload();
  const presses = async (which: string) => {
    await page.getByRole('button', { name: 'Notifications' }).click();
    await page.locator(`a[href$="refund=${which}"]`).click();
    await expect(page).toHaveURL(`/admin/payments/transactions?refund=${which}`);
  };
  const gives = (number: string) => rowOf(page, number).getByRole('button', { name: 'Generate Refund Code' });
  await expect(rowOf(page, 'WOW-0102')).toBeVisible();
  await expect(block(page).getByRole('button', { name: 'Generate Refund Code' })).toHaveCount(0);

  await presses('WOW-0102');
  await isOnTheScreen(gives('WOW-0102'));

  // A new one: until the list is read again, nobody can say that it does not wait
  all = [...all, refund(3, 'receipt')];
  held = new Promise((resolve) => { answers = resolve; });
  await presses('WOW-0103');
  await expect(rowOf(page, 'WOW-0102')).toBeVisible();
  await expect(block(page)).not.toContainText('does not wait for a refund');
  answers();
  await isOnTheScreen(gives('WOW-0103'));
  await expect(block(page)).not.toContainText('does not wait for a refund');

  await presses('WOW-0104');
  await expect(block(page)).toContainText('WOW-0104 does not wait for a refund any more.');
});

test('without refunds the page says so, and one that cannot be read does not look empty', async ({ page }) => {
  await open(page, '/admin/payments/transactions', { user: CLERK, answers: { ...nothingYet(), '/admin/refunds': { refunds: [] } } });
  await expect(block(page)).toContainText('No refunds to send');

  await go(page, '/admin/payments/transactions', { '/admin/refunds': () => ({ status: 500, json: {} }) }, CLERK);
  await expect(block(page)).toContainText("We couldn't load the refunds", { timeout: 15_000 });
  await expect(block(page)).not.toContainText('No refunds to send');
});

test('the page of an order says where its refund is written down to who cannot do it there', async ({ page }) => {
  const one = { ...order(1, { status: 'completed' }), gold_to_give: 20000 };
  await go(page, `/admin/orders/${one.id}`, withOne(one), { ...ADMIN, admin_permissions: ['MANAGE_ORDERS'] });

  await expect(main(page)).toContainText('An admin with Manage Payments records it in Transactions.');
  await expect(main(page)).not.toContainText('needs “Manage Orders” too');
});

// ------------------------------------------------------------------------------------- what the batches before left open

for (const [status, says, where] of [['approved', 'Approved', 'Their role is given and taken in Users.'], ['rejected', 'Rejected', 'They can apply again, or get the role in Users.']] as const) {
  test(`an application that was ${status} says who answered it and when, and offers no answer`, async ({ page }) => {
    const one = {
      id: 'app-1', discord_id: '900000000000001', discord_username: 'Zoë', character_name: 'Thrall', character_realm: 'Draenor', region: 'EU', status, admin_notes: 'I know them', reviewed_by: 'admin-2', reviewed_by_name: LONG,
      reviewed_at: '2026-12-26T18:30:00', created_at: '2026-12-20T10:00:00', updated_at: '2026-12-26T18:30:00', experience_description: 'Years of it', specialties: ['raid'], hours_per_week: 10, raiderio_url: null, warcraftlogs_url: null, payment_preference: 'mail',
    };
    await go(page, '/admin/people/applications', { '/admin/booster-applications': [one] });
    await rowWith(page, 'Zoë').click();
    const panel = page.getByRole('dialog', { name: 'Booster Application' });

    await expect(panel).toContainText(new RegExp(`${says} by ${LONG} on Dec 2[67], (?:2026, )?\\d\\d:30 [AP]M`));
    await expect(panel).toContainText('I know them');
    await expect(panel).toContainText(where);
    await expect(panel.getByRole('link', { name: 'Users' })).toHaveAttribute('href', '/admin/people/users');
    for (const name of ['Approve', 'Reject']) await expect(panel.getByRole('button', { name })).toHaveCount(0);
    await expect(panel.getByRole('textbox')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: 'Delete' })).toBeVisible();

    // Users is for who manages them: the others read who gives it
    await go(page, '/admin/people/applications', { '/admin/booster-applications': [one] }, { ...ADMIN, admin_permissions: ['MANAGE_RECRUITMENT'] });
    await rowWith(page, 'Zoë').click();
    await expect(panel).toContainText(where);
    await expect(panel.getByRole('link', { name: 'Users' })).toHaveCount(0);
  });
}

test('the file of Bulk Import is chosen with the keyboard too, and it is seen where the focus is', async ({ page }) => {
  await go(page, '/admin/orders/import', { '/admin/bulk-import/template': { columns: [], example: 'a', max_rows: 500, max_mb: 5 } });
  const box = page.getByLabel('Select CSV file');
  let opened = 0;
  page.on('filechooser', () => { opened += 1; });  // from the beginning: the browser takes a moment to give it to the test
  const template = main(page).getByRole('button', { name: 'Download Template CSV' });  // it is before it: the file is that one, filled in
  await expect(template).toBeEnabled();
  await template.focus();

  await page.keyboard.press('Tab');
  await expect(box).toBeFocused();
  const around = box.locator('xpath=ancestor::label');
  await expect(around).toHaveCSS('outline-style', 'solid');
  await page.keyboard.press('Space');
  await expect.poll(() => opened).toBe(1);
  await around.click();
  await expect.poll(() => opened).toBe(2);
});

test('the character of an advertiser has the region and the faction that somebody chose', async ({ page }) => {
  const { asked } = await go(page, '/admin/payments/receivers', {
    '/admin/gold-receivers': { receivers: [], missing: [], advertisers: [{ id: 'a-1', name: 'Bruno' }] }, 'POST /admin/gold-receivers': {},
  });
  await page.getByRole('button', { name: 'Let an Advertiser Collect' }).click();
  const form = page.getByRole('region', { name: 'Advertisers Who Collect' });
  await expect(form.getByLabel('Region')).toHaveValue('');
  await expect(form.getByLabel('Faction')).toHaveValue('');
  await expect(form).toContainText('Choose the region');
  await expect(form).toContainText('Choose the faction');

  await form.getByRole('combobox', { name: 'Advertiser' }).selectOption('a-1');
  await form.getByLabel('Character Name').fill('Brunobank');
  await form.getByLabel('Realm').fill('Ragnaros');
  await form.getByRole('button', { name: 'Add Character' }).click();  // the browser asks for the two
  await expect(form.getByLabel('Region')).toBeFocused();
  await form.getByLabel('Region').selectOption('us');
  await form.getByLabel('Faction').selectOption('alliance');
  await form.getByRole('button', { name: 'Add Character' }).click();

  await expect.poll(() => asked.filter(({ method }) => method === 'POST').map(({ body }) => body)).toEqual([
    { region: 'us', faction: 'alliance', character_name: 'Brunobank', character_realm: 'Ragnaros', advertiser_id: 'a-1' }]);
});
