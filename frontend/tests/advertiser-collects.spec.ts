import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { readFileSync } from 'node:fs';

/** An advertiser collects the gold of their customer and hands it over to an admin, less their commission: what each one reads and
 *  presses. The API is mocked. Its rules are in backend/tests/test_advertiser_collects.py. */

const WIDTHS = [390, 1440];
// Names of 12 letters with accents, the longest of the game
const ANA = 'Ánnabélladïñ', BRUNO = 'Brünöwéllîtö', BANK = 'Brünöbänkérö', VAULT = 'Gôldväûltêrö', REALM = 'Pozzodell’Eternità';

const PEOPLE = {
  customer: { id: 'ana', discord_id: '1', discord_username: ANA, role: 'customer', roles: ['customer'] },
  advertiser: { id: 'bruno', discord_id: '2', discord_username: BRUNO, role: 'advertiser', roles: ['customer', 'advertiser'] },
  booster: { id: 'boris', discord_id: '3', discord_username: 'Boris', role: 'booster', roles: ['customer', 'booster'] },
  admin: { id: 'boss', discord_id: '4', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true },
  clerk: { id: 'clerk', discord_id: '5', discord_username: 'Clerk', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_PAYMENTS'] },
  both: { id: 'both', discord_id: '7', discord_username: 'Bea', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_ORDERS', 'MANAGE_PAYMENTS'] },
  orders: { id: 'orders', discord_id: '6', discord_username: 'Oda', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_ORDERS'] },
};
type Who = keyof typeof PEOPLE;

const at = (hours: number) => new Date(Date.now() + hours * 3_600_000).toISOString().slice(0, 19);
const EU_HORDE = { region: 'eu', faction: 'horde' };
const TO_BANK = { character: BANK, realm: REALM, ...EU_HORDE }, TO_VAULT = { character: VAULT, realm: REALM, ...EU_HORDE };
const CODE = 'PAY-7F3K9Q2M';

const ORDER = {
  id: 'order-1', order_number: 'WOW-0012', customer_id: 'ana', booster_id: null, advertiser_id: 'bruno', service_id: 'service-1', service_name: 'Mythic+ 10 Carry',
  status: 'pending', total_gold: 100000, gold_paid: 0, needs_price: false, paid_with_balance: false, selected_options: null, character_name: 'Ánnabél',
  character_realm: REALM, character_class: null, ...EU_HORDE, notes: null, discord_channel_id: '777', created_at: at(-30), updated_at: at(-30), completed_at: null,
  scheduled_for: null, payment_submitted_at: null as string | null, roll_ends_at: null, assembly_status: null, required_boosters: 1, role_template_override: null, current_step: null,
  version: 1, order_boosters: [], customer: { id: 'ana', discord_username: ANA }, customer_discord_username: ANA, booster: null, service: null,
};
const GOLD = {
  state: 'to_collect', is_cancelled: false, kept: 0, left: 80000, before: null as string | null, customer: ANA, price: 100000, keep: 20000, commission: 20000,
  rate_display: '20%', arrived: 0, code: CODE, collect_with: TO_BANK as object | null, to: TO_VAULT as object | null, since: null as string | null, is_late: false,
  only_customer_says: false, can_say_paid: false, owes: 0, pay_back_to: null as object | null,
};
const COLLECTED = { name: BRUNO, has: 0, before: null as string | null, until: null as string | null, can_say_paid: false };

interface Case { order?: object; gold?: Partial<typeof GOLD>; collected?: Partial<typeof COLLECTED>; pay_to?: object | null }

/** The order as each one gets it from the API. */
function seenBy(who: Who, { order = {}, gold = {}, collected = {}, pay_to = TO_BANK }: Case) {
  const shown: Record<string, unknown> = { ...ORDER, ...order };
  const isAdmin = ['admin', 'orders', 'both'].includes(who);
  if (who === 'customer' || isAdmin) Object.assign(shown, { verification_code: CODE, pay_to, payment_due_at: at(20), collected_by: { ...COLLECTED, ...collected } });
  if (who === 'advertiser' || isAdmin) shown.hand_over = { ...GOLD, ...gold };
  return shown;
}

interface Server {
  answers: Record<string, unknown>;
  sent: { path: string; body: unknown }[];
  /** What a POST answers, by its path. */
  replies: Record<string, unknown>;
  refuse?: { status: number; detail: string };
  asked: string[];
  socket?: WebSocketRoute;
}

async function open(page: Page, who: Who, path: string, answers: Record<string, unknown> = {}, width = 1440): Promise<Server> {
  const server: Server = { answers, sent: [], replies: {}, asked: [] };
  await page.setViewportSize({ width, height: 900 });
  await page.routeWebSocket('**/ws/orders', (ws) => { server.socket = ws; });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/auth/me') {
      return route.fulfill({ json: { discord_avatar: null, is_guild_member: true, has_seen_walkthrough: true, is_banned: false, ...PEOPLE[who] } });
    }
    if (['POST', 'PATCH', 'DELETE'].includes(route.request().method())) {
      server.sent.push({ path: pathname, body: route.request().postDataJSON() });
      if (server.refuse) return route.fulfill({ status: server.refuse.status, json: { detail: server.refuse.detail } });
      return route.fulfill({ json: server.replies[pathname] ?? { success: true } });
    }
    server.asked.push(pathname);
    if (pathname in server.answers) return route.fulfill({ json: server.answers[pathname] });
    if (pathname === '/admin/stats') return route.fulfill({ json: { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 } });
    return path === '/dashboard' ? route.fulfill({ status: 404, json: { detail: 'Not mocked' } }) : route.fulfill({ json: [] });
  });
  await page.goto(path);
  return server;
}

const lookup = (page: Page, who: Who, what: Case, width?: number) =>
  open(page, who, '/lookup?order=WOW-0012', { '/orders/lookup/WOW-0012': seenBy(who, what) }, width);

const fits = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'nothing goes out of the page').toBe(true);

const gold = (page: Page) => page.getByRole('region', { name: 'The gold of this order' });

// ------------------------------------------------------------------------------------------------ the states

const SINCE = { since: at(-2), before: at(22), collect_with: null };
const LATE = { since: at(-30), before: at(-6), collect_with: null, is_late: true };
const CANCELLED = { status: 'cancelled' }, ENDED = { is_cancelled: true, keep: 0 };
const MARKED = { payment_submitted_at: at(-2) };

/** Each state, with what the advertiser and the customer read of it, and the buttons that they have. */
const STATES: Record<string, { what: Case; advertiser: string[]; button?: string; customer: (string | RegExp)[]; not?: string[]; customerButton?: string }> = {
  'nobody has paid': {
    what: {}, button: 'I Have the Gold',
    advertiser: [`Collect 100,000g from ${ANA} with ${BANK}-${REALM} (EU Horde). They whisper you the code ${CODE}.`,
      'You keep 20,000g (20%) and hand over 80,000g to an admin. The order starts then.'],
    customer: [`Trade 100,000g to ${BANK}-${REALM} (EU Horde), the character of ${BRUNO}, your advertiser`,
      `Pay only this amount, and only to this character. ${BRUNO} hands your gold to an admin, and your order starts then.`],
    customerButton: 'I Sent the Gold',
  },
  'the advertiser has the gold': {
    what: { order: MARKED, gold: { state: 'to_hand_over', ...SINCE }, collected: { has: 100000, before: SINCE.before } }, button: 'I Handed It Over',
    advertiser: ['Hand over 80,000g before', `Trade it to ${VAULT}-${REALM} (EU Horde) and whisper the code ${CODE}, or mail it with the code as the subject, or let the addon do it.`,
      'You keep 20,000g: it is your commission.'],
    customer: [new RegExp(`Paid to ${BRUNO} — ${BRUNO} hands your gold to an admin, and has until`), `100,000g, to ${BRUNO}`,
      `You can also cancel it: an admin gives your gold back to you when ${BRUNO} hands it over.`],
    not: ['How to Pay:', 'Awaiting admin confirmation'],
  },
  'only the customer says so': {
    what: { order: MARKED, gold: { state: 'to_hand_over', ...SINCE, only_customer_says: true }, collected: { has: 100000, before: SINCE.before } }, button: 'I Handed It Over',
    advertiser: [`${ANA} says that they paid you. If they did not, tell an admin with /ticket before`], customer: [],
  },
  'a part arrived': {
    what: { order: { ...MARKED, gold_paid: 50000 }, gold: { state: 'to_hand_over', ...SINCE, arrived: 50000, left: 30000 }, collected: { has: 50000, before: SINCE.before } },
    button: 'I Handed It Over', advertiser: ['An admin has 50,000g. 30,000g is left to hand over.', 'Hand over 30,000g before'], customer: [`100,000g, to ${BRUNO}`],
  },
  'they are late': {
    what: { order: { payment_submitted_at: at(-30) }, gold: { state: 'to_hand_over', ...LATE }, collected: { has: 100000, before: LATE.before } }, button: 'I Handed It Over',
    advertiser: ['Hand it over now: you can collect other orders again when an admin writes it down.'],
    customer: [new RegExp(`${BRUNO} had until .* to hand your gold to an admin. Tell us with /ticket in Discord.`)],
  },
  'nobody receives it': {
    what: { order: MARKED, gold: { state: 'to_hand_over', ...SINCE, to: null }, collected: { has: 100000, before: SINCE.before } }, button: 'I Handed It Over',
    advertiser: ['An admin will tell you which character receives it.'], customer: [],
  },
  'they handed it over': {
    what: { order: MARKED, gold: { state: 'handed_over', ...SINCE }, collected: { has: 100000, before: SINCE.before } },
    advertiser: ['You said that you handed it over. An admin is checking it.'], customer: [new RegExp(`Paid to ${BRUNO}`)],
  },
  'they handed it over late': {
    what: { order: { payment_submitted_at: at(-30) }, gold: { state: 'handed_over', ...LATE }, collected: { has: 100000, before: LATE.before } },
    advertiser: ['An admin is checking it.', 'You said it when its day had passed, so you can collect other orders again when an admin writes it down.'],
    customer: [new RegExp(`Paid to ${BRUNO}`)],
  },
  'an admin has it': {
    what: { order: { status: 'confirmed', gold_paid: 100000 }, gold: { state: 'arrived', arrived: 80000, kept: 20000, left: 0, collect_with: null } },
    advertiser: ['An admin has the 80,000g. Your commission of 20,000g is paid: you kept it.'], customer: ['Payment Confirmed'], not: ['How to Pay:', `to ${BRUNO}`],
  },
  'they kept a part': {
    what: { order: { status: 'confirmed', gold_paid: 100000 }, gold: { state: 'arrived', arrived: 90000, kept: 10000, left: 0, collect_with: null } },
    advertiser: ['An admin has the 90,000g. You kept 10,000g of your commission, and the other 10,000g is paid to you when the order is completed.'], customer: [],
  },
  'an admin collects it now': {
    what: { pay_to: TO_VAULT, gold: { state: 'moved', code: undefined, collect_with: null, can_say_paid: true }, collected: { until: at(-1), can_say_paid: true } }, button: 'I Have the Gold',
    advertiser: ['An admin collects this order now. Do not take its gold. Your commission is paid to you when it is completed.'],
    customer: [new RegExp(`Until .* this order was paid to ${BRUNO}. If you had paid them already, do not pay again: say it here.`), `Trade 100,000g to ${VAULT}-${REALM} (EU Horde)`],
    not: ['your advertiser'], customerButton: 'I Had Already Paid',
  },
  'it was cancelled with the gold': {
    what: { order: { ...CANCELLED, ...MARKED }, gold: { state: 'to_hand_over', ...SINCE, ...ENDED, left: 100000 }, collected: { has: 100000, before: SINCE.before } }, button: 'I Handed It Over',
    advertiser: ['This order was cancelled, so its customer gets everything back.', 'Hand over all 100,000g before', 'If you keep your 20,000g, you owe them, and they come off your next commissions.'],
    customer: ['Gold with your advertiser', `${BRUNO} hands it to an admin, and an admin gives it back to you in the game, with a code to confirm that you have it.`],
  },
  'it was cancelled and it can still be said': {
    what: { order: CANCELLED, gold: { state: 'closed', ...ENDED, can_say_paid: true, collect_with: null }, collected: { can_say_paid: true } }, button: 'I Have the Gold',
    advertiser: ['This order was cancelled. Do not take its gold.'], customer: ['Order Cancelled', `Had you already paid ${BRUNO}?`], customerButton: 'I Had Already Paid',
  },
  'an admin took it and then it was cancelled': {
    what: { order: CANCELLED, pay_to: TO_VAULT, gold: { state: 'closed', ...ENDED, can_say_paid: true, collect_with: null }, collected: { until: at(-1), can_say_paid: true } },
    button: 'I Have the Gold', advertiser: ['This order was cancelled. Do not take its gold.'],
    customer: ['Order Cancelled', `Had you already paid ${BRUNO}?`], not: ['do not pay again'], customerButton: 'I Had Already Paid',
  },
  'an admin closed it': {
    what: { order: { ...CANCELLED, payment_rejection_reason: 'It was another order' }, gold: { state: 'closed', ...ENDED, collect_with: null } },
    advertiser: ['This order was cancelled. Do not take its gold.'],
    customer: ['An admin closed it: It was another order. If you paid and do not have your gold back, tell us with /ticket in Discord.'],
  },
  'it was cancelled after the hand-over': {
    what: {
      order: { ...CANCELLED, gold_paid: 100000, refund: { status: 'pending', amount: 100000, sent_at: null, expires_at: null, confirmed_at: null } },
      gold: { state: 'arrived', ...ENDED, arrived: 80000, kept: 20000, left: 0, owes: 35000, pay_back_to: TO_VAULT, collect_with: null },
    },
    advertiser: ['The 20,000g that you kept count as gold that was already paid to you.',
      `You owe 35,000g in all. It comes off your next commissions. To pay it back now, trade or mail it to ${VAULT}-${REALM}, and tell an admin.`],
    customer: ['Pending Refund'],
  },
};

for (const width of WIDTHS) {
  for (const [name, { what, advertiser, button, customer, not = [], customerButton }] of Object.entries(STATES)) {
    test(`${name}: each one reads what is theirs, at ${width} px`, async ({ page }) => {
      await lookup(page, 'advertiser', what, width);
      for (const text of advertiser) await expect(gold(page)).toContainText(text);
      // The buttons of the addon are in addon.spec.ts
      await expect(gold(page).getByRole('button').filter({ hasNotText: 'Addon' })).toHaveCount(button ? 1 : 0);
      if (button) await expect(gold(page).getByRole('button', { name: button })).toBeVisible();
      await expect(page.getByText('How to Pay:')).toHaveCount(0);
      await fits(page);
    });

    test(`${name}: the customer reads where their gold is, at ${width} px`, async ({ page }) => {
      await lookup(page, 'customer', what, width);
      await expect(page.getByRole('heading', { name: 'WOW-0012' })).toBeVisible();
      for (const text of customer) await expect(page.getByText(text).first()).toBeVisible();
      for (const text of not) await expect(page.getByText(text)).toHaveCount(0);
      await expect(gold(page)).toHaveCount(0);
      for (const commission of ['20,000g', '80,000g']) await expect(page.getByText(commission)).toHaveCount(0);
      if (customerButton) await expect(page.getByRole('button', { name: customerButton })).toBeVisible();
      await fits(page);
    });
  }

  test(`a booster reads when it starts, and nothing of who has the gold, at ${width} px`, async ({ page }) => {
    await lookup(page, 'booster', STATES['the advertiser has the gold'].what, width);

    await expect(page.getByText('This order starts when an admin has its gold.')).toBeVisible();
    for (const text of [BRUNO, CODE, 'your gold trade']) await expect(page.getByText(text)).toHaveCount(0);
    await fits(page);
  });
}

// ------------------------------------------------------------------------------------------------ what they say

/** Somebody else does something with the order, and the open page reads it by itself. */
async function becomes(server: Server, who: Who, what: Case) {
  await expect.poll(() => server.socket !== undefined).toBe(true);
  server.answers['/orders/lookup/WOW-0012'] = seenBy(who, what);
  server.socket!.send(JSON.stringify({ type: 'order_update', data: { order_id: 'order-1', order_number: 'WOW-0012' } }));
}

test('the customer says that they paid the character that the page showed', async ({ page }) => {
  const server = await lookup(page, 'customer', {});
  server.replies['/orders/order-1/submit-payment'] = seenBy('customer', STATES['the advertiser has the gold'].what);

  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await expect(page.getByRole('alertdialog')).toHaveText('Have you made the trade for order WOW-0012 in the game? Say it only if you did.Yes, I Sent ItCancel');
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();

  await expect(page.getByText(`Paid to ${BRUNO}`)).toBeVisible();
  // It goes on being true if an admin has taken the order since the page was opened
  expect(server.sent).toEqual([{ path: '/orders/order-1/submit-payment', body: { paid_advertiser: true } }]);
});

test('the customer says afterwards that they had paid, and reads why not', async ({ page }) => {
  const server = await lookup(page, 'customer', STATES['an admin collects it now'].what);
  server.refuse = { status: 409, detail: 'An admin has looked at the gold of this order already. Tell them with /ticket in Discord.' };

  await page.getByRole('button', { name: 'I Had Already Paid' }).click();
  // Next to the button that was pressed, and not in How to Pay
  await expect(page.getByRole('alert').filter({ hasText: 'An admin has looked at the gold' })).toHaveCount(1);
  await expect(page.locator('div').filter({ has: page.getByRole('button', { name: 'I Had Already Paid' }) }).last().getByRole('alert')).toBeVisible();
  server.refuse = undefined;
  server.replies['/orders/order-1/submit-payment'] = seenBy('customer', STATES['the advertiser has the gold'].what);
  await page.getByRole('button', { name: 'I Had Already Paid' }).click();

  await expect(page.getByText(`Paid to ${BRUNO}`)).toBeVisible();
  expect(server.sent[1].body).toEqual({ paid_advertiser: true });
});

test('the reason of the other button is not in the box of whoever had already paid', async ({ page }) => {
  const server = await lookup(page, 'customer', STATES['an admin collects it now'].what);
  server.refuse = { status: 400, detail: 'Order is not in pending status' };

  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();

  await expect(page.getByRole('alert').filter({ hasText: 'Order is not in pending status' })).toHaveCount(1);
  expect(server.sent[0].body).toBeNull();  // as in any order
});

test('the question of the customer closes when an admin collects the order meanwhile', async ({ page }) => {
  const server = await lookup(page, 'customer', {});
  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await expect(page.getByRole('alertdialog')).toBeVisible();

  await becomes(server, 'customer', STATES['an admin collects it now'].what);

  // Whom she had paid is another question now
  await expect(page.getByText('If you had paid them already, do not pay again: say it here.')).toBeVisible();
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('Have you made the trade for order WOW-0012 in the game?');
  expect(server.sent).toEqual([]);
});

for (const [state, button, then, says] of [
  ['nobody has paid', 'I Have the Gold', 'the advertiser has the gold', 'Hand over 80,000g before'],
  ['the advertiser has the gold', 'I Handed It Over', 'a part arrived', 'Hand over 30,000g before'],
] as const) {
  test(`the question of ${button} closes when it is about something else`, async ({ page }) => {
    const server = await lookup(page, 'advertiser', STATES[state].what);
    await gold(page).getByRole('button', { name: button }).click();
    await expect(page.getByRole('alertdialog')).toBeVisible();

    await becomes(server, 'advertiser', STATES[then].what);

    await expect(gold(page)).toContainText(says);
    await expect(page.getByRole('alertdialog')).toHaveCount(0);
    await expect(gold(page).getByRole('button', { name: 'I Handed It Over' })).toBeVisible();
    expect(server.sent).toEqual([]);
  });
}

test('whoever cancels reads what happens with the gold', async ({ page }) => {
  await lookup(page, 'customer', {});
  await page.getByRole('button', { name: 'Cancel this order' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(`If you have already paid ${BRUNO}, press I Sent the Gold first, so that we know that your gold has to come back.`);

  await page.unrouteAll();
  await lookup(page, 'customer', STATES['the advertiser has the gold'].what);
  await page.getByRole('button', { name: 'Cancel this order' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(`${BRUNO} has your 100,000g. They hand it to an admin, who gives it back to you.`);
});

for (const [state, button, path, body] of [
  ['nobody has paid', 'I Have the Gold', '/orders/order-1/submit-payment', { paid_advertiser: true }],
  ['the advertiser has the gold', 'I Handed It Over', '/orders/order-1/handed-over', null],
] as const) {
  test(`the advertiser says it with ${button}, and is asked first`, async ({ page }) => {
    const server = await lookup(page, 'advertiser', STATES[state].what);
    server.replies[path] = seenBy('advertiser', STATES['they handed it over'].what);

    await gold(page).getByRole('button', { name: button }).click();
    await gold(page).getByRole('button', { name: 'Not Yet' }).click();
    await expect.poll(() => server.sent).toEqual([]);
    await gold(page).getByRole('button', { name: button }).click();
    await gold(page).getByRole('button', { name: 'Yes', exact: true }).click();

    await expect(gold(page)).toContainText('An admin is checking it.');
    expect(server.sent).toEqual([{ path, body }]);
  });
}

// ---------------------------------------------------------------------------------------------------- they book

const EARNINGS = {
  total_orders: 3, completed_orders: 2, total_gold_generated: 300000, commissions: { not_done: 0, waiting: 0, paid: 40000 }, paid_out: 40000, unpaid: 0, owes: 0,
  pay_back_to: null as object | null, to_hand_over: { gold: 0, orders: 0 }, collects_in: [] as object[], current_tier: 'Silver', current_rate: 0.2, current_rate_display: '20%',
};
const booking = (page: Page, collects_in: object[], width?: number) => open(page, 'advertiser', '/advertiser/create', {
  '/advertiser/earnings': { ...EARNINGS, collects_in }, '/marketing/bundles': { bundles: [] },
}, width);
const collector = (page: Page, name: string) => page.getByRole('group', { name: 'Who collects the gold?' }).getByRole('radio', { name: new RegExp(`^${name}`) });

async function book(page: Page) {
  await page.getByPlaceholder('123456789012345678').fill('900000000000000001');
  await page.getByLabel('Region *').selectOption('eu');
  await page.getByLabel('Faction *').selectOption('horde');
  const texts = page.locator('form input[type="text"]');
  await texts.nth(2).fill('Ánnabél');
  await texts.nth(3).fill('Draenor');
  await page.getByRole('spinbutton').fill('100000');
}

for (const width of WIDTHS) {
  test(`whoever may collect says who does it, at ${width} px`, async ({ page }) => {
    const server = await booking(page, [TO_BANK], width);
    server.replies['/advertiser/orders'] = { id: 'order-1', order_number: 'WOW-0012', status: 'pending', total_gold: 100000, message: '' };
    await book(page);
    await expect(collector(page, 'An admin')).toBeChecked();
    await expect(page.getByText('Your commission of 20,000g is paid to you when the order is completed.')).toBeVisible();

    await collector(page, 'Me').check();
    await expect(page.getByText(`Your customer pays ${BANK}-${REALM}. You keep 20,000g and hand over 80,000g to an admin within 24 hours. The order starts then.`)).toBeVisible();
    await fits(page);
    await page.getByRole('button', { name: 'Book Order' }).click();

    await expect(page.getByRole('link', { name: 'WOW-0012' })).toHaveAttribute('href', '/lookup?order=WOW-0012');
    expect(server.sent[0].body).toMatchObject({ advertiser_collects: true, region: 'eu', faction: 'horde', total_gold: 100000 });
  });
}

test('in a place where they may not, an admin collects it', async ({ page }) => {
  const server = await booking(page, [TO_BANK]);
  await book(page);
  await collector(page, 'Me').check();

  await page.getByLabel('Region *').selectOption('us');

  await expect(collector(page, 'Me')).toBeDisabled();
  await expect(collector(page, 'An admin')).toBeChecked();
  await expect(page.getByText('You cannot collect in US Horde: an admin has to allow it.')).toBeVisible();
  await page.getByRole('button', { name: 'Book Order' }).click();
  await expect.poll(() => server.sent.length).toBe(1);
  expect(server.sent[0].body).not.toHaveProperty('advertiser_collects');
});

test('whoever may not collect anywhere is not asked', async ({ page }) => {
  await booking(page, []);
  await book(page);

  await expect(page.getByText('Your commission:')).toBeVisible();
  await expect(page.getByText('Who collects the gold?')).toHaveCount(0);
});

// --------------------------------------------------------------------------------------------- their own pages

const LISTED = {
  id: 'order-1', order_number: 'WOW-0012', service_name: 'Mythic+ 10 Carry', customer_name: ANA, booster_name: null, status: 'pending', total_gold: 100000, gold_paid: 0,
  advertiser_cut: 20000, commission_state: 'not_done', commission_paid: 0, commission_rate: 0.2, commission_rate_display: '20%', character_name: 'Ánnabél', character_realm: REALM, ...EU_HORDE, created_at: at(-2), completed_at: null,
};
const SUMMARY = { state: 'to_hand_over', is_cancelled: false, kept: 0, left: 80000, before: at(22) };

test('the list of their orders says what to do with the gold', async ({ page }) => {
  const orders = [
    { ...LISTED, hand_over: SUMMARY }, { ...LISTED, id: 'o-2', order_number: 'WOW-0013', hand_over: { ...SUMMARY, state: 'handed_over' } },
    { ...LISTED, id: 'o-3', order_number: 'WOW-0014', status: 'completed', hand_over: { ...SUMMARY, state: 'arrived', kept: 20000, left: 0 } }, { ...LISTED, id: 'o-4', order_number: 'WOW-0015' },
  ];
  await open(page, 'advertiser', '/advertiser/orders', {
    '/advertiser/orders': { orders, total: 4, page: 1, page_size: 20 }, '/advertiser/earnings': { ...EARNINGS, to_hand_over: { gold: 80000, orders: 1 } },
  });
  const row = (number: string) => page.getByRole('row').filter({ hasText: number });

  await expect(row('WOW-0012').getByRole('link', { name: 'Hand over 80,000g' })).toHaveAttribute('href', '/lookup?order=WOW-0012');
  await expect(row('WOW-0013')).toContainText('Being checked');
  await expect(row('WOW-0014')).toContainText('Kept 20,000g');
  await expect(row('WOW-0015').getByRole('link')).toHaveText(['WOW-0015']); // nothing to do: only its number, which opens it
  await expect(page.getByText('To Hand Over')).toBeVisible();
  await expect(page.getByText('80,000g, 1 order')).toBeVisible();
});

for (const width of WIDTHS) {
  test(`their payments say what each one was, and what they owe, at ${width} px`, async ({ page }) => {
    const payment = { id: 'p-1', amount: 20000, status: 'confirmed', admin_name: 'Boss', created_at: at(-9), sent_at: at(-9), confirmed_at: at(-9), expires_at: at(9), is_expired: false };
    await open(page, 'advertiser', '/advertiser/earnings', {
      '/advertiser-payments/my-payments': {
        pending: [], total_earned: 7000, confirmed: [
          { ...payment, kind: 'kept', kept_order_number: 'WOW-0012', kept_order_cancelled: true }, { ...payment, id: 'p-2', kind: 'paid_back', amount: -5000 },
          { ...payment, id: 'p-3', kind: 'payout', amount: 7000 }, { ...payment, id: 'p-4', kind: 'paid_back', amount: -2000, kept_order_number: 'WOW-0014' },
        ],
      },
      '/advertiser/earnings': { ...EARNINGS, owes: 15000, pay_back_to: TO_VAULT },
    }, width);

    await expect(page.getByText('Kept from WOW-0012, which was cancelled')).toBeVisible();
    await expect(page.getByText('Paid back', { exact: true })).toBeVisible();
    await expect(page.getByText('-5,000g')).toBeVisible();
    await expect(page.getByText('Paid back, kept from WOW-0014', { exact: true })).toBeVisible();
    await expect(page.getByText(`You owe 15,000g in all. It comes off your next commissions. To pay it back now, trade or mail it to ${VAULT}-${REALM}`)).toBeVisible();
    await expect(page.getByText('You Owe', { exact: true })).toBeVisible();
    await expect(page.getByText('Waiting to be paid', { exact: true })).toHaveCount(0);
    await fits(page);
  });
}

test('what an admin writes down shows by itself in the pages of the advertiser', async ({ page }) => {
  const answers: Record<string, unknown> = {
    '/advertiser/orders': { orders: [{ ...LISTED, hand_over: SUMMARY }], total: 1, page: 1, page_size: 20 }, '/advertiser/earnings': { ...EARNINGS, to_hand_over: { gold: 80000, orders: 1 } },
  };
  const server = await open(page, 'advertiser', '/advertiser/orders', answers);
  await expect(page.getByRole('link', { name: 'Hand over 80,000g', exact: true })).toBeVisible();
  await expect.poll(() => server.socket !== undefined).toBe(true);

  answers['/advertiser/orders'] = { orders: [{ ...LISTED, status: 'confirmed', hand_over: { ...SUMMARY, state: 'arrived', kept: 20000, left: 0 } }], total: 1, page: 1, page_size: 20 };
  answers['/advertiser/earnings'] = EARNINGS;
  server.socket!.send(JSON.stringify({ type: 'order_update', data: { order_id: 'order-1', order_number: 'WOW-0012' } }));

  await expect(page.getByText('Kept 20,000g')).toBeVisible();
  await expect(page.getByText('To Hand Over')).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ Gold Receivers

const RECEIVERS = '/admin/gold-receivers';
const RECEIVER = { id: 'r-1', ...EU_HORDE, character_name: VAULT, character_realm: REALM, is_active: true, is_shown: true, advertiser: null };
const THEIRS = { ...RECEIVER, id: 'r-2', character_name: BANK, advertiser: { id: 'bruno', name: BRUNO } };

for (const width of WIDTHS) {
  test(`an admin lets an advertiser collect in a place, at ${width} px`, async ({ page }) => {
    const answers: Record<string, unknown> = { [RECEIVERS]: { receivers: [RECEIVER], missing: [], advertisers: [{ id: 'bruno', name: BRUNO }, { id: 'clara', name: 'Clara' }] } };
    const server = await open(page, 'admin', '/admin/payments/receivers', answers, width);
    const list = page.getByRole('region', { name: 'Advertisers Who Collect' });
    await expect(list).toContainText('No advertiser collects gold.');

    await list.getByRole('button', { name: 'Let an advertiser collect' }).click();
    await list.getByLabel('Advertiser', { exact: true }).selectOption({ label: BRUNO });
    await list.getByLabel('Region').selectOption('eu');
    await list.getByLabel('Faction').selectOption('horde');
    await list.getByLabel('Character name').fill(BANK);
    await list.getByLabel('Realm').fill(REALM);
    answers[RECEIVERS] = { receivers: [RECEIVER, THEIRS], missing: [], advertisers: [] };
    await list.getByRole('button', { name: 'Add character' }).click();

    await expect(list.getByRole('listitem')).toContainText([`${BRUNO} · EU Horde · Shown to their customers`]);
    expect(server.sent).toEqual([{ path: RECEIVERS, body: { ...EU_HORDE, character_name: BANK, character_realm: REALM, advertiser_id: 'bruno' } }]);
    // The place has only the one of the platform
    await expect(page.getByRole('region', { name: 'EU Horde', exact: true })).not.toContainText(BANK);
    await fits(page);
    await list.getByRole('button', { name: `Remove ${BANK}-${REALM}` }).click();
    await expect(page.getByRole('alertdialog')).toContainText(
      `${BRUNO} will not collect in EU Horde any more: their orders there that nobody has paid will be paid to an admin.`);
  });
}

// ----------------------------------------------------------------------------------------------- Advertiser Payouts

const ROW = {
  id: 'order-1', order_number: 'WOW-0012', status: 'pending', service_name: 'Mythic+ 10 Carry', character_name: 'Ánnabél', character_realm: REALM, ...EU_HORDE, total_gold: 100000,
  service_id: 'service-1' as string | null, bundle_id: null as string | null, booster_id: null as string | null, required_boosters: 1, gold_paid: 0, created_at: at(-40), customer: ANA, advertiser: { id: 'bruno', name: BRUNO, is_advertiser: true, is_banned: false }, refund: null as object | null,
  hand_over: { ...GOLD, state: 'to_hand_over', ...LATE },
};
const EARNER = {
  id: 'bruno', discord_username: BRUNO, discord_avatar: null, advertiser_tier: 'silver', is_advertiser: true, is_banned: false, total_earnings: 60000, total_paid: 40000, unpaid: 20000,
  had: 40000, owes: 0, completed_orders: 3, in_progress_orders: 0, unpaid_order_ids: ['o-9'], waiting: 20000, waiting_order_ids: ['o-9'],
};
const pays = (page: Page, rows: object[], advertisers: object[], who: Who = 'clerk', width?: number) => {
  const answers: Record<string, unknown> = {
    '/admin/hand-overs': { orders: rows }, '/admin/advertiser-earnings': { orders: [], advertisers }, '/advertiser-payments': { payments: [], total: 0 },
  };
  return open(page, who, '/admin/payments/advertiser', answers, width);
};
const withThem = (page: Page) => page.getByRole('region', { name: 'Gold With Advertisers' });
const listed = (page: Page, number = 'WOW-0012') => withThem(page).getByRole('listitem', { name: number });

for (const width of WIDTHS) {
  test(`whoever only manages the payments does all of it in Advertiser Payouts, at ${width} px`, async ({ page }) => {
    const server = await pays(page, [ROW], [EARNER], 'clerk', width);

    await expect(listed(page)).toContainText('80,000g has to come');
    await expect(listed(page)).toContainText(`WOW-0012 of ${ANA}`);
    await expect(listed(page)).toContainText('Has the gold');
    await expect(listed(page)).toContainText('The owner of the website can give you “Manage Orders” in Users.');
    await fits(page);

    await listed(page).getByRole('button', { name: 'Record Payment' }).click();
    const form = page.getByRole('form', { name: 'Record Payment' });
    await expect(form).toContainText(`${ANA} pays 100,000g. ${BRUNO} keeps 20,000g and hands over 80,000g. If less arrives, the order goes on waiting for the rest.`);
    await expect(form.getByLabel('Gold that arrived')).toHaveValue('');
    await expect(form.getByLabel('Character that received it')).toHaveValue(VAULT);
    await expect(form.getByRole('radio', { checked: true })).toHaveCount(0);
    const save = form.getByRole('button', { name: 'Record Payment' });
    await form.getByLabel('Gold that arrived').fill('80000');
    await form.getByLabel('Code that came with the gold').fill(CODE);
    await expect(save).toBeDisabled();  // nobody has said who gave it
    await form.getByRole('radio', { name: `${BRUNO}, its advertiser` }).check();
    await form.getByLabel('How it came').selectOption('mail');
    await fits(page);
    await save.click();

    await expect(form).toHaveCount(0);
    expect(server.sent).toEqual([{ path: '/transactions', body: {
      order_id: 'order-1', type: 'payment', gold_amount: 80000, character_received: VAULT, realm_received: REALM, payment_method: 'mail', given_by: 'advertiser',
      arrived_before: 0, payment_code: CODE,
    } }]);
    expect(server.asked).not.toContain('/orders/order-1');  // they cannot open it
  });
}

test('gold of the customer says what changes, and the reason of a refusal is read', async ({ page }) => {
  const server = await pays(page, [ROW], []);
  server.refuse = { status: 409, detail: '40,000g of this order was written down a moment ago. Look at it again before you write more.' };
  await listed(page).getByRole('button', { name: 'Record Payment' }).click();
  const form = page.getByRole('form', { name: 'Record Payment' });

  await form.getByRole('radio', { name: `${ANA}, its customer` }).check();
  await expect(form).toContainText(`${BRUNO} does not collect this order any more: what is left is paid to you, and their commission is paid when it is completed.`);
  await form.getByLabel('Gold that arrived').fill('40000');
  await form.getByRole('checkbox', { name: /It came without a code/ }).check();
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(form.getByRole('alert')).toHaveText('40,000g of this order was written down a moment ago. Look at it again before you write more.');
  expect(server.sent[0].body).toMatchObject({ given_by: 'customer', without_code: true });
});

test('whoever is told that a part was written down meanwhile looks at it, and writes the rest', async ({ page }) => {
  const server = await pays(page, [ROW], []);
  await listed(page).getByRole('button', { name: 'Record Payment' }).click();
  const form = page.getByRole('form', { name: 'Record Payment' }), save = form.getByRole('button', { name: 'Record Payment' });
  const giver = form.getByRole('radio', { name: `${BRUNO}, its advertiser` }), amount = form.getByLabel('Gold that arrived');
  await giver.check();
  await amount.fill('40000');
  await form.getByLabel('Code that came with the gold').fill(CODE);
  server.refuse = { status: 409, detail: '40,000g of this order was written down a moment ago. Look at it again before you write more.' };
  server.answers['/admin/hand-overs'] = { orders: [{ ...ROW, gold_paid: 40000, hand_over: { ...ROW.hand_over, arrived: 40000, left: 40000 } }] };
  await save.click();

  await expect(form.getByRole('alert')).toContainText('was written down a moment ago');
  await expect(form).toContainText(`40,000g has to come from ${BRUNO}.`);
  await expect(amount).toHaveValue('');  // the 40,000g of before can be the ones that are there
  await expect(save).toBeDisabled();
  server.refuse = undefined;
  await giver.check();
  await amount.fill('30000');
  await save.click();

  await expect(form).toHaveCount(0);
  expect(server.sent.map(({ body }) => body)).toMatchObject([{ gold_amount: 40000, arrived_before: 0 }, { gold_amount: 30000, arrived_before: 40000 }]);
});

/** The next POST to this path is saved, and its answer is lost. */
const loses = (page: Page, path: string, saves: () => void) => page.route((url) => url.pathname === path, (route) => {
  if (route.request().method() !== 'POST') return route.fallback();
  saves();
  return route.abort('connectionreset');
});
const LOST = 'No answer came, so this gold may be written down already. Look at what there is now before you write more.';

test('a part whose answer was lost may be written down already, and the form says how much is', async ({ page }) => {
  const server = await pays(page, [ROW], []);
  await loses(page, '/transactions', () => {
    server.answers['/admin/hand-overs'] = { orders: [{ ...ROW, gold_paid: 40000, hand_over: { ...ROW.hand_over, arrived: 40000, left: 40000 } }] };
  });
  await listed(page).getByRole('button', { name: 'Record Payment' }).click();
  const form = page.getByRole('form', { name: 'Record Payment' });
  await form.getByRole('radio', { name: `${BRUNO}, its advertiser` }).check();
  await form.getByLabel('Gold that arrived').fill('40000');
  await form.getByLabel('Code that came with the gold').fill(CODE);
  await form.getByRole('button', { name: 'Record Payment' }).click();

  await expect(form.getByRole('alert')).toHaveText(LOST);
  await expect(form.getByRole('group', { name: 'Whose gold it is' })).toContainText('Written down already40,000g');
  await expect(form.getByLabel('Gold that arrived')).toHaveValue('');
});

test('each form that is open has its own code', async ({ page }) => {
  await pays(page, [ROW, { ...ROW, id: 'order-2', order_number: 'WOW-0013' }], []);
  for (const number of ['WOW-0012', 'WOW-0013']) await listed(page, number).getByRole('button', { name: 'Record Payment' }).click();

  await listed(page, 'WOW-0013').getByText('Code that came with the gold').click();

  await expect(listed(page, 'WOW-0013').getByPlaceholder('PAY-…')).toBeFocused();
});

test('an order without a service says for how many boosters its roll opens', async ({ page }) => {
  const says = 'It has no service: when it is paid its roll opens at once, for 1 booster. If that is wrong, press Change Boosters Needed in its page first.';
  const others = [
    { ...ROW, id: 'order-2', order_number: 'WOW-0013' }, { ...ROW, id: 'order-3', order_number: 'WOW-0014', service_id: null, bundle_id: 'bundle-1' },
    { ...ROW, id: 'order-4', order_number: 'WOW-0015', service_id: null, booster_id: 'boris' },  // no roll opens
  ];
  await pays(page, [{ ...ROW, service_id: null, service_name: 'Custom Order' }, ...others], []);
  for (const number of ['WOW-0012', ...others.map((one) => one.order_number)]) await listed(page, number).getByRole('button', { name: 'Record Payment' }).click();

  await expect(listed(page)).toContainText(says);
  for (const { order_number } of others) await expect(listed(page, order_number)).not.toContainText('its roll opens');

  await page.unrouteAll();
  await pays(page, [{ ...CANCELLED_ROW, service_id: null }], []);
  await listed(page).getByRole('button', { name: 'Record Payment' }).click();
  await expect(page.getByRole('form', { name: 'Record Payment' })).not.toContainText('its roll opens');
});

const CANCELLED_ROW = { ...ROW, status: 'cancelled', hand_over: { ...ROW.hand_over, ...ENDED, left: 100000, state: 'handed_over', is_late: false } };

for (const [button, what, row, title] of [
  ['It Did Not Arrive', 'not_arrived', { ...ROW, hand_over: { ...ROW.hand_over, state: 'handed_over', is_late: false } }, 'It Did Not Arrive'],
  ['Nobody Paid', 'not_paid', ROW, 'Nobody Paid'], ['No Gold to Give Back', 'not_paid', CANCELLED_ROW, 'No Gold to Give Back'],
  ['Refund From the Platform', 'covered', CANCELLED_ROW, 'Refund From the Platform'],
] as const) {
  test(`an admin says why with ${button}`, async ({ page }) => {
    const server = await pays(page, [row], []);

    await listed(page).getByRole('button', { name: button }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog.getByRole('heading', { name: title })).toBeVisible();
    if (what === 'covered') await expect(dialog).toContainText(`Do it only if you know that ${ANA} paid: a screenshot of the trade, or ${BRUNO} said that they have the gold.`);
    if (button === 'No Gold to Give Back') await expect(dialog).toContainText(`Ask ${ANA} first if they have it.`);
    await expect(dialog.getByRole('button', { name: 'Confirm' })).toBeDisabled();
    await dialog.getByLabel('Reason').fill('I looked in the mail');
    await dialog.getByRole('button', { name: 'Confirm' }).click();

    await expect(dialog).toHaveCount(0);
    expect(server.sent).toEqual([{ path: '/admin/hand-overs/WOW-0012', body: { what, reason: 'I looked in the mail' } }]);
  });
}

/** The words of the API. */
const another = readFileSync('../backend/app/permissions.py', 'utf8').match(/^GOLD_OF_YOUR_OWN = "(.+?)"/m)![1];

test('the gold of their own order is of another admin', async ({ page }) => {
  const back = { status: 'pending', amount: 100000, sent_at: null, expires_at: null, confirmed_at: null };
  await pays(page, [
    { ...ROW, customer_id: 'clerk' }, { ...ROW, id: 'order-2', order_number: 'WOW-0013', customer_id: 'ana', advertiser: { ...ROW.advertiser, id: 'clerk' } },
    { ...CANCELLED_ROW, id: 'order-3', order_number: 'WOW-0014', customer_id: 'clerk', refund: back, hand_over: { ...CANCELLED_ROW.hand_over, since: null } },
    { ...ROW, id: 'order-4', order_number: 'WOW-0015', customer_id: 'ana' },
  ], []);

  for (const number of ['WOW-0012', 'WOW-0013', 'WOW-0014']) {
    await expect(listed(page, number)).toContainText(another);
    await expect(listed(page, number).getByRole('button')).toHaveCount(0);
  }
  await expect(listed(page, 'WOW-0015')).not.toContainText(another);
  await expect(listed(page, 'WOW-0015').getByRole('button', { name: 'Record Payment' })).toBeVisible();
});

test('a part that arrived is not one that nobody paid', async ({ page }) => {
  await pays(page, [{ ...ROW, gold_paid: 50000, hand_over: { ...ROW.hand_over, arrived: 50000, left: 30000 } }], []);

  await expect(listed(page)).toContainText('50,000g arrived');
  await expect(listed(page).getByRole('button', { name: 'Nobody Paid' })).toHaveCount(0);
});

test('an order that nobody can say any more is added with its number', async ({ page }) => {
  const server = await pays(page, [], []);
  await expect(withThem(page)).toContainText('No advertiser has gold of a customer');

  await withThem(page).getByRole('button', { name: 'Add an Order' }).click();
  await page.getByLabel('Order number').fill('wow-0012');
  await page.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('The customer paid order WOW-0012 to its advertiser, who has to hand it over from now.');
  await page.getByLabel('Reason').fill('She shows a screenshot');
  await page.getByRole('button', { name: 'Confirm' }).click();

  await expect.poll(() => server.sent).toEqual([{ path: '/admin/hand-overs/WOW-0012', body: { what: 'paid', reason: 'She shows a screenshot' } }]);
});

test('the refund of a cancelled one is given back there too', async ({ page }) => {
  const refund = { status: 'pending', amount: 100000, sent_at: null, expires_at: null, confirmed_at: null };
  const row = { ...ROW, status: 'cancelled', gold_paid: 100000, refund, hand_over: { ...GOLD, ...ENDED, state: 'arrived', arrived: 80000, kept: 20000, left: 0, owes: 20000, collect_with: null } };
  const server = await pays(page, [row], []);
  server.replies['/orders/order-1/refund/send'] = { refund: { ...refund, status: 'awaiting_confirmation', sent_at: at(0), expires_at: at(24) }, code: 'REF-ABC123' };

  await expect(listed(page)).toContainText(`${BRUNO} kept 20,000g of it, and the customer gets all of it back. They owe 20,000g now in all.`);
  await expect(listed(page).getByRole('button', { name: 'Record Payment' })).toHaveCount(0);
  await listed(page).getByRole('checkbox').check();
  await listed(page).getByRole('button', { name: 'Generate refund code' }).click();
  await expect(listed(page)).toContainText('REF-ABC123');
});

test('whoever is late is left out of Select All, and the admin decides', async ({ page }) => {
  await pays(page, [ROW], [EARNER, { ...EARNER, id: 'clara', discord_username: 'Clara' }]);
  const queued = page.locator('div').filter({ hasText: /^Payout Queue/ }).last().locator('..');

  await expect(page.getByText(/^Has 100,000g of WOW-0012 since /)).toBeVisible();
  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await expect(page.getByRole('button', { name: 'Initiate Selected (1)' })).toBeVisible();
  await expect(queued).toBeVisible();
});

test('the gold that is brought back before the order ends is written down too', async ({ page }) => {
  // What they kept is not in what they were paid until then, and it is their first order
  await pays(page, [], [{ ...EARNER, total_earnings: 0, total_paid: 0, unpaid: 0, had: 20000, completed_orders: 0 }, { ...EARNER, id: 'clara', discord_username: 'Clara', total_paid: 0, had: 0 }]);

  await page.getByRole('row').filter({ hasText: BRUNO }).click();
  await page.getByRole('button', { name: 'Write Down Gold Paid Back' }).click();
  await expect(page.getByText(`${BRUNO} owes nothing now. What is above that is commission that you pay them later.`)).toBeVisible();
  await page.getByRole('button', { name: 'Cancel' }).last().click();

  await page.getByRole('row').filter({ hasText: 'Clara' }).click();
  await expect(page.getByRole('button', { name: 'Pay Advertiser' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Write Down Gold Paid Back' })).toHaveCount(0);
});

test('what they pay back themselves is written down by another admin', async ({ page }) => {
  await pays(page, [], [{ ...EARNER, id: 'clerk', discord_username: 'Clerk', unpaid: 0 }]);

  await page.getByRole('row').filter({ hasText: 'Clerk' }).click();

  await expect(page.getByText('Another admin writes down the gold that you pay back.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Write Down Gold Paid Back' })).toHaveCount(0);
});

test('the history of the payouts says what each one was', async ({ page }) => {
  const payout = {
    id: 'p-1', advertiser_id: 'bruno', advertiser_name: BRUNO, admin_name: 'Boss', amount: 20000, status: 'confirmed', payment_code: 'ADV-1', created_at: at(-9), sent_at: at(-9),
    confirmed_at: at(-9), expires_at: at(9), notes: null, kind: 'payout', kept_order_number: null as string | null,
  };
  const server = await pays(page, [], [EARNER]);
  server.answers['/advertiser-payments'] = { total: 4, payments: [
    { ...payout, kind: 'kept', kept_order_number: 'WOW-0012' }, { ...payout, id: 'p-2', kind: 'paid_back', amount: -2000, kept_order_number: 'WOW-0014' },
    { ...payout, id: 'p-3', kind: 'paid_back', amount: -5000 }, { ...payout, id: 'p-4', amount: 7000 },
  ] };
  await page.goto('/admin/payments/advertiser?tab=history');
  const row = (gold: string) => page.getByRole('row').filter({ has: page.getByText(gold, { exact: true }) });

  await expect(row('20,000g').getByText('Kept from WOW-0012', { exact: true })).toBeVisible();
  await expect(row('-2,000g').getByText('Paid back, kept from WOW-0014', { exact: true })).toBeVisible();
  await expect(row('-5,000g').getByText('Paid back', { exact: true })).toBeVisible();
  await expect(row('7,000g')).not.toContainText(/Paid back|Kept/);
});

test('a debt is the first of the list, and the gold that is paid back is written down', async ({ page }) => {
  const debtor = { ...EARNER, id: 'dario', discord_username: 'Darío', unpaid: 0, owes: 20000, had: 60000, is_advertiser: false };
  const server = await pays(page, [{ ...ROW, advertiser: { ...ROW.advertiser, id: 'dario', name: 'Darío' } }], [EARNER, debtor]);
  server.replies['/advertiser-payments/paid-back'] = { amount: 20000, owes: 0, unpaid: 0 };
  const row = page.getByRole('row').filter({ hasText: 'Darío' });
  await expect(page.getByRole('row').nth(1)).toContainText('DaríoNot an advertiser now');
  await expect(row).toContainText('Owes 20,000g');

  await row.click();
  await page.getByRole('button', { name: 'Write Down Gold Paid Back' }).click();
  await expect(page.getByText('Darío owes 20,000g. What is above that is commission that you pay them later.')).toBeVisible();
  await expect(page.getByText(`They have 100,000g of ${ANA}. If this gold is of WOW-0012, write it down there.`)).toBeVisible();
  await page.getByLabel('Gold that you have received').fill('20000');
  await page.getByRole('button', { name: 'Write It Down' }).last().click();

  await expect(page.getByText('They owe nothing now.')).toBeVisible();
  expect(server.sent).toEqual([{ path: '/advertiser-payments/paid-back', body: { advertiser_id: 'dario', amount: 20000, had: 60000 } }]);
});

test('gold that another admin wrote down meanwhile is read before more is paid back', async ({ page }) => {
  const debtor = { ...EARNER, id: 'dario', discord_username: 'Darío', unpaid: 0, owes: 20000, had: 60000 };
  const server = await pays(page, [], [debtor]);
  await page.getByRole('row').filter({ hasText: 'Darío' }).click();
  await page.getByRole('button', { name: 'Write Down Gold Paid Back' }).click();
  const gold = page.getByLabel('Gold that you have received');
  await gold.fill('20000');
  Object.assign(debtor, { owes: 5000, had: 45000 });
  server.refuse = { status: 409, detail: 'Darío has had 45,000g in all now, and not 60,000g. Look at it again before you write more.' };
  await page.getByRole('button', { name: 'Write It Down' }).last().click();

  await expect(page.getByText('Look at it again before you write more.')).toBeVisible();
  await expect(page.getByText('Darío owes 5,000g. What is above that is commission that you pay them later.')).toBeVisible();
  await expect(gold).toHaveValue('');
  server.refuse = undefined;
  server.replies['/advertiser-payments/paid-back'] = { amount: 5000, owes: 0, unpaid: 0 };
  await gold.fill('5000');
  await page.getByRole('button', { name: 'Write It Down' }).last().click();
  await expect(page.getByText('They owe nothing now.')).toBeVisible();
  expect(server.sent.map(({ body }) => body)).toEqual([
    { advertiser_id: 'dario', amount: 20000, had: 60000 }, { advertiser_id: 'dario', amount: 5000, had: 45000 }]);
});

test('nobody reads that gold was not paid back when its answer was lost', async ({ page }) => {
  const debtor = { ...EARNER, id: 'dario', discord_username: 'Darío', unpaid: 0, owes: 20000, had: 60000 };
  await pays(page, [], [debtor]);
  await loses(page, '/advertiser-payments/paid-back', () => { Object.assign(debtor, { owes: 5000, had: 45000 }); });
  await page.getByRole('row').filter({ hasText: 'Darío' }).click();
  await page.getByRole('button', { name: 'Write Down Gold Paid Back' }).click();
  await page.getByLabel('Gold that you have received').fill('15000');
  await page.getByRole('button', { name: 'Write It Down' }).last().click();

  await expect(page.getByText(LOST)).toBeVisible();
  await expect(page.getByText('The gold was not written down')).toHaveCount(0);
  await expect(page.getByText('Darío owes 5,000g.')).toBeVisible();
  await expect(page.getByLabel('Gold that you have received')).toHaveValue('');
});

// ------------------------------------------------------------------------------------ the order, and the ledger

const ofAdmin = (page: Page, what: Case, who: Who = 'admin') =>
  open(page, who, '/admin/orders/order-1', { '/orders/order-1': seenBy(who, what), '/orders/order-1/history': [] });

test('the page of the order says who collects it, and where the gold goes then', async ({ page }) => {
  await ofAdmin(page, STATES['they handed it over'].what);

  await expect(page.getByText('Collected by')).toBeVisible();
  await expect(page.getByText(`${BRUNO} says that they handed it over.`)).toBeVisible();
  await expect(page.getByText(`${BANK}-${REALM} (EU Horde), and then to ${VAULT}-${REALM} (EU Horde)`)).toBeVisible();
  await expect(page.getByText('Remaining', { exact: true })).toHaveCount(0);
  // Nobody confirms with one button gold that an admin has not
  for (const name of ['Confirm Payment', 'Reject Payment']) await expect(page.getByRole('button', { name })).toHaveCount(0);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await expect(page.getByRole('form', { name: 'Record Payment' })).toContainText('Who gave you this gold?');
  await expect(page.getByLabel('Total', { exact: true })).toHaveCount(0);
});

test('an admin without the payments reads who writes it down', async ({ page }) => {
  await ofAdmin(page, STATES['they handed it over'].what, 'orders');

  await expect(page.getByText('An admin with Manage Payments records this gold. The owner of the website can give you “Manage Payments” in Users.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Record Payment' })).toHaveCount(0);
});

test('an order that an admin took says until when, and that it was paid to its advertiser', async ({ page }) => {
  const server = await ofAdmin(page, { ...STATES['an admin collects it now'].what, order: MARKED });
  await expect(page.getByText('Collected until')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Reject Payment' })).toBeVisible();

  await page.getByRole('button', { name: `It Was Paid to ${BRUNO}` }).click();
  await page.getByLabel('Reason').fill('She shows a screenshot');
  await page.getByRole('button', { name: 'Confirm', exact: true }).click();

  await expect.poll(() => server.sent).toEqual([{ path: '/admin/hand-overs/WOW-0012', body: { what: 'paid', reason: 'She shows a screenshot' } }]);
});

for (const [button, what] of [
  ['This Was a Mistake', { ...STATES['an admin has it'].what }], [`It Was Paid to ${BRUNO}`, { ...STATES['an admin collects it now'].what, order: MARKED }],
] as const) {
  test(`“${button}” is not for whoever has the order`, async ({ page }) => {
    await ofAdmin(page, what, 'both');
    await expect(page.getByRole('button', { name: button })).toBeVisible();
    await expect(page.getByText(another)).toHaveCount(0);

    for (const theirs of ['customer_id', 'advertiser_id']) {
      await page.unrouteAll();
      await ofAdmin(page, { ...what, order: { ...what.order, [theirs]: 'both' } }, 'both');
      await expect(page.getByText(another)).toBeVisible();
      await expect(page.getByRole('button', { name: button })).toHaveCount(0);
    }
  });
}

test('whoever cancels it reads who has the gold, or what was kept', async ({ page }) => {
  await ofAdmin(page, STATES['the advertiser has the gold'].what);
  await page.getByRole('button', { name: 'Cancel Order' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(
    `${BRUNO} has the 100,000g of the customer. An admin with Manage Payments records it once it is handed over, and then gives it back to the customer.`);

  await page.unrouteAll();
  await ofAdmin(page, STATES['an admin has it'].what);
  await page.getByRole('button', { name: 'Cancel Order' }).click();
  await expect(page.getByRole('alertdialog')).toContainText(`${BRUNO} kept 20,000g of it. The customer gets all of the 100,000g back.`);
});

test('the list of the orders marks a hand-over that somebody has to check', async ({ page }) => {
  const { hand_over: _, ...order } = seenBy('admin', STATES['they handed it over'].what);
  const orders = [
    { ...order, hand_over: { ...SUMMARY, state: 'handed_over' } }, { ...order, id: 'o-2', order_number: 'WOW-0013', hand_over: SUMMARY },
    { ...order, id: 'o-3', order_number: 'WOW-0014', collected_by: null },
  ];
  await open(page, 'admin', '/admin/orders', {
    '/orders/': { orders, total: 3, page: 1, page_size: 100 }, '/orders/order-1': seenBy('admin', STATES['they handed it over'].what), '/operations/sla/active': { orders: [] },
  });
  const row = (number: string) => page.getByRole('row').filter({ hasText: number });

  await expect(row('WOW-0012')).toContainText('Hand-over to Check');
  await expect(row('WOW-0013')).not.toContainText('to Check');  // nobody has anything to look for yet
  await expect(row('WOW-0014')).toContainText('Payment to Check');
  await row('WOW-0012').click();
  await page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await expect(page.getByRole('form', { name: 'Record Payment' })).toContainText(`${ANA} pays 100,000g. ${BRUNO} keeps 20,000g and hands over 80,000g.`);
});

test('gold that arrives for a cancelled one says who gave it', async ({ page }) => {
  await ofAdmin(page, STATES['it was cancelled with the gold'].what);

  await expect(page.getByText(`${BRUNO} still has 100,000g of the customer.`)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Generate refund code' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  await expect(page.getByRole('form', { name: 'Record Payment' })).toContainText(`${BRUNO} hands over all 100,000g. If they keep 20,000g, they owe them.`);
});

test('a mistake is undone in the ledger, which says what was paid to the advertisers', async ({ page }) => {
  const row = {
    id: 't-1', order_id: 'order-1', type: 'payment', gold_amount: 80000, paid_by_discord_id: '2', paid_by_character: null, paid_by_realm: null, character_received: VAULT,
    realm_received: REALM, payment_method: 'trade', confirmed_by_discord_id: '4', confirmed_by_discord_username: 'Boss', confirmed_at: at(-1), notes: null, created_at: at(-1),
    order_number: 'WOW-0012', service_name: 'Mythic+ 10 Carry', can_undo: true, type_name: 'Payment', received_by: `${VAULT}-${REALM}`, received_with: null,
  };
  const kept = { ...row, id: 't-2', type: 'commission_kept', type_name: 'Commission Kept', received_by: BRUNO, received_with: null, gold_amount: 20000, payment_method: null, notes: 'Kept by its advertiser as their commission', can_undo: false };
  const server = await open(page, 'clerk', '/admin/payments/transactions', {
    '/transactions': { transactions: [row, kept], total: 2, page: 1, page_size: 100 },
    '/transactions/stats/summary': {
      total_payments_received: 100000, total_refunds: 0, total_payouts: 0, total_advertiser_payouts: 20000, net_gold: 80000, pending_refunds: 0, top_receiving_characters: [],
    },
  });
  await expect(page.locator('.card').filter({ hasText: 'Advertiser Payouts' })).toContainText('20,000g');

  await page.getByRole('row').filter({ hasText: BRUNO }).click();
  await expect(page.getByText('Kept by its advertiser as their commission')).toBeVisible();
  await expect(page.getByRole('button', { name: 'This Was a Mistake' })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await page.getByRole('row').filter({ hasText: VAULT }).click();
  await page.getByRole('button', { name: 'This Was a Mistake' }).click();
  await page.getByLabel('Reason').fill('Only 50,000g arrived');
  await page.getByRole('button', { name: 'Confirm', exact: true }).click();

  await expect.poll(() => server.sent).toEqual([{ path: '/admin/hand-overs/WOW-0012', body: { what: 'undo', reason: 'Only 50,000g arrived' } }]);
});

test('the ledger says who undoes a mistake in an order of theirs', async ({ page }) => {
  const row = {
    id: 't-1', order_id: 'order-1', type: 'payment', gold_amount: 80000, paid_by_discord_id: '2', paid_by_character: null, paid_by_realm: null, character_received: VAULT,
    realm_received: REALM, payment_method: 'trade', confirmed_by_discord_id: '4', confirmed_by_discord_username: 'Boss', confirmed_at: at(-1), notes: null, created_at: at(-1),
    order_number: 'WOW-0012', service_name: 'Mythic+ 10 Carry', can_undo: false, another_undoes: true, type_name: 'Payment', received_by: `${VAULT}-${REALM}`, received_with: null,
  };
  await open(page, 'clerk', '/admin/payments/transactions', { '/transactions': { transactions: [row], total: 1, page: 1, page_size: 100 } });

  await page.getByRole('row').filter({ hasText: VAULT }).click();

  await expect(page.getByRole('dialog')).toContainText(another);
  await expect(page.getByRole('button', { name: 'This Was a Mistake' })).toHaveCount(0);
});

test('the ledger says whom a payout by hand pays, and with which character', async ({ page }) => {
  const row = {
    id: 't-1', order_id: 'order-1', type: 'payout', gold_amount: 65000, paid_by_discord_id: null, paid_by_character: null, paid_by_realm: null, character_received: BANK,
    realm_received: REALM, payment_method: 'trade', confirmed_by_discord_id: '4', confirmed_by_discord_username: 'Boss', confirmed_at: at(-1), notes: null, created_at: at(-1),
    order_number: 'WOW-0012', service_name: 'Mythic+ 10 Carry', can_undo: false, type_name: 'Booster Payout', received_by: 'Boris', received_with: `${BANK}-${REALM}`,
  };
  await open(page, 'clerk', '/admin/payments/transactions', {
    '/transactions': { transactions: [row, { ...row, id: 't-2', gold_amount: 64000, received_by: 'A booster who is not written down' }], total: 2, page: 1, page_size: 100 },
  });

  await page.getByRole('row').filter({ hasText: '65,000g' }).click();
  await expect(page.getByRole('dialog')).toContainText(`Received ByBorisWith the Character${BANK}-${REALM}`);
  await page.keyboard.press('Escape');
  await page.getByRole('row').filter({ hasText: '64,000g' }).click();
  await expect(page.getByRole('dialog')).toContainText('64,000g');
  await expect(page.getByRole('dialog')).not.toContainText('Boris');
});

test('an admin who bans an advertiser reads what they still have', async ({ page }) => {
  const bruno = {
    ...PEOPLE.advertiser, discord_avatar: null, is_banned: false, is_available: true, is_guild_member: true, total_completed: 0, average_rating: null, created_at: at(-99),
    advertiser_tier: 'silver', battle_tag: null, email: null, total_advertised_gold: 0, admin_permissions: null,
  };
  const server = await open(page, 'admin', '/admin/people/users', { '/admin/users': [bruno] });
  server.replies['/admin/users/bruno/ban'] = { message: `${BRUNO} has been banned, here and in Discord`, discord: true, has_gold: `${BRUNO} has 300,000g of 3 customers, and owes 20,000g. See Advertiser Payouts.` };

  await page.getByRole('row').filter({ hasText: BRUNO }).click();
  await page.getByRole('button', { name: /^Ban/ }).first().click();
  await page.getByRole('alertdialog', { name: 'Ban User' }).getByRole('button', { name: 'Ban User' }).click();

  await expect(page.getByText(`${BRUNO} has 300,000g of 3 customers, and owes 20,000g. See Advertiser Payouts.`)).toBeVisible();
});

// ---------------------------------------------------------------------------------------------- everybody else

test('My Orders of the customer says with whom their gold is', async ({ page }) => {
  await open(page, 'customer', '/dashboard', {
    '/orders/': { orders: [seenBy('customer', STATES['the advertiser has the gold'].what)], total: 1, page: 1, page_size: 20 },
  });

  await expect(page.getByText(`Paid: 100,000g, to ${BRUNO}`)).toBeVisible();
});

test('the home and the terms say to look at the character that the order shows', async ({ page }) => {
  await open(page, 'customer', '/');
  await expect(page.getByText('Trade the gold in-game to the character that your order shows.', { exact: true })).toBeAttached();

  await page.goto('/terms');
  await expect(page.getByText('Before you give gold to anybody, check that their character is the one that the page of your order shows.')).toBeVisible();
  await expect(page.getByText('does not manage payments')).toHaveCount(0);
  await expect(page.getByText('nor guarantee recovery')).toHaveCount(0);
  // The repository has another copy of them, with the same words
  const copy = readFileSync('../legal/InfinityBoost_TOS_EN.txt', 'utf8').split('\n');
  for (const start of ['Last updated: ', '2. ', '6. ', '12. ']) {
    const line = copy.find((one) => one.startsWith(start))!;
    await expect(page.getByText(/^\d/.test(start) ? line.slice(line.indexOf(': ') + 2) : line)).toBeVisible();
  }
});
