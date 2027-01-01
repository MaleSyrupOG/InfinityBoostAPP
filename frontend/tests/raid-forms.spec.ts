import { expect, test, type Locator, type Page, type WebSocketRoute } from '@playwright/test';
import { ABYSS_NAME, CLASSES, CREW, FORM, inDays, MY_SIGNUP, RAID, row, RUN, TABLE, THRALL } from './raids-data';

/** The forms of the pages of a run open where they were asked for: in the place of their button, on the screen and with the focus in their first
 *  field. When they close the page is where it was, with the focus on the button. The button is at the end of the screen in each test, which is
 *  where a form that only opens is not seen. The API is mocked. What each form does is in raid-boosters, raid-night and raid-seats.spec.ts. */

const BOOSTER = {
  id: 'b-9', discord_id: '9', discord_username: 'Bruno', role: 'booster', roles: ['customer', 'booster'], is_guild_member: true, is_banned: false,
};
const ADMIN = { ...BOOSTER, id: 'b-0', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true, has_seen_walkthrough: true };
const CARLA = { ...BOOSTER, id: 'user-001', discord_username: 'Carla', role: 'customer', roles: ['customer'] };
const CREW_OF_IT = '/booster/raids/12/crew', HERE = '/booster/raids/12', PANEL = '/admin/raids/12', LOOKUP = '/lookup?order=WOW-0042';

const as = (status: string) => ({ ...RUN, status, sales: 'closed' });
const GOES = ['Ana', 'Bea', 'Cruz', 'Dora', 'Eva', 'Fina', 'Gala', 'Hugo', 'Iris', 'Juno', 'Kira', 'Lea'].map((name, n) => row(`b-${n + 1}`, name, { is_leader: n === 0 }));
const NAMED = { ...MY_SIGNUP, character_name: null, character_realm: null, faction: null, note: '', status: 'accepted' };
const NIGHT = {
  ...TABLE, waiting: 0, version: 4, table: GOES, crew: GOES, customers: [THRALL], cannot_start: null, unchecked_payments: 0, report: null as object | null, closing: null,
};
const REPORTED = {
  ...NIGHT, run: as('reported'), table: GOES.map((one) => ({ ...one, status: 'finished' })), report: { bosses_killed: 6, bosses_total: 8, note: '', number: 1 },
};
const READS = { ...CREW, run: as('reported'), cannot_sign_up: 'RUN-12 is reported', me: { ...MY_SIGNUP, status: 'left' }, can_object: true, objection: null as string | null };
const OPEN = { ...RUN, sells: RUN.sells.map((sold) => ({ ...sold, left: 1 })) };
const PRICE = {
  seat: 1200000, full_seat: 1200000, item: 0, price: 1200000, loyalty_discount_gold: 0, loyalty_discount_display: null, affiliate_balance: 0, loyalty_balance: 0,
  affiliate_balance_used: 0, loyalty_balance_used: 0, to_pay: 1200000,
};
const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'reported', raid: ABYSS_NAME, start_at: inDays(-1), estimated_minutes: 150, cancel_until: inDays(-2),
  sales_close_at: inDays(-1), seat: 'VIP', description: '', item: null, item_description: null, leader: 'Ana', leader_character: 'Cruzada-Draenor', can_cancel: false,
  can_say_absent: false, is_absent: false, can_pay: false, hold: false, no_seat_left: null, bosses_killed: 6, bosses_total: 8, item_result: null,
  objection: null as string | null, can_object: true, returned: 0, return_why: '', can_review: false,
};
const ORDER = {
  id: 'o-1', order_number: 'WOW-0042', verification_code: 'PAY-SEAT01', customer_id: 'user-001', booster_id: null, advertiser_id: null, service_id: RAID.id,
  status: 'in_progress', total_gold: 1200000, needs_price: false, paid_with_balance: false, gold_paid: 1200000, refund: null, selected_options: null,
  character_name: 'Eva', character_realm: 'Argent Dawn', character_class: 'paladin', faction: 'horde', region: 'eu', notes: null, discord_channel_id: null,
  created_at: '2026-12-29T10:00:00', updated_at: '2026-12-29T10:00:00', completed_at: null, payment_submitted_at: '2026-12-29T10:00:00', payment_due_at: null, pay_to: null,
  roll_ends_at: null, roll_count: 0, service_name: `${ABYSS_NAME} · RUN-12`, assembly_status: null, assembly_timeout_at: null, required_boosters: 1,
  role_template_override: null, current_step: null, version: 1, reorder_from_id: null, affiliate_balance_used: 0, loyalty_balance_used: 0, order_boosters: [], seat: SEAT,
};
const ASKED = { ...ORDER, status: 'confirmed', seat: { ...SEAT, run_status: 'scheduled', start_at: inDays(5), cancel_until: inDays(4), can_cancel: true, can_object: false } };

/** Opens a page. `after`: how the run or the order is once something was sent. What it returns says that the run is another one now. */
async function open(page: Page, path: string, user: object, answers: Record<string, unknown>, after?: object) {
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  const known: Record<string, unknown> = {
    '/auth/me': user, '/config/classes': CLASSES, '/admin/raids/form': FORM, '/customer/characters': [], '/orders/o-1/history': [], '/raids/12': OPEN,
    '/raids/12/seat': { run: OPEN, cannot_buy: null, seat: null }, ...answers,
  };
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (route.request().method() !== 'GET') {
      if (pathname.endsWith('/seat/price')) return route.fulfill({ json: PRICE });
      for (const key of [CREW_OF_IT, '/orders/lookup/WOW-0042']) if (after && known[key]) known[key] = after;
      return route.fulfill({ json: after ?? {} });
    }
    if (known[pathname]) return route.fulfill({ json: known[pathname] });
    return route.fulfill(/^\/(orders|booster-payments)/.test(pathname) ? { json: [] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return async (crew: object) => {
    known[CREW_OF_IT] = crew;
    await expect.poll(() => socket !== undefined).toBe(true);
    socket!.send(JSON.stringify({ type: 'raid_update', data: { run_number: 12 } }));
  };
}

/** What is seen of the page: a panel has a scroll of its own under its header, and the other pages have a header that is always there. */
const screenOf = (page: Page) => page.evaluate(() => {
  const main = document.querySelector('main')!, header = document.querySelector('header')!;
  if (getComputedStyle(main).overflowY === 'auto') return { top: main.getBoundingClientRect().top, bottom: main.getBoundingClientRect().bottom };
  return { top: header.getBoundingClientRect().bottom, bottom: window.innerHeight };
});
const topOf = async (one: Locator) => (await one.boundingBox())!.y;

/** All of it is on the screen, or its start if it is longer: in the first third, because the one of a seat grows when its price arrives. */
async function isSeen(page: Page, one: Locator) {
  await expect(async () => {
    const box = (await one.boundingBox())!, { top, bottom } = await screenOf(page), isLonger = box.height > bottom - top;
    expect(box.y).toBeGreaterThanOrEqual(top - 1);
    if (isLonger) expect(box.y).toBeLessThan(top + (bottom - top) / 3);
    else expect(box.y + box.height).toBeLessThanOrEqual(bottom + 1);
  }).toPass({ timeout: 3000 });
}

const you = (page: Page) => page.getByRole('region', { name: 'You', exact: true });
const FORMS: { name: string; path: string; user: object; answers: Record<string, unknown>; asks: string | RegExp; first: string | RegExp; closes: string; form: (page: Page) => Locator }[] = [
  { name: 'the character of the leader', path: HERE, user: BOOSTER, answers: { [CREW_OF_IT]: { ...NIGHT, me: NAMED } }, asks: 'Add your character', first: 'Character', closes: 'Cancel', form: (page) => page.getByRole('form', { name: 'Your character' }) },
  { name: 'what a booster wrote', path: HERE, user: BOOSTER, answers: { [CREW_OF_IT]: { ...CREW, me: MY_SIGNUP } }, asks: 'Edit', first: 'Character', closes: 'Cancel', form: (page) => page.getByRole('form', { name: 'Your character' }) },
  { name: 'the sign-up', path: HERE, user: BOOSTER, answers: { [CREW_OF_IT]: CREW }, asks: 'Sign up', first: 'Character', closes: 'Cancel', form: (page) => page.getByRole('form', { name: 'Sign up' }) },
  { name: 'the report', path: HERE, user: BOOSTER, answers: { [CREW_OF_IT]: REPORTED }, asks: 'Correct the report', first: 'Bosses that died', closes: 'Cancel', form: (page) => page.getByRole('region', { name: 'How it went' }) },
  { name: 'what is not right for a booster', path: HERE, user: BOOSTER, answers: { [CREW_OF_IT]: READS }, asks: 'This is not right', first: 'What happened', closes: 'Cancel', form: (page) => you(page).locator('form') },
  { name: 'another leader', path: PANEL, user: ADMIN, answers: { [CREW_OF_IT]: { ...NIGHT, me: null, is_leader: false, can_choose_leader: true, seats: [] } }, asks: 'Choose another leader', first: 'Who leads it', closes: 'Cancel', form: (page) => page.getByRole('region', { name: 'Leader' }) },
  { name: 'the purchase of a seat', path: '/raids/12', user: CARLA, answers: {}, asks: 'Buy a seat', first: /^VIP/, closes: 'Not now', form: (page) => page.getByRole('form', { name: 'Buy a seat' }) },
  { name: 'what is not right for a customer', path: LOOKUP, user: CARLA, answers: { '/orders/lookup/WOW-0042': ORDER }, asks: 'This is not right', first: 'What happened', closes: 'Cancel', form: (page) => page.getByRole('region', { name: 'Your seat' }).locator('form') },
];

for (const [width, height] of [[390, 844], [768, 1024], [1366, 768]]) {
  test.describe(`at ${width} px`, () => {
    test.use({ viewport: { width, height } });

    for (const { name, path, user, answers, asks, first, closes, form } of FORMS) {
      test(`${name} is written where it was asked for`, async ({ page }) => {
        await open(page, path, user, answers);
        const button = page.getByRole('button', { name: asks, exact: true });
        await expect(button).toBeEnabled();
        await button.evaluate((one) => one.scrollIntoView({ block: 'end' }));
        const before = await topOf(button);
        await button.click();

        await expect(form(page).getByLabel(first).first()).toBeFocused();
        await isSeen(page, form(page));
        await isSeen(page, form(page).getByLabel(first).first());
        await page.getByRole('button', { name: closes, exact: true }).click();

        await expect(button).toBeFocused();
        expect(Math.abs(await topOf(button) - before)).toBeLessThanOrEqual(1);
      });
    }

    test('the card turns into the form and back, and the run is still there to read', async ({ page }) => {
      await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...NIGHT, me: NAMED } }, { ...NIGHT, me: { ...NAMED, character_name: 'Cruzada', character_realm: 'Draenor', faction: 'horde' } });
      const place = await topOf(you(page));
      await you(page).getByRole('button', { name: 'Add your character' }).click();
      const form = page.getByRole('form', { name: 'Your character' });
      await expect(you(page)).toHaveCount(0);
      expect(await topOf(form)).toBeLessThan(await topOf(page.getByRole('region', { name: 'Start' })));
      await expect(page.getByRole('region', { name: 'Your payout' })).toBeVisible();
      await expect(page.getByRole('dialog')).toHaveCount(0);
      await form.getByLabel('Character').fill('Cruzada');
      await form.getByLabel('Realm').fill('Draenor');
      await form.getByLabel('Faction').selectOption('Horde');
      await form.getByRole('button', { name: 'Save changes' }).click();

      await expect(you(page).getByRole('button', { name: 'Edit', exact: true })).toBeFocused();
      await expect(you(page)).toContainText('Fire Mage · Cruzada-Draenor');
      expect(Math.abs(await topOf(you(page)) - place)).toBeLessThanOrEqual(1);
    });

    test('who signs up reads the answer where they wrote', async ({ page }) => {
      await open(page, HERE, BOOSTER, { [CREW_OF_IT]: CREW }, { ...CREW, me: MY_SIGNUP });
      await page.getByRole('button', { name: 'Sign up' }).click();
      const form = page.getByRole('form', { name: 'Sign up' });
      await form.getByLabel('Character').fill('Mago');
      await form.getByLabel('Realm').fill('Draenor');
      await form.getByLabel('Faction').selectOption('Horde');
      await form.getByLabel('Class').selectOption('Mage');
      await form.getByLabel('Specialization').selectOption('Fire · Ranged DPS');
      await form.getByRole('button', { name: 'Sign up' }).click();

      await expect(you(page)).toContainText('You wait for an answer.');
      await expect(you(page).getByRole('button', { name: 'Edit', exact: true })).toBeFocused();
      await isSeen(page, you(page));
    });

    test('the report starts on the screen once the run does, and what it says when it is sent', async ({ page }) => {
      await open(page, HERE, BOOSTER, { [CREW_OF_IT]: NIGHT }, { ...NIGHT, run: as('in_progress') });
      await page.getByRole('button', { name: 'Start the run' }).click();
      const report = page.getByRole('region', { name: 'How it went' });
      await expect(page.locator(':focus')).toContainText('Say it when the run ends.');
      await isSeen(page, report);

      await page.unrouteAll({ behavior: 'ignoreErrors' });
      await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...NIGHT, run: as('in_progress') } }, REPORTED);
      await expect(report).toBeVisible();
      await expect(page.locator('body')).toBeFocused();  // it was open with the page: nobody asked for it
      await report.getByLabel('Bosses that died').fill('6');
      await report.getByLabel('Bosses of the raid').fill('8');
      await report.getByLabel(/^Voidheart, of/).selectOption('They got it');
      await report.getByRole('button', { name: 'Send the report' }).click();

      await expect(report.getByRole('button', { name: 'Correct the report' })).toBeFocused();
      await isSeen(page, report);
    });
  });
}

// --------------------------------------------------------------------------------- when there is no button any more

test('a leader of before who wrote their character stays on their card', async ({ page }) => {
  const mine = { ...NAMED, character_name: 'Cruzada', character_realm: 'Draenor', faction: 'horde' };
  await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...CREW, leader: 'Bea', me: NAMED } }, { ...CREW, leader: 'Bea', me: mine, cannot_sign_up: 'You have a spot in RUN-12 already' });
  await page.getByRole('button', { name: 'Add your character' }).click();
  await page.getByLabel('Character', { exact: true }).fill('Cruzada');
  await page.getByLabel('Realm').fill('Draenor');
  await page.getByLabel('Faction').selectOption('Horde');
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(you(page)).toContainText('Fire Mage · Cruzada-Draenor');
  await expect(you(page).getByRole('button', { name: /Edit|character/ })).toHaveCount(0);
  await expect(page.locator(':focus')).toContainText('You have a spot.');
  await expect(you(page).getByRole('alert')).toHaveCount(0);  // it was saved, and that is why there is no form
});

const HAS_A_SPOT = { ...CREW, me: { ...MY_SIGNUP, status: 'accepted' }, cannot_sign_up: 'You have a spot in RUN-12 already. Its leader can change what you play' };
const NOT_SAVED = 'What you wrote was not saved. You have a spot in RUN-12 already. Its leader can change what you play';

test('who gets a spot while they edit reads that it was not saved, and why', async ({ page }) => {
  // They saved something before, which says nothing of what they write now
  const changes = await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...CREW, me: MY_SIGNUP } }, { ...CREW, me: MY_SIGNUP });
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await page.getByRole('button', { name: 'Save changes' }).click();
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await page.getByLabel('Character', { exact: true }).fill('Otro');
  await changes(HAS_A_SPOT);

  await expect(you(page).getByRole('alert')).toHaveText(NOT_SAVED);
  await expect(page.locator(':focus')).toContainText('You have a spot.');
  await expect(page.getByRole('form')).toHaveCount(0);

  await changes({ ...CREW, me: { ...MY_SIGNUP, status: 'withdrawn' } });
  await expect(you(page).getByRole('button', { name: 'Sign up' })).toBeVisible();
  await expect(you(page).getByRole('alert')).toHaveCount(0);  // it is of no use once they can write again
});

test('who saves once they have a spot reads that it was not saved, and why', async ({ page }) => {
  await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...CREW, me: MY_SIGNUP } });
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await page.getByLabel('Character', { exact: true }).fill('Otro');
  let crew: object = { ...CREW, me: MY_SIGNUP };
  await page.route('http://localhost:8000/booster/raids/12/**', (route) => {
    if (route.request().method() === 'GET') return route.fulfill({ json: crew });
    crew = HAS_A_SPOT;
    return route.fulfill({ status: 409, json: { detail: HAS_A_SPOT.cannot_sign_up } });
  });
  await page.getByRole('button', { name: 'Save changes' }).click();

  await expect(you(page).getByRole('alert')).toHaveText(NOT_SAVED);
  await expect(you(page)).toContainText('Fire Mage · Mago-Draenor');
  await expect(page.locator(':focus')).toContainText('What you wrote was not saved.');
});

test('whoever writes the report when the run is closed goes on from what it says', async ({ page }) => {
  const changes = await open(page, HERE, BOOSTER, { [CREW_OF_IT]: REPORTED });
  await page.getByRole('button', { name: 'Correct the report' }).click();
  await page.getByLabel('Bosses that died').fill('7');
  await changes({ ...REPORTED, run: as('completed') });

  await expect(page.getByRole('form')).toHaveCount(0);
  await expect(page.locator(':focus')).toContainText('6 of 8 bosses died');
});

for (const isWriting of [true, false]) {
  test(`a report that was open with the page ${isWriting ? 'keeps who writes it in its place' : 'leaves alone who does something else'}`, async ({ page }) => {
    const changes = await open(page, HERE, BOOSTER, { [CREW_OF_IT]: { ...NIGHT, run: as('in_progress') } });
    const back = page.getByRole('link', { name: 'All Runs' });
    if (isWriting) await page.getByLabel('Bosses that died').fill('7');
    else await back.focus();
    await changes({ ...REPORTED, run: as('completed') });  // an admin wrote it and closed the run

    await expect(page.getByRole('region', { name: 'How it went' })).toContainText('6 of 8 bosses died');
    if (isWriting) await expect(page.locator(':focus')).toContainText('6 of 8 bosses died');
    else await expect(back).toBeFocused();
  });
}

test('who said that it is not right reads it there, and says it again of another report', async ({ page }) => {
  const said = { ...READS, can_object: false, objection: 'I was there' };
  const changes = await open(page, HERE, BOOSTER, { [CREW_OF_IT]: READS }, said);
  await page.getByRole('button', { name: 'This is not right' }).click();
  await page.getByLabel('What happened').fill('I was there');
  await page.getByRole('button', { name: 'Send it' }).click();

  await expect(you(page)).toContainText('You said that it is not right: “I was there”.');
  await expect(page.locator(':focus')).toContainText('You said that it is not right');
  await changes({ ...said, can_object: true });

  await expect(you(page)).toContainText('You said that the report of before is not right');
  await expect(page.getByRole('button', { name: 'This is not right' })).toBeVisible();  // it waits to be asked for
});

for (const [width, height] of [[390, 844], [1366, 768]]) {
  test(`at ${width} px the question before a seat is cancelled is on the screen`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await open(page, LOOKUP, CARLA, { '/orders/lookup/WOW-0042': ASKED });
    const button = page.getByRole('button', { name: 'Cancel seat' }), asks = page.getByRole('alertdialog', { name: 'Cancel seat' });
    await button.evaluate((one) => one.scrollIntoView({ block: 'end' }));
    await button.click();
    await expect(asks).toBeFocused();
    await isSeen(page, asks);
    await asks.getByRole('button', { name: 'Keep It' }).click();

    await expect(button).toBeFocused();
  });
}

for (const [asks, says, yes, before, after] of [
  ['Cancel seat', 'Cancelled', 'Yes, cancel my seat', {}, { status: 'cancelled' }],
  ["I can't come (no gold back)", 'You said that you cannot come.', "Yes, I can't come", { can_cancel: false, can_say_absent: true }, { is_absent: true }],
] as const) {
  test(`${yes}: they go on from their seat, because its button is not there any more`, async ({ page }) => {
    const { is_absent = false, ...order } = { is_absent: undefined, ...after };
    const now = { ...ASKED, ...order, seat: { ...ASKED.seat, can_cancel: false, can_say_absent: false, is_absent } };
    await open(page, LOOKUP, CARLA, { '/orders/lookup/WOW-0042': { ...ASKED, seat: { ...ASKED.seat, ...before } } }, now);
    await page.getByRole('button', { name: asks }).click();
    await page.getByRole('button', { name: yes }).click();

    const seat = page.getByRole('region', { name: 'Your seat' });
    await expect(page.getByRole('main').getByText(says)).toBeVisible();
    await expect(page.getByRole('button', { name: asks })).toHaveCount(0);
    await expect(seat).toBeFocused();
  });
}
