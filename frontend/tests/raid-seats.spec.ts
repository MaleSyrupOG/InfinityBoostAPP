import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { ABYSS_NAME, CLASSES, inDays, RAID, RUN } from './raids-data';

/** The seat of a customer in a raid run: they buy it on the page of the run, and see it, cancel it or say that they cannot come on the page of
 *  their order. And what an admin does with gold that came without a seat. The API is mocked: its rules are in backend/tests/test_raid_seats.py. */

const CUSTOMER = {
  id: 'user-001', discord_id: '123456789', discord_username: 'Carla', discord_avatar: null, role: 'customer', roles: ['customer'], is_guild_member: true,
};
const ADMIN = { ...CUSTOMER, id: 'admin-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], admin_permissions: ['MANAGE_ORDERS', 'MANAGE_PAYMENTS'], is_owner: false, has_seen_walkthrough: true };
const OPEN = {
  ...RUN, sales: 'open', sells: [{ ...RUN.sells[0], armors: { plate: 1, cloth: 2 } }, RUN.sells[1], { ...RUN.sells[2], left: 1 }],
};
const SAVED = [
  { id: 'c-1', name: 'Áccéntúatíon', realm: 'Argent Dawn', region: 'eu', faction: 'horde', character_class: 'paladin', is_default: true },
  { id: 'c-2', name: 'Lejana', realm: 'Illidan', region: 'us', faction: 'alliance', character_class: 'paladin', is_default: false },
];
const PRICE = {
  seat: 1200000, full_seat: 1200000, item: 0, price: 1200000, loyalty_discount_gold: 0, loyalty_discount_display: null as string | null, affiliate_balance: 0,
  loyalty_balance: 50000, affiliate_balance_used: 0, loyalty_balance_used: 0, to_pay: 1200000,
};
const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: ABYSS_NAME, start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until,
  sales_close_at: RUN.sales_close_at, seat: 'VIP', description: 'All of it', item: 'Voidheart' as string | null, item_description: 'The trinket', leader: 'Ana' as string | null,
  leader_character: 'Cruzada-Draenor', can_cancel: true, can_say_absent: false, is_absent: false, can_pay: true, hold: false, no_seat_left: null as string | null,
  gets_in: null as string | null,
};
const ORDER = {
  id: 'o-1', order_number: 'WOW-0042', verification_code: 'PAY-SEAT01', customer_id: 'user-001', booster_id: null, advertiser_id: null, service_id: RAID.id,
  status: 'pending', total_gold: 1200000, needs_price: false, paid_with_balance: false, gold_paid: 0, refund: null as object | null, selected_options: null,
  character_name: 'Áccéntúatíon', character_realm: 'Argent Dawn', character_class: 'paladin', faction: 'horde', region: 'eu', notes: null, discord_channel_id: '501',
  created_at: '2026-12-29T10:00:00', updated_at: '2026-12-29T10:00:00', completed_at: null, payment_submitted_at: null as string | null,
  payment_due_at: inDays(1), pay_to: { character: 'Bank', realm: 'Draenor', region: 'eu', faction: 'horde' }, roll_ends_at: null, roll_count: 0,
  service_name: `${ABYSS_NAME} · RUN-12`, assembly_status: null, assembly_timeout_at: null, required_boosters: 1, role_template_override: null, current_step: null,
  version: 1, reorder_from_id: null, affiliate_balance_used: 0, loyalty_balance_used: 0, order_boosters: [], seat: SEAT,
};

type Answer = (body: unknown) => { status?: number; json: unknown };

/** The live connection of the page that is open: what the API says without being asked. */
const live: { socket: WebSocketRoute | null } = { socket: null };
const tells = async (type: string, data: object) => {
  await expect.poll(() => live.socket).not.toBeNull();
  live.socket!.send(JSON.stringify({ type, data }));
};

/** Opens a page. `answers` is read at each request: a test can change what the API says. */
async function open(page: Page, path: string, answers: Record<string, unknown | Answer> = {}, user: object | null = CUSTOMER) {
  const sent: { path: string; body: any }[] = [];
  live.socket = null;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { live.socket = ws; }); });
  if (user) await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  const known: Record<string, unknown> = {
    ...(user ? { '/auth/me': user } : {}), '/raids/12': OPEN, '/raids/12/seat': { run: OPEN, cannot_buy: null, seat: null }, '/config/classes': CLASSES,
    '/customer/characters': SAVED, '/raids/12/seat/price': PRICE, '/orders/lookup/WOW-0042': ORDER, '/orders/o-1/history': [],
  };
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname } = new URL(request.url()), key = `${request.method()} ${pathname}`;
    const body = request.postDataJSON();
    if (request.method() !== 'GET') sent.push({ path: pathname, body });
    const answer = answers[key] ?? answers[pathname] ?? known[pathname];
    const told = typeof answer === 'function' ? (answer as Answer)(body) : { json: answer };
    await route.fulfill(told.json === undefined ? { status: 404, json: { detail: 'Not mocked' } } : told);
  });
  await page.goto(path);
  return sent;
}

const fitsTheScreen = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const refused = (detail: string): Answer => () => ({ status: 409, json: { detail } });

// ----------------------------------------------------------------------------------------------- buying

test('who is not signed in is asked to sign in, and nobody buys once the sales are closed', async ({ page }) => {
  await open(page, '/raids/12', {}, null);
  await expect(page.getByRole('button', { name: 'Sign in to buy a seat' })).toBeEnabled();

  await page.unrouteAll();
  await open(page, '/raids/12', { '/raids/12': { ...RUN, sales: 'closed' } });
  await expect(page.getByRole('button', { name: 'Sales closed' })).toBeDisabled();
});

test('a run without a seat left says that it is full', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12': { ...OPEN, seats_left: 0 } });

  await expect(page.getByRole('button', { name: 'Full', exact: true })).toBeDisabled();
});

test('who cannot buy reads why', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12/seat': { run: OPEN, cannot_buy: 'You signed up as a booster of RUN-12, so you cannot buy a seat in it', seat: null } });

  await expect(page.getByRole('button', { name: 'Buy a seat' })).toBeDisabled();
  await expect(page.getByText('You signed up as a booster of RUN-12')).toBeVisible();
});

test('a customer reads everything, sees the price and orders a seat', async ({ page }) => {
  const answers: Record<string, unknown> = {
    '/raids/12/seat/price': ((body: any) => ({
      json: {
        ...PRICE, item: body.item_id ? 200000 : 0, price: body.item_id ? 1400000 : 1200000, loyalty_discount_gold: 70000, loyalty_discount_display: 'Gold discount (5%)',
        loyalty_balance_used: body.use_loyalty_balance ? 50000 : 0, to_pay: 1330000 - (body.use_loyalty_balance ? 50000 : 0),
      },
    })) as Answer,
    'POST /raids/12/seat': (() => ({ json: { ...ORDER } })) as Answer, '/customer/discount-preview': { discount_percentage: 5, tier_display: 'Gold', color: '#fff' },
  };
  const sent = await open(page, '/raids/12', answers);
  await expect(page.getByText('2 left · Bought by 1 plate, 2 cloth')).toBeVisible();
  await page.getByRole('button', { name: 'Buy a seat' }).click();

  const form = page.getByRole('form', { name: 'Buy a seat' });
  const before = form.getByRole('region', { name: 'Before you pay' });
  for (const said of [/An item that two customers want is for the one who paid for it/, /is not guaranteed/, /your own character/, /has killed those bosses this week/, /If you are late/, /you get all your gold back/]) {
    await expect(before).toContainText(said);
  }
  // Only the classes of the armor of the run, and the characters of its region
  await expect(form.getByLabel('Class').locator('option')).toHaveText(['Choose your class', 'Paladin']);
  await expect(form.getByLabel('One of your characters').locator('option')).toHaveText(['Write another one', 'Áccéntúatíon-Argent Dawn (EU Horde)']);

  await form.getByLabel('One of your characters').selectOption('c-1');
  await expect(form.getByLabel('Character', { exact: true })).toHaveValue('Áccéntúatíon');
  await expect(form.getByLabel('Class')).toHaveValue('paladin');
  await form.getByLabel('An item on top of it').selectOption('l-3');
  await form.getByLabel(/Use my milestone balance \(50,000g\)/).check();
  const price = form.getByLabel('Price');
  await expect(price).toContainText('Item200,000g');
  await expect(price).toContainText('Gold discount (5%)−70,000g');
  await expect(price).toContainText('You pay1,280,000g');
  await form.getByRole('button', { name: 'Order for 1,280,000g' }).click();

  await expect(page).toHaveURL('/lookup?order=WOW-0042');
  const { order_id, ...order } = sent.find(({ path }) => path === '/raids/12/seat')!.body;
  expect(order_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(order).toEqual({
    price_id: 'l-1', item_id: 'l-3', use_affiliate_balance: false, use_loyalty_balance: true, character_name: 'Áccéntúatíon', character_realm: 'Argent Dawn',
    character_class: 'paladin', faction: 'horde', expected_price: 1400000, expected_to_pay: 1280000,
  });
});

for (const isValid of [true, false]) {
  test(`the code of a link ${isValid ? 'goes with the order' : 'that they cannot use does not stop it'}`, async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('infinity_referral_code', 'FRIEND26');
      localStorage.setItem('infinity_referral_expiry', String(Date.now() + 86_400_000));
    });
    const check: Answer = () => (isValid ? { json: { kind: 'friend', message: 'The code of a friend: 5,000g for you' } } : { status: 400, json: { detail: 'You have ordered before' } });
    const sent = await open(page, '/raids/12', { '/customer/referral/check': check, 'POST /raids/12/seat': (() => ({ json: ORDER })) as Answer });
    await page.getByRole('button', { name: 'Buy a seat' }).click();
    const form = page.getByRole('form', { name: 'Buy a seat' });
    await form.getByLabel('One of your characters').selectOption('c-1');
    await expect(form.getByText('The code of a friend: 5,000g for you')).toHaveCount(isValid ? 1 : 0);
    await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();

    await expect(page).toHaveURL('/lookup?order=WOW-0042');
    expect(sent.find(({ path }) => path === '/raids/12/seat')!.body.referral_code).toBe(isValid ? 'FRIEND26' : undefined);
    expect(await page.evaluate(() => localStorage.getItem('infinity_referral_code'))).toBeNull();
  });
}

test('a price that changed meanwhile is read before they order again', async ({ page }) => {
  const answers: Record<string, unknown> = { 'POST /raids/12/seat': refused('The price is now 1,300,000g. Please check it and order again.') };
  await open(page, '/raids/12', answers);
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  const form = page.getByRole('form', { name: 'Buy a seat' });
  await form.getByLabel('One of your characters').selectOption('c-1');
  await expect(form.getByRole('button', { name: 'Order for 1,200,000g' })).toBeEnabled();
  answers['/raids/12/seat/price'] = { ...PRICE, seat: 1300000, price: 1300000, to_pay: 1300000 };

  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();

  await expect(form.getByRole('alert')).toHaveText('The price is now 1,300,000g. Please check it and order again.');
  await expect(form.getByRole('button', { name: 'Order for 1,300,000g' })).toBeEnabled();
});

test('who has a seat sees it, and not the button', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12/seat': { run: OPEN, cannot_buy: 'You have a seat', seat: { ...SEAT, order_id: 'o-1', order_number: 'WOW-0042', status: 'confirmed' } } });

  await expect(page.getByRole('region', { name: 'Your seat' })).toContainText('You have a seatVIP with Voidheart');
  await expect(page.getByRole('link', { name: 'See your seat' })).toHaveAttribute('href', '/lookup?order=WOW-0042');
  await expect(page.getByRole('button', { name: 'Buy a seat' })).toHaveCount(0);
});

test('a run whose seat cannot be read says it, and is asked again', async ({ page }) => {
  const answers: Record<string, unknown> = { '/raids/12/seat': (() => ({ status: 500, json: { detail: 'Down' } })) as Answer };
  await open(page, '/raids/12', answers);
  const failed = page.getByRole('alert');
  await expect(failed).toContainText("We couldn't load the seats that you can buy.", { timeout: 15_000 });
  await expect(page.getByRole('button', { name: 'Buy a seat' })).toHaveCount(0);

  delete answers['/raids/12/seat'];
  await failed.getByRole('button', { name: 'Try again' }).click();

  await expect(page.getByRole('button', { name: 'Buy a seat' })).toBeEnabled();
});

test('a run whose types are sold out is full, and does not say that every seat is taken', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12': { ...OPEN, seats_left: 0, sells: OPEN.sells.map((sold) => ({ ...sold, left: 0 })) } });

  await expect(page.getByRole('region', { name: 'The run' })).toContainText(/Seats\s*Full/);
  await expect(page.getByText('8 of 8')).toHaveCount(0);
});

// ------------------------------------------------------------------------------------ the page of the order

test('the page of the order says how the seat is, without a queue nor stages', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, status: 'confirmed', gold_paid: 1200000 } });
  const seat = page.getByRole('region', { name: 'Your seat' });

  await expect(seat).toContainText('Your seat is reserved.');
  await expect(seat).toContainText('VIP with Voidheart');
  await expect(seat).toContainText('Ana. Cruzada-Draenor invites you in the game');
  await expect(seat).toContainText(/Cancel for your goldUntil/);
  await expect(page.getByText('Seat Reserved')).toBeVisible();
  for (const gone of ['Not assigned yet', 'Booster Assigned', 'Unassigned', 'Save as Favorite']) await expect(page.getByText(gone)).toHaveCount(0);
});

test('a seat is cancelled in time, and its customer reads what comes back', async ({ page }) => {
  const answers: Record<string, unknown> = { '/orders/lookup/WOW-0042': { ...ORDER, status: 'confirmed', total_gold: 1150000, gold_paid: 1150000, loyalty_balance_used: 50000 } };
  answers['POST /raids/12/seat/cancel'] = (() => {
    answers['/orders/lookup/WOW-0042'] = {
      ...ORDER, status: 'cancelled', gold_paid: 1150000, refund: { status: 'pending', amount: 1150000, sent_at: null, expires_at: null, confirmed_at: null },
      seat: { ...SEAT, can_cancel: false },
    };
    return { json: { run: OPEN, cannot_buy: null, seat: null } };
  }) as Answer;
  const sent = await open(page, '/lookup?order=WOW-0042', answers);
  await page.getByRole('button', { name: 'Cancel seat' }).click();
  const asks = page.getByRole('alertdialog', { name: 'Cancel seat' });
  await expect(asks).toContainText('An admin gives you your 1,150,000g back in the game. You have your 50,000g of balance again at once.');
  await asks.getByRole('button', { name: 'Keep It' }).click();
  await expect.poll(() => sent).toEqual([]);

  await page.getByRole('button', { name: 'Cancel seat' }).click();
  await page.getByRole('button', { name: 'Yes, cancel my seat' }).click();

  await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
  await expect(page.getByText('Pending Refund')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Cancel seat' })).toHaveCount(0);
  expect(sent.map(({ path }) => path)).toEqual(['/raids/12/seat/cancel']);
});

test('the balance of an affiliate pays first what they owe, and the question says so', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, status: 'confirmed', total_gold: 1150000, gold_paid: 1150000, affiliate_balance_used: 50000 } });
  await page.getByRole('button', { name: 'Cancel seat' }).click();

  await expect(page.getByRole('alertdialog', { name: 'Cancel seat' })).toContainText(
    'You have your 50,000g of balance again at once. If you owe gold as an affiliate, your affiliate balance pays that first.');
});

test('too late they can only say that they cannot come, and read that nothing comes back', async ({ page }) => {
  const late = { ...SEAT, cancel_until: '2026-01-01T19:00:00', can_cancel: false, can_say_absent: true };
  const answers: Record<string, unknown> = { '/orders/lookup/WOW-0042': { ...ORDER, status: 'confirmed', gold_paid: 1200000, seat: late } };
  answers['POST /raids/12/seat/absent'] = (() => {
    answers['/orders/lookup/WOW-0042'] = { ...ORDER, status: 'confirmed', gold_paid: 1200000, seat: { ...late, can_say_absent: false, is_absent: true } };
    return { json: { run: OPEN, cannot_buy: null, seat: null } };
  }) as Answer;
  await open(page, '/lookup?order=WOW-0042', answers);
  const seat = page.getByRole('region', { name: 'Your seat' });
  await expect(seat).toContainText('This seat can no longer be cancelled for gold');
  await expect(page.getByRole('button', { name: 'Cancel seat' })).toHaveCount(0);

  await page.getByRole('button', { name: "I can't come (no gold back)" }).click();
  await expect(page.getByRole('alertdialog')).toContainText('your gold is not given back');
  await page.getByRole('button', { name: "Yes, I can't come" }).click();

  await expect(seat).toContainText('You said that you cannot come. Its leader knows it.');
});

test('nobody is told how to pay while somebody else says that they paid', async ({ page }) => {
  const answers: Record<string, unknown> = { '/orders/lookup/WOW-0042': { ...ORDER, seat: { ...SEAT, hold: true, can_pay: false } } };
  await open(page, '/lookup?order=WOW-0042', answers);
  await expect(page.getByRole('region', { name: 'Your seat' })).toContainText('Wait, do not send the gold yet');
  await expect(page.getByText('How to Pay:')).toHaveCount(0);

  await page.unrouteAll();
  await open(page, '/lookup?order=WOW-0042');
  await expect(page.getByText('How to Pay:')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Your seat' })).toContainText('It is not yours until its payment is confirmed.');
});

test('who had made the trade before they read that they had to wait can still say it', async ({ page }) => {
  const held = { ...ORDER, seat: { ...SEAT, hold: true, can_pay: false } };
  const answers: Record<string, unknown> = { '/orders/lookup/WOW-0042': held };
  answers['POST /orders/o-1/submit-payment'] = (() => {
    answers['/orders/lookup/WOW-0042'] = { ...held, payment_submitted_at: '2026-12-29T11:00:00', seat: { ...SEAT, can_pay: false } };
    return { json: answers['/orders/lookup/WOW-0042'] };
  }) as Answer;
  const sent = await open(page, '/lookup?order=WOW-0042', answers);
  await expect(page.getByText('How to Pay:')).toHaveCount(0);

  await page.getByRole('button', { name: 'I had sent it already' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('Have you made the trade for order WOW-0042 in the game?');
  expect(sent).toEqual([]);
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();

  await expect(page.getByText('You said that you sent the gold.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'I had sent it already' })).toHaveCount(0);
  expect(sent.map(({ path }) => path)).toEqual(['/orders/o-1/submit-payment']);
});

test('a payment that an admin did not find is not asked for again while somebody else says that they paid', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, payment_rejection_reason: 'It is not in the mail', seat: { ...SEAT, hold: true, can_pay: false } } });

  await expect(page.getByText('It is not in the mail')).toBeVisible();
  await expect(page.getByText('I Sent the Gold again')).toHaveCount(0);
});

test('a payment that is said after the sales closed is not taken as said', async ({ page }) => {
  const why = 'The sales of RUN-12 are closed, so do not send the gold. If you sent it already, tell an admin in your ticket: it goes back to you';
  const answers: Record<string, unknown> = { 'POST /orders/o-1/submit-payment': refused(why) };
  await open(page, '/lookup?order=WOW-0042', answers);
  await page.getByRole('button', { name: 'I Sent the Gold' }).click();
  answers['/orders/lookup/WOW-0042'] = { ...ORDER, status: 'cancelled', seat: { ...SEAT, can_cancel: false, can_pay: false } };

  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();

  await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();  // it is read again at once
  await expect(page.getByText(why)).toBeVisible();
  await expect(page.getByText('You said it already')).toHaveCount(0);
});

test('nobody is asked for the rest of a seat once its sales are closed', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, gold_paid: 200000, seat: { ...SEAT, can_pay: false } } });

  await expect(page.getByRole('region', { name: 'Your seat' })).toContainText(
    'The sales are closed, so do not send the gold now. If you sent it already, tell an admin in your ticket. An admin decides about the 200,000g that arrived.');
  await expect(page.getByText('How to Pay:')).toHaveCount(0);
  await expect(page.getByRole('button', { name: /sent it already|submitted/ })).toHaveCount(0);
});

test('the dashboard reads the seat again when its run changes', async ({ page }) => {
  const list = (seat: object, status = 'confirmed') => ({ orders: [{ ...ORDER, status, gold_paid: 1200000, seat: { ...SEAT, ...seat } }], total: 1, page: 1, page_size: 10 });
  const answers: Record<string, unknown> = {
    '/orders/': list({}),
  };
  await open(page, '/dashboard', answers);
  const row = page.getByRole('row', { name: /WOW-0042/ });
  await expect(row).toContainText('Seat Reserved');

  answers['/orders/'] = list({ run_status: 'cancelled', can_cancel: false }, 'cancelled');
  await tells('raid_update', { run_number: 12 });

  await expect(row).toContainText('Cancelled');
  await expect(row.getByRole('link', { name: 'Cancel seat' })).toHaveCount(0);
});

test('the dashboard says the seat, its date and its limit, and does not sell it again', async ({ page }) => {
  const done = { ...ORDER, id: 'o-2', order_number: 'WOW-0040', status: 'completed', seat: { ...SEAT, can_cancel: false, run_status: 'completed' } };
  await open(page, '/dashboard', {
    '/orders/': { orders: [{ ...ORDER, status: 'confirmed', gold_paid: 1200000 }, done], total: 2, page: 1, page_size: 10 },
  });
  const row = page.getByRole('row', { name: /WOW-0042/ });

  await expect(row).toContainText(`${ABYSS_NAME} · RUN-12`);
  await expect(row).toContainText(/VIP with Voidheart · .+Cancel for your gold: Until/);
  await expect(row).toContainText('Ana');
  await expect(row).toContainText('Seat Reserved');
  await expect(row.getByRole('link', { name: 'Cancel seat' })).toHaveAttribute('href', '/lookup?order=WOW-0042');
  await expect(page.getByRole('row', { name: /WOW-0040/ }).getByText('Reorder')).toHaveCount(0);
});

// --------------------------------------------------------------------------------------------- the admins

test('an admin gives back the gold of a seat that is taken, with its code', async ({ page }) => {
  const why = 'No seat left: the last seat of RUN-12 is taken';
  const order = { ...ORDER, payment_submitted_at: '2026-12-29T11:00:00', customer: CUSTOMER, booster: null, service: null, customer_discord_username: 'Carla', seat: { ...SEAT, no_seat_left: why } };
  const sent = await open(page, '/admin/orders/o-1', { '/orders/o-1': order, '/admin/orders/o-1/confirm-payment': (() => ({ json: { ...order, status: 'cancelled' } })) as Answer }, ADMIN);

  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  const asks = page.getByRole('alertdialog');
  await expect(asks).toContainText(why);
  await expect(asks.getByRole('link', { name: 'RUN-12' })).toHaveAttribute('href', '/admin/raids');
  await asks.getByLabel('Code that came with the gold').fill('PAY-SEAT01');
  await asks.getByRole('button', { name: 'Give the Gold Back' }).click();

  await expect.poll(() => sent.filter(({ path }) => path.endsWith('confirm-payment')).map(({ body }) => body)).toEqual([{ payment_code: 'PAY-SEAT01', left: ORDER.total_gold, give_back: true }]);
  await expect(page.getByRole('button', { name: 'Assign Booster' })).toHaveCount(0);
  await expect(page.getByText('The order is cancelled, and its gold is written down')).toBeVisible();
  await expect(page.getByText('Payment confirmed', { exact: true })).toHaveCount(0);
});

const TAKEN = 'No seat left: the last seat of RUN-12 is taken';
const PENDING = { status: 'pending', amount: 1200000, sent_at: null, expires_at: null, confirmed_at: null };
const ofAdmin = (more: object = {}) => ({ ...ORDER, customer: CUSTOMER, booster: null, service: null, customer_discord_username: 'Carla', ...more });

test('the window of a payment offers to give the gold back when the seat is taken while it is open', async ({ page }) => {
  const order = ofAdmin({ payment_submitted_at: '2026-12-29T11:00:00', seat: { ...SEAT, can_pay: false } });
  const answers: Record<string, unknown> = { '/orders/o-1': order };
  answers['/admin/orders/o-1/confirm-payment'] = ((body: any) => {
    if (body.give_back) return { json: { ...order, status: 'cancelled' } };
    answers['/orders/o-1'] = { ...order, seat: { ...SEAT, can_pay: false, no_seat_left: TAKEN } };
    return { status: 409, json: { detail: `${TAKEN}. Make room for it in the run and confirm it, or give the gold back` } };
  }) as Answer;
  const sent = await open(page, '/admin/orders/o-1', answers, ADMIN);
  await page.getByRole('button', { name: 'Confirm Payment' }).click();
  const asks = page.getByRole('alertdialog');
  await asks.getByLabel('Code that came with the gold').fill('PAY-SEAT01');
  await asks.getByRole('button', { name: 'Confirm Payment' }).click();

  await asks.getByRole('button', { name: 'Give the Gold Back' }).click();

  await expect.poll(() => sent.map(({ body }) => body.give_back)).toEqual([undefined, true]);
});

test('gold that is recorded for a seat that is taken goes back', async ({ page }) => {
  const order = ofAdmin({ seat: { ...SEAT, can_pay: false, no_seat_left: TAKEN } });
  const sent = await open(page, '/admin/orders/o-1', {
    '/orders/o-1': order, '/admin/boosters': [], 'POST /transactions': (() => ({ json: { id: 't-1' } })) as Answer,
  }, ADMIN);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.locator('form').filter({ hasText: 'Gold that arrived' });
  await expect(form).toContainText(TAKEN);
  await expect(form.locator('input[name="total_gold"]')).toHaveCount(0); // the order ends, so its price does not change
  await form.locator('input[name="amount"]').fill('1200000');
  await form.locator('input[name="character"]').fill('Bank');
  await form.locator('input[name="realm"]').fill('Draenor');
  await form.getByLabel('Code that came with the gold').fill('PAY-SEAT01');
  await form.getByRole('button', { name: 'Give the Gold Back' }).click();

  await expect(page.getByText('The order is cancelled, and its gold is written down')).toBeVisible();
  await expect(page.getByText('Payment recorded')).toHaveCount(0);
  const { body } = sent.find(({ path }) => path === '/transactions')!;
  expect(body).toMatchObject({ give_back: true, gold_amount: 1200000, payment_code: 'PAY-SEAT01' });
  expect(body).not.toHaveProperty('total_gold');
});

const IN_IT = 'You boost in RUN-12, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats.';
for (const [name, more] of [
  ['that waits for its payment', { payment_submitted_at: '2026-12-29T11:00:00' }], ['that is cancelled, with its gold', { status: 'cancelled', gold_paid: 1200000, refund: PENDING }],
  ['whose run is closed, with a part to give back', { status: 'completed', gold_paid: 1200000, total_gold: 1000000, refund: { ...PENDING, amount: 200000 } }],
] as const) {
  test(`whoever boosts in the run leaves the gold of a seat to another admin: one ${name}`, async ({ page }) => {
    await open(page, '/admin/orders/o-1', { '/orders/o-1': ofAdmin({ seat: { ...SEAT, can_pay: false }, ...more, another_writes: IN_IT }), '/admin/boosters': [] }, ADMIN);

    await expect(page.getByText(IN_IT)).toBeVisible();
    await expect(page.getByRole('button', { name: /Confirm Payment|Reject Payment|Record Payment|Generate Refund Code/ })).toHaveCount(0);
  });
}

test('the last seat can go while its payment is recorded, and then another price is not sent with the gold that goes back', async ({ page }) => {
  let isTaken = false;
  const sent = await open(page, '/admin/orders/o-1', {
    '/orders/o-1': (() => ({ json: ofAdmin({ seat: { ...SEAT, can_pay: false, no_seat_left: isTaken ? TAKEN : null } }) })) as Answer, '/admin/boosters': [],
    'POST /transactions': (() => {
      if (isTaken) return { json: { id: 't-1' } };
      isTaken = true;
      return { status: 409, json: { detail: TAKEN } };
    }) as Answer,
  }, ADMIN);
  await page.getByRole('button', { name: 'Record Payment' }).click();
  const form = page.locator('form').filter({ hasText: 'Gold that arrived' });
  await form.locator('input[name="total_gold"]').fill('1100000');
  await form.locator('input[name="character"]').fill('Bank');
  await form.locator('input[name="realm"]').fill('Draenor');
  await form.getByLabel('Code that came with the gold').fill('PAY-SEAT01');
  await form.getByRole('button', { name: 'Record Payment' }).click();
  await expect(form).toContainText(TAKEN);
  await expect(form.locator('input[name="total_gold"]')).toHaveCount(0);
  await form.getByRole('button', { name: 'Give the Gold Back' }).click();

  await expect(page.getByText('The order is cancelled, and its gold is written down')).toBeVisible();
  const [first, second] = sent.filter(({ path }) => path === '/transactions').map(({ body }) => body);
  expect(first).toMatchObject({ total_gold: 1100000 });
  expect(second).toMatchObject({ give_back: true });
  expect(second).not.toHaveProperty('total_gold');
});

test('the list of the orders says which seat it is, and not that a booster is missing', async ({ page }) => {
  const order = ofAdmin({ status: 'confirmed', gold_paid: 1200000, seat: { ...SEAT, is_absent: true, can_pay: false } });
  await open(page, '/admin/orders', { '/orders/': { orders: [order], total: 1, page: 1, page_size: 100 }, '/admin/boosters': [] }, ADMIN);
  await expect(page.getByRole('row', { name: /WOW-0042/ })).toContainText('Raid team');
  await page.getByText('WOW-0042').first().click();

  const panel = page.getByRole('dialog');
  await expect(panel).toContainText('SeatVIP with Voidheart · cannot come');
  await expect(panel).toContainText('Run Starts');
  await expect(panel.getByRole('link', { name: 'See RUN-12' })).toHaveAttribute('href', '/admin/raids/12');
  for (const gone of ['Unassigned', 'Assigned', 'Assign Booster']) await expect(page.getByText(gone, { exact: true })).toHaveCount(0);
});

test('a seat that is played starts and ends with its run', async ({ page }) => {
  const order = ofAdmin({ status: 'in_progress', gold_paid: 1200000, seat: { ...SEAT, run_status: 'in_progress', can_pay: false } });
  await open(page, '/admin/orders/o-1', {
    '/orders/o-1': order, '/admin/boosters': [],
  }, ADMIN);

  await expect(page.getByRole('link', { name: 'See RUN-12' })).toBeVisible();
  for (const gone of ['Complete', 'Cancel', 'Cancel Order', 'Partly Done', /Advance/]) await expect(page.getByRole('button', { name: gone, exact: true })).toHaveCount(0);
});

test('an admin reads which payments wait for a seat, and whose gold has to go back', async ({ page }) => {
  const seat = (number: string, more: object = {}) => ({
    order_id: `id-${number}`, order_number: number, customer: 'Carla', character_name: 'Áccéntúatíon', character_realm: 'Argent Dawn', character_class: 'paladin',
    armor: 'plate', seat: 'VIP', item: null, is_absent: false, total_gold: 1200000, gold_paid: 0, balance_used: 0, is_reserved: false, is_sent: true, no_seat_left: null, to_give_back: 0, ...more,
  });
  const crew = {
    run: OPEN, leader: 'Ana', leader_extra_bp: 500, spots_taken: 1, roles: [], armor_filled: 1, pay: { sold: 1, seats: 8, share: 1, leader: 1 }, me: null, is_leader: false,
    waiting: 0, my_character: null, cannot_sign_up: null, can_manage: true, can_choose_leader: false, crew: [], table: [],
    customers: [{ character_name: 'Áccéntúatíon', character_realm: 'Argent Dawn', character_class: 'paladin', armor: 'plate', seat: 'VIP', item: null, is_absent: true }],
    seats: [
      seat('WOW-0041', { is_reserved: true, balance_used: 50000 }), seat('WOW-0042'), seat('WOW-0043', { is_sent: false }),
      seat('WOW-0044', { no_seat_left: 'No seat left: the last seat of RUN-12 is taken' }), seat('WOW-0045', { to_give_back: 900000 }),
      seat('WOW-0046', { is_sent: false, gold_paid: 200000 }),
    ],
  };
  await open(page, '/admin/raids/12', { '/booster/raids/12/crew': crew }, ADMIN);
  const seats = page.getByRole('region', { name: 'Seats and payments' });

  for (const [number, says] of [
    ['WOW-0041', /1,200,000g \+ 50,000g of balance.*Reserved/], ['WOW-0042', /They say that they paid: check it/], ['WOW-0043', /Not paid/],
    ['WOW-0044', /No seat left: the last seat of RUN-12 is taken\. Give its gold back/], ['WOW-0045', /Cancelled: 900,000g to give back/],
    ['WOW-0046', /Only 200,000g of it arrived/],
  ] as const) {
    await expect(seats.getByRole('listitem', { name: number })).toContainText(says);
  }
  await expect(seats.getByRole('link', { name: 'WOW-0044' })).toHaveAttribute('href', '/admin/orders/id-WOW-0044');
  await expect(page.getByRole('region', { name: 'Customers' })).toContainText('Cannot come');
});

const ITS_GOLD = 'You boost in RUN-12, or signed up for it: another admin, or the owner, writes down the gold and the price of its seats.';
const THEIR_OWN = 'It is your own order: another admin, or the owner, writes down its gold and its price.';
test('whoever boosts in the run reads how each payment is, and that another admin does it', async ({ page }) => {
  const seat = (number: string, more: object = {}) => ({
    order_id: `id-${number}`, order_number: number, customer: 'Carla', character_name: 'Thrall', character_realm: 'Draenor', character_class: 'paladin', armor: 'plate', seat: 'VIP', item: null,
    is_absent: false, total_gold: 1200000, gold_paid: 0, balance_used: 0, is_reserved: false, is_sent: true, no_seat_left: null, to_give_back: 0, another_writes: ITS_GOLD, ...more,
  });
  const taken = { no_seat_left: 'No seat left: the last seat of RUN-12 is taken' };
  const crew = {
    run: OPEN, leader: 'Ana', leader_extra_bp: 500, spots_taken: 1, roles: [], armor_filled: 1, pay: { sold: 1, seats: 8, share: 1, leader: 1 }, me: null, is_leader: false, waiting: 0,
    my_character: null, cannot_sign_up: null, can_manage: true, can_choose_leader: false, crew: [], table: [], customers: [], seats: [seat('WOW-0042'), seat('WOW-0044', taken)],
  };
  await open(page, '/admin/raids/12', { '/booster/raids/12/crew': () => ({ json: crew }) }, ADMIN);
  const seats = page.getByRole('region', { name: 'Seats and payments' }), one = (number: string) => seats.getByRole('listitem', { name: number });

  await expect(seats.getByText(ITS_GOLD)).toHaveCount(1);  // once for all of them
  await expect(one('WOW-0042')).toContainText('They say that they paid');
  await expect(one('WOW-0042')).not.toContainText('check it');
  await expect(one('WOW-0044')).toContainText('No seat left: the last seat of RUN-12 is taken. Make room for it, or another admin gives its gold back');

  // And whoever has a seat in it leaves only theirs
  crew.seats = [seat('WOW-0042', { another_writes: null }), seat('WOW-0043', { another_writes: THEIR_OWN })];
  await page.reload();
  await expect(one('WOW-0043')).toContainText(THEIR_OWN);
  await expect(one('WOW-0042')).toContainText('They say that they paid: check it');
  await expect(seats.getByText(THEIR_OWN)).toHaveCount(1);
});

for (const width of [390, 1440]) {
  test(`the seats and payments of 40 people fit in ${width} pixels, for the admins`, async ({ page }, info) => {
    const who = { character_name: 'Áccéntúatíon', character_realm: 'Aggra (Português)', character_class: 'death_knight', armor: 'plate', seat: 'VIP with all the loot of your armor', item: 'Voidheart of the Unending Winter' };
    const crew = {
      run: OPEN, leader: 'Ana', leader_extra_bp: 500, spots_taken: 1, roles: [], armor_filled: 1, pay: { sold: 1, seats: 30, share: 1, leader: 1 }, me: null, is_leader: false,
      waiting: 0, my_character: null, cannot_sign_up: null, can_manage: true, can_choose_leader: false, crew: [], table: [],
      customers: Array.from({ length: 30 }, (_, n) => ({ ...who, is_absent: n % 5 === 0 })),
      seats: Array.from({ length: 40 }, (_, n) => ({
        ...who, order_id: `id-${n}`, order_number: `WOW-${1000 + n}`, customer: `Clientísimo_número_${n}`, is_absent: false, total_gold: 999_999_999, gold_paid: 0, balance_used: 999_999_999,
        is_reserved: n < 30, is_sent: n % 2 === 0, no_seat_left: n >= 30 && n < 36 ? 'No seat left: “VIP with all the loot of your armor” is sold out for plate' : null, to_give_back: n >= 36 ? 999_999_999 : 0,
      })),
    };
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/admin/raids/12', { '/booster/raids/12/crew': crew }, ADMIN);
    await expect(page.getByRole('region', { name: 'Seats and payments' }).getByRole('listitem')).toHaveCount(40);

    // The page has a scroll of its own inside the panel
    expect(await page.locator('main').evaluate((main) => main.scrollWidth - main.clientWidth)).toBeLessThanOrEqual(0);
    expect(await fitsTheScreen(page)).toBe(true);
    for (const number of ['WOW-1033', 'WOW-1039']) {
      await page.getByRole('listitem', { name: number }).scrollIntoViewIfNeeded();
      await page.screenshot({ path: info.outputPath(`admin-seats-${width}-${number}.png`) });
    }
  });

  test(`at ${width} px everything of a seat fits, with the longest names`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    const long = { ...SEAT, seat: 'VIP with all the loot of your armor and the first choice', item: 'Voidheart of the Unending Winter', leader: 'Áccéntúatíon', leader_character: 'Áccéntúatíon-Aggra (Português)' };
    await open(page, '/raids/12');
    await page.getByRole('button', { name: 'Buy a seat' }).click();
    await expect(page.getByRole('button', { name: /^Order for/ })).toBeEnabled();
    expect(await fitsTheScreen(page)).toBe(true);
    await page.screenshot({ path: info.outputPath(`buy-${width}.png`), fullPage: true });

    await page.unrouteAll();
    await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, status: 'confirmed', gold_paid: 1200000, seat: long } });
    await expect(page.getByRole('region', { name: 'Your seat' })).toBeVisible();
    expect(await fitsTheScreen(page)).toBe(true);
    await page.screenshot({ path: info.outputPath(`seat-${width}.png`), fullPage: true });

    await page.unrouteAll();
    await open(page, '/lookup?order=WOW-0042', { '/orders/lookup/WOW-0042': { ...ORDER, payment_rejection_reason: 'It is not in the mail', seat: { ...long, hold: true, can_pay: false } } });
    await expect(page.getByRole('button', { name: 'I had sent it already' })).toBeVisible();
    expect(await fitsTheScreen(page)).toBe(true);
    await page.screenshot({ path: info.outputPath(`wait-${width}.png`), fullPage: true });

    await page.unrouteAll();
    const order = ofAdmin({ status: 'confirmed', gold_paid: 1200000, seat: { ...long, can_pay: false } });
    await open(page, '/admin/orders', { '/orders/': { orders: [order], total: 1, page: 1, page_size: 100 }, '/admin/boosters': [] }, ADMIN);
    await page.getByText('WOW-0042').first().click();
    await expect(page.getByRole('dialog').getByRole('link', { name: 'See RUN-12' })).toBeVisible();
    await expect(page.getByRole('dialog').getByText('EU Horde', { exact: true })).toBeInViewport({ ratio: 1 }); // it slides in
    expect(await fitsTheScreen(page)).toBe(true);
    await page.screenshot({ path: info.outputPath(`panel-${width}.png`) });
  });
}
