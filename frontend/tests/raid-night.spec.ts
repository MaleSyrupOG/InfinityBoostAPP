import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { formatLocalTime } from '../src/utils/orderTime';
import { ABYSS_NAME, CLASSES, CREW, inDays, member, MY_SIGNUP, RAID, row, RUN, TABLE } from './raids-data';

/** The night of a raid run on the web: its leader starts it and says how it went, each one reads their line and can say that it is not right, an
 *  admin closes it, and Booster Payouts pays it at once. The API is mocked: its rules and its gold are in backend/tests/test_raid_night.py,
 *  test_raid_returns.py and test_raid_payouts.py, and the same steps in Discord in bot/tests/test_raid_night.py. */

const BOOSTER = {
  id: 'b-9', discord_id: '9', discord_username: 'Bruno', role: 'booster', roles: ['customer', 'booster'], is_guild_member: true, is_banned: false,
};
const ADMIN = {
  ...BOOSTER, id: 'b-0', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true, has_seen_walkthrough: true,
};
const CARLA = { ...BOOSTER, id: 'user-001', discord_username: 'Carla', role: 'customer', roles: ['customer'] };

type Sent = { method: string; path: string; body: any };
interface Server { user: object; answers: Record<string, unknown>; after: Record<string, unknown>; sent: Sent[]; refuse?: string; socket?: WebSocketRoute }
/** The API says that the run changed, and the page reads it again. */
const tells = async (server: Server) => {
  await expect.poll(() => server.socket !== undefined).toBe(true);
  server.socket!.send(JSON.stringify({ type: 'raid_update', data: { run_number: 12 } }));
};

/** `after`: what each thing that is sent answers, by its path. The run is read again with it. */
async function open(page: Page, path: string, more: Partial<Server> = {}): Promise<Server> {
  const server: Server = { user: BOOSTER, answers: {}, after: {}, sent: [], ...more };
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { server.socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname } = new URL(request.url());
    if (request.method() !== 'GET') {
      server.sent.push({ method: request.method(), path: pathname, body: request.postDataJSON() });
      if (server.refuse) return route.fulfill({ status: 409, json: { detail: server.refuse } });
      const answer = server.after[pathname] ?? {};
      if (/\/(start|report|close|cancel|wrong|pay)$/.test(pathname) && pathname.startsWith('/booster/raids')) server.answers['/booster/raids/12/crew'] = answer;
      return route.fulfill({ json: answer });
    }
    const known: Record<string, unknown> = { '/auth/me': server.user, '/config/classes': CLASSES, '/orders/o-1/history': [], ...server.answers };
    if (known[pathname]) return route.fulfill({ json: known[pathname] });
    return route.fulfill(/^\/(orders|booster-payments)/.test(pathname) ? { json: [] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return server;
}

const HERE = '/booster/raids/12', dialog = (page: Page) => page.getByRole('alertdialog');
const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true });
const fitsTheScreen = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
const LONG = 'Áccéntúatíon';

const as = (status: string, more: object = {}) => ({ ...RUN, status, sales: 'closed', ...more });
const EVA = {
  seat_id: 'o-1', character_name: LONG, character_realm: 'Argent Dawn', character_class: 'paladin', armor: 'plate', seat: 'VIP', item: 'Voidheart' as string | null,
  is_absent: false, item_result: null as string | null,
};
const LEO = { ...EVA, seat_id: 'o-2', character_name: 'Leo', seat: 'Shared loot', item: null };
const GOES = [row('b-1', 'Ana', { is_leader: true }), row('b-2', 'Bea'), row('b-3', 'Cruz')];
const NIGHT = {
  ...TABLE, waiting: 0, me: { ...MY_SIGNUP, status: 'accepted' }, version: 4, table: GOES, customers: [EVA, LEO], crew: GOES, cannot_start: null as string | null,
  can_start_from: RUN.start_at, unchecked_payments: 0, report: null as object | null, objection: null as string | null, can_object: false, closing: null as object | null,
};
const STARTED = { ...NIGHT, run: as('in_progress'), unchecked_payments: null };
const WENT = [{ ...GOES[0], status: 'finished' }, { ...GOES[1], status: 'finished' }, { ...GOES[2], status: 'left', objection: 'I was there' }];
const REPORTED = {
  ...STARTED, run: as('reported'), table: WENT, crew: WENT.slice(0, 2), report: { bosses_killed: 6, bosses_total: 8, note: 'We were tired', number: 1 },
  customers: [{ ...EVA, item_result: 'not_given' }, { ...LEO, is_absent: true }],
};
const SEAT_LINE = {
  seat_id: 'o-1', order_number: 'WOW-0042', customer: 'Carla', character_name: LONG, character_realm: 'Argent Dawn', seat: 'VIP', item: 'Voidheart' as string | null,
  is_absent: false, item_result: 'not_given' as string | null, price: 1400000, gives_back: 500000, why: 'The item did not drop, and 2 of 8 bosses were left',
  objection: 'It dropped for somebody else' as string | null, dispute: null as string | null,
};
const CLOSING = {
  seats: [SEAT_LINE, {
    ...SEAT_LINE, seat_id: 'o-2', order_number: 'WOW-0043', customer: 'Leo', character_name: 'Leo', seat: 'Shared loot', item: null, is_absent: true, item_result: null,
    price: 400000, gives_back: 0, why: '', objection: null, dispute: 'Nobody invited me',
  }],
  boosters: [
    { booster_id: 'b-1', name: 'Ana', is_leader: true, earns: 409500, problem: null as string | null, objection: null as string | null },
    { booster_id: 'b-2', name: 'Bea', is_leader: false, earns: 370500, problem: 'Their account is suspended', objection: null },
  ],
  given_back: 500000, stays: 1300000, boosters_part: 845000, cannot_close: null as string | null,
};
const TO_CLOSE = { ...REPORTED, is_leader: false, me: null, can_choose_leader: true, seats: [], closing: CLOSING };

// ------------------------------------------------------------------------------- what is for another admin

const HELPER = { ...ADMIN, id: 'b-2', discord_username: 'Bea', is_owner: false, admin_permissions: ['MANAGE_ORDERS'] };
const NOT_THEM = 'You were in RUN-12, so its leader or another admin says how it went', NOR_LEADS = 'You finished RUN-12, so another admin makes you its leader';

test('an admin who was in the run reads how it went, and leaves its report and its leader to another one', async ({ page }) => {
  await open(page, '/admin/raids/12', { user: HELPER, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, me: { ...MY_SIGNUP, status: 'finished' }, cannot_report: NOT_THEM, cannot_lead: NOR_LEADS } } });
  const report = region(page, 'How it went');
  await expect(report).toContainText('6 of 8 bosses died');
  await expect(report).toContainText(`${NOT_THEM}.`);
  await expect(report.getByRole('button')).toHaveCount(0);

  await page.getByRole('button', { name: 'Choose another leader' }).click();
  await expect(page.getByLabel('Who leads it').getByRole('option')).toHaveText(['Choose a booster']);  // Ana leads it, and only Bea finished it too
  await expect(region(page, 'Leader')).toContainText(`${NOR_LEADS}.`);
});

test('and reads who writes it while they play', async ({ page }) => {
  await open(page, HERE, { user: HELPER, answers: { [`${HERE}/crew`]: { ...STARTED, is_leader: false, cannot_report: NOT_THEM } } });

  await expect(region(page, 'How it went')).toContainText(`${NOT_THEM}.`);
  await expect(page.getByRole('button', { name: 'Send the report' })).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ start

test('the leader reads why it cannot start yet', async ({ page }) => {
  await open(page, HERE, { answers: { [`${HERE}/crew`]: { ...NIGHT, cannot_start: 'RUN-12 can start from an hour before its time' } } });

  await expect(region(page, 'Start')).toContainText('RUN-12 can start from an hour before its time');
  await expect(page.getByRole('button', { name: 'Start the run' })).toHaveCount(0);
});

test('the leader starts it with who came, and reads what happens with a payment that waits', async ({ page }) => {
  const table = [...GOES.slice(0, 2), { ...GOES[2], problem: 'Their account is suspended' }];
  const server = await open(page, HERE, {
    answers: { [`${HERE}/crew`]: { ...NIGHT, table, unchecked_payments: 1 } }, after: { [`${HERE}/start`]: STARTED },
  });
  const start = region(page, 'Start');
  await expect(start.getByRole('checkbox', { name: 'Ana' })).toHaveCount(0);  // it does not start without them
  await expect(start.getByRole('checkbox', { name: /Cruz/ })).not.toBeChecked();  // they cannot play any more, and it says why
  await expect(start).toContainText('Their account is suspended');
  await start.getByRole('checkbox', { name: /Bea/ }).uncheck();
  await start.getByRole('button', { name: 'Start the run' }).click();

  await expect(dialog(page)).toContainText('1 payment waits for an admin to check it. If the run starts now, whoever sent it gets no seat and their gold goes back.');
  await dialog(page).getByRole('button', { name: 'Start it' }).click();

  await expect(region(page, 'How it went')).toBeVisible();
  expect(server.sent).toEqual([{ method: 'POST', path: `${HERE}/start`, body: { absent: ['b-2', 'b-3'], payments_seen: 1 } }]);
});

test('without a payment that waits it starts at once, and what is refused is said', async ({ page }) => {
  await open(page, HERE, { answers: { [`${HERE}/crew`]: NIGHT }, refuse: 'Nobody has a seat in RUN-12: it can be moved or cancelled' });

  await page.getByRole('button', { name: 'Start the run' }).click();

  await expect(page.getByText('Nobody has a seat in RUN-12: it can be moved or cancelled')).toBeVisible();
});

test('while it is played the leader takes somebody back, and takes others out', async ({ page }) => {
  const server = await open(page, HERE, {
    answers: { [`${HERE}/crew`]: { ...STARTED, table: [...GOES.slice(0, 2), { ...GOES[2], status: 'absent' }] } }, after: { [`${HERE}/boosters/b-3/accept`]: STARTED },
  });
  const cruz = region(page, 'Out of the run').getByRole('listitem', { name: 'Cruz' });
  await expect(cruz).toContainText('Did Not Come');
  await cruz.getByRole('button', { name: 'Accept' }).click();
  await expect.poll(() => server.sent[0]?.path).toBe(`${HERE}/boosters/b-3/accept`);
  await region(page, 'In the run').getByRole('listitem', { name: 'Bea' }).getByRole('button', { name: 'Take out' }).click();
  await expect(dialog(page)).toContainText('They hear that they are out and are not paid.');
});

// ------------------------------------------------------------------------------------------- how it went

test('the leader says how it went, of everybody', async ({ page }) => {
  const server = await open(page, HERE, { answers: { [`${HERE}/crew`]: STARTED }, after: { [`${HERE}/report`]: REPORTED } });
  const form = page.getByRole('form', { name: 'How it went' });
  await form.getByLabel('Bosses that died').fill('6');
  await form.getByLabel('Bosses of the raid').fill('8');
  await form.getByRole('checkbox', { name: 'Cruz finished it' }).uncheck();
  await form.getByRole('checkbox', { name: 'Leo-Argent Dawn came' }).uncheck();
  await expect(form.getByLabel(`Voidheart, of ${LONG}-Argent Dawn`)).toHaveValue('');  // nobody says it for them
  await form.getByRole('button', { name: 'Send the report' }).click();
  await expect.poll(() => server.sent).toEqual([]);  // the item is missing
  await form.getByLabel(`Voidheart, of ${LONG}-Argent Dawn`).selectOption('It did not drop');
  await form.getByLabel('Note for the admin who closes it').fill('We were tired');
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(region(page, 'How it went')).toContainText('6 of 8 bosses died');
  await expect(region(page, 'How it went')).toContainText('“We were tired”');
  await expect(region(page, 'Customers')).toContainText('It did not drop');
  await expect(region(page, 'Customers')).toContainText('Did not come');
  expect(server.sent).toEqual([{ method: 'PUT', path: `${HERE}/report`, body: {
    version: 4, bosses_killed: 6, bosses_total: 8, note: 'We were tired', finished: ['b-1', 'b-2'],
    seats: [{ seat_id: 'o-1', came: true, item: 'not_given' }, { seat_id: 'o-2', came: false, item: null }],
  } }]);
});

test('a report is corrected from what it says', async ({ page }) => {
  const server = await open(page, HERE, { answers: { [`${HERE}/crew`]: REPORTED }, after: { [`${HERE}/report`]: REPORTED } });
  await expect(region(page, 'Out of the run').getByRole('listitem', { name: 'Cruz' })).toContainText('Does not agree: “I was there”');
  await page.getByRole('button', { name: 'Correct the report' }).click();
  const form = page.getByRole('form', { name: 'How it went' });
  await expect(form.getByLabel('Bosses that died')).toHaveValue('6');
  await expect(form.getByRole('checkbox', { name: 'Cruz finished it' })).not.toBeChecked();
  await expect(form.getByRole('checkbox', { name: 'Leo-Argent Dawn came' })).not.toBeChecked();
  await expect(form.getByLabel(`Voidheart, of ${LONG}-Argent Dawn`)).toHaveValue('not_given');
  await form.getByRole('checkbox', { name: 'Cruz finished it' }).check();
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(form).toHaveCount(0);
  expect(server.sent[0].body.finished).toEqual(['b-1', 'b-2', 'b-3']);
});

test('what the API refuses of a report is in the form, with what was written', async ({ page }) => {
  await open(page, HERE, { answers: { [`${HERE}/crew`]: { ...STARTED, customers: [] } }, refuse: 'The bosses that died are 9, and the raid has 8' });
  const form = page.getByRole('form', { name: 'How it went' });
  await form.getByLabel('Bosses that died').fill('9');
  await form.getByLabel('Bosses of the raid').fill('8');
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(form.getByRole('alert')).toContainText('The bosses that died are 9, and the raid has 8');
  await expect(form.getByLabel('Bosses that died')).toHaveValue('9');
});

const CHANGED = 'RUN-12 has changed since you opened this, and you read it here as it is now.';

test('who took the place of somebody is in the report, and what was written before stays', async ({ page }) => {
  const dora = row('b-4', 'Dora', { status: 'applied' });
  const swapped = { ...STARTED, version: 5, table: [GOES[0], { ...dora, status: 'accepted' }, GOES[2], { ...GOES[1], status: 'left' }] };
  const server = await open(page, HERE, {
    answers: { [`${HERE}/crew`]: { ...STARTED, waiting: 1, table: [dora, ...GOES] } },
    after: { [`${HERE}/boosters/b-4/accept`]: swapped, [`${HERE}/report`]: REPORTED },
  });
  const form = page.getByRole('form', { name: 'How it went' });
  await form.getByLabel('Bosses that died').fill('6');
  await form.getByLabel('Bosses of the raid').fill('8');
  await form.getByRole('checkbox', { name: 'Cruz finished it' }).uncheck();
  await form.getByRole('checkbox', { name: 'Leo-Argent Dawn came' }).uncheck();
  await form.getByLabel(`Voidheart, of ${LONG}-Argent Dawn`).selectOption('It did not drop');
  await expect(form.getByRole('checkbox', { name: 'Dora finished it' })).toHaveCount(0);  // she waits
  await expect(form.getByRole('status')).toHaveCount(0);

  server.answers[`${HERE}/crew`] = swapped;
  const waits = region(page, 'Waiting').getByRole('listitem', { name: 'Dora' });
  await waits.getByLabel('Accept Dora instead of').selectOption('Bea');
  await waits.getByRole('button', { name: 'Swap' }).click();

  await expect(form.getByRole('checkbox', { name: 'Dora finished it' })).toBeChecked();
  await expect(form.getByRole('checkbox', { name: 'Bea finished it' })).not.toBeChecked();
  await expect(form.getByRole('checkbox', { name: 'Cruz finished it' })).not.toBeChecked();
  await expect(form.getByLabel('Bosses that died')).toHaveValue('6');
  await expect(form.getByRole('status')).toContainText(CHANGED);
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(region(page, 'How it went')).toContainText('6 of 8 bosses died');
  expect(server.sent[1]).toEqual({ method: 'PUT', path: `${HERE}/report`, body: {
    version: 5, bosses_killed: 6, bosses_total: 8, note: '', finished: ['b-1', 'b-4'],
    seats: [{ seat_id: 'o-1', came: true, item: 'not_given' }, { seat_id: 'o-2', came: false, item: null }],
  } });
});

test('a report that was refused because the run changed keeps what was written, and is sent again', async ({ page }) => {
  const server = await open(page, HERE, {
    answers: { [`${HERE}/crew`]: REPORTED }, after: { [`${HERE}/report`]: REPORTED }, refuse: 'Somebody has changed RUN-12 meanwhile. Load the page again to see it',
  });
  await page.getByRole('button', { name: 'Correct the report' }).click();
  const form = page.getByRole('form', { name: 'How it went' });
  await form.getByLabel('Bosses that died').fill('7');
  await form.getByLabel('Note for the admin who closes it').fill('One more died');
  await form.getByRole('checkbox', { name: 'Cruz finished it' }).check();
  server.answers[`${HERE}/crew`] = { ...REPORTED, version: 5, table: [WENT[0], { ...WENT[1], objection: 'More of them died' }, WENT[2]] };  // somebody does not agree
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(form.getByRole('status')).toContainText(CHANGED);
  await expect(form.getByRole('status')).toContainText('What you wrote is still here: look at it again before you send it.');
  await expect(form.getByRole('alert')).toHaveCount(0);  // it says to load the page again, which would lose it
  await expect(form.getByLabel('Bosses that died')).toHaveValue('7');
  await expect(form.getByLabel('Note for the admin who closes it')).toHaveValue('One more died');
  await expect(form.getByRole('checkbox', { name: 'Cruz finished it' })).toBeChecked();
  server.refuse = undefined;
  await form.getByRole('button', { name: 'Send the report' }).click();

  await expect(form).toHaveCount(0);
  expect(server.sent.map(({ body }) => [body.version, body.bosses_killed, body.finished])).toEqual([[4, 7, ['b-1', 'b-2', 'b-3']], [5, 7, ['b-1', 'b-2', 'b-3']]]);
});

// -------------------------------------------------------------------------------------- this is not right

const READS = { ...CREW, run: as('reported'), cannot_sign_up: 'RUN-12 is reported, so nobody signs up for it', me: { ...MY_SIGNUP, note: '', status: 'left' }, can_object: true, objection: null };

test('a booster reads their line, and says that it is not right', async ({ page }) => {
  const server = await open(page, HERE, {
    answers: { [`${HERE}/crew`]: READS }, after: { [`${HERE}/wrong`]: { ...READS, can_object: false, objection: 'I was there' } },
  });
  const mine = region(page, 'You');
  await expect(mine).toContainText('You did not finish it, by the report of its leader, so you are not paid for it.');
  await expect(page.getByRole('region', { name: 'Your payout' })).toHaveCount(0);
  await mine.getByRole('button', { name: 'This is not right' }).click();
  await mine.getByLabel('What happened').fill('I was there');
  await mine.getByRole('button', { name: 'Send it' }).click();

  await expect(mine).toContainText('You said that it is not right: “I was there”. An admin looks at it before the run is closed.');
  await expect(mine.getByRole('button', { name: 'This is not right' })).toHaveCount(0);
  expect(server.sent).toEqual([{ method: 'POST', path: `${HERE}/wrong`, body: { objection: 'I was there' } }]);
});

test('once it is closed a booster reads what they earn, and not an estimate', async ({ page }) => {
  await open(page, HERE, { answers: { [`${HERE}/crew`]: {
    ...READS, run: as('completed'), can_object: false, me: { ...MY_SIGNUP, status: 'finished' }, pay: { sold: 2, seats: 8, share: 370500, leader: null, is_final: true },
  } } });

  await expect(region(page, 'You')).toContainText('You finished it.');
  const pay = region(page, 'Your payout');
  await expect(pay).toContainText('370,500g');
  await expect(pay).not.toContainText(/~|estimate|At least|leader|extra/i);
});

test('while its seats are closed the payout is not final yet', async ({ page }) => {
  await open(page, HERE, { answers: { [`${HERE}/crew`]: {
    ...READS, run: as('completed'), can_object: false, me: { ...MY_SIGNUP, status: 'finished' }, pay: { sold: 2, seats: 8, share: 370500, leader: null, is_final: false },
  } } });

  await expect(region(page, 'Your payout')).toContainText('~370,500gThe run is being closed now, and it is final after that.');
});

for (const [name, run, mine, says] of [
  ['who was never in it', 'completed', null, null], ['who was not chosen', 'completed', 'declined', 'You were not in it.'],
  ['who still waited', 'reported', 'applied', 'You were not in it: nobody else was needed.'], ['who withdrew', 'completed', 'withdrawn', 'You withdrew from it.'],
] as const) {
  test(`${name} reads no payout of a run that was played`, async ({ page }) => {
    await open(page, HERE, { answers: { [`${HERE}/crew`]: {
      ...READS, run: as(run), can_object: false, me: mine && { ...MY_SIGNUP, status: mine }, pay: { sold: 2, seats: 8, share: 370500, leader: null, is_final: run === 'completed' },
    } } });

    await expect(region(page, 'The run')).toBeVisible();
    if (says) await expect(region(page, 'You')).toContainText(says);
    await expect(page.getByRole('region', { name: 'Your payout' })).toHaveCount(0);
    await expect(page.getByText('370,500g')).toHaveCount(0);
  });
}

test('what a booster said is of the report of before once it is corrected, and nobody looks at it once the run is closed', async ({ page }) => {
  const server = await open(page, HERE, { answers: { [`${HERE}/crew`]: { ...READS, objection: 'I was there' } } });
  await expect(region(page, 'You')).toContainText('You said that the report of before is not right: “I was there”.');
  await expect(region(page, 'You').getByRole('button', { name: 'This is not right' })).toBeVisible();

  server.answers[`${HERE}/crew`] = { ...READS, run: as('completed'), can_object: false, objection: 'I was there' };
  await page.reload();

  await expect(region(page, 'You')).toContainText('You said that it is not right: “I was there”.');
  await expect(region(page, 'You')).not.toContainText('An admin looks at it');
});

const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'reported', raid: ABYSS_NAME, start_at: inDays(-1), estimated_minutes: 150, cancel_until: inDays(-2),
  sales_close_at: inDays(-1), seat: 'VIP', description: 'All of it', item: 'Voidheart' as string | null, item_description: 'The trinket', leader: 'Ana', leader_character: 'Cruzada-Draenor',
  can_cancel: false, can_say_absent: false, is_absent: false, can_pay: false, hold: false, no_seat_left: null, bosses_killed: 6, bosses_total: 8,
  item_result: 'not_given' as string | null, objection: null as string | null, can_object: true, returned: 0, return_why: '', can_review: false,
};
const ORDER = {
  id: 'o-1', order_number: 'WOW-0042', verification_code: 'PAY-SEAT01', customer_id: 'user-001', booster_id: null, advertiser_id: null, service_id: RAID.id,
  status: 'in_progress', total_gold: 1400000, needs_price: false, paid_with_balance: false, gold_paid: 1400000, refund: null as object | null, selected_options: null,
  character_name: LONG, character_realm: 'Argent Dawn', character_class: 'paladin', faction: 'horde', region: 'eu', notes: null, discord_channel_id: null,
  created_at: '2026-12-29T10:00:00', updated_at: '2026-12-29T10:00:00', completed_at: null as string | null, payment_submitted_at: '2026-12-29T10:00:00', payment_due_at: null,
  pay_to: null, roll_ends_at: null, roll_count: 0, service_name: `${ABYSS_NAME} · RUN-12`, assembly_status: null, assembly_timeout_at: null, required_boosters: 1,
  role_template_override: null, current_step: null, version: 1, reorder_from_id: null, affiliate_balance_used: 0, loyalty_balance_used: 0, order_boosters: [], seat: SEAT,
};
const LOOKUP = '/lookup?order=WOW-0042';

test('the list of a booster says how a run that has started is, and how they are in it', async ({ page }) => {
  const played = (number: number, status: string, mine: string, is_leader = false) => ({
    ...STARTED, is_leader, waiting: 0, me: { ...MY_SIGNUP, status: mine }, run: { ...as(status), number, name: `RUN-${number}` },
  });
  await open(page, '/booster/raids', { answers: { '/booster/raids': [
    played(12, 'in_progress', 'absent'), played(13, 'in_progress', 'left'), played(14, 'reported', 'finished'), played(15, 'reported', 'finished', true),
    played(16, 'reported', 'applied'), played(17, 'in_progress', 'applied'),
  ] } });

  const paid = 'your payout, about', out = 'You are not paid for it';
  for (const [run, status, mine, pay] of [
    ['RUN-12', 'In Progress', 'You did not come', out], ['RUN-13', 'In Progress', 'You left it', out], ['RUN-14', 'Being Reviewed', 'You finished it', paid],
    ['RUN-15', 'Being Reviewed', 'You lead it', paid], ['RUN-16', 'Being Reviewed', 'You were not in it', out], ['RUN-17', 'In Progress', 'You wait for an answer', paid],
  ]) {
    const card = page.getByRole('article', { name: run });
    for (const text of [status, mine, pay]) await expect(card).toContainText(text);
    await expect(card.getByText(pay === paid ? out : paid)).toHaveCount(0);
    await expect(card).not.toContainText('at least');
  }
});

test('a customer reads their line on the page of their order, and says that it is not right', async ({ page }) => {
  const server = await open(page, LOOKUP, { user: CARLA, answers: { '/orders/lookup/WOW-0042': ORDER }, after: { '/raids/12/seat/wrong': {} } });
  const seat = region(page, 'Your seat');
  await expect(seat).toContainText('By the report of its leader, 6 of 8 bosses died and your item did not drop. An admin looks at it and closes the run.');
  await expect(page.getByText("You'll be notified when it's completed.")).toHaveCount(0);  // its run says how it goes
  await seat.getByRole('button', { name: 'This is not right' }).click();
  await seat.getByLabel('What happened').fill('It dropped for somebody else');
  server.answers['/orders/lookup/WOW-0042'] = { ...ORDER, seat: { ...SEAT, can_object: false, objection: 'It dropped for somebody else' } };
  await seat.getByRole('button', { name: 'Send it' }).click();

  await expect(seat).toContainText('You said that it is not right: “It dropped for somebody else”.');
  expect(server.sent).toEqual([{ method: 'POST', path: '/raids/12/seat/wrong', body: { objection: 'It dropped for somebody else' } }]);
});

const OVER = {
  ...ORDER, status: 'completed', completed_at: '2026-12-30T10:00:00', total_gold: 900000, required_boosters: 20,
  refund: { status: 'awaiting_confirmation', amount: 500000, sent_at: inDays(0), expires_at: inDays(1), confirmed_at: null },
  seat: { ...SEAT, run_status: 'completed', can_object: false, can_review: true, returned: 500000, return_why: 'The item did not drop, and 2 of 8 bosses were left' },
};

test('a part of a seat goes back with its receipt once the run is closed', async ({ page }) => {
  const server = await open(page, LOOKUP, {
    user: CARLA, answers: { '/orders/lookup/WOW-0042': OVER, '/customer/orders/o-1/has-review': { has_review: false } },
    after: { '/orders/o-1/refund/confirm': { ...OVER.refund, status: 'refunded', confirmed_at: inDays(0) } },
  });
  const seat = region(page, 'Your seat');
  await expect(seat).toContainText('This run is over: 6 of 8 bosses died and your item did not drop. 500,000g goes back to you.');
  const refund = region(page, 'Order refund');
  await expect(refund).toContainText('500,000g');
  await page.waitForTimeout(1000);  // the window that asks for an opinion opens by itself before this, and it would be over the code
  await refund.getByLabel(/^Refund Code/).fill('REF-ABCDEF123456');
  await refund.getByRole('checkbox').check();
  await refund.getByRole('button', { name: 'Confirm Refund' }).click();
  await expect(seat).toContainText('You got 500,000g back.');
  expect(server.sent[0]).toEqual({ method: 'POST', path: '/orders/o-1/refund/confirm', body: { code: 'REF-ABCDEF123456' } });
  // A seat has no team, and its opinion is of who boosted in the run
  await expect(page.getByText('How was your experience?')).toBeVisible();
  await expect(page.locator('body')).not.toContainText(/a team of|this team/i);
});

test('who did not come reads it, and is not asked for their opinion', async ({ page }) => {
  await open(page, LOOKUP, { user: CARLA, answers: { '/orders/lookup/WOW-0042': {
    ...OVER, total_gold: 1400000, refund: null, seat: { ...OVER.seat, is_absent: true, can_review: false, returned: 0, return_why: '' },
  } } });

  await expect(region(page, 'Your seat')).toContainText('This run is over: you did not come, so its gold is not given back.');
  await expect(page.getByText(/feedback/i)).toHaveCount(0);
  await expect(region(page, 'Order refund')).toHaveCount(0);
});

test('an admin reads the steps of a seat, which are the ones of its run and not the stages of an order', async ({ page }) => {
  const hour = (n: number) => `2026-12-29T1${n}:00:00`;
  const at = (n: number, to_value: string) => ({ id: `h-${n}`, order_id: 'o-1', transition_type: 'status', from_value: null, to_value, reason: null, created_at: hour(n) });
  await open(page, '/admin/orders/o-1', { user: ADMIN, answers: {
    '/orders/o-1': ORDER, '/orders/o-1/history': [at(0, 'pending'), at(1, 'confirmed'), at(2, 'in_progress')],
  } });

  const steps = page.getByRole('list').filter({ hasText: 'Pending' }).getByRole('listitem');
  await expect(steps).toHaveText([`Done: Pending${formatLocalTime(hour(0))}`, `Done: Confirmed${formatLocalTime(hour(1))}`, `In Progress${formatLocalTime(hour(2))}`, 'Completed']);
  await expect(steps.nth(2)).toHaveAttribute('aria-current', 'step');
});

// ------------------------------------------------------------------------------------------------ close

const PANEL = '/admin/raids/12';

test('an admin reads what goes back, writes another amount and closes the run', async ({ page }) => {
  const changed = { ...CLOSING, given_back: 200000, stays: 1600000, seats: [{ ...SEAT_LINE, gives_back: 200000, why: 'An admin decided it' }, CLOSING.seats[1]], boosters: [
    { ...CLOSING.boosters[0], earns: 504000 }, { ...CLOSING.boosters[1], earns: 456000 },
  ] };
  const server = await open(page, PANEL, {
    user: ADMIN, answers: { [`${HERE}/crew`]: TO_CLOSE },
    after: { [`${HERE}/closing`]: changed, [`${HERE}/close`]: { ...TO_CLOSE, run: as('completed'), closing: null, pay: { sold: 2, seats: 8, share: 456000, leader: 504000, is_final: true } } },
  });
  const close = region(page, 'Close the run');
  const eva = close.getByRole('listitem', { name: `${LONG}-Argent Dawn` });
  await expect(eva).toContainText('The item did not drop, and 2 of 8 bosses were left');
  await expect(eva).toContainText('Does not agree: “It dropped for somebody else”');
  await expect(close.getByRole('listitem', { name: 'Leo-Argent Dawn' })).toContainText('Did not come');
  await expect(close.getByRole('listitem', { name: 'Leo-Argent Dawn' })).toContainText('Has an open dispute: “Nobody invited me”');
  await expect(close.getByRole('listitem', { name: 'Bea', exact: true })).toContainText('370,500g');
  await expect(close.getByRole('listitem', { name: 'Bea', exact: true })).toContainText('Their account is suspended');
  await expect(close).toContainText('500,000g goes back and 1,300,000g stays. The part of the boosters is 845,000g of it.');

  await eva.getByLabel('Goes back').fill('200000');
  await eva.getByLabel('Goes back').press('Tab');
  await expect(close.getByRole('listitem', { name: 'Bea', exact: true })).toContainText('456,000g');
  await expect(eva).toContainText('An admin decided it');
  await close.getByRole('button', { name: 'Close the run' }).click();
  await expect(dialog(page)).toContainText('200,000g goes back to its customers, and what each booster earns is saved. It is final.');
  await dialog(page).getByRole('button', { name: 'Close the run' }).click();

  await expect(close).toHaveCount(0);
  await expect(region(page, 'What it pays')).toContainText('456,000g');
  expect(server.sent.map(({ path, body }) => [path, body])).toEqual([
    [`${HERE}/closing`, { returns: [{ seat_id: 'o-1', gold: 200000 }] }],
    [`${HERE}/close`, { version: 4, returns: [{ seat_id: 'o-1', gold: 200000 }, { seat_id: 'o-2', gold: 0 }] }],
  ]);
});

test('what changes while an admin reads it is there, and what they wrote stays', async ({ page }) => {
  const wrote = { ...SEAT_LINE, gives_back: 7, why: 'An admin decided it' };
  const server = await open(page, PANEL, {
    user: ADMIN, answers: { [`${HERE}/crew`]: TO_CLOSE }, after: { [`${HERE}/closing`]: { ...CLOSING, seats: [wrote, CLOSING.seats[1]], given_back: 7 } },
  });
  const close = region(page, 'Close the run');
  const eva = close.getByRole('listitem', { name: `${LONG}-Argent Dawn` });
  await eva.getByLabel('Goes back').fill('7');
  await eva.getByLabel('Goes back').press('Tab');
  await expect(close).toContainText('7g goes back');
  const dispute = { dispute: 'Two bosses were left' }, again = { ...CLOSING, seats: [{ ...SEAT_LINE, ...dispute }, CLOSING.seats[1]] };
  server.answers[`${HERE}/crew`] = { ...TO_CLOSE, closing: again };  // a dispute does not change the version of the run
  server.after[`${HERE}/closing`] = { ...again, seats: [{ ...wrote, ...dispute }, CLOSING.seats[1]], given_back: 7 };

  await tells(server);

  await expect(eva).toContainText('Has an open dispute: “Two bosses were left”');
  await expect(eva.getByLabel('Goes back')).toHaveValue('7');
  await expect(close.getByRole('status')).toHaveCount(0);
  const corrected = { ...again, seats: [{ ...SEAT_LINE, ...dispute, gives_back: 200000, objected_before: true }, CLOSING.seats[1]] };
  server.answers[`${HERE}/crew`] = { ...TO_CLOSE, version: 5, closing: corrected };  // and now its leader corrects the report
  server.after[`${HERE}/closing`] = { ...corrected, seats: [{ ...wrote, ...dispute, objected_before: true }, CLOSING.seats[1]], given_back: 7 };
  await tells(server);

  await expect(close.getByRole('status')).toHaveText(`${CHANGED} The amounts that you wrote stay: look at them again.`);
  await expect(eva).toContainText('Did not agree with the report of before: “It dropped for somebody else”');
  await eva.getByLabel('Goes back').fill('');  // as it is worked out
  await eva.getByLabel('Goes back').press('Tab');
  await expect(eva.getByLabel('Goes back')).toHaveValue('200000');
  await close.getByRole('button', { name: 'Close the run' }).click();
  await dialog(page).getByRole('button', { name: 'Close the run' }).click();
  await expect.poll(() => server.sent[server.sent.length - 1]).toEqual({
    method: 'POST', path: `${HERE}/close`, body: { version: 5, returns: [{ seat_id: 'o-1', gold: 200000 }, { seat_id: 'o-2', gold: 0 }] },
  });
  expect(server.sent.filter(({ path }) => path.endsWith('/closing')).map(({ body }) => body.returns)).toEqual(Array(3).fill([{ seat_id: 'o-1', gold: 7 }]));
});

test('an amount that the API refuses stays to be corrected, and nothing is closed with it', async ({ page }) => {
  const server = await open(page, PANEL, { user: ADMIN, answers: { [`${HERE}/crew`]: TO_CLOSE }, refuse: 'Eva paid 1,400,000g: no more than that goes back' });
  const close = region(page, 'Close the run'), amount = close.getByLabel('Goes back').first();
  await amount.fill('1400001');
  await amount.press('Tab');

  await expect(close.getByRole('alert')).toContainText('Eva paid 1,400,000g: no more than that goes back');
  await expect(amount).toHaveValue('1400001');
  await expect(close.getByRole('button', { name: 'Close the run' })).toBeDisabled();
  server.refuse = undefined;
  server.after[`${HERE}/closing`] = CLOSING;
  await amount.fill('5');
  await amount.press('Tab');
  await expect(close.getByRole('button', { name: 'Close the run' })).toBeEnabled();
  await expect(close.getByRole('alert')).toHaveCount(0);
});

test('what a dispute decided before the report is said with what the report gives back', async ({ page }) => {
  const closing = { ...CLOSING, seats: [{ ...SEAT_LINE, gives_back: 50000, by_report: 500000, why: 'A dispute decided it' }, { ...CLOSING.seats[1], by_report: null }] };
  await open(page, PANEL, { user: ADMIN, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, closing } } });

  const seats = region(page, 'Close the run');
  await expect(seats.getByRole('listitem', { name: `${LONG}-Argent Dawn` })).toContainText('A dispute decided itBy the report it is 500,000g');
  await expect(seats.getByRole('listitem', { name: 'Leo-Argent Dawn' })).not.toContainText('By the report');
});

test('why it cannot be closed is said, and another leader is chosen among the ones who finished', async ({ page }) => {
  const why = 'Ana leads RUN-12 and did not finish it: choose a leader among the ones who did';
  const server = await open(page, PANEL, {
    user: ADMIN, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, closing: { ...CLOSING, cannot_close: why } } }, after: { [`${HERE}/leader`]: TO_CLOSE },
  });
  await expect(region(page, 'Close the run')).toContainText(why);
  await expect(region(page, 'Close the run').getByRole('button', { name: 'Close the run' })).toBeDisabled();
  await page.getByRole('button', { name: 'Choose another leader' }).click();
  const form = region(page, 'Leader');
  await expect(form.getByLabel('Who leads it').locator('option')).toHaveText(['Choose a booster', 'Bea']);
  await form.getByLabel('Who leads it').selectOption('Bea');
  await expect(form.getByLabel('Class')).toHaveCount(0);  // they have played it already
  await form.getByRole('button', { name: 'Save the leader' }).click();

  await expect.poll(() => server.sent[0]?.body).toEqual({ user_id: 'b-2', keep: false });
});

test('a run where no boss died can be cancelled after its report', async ({ page }) => {
  const server = await open(page, PANEL, {
    user: ADMIN, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, report: { bosses_killed: 0, bosses_total: 8, note: '', number: 1 } } },
    after: { [`${HERE}/cancel`]: { ...TO_CLOSE, run: as('cancelled'), closing: null } },
  });
  await page.getByRole('button', { name: 'Cancel the run' }).click();
  await expect(dialog(page)).toContainText('Everybody who has a seat gets everything back, and nobody is paid.');
  await dialog(page).getByRole('button', { name: 'Cancel the run' }).click();

  await expect.poll(() => server.sent[0]).toEqual({ method: 'POST', path: `${HERE}/cancel`, body: { version: 4 } });
});

test('an admin with a seat in a run where no boss died reads who cancels it', async ({ page }) => {
  const why = 'You have a seat in RUN-12 that can no longer be cancelled for gold. Another admin, or the owner, cancels the run';
  await open(page, PANEL, {
    user: ADMIN, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, report: { bosses_killed: 0, bosses_total: 8, note: '', number: 1 }, cannot_cancel: why } },
  });

  await expect(region(page, 'It did not get anywhere')).toContainText(why);
  await expect(page.getByRole('button', { name: 'Cancel the run' })).toHaveCount(0);
});

test('whoever finished it and was left out is paid too', async ({ page }) => {
  const over = { ...TO_CLOSE, run: as('completed'), closing: null, pay: { sold: 2, seats: 8, share: 370500, leader: 409500, is_final: true } };
  const server = await open(page, PANEL, { user: ADMIN, answers: { [`${HERE}/crew`]: over }, after: { '/admin/raids/12/boosters/b-3/pay': { ...over, table: WENT.map((one) => ({ ...one, status: 'finished' })) } } });
  await region(page, 'Out of the run').getByRole('listitem', { name: 'Cruz' }).getByRole('button', { name: 'Pay them too' }).click();
  await expect(dialog(page)).toContainText('Cruz gets 370,500g, as the others. The platform pays it, and nobody else earns less.');
  await dialog(page).getByRole('button', { name: 'Pay them too' }).click();

  await expect(region(page, 'Out of the run')).toHaveCount(0);
  expect(server.sent[0].path).toBe('/admin/raids/12/boosters/b-3/pay');
});

// ----------------------------------------------------------------------------------------- Booster Payouts

test('a run is one line of Booster Payouts, and it is paid at once', async ({ page }) => {
  const item = {
    booster_id: 'b-2', booster_name: 'Bea', booster_discord_id: '2', total_unpaid_gold: 370500, order_count: 1, problem: 'Their account is suspended',
    unpaid_orders: [{ order_ids: ['o-1', 'o-2'], order_number: 'RUN-12 (2 seats)', run_number: 12, payout_amount: 370500, completed_at: '2026-12-30T10:00:00' }],
  };
  const server = await open(page, '/admin/payments/booster', {
    user: ADMIN, answers: {
      '/booster-payments/queue': { queue: [item], active_payments: [] }, '/booster-payments': { payments: [], total: 0 },
      '/admin/booster-earnings': { orders: [], booster_totals: [] }, '/addon/payouts': { code: null, mails: [], total: 0, left_out: [], how: [] },
    }, after: { '/booster-payments/initiate': { id: 'p-1', payment_code: 'PAY-1' } },
  });
  await expect(page.getByText('RUN-12 (2 seats)').first()).toBeVisible();
  await expect(page.getByText('Their account is suspended').first()).toBeVisible();
  await page.getByRole('button', { name: 'Start Payout' }).first().click();
  await page.getByRole('dialog').getByRole('button', { name: 'Start Payout' }).click();

  await expect.poll(() => server.sent[0]?.body).toEqual({ booster_id: 'b-2', amount: 370500, order_ids: ['o-1', 'o-2'] });
});

test('a booster finds the run in their orders, and not the ones of its customers', async ({ page }) => {
  await open(page, '/booster/orders', { answers: {
    '/orders/my-completed': { jobs: [
      { order_id: 'o-1', order_number: 'RUN-12', run_number: 12, service_name: ABYSS_NAME, character_name: null, character_realm: null, gold_amount: 370500, status: 'pending', completed_at: '2026-12-30T10:00:00', rating: null },
    ], total: 1, page: 1, page_size: 10 }, '/orders/assigned': [], '/orders/': { orders: [], total: 0, page: 1, page_size: 100 },
  } });

  await expect(page.getByRole('link', { name: 'RUN-12' })).toHaveAttribute('href', '/booster/raids/12');
});

// ----------------------------------------------------------------------------------- with everybody in it

for (const width of [390, 1440]) {
  test(`the report and the close of 40 people fit in ${width} pixels`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 });
    const many = Array.from({ length: 28 }, (_, n) => row(`b-${n}`, `${LONG}${n}`, { is_leader: n === 0, status: 'finished', character_name: LONG, objection: n % 9 ? null : 'x'.repeat(200) }));
    const customers = Array.from({ length: 12 }, (_, n) => ({ ...EVA, seat_id: `o-${n}`, character_name: `${LONG}`, seat: 'The longest name of a type of seat that somebody wrote', item_result: 'given' }));
    const closing = {
      ...CLOSING, seats: customers.map((one, n) => ({ ...SEAT_LINE, seat_id: one.seat_id, order_number: `WOW-${n}`, objection: 'y'.repeat(200), price: 123456789012 })),
      boosters: many.map((one) => ({ ...CLOSING.boosters[1], booster_id: one.booster_id, name: one.name, earns: 123456789012 })),
    };
    await open(page, PANEL, { user: ADMIN, answers: { [`${HERE}/crew`]: { ...TO_CLOSE, table: many, crew: many.map((one) => member(one.booster_id, one.name)), customers, closing } } });
    await expect(region(page, 'Close the run').getByRole('listitem')).toHaveCount(40);
    expect(await fitsTheScreen(page)).toBe(true);
    await info.attach(`close-${width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });

    await page.getByRole('button', { name: 'Correct the report' }).click();
    await expect(page.getByRole('form', { name: 'How it went' }).getByRole('checkbox')).toHaveCount(40);
    expect(await fitsTheScreen(page)).toBe(true);
    await info.attach(`report-${width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
  });
}
