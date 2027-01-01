import { expect, test, type Page } from '@playwright/test';
import { ADMIN_RUN, CLASSES, FORM, inDays, PRICES, RAID } from './raids-data';

/** The raids in the panel: the price list in the form of the service, and the page where the runs are scheduled, copied, edited,
 *  moved and cancelled. The API is mocked: what it refuses is in backend/tests/test_raid_runs.py and test_raid_prices.py. */

const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true, is_owner: true,
  has_seen_walkthrough: true,
};
type Sent = { method: string; path: string; body: Record<string, any> };
interface Server { runs: object[]; ended: object[]; form: object; services: object[]; sent: Sent[]; refuse?: string }

async function open(page: Page, path: string, more: Partial<Server> = {}, user: object = ADMIN): Promise<Server> {
  const server: Server = { runs: [ADMIN_RUN], ended: [], form: FORM, services: [RAID], sent: [], ...more };
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    if (request.method() !== 'GET') {
      server.sent.push({ method: request.method(), path: pathname, body: request.postDataJSON() });
      if (server.refuse) return route.fulfill({ status: 409, json: { detail: server.refuse } });
      const status = pathname.endsWith('/cancel') ? 'cancelled' : 'scheduled';
      return route.fulfill({ json: pathname.startsWith('/services') ? { ...RAID, ...request.postDataJSON() } : { ...ADMIN_RUN, status, ...(pathname.endsWith('/move') ? request.postDataJSON() : {}) } });
    }
    const answers: Record<string, unknown> = {
      '/auth/me': user, '/config/classes': CLASSES, '/admin/raids': { runs: searchParams.get('ended') === 'true' ? server.ended : server.runs },
      '/admin/raids/form': server.form, '/services': server.services, '/services/all': server.services, '/games/all': [], '/marketing/bundles/all': { bundles: [] },
      '/marketing/flash-sales/all': { flash_sales: [] },
    };
    await route.fulfill(answers[pathname] ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return server;
}

const panel = (page: Page) => page.getByRole('dialog');
const card = (page: Page) => page.getByRole('article', { name: 'RUN-12' });
/** A moment of the API as a date field has it, on the clock of the browser. */
const inField = (page: Page, value: string) => page.evaluate((at) => {
  const time = new Date(`${at}Z`);
  return new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}, value);
const utc = (value: string) => value.replace(/(\.\d+)?Z$/, '');

// ---------------------------------------------------------------------------------------- the price list

const LIST = '/admin/catalog/services';

test('a raid is sold by the seat, with its price list', async ({ page }) => {
  const server = await open(page, LIST, { services: [] });
  await page.getByRole('button', { name: 'Create Service' }).click();
  const form = panel(page);
  await form.locator('input[name="name"]').fill('The Venomous Abyss Heroic');
  await form.locator('textarea[name="description"]').fill('Eight bosses');
  await form.getByLabel('How It Is Sold').selectOption('raid');
  await expect(form.locator('input[name="price_eu"]')).toHaveCount(0);  // its list says them
  await expect(form.getByLabel('Boosters needed')).toHaveCount(0);  // each run says them
  await form.getByLabel('Players in the Raid').fill('25');

  await form.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByText('A raid needs one type of seat that is on, with a price in some region')).toBeVisible();
  expect(server.sent).toEqual([]);

  const seats = form.getByRole('region', { name: 'Types of seat' }), items = form.getByRole('region', { name: 'Items' });
  await seats.getByRole('button', { name: 'Add a type of seat' }).click();
  await seats.getByLabel('Name').fill('VIP');
  await seats.getByLabel('What the customer gets').fill('All the loot of your armor');
  await seats.getByLabel('EU', { exact: true }).fill('1200000');
  await items.getByRole('button', { name: 'Add an item' }).click();
  await items.getByLabel('Name').fill('Voidheart');
  await items.getByLabel('US', { exact: true }).fill('200000');
  await form.getByRole('button', { name: 'Create' }).click();

  await expect.poll(() => server.sent.length).toBe(1);
  const nothing = { price_us: 0, price_kr: 0, price_tw: 0 };
  expect(server.sent[0].body).toMatchObject({
    raid_max_players: 25, default_boosters_required: 1, role_template: null, raid_prices: [
      { kind: 'seat', name: 'VIP', description: 'All the loot of your armor', is_active: true, ...nothing, price_eu: 1200000 },
      { kind: 'item', name: 'Voidheart', description: '', is_active: true, ...nothing, price_eu: 0, price_us: 200000 },
    ],
  });
});

test('the list of a raid keeps what nobody touched, and says why something stays', async ({ page }) => {
  const server = await open(page, LIST);
  await expect(page.getByText('Raid of 30')).toBeVisible();
  await expect(page.getByText(/EU from 400,000g/)).toBeVisible();
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  const form = panel(page);
  await expect(form.getByRole('group', { name: 'Old type' }).getByLabel('On')).not.toBeChecked();
  await form.getByRole('group', { name: 'Shared loot' }).getByLabel('US', { exact: true }).fill('380000');
  await form.getByRole('button', { name: 'Remove VIP' }).click();
  server.refuse = '“VIP” was sold, and its orders say what they bought. Turn it off instead';

  await form.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText(server.refuse)).toBeVisible();
  await expect(form).toBeVisible();  // with what was written
  expect(server.sent[0].body.raid_prices).toEqual([{ ...PRICES[1], price_us: 380000 }, PRICES[2], PRICES[3]]);
});

test('a raid becomes a service that is ordered on its own', async ({ page }) => {
  const server = await open(page, LIST);
  await page.getByRole('button', { name: 'Edit', exact: true }).click();
  await panel(page).getByLabel('How It Is Sold').selectOption('service');
  await panel(page).getByRole('button', { name: 'Save Changes' }).click();

  await expect.poll(() => server.sent.length).toBe(1);
  expect(server.sent[0].body).toMatchObject({ raid_max_players: null, raid_prices: [], price_eu: 400000 });
});

// ------------------------------------------------------------------------------------------------ the runs

test.describe('on the clock of the admin', () => {
  test.use({ timezoneId: 'America/New_York' });

  test('an admin schedules a run', async ({ page }) => {
    const server = await open(page, '/admin/raids', { runs: [] });
    await expect(page.getByText('No Runs Scheduled')).toBeVisible();
    await page.getByRole('button', { name: 'Schedule Run' }).click();
    const form = panel(page);
    await expect(form.getByRole('combobox', { name: 'Raid', exact: true })).toHaveValue(RAID.id);  // there is only one
    await expect(form.getByText('On your clock (America/New_York)')).toBeVisible();
    await form.getByLabel('Starts').fill('2099-07-04T20:00');
    await expect(form.getByText('Fri, Jul 3, 2099, 08:00 PM EDT')).toBeVisible();  // 24 hours before, if nobody writes another
    await expect(form.getByText('Sat, Jul 4, 2099, 06:00 PM EDT')).toBeVisible();
    await form.getByRole('spinbutton', { name: 'Seats', exact: true }).fill('11');
    await form.getByRole('spinbutton', { name: 'Boosters', exact: true }).fill('20');
    await expect(form.getByText(`31 of the 30 players that fit in ${RAID.name}`)).toBeVisible();
    await expect(form.getByRole('button', { name: 'Schedule run' })).toBeDisabled();
    await form.getByRole('spinbutton', { name: 'Seats', exact: true }).fill('8');
    for (let n = 0; n < 2; n++) await form.getByRole('button', { name: 'Add Tank' }).click();
    for (let n = 0; n < 18; n++) await form.getByRole('button', { name: 'Add Ranged DPS' }).click();
    await form.getByLabel('Armor').selectOption('Plate');

    await expect(form.getByRole('group', { name: 'Old type' })).toHaveCount(0);  // it is off in the list
    await form.getByRole('group', { name: 'VIP' }).getByRole('checkbox').check();
    await expect(form.getByRole('group', { name: 'VIP' }).getByLabel('Price')).toHaveValue('1200000');
    await form.getByRole('group', { name: 'VIP' }).getByLabel('Maximum').fill('2');
    await expect(form.getByText('With these maximums, 2 of the 8 seats can be sold.')).toBeVisible();
    await form.getByRole('group', { name: 'Shared loot' }).getByRole('checkbox').check();
    await form.getByRole('group', { name: 'Shared loot' }).getByLabel('Price').fill('450000');
    await expect(form.getByText('In the list: 400,000g')).toBeVisible();
    await expect(form.getByText(/With these maximums/)).toHaveCount(0);
    await form.getByRole('group', { name: 'Voidheart' }).getByRole('checkbox').check();
    await form.getByLabel('Who leads it').selectOption('Bea');
    await form.getByLabel('Class').selectOption('Paladin');
    await form.getByLabel('Specialization').selectOption('Protection · Tank');
    await form.getByRole('button', { name: 'Schedule run' }).click();

    await expect(page.getByText('RUN-12 is scheduled')).toBeVisible();
    await expect(form).toHaveCount(0);
    expect(server.sent).toEqual([{ method: 'POST', path: '/admin/raids', body: {
      service_id: RAID.id, region: 'eu', start_at: '2099-07-05T00:00:00.000Z', cancel_until: '2099-07-04T00:00:00.000Z',
      sales_close_at: '2099-07-04T22:00:00.000Z', seats: 8, boosters: 20, roles: { tank: 2, rdps: 18 }, armor: 'plate', faction: 'both', leader_extra_bp: 500,
      boosters_rate_bp: 6500, leader: { user_id: 'b-2', character_class: 'paladin', spec: 'protection' }, sells: [
        { raid_price_id: 'p-vip', price: 1200000, max_sold: 2 }, { raid_price_id: 'p-shared', price: 450000, max_sold: null },
        { raid_price_id: 'p-item', price: 200000, max_sold: null },
      ],
    } }]);
  });
});

test('a date that is still being written, or hours that nobody means, do not break the form', async ({ page }) => {
  const server = await open(page, '/admin/raids');
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const form = panel(page);

  await form.getByLabel('Starts').fill('20266-07-04T20:00');  // one digit too many in the year
  await form.getByRole('button', { name: 'Save changes' }).click();
  await expect(form.getByLabel('Starts')).toBeVisible();
  await form.getByLabel('Starts').fill('2099-07-04T20:00');
  await form.getByLabel('Sales Close (Hours Before the Start)').fill('99999999999999');
  await form.getByRole('button', { name: 'Save changes' }).click();

  await expect(form.getByLabel('Starts')).toBeVisible();
  expect(server.sent).toEqual([]);
});

test('another region brings the prices of the list, and keeps what the admin wrote', async ({ page }) => {
  await open(page, '/admin/raids');
  await page.getByRole('button', { name: 'Schedule Run' }).click();
  const form = panel(page);
  for (const name of ['VIP', 'Shared loot', 'Voidheart']) await form.getByRole('group', { name }).getByRole('checkbox').check();
  await form.getByRole('group', { name: 'Voidheart' }).getByLabel('Price').fill('5');

  await form.getByLabel('Region').selectOption('US');

  await expect(form.getByRole('group', { name: 'VIP' }).getByLabel('Price')).toHaveValue('1100000');
  await expect(form.getByRole('group', { name: 'Voidheart' }).getByLabel('Price')).toHaveValue('5');
  await expect(form.getByRole('group', { name: 'Shared loot' }).getByLabel('Price')).toHaveValue('');
  await expect(form.getByText('The list has no price for US')).toBeVisible();
});

test('a run that is edited, or its copy, has the prices of the list in another region, and its own ones in the region where it is', async ({ page }) => {
  // Its Voidheart does not cost what the list says, and Shared loot is sold there and has no price in the US
  const run = { ...ADMIN_RUN, sells: [ADMIN_RUN.sells[0], { ...ADMIN_RUN.sells[1], price: 250000 }, { ...ADMIN_RUN.sells[0], id: 'l-2', raid_price_id: 'p-shared', name: 'Shared loot', price: 400000 }] };
  await open(page, '/admin/raids', { runs: [run] });
  const form = panel(page);
  const price = (name: string) => form.getByRole('group', { name }).getByLabel('Price');
  const are = async (vip: string, shared: string, item: string) => {
    await expect(price('VIP')).toHaveValue(vip);
    await expect(price('Shared loot')).toHaveValue(shared);
    await expect(price('Voidheart')).toHaveValue(item);
  };

  for (const button of ['Edit RUN-12', 'Copy RUN-12']) {
    await page.getByRole('button', { name: button }).click();
    await are('1200000', '400000', '250000');
    await form.getByLabel('Region').selectOption('US');
    await are('1100000', '', '150000');
    await form.getByLabel('Region').selectOption('EU');
    await are('1200000', '400000', '250000');
    await price('VIP').fill('5');  // somebody wrote it, so it stays
    await form.getByLabel('Region').selectOption('US');
    await are('5', '', '150000');
    await form.getByRole('button', { name: 'Cancel', exact: true }).click();
    await expect(form).toHaveCount(0);
  }
});

test('a run that is empty is edited, and its times go back as they were', async ({ page }) => {
  const server = await open(page, '/admin/raids');
  await expect(card(page)).toContainText('0 of 8');
  await expect(card(page)).toContainText('1 of 20 · 2 Tank, 4 Healer, 6 Melee DPS, 8 Ranged DPS');
  await expect(card(page)).toContainText('Ana · Protection Paladin');
  await expect(card(page)).toContainText('VIP: 1,200,000g · 2 at most');
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const form = panel(page);
  await expect(form.getByLabel('Starts')).toHaveValue(await inField(page, ADMIN_RUN.start_at));
  await expect(form.getByLabel('Refund Until (Hours Before the Start)')).toHaveValue('24');
  await expect(form.getByLabel('Class')).toHaveValue('paladin');
  await form.getByRole('spinbutton', { name: 'Seats', exact: true }).fill('10');

  await form.getByRole('button', { name: 'Save changes' }).click();

  await expect(page.getByText('RUN-12 was saved')).toBeVisible();
  expect(server.sent[0]).toMatchObject({ method: 'PUT', path: '/admin/raids/12', body: {
    version: 3, start_at: ADMIN_RUN.start_at, cancel_until: ADMIN_RUN.cancel_until, sales_close_at: ADMIN_RUN.sales_close_at, seats: 10,
    leader: { user_id: 'b-1', character_class: 'paladin', spec: 'protection' },
    sells: [{ raid_price_id: 'p-vip', price: 1200000, max_sold: 2 }, { raid_price_id: 'p-item', price: 200000, max_sold: null }],
  } });
});

test('what cannot change any more is off, and says since when', async ({ page }) => {
  await open(page, '/admin/raids', { runs: [{
    ...ADMIN_RUN, bought: true, signed_up: true, seats_taken: 2, spots_taken: 5,
    sells: [{ ...ADMIN_RUN.sells[0], taken: 2 }, { ...ADMIN_RUN.sells[1], id: 'l-9', raid_price_id: null, name: 'Gone from the list' }],
  }] });
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const form = panel(page);

  for (const label of [/^Raid/, /^Region/, /^Armor/, /^Starts/, /^Leader's extra \(%\)/, /^Part of the boosters \(%\)/]) {
    await expect(form.getByLabel(label)).toBeDisabled();
  }
  await expect(form.getByText('Somebody has bought a seat: the raid, the region and the armor cannot change.')).toBeVisible();
  await expect(form.getByText('A booster has signed up and read what it pays: these two cannot change.')).toBeVisible();
  await expect(form.getByText('Somebody has a seat: only Move run changes the date.')).toBeVisible();
  await expect(form.getByRole('spinbutton', { name: 'Seats', exact: true })).toHaveAttribute('min', '2');
  await expect(form.getByRole('spinbutton', { name: 'Boosters', exact: true })).toHaveAttribute('min', '5');
  await expect(form.getByRole('group', { name: 'VIP' }).getByLabel('Maximum')).toHaveAttribute('min', '2');
  await expect(form.getByRole('group', { name: 'Gone from the list' }).getByRole('checkbox')).toBeChecked();
});

test('why the API refuses it is in the form, with what was written', async ({ page }) => {
  const why = 'Somebody has changed RUN-12 meanwhile. Load the page again to see it';
  await open(page, '/admin/raids', { refuse: why });
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  await panel(page).getByRole('spinbutton', { name: 'Seats', exact: true }).fill('10');
  await panel(page).getByRole('button', { name: 'Save changes' }).click();

  await expect(panel(page).getByRole('alert')).toHaveText(why);
  await expect(panel(page).getByRole('spinbutton', { name: 'Seats', exact: true })).toHaveValue('10');
});

test('a copy is a new run with everything but its date, and without what is off in the list now', async ({ page }) => {
  const old = { ...ADMIN_RUN, status: 'cancelled', cancel_until: inDays(6), sells: [...ADMIN_RUN.sells, { ...ADMIN_RUN.sells[0], id: 'l-7', raid_price_id: 'p-old', name: 'Old type' }] };
  const server = await open(page, '/admin/raids', { ended: [old] });
  await page.getByRole('button', { name: 'Ended' }).click();
  await expect(card(page)).toContainText('Cancelled');
  await expect(card(page).getByRole('button')).toHaveText(['Copy run']);  // it is final
  await page.getByRole('button', { name: 'Copy RUN-12' }).click();
  const form = panel(page);
  await expect(form.getByLabel('Starts')).toHaveValue('');
  await expect(form.getByLabel('Refund Until (Hours Before the Start)')).toHaveValue('72');
  await expect(form.getByText('Not in the price list now, so not copied: Old type.')).toBeVisible();
  await form.getByLabel('Starts').fill('2099-07-04T20:00');

  await form.getByRole('button', { name: 'Schedule run' }).click();

  await expect.poll(() => server.sent.length).toBe(1);
  expect(server.sent[0]).toMatchObject({ method: 'POST', path: '/admin/raids', body: {
    seats: 8, boosters: 20, roles: ADMIN_RUN.roles, armor: 'plate', leader: { user_id: 'b-1' },
    sells: [{ raid_price_id: 'p-vip', price: 1200000, max_sold: 2 }, { raid_price_id: 'p-item', price: 200000, max_sold: null }],
  } });
  expect(server.sent[0].body).not.toHaveProperty('version');
});

test('a run is moved and cancelled, and it asks before', async ({ page }) => {
  const server = await open(page, '/admin/raids');
  await page.getByRole('button', { name: 'Move RUN-12' }).click();
  const ask = page.getByRole('alertdialog');
  await expect(ask.getByLabel(/New date, on your clock/)).toHaveValue(await inField(page, ADMIN_RUN.start_at));
  await expect(ask.getByRole('button', { name: 'Move run' })).toBeDisabled();  // it is the same date
  await ask.getByLabel(/New date, on your clock/).fill(await inField(page, inDays(12)));
  await ask.getByRole('button', { name: 'Move run' }).click();
  await expect(page.getByText('RUN-12 was moved')).toBeVisible();
  expect(server.sent[0].path).toBe('/admin/raids/12/move');
  expect({ ...server.sent[0].body, start_at: utc(server.sent[0].body.start_at) }).toEqual({ start_at: inDays(12), version: 3 });

  await page.getByRole('button', { name: 'Cancel RUN-12' }).click();
  await expect(ask).toContainText('It is final');
  await ask.getByRole('button', { name: 'Keep It' }).click();
  expect(server.sent).toHaveLength(1);
  await page.getByRole('button', { name: 'Cancel RUN-12' }).click();
  await ask.getByRole('button', { name: 'Cancel run' }).click();
  await expect(page.getByText('RUN-12 is cancelled')).toBeVisible();
  expect(server.sent[1]).toMatchObject({ path: '/admin/raids/12/cancel', body: { version: 3 } });
});

test('where an admin has a seat that can no longer be cancelled, another one cancels the run', async ({ page }) => {
  const why = 'You have a seat in RUN-12 that can no longer be cancelled for gold. Another admin, or the owner, cancels the run, or gives it another date or another limit to cancel: you can only delay it, 3 hours at most';
  const server = await open(page, '/admin/raids', { runs: [
    { ...ADMIN_RUN, seats_taken: 1, cancel_until: inDays(-1), start_at: inDays(9, 12), cannot_cancel: why }, { ...ADMIN_RUN, number: 13, name: 'RUN-13', cannot_cancel: null },
  ] });
  await expect(card(page)).toContainText(why);
  await expect(page.getByRole('button', { name: 'Cancel RUN-12' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Cancel RUN-13' })).toBeVisible();
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  await expect(panel(page).getByLabel('Refund Until (Hours Before the Start)')).toBeDisabled();
  await expect(panel(page).getByText('You have a seat in it: another admin, or the owner, changes this.')).toBeVisible();
  await panel(page).getByRole('button', { name: 'Cancel', exact: true }).click();

  await page.getByRole('button', { name: 'Move RUN-12' }).click();
  const ask = page.getByRole('alertdialog'), date = ask.getByLabel(/New date, on your clock/), move = ask.getByRole('button', { name: 'Move run' });
  await expect(ask).toContainText('You have a seat in it, so you can only delay it, 3 hours at most: with another date it could be cancelled again.');
  for (const refused of [inDays(12), inDays(9, 11), inDays(9, 16)]) {
    await date.fill(await inField(page, refused));
    await expect(move).toBeDisabled();
  }
  await date.fill(await inField(page, inDays(9, 15)));
  await move.click();
  await expect.poll(() => server.sent.map((one) => one.path)).toEqual(['/admin/raids/12/move']);
});

test('whoever leads a run leaves what it pays to another admin', async ({ page }) => {
  const leader = { ...ADMIN_RUN.leader, user_id: ADMIN.id, name: 'Boss' }, form = { ...FORM, boosters: [{ id: ADMIN.id, name: 'Boss' }, ...FORM.boosters] };
  const says = 'You lead this run: another admin, or the owner, writes what its leader and its boosters get.';
  const server = await open(page, '/admin/raids', { runs: [{ ...ADMIN_RUN, leader, leader_extra_bp: 1000 }], form }, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] });
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const extra = panel(page).getByLabel("Leader's extra (%)"), part = panel(page).getByLabel('Part of the boosters (%)');
  await expect(extra).toHaveValue('10');
  for (const box of [extra, part]) await expect(box).toBeDisabled();
  await expect(panel(page).getByText(says)).toBeVisible();
  // Nor does she change it as she leaves it
  await panel(page).getByLabel('Who leads it').selectOption('Bea');
  await expect(extra).toBeDisabled();
  await panel(page).getByLabel('Who leads it').selectOption('Boss');
  await panel(page).getByRole('spinbutton', { name: 'Seats', exact: true }).fill('9');
  await panel(page).getByRole('button', { name: 'Save changes' }).click();
  await expect.poll(() => server.sent[0]?.body).toMatchObject({ seats: 9, leader_extra_bp: 1000, boosters_rate_bp: 6500 });

  // In a new one it is what every run pays, whatever was written before she chose herself
  await page.getByRole('button', { name: 'Schedule Run' }).click();
  await extra.fill('50');
  await panel(page).getByLabel('Who leads it').selectOption('Boss');
  await expect(extra).toHaveValue('5');
  await expect(extra).toBeDisabled();
  await panel(page).getByLabel('Who leads it').selectOption('Bea');
  await expect(extra).toHaveValue('50');
  await expect(panel(page).getByText(says)).toHaveCount(0);
});

test('and so does whoever boosts in it', async ({ page }) => {
  const why = 'You boost in this run: another admin, or the owner, writes what its leader and its boosters get.';
  const server = await open(page, '/admin/raids', { runs: [{ ...ADMIN_RUN, leader_extra_bp: 1000, cannot_write_pay: why }] }, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] });
  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  const extra = panel(page).getByLabel("Leader's extra (%)"), part = panel(page).getByLabel('Part of the boosters (%)');
  await expect(extra).toHaveValue('10');
  for (const box of [extra, part]) await expect(box).toBeDisabled();
  await expect(panel(page).getByText(why)).toBeVisible();
  await panel(page).getByRole('spinbutton', { name: 'Seats', exact: true }).fill('9');
  await panel(page).getByRole('button', { name: 'Save changes' }).click();
  await expect.poll(() => server.sent[0]?.body).toMatchObject({ seats: 9, leader_extra_bp: 1000, boosters_rate_bp: 6500 });

  // A new one is not that run
  await page.getByRole('button', { name: 'Schedule Run' }).click();
  await expect(extra).toBeEnabled();
  await expect(panel(page).getByText(why)).toHaveCount(0);
});

test('nobody chooses themselves for a run that does not pay the usual, and its form says who does', async ({ page }) => {
  const form = { ...FORM, boosters: [{ id: ADMIN.id, name: 'Boss' }, ...FORM.boosters] }, helper = { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_ORDERS'] };
  const why = 'What the leader or the boosters of RUN-12 get is not the usual: another admin, or the owner, makes you its leader';
  await open(page, '/admin/raids', { runs: [{ ...ADMIN_RUN, leader_extra_bp: 5000, cannot_lead: why }], form }, helper);
  const leads = panel(page).getByLabel('Who leads it'), usual = 'They have one of the places of the boosters. You can choose them later.';

  await page.getByRole('button', { name: 'Edit RUN-12' }).click();
  await expect(leads.getByRole('option', { name: 'Bea' })).toHaveCount(1);
  await expect(leads.getByRole('option', { name: 'Boss' })).toHaveCount(0);
  await expect(leads).toHaveAccessibleDescription(`${usual} ${why}.`);

  // In a new one it is what every run pays
  await panel(page).getByRole('button', { name: 'Cancel', exact: true }).click();
  await page.getByRole('button', { name: 'Schedule Run' }).click();
  await expect(leads.getByRole('option', { name: 'Boss' })).toHaveCount(1);
  await expect(leads).toHaveAccessibleDescription(usual);
});

test('the form of a run with seats says who does not lead it', async ({ page }) => {
  const says = 'Whoever said that one of its seats was paid does not lead it.', leads = panel(page).getByLabel('Who leads it');
  await open(page, '/admin/raids', { runs: [{ ...ADMIN_RUN, bought: true, seats_taken: 1 }, { ...ADMIN_RUN, number: 13, name: 'RUN-13' }] });

  for (const [run, isSaid] of [['RUN-12', true], ['RUN-13', false]] as const) {
    await page.getByRole('button', { name: `Edit ${run}` }).click();
    await expect(leads).toHaveAccessibleDescription(`They have one of the places of the boosters. You can choose them later.${isSaid ? ` ${says}` : ''}`);
    await panel(page).getByRole('button', { name: 'Cancel', exact: true }).click();
  }
});

test('a change that is refused says why, and the list is read again', async ({ page }) => {
  const server = await open(page, '/admin/raids', { refuse: 'RUN-12 has customers, so it cannot be cancelled' });
  await page.getByRole('button', { name: 'Cancel RUN-12' }).click();
  server.runs = [{ ...ADMIN_RUN, seats_taken: 1 }];
  await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel run' }).click();

  await expect(page.getByText('RUN-12 has customers, so it cannot be cancelled')).toBeVisible();
  await expect(card(page)).toContainText('1 of 8');
});

test('a run without a leader, a leader who cannot play, and one whose time came', async ({ page }) => {
  await open(page, '/admin/raids', { runs: [
    { ...ADMIN_RUN, leader: { ...ADMIN_RUN.leader, problem: 'Their account is suspended' }, start_at: '2026-01-01T10:00:00' },
    { ...ADMIN_RUN, number: 13, name: 'RUN-13', leader: null, armor: null },
  ] });

  await expect(card(page)).toContainText('Their account is suspended');
  await expect(card(page)).toContainText('Its time has come. Start it on its page, move it or cancel it.');
  await expect(page.getByRole('article', { name: 'RUN-13' })).toContainText('Nobody yet');
});

test('without a raid in the catalogue, it says where to make one', async ({ page }) => {
  await open(page, '/admin/raids', { form: { ...FORM, raids: [] } });
  await page.getByRole('button', { name: 'Schedule Run' }).click();

  await expect(panel(page)).toContainText('There is no raid to schedule. In Services');
});

test('nobody else offers a raid: neither an order of an admin nor a bundle', async ({ page }) => {
  await open(page, '/admin/catalog/bundles', { services: [RAID, { ...RAID, id: 'key-1', name: 'Mythic+ 10', raid_max_players: null, raid_prices: [] }] });
  await page.getByRole('button', { name: 'Create Bundle' }).click();
  await expect(panel(page).getByText('Mythic+ 10')).toBeVisible();
  await expect(panel(page).getByText(RAID.name)).toHaveCount(0);

  await page.goto('/admin/orders');
  await page.getByRole('button', { name: /Create Order/ }).click();
  await expect(panel(page).getByRole('option', { name: /Mythic\+ 10/ })).toBeAttached();
  await expect(panel(page).getByRole('option', { name: new RegExp(RAID.name) })).toHaveCount(0);
});

for (const width of [390, 1440]) {
  test(`the runs and their form fit at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const name = 'Ésta-es-la-raid-con-el-nombre-más-largo-que-cabe-en-la-columna'.padEnd(100, 'ñ');
    const runs = [{ ...ADMIN_RUN, service: { ...ADMIN_RUN.service, name }, leader: { ...ADMIN_RUN.leader, name: 'Ñandúcórreve' }, sells: Array.from({ length: 12 }, (_, n) => ({ ...ADMIN_RUN.sells[0], id: `l-${n}`, name })) }];
    await open(page, '/admin/raids', { runs, form: { ...FORM, raids: [{ ...FORM.raids[0], name, raid_prices: PRICES.map((price) => ({ ...price, name: name.slice(0, 99) })) }] } });
    await expect(card(page)).toBeVisible();
    const fits = (selector: string) => page.locator(selector).evaluate((element) => element.scrollWidth <= element.clientWidth);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    expect(await fits('main')).toBe(true);

    await page.getByRole('button', { name: 'Schedule Run' }).click();
    await expect(panel(page).getByLabel('Starts')).toBeVisible();
    expect(await fits('[role="dialog"] .overflow-y-auto')).toBe(true);
  });
}
