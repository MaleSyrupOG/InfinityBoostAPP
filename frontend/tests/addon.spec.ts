import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { formatMoment } from '../src/utils/format';

/** Gold by mail with the addon of the game: somebody copies a list, pastes the code that the addon gives back, and an admin pastes what arrived
 *  in their mail. The API is mocked: it makes the codes and reads them (backend/tests/test_gold_by_mail.py and test_arrived_mail.py). */

const PHONE_AND_DESK = [390, 1440];
// Names of 12 letters with accents, the longest of the game
const ANA = 'Ánnabélladïñ', BRUNO = 'Brünöwéllîtö', VAULT = 'Gôldväûltêrö-Pozzodell’Eternità', BANK = 'Brünöbänkérö-Pozzodell’Eternità';

const PEOPLE = {
  bruno: { id: 'bruno', discord_id: '2', discord_username: BRUNO, role: 'advertiser', roles: ['customer', 'advertiser'] },
  clerk: { id: 'clerk', discord_id: '5', discord_username: 'Clerk', role: 'admin', roles: ['customer', 'admin', 'booster', 'advertiser'], admin_permissions: ['MANAGE_PAYMENTS'] },
  owner: { id: 'clerk', discord_id: '5', discord_username: 'Clerk', role: 'admin', roles: ['customer', 'admin'], is_owner: true },
};

const at = (hours: number) => new Date(Date.now() + hours * 3_600_000).toISOString().slice(0, 19);
const HOW = ['In the game, with a character in EU, open a mailbox, type /ib gold-list and paste this code.', 'The addon asks once before it sends anything.', 'Then bring back the code. A mail can take an hour to arrive.'];
const LIST = {
  code: `[IBGold:1]${'QUJD'.repeat(300)}`, total: 110000, how: HOW, left_out: [{ what: 'WOW-0015', gold: 20000000, why: 'It is more than a mail takes, which is 9,999,999g: trade it' }],
  mails: [{ what: 'WOW-0012', to: VAULT, gold: 80000, subject: 'PAY-7F3K9Q2M' }, { what: 'WOW-0013', to: VAULT, gold: 30000, subject: 'PAY-8G4M2R5N' }],
};
const SENT = {
  says: '1 written down, 1 was there already, 1 refused.', left: '30,000g of 1 order is left to hand over.', rows: [
    { what: 'WOW-0012', gold: 80000, outcome: 'done', says: 'An admin looks for its 80,000g now.' }, { what: 'WOW-0013', gold: 30000, outcome: 'already', says: 'WOW-0013 was already said.' },
    { what: 'WOW-0014', gold: 5000, outcome: 'refused', says: 'You booked no order with this number.' },
  ],
};

interface Server {
  answers: Record<string, unknown>;
  replies: Record<string, unknown>;
  sent: { path: string; body: unknown }[];
  asked: string[];
  refuse?: { status: number; detail: string };
  socket?: WebSocketRoute;
}

async function open(page: Page, who: keyof typeof PEOPLE, path: string, answers: Record<string, unknown> = {}, width = 1440): Promise<Server> {
  const server: Server = { answers, replies: {}, sent: [], asked: [] };
  await page.setViewportSize({ width, height: 900 });
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { server.socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, search } = new URL(route.request().url());
    if (pathname === '/auth/me') {
      return route.fulfill({ json: { discord_avatar: null, is_guild_member: true, has_seen_walkthrough: true, is_banned: false, ...PEOPLE[who] } });
    }
    if (route.request().method() !== 'GET') {
      server.sent.push({ path: pathname, body: route.request().postDataJSON() });
      if (server.refuse) return route.fulfill({ status: server.refuse.status, json: { detail: server.refuse.detail } });
      return route.fulfill({ json: server.replies[pathname] ?? { success: true } });
    }
    server.asked.push(pathname + search);
    const answer = server.answers[pathname + search] ?? server.answers[pathname];
    if (answer) return route.fulfill({ json: answer });
    if (pathname === '/admin/stats') return route.fulfill({ json: { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 } });
    return route.fulfill({ json: [] });
  });
  await page.goto(path);
  return server;
}

const fits = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing goes out of the page').toBe(true);

const list = (page: Page) => page.getByRole('region', { name: 'Gold list for the addon' });
const paste = (page: Page) => page.getByRole('region', { name: 'The code of the addon' });

// ------------------------------------------------------------------------------------------------ an advertiser

const GOLD = {
  state: 'to_hand_over', is_cancelled: false, kept: 0, left: 80000, before: at(22), customer: ANA, price: 100000, keep: 20000, commission: 20000, rate_display: '20%', arrived: 0,
  code: 'PAY-7F3K9Q2M', collect_with: null, to: { character: 'Gôldväûltêrö', realm: 'Pozzodell’Eternità', region: 'eu', faction: 'horde' }, since: at(-2), is_late: false,
  only_customer_says: false, can_say_paid: false, owes: 0, pay_back_to: null,
};
const ORDER = {
  id: 'order-1', order_number: 'WOW-0012', customer_id: 'ana', booster_id: null, advertiser_id: 'bruno', service_id: 'service-1', service_name: 'Mythic+ 10 Carry', status: 'pending',
  total_gold: 100000, gold_paid: 0, needs_price: false, paid_with_balance: false, selected_options: null, character_name: 'Ánnabél', character_realm: 'Draenor', character_class: null,
  region: 'eu', faction: 'horde', notes: null, discord_channel_id: null, created_at: at(-30), updated_at: at(-30), completed_at: null, scheduled_for: null, payment_submitted_at: at(-2),
  roll_ends_at: null, assembly_status: null, required_boosters: 1, role_template_override: null, current_step: null, version: 1, order_boosters: [], booster: null, service: null, hand_over: GOLD,
};
const LISTED = {
  id: 'order-1', order_number: 'WOW-0012', status: 'pending', total_gold: 100000, advertiser_cut: 20000, commission_state: 'not_done', commission_paid: 0, commission_rate_display: '20%', service_name: 'Mythic+ 10 Carry', customer_name: ANA,
  character_name: 'Ánnabél', character_realm: 'Draenor', created_at: at(-30), completed_at: null, hand_over: { state: 'to_hand_over', is_cancelled: false, kept: 0, left: 80000, before: at(22) },
};
const LOOKUP = '/orders/lookup/WOW-0012', MINE = '/advertiser/orders', EARNINGS = '/advertiser/earnings';
const has = (orders: number) => ({ [EARNINGS]: { to_hand_over: { gold: orders * 80000, orders } } });
const mine = (...orders: object[]) => ({ orders, total: orders.length, page: 1, page_size: 20 });

for (const width of PHONE_AND_DESK) {
  test(`an advertiser copies the list of an order and pastes what the addon gives back, at ${width} px`, async ({ page, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    const server = await open(page, 'bruno', '/lookup?order=WOW-0012', { [LOOKUP]: ORDER, '/addon/hand-overs': LIST }, width);
    const section = page.getByRole('region', { name: 'The gold of this order' });
    await expect(section).toContainText('or mail it with the code as the subject, or let the addon do it.');

    await section.getByRole('button', { name: 'Copy for the Addon' }).click();

    await expect(list(page)).toContainText(`WOW-0012 80,000g to ${VAULT}`);
    await expect(list(page)).toContainText('2 mails, 110,000g');
    await expect(list(page)).toContainText('WOW-0015 20,000,000g: It is more than a mail takes, which is 9,999,999g: trade it');
    for (const step of HOW) await expect(list(page).getByText(step)).toBeVisible();
    await expect(list(page).getByLabel('Code for the addon')).toHaveValue(LIST.code);
    await fits(page);
    await list(page).getByRole('button', { name: 'Copy the Code' }).click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(LIST.code);
    expect(server.asked).toContain('/addon/hand-overs?order=WOW-0012');

    server.replies['/addon/sent'] = SENT;
    server.answers[LOOKUP] = { ...ORDER, hand_over: { ...GOLD, state: 'handed_over' } };
    await section.getByRole('button', { name: 'Paste the Addon Code' }).click();
    await expect(paste(page).getByRole('button', { name: 'Save It' })).toBeDisabled();
    await paste(page).getByLabel('Code that the addon gave you').fill('[IBSent:1]abcd');
    await paste(page).getByRole('button', { name: 'Save It' }).click();

    await expect(paste(page).getByRole('status')).toHaveText('1 written down, 1 was there already, 1 refused. 30,000g of 1 order is left to hand over.');
    await expect(paste(page).getByRole('listitem')).toHaveText([
      'WOW-0012 80,000g An admin looks for its 80,000g now.', 'WOW-0013 30,000g WOW-0013 was already said.', 'WOW-0014 5,000g You booked no order with this number.',
    ]);
    expect(server.sent).toEqual([{ path: '/addon/sent', body: { code: '[IBSent:1]abcd' } }]);
    await expect(section).toContainText('You said that you handed it over. An admin is checking it.');  // the page reads the order again
    await expect(paste(page).getByLabel('Code that the addon gave you')).toHaveValue('[IBSent:1]abcd');  // one was refused, and it can say to paste it again
    await fits(page);

    server.replies['/addon/sent'] = { ...SENT, says: '3 were there already.', rows: SENT.rows.map((row) => ({ ...row, outcome: 'already' })) };
    await paste(page).getByRole('button', { name: 'Save It' }).click();
    await expect(paste(page).getByRole('status')).toContainText('3 were there already.');
    await expect(paste(page).getByLabel('Code that the addon gave you')).toHaveValue('');
  });

  test(`My Orders has the list of all of them, and takes the code that comes back, at ${width} px`, async ({ page }) => {
    const server = await open(page, 'bruno', '/advertiser/orders', { [MINE]: mine(LISTED), ...has(1), '/addon/hand-overs': LIST }, width);

    await page.getByRole('button', { name: 'Copy for the Addon' }).click();

    await expect(list(page)).toContainText('2 mails, 110,000g');
    expect(server.asked).toContain('/addon/hand-overs');
    await fits(page);

    server.replies['/addon/sent'] = SENT;
    server.answers = { [MINE]: mine({ ...LISTED, hand_over: { ...LISTED.hand_over, state: 'handed_over' } }), ...has(0) };
    await page.getByRole('button', { name: 'Paste the Addon Code' }).click();
    await paste(page).getByLabel('Code that the addon gave you').fill('[IBSent:1]abcd');
    await paste(page).getByRole('button', { name: 'Save It' }).click();

    await expect(paste(page)).toContainText('WOW-0012 80,000g An admin looks for its 80,000g now.');
    expect(server.sent).toEqual([{ path: '/addon/sent', body: { code: '[IBSent:1]abcd' } }]);
    await expect(page.getByRole('link', { name: 'Being checked' })).toBeAttached();  // the page reads the orders again
    await expect(page.getByRole('button', { name: 'Copy for the Addon' })).toHaveCount(0);
    await fits(page);
  });
}

test('the gold of all their orders does not go away with a filter', async ({ page }) => {
  const server = await open(page, 'bruno', '/advertiser/orders', { [MINE]: mine(LISTED), [`${MINE}?status=completed&page=1&page_size=25`]: mine(), ...has(1), '/addon/hand-overs': LIST });
  await page.getByRole('button', { name: 'Copy for the Addon' }).click();
  await expect(list(page)).toContainText('2 mails, 110,000g');

  await page.getByLabel('Status').selectOption('completed');

  await expect(page.getByText('No Orders Match Your Filters')).toBeVisible();
  await expect(list(page)).toContainText('2 mails, 110,000g');

  // Nor what was said of it: these orders are not in the first ones of the list
  server.replies['/addon/sent'] = SENT;
  server.answers = { [MINE]: mine(), ...has(0) };
  await page.getByRole('button', { name: 'Paste the Addon Code' }).click();
  await paste(page).getByLabel('Code that the addon gave you').fill('[IBSent:1]abcd');
  await paste(page).getByRole('button', { name: 'Save It' }).click();
  await expect(page.getByRole('button', { name: 'Copy for the Addon' })).toHaveCount(0);
  await expect(paste(page).getByRole('status')).toContainText('1 written down, 1 was there already, 1 refused.');
});

test('without gold to hand over there is nothing to copy', async ({ page }) => {
  await open(page, 'bruno', '/advertiser/orders', { [MINE]: mine({ ...LISTED, hand_over: null }), ...has(0) });

  await expect(page.getByText('WOW-0012')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Copy for the Addon' })).toHaveCount(0);
});

test('a list with nothing to send says why, and a code that is not one says it too', async ({ page }) => {
  const server = await open(page, 'bruno', '/advertiser/orders', {
    [MINE]: mine(LISTED), ...has(1), '/addon/hand-overs': { ...LIST, code: null, mails: [], total: 0, left_out: [{ what: 'WOW-0012', gold: null, why: 'You said already that you handed it over' }] },
  });

  await page.getByRole('button', { name: 'Copy for the Addon' }).click();
  await expect(list(page)).toContainText('There is nothing to send with the addon now.');
  await expect(list(page)).toContainText('WOW-0012: You said already that you handed it over');
  await expect(list(page).getByLabel('Code for the addon')).toHaveCount(0);

  server.refuse = { status: 400, detail: 'A part of this code is missing or changed. Copy all of it again from the addon.' };
  await page.getByRole('button', { name: 'Paste the Addon Code' }).click();
  await paste(page).getByLabel('Code that the addon gave you').fill('[IBSent:1]ab');
  await paste(page).getByRole('button', { name: 'Save It' }).click();
  await expect(paste(page).getByRole('alert')).toHaveText('A part of this code is missing or changed. Copy all of it again from the addon.');
  await expect(paste(page).getByLabel('Code that the addon gave you')).toHaveValue('[IBSent:1]ab');  // to look at it again
});

// ------------------------------------------------------------------------------------------------ the payouts of an admin

const PAYOUT = {
  id: 'p-1', booster_id: 'boris', booster_name: 'Boris', admin_id: 'clerk', admin_name: 'Clerk', amount: 65000, status: 'pending', created_at: at(-1), sent_at: null, confirmed_at: null,
  expires_at: at(23), order_numbers: ['WOW-0012'], orders: [{ order_number: 'WOW-0012', order_id: 'order-1', run_number: null }], wrong_amount: null,
};
const QUEUED = {
  booster_id: 'boris', booster_name: 'Boris', booster_discord_id: '3', total_unpaid_gold: 65000, order_count: 1,
  unpaid_orders: [{ order_ids: ['o-1'], order_number: 'WOW-0012', payout_amount: 65000, completed_at: at(-5) }],
};
const boosters = (page: Page, who: keyof typeof PEOPLE, queue: object[], active: object[], width?: number) => open(page, who, '/admin/payments/booster', {
  '/booster-payments/queue': { queue, active_payments: active }, '/booster-payments': { payments: active, total: active.length }, '/admin/booster-earnings': { orders: [], booster_totals: [] },
  '/addon/payouts/booster': LIST,
}, width);

const EARNER = {
  id: 'dario', discord_username: 'Darío', discord_avatar: null, advertiser_tier: 'silver', is_advertiser: true, is_banned: false, total_earnings: 60000, total_paid: 0, had: 0, unpaid: 60000, owes: 0,
  completed_orders: 3, in_progress_orders: 0, unpaid_order_ids: ['o-1'], waiting: 60000, waiting_order_ids: ['o-1'],
};
/** The payouts that are open are counted by the API: the page only gets the last ones. */
const owes = (payouts: { status: string; amount: number }[]) => {
  const open = payouts.filter(({ status }) => ['pending', 'awaiting_confirmation'].includes(status)), nobody = { waiting: [], started: { payouts: 0, gold: 0, to_send: 0 } };
  return { boosters: nobody, advertisers: { waiting: [], started: {
    payouts: open.length, gold: open.reduce((sum, { amount }) => sum + amount, 0), to_send: open.filter(({ status }) => status === 'pending').length,
  } } };
};
const AD_PAYOUT = {
  id: 'a-1', advertiser_id: 'dario', advertiser_name: 'Darío', admin_id: 'clerk', admin_name: 'Clerk', amount: 60000, status: 'pending', created_at: at(-1), sent_at: null as string | null, confirmed_at: null,
  expires_at: at(23), notes: null, kind: 'payout', kept_order_number: null,
};
const advertisers = (page: Page, who: keyof typeof PEOPLE, earners: object[], payouts: (typeof AD_PAYOUT)[], width?: number) => open(page, who, '/admin/payments/advertiser', {
  '/admin/hand-overs': { orders: [] }, '/admin/advertiser-earnings': { orders: [], advertisers: earners }, '/advertiser-payments': { payments: payouts, total: payouts.length },
  '/advertiser-payments/open': { payments: payouts, total: payouts.length }, '/admin/owed': owes(payouts), '/addon/payouts/advertiser': LIST,
}, width);
const SENT_NOW = { status: 'awaiting_confirmation', sent_at: at(0) };

for (const width of PHONE_AND_DESK) {
  for (const kind of ['booster', 'advertiser'] as const) {
    test(`the payouts of each ${kind} that are open go in a list, and its code marks them, at ${width} px`, async ({ page }) => {
      const server = await (kind === 'booster' ? boosters(page, 'clerk', [], [PAYOUT], width) : advertisers(page, 'clerk', [EARNER], [AD_PAYOUT], width));
      const active = page.getByRole('region', { name: 'Active Payouts' });
      await expect(active).toContainText('1 payout waiting to be sent.');

      await active.getByRole('button', { name: 'Copy for the Addon' }).click();
      await expect(list(page)).toContainText('2 mails, 110,000g');
      expect(server.asked).toContain(`/addon/payouts/${kind}`);
      await fits(page);

      server.replies['/addon/sent'] = { says: '1 written down.', left: 'No payout that you opened is left to send.', rows: [{ what: 'Boris', gold: 65000, outcome: 'done', says: 'Its 65,000g is marked as sent.' }] };
      if (kind === 'booster') server.answers['/booster-payments/queue'] = { queue: [], active_payments: [{ ...PAYOUT, ...SENT_NOW }] };
      else server.answers['/advertiser-payments/open'] = { payments: [{ ...AD_PAYOUT, ...SENT_NOW }], total: 1 };
      await active.getByRole('button', { name: 'Paste the Addon Code' }).click();
      await paste(page).getByLabel('Code that the addon gave you').fill('[IBSent:1]abcd');
      await paste(page).getByRole('button', { name: 'Save It' }).click();
      await expect(paste(page)).toContainText('Boris 65,000g Its 65,000g is marked as sent.');
      await expect(active).toContainText('No payouts waiting to be sent.');  // the page reads them again
      await fits(page);
    });
  }
}

test('a payout of an advertiser that another admin takes the place of is not left to send', async ({ page }) => {
  const server = await advertisers(page, 'clerk', [EARNER], [AD_PAYOUT]);
  const active = page.getByRole('region', { name: 'Active Payouts' });
  await expect(active).toContainText('1 payout waiting to be sent.');
  await expect.poll(() => server.socket !== undefined).toBe(true);

  server.answers['/advertiser-payments/open'] = { payments: [], total: 0 };
  server.socket!.send(JSON.stringify({ type: 'payout_update', data: {} }));

  await expect(active).toContainText('No payouts waiting to be sent.');
});

test('a code can be pasted when nothing is open: the one of its payout can have run out', async ({ page }) => {
  await boosters(page, 'clerk', [], []);

  await expect(page.getByRole('button', { name: 'Paste the Addon Code' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Copy for the Addon' })).toHaveCount(0);
});

test('the payouts that were opened just now go in a list of their own', async ({ page }) => {
  const server = await boosters(page, 'clerk', [QUEUED, { ...QUEUED, booster_id: 'bea', booster_name: 'Bea' }], []);
  server.replies['/booster-payments/initiate-bulk'] = { results: [
    { booster_id: 'boris', booster_name: 'Boris', success: true, payment_id: 'p-1', payment_code: 'PAY-X', error: null },
    { booster_id: 'bea', booster_name: null, success: false, payment_id: null, payment_code: null, error: 'Goldie opened a payout of WOW-0012' },
  ] };

  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await page.getByRole('button', { name: 'Start Selected (2)' }).click();
  const results = page.getByRole('region', { name: 'Selected Payouts' });
  await results.getByRole('button', { name: 'Copy for the Addon' }).click();

  await expect(list(page)).toContainText('2 mails, 110,000g');
  expect(server.asked).toContain('/addon/payouts/booster?ids=p-1');
});

test('and so do the ones of the advertisers', async ({ page }) => {
  const server = await advertisers(page, 'clerk', [EARNER], []);
  server.replies['/advertiser-payments/initiate-bulk'] = { results: [{ advertiser_id: 'dario', advertiser_name: 'Darío', success: true, payment_id: 'a-2', payment_code: 'PAY-X', error: null }] };
  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await page.getByRole('button', { name: 'Start Selected (1)' }).click();
  await page.getByRole('region', { name: 'Selected Payouts' }).getByRole('button', { name: 'Copy for the Addon' }).click();
  await expect.poll(() => server.asked).toContain('/addon/payouts/advertiser?ids=a-2');
});

// ------------------------------------------------------------------------------------------------ nobody pays themselves

const ONESELF = 'Another admin with Manage Payments has to pay you';

test('a booster who manages the payments reads that another admin pays them', async ({ page }) => {
  const hers = { ...QUEUED, booster_id: 'clerk', booster_name: 'Clerk' };
  const server = await boosters(page, 'clerk', [hers, QUEUED], [{ ...PAYOUT, booster_id: 'clerk', booster_name: 'Clerk', admin_id: 'boss', admin_name: 'Boss' }]);

  await expect(page.getByText(ONESELF)).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Start Payout' })).toHaveCount(1);
  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await page.getByRole('button', { name: 'Start Selected (1)' }).click();
  await expect.poll(() => server.sent).toEqual([{ path: '/booster-payments/initiate-bulk', body: { items: [{ booster_id: 'boris', amount: 65000, order_ids: ['o-1'] }] } }]);

  await page.getByRole('button', { name: 'Manage' }).click();
  const panel = page.getByRole('dialog');
  await expect(panel).toContainText(ONESELF);
  for (const name of ['Mark as Sent', 'Cancel Payout']) await expect(panel.getByRole('button', { name })).toHaveCount(0);
});

test('and so does an advertiser', async ({ page }) => {
  await advertisers(page, 'clerk', [{ ...EARNER, id: 'clerk', discord_username: 'Clerk' }, EARNER], [{ ...AD_PAYOUT, advertiser_id: 'clerk', advertiser_name: 'Clerk' }]);

  await expect(page.getByText(ONESELF)).toHaveCount(1);
  await expect(page.getByRole('button', { name: 'Start Payout' })).toHaveCount(1);
  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await expect(page.getByRole('button', { name: 'Start Selected (1)' })).toBeVisible();

  await page.getByRole('row').filter({ hasText: 'Clerk' }).click();
  await expect(page.getByRole('dialog')).toContainText(ONESELF);
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Start Payout' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Close' }).last().click();
  await page.getByRole('button', { name: 'Manage' }).click();  // the payout that is open. The press on their row opened the same panel again
  await expect(page.getByRole('dialog', { name: 'Payout Detail' })).toContainText(ONESELF);
  for (const name of ['Mark as Sent', 'Cancel Payout']) await expect(page.getByRole('button', { name })).toHaveCount(0);
});

for (const who of ['clerk', 'owner'] as const) {
  test(`a payout of theirs whose code ran out after it was sent is ${who === 'owner' ? 'theirs' : 'for another admin'} to send again`, async ({ page }) => {
    const id = PEOPLE[who].id, ranOut = { status: 'expired', sent_at: at(-30), expires_at: at(-6), admin_id: id };
    const shows = who === 'owner' ? 1 : 0;
    await boosters(page, who, [], [{ ...PAYOUT, ...ranOut, booster_id: id, booster_name: 'Themselves' }]);
    await page.getByRole('button', { name: 'Manage' }).click();
    const panel = page.getByRole('dialog');
    await expect(panel.getByRole('button', { name: 'Close', exact: true })).toBeVisible();
    await expect(panel.getByRole('button', { name: 'Renew Code' })).toHaveCount(shows);

    await page.unrouteAll();
    await advertisers(page, who, [EARNER], [{ ...AD_PAYOUT, ...ranOut, advertiser_id: id, advertiser_name: 'Themselves' }]);
    await page.getByRole('tab', { name: 'History' }).click();
    await page.getByRole('row').filter({ hasText: 'Themselves' }).click();
    await expect(panel.getByRole('button', { name: 'Close', exact: true })).toBeVisible();
    for (const name of ['Renew Code', 'Cancel Payout']) await expect(panel.getByRole('button', { name })).toHaveCount(shows);
  });
}

test('the owner of the website can pay themselves', async ({ page }) => {
  await boosters(page, 'owner', [{ ...QUEUED, booster_id: 'clerk', booster_name: 'Clerk' }], []);

  await expect(page.getByRole('button', { name: 'Start Payout' })).toHaveCount(1);
  await expect(page.getByText(ONESELF)).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ what arrived in the mail

const MAIL = {
  sender: BANK, code: 'PAY-7F3K9Q2M', copper: 800000000, at: Math.floor(Date.now() / 1000) - 3600, arrived_at: at(-1), gold: 80000, order_number: 'WOW-0012', service: 'Mythic+ 10 Carry', customer: ANA, advertiser: BRUNO,
  arrived_before: 0, given_by: 'advertiser' as string | null, notes: [] as string[], doubts: [] as string[], why_not: null as string | null, tick: true, outcomes: [
    { given_by: 'advertiser', happens: `The order starts. ${BRUNO} keeps 20,000g.`, left: 0, why_not: null as string | null },
    { given_by: 'customer', happens: null as string | null, left: null as number | null, why_not: `This order says that its gold is with ${BRUNO}.` as string | null },
  ],
};
const STRANGER = {
  ...MAIL, order_number: 'WOW-0013', given_by: null, tick: false, notes: ['Stranger-Draenor is not a character of theirs that we know. Say who gave it.'], outcomes: [
    { given_by: 'advertiser', happens: '30,000g is left to hand over.', left: 30000, why_not: null }, { given_by: 'customer', happens: '20,000g is left to pay.', left: 20000, why_not: null },
  ],
};
/** As the API writes one, and as each one reads it. */
const AN_HOUR = formatMoment('2099-01-02T20:00:00');
const AGAIN = { ...MAIL, order_number: 'WOW-0014', tick: false, doubts: ['It looks like the one that Local Admin wrote down on <t:4071067200:f>.'],
  // What a mail for a seat of a run that somebody else has says: the admin reads it, and it is sent with what they said yes to
  outcomes: [{ ...MAIL.outcomes[0], gives_back: true }, MAIL.outcomes[1]] };
const NOBODY = { ...MAIL, order_number: null, service: null, customer: null, advertiser: null, tick: false, given_by: null, outcomes: [], why_not: 'No order has this code.' };
const ARRIVED = { character: VAULT, mails: [MAIL, STRANGER, AGAIN, NOBODY] };

for (const [name, path, width] of [['Transactions', '/admin/payments/transactions', 390], ['Transactions', '/admin/payments/transactions', 1440],
  ['Advertiser Payouts', '/admin/payments/advertiser', 390], ['Advertiser Payouts', '/admin/payments/advertiser', 1440]] as const) {
  test(`an admin says yes to what arrived in their mail, in ${name} at ${width} px`, async ({ page }) => {
    const server = await open(page, 'clerk', path, { '/admin/hand-overs': { orders: [] }, '/admin/advertiser-earnings': { orders: [], advertisers: [] }, '/advertiser-payments': { payments: [], total: 0 },
      '/transactions': { transactions: [], total: 0, page: 1, page_size: 50 }, '/transactions/stats/summary': STATS }, width);
    const arrived = page.getByRole('region', { name: 'What arrived in your mail' });
    server.replies['/addon/arrived'] = ARRIVED;

    await page.getByRole('button', { name: 'Paste What Arrived in Your Mail' }).click();
    await arrived.getByLabel('Code of /ib arrived').fill('[IBArrived:1]abcd');
    await arrived.getByRole('button', { name: 'Look at It' }).click();

    const row = (number: string) => arrived.getByRole('listitem').filter({ hasText: number });
    await expect(arrived).toContainText('Nothing is written down yet.');
    await expect(row('WOW-0012').getByRole('checkbox')).toBeChecked();
    await expect(row('WOW-0012')).toContainText(`80,000g from ${BANK}`);
    await expect(row('WOW-0012')).toContainText(`The order starts. ${BRUNO} keeps 20,000g.`);
    await expect(row('WOW-0012')).toContainText(`Mythic+ 10 Carry, of ${ANA}`);
    await expect(row('WOW-0014').getByRole('checkbox')).not.toBeChecked();
    await expect(row('WOW-0014')).toContainText(`It looks like the one that Local Admin wrote down on ${AN_HOUR}.`);
    await expect(row('No order has this code.').getByRole('checkbox')).toHaveCount(0);
    // Nobody knows who gave the second one: it cannot be ticked until somebody says it
    await expect(row('WOW-0013').getByRole('checkbox')).toBeDisabled();
    await expect(row('WOW-0013')).toContainText('Say who gave it.');
    await row('WOW-0013').getByRole('radio', { name: `${ANA}, its customer` }).check();
    await expect(row('WOW-0013')).toContainText('20,000g is left to pay.');
    await expect(row('WOW-0013').getByRole('checkbox')).toBeChecked();
    await fits(page);

    server.replies['/addon/arrived/write'] = { says: '1 written down, 1 refused.', rows: [
      { order_number: 'WOW-0013', gold: 80000, outcome: 'done', says: '80,000g written down. 20,000g is left to pay.' }, { order_number: 'WOW-0014', gold: 80000, outcome: 'refused', says: 'It looks like the one that Boss wrote down on 30 Dec.' }] };
    await row('WOW-0012').getByRole('checkbox').uncheck();
    await row('WOW-0014').getByRole('checkbox').check();
    await arrived.getByRole('button', { name: 'Write Down 2' }).click();

    await expect(arrived.getByRole('status')).toHaveText('1 written down, 1 refused.');
    await expect(arrived.getByRole('listitem')).toHaveText(['WOW-0013 80,000g 80,000g written down. 20,000g is left to pay.', 'WOW-0014 80,000g It looks like the one that Boss wrote down on 30 Dec.']);
    const sent = { sender: BANK, code: 'PAY-7F3K9Q2M', copper: 800000000, at: MAIL.at, arrived_before: 0 };
    expect(server.sent[server.sent.length - 1]).toEqual({ path: '/addon/arrived/write', body: { character: VAULT, mails: [{ ...sent, given_by: 'customer', sure: false, give_back: false }, { ...sent, given_by: 'advertiser', sure: true, give_back: true }] } });
    // The addon does not copy these mails again by itself, and one of them was left without a tick
    await expect(arrived.getByLabel('Code of /ib arrived')).toHaveValue('[IBArrived:1]abcd');
    await arrived.getByRole('button', { name: 'Look at It' }).click();
    await expect(row('WOW-0012').getByRole('checkbox')).toBeChecked();
    await fits(page);
  });
}

// ------------------------------------------------------------------------------------------------ the figures stay in their cards

const MUCH = 999_999_999;
const STATS = {
  total_payments_received: MUCH, total_refunds: MUCH, pending_refunds: MUCH, total_payouts: MUCH, total_advertiser_payouts: MUCH, net_gold: -MUCH,
  top_receiving_characters: [{ character: 'Gôldväûltêrö', realm: 'Pozzodell’Eternità', total_gold: MUCH, transaction_count: 9 }],
};

for (const width of [390, 1280, 1366, 1440]) for (const [path, count] of [['/admin/payments/transactions', 6], ['/admin/payments/booster', 2], ['/admin/payments/advertiser', 2]] as const) {
  test(`no figure of nine digits leaves its card, at ${width} px: ${path}`, async ({ page }) => {
    const totals = { booster_id: 'boris', booster_name: 'Boris', booster_avatar: null, total_earnings: MUCH, total_paid: MUCH, total_unpaid: MUCH, pending_payout: 0, order_count: 1, unpaid_order_ids: ['o-1'] };
    await open(page, 'clerk', path, {
      '/transactions': { transactions: [], total: 0, page: 1, page_size: 50 }, '/transactions/stats/summary': STATS,
      '/booster-payments/queue': { queue: [], active_payments: [{ ...PAYOUT, amount: MUCH }] }, '/booster-payments': { payments: [], total: 0 }, '/admin/booster-earnings': { orders: [], booster_totals: [totals] },
      '/admin/hand-overs': { orders: [] }, '/admin/advertiser-earnings': { orders: [], advertisers: [{ ...EARNER, unpaid: MUCH, waiting: MUCH, total_paid: MUCH }] }, '/advertiser-payments': { payments: [], total: 0 },
    }, width);
    const figure = page.getByText(/^-?999,999,999g$/).and(page.locator(':visible:not(table *)'));  // a table can be moved to the side
    await expect.poll(() => figure.count()).toBeGreaterThanOrEqual(count);
    // How far each one goes out of the box that has it, with its padding
    const out = await figure.evaluateAll((all) => all.map((one) => {
      const text = document.createRange();
      text.selectNodeContents(one);
      let box = one.parentElement!;
      while (getComputedStyle(box).borderTopWidth === '0px' && !box.className.includes('rounded')) box = box.parentElement!;
      const inside = box.getBoundingClientRect(), right = parseFloat(getComputedStyle(box).paddingRight);
      return Math.round(text.getBoundingClientRect().right - (inside.right - right));
    }));
    expect(out.filter((over) => over > 0), `${out}`).toEqual([]);
    await fits(page);
  });
}
