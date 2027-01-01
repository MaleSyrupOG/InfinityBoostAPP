import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { ABYSS_NAME, ADMIN_RUN, CLASSES, CREW, FORM, inDays, member, MY_SIGNUP, row, RUN, RUN_FOR_BOOSTER, TABLE, THRALL } from './raids-data';

/** Who boosts in a raid run, on the web: the booster signs up, the leader and the admins answer, and each one reads what is theirs. The API
 *  is mocked: its rules are in backend/tests/test_raid_boosters.py, and the same buttons in Discord in bot/tests/test_raid_crew.py. */

const BOOSTER = {
  id: 'b-9', discord_id: '9', discord_username: 'Bruno', role: 'booster', roles: ['customer', 'booster'], is_guild_member: true, is_banned: false,
};
const ADMIN = {
  ...BOOSTER, id: 'b-0', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true, has_seen_walkthrough: true,
};
type Sent = { method: string; path: string; body: Record<string, unknown> | null };
interface Server { user: object; crew: object; runs: object[]; notices: object[]; sent: Sent[]; asked: string[]; after?: object; refuse?: string; socket?: WebSocketRoute }

async function open(page: Page, path: string, more: Partial<Server> = {}): Promise<Server> {
  const server: Server = { user: BOOSTER, crew: CREW, runs: [RUN_FOR_BOOSTER], notices: [], sent: [], asked: [], ...more };
  await page.routeWebSocket('**/ws/orders', (socket) => { socket.onMessage(() => { server.socket = socket; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname } = new URL(request.url());
    if (request.method() !== 'GET') {
      server.sent.push({ method: request.method(), path: pathname, body: request.postDataJSON() });
      if (server.refuse) return route.fulfill({ status: 409, json: { detail: server.refuse } });
      if (server.after) server.crew = server.after;
      return route.fulfill({ json: pathname.startsWith('/admin/raids') ? ADMIN_RUN : server.crew });
    }
    server.asked.push(pathname);
    const answers: Record<string, unknown> = {
      '/auth/me': server.user, '/config/classes': CLASSES, '/booster/raids': server.runs, '/booster/raids/12/crew': server.crew,
      '/admin/raids/form': FORM, '/admin/raids': { runs: [ADMIN_RUN] }, '/notifications/unread-count': { unread_count: server.notices.length },
      '/notifications': { notifications: server.notices, total: server.notices.length, unread_count: server.notices.length },
    };
    const answer = answers[pathname];
    if (answer) return route.fulfill({ json: answer });
    return route.fulfill(/^\/(orders|booster-payments)/.test(pathname) ? { json: [] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return server;
}

/** What would tell a booster that somebody else gets another amount. */
const ABOUT_THE_LEADER = /leader|extra|organizing|%|316,875/i;

/** How this browser writes a moment of the API, with its zone. */
const moment = (page: Page, value: string) => page.evaluate((at) => new Date(`${at}Z`).toLocaleString('en-US', {
  weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
}), value);
const PAGE = '/booster/raids/12', HERE = '/booster/raids/12', LONG = 'Áccéntúatíon';
const dialog = (page: Page) => page.getByRole('alertdialog');

// ---------------------------------------------------------------------------------------------- the list

test('a booster sees the runs that come, what they need and how they are in each one', async ({ page }) => {
  await open(page, '/booster/raids', { runs: [
    RUN_FOR_BOOSTER, { ...RUN_FOR_BOOSTER, run: { ...RUN, number: 13, name: 'RUN-13' }, me: { ...MY_SIGNUP, status: 'accepted' } },
    { ...TABLE, run: { ...RUN, number: 14, name: 'RUN-14' }, waiting: 3 },
  ] });

  const first = page.getByRole('article', { name: 'RUN-12' });
  await expect(first).toContainText(ABYSS_NAME);
  await expect(first).toContainText(await moment(page, RUN.start_at));
  await expect(first).toContainText('2 of 20 boosters');
  await expect(first).toContainText('Needs 4 Healer, 6 Melee DPS, 8 Ranged DPS');
  await expect(first).toContainText('~154,375g');
  await expect(first).toContainText('Not signed up');
  await expect(first).toContainText('your payout, at least');
  await expect(page.getByRole('article', { name: 'RUN-13' })).toContainText('You have a spot');
  await expect(page.getByRole('article', { name: 'RUN-14' })).toContainText('You lead it · 3 waiting');
  await expect(page.getByRole('article', { name: 'RUN-14' })).toContainText('~316,875g');  // each one reads what they get
  await expect(page.getByRole('complementary').getByRole('link', { name: /Raid Runs/ })).toContainText('3');  // who waits for their answer
  await first.getByRole('link', { name: 'See RUN-12' }).click();
  await expect(page).toHaveURL(PAGE);
});

test('no runs, and runs that cannot be read', async ({ page }) => {
  const server = await open(page, '/booster/raids', { runs: [] });
  await expect(page.getByText('No run is scheduled now.')).toBeVisible();
  server.crew = {};
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await page.route((url) => url.origin === 'http://localhost:8000', (route) => route.fulfill(
    new URL(route.request().url()).pathname === '/auth/me' ? { json: BOOSTER } : { status: 500, json: { detail: 'No' } },
  ));
  await page.reload();
  await expect(page.getByRole('alert')).toContainText("We couldn't load the raid runs.", { timeout: 15_000 });
});

// ------------------------------------------------------------------------------------------- the booster

test('a booster reads what it pays before they sign up, and signs up', async ({ page }) => {
  const server = await open(page, PAGE, {
    crew: { ...CREW, my_character: { name: 'Áccéntúatíon', realm: 'Argent Dawn', faction: 'horde' } }, after: { ...CREW, me: { ...MY_SIGNUP, note: '' } },
  });

  const facts = page.getByRole('region', { name: 'The run' });
  await expect(facts).toContainText(await moment(page, RUN.start_at));
  await expect(facts).toContainText('~2h 30m');
  await expect(facts).toContainText('Ana');
  const pay = page.getByRole('region', { name: 'Your payout' });
  await expect(pay).toContainText('~154,375g');
  await expect(pay).toContainText('2 of 8 seats are sold. The others count at the cheapest price.');
  await expect(pay).not.toContainText(ABOUT_THE_LEADER);
  const needs = page.getByRole('region', { name: 'Boosters' });
  await expect(needs).toContainText('2 of 20');
  await expect(needs.getByRole('listitem').filter({ hasText: 'Healer' })).toContainText('0 of 4');
  await expect(needs).toContainText('1 of 20 wear plate');

  const mine = page.getByRole('region', { name: 'You', exact: true }), form = page.getByRole('form', { name: 'Sign up' });
  await expect(mine).toContainText('You are not in it.');
  await mine.getByRole('button', { name: 'Sign up' }).click();
  await expect(form.getByLabel('Character')).toHaveValue('Áccéntúatíon');  // the one that they linked
  await expect(pay).toBeVisible();  // it is still there to read
  await form.getByLabel('Class').selectOption('Mage');
  await form.getByLabel('Specialization').selectOption('Fire · Ranged DPS');
  await form.getByLabel(/killed bosses/).check();
  await form.getByLabel('Note for the leader').fill('Frost too');
  await form.getByRole('button', { name: 'Sign up' }).click();

  await expect(page.getByText('You wait for an answer.')).toBeVisible();
  expect(server.sent).toEqual([{ method: 'PUT', path: `${HERE}/signup`, body: {
    character_name: 'Áccéntúatíon', character_realm: 'Argent Dawn', character_class: 'mage', spec: 'fire', killed_bosses: true, note: 'Frost too',
    faction: 'horde',
  } }]);
  await expect(form).toHaveCount(0);
});

test('who waits edits what they wrote, or withdraws', async ({ page }) => {
  const server = await open(page, PAGE, { crew: { ...CREW, me: MY_SIGNUP } });
  const mine = page.getByRole('region', { name: 'You', exact: true });
  await expect(mine).toContainText('Fire Mage · Mago-Draenor');
  await mine.getByRole('button', { name: 'Edit', exact: true }).click();
  const form = page.getByRole('form', { name: 'Your character' });
  await expect(mine).toHaveCount(0);  // the card is the form now
  await expect(form.getByLabel('Class')).toHaveValue('mage');
  await expect(form.getByLabel('Specialization')).toHaveValue('fire');
  await form.getByLabel('Class').selectOption('Paladin');
  await expect(form.getByLabel('Specialization')).toHaveValue('');  // no paladin plays Fire
  await form.getByLabel('Specialization').selectOption('Holy · Healer');
  await form.getByRole('button', { name: 'Save changes' }).click();
  await expect(form).toHaveCount(0);
  expect(server.sent[0].body).toEqual({
    character_name: 'Mago', character_realm: 'Draenor', character_class: 'paladin', spec: 'holy', killed_bosses: false, note: 'Frost too', faction: 'horde',
  });

  server.after = { ...CREW, me: { ...MY_SIGNUP, status: 'withdrawn' } };
  await mine.getByRole('button', { name: 'Withdraw' }).click();
  await expect(dialog(page)).toContainText('You will not wait for a spot any more.');
  await dialog(page).getByRole('button', { name: 'Withdraw' }).click();
  await expect(mine).toContainText('You withdrew.');
  expect(server.sent[1]).toEqual({ method: 'POST', path: `${HERE}/withdraw`, body: null });
  await expect(mine.getByRole('button', { name: 'Sign up' })).toBeVisible();  // they can come back
});

test('who cannot sign up reads why', async ({ page }) => {
  await open(page, PAGE, { crew: { ...CREW, cannot_sign_up: 'You have a seat in RUN-12, so you cannot be a booster of it too' } });

  const mine = page.getByRole('region', { name: 'You', exact: true });
  await expect(mine).toContainText('You have a seat in RUN-12, so you cannot be a booster of it too');
  await expect(mine.getByRole('button')).toHaveCount(0);
});

test('what the API refuses is in the form, with what was written', async ({ page }) => {
  await open(page, PAGE, { refuse: 'The channel of the run is in our Discord server, so you have to be in it. Join it, and then sign up' });
  const form = page.getByRole('form', { name: 'Sign up' });
  await page.getByRole('button', { name: 'Sign up' }).click();
  await form.getByLabel('Class').selectOption('Mage');
  await form.getByLabel('Specialization').selectOption('Fire · Ranged DPS');
  await form.getByLabel('Character').fill('Mago');
  await form.getByLabel('Realm').fill('Draenor');
  await form.getByLabel('Faction').selectOption('Horde');
  await form.getByRole('button', { name: 'Sign up' }).click();

  await expect(form.getByRole('alert')).toContainText('Join it, and then sign up');
  await expect(form.getByLabel('Character')).toHaveValue('Mago');
});

test('who has a spot sees who goes, and says that they cannot come', async ({ page }) => {
  const server = await open(page, PAGE, {
    crew: { ...CREW, me: { ...MY_SIGNUP, status: 'accepted' }, cannot_sign_up: 'You have a spot in RUN-12 already', crew: TABLE.crew, customers: [THRALL] },
    after: { ...CREW, me: { ...MY_SIGNUP, status: 'withdrawn' } },
  });
  const mine = page.getByRole('region', { name: 'You', exact: true });
  await expect(mine).toContainText('You have a spot.');
  await expect(mine.getByRole('button', { name: /Edit|character/ })).toHaveCount(0);  // its leader changes what they play
  const team = page.getByRole('region', { name: 'Who goes' });
  await expect(team.getByRole('listitem').first()).toContainText('Ana');
  await expect(team.getByRole('listitem').first()).toContainText('Leader');
  await expect(page.getByRole('region', { name: 'Customers' })).toContainText('Thrall-Draenor');
  await expect(page.getByRole('region', { name: 'Customers' })).toContainText('VIP · Voidheart');
  await expect(page.getByRole('region', { name: 'Waiting' })).toHaveCount(0);

  await page.getByRole('button', { name: "I can't come" }).click();
  await expect(dialog(page)).toContainText('Your spot goes to somebody else, and the leader is told.');
  expect(server.sent).toEqual([]);
  await dialog(page).getByRole('button', { name: "I can't come" }).click();
  await expect(page.getByText('You withdrew.')).toBeVisible();
});

test('who cannot come to a run without a leader reads that the admins are told', async ({ page }) => {
  await open(page, PAGE, { crew: { ...CREW, leader: null, me: { ...MY_SIGNUP, status: 'accepted' }, cannot_sign_up: 'You have a spot already' } });
  await page.getByRole('button', { name: "I can't come" }).click();

  await expect(dialog(page)).toContainText('Your spot goes to somebody else, and the admins are told.');
});

for (const [status, says] of [
  ['accepted', 'This run is cancelled, so nobody is paid for it.'], ['declined', 'This run is cancelled, and your sign-up is over.'],
]) {
  test(`who was ${status} in a run that is cancelled reads that it is`, async ({ page }) => {
    await open(page, PAGE, { crew: {
      ...CREW, run: { ...RUN, status: 'cancelled', sales: 'closed' }, me: { ...MY_SIGNUP, status }, cannot_sign_up: 'RUN-12 is cancelled, so nobody signs up for it',
    } });
    const mine = page.getByRole('region', { name: 'You', exact: true });

    await expect(mine).toContainText(says);
    await expect(mine).not.toContainText(/You have a spot|You can still be accepted/);
    await expect(mine.getByRole('button')).toHaveCount(0);
  });
}

const KEPT_OUT = 'You said that a seat of RUN-12 was paid, so somebody else boosts in it';
for (const [name, me, status] of [
  ['who did not sign up', null, 'scheduled'], ['who was not chosen', 'declined', 'scheduled'], ['who withdrew', 'withdrawn', 'scheduled'], ['who left it', 'left', 'in_progress'],
] as const) {
  test(`an admin who said that a seat was paid reads that somebody else boosts in it: ${name}`, async ({ page }) => {
    await open(page, PAGE, { crew: { ...CREW, run: { ...RUN, status }, me: me && { ...MY_SIGNUP, status: me }, cannot_sign_up: KEPT_OUT, kept_out: KEPT_OUT } });
    const mine = page.getByRole('region', { name: 'You', exact: true });

    await expect(mine).toContainText(KEPT_OUT);
    if (me) await expect(mine).toContainText('You are not in it.');
    await expect(mine).not.toContainText(/still be accepted|take you back/);
    await expect(mine.getByRole('button')).toHaveCount(0);
  });
}

test('and the page of the admins says it in place of the way to boost in it', async ({ page }) => {
  const admin = { ...TABLE, me: null, is_leader: false, can_choose_leader: true }, ways = page.getByRole('link', { name: 'open it as a booster' });
  const server = await open(page, '/admin/raids/12', { user: ADMIN, crew: admin });
  await expect(ways).toBeVisible();

  server.crew = { ...admin, cannot_sign_up: KEPT_OUT, kept_out: KEPT_OUT };
  await page.reload();
  await expect(page.getByText(`${KEPT_OUT}.`)).toBeVisible();
  await expect(ways).toHaveCount(0);
});

test('the table says why somebody is not put in the run where the button would be', async ({ page }) => {
  const [says, pays] = ['Dana said that a seat of RUN-12 was paid, so somebody else boosts in it', 'Bea wrote what RUN-12 pays, and it is not the usual: another admin, or the owner, puts them in it'];
  const table = TABLE.table.map((one) => ({ ...one, kept_out: { 'b-4': says, 'b-2': pays }[one.booster_id] ?? null }));
  await open(page, PAGE, { crew: { ...TABLE, table } });
  const waits = page.getByRole('region', { name: 'Waiting' }).getByRole('listitem', { name: 'Bea' }), out = page.getByRole('region', { name: 'Out of the run' }).getByRole('listitem', { name: 'Dana' });

  await expect(waits).toContainText(`${pays}.`);
  await expect(out).toContainText(`${says}.`);
  await expect(waits.getByRole('button')).toHaveText(['Decline']);  // that is still for who answers them
  await expect(waits.getByRole('combobox')).toHaveCount(0);
  await expect(out.getByRole('button')).toHaveCount(0);
});

test('nor does the form of its leader offer them, and it says who else it cannot be', async ({ page }) => {
  const table = TABLE.table.map((one) => ({ ...one, kept_out: one.booster_id === 'b-2' ? 'Bea said that a seat of RUN-12 was paid, so somebody else boosts in it' : null }));
  const server = await open(page, '/admin/raids/12', { user: ADMIN, crew: { ...TABLE, me: null, is_leader: false, can_choose_leader: true, table, seats: [] } });
  const form = page.getByRole('region', { name: 'Leader' }), says = 'Whoever said that one of its seats was paid does not lead it.';
  await form.getByRole('button', { name: 'Choose another leader' }).click();
  await expect(form.getByLabel('Who leads it').getByRole('option')).toHaveText(['Choose a booster']);
  await expect(form).not.toContainText(says);  // nobody has bought any

  // Nor whoever has a place in it and cannot lead it
  server.crew = { ...server.crew, table: TABLE.table.map((one) => (one.booster_id === 'b-2' ? { ...one, status: 'accepted', cannot_lead: 'Bea said that a seat of RUN-12 was paid, so somebody else boosts in it' } : one)) };
  await page.reload();
  await form.getByRole('button', { name: 'Choose another leader' }).click();
  await expect(form.getByLabel('Who leads it').getByRole('option')).toHaveText(['Choose a booster']);

  server.crew = { ...server.crew, seats: [{
    ...THRALL, seat_id: 'o-9', order_id: 'o-9', order_number: 'WOW-0009', customer: 'Leo', total_gold: 400000, gold_paid: 400000, balance_used: 0, is_reserved: true, is_sent: false, no_seat_left: null, to_give_back: 0, returned: 0,
  }] };
  await page.reload();
  await form.getByRole('button', { name: 'Choose another leader' }).click();
  await expect(form).toContainText(says);
});

test('a leader that an admin named writes what they play, also when somebody else leads it', async ({ page }) => {
  const named = { ...MY_SIGNUP, character_name: null, character_realm: null, faction: null, note: '', status: 'accepted' };
  const server = await open(page, PAGE, { crew: { ...CREW, leader: 'Bea', me: named, crew: TABLE.crew, customers: [] } });
  const mine = page.getByRole('region', { name: 'You', exact: true });
  await expect(mine).toContainText('You have a spot.');
  await expect(mine).toContainText('Write your character, so that the others know whom to look for.');
  await mine.getByRole('button', { name: 'Add your character' }).click();
  await expect(page.getByRole('form', { name: 'Your character' }).getByLabel('Note for the leader')).toBeVisible();

  // And if they are out, they never signed up: they can
  server.crew = { ...CREW, leader: 'Bea', me: { ...named, status: 'declined' } };
  await page.reload();
  await expect(mine).toContainText('You are out of the run. You can sign up for it.');
  await mine.getByRole('button', { name: 'Sign up' }).click();
  await expect(page.getByRole('form', { name: 'Sign up' })).toBeVisible();
});

test('who leads it writes their character before anything else, and no note for themselves', async ({ page }) => {
  const named = { ...MY_SIGNUP, character_name: null, character_realm: null, faction: null, status: 'accepted' };
  const server = await open(page, PAGE, { crew: { ...TABLE, me: named, my_character: { name: LONG, realm: 'Argent Dawn', faction: 'horde' } }, after: { ...TABLE, me: { ...named, character_name: LONG, character_realm: 'Argent Dawn', faction: 'horde' } } });
  const mine = page.getByRole('region', { name: 'You', exact: true });
  await expect(mine).toContainText('You lead it.Fire Mage“Frost too”Write your character, so that the others know whom to look for.');
  await mine.getByRole('button', { name: 'Add your character' }).click();
  const form = page.getByRole('form', { name: 'Your character' });
  await expect(form.locator('label')).toHaveText(['Character', 'Realm', 'Faction', 'Class', 'Specialization', /killed bosses of this raid this week/]);
  await expect(form.getByLabel('Character')).toHaveValue(LONG);  // the one that they linked
  await form.getByRole('button', { name: 'Save changes' }).click();

  await expect(mine).toContainText(`Fire Mage · ${LONG}-Argent Dawn`);
  await expect(mine.getByRole('button', { name: 'Edit', exact: true })).toBeVisible();
  // What they had written when somebody else led it is as it was
  expect(server.sent[0].body).toMatchObject({ character_name: LONG, character_realm: 'Argent Dawn', faction: 'horde', note: 'Frost too' });
});

test('once somebody else leads it, they read what they get and nothing of the leader', async ({ page }) => {
  const mine = { ...MY_SIGNUP, status: 'accepted' };
  const server = await open(page, PAGE, { crew: { ...TABLE, me: mine } });
  const pay = page.getByRole('region', { name: 'Your payout' });
  await expect(pay).toContainText('~316,875gAt least.');
  await expect(pay).not.toContainText(/154,375|extra|organizing|%/i);

  server.crew = { ...CREW, leader: 'Bea', me: mine, cannot_sign_up: 'You have a spot in RUN-12 already', crew: TABLE.crew, customers: [] };
  await page.reload();

  await expect(pay).toContainText('~154,375gAt least.');
  await expect(pay).not.toContainText(ABOUT_THE_LEADER);
});

for (const [panel, user] of [['booster', BOOSTER], ['admin', ADMIN]] as const) {
  test(`the address of a run in the ${panel} panel can have its name`, async ({ page }) => {
    await open(page, `/${panel}/raids/RUN-12`, { user, crew: { ...TABLE, can_choose_leader: panel === 'admin' } });
    await expect(page.getByRole('region', { name: 'The run', exact: true })).toBeVisible();
    await expect(page.getByRole('main')).toContainText('RUN-12');
    if (panel === 'admin') await expect(page.getByRole('navigation', { name: 'Breadcrumb' })).toHaveText('Admin>Orders>Raid Runs>RUN-12');
    await expect(page.getByText('RUN-RUN-12')).toHaveCount(0);

    await page.goto(`/${panel}/raids/`);
    await expect(page.getByRole('heading', { name: 'Raid Runs' })).toBeVisible();
    await expect(page.getByText('RUN-undefined')).toHaveCount(0);
  });
}

// ----------------------------------------------------------------------------- the leader and the admins

test('the leader answers the boosters', async ({ page }) => {
  const server = await open(page, PAGE, { crew: TABLE });
  const waiting = page.getByRole('region', { name: 'Waiting' }).getByRole('listitem', { name: 'Bea' });
  await expect(waiting).toContainText('Fire Mage');
  await expect(waiting).toContainText('Wears cloth, in a run of plate');
  await expect(waiting).toContainText('Has killed bosses this week');
  await expect(waiting).toContainText('Frost too');
  await expect(page.getByRole('region', { name: 'Your payout' })).toContainText('~316,875gAt least.');  // what they get, and not what the others do
  const going = page.getByRole('region', { name: 'In the run' });
  await expect(going.getByRole('listitem', { name: 'Cruz' })).toContainText('Their account is suspended');
  await expect(going.getByRole('listitem', { name: 'Ana' }).getByRole('button', { name: 'Take out' })).toHaveCount(0);  // they lead

  await waiting.getByRole('button', { name: 'Accept', exact: true }).click();
  await expect.poll(() => server.sent.length).toBe(1);
  await waiting.getByRole('button', { name: 'Decline' }).click();
  await expect.poll(() => server.sent.length).toBe(2);
  await waiting.getByLabel('Accept Bea instead of').selectOption('Cruz');
  await waiting.getByRole('button', { name: 'Swap' }).click();
  await expect.poll(() => server.sent.length).toBe(3);
  await going.getByRole('listitem', { name: 'Cruz' }).getByLabel('What Cruz plays').selectOption('Holy · Healer');
  await expect.poll(() => server.sent.length).toBe(4);
  await going.getByRole('listitem', { name: 'Cruz' }).getByRole('button', { name: 'Take out' }).click();
  await expect(dialog(page)).toContainText('Take Cruz out of RUN-12?');
  await dialog(page).getByRole('button', { name: 'Take out' }).click();
  await expect.poll(() => server.sent.length).toBe(5);
  await page.getByRole('region', { name: 'Out of the run' }).getByRole('listitem', { name: 'Dana' }).getByRole('button', { name: 'Accept', exact: true }).click();
  await expect.poll(() => server.sent.length).toBe(6);

  expect(server.sent).toEqual([
    { method: 'POST', path: `${HERE}/boosters/b-2/accept`, body: {} }, { method: 'POST', path: `${HERE}/boosters/b-2/decline`, body: null },
    { method: 'POST', path: `${HERE}/boosters/b-2/accept`, body: { instead_of: 'b-3' } },
    { method: 'PUT', path: `${HERE}/boosters/b-3/spec`, body: { spec: 'holy' } }, { method: 'POST', path: `${HERE}/boosters/b-3/decline`, body: null },
    { method: 'POST', path: `${HERE}/boosters/b-4/accept`, body: {} },
  ]);
  await expect(page.getByRole('region', { name: 'Leader' })).toHaveCount(0);  // only an admin chooses another one
});

test('with every spot taken there is only the swap', async ({ page }) => {
  await open(page, PAGE, { crew: { ...TABLE, spots_taken: 20 } });
  const waiting = page.getByRole('region', { name: 'Waiting' }).getByRole('listitem', { name: 'Bea' });

  await expect(waiting.getByRole('button', { name: 'Accept', exact: true })).toBeDisabled();
  await expect(page.getByText('Every spot is taken: swap somebody, or take them out first.')).toBeVisible();
  await expect(waiting.getByRole('button', { name: 'Swap' })).toBeDisabled();  // until somebody is chosen
});

test('why the API refuses an answer is said, and the table is read again', async ({ page }) => {
  const why = 'RUN-12 has its 20 boosters. Take somebody out first, or swap them in one step';
  const server = await open(page, PAGE, { crew: TABLE, refuse: why });
  await expect(page.getByRole('region', { name: 'Waiting' })).toBeVisible();
  const before = server.asked.filter((path) => path.endsWith('/crew')).length;
  await page.getByRole('region', { name: 'Waiting' }).getByRole('button', { name: 'Accept', exact: true }).click();

  await expect(page.getByText(why)).toBeVisible();
  await expect.poll(() => server.asked.filter((path) => path.endsWith('/crew')).length).toBeGreaterThan(before);
});

test('an admin opens the table from the panel, and chooses another leader', async ({ page }) => {
  const admin = { ...TABLE, me: null, is_leader: false, can_choose_leader: true };
  const server = await open(page, '/admin/raids', { user: ADMIN, crew: admin });
  await page.getByRole('link', { name: 'Boosters and seats of RUN-12' }).click();
  await expect(page).toHaveURL('/admin/raids/12');
  await expect(page.getByRole('region', { name: 'Waiting' }).getByRole('listitem', { name: 'Bea' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign up' })).toHaveCount(0);  // here they manage it
  await expect(page.getByRole('region', { name: 'What it pays' })).toContainText('~154,375g for each booster');
  await expect(page.getByRole('region', { name: 'What it pays' })).toContainText('The leader gets 5% of the part of the boosters for organizing it: ~316,875g in all.');
  await expect(page.getByRole('region', { name: 'Your payout' })).toHaveCount(0);  // they earn nothing in it

  const form = page.getByRole('region', { name: 'Leader' });
  await form.getByRole('button', { name: 'Choose another leader' }).click();
  await form.getByLabel('Who leads it').selectOption('Bea');
  await expect(form.getByLabel('Ana stays as a booster, if a spot is free')).toBeChecked();
  await form.getByLabel('Class').selectOption('Paladin');
  await form.getByLabel('Specialization').selectOption('Protection · Tank');
  await form.getByRole('button', { name: 'Save the leader' }).click();
  await expect.poll(() => server.sent).toEqual([{
    method: 'POST', path: `${HERE}/leader`, body: { user_id: 'b-2', character_class: 'paladin', spec: 'protection', keep: true },
  }]);
});

test('an admin without the permission of the orders does not open it', async ({ page }) => {
  await open(page, '/admin/raids/12', { user: { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_CATALOG'] } });

  await expect(page.getByRole('alert')).toContainText("You don't have permission to manage the raid runs.");
});

test('the form of a run asks what the leader of before does', async ({ page }) => {
  const server = await open(page, '/admin/raids', { user: ADMIN });
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const form = page.getByRole('dialog');
  const stays = form.getByLabel('Ana stays as a booster, if a spot is free');
  await expect(stays).toHaveCount(0);
  await form.getByLabel('Who leads it').selectOption('Bea');
  await stays.check();
  await form.getByRole('button', { name: 'Save changes' }).click();

  await expect.poll(() => server.sent[0]?.body).toMatchObject({ keep_leader: true, leader: { user_id: 'b-2' } });
});

// -------------------------------------------------------------------------------------------------- live

test('a change of the run shows at once', async ({ page }) => {
  const server = await open(page, PAGE, { crew: { ...CREW, me: MY_SIGNUP } });
  await expect(page.getByText('You wait for an answer.')).toBeVisible();
  await expect.poll(() => server.socket !== undefined).toBe(true);
  await page.waitForTimeout(500);

  server.crew = { ...CREW, me: { ...MY_SIGNUP, status: 'accepted' }, crew: TABLE.crew, customers: [] };
  server.socket!.send(JSON.stringify({ type: 'raid_update', data: { run_number: 12 } }));

  await expect(page.getByText('You have a spot.')).toBeVisible({ timeout: 3000 });
});

test('a run is read again every 30 seconds', async ({ page }) => {
  await page.clock.install();
  const server = await open(page, PAGE);
  await expect(page.getByRole('region', { name: 'The run' })).toBeVisible();
  const before = server.asked.filter((path) => path.endsWith('/crew')).length;

  await page.clock.fastForward(31_000);

  await expect.poll(() => server.asked.filter((path) => path.endsWith('/crew')).length).toBeGreaterThan(before);
});

test.describe('in Madrid', () => {
  test.use({ timezoneId: 'Europe/Madrid' });

  test('a notice says its time on the clock of whoever reads it, in the bell and in its pop-up', async ({ page }) => {
    const message = 'You have a spot in RUN-12 as Fire Mage. It starts <t:4071067200:f>.', says = 'It starts Fri, Jan 2, 2099, 09:00 PM GMT+1.';
    const server = await open(page, PAGE, { notices: [{
      id: 'n-1', type: 'progress_update', title: 'You Are in RUN-12', message, is_read: false, order_number: null, url: PAGE, created_at: inDays(0),
    }] });
    await page.getByRole('button', { name: 'Notifications' }).first().click();
    await expect(page.getByText(says)).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open' })).toHaveAttribute('href', PAGE);
    await page.keyboard.press('Escape');
    await expect.poll(() => server.socket !== undefined).toBe(true);
    await page.waitForTimeout(300);

    server.socket!.send(JSON.stringify({ type: 'notification', data: { notification_type: 'progress_update', title: 'You Are in RUN-12', message } }));

    await expect(page.locator('[data-sonner-toast]')).toContainText(says);
  });
});

// ------------------------------------------------------------------------------------------ 40 people

const SPECS = [['paladin', 'protection', 'tank'], ['paladin', 'holy', 'healer'], ['mage', 'fire', 'rdps']];
const many = Array.from({ length: 40 }, (_, n) => {
  const [character_class, spec, role] = SPECS[n % 3];
  return { id: `b-${n}`, name: `Boosterísimo_número_${n}`, more: { character_class, spec, role, character_name: 'Áccéntúatíón', character_realm: 'Aggra (Português)' } };
});
const FULL = {
  ...TABLE, spots_taken: 40, waiting: 10, crew: many.map(({ id, name, more }) => member(id, name, more)),
  customers: Array.from({ length: 12 }, () => ({ ...THRALL, character_name: 'Áccéntúatíón', character_realm: 'Aggra (Português)' })),
  table: [
    ...many.slice(0, 10).map(({ id, name, more }) => row(`w-${id}`, name, { ...more, status: 'applied', note: 'W'.repeat(300), warnings: ['Tank is full: 2 of 2'] })),
    ...many.map(({ id, name, more }) => row(id, name, more)),
  ],
};

for (const width of [390, 1440]) {
  test(`40 people with long names fit in ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, PAGE, { crew: FULL });
    await expect(page.getByRole('region', { name: 'In the run' }).getByRole('listitem')).toHaveCount(40);

    // The page has a scroll of its own inside the panel
    expect(await page.locator('main').evaluate((main) => main.scrollWidth - main.clientWidth)).toBeLessThanOrEqual(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}
