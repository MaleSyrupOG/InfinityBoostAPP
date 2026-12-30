import { expect, test, type Page } from '@playwright/test';
import { ABYSS_NAME, ADMIN_RUN, CLASSES, CREW, FORM, inDays, MY_SIGNUP, RAID, row, RUN, RUN_FOR_BOOSTER, TABLE, THRALL } from './raids-data';

/** Alliance and Horde in a raid run: a run can be only for one of them, a booster says the faction of their character, and a customer whom the
 *  leader may not be able to invite reads how they get in. The API is mocked: its rules and its words are in
 *  backend/tests/test_raid_faction.py, and Discord does the same in bot/tests/test_raid_faction.py. */

const SOMEBODY = { id: 'u-1', discord_id: '9', discord_username: 'Bruno', is_guild_member: true, is_banned: false, has_seen_walkthrough: true };
const CUSTOMER = { ...SOMEBODY, role: 'customer', roles: ['customer'] };
const BOOSTER = { ...SOMEBODY, role: 'booster', roles: ['customer', 'booster'] };
const ADMIN = { ...SOMEBODY, role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const HOW = 'Its leader plays Alliance and you Horde, so the game may not let them invite you: they put the raid in the Group Finder.';
const MARK = 'Plays Horde and the leader Alliance: they may have to come in by the Group Finder';
const SAVED = [
  { id: 'c-1', name: 'Hordeña', realm: 'Draenor', region: 'eu', faction: 'horde', character_class: 'paladin', is_default: true },
  { id: 'c-2', name: 'Aliada', realm: 'Draenor', region: 'eu', faction: 'alliance', character_class: 'paladin', is_default: false },
];
const PRICE = {
  seat: 1200000, full_seat: 1200000, item: 0, price: 1200000, loyalty_discount_gold: 0, loyalty_discount_display: null, affiliate_balance: 0, loyalty_balance: 0,
  affiliate_balance_used: 0, loyalty_balance_used: 0, to_pay: 1200000,
};
const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: ABYSS_NAME, start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until,
  sales_close_at: RUN.sales_close_at, seat: 'VIP', description: '', item: null, item_description: null, leader: 'Ana' as string | null, leader_character: 'Cruzada-Draenor' as string | null,
  can_cancel: true, can_say_absent: false, is_absent: false, can_pay: false, hold: false, no_seat_left: null, gets_in: null as string | null,
};
const ORDER = {
  id: 'o-1', order_number: 'WOW-0042', verification_code: 'PAY-SEAT01', customer_id: 'u-1', booster_id: null, advertiser_id: null, service_id: RAID.id, status: 'confirmed',
  total_gold: 1200000, needs_price: false, paid_with_balance: false, gold_paid: 1200000, refund: null, selected_options: null, character_name: 'Hordeña',
  character_realm: 'Draenor', character_class: 'paladin', faction: 'horde', region: 'eu', notes: null, discord_channel_id: null, created_at: '2026-12-29T10:00:00',
  updated_at: '2026-12-29T10:00:00', completed_at: null, payment_submitted_at: '2026-12-29T10:00:00', payment_due_at: inDays(1), pay_to: null, roll_ends_at: null,
  roll_count: 0, service_name: `${ABYSS_NAME} · RUN-12`, assembly_status: null, assembly_timeout_at: null, required_boosters: 1, role_template_override: null,
  current_step: null, version: 1, reorder_from_id: null, affiliate_balance_used: 0, loyalty_balance_used: 0, order_boosters: [], seat: SEAT,
};

type Sent = { path: string; body: Record<string, unknown> | null };

/** Opens a page. `answers` is read at each request. `refuses` is what the API says to whatever is sent. */
async function open(page: Page, path: string, user: object, answers: Record<string, unknown> = {}, refuses?: string): Promise<Sent[]> {
  const sent: Sent[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  const run = (answers['/raids/12'] ?? RUN) as typeof RUN;
  const known: Record<string, unknown> = {
    '/auth/me': user, '/config/classes': CLASSES, '/raids': [run], '/raids/12': run, '/raids/12/seat': { run, cannot_buy: null, seat: null },
    '/customer/characters': SAVED, '/raids/12/seat/price': PRICE, '/orders/lookup/WOW-0042': ORDER, '/orders/o-1/history': [], '/booster/raids/12/crew': CREW,
    '/admin/raids': { runs: [ADMIN_RUN] }, '/admin/raids/form': FORM,
  };
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname } = new URL(request.url());
    if (request.method() !== 'GET' && !pathname.endsWith('/price')) {
      sent.push({ path: pathname, body: request.postDataJSON() });
      if (refuses) return route.fulfill({ status: 409, json: { detail: refuses } });
      if (pathname === '/raids/12/seat') return route.fulfill({ json: ORDER });
      if (pathname.startsWith('/admin/raids')) return route.fulfill({ json: { ...ADMIN_RUN, ...request.postDataJSON(), leader: ADMIN_RUN.leader, sells: ADMIN_RUN.sells } });
    }
    const answer = answers[pathname] ?? known[pathname];
    return route.fulfill(answer ? { json: answer } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return sent;
}

const card = (page: Page) => page.getByRole('article', { name: 'RUN-12' });
const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true });

// ------------------------------------------------------------------------------------ a run of only one

for (const [faction, says] of [['horde', 'Only Horde'], ['both', null]] as const) {
  test(`every page of a run of ${faction} says ${says ?? 'nothing of it'}`, async ({ page }) => {
    const run = { ...RUN, faction, armor: 'plate' };
    await open(page, '/raids', ADMIN, {
      '/raids': [run], '/raids/12': run, '/booster/raids': [{ ...RUN_FOR_BOOSTER, run }], '/booster/raids/12/crew': { ...CREW, run }, '/admin/raids': { runs: [{ ...ADMIN_RUN, faction }] },
    });
    const isSaid = async (where: ReturnType<typeof card>) => {
      await expect(where).toContainText('Plate', { ignoreCase: true });
      if (says) await expect(where).toContainText(says);
      else await expect(where).not.toContainText(/Only (Alliance|Horde)/);
    };

    await isSaid(card(page));
    await page.goto('/raids/12');
    await isSaid(region(page, 'The run'));
    await page.goto('/booster/raids');
    await isSaid(card(page));
    await page.goto('/admin/raids');
    await isSaid(card(page));
    await page.goto('/booster/raids/12');
    if (says) await expect(region(page, 'The run')).toContainText(`Faction${says}`);
    else await expect(region(page, 'The run')).not.toContainText('Faction');
  });
}

test('nobody is asked for their faction to buy a seat in a run of only one', async ({ page }) => {
  const sent = await open(page, '/raids/12', CUSTOMER, { '/raids/12': { ...RUN, faction: 'alliance' } });
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  const form = page.getByRole('form', { name: 'Buy a seat' });

  await expect(form.getByText('This run is only for the Alliance.')).toBeVisible();
  await expect(form.getByLabel('Faction')).toHaveCount(0);
  await expect(form.getByLabel('One of your characters').locator('option')).toHaveText(['Write another one', 'Aliada-Draenor']);  // the ones that can go
  await form.getByLabel('One of your characters').selectOption('c-2');
  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();

  await expect(page).toHaveURL('/lookup?order=WOW-0042');
  expect(sent[0].body).toMatchObject({ character_name: 'Aliada', faction: 'alliance' });
});

test('a run that changed while they wrote is read again, with the reason', async ({ page }) => {
  const answers: Record<string, unknown> = { '/raids/12': RUN };
  const sent = await open(page, '/raids/12', CUSTOMER, answers, 'This run is only for the Horde');
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  const form = page.getByRole('form', { name: 'Buy a seat' });
  await form.getByLabel('One of your characters').selectOption('c-2');
  answers['/raids/12'] = { ...RUN, faction: 'horde' };
  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();

  await expect(form.getByRole('alert')).toHaveText('This run is only for the Horde');
  await expect(form.getByText('This run is only for the Horde.')).toBeVisible();
  await expect(form.getByLabel('Faction')).toHaveCount(0);

  // The character of the other one is not ordered as if it played this one
  await expect(form.getByLabel('Character', { exact: true })).toHaveValue('');
  await expect(form.getByLabel('Realm')).toHaveValue('');
  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();
  await expect(form.getByLabel('Character', { exact: true })).toBeFocused();  // the browser asks for it
  expect(sent).toHaveLength(1);
  await form.getByLabel('One of your characters').selectOption('c-1');
  await form.getByRole('button', { name: 'Order for 1,200,000g' }).click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1].body).toMatchObject({ character_name: 'Hordeña', faction: 'horde' });
});

for (const [faction, name] of [['horde', 'Mago'], ['alliance', '']] as const) {
  test(`nor to sign up for a run of only ${faction}: the linked character of a Horde is ${name ? 'written' : 'not'} there`, async ({ page }) => {
    const sent = await open(page, '/booster/raids/12', BOOSTER, {
      '/booster/raids/12/crew': { ...CREW, run: { ...RUN, faction }, my_character: { name: 'Mago', realm: 'Draenor', faction: 'horde' } },
    });
    await page.getByRole('button', { name: 'Sign up' }).click();
    const form = page.getByRole('form', { name: 'Sign up' });

    await expect(form.getByText(`This run is only for the ${faction === 'horde' ? 'Horde' : 'Alliance'}.`)).toBeVisible();
    await expect(form.getByLabel('Faction')).toHaveCount(0);
    await expect(form.getByLabel('Character')).toHaveValue(name);
    await form.getByLabel('Character').fill('Otro');
    await form.getByLabel('Realm').fill('Draenor');
    await form.getByLabel('Class').selectOption('mage');
    await form.getByLabel('Specialization').selectOption('fire');
    await form.getByRole('button', { name: 'Sign up' }).click();

    await expect.poll(() => sent.length).toBe(1);
    expect(sent[0].body).toMatchObject({ character_name: 'Otro', faction });
  });
}

for (const { name, me, linked } of [
  { name: 'who signed up before anybody asked for it', me: { ...MY_SIGNUP, status: 'accepted', faction: null }, linked: null },
  { name: 'whom an admin linked', me: null, linked: { name: 'Mago', realm: 'Draenor', faction: null } },
]) {
  test(`but nobody says it for ${name}`, async ({ page }) => {
    const why = 'This run is only for the Horde';
    const sent = await open(page, '/booster/raids/12', BOOSTER, { '/booster/raids/12/crew': { ...CREW, run: { ...RUN, faction: 'horde' }, me, my_character: linked } }, why);
    await region(page, 'You').getByRole('button', { name: me ? 'Add your faction' : 'Sign up' }).click();
    const form = page.getByRole('form', { name: me ? 'Your character' : 'Sign up' });

    await expect(form.getByLabel('Character')).toHaveValue('Mago');
    await expect(form.getByLabel('Faction')).toHaveValue('');
    await form.getByLabel('Faction').selectOption('Alliance');
    await form.getByLabel('Class').selectOption('mage');
    await form.getByLabel('Specialization').selectOption('fire');
    await form.getByRole('button', { name: me ? 'Save changes' : 'Sign up' }).click();

    await expect(form.getByRole('alert')).toHaveText(why);
    expect(sent[0].body).toMatchObject({ character_name: 'Mago', faction: 'alliance' });
  });
}

test('a character of the other faction is not in the form of who withdrew with it', async ({ page }) => {
  await open(page, '/booster/raids/12', BOOSTER, {
    '/booster/raids/12/crew': { ...CREW, run: { ...RUN, faction: 'horde' }, me: { ...MY_SIGNUP, status: 'withdrawn', faction: 'alliance' } },
  });
  await region(page, 'You').getByRole('button', { name: 'Sign up' }).click();

  await expect(page.getByLabel('Character')).toHaveValue('');
  await expect(page.getByLabel('Realm')).toHaveValue('');
  await expect(page.getByLabel('Faction')).toHaveCount(0);
});

test('nor in the one that is open when the run changes', async ({ page }) => {
  const why = 'This run is only for the Horde', answers: Record<string, unknown> = { '/booster/raids/12/crew': CREW };
  const sent = await open(page, '/booster/raids/12', BOOSTER, answers, why);
  await page.getByRole('button', { name: 'Sign up' }).click();
  const form = page.getByRole('form', { name: 'Sign up' });
  await form.getByLabel('Character').fill('Aliada');
  await form.getByLabel('Realm').fill('Draenor');
  await form.getByLabel('Faction').selectOption('Alliance');
  await form.getByLabel('Class').selectOption('mage');
  await form.getByLabel('Specialization').selectOption('fire');
  await form.getByLabel('Note for the leader').fill('Frost too');
  answers['/booster/raids/12/crew'] = { ...CREW, run: { ...RUN, faction: 'horde' } };
  await form.getByRole('button', { name: 'Sign up' }).click();

  await expect(form.getByRole('alert')).toHaveText(why);
  await expect(form.getByLabel('Faction')).toHaveCount(0);
  await form.getByRole('button', { name: 'Sign up' }).click();
  await expect(form.getByLabel('Character')).toBeFocused();  // it is empty, and the browser asks for it
  expect(sent).toHaveLength(1);
  await expect(form.getByLabel('Note for the leader')).toHaveValue('Frost too');  // the rest is still theirs
});

// --------------------------------------------------------------------------------- what a booster says

for (const { name, me, linked, value } of [
  { name: 'the one of their linked character', me: null, linked: 'alliance', value: 'alliance' }, { name: 'nothing', me: null, linked: null, value: '' },
  { name: 'what they said', me: { ...MY_SIGNUP, faction: 'horde' }, linked: 'alliance', value: 'horde' },
  { name: 'nothing if they signed up with another character', me: { ...MY_SIGNUP, faction: null, character_name: 'Other' }, linked: 'alliance', value: '' },
  { name: 'the linked one if they signed up with it', me: { ...MY_SIGNUP, faction: null }, linked: 'alliance', value: 'alliance' },
]) {
  test(`the form of a booster comes with ${name}`, async ({ page }) => {
    await open(page, '/booster/raids/12', BOOSTER, {
      '/booster/raids/12/crew': { ...CREW, me, my_character: linked ? { name: 'Mago', realm: 'Draenor', faction: linked } : null },
    });
    await region(page, 'You').getByRole('button', { name: /^(Sign up|Edit|Add your faction)$/ }).click();

    await expect(page.getByLabel('Faction')).toHaveValue(value);
    await expect(page.getByLabel('Faction').locator('option')).toHaveText(['Choose your faction', 'Alliance', 'Horde']);
  });
}

test('who signed up before anybody asked for it adds their faction, also with a spot', async ({ page }) => {
  const mine = { ...MY_SIGNUP, status: 'accepted', faction: null as string | null };
  const answers: Record<string, unknown> = { '/booster/raids/12/crew': { ...CREW, me: mine } };
  const sent = await open(page, '/booster/raids/12', BOOSTER, answers);
  const you = region(page, 'You');
  await expect(you).toContainText('Fire Mage · Mago-Draenor');
  await expect(you).toContainText('Say the faction of your character: the game may not let Alliance and Horde invite each other.');
  await you.getByRole('button', { name: 'Add your faction' }).click();
  await page.getByLabel('Faction').selectOption('Alliance');
  answers['/booster/raids/12/signup'] = { ...CREW, me: { ...mine, faction: 'alliance' }, cannot_sign_up: 'You have a spot in RUN-12 already' };
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(you).not.toContainText('Say the faction');
  await expect(you.getByRole('button', { name: /faction|Edit/ })).toHaveCount(0);
  expect(sent[0].body).toMatchObject({ character_name: 'Mago', faction: 'alliance', spec: 'fire' });
});

// ---------------------------------------------------------------------- who leads, and how somebody gets in

test('the pages of a run say the faction of its leader once they have said it', async ({ page }) => {
  const run = { ...RUN, leader_faction: 'alliance' };
  const answers: Record<string, unknown> = { '/raids/12': run, '/booster/raids/12/crew': { ...CREW, run } };
  await open(page, '/booster/raids/12', ADMIN, answers);
  await expect(region(page, 'The run')).toContainText('LeaderAna · Alliance');
  await page.goto('/raids/12');
  await expect(region(page, 'The run')).toContainText('Faction of the leaderAlliance');
  await expect(region(page, 'The run')).not.toContainText('Ana');

  answers['/raids/12'] = RUN;
  answers['/booster/raids/12/crew'] = { ...CREW, leader: null };
  await page.reload();
  await expect(region(page, 'The run')).not.toContainText('Faction');
  await page.goto('/booster/raids/12');
  await expect(region(page, 'The run')).toContainText('LeaderNobody yet');
});

test('a customer reads how they get in as soon as they say their faction', async ({ page }) => {
  await open(page, '/raids/12', CUSTOMER, { '/raids/12': { ...RUN, leader_faction: 'alliance', gets_in: { horde: HOW } } });
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  const form = page.getByRole('form', { name: 'Buy a seat' });
  await expect(form.getByText('Your faction does not matter')).toHaveCount(0);
  await expect(form.getByText(HOW)).toHaveCount(0);

  await form.getByLabel('Faction').selectOption('Horde');
  await expect(form.getByRole('status').getByText(HOW)).toBeVisible();
  await form.getByLabel('Faction').selectOption('Alliance');
  await expect(form.getByText(HOW)).toHaveCount(0);
  await form.getByLabel('One of your characters').selectOption('c-1');  // of the Horde
  await expect(form.getByText(HOW)).toBeVisible();
});

for (const { seat, says, status = 'confirmed' } of [
  { seat: { gets_in: HOW }, says: `LeaderAna. ${HOW}` }, { seat: {}, says: 'LeaderAna. Cruzada-Draenor invites you in the game' },
  { seat: { leader: null, leader_character: null, gets_in: 'It has no leader yet. If theirs is not yours' }, says: 'LeaderIt has no leader yet. If theirs is not yours' },
  { seat: { leader: null, leader_character: null }, says: 'LeaderNobody yet' },
  { seat: { run_status: 'completed', bosses_killed: 8, bosses_total: 8 }, says: 'LeaderAna', status: 'completed' },  // nobody invites them any more
  { seat: { can_cancel: false }, says: 'LeaderAna', status: 'cancelled' },  // nor who cancelled, and the API says nothing of how they get in
]) {
  test(`the page of their order, which is ${status}, says: ${says.slice(0, 60)}`, async ({ page }) => {
    const order = { ...ORDER, status, seat: { ...SEAT, ...seat } };
    await open(page, '/lookup?order=WOW-0042', CUSTOMER, { '/orders/lookup/WOW-0042': order });

    await expect(region(page, 'Your seat').getByText('Leader', { exact: true }).locator('..')).toHaveText(says);
  });
}

// ------------------------------------------------------------------------------------------ who leads it

test('who leads it sees who may not be invited', async ({ page }) => {
  const table = [row('b-2', 'Bea', { status: 'applied', other_faction: MARK }), row('b-1', 'Ana', { is_leader: true }), row('b-3', 'Cruz', { other_faction: MARK })];
  await open(page, '/booster/raids/12', BOOSTER, {
    '/booster/raids/12/crew': { ...TABLE, table, customers: [{ ...THRALL, other_faction: MARK }, { ...THRALL, seat_id: 'o-10', character_name: 'Eva' }] },
  });

  await expect(region(page, 'Waiting').getByRole('listitem', { name: 'Bea' })).toContainText(MARK);
  await expect(region(page, 'In the run').getByRole('listitem', { name: 'Cruz' })).toContainText(MARK);
  await expect(region(page, 'In the run').getByRole('listitem', { name: 'Ana' })).not.toContainText('Group Finder');
  await expect(region(page, 'Customers').getByRole('listitem').filter({ hasText: 'Thrall' })).toContainText(MARK);
  await expect(region(page, 'Customers').getByRole('listitem').filter({ hasText: 'Eva' })).not.toContainText('Group Finder');
});

test('nothing of it goes over the edge of a phone', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const run = { ...RUN, leader_faction: 'alliance', gets_in: { horde: HOW } };
  await open(page, '/raids/12', ADMIN, {
    '/raids/12': run, '/booster/raids/12/crew': { ...TABLE, run, me: { ...MY_SIGNUP, status: 'accepted', faction: null }, table: [row('b-3', 'Cruz', { other_faction: MARK })], customers: [{ ...THRALL, other_faction: MARK }] },
  });
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  await page.getByLabel('Faction').selectOption('Horde');
  await expect(page.getByText(HOW)).toBeVisible();
  expect(await fits()).toBe(true);
  await page.goto('/booster/raids/12');
  await expect(region(page, 'Customers')).toContainText(MARK);
  expect(await fits()).toBe(true);
});

// ------------------------------------------------------------------------------------------------ the form

test('an admin chooses the faction of a run, also in a copy, and reads who would be left out', async ({ page }) => {
  const answers: Record<string, unknown> = { '/admin/raids': { runs: [{ ...ADMIN_RUN, faction: 'alliance' }] } };
  const sent = await open(page, '/admin/raids', ADMIN, answers);
  const form = page.getByRole('dialog');
  await page.getByRole('button', { name: '+ Schedule Run' }).click();
  await expect(form.getByLabel('Faction').locator('option')).toHaveText(['Alliance and Horde', 'Only Alliance', 'Only Horde']);
  await expect(form.getByLabel('Faction')).toHaveValue('both');  // what a run has if nobody chooses
  await form.getByRole('button', { name: 'Cancel' }).click();

  await page.getByRole('button', { name: 'Copy RUN-12' }).click();
  await expect(form.getByLabel('Faction')).toHaveValue('alliance');
  await form.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  await expect(form.getByLabel('Faction')).toHaveValue('alliance');
  await form.getByLabel('Faction').selectOption('Only Horde');
  await form.getByRole('button', { name: 'Save changes' }).click();
  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toMatchObject({ path: '/admin/raids/12', body: { faction: 'horde' } });
});

test('the refusal of the API stays in the form', async ({ page }) => {
  const why = 'Eva and Leo play Alliance in RUN-12, so it cannot be only for the Horde';
  await open(page, '/admin/raids', ADMIN, {}, why);
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  await page.getByRole('dialog').getByLabel('Faction').selectOption('Only Horde');
  await page.getByRole('dialog').getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText(why);
});
