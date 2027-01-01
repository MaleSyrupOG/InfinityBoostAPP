import { expect, test, type Locator, type Page } from '@playwright/test';
import { ordinal } from '../src/utils/format';
import { SCREENS, fitsTheScreen, hasNoPopUp, isOnTheScreen, open } from './shop';

/** The panel of the boosters: one page for the orders that they can take, one for theirs, and their gold. On a narrow screen an order opens in the
 *  place of the list, and going back finds the list where it was. The API is mocked. */

const LONG = 'Ñandúcórrêveïdîlê', SERVICE = 'Mythic+ Keystone Dungeon With Every Bonus Loot Option';
const BOOSTER = {
  id: 'b-1', discord_id: '1', discord_username: 'Bruna', discord_avatar: null, role: 'booster', roles: ['customer', 'booster'], is_guild_member: true,
  has_seen_walkthrough: true, said_specialties: ['mythic_plus'],
};
const PHONE = SCREENS['a phone'], TABLET = { width: 768, height: 1024 }, LAPTOP = SCREENS['a laptop'];
const AT = '2026-12-26T18:30:00';
const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString();

const order = (n: number, status: string, more: object = {}) => ({
  id: `o-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, status, service_name: 'Mythic+ 10', service_category: 'mythic_plus', estimated_minutes: 30, total_gold: 100_000, needs_price: false, paid_with_balance: false, my_payout: 65_000,
  character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', created_at: AT, updated_at: AT, completed_at: null, notes: null, booster_id: BOOSTER.id,
  required_boosters: 1, assembly_status: null, role_template_override: null, roll_ends_at: null, roll_count: 0, order_boosters: [], character_class: null, scheduled_for: null, my_role: null, ...more,
});
const rolling = (n: number, more: object = {}) => order(n, 'rolling', { booster_id: null, roll_ends_at: inMinutes(4), ...more });
const next = (n: number, more: object = {}) => ({
  ...order(n, 'confirmed'), payout_gold: 65_000, selected_options: null, required_roles: null, free_roles: null, places_taken: 0, ...more,
});
const waiting = (n: number, more: object = {}) => ({
  ...order(n, 'confirmed'), character_class: 'mage', payout_amount: 65_000, invitation_expires_at: inMinutes(25), ...more,
});
const job = (n: number, more: object = {}) => ({
  order_id: `o-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, run_number: null, service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Argent Dawn',
  completed_at: AT, gold_amount: 65_000, status: 'confirmed', rating: null, ...more,
});

interface Said { rolling?: object[]; next?: object[]; waiting?: object[]; confirmed?: object[]; playing?: object[]; completed?: { order_id: string }[]; answers?: object }

/** Opens a page of the panel, with these orders. `said` is what the API says from then on. */
async function asBooster(page: Page, path: string, said: Said = {}) {
  const read = await open(page, path, { user: BOOSTER, answers: {
    '/orders/rolling/active': () => ({ json: said.rolling ?? [] }), '/orders/queue': () => ({ json: said.next ?? [] }), '/orders/recommended': [], '/raids/crew': [], '/booster/raids': [],
    '/orders/assigned': () => ({ json: said.waiting ?? [] }),
    'GET /orders/': (_: unknown, asked: URLSearchParams) => {
      const orders = { confirmed: said.confirmed, in_progress: said.playing }[asked.get('status') ?? ''] ?? [];
      return { json: { orders, total: orders.length, page: 1, page_size: 20 } };
    },
    '/orders/my-completed': (_: unknown, asked: URLSearchParams) => {
      const jobs = said.completed ?? [], number = Number(asked.get('page') ?? 1), size = Number(asked.get('page_size') ?? 20);
      return { json: { jobs: jobs.slice((number - 1) * size, number * size), total: jobs.length, page: number, page_size: size } };
    },
    ...Object.fromEntries((said.completed ?? []).map(({ order_id }) => [`/orders/${order_id}`, order(Number(order_id.slice(2)), 'completed', { completed_at: AT })])),
    '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 },
    '/booster-payments/my-payments': { pending: [], confirmed: [], total_earned: 0 }, '/booster-payments/my-history': { payments: [], total: 0 },
    ...Object.fromEntries([...(said.rolling ?? []), ...(said.next ?? [])].map((one) => [`/orders/${(one as { id: string }).id}/rolls`, []])),
    ...said.answers,
  } });
  await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
  return read;
}

const main = (page: Page) => page.getByRole('main');
const group = (page: Page, name: string) => main(page).getByRole('region', { name });
const row = (page: Page, n: number) => main(page).getByRole('button', { name: new RegExp(`WOW-${String(n).padStart(4, '0')}`) });
const detail = (page: Page, n: number) => main(page).getByRole('heading', { name: `WOW-${String(n).padStart(4, '0')}`, exact: true });
/** A confirmed order as the list of the API has it: whoever won it is there before they answer. */
const theirs = (n: number, status: 'invited' | 'accepted') => order(n, 'confirmed', { waits_for_answer: status === 'invited' });
const inMenu = (page: Page, name: string) => page.locator('aside').getByRole('link', { name: new RegExp(`^${name}`) }).filter({ visible: true });
const top = async (what: Locator) => (await what.boundingBox())!.y;

// ------------------------------------------------------------------------------------------------ the pages

test('the menu has one page for the orders that they can take and one for theirs, each with its number', async ({ page }) => {
  await asBooster(page, '/booster/earnings', { rolling: [rolling(1)], next: [next(1), next(2), next(3)], waiting: [waiting(4), waiting(5)] });

  await expect(page.locator('aside').getByRole('link').filter({ visible: true })).toHaveText([
    /^Available Orders3$/, /^My Orders2$/, 'Raid Runs', 'Earnings', 'Performance',
  ]);  // WOW-0001 is open for a roll already, and the other list has not heard it: it is one order
  // Two parts, and what they earn is in the one of the figures: it had one of its own, with its name again under it
  const aside = page.locator('aside').filter({ visible: true });
  await expect(aside.getByText('Earnings', { exact: true })).toHaveCount(1);
  await expect(aside).toHaveText(/Orders.*Raid Runs\s*Stats\s*Earnings\s*Performance/s);
});

for (const [before, now, name] of [['/booster/rolling', '/booster/queue', 'Available Orders'], ['/booster/assigned', '/booster/orders', 'My Orders']]) {
  test(`the address ${before}, which the messages of Discord have, opens ${name}`, async ({ page }) => {
    await asBooster(page, before);

    await expect(page).toHaveURL(now);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(name);
  });
}

// ----------------------------------------------------------------------------------------- Available Orders

test('the orders that are open for a roll are first, with their buttons, and the ones that come next are under them', async ({ page }) => {
  await asBooster(page, '/booster/queue', { rolling: [rolling(1), rolling(2)], next: [next(2), next(3), next(4)] });

  await expect(group(page, 'Open for roll').getByRole('button')).toHaveText([/WOW-0001/, /WOW-0002/]);
  await expect(group(page, 'Coming next').getByRole('button')).toHaveText([/WOW-0003/, /WOW-0004/]);  // the first that came, first
  expect(await top(group(page, 'Open for roll'))).toBeLessThan(await top(group(page, 'Coming next')));

  await row(page, 1).click();
  await expect(page.getByRole('group', { name: 'Roll as' }).getByRole('button')).toHaveText(['Tank', 'Healer', 'Melee DPS', 'Ranged DPS']);

  await row(page, 3).click();
  await expect(detail(page, 3)).toBeVisible();
  await expect(page.getByRole('group', { name: 'Roll as' })).toHaveCount(0);
  await expect(main(page)).not.toContainText('Discord');  // everything that they do with it is here
});

test('an order that opens for a roll while somebody reads it gets its buttons there', async ({ page }) => {
  const said: Said = { next: [next(1)], answers: { '/orders/o-1/rolls': [] } };
  const { tells } = await asBooster(page, '/booster/queue', said);
  await row(page, 1).click();
  await expect(page.getByRole('group', { name: 'Roll as' })).toHaveCount(0);

  said.rolling = [rolling(1)];
  said.next = [];
  await tells('order_update', { order_id: 'o-1', order_number: 'WOW-0001', status: 'rolling' });

  await expect(page.getByRole('group', { name: 'Roll as' })).toBeVisible();
  await expect(detail(page, 1)).toBeVisible();
});

test('an order that nobody can take any more closes, and does not open by itself if it comes back', async ({ page }) => {
  const said: Said = { rolling: [rolling(1)] };
  const { tells } = await asBooster(page, '/booster/queue', said);
  await row(page, 1).click();
  await expect(detail(page, 1)).toBeVisible();

  said.rolling = [];
  await tells('order_update', { order_id: 'o-1', order_number: 'WOW-0001', status: 'confirmed' });
  await expect(detail(page, 1)).toHaveCount(0);
  await expect(page).toHaveURL('/booster/queue');

  said.rolling = [rolling(1)];
  await tells('order_update', { order_id: 'o-1', order_number: 'WOW-0001', status: 'rolling' });
  await expect(row(page, 1)).toBeVisible();
  await expect(detail(page, 1)).toHaveCount(0);
});

test('without any order each group says so in one line, or the page once', async ({ page }) => {
  await asBooster(page, '/booster/queue', { next: [next(1)] });
  await expect(group(page, 'Open for roll')).toContainText('No order is open for a roll now');

  await asBooster(page, '/booster/queue');
  await expect(main(page).getByRole('heading', { name: 'No Orders Available' })).toHaveCount(1);
  await expect(main(page).getByText('The ones that open for a roll are shown here and in Discord.')).toBeVisible();
  for (const name of ['Open for roll', 'Coming next']) await expect(group(page, name)).toHaveCount(0);
});

for (const [path, says, said] of [['/booster/queue', 'No Orders Available', { next: [next(1)] }], ['/booster/orders', 'No Orders Yet', { playing: [order(1, 'in_progress')] }]] as [string, string, Said][]) {
  test(`with nothing in ${path} nobody is asked to select an order, and the list has the whole width`, async ({ page }) => {
    await page.setViewportSize(LAPTOP);
    await asBooster(page, path);
    await expect(main(page).getByRole('heading', { name: says })).toBeVisible();
    await expect(page.getByText('Select an Order')).toHaveCount(0);
    const width = async () => (await main(page).locator('.card').first().boundingBox())!.width, room = (await main(page).boundingBox())!.width - 48;
    expect(await width()).toBeGreaterThan(room - 20);

    await asBooster(page, path, said);
    await expect(row(page, 1)).toBeVisible();
    await expect(page.getByText('Select an Order')).toBeVisible();
    expect(await width()).toBeLessThan(room / 2);
  });
}

test('the orders that suit a booster go first in the ones that come next, once, and say why', async ({ page }) => {
  const suits = (n: number, match_score: number, reasons: string[]) => ({ ...next(n), match_score, reasons });
  await asBooster(page, '/booster/queue', { next: [next(1), next(2), next(3)], answers: { '/orders/recommended': [suits(3, 87, ['Specialist in Mythic+', 'Top Rated']), suits(2, 60, ['Fast Responder'])] } });

  await expect(group(page, 'Coming next').getByRole('button')).toHaveText([/WOW-0003/, /WOW-0002/, /WOW-0001/]);
  await expect(row(page, 3)).toContainText('Recommended for you, 87% match: Specialist in Mythic+, Top Rated');
  await expect(row(page, 1)).not.toContainText('match');
  await expect(main(page).getByText(/Recommended For You/)).toHaveCount(0);
  await expect(main(page).getByRole('heading', { level: 2 })).toHaveText([/Open for roll/i, /Coming next \(3\)/i]);
});

// ------------------------------------------------------------------------------------ what every page has first

for (const [path, name] of [['/booster/queue', 'Available Orders'], ['/booster/orders', 'My Orders'], ['/booster/raids', 'Raid Runs'], ['/booster/earnings', 'Earnings'], ['/booster/performance', 'Performance']]) {
  test(`the title of ${name} is over everything, and in no card`, async ({ page }) => {
    await asBooster(page, path, { next: [next(1)], playing: [order(2, 'in_progress')], answers: { ...PERFORMANCE, '/auth/me': { ...BOOSTER, said_specialties: null } } });
    const title = main(page).getByRole('heading', { level: 1 });
    await expect(title).toHaveText(name);
    await page.waitForTimeout(300);

    await expect(main(page).locator('.card').getByRole('heading', { level: 1 })).toHaveCount(0);
    for (const one of await main(page).locator('.card').filter({ visible: true }).all()) expect(await top(one)).toBeGreaterThan(await top(title));
    if (path === '/booster/queue') await expect(page.getByRole('region', { name: 'Say What You Boost' })).toBeVisible();
    if (path === '/booster/raids') await expect(main(page)).toContainText('Sign up with what you play, and the leader of each run chooses who goes.');
  });
}

test('another page of the panel begins at its top', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 500 });
  await asBooster(page, '/booster/orders', { completed: Array.from({ length: 10 }, (_, n) => job(90 - n)), answers: { ...PERFORMANCE, ...EARNED } });
  await expect(row(page, 81)).toBeVisible();
  await page.goto('/booster/performance?tab=trends');
  await expect(main(page).getByRole('region', { name: 'Your Rankings' })).toBeVisible();
  await main(page).evaluate((element) => { element.scrollTop = 400; });
  await expect.poll(() => scrolled(page)).toBeGreaterThan(200);

  await inMenu(page, 'Earnings').click();

  await expect(main(page).getByRole('heading', { level: 1 })).toHaveText('Earnings');
  expect(await scrolled(page)).toBe(0);
});

for (const [lost, there, n] of [['/orders/queue', 'Open for roll', 1], ['/orders/rolling/active', 'Coming next', 3]] as const) {
  test(`when ${lost} cannot be read, the other orders are still there`, async ({ page }) => {
    await asBooster(page, '/booster/queue', { rolling: [rolling(1)], next: [next(3)], answers: { [lost]: () => ({ status: 404, json: { detail: 'No' } }) } });

    await expect(main(page).getByRole('alert')).toContainText("We couldn't load the orders that");
    await expect(group(page, there).getByRole('button', { name: /WOW-/ })).toHaveCount(1);
    await row(page, n).click();
    await expect(detail(page, n)).toBeVisible();
    await expect(main(page).getByText(/No order is open for a roll|No Orders Available/)).toHaveCount(0);
  });
}

// ------------------------------------------------------------------------------------------------ My Orders

test('what waits for their answer is the first group, and it is not under the orders that they accepted', async ({ page }) => {
  await asBooster(page, '/booster/orders', { waiting: [waiting(1)], confirmed: [theirs(1, 'invited'), theirs(2, 'accepted')], playing: [order(3, 'in_progress')], completed: [job(4)] });

  await expect(main(page).getByRole('region').filter({ has: page.getByRole('button') })).toHaveText([
    /^Waiting for your answer \(1\)/, /Assigned \(1\)/, /In Progress \(1\)/, /Completed \(1\)/,
  ]);
  await expect(group(page, 'Waiting for your answer').getByRole('button')).toHaveText([/WOW-0001/]);
  await expect(row(page, 1)).toHaveCount(1);
});

test('an order of one booster does not speak of a team nor of an invitation', async ({ page }) => {
  const said: Said = { waiting: [waiting(1)], answers: { 'POST /orders/o-1/accept-assignment': () => {
    said.waiting = [];
    said.playing = [order(1, 'in_progress')];
    return { json: order(1, 'in_progress') };
  } } };
  await asBooster(page, '/booster/orders', said);
  await row(page, 1).click();
  const about = /\bteam\b|invit/i;
  await expect(main(page)).not.toContainText(about);

  await page.getByRole('button', { name: 'Decline', exact: true }).click();
  const question = page.getByRole('alertdialog');
  await expect(question).toContainText('Decline Order?');
  await expect(question).not.toContainText(/team|invit|your place/i);
  await question.getByRole('button', { name: 'Cancel' }).click();

  await page.getByRole('button', { name: 'Accept Order' }).click();
  const popup = page.locator('[data-sonner-toast]');
  await expect(popup).toContainText('Order accepted');
  await expect(popup).not.toContainText(about);
  // It is the same order, and it is still open: now it is played
  await expect(group(page, 'In Progress').getByRole('button')).toHaveText([/WOW-0001/]);
  await expect(detail(page, 1)).toBeVisible();
  await expect(main(page)).not.toContainText(about);
});

test('an assignment that ran out says it in one sentence, without buttons', async ({ page }) => {
  await asBooster(page, '/booster/orders', { waiting: [waiting(1, { invitation_expires_at: inMinutes(-1) }), waiting(2, { invitation_expires_at: inMinutes(-1), required_boosters: 4, invitation_id: 'p-1', invitation_role: 'healer', invited_by: 'Ana' })] });

  for (const [n, says] of [[1, 'The time to answer ran out, and this order goes back to the other boosters.'], [2, 'The time to answer ran out, and your place is free for another booster.']] as const) {
    await row(page, n).click();
    await expect(detail(page, n)).toBeVisible();
    await expect(main(page).getByText(says)).toHaveCount(1);
    await expect(main(page).getByRole('button', { name: /Accept|Decline/ })).toHaveCount(0);
    await expect(main(page).getByText(/^expired$|assignment expired/i)).toHaveCount(2);  // each row of the list
  }
});

test('the buttons go away when the time to answer runs out with the order open', async ({ page }) => {
  await page.clock.install();
  await asBooster(page, '/booster/orders', { waiting: [waiting(1, { invitation_expires_at: inMinutes(2) })] });
  await row(page, 1).click();
  await expect(main(page).getByRole('button', { name: 'Accept Order' })).toBeVisible();
  await expect(row(page, 1)).not.toContainText('Expired');

  await page.clock.fastForward(125_000);

  await expect(main(page).getByText('The time to answer ran out')).toBeVisible();
  await expect(main(page).getByRole('button', { name: /Accept|Decline/ })).toHaveCount(0);
  await expect(row(page, 1)).toContainText('Expired');
});

for (const [who, more, path, button, says] of [
  ['one booster', {}, '/orders/o-1/decline-assignment', 'Decline Order', 'Order declined.'],
  ['a team', { required_boosters: 4, invitation_id: 'p-1', invitation_role: 'healer', invited_by: 'Ana' }, '/orders/o-1/team/p-1/decline', 'Decline Invitation', 'Invitation declined.'],
] as const) {
  test(`to decline an order of ${who} says so, and the order leaves the list`, async ({ page }) => {
    const said: Said = { waiting: [waiting(1, more)], answers: { [`POST ${path}`]: () => {
      said.waiting = [];
      return { json: {} };
    } } };
    const { asked } = await asBooster(page, '/booster/orders', said);
    await row(page, 1).click();
    await page.getByRole('button', { name: 'Decline', exact: true }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: button }).click();

    await expect(page.locator('[data-sonner-toast]')).toContainText(says);
    await expect(row(page, 1)).toHaveCount(0);
    await expect(detail(page, 1)).toHaveCount(0);
    expect(asked.filter(({ method }) => method === 'POST').map((one) => one.path)).toEqual([path]);
  });
}

test('an answer that is refused says why, and the lists are read again', async ({ page }) => {
  const said: Said = { waiting: [waiting(1)], answers: { 'POST /orders/o-1/accept-assignment': () => {
    said.waiting = [];
    return { status: 400, json: { detail: 'Assignment has expired' } };
  } } };
  await asBooster(page, '/booster/orders', said);
  await row(page, 1).click();
  await page.getByRole('button', { name: 'Accept Order' }).click();

  await expect(page.locator('[data-sonner-toast]')).toContainText('Assignment has expired');
  await expect(row(page, 1)).toHaveCount(0);
  await expect(detail(page, 1)).toHaveCount(0);
});

test('it says how many are completed really, and Show More brings the rest', async ({ page }) => {
  const { asked } = await asBooster(page, '/booster/orders', { completed: Array.from({ length: 23 }, (_, n) => job(100 - n)) });
  const completed = group(page, 'Completed');

  await expect(completed).toContainText('Completed (23)');
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(10);
  await completed.getByRole('button', { name: 'Show More' }).click();
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(20);
  await completed.getByRole('button', { name: 'Show More' }).click();
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(23);
  await expect(completed.getByRole('button', { name: 'Show More' })).toHaveCount(0);

  await row(page, 78).click();
  await expect(detail(page, 78)).toBeVisible();
  expect(asked.filter(({ path }) => path === '/orders/o-78')).not.toHaveLength(0);  // the whole order is read when somebody opens it
});

const showMore = (page: Page) => group(page, 'Completed').getByRole('button', { name: 'Show More', exact: true });
const completedRows = (page: Page) => group(page, 'Completed').getByRole('button', { name: /WOW-/ });

test('something that changes reads the completed orders that are there with one request', async ({ page }) => {
  const { asked, tells } = await asBooster(page, '/booster/orders', { completed: Array.from({ length: 40 }, (_, n) => job(100 - n)) });
  for (const there of [20, 30]) {
    await showMore(page).click();
    await expect(completedRows(page)).toHaveCount(there);
  }
  const reads = () => asked.filter(({ path }) => path === '/orders/my-completed').length;
  const before = reads();

  await tells('order_update', { order_id: 'o-900', order_number: 'WOW-0900', status: 'in_progress' });  // of anybody: all of them hear it

  await expect.poll(reads).toBeGreaterThan(before);
  await page.waitForTimeout(500);
  expect(reads()).toBe(before + 1);
  await expect(completedRows(page)).toHaveCount(30);
});

test('something that changes while more of them load does not stop them', async ({ page }) => {
  const { asked, tells } = await asBooster(page, '/booster/orders', { completed: Array.from({ length: 23 }, (_, n) => job(100 - n)) });
  await expect(completedRows(page)).toHaveCount(10);
  await page.route((url) => url.pathname === '/orders/my-completed', async (route) => {
    await new Promise((after) => setTimeout(after, 800));
    await route.fallback();
  });
  const reads = () => asked.filter(({ path }) => path === '/orders/').length;
  const before = reads();

  await showMore(page).click();
  await tells('order_update', { order_id: 'o-900', order_number: 'WOW-0900', status: 'in_progress' });
  await expect.poll(reads).toBeGreaterThan(before);  // it was heard, and the next ones are still on their way
  await expect(completedRows(page)).toHaveCount(10);

  await expect(completedRows(page)).toHaveCount(20);
});

test('a completed order says its gold, if it was paid and its stars, and a raid run opens its page', async ({ page }) => {
  await asBooster(page, '/booster/orders', { completed: [
    job(1, { status: 'pending', gold_amount: 32_500 }), job(2, { rating: 4 }),
    job(3, { order_number: 'RUN-12', run_number: 12, service_name: 'The Venomous Abyss', character_name: null, character_realm: null, gold_amount: 370_500, rating: 5 }),
  ] });

  await expect(row(page, 1)).toContainText('+32,500g');
  await expect(row(page, 1).getByText('Not paid yet', { exact: true })).toBeVisible();
  await expect(row(page, 1).getByRole('img')).toHaveCount(0);  // nobody reviewed it
  await expect(row(page, 2).getByText('Paid', { exact: true })).toBeVisible();
  await expect(row(page, 2).getByRole('img', { name: '4 of 5 stars' })).toBeVisible();
  const run = group(page, 'Completed').getByRole('link', { name: /RUN-12/ });
  await expect(run).toHaveAttribute('href', '/booster/raids/12');
  await expect(run).toContainText('+370,500g');
  await expect(run.getByRole('img', { name: '5 of 5 stars' })).toBeVisible();
  for (const one of [row(page, 1), run]) expect((await one.getByText('Dec 26, 2026', { exact: true }).boundingBox())!.height).toBeLessThan(20);  // in one line
});

test('a list that cannot be read says so, and not that there are no orders', async ({ page }) => {
  let works = false;
  await asBooster(page, '/booster/orders', { answers: { '/orders/assigned': () => (works ? { json: [waiting(1)] } : { status: 500, json: { detail: 'No' } }) } });

  await expect(main(page).getByRole('alert')).toContainText("We couldn't load your orders", { timeout: 15_000 });
  await expect(main(page).getByText('No Orders Yet')).toHaveCount(0);
  works = true;
  await main(page).getByRole('button', { name: 'Try again' }).click();
  await expect(row(page, 1)).toBeVisible();
});

test('an order that waits for their answer is never one that they accepted, also when the list of the ones that wait cannot be read', async ({ page }) => {
  await asBooster(page, '/booster/orders', { confirmed: [theirs(1, 'invited'), theirs(2, 'accepted')], answers: { '/orders/assigned': () => ({ status: 404, json: { detail: 'No' } }) } });

  await expect(main(page).getByRole('alert')).toContainText("We couldn't load your orders", { timeout: 15_000 });
  await expect(group(page, 'Assigned').getByRole('button')).toHaveText([/WOW-0002/]);
  await expect(row(page, 1)).toHaveCount(0);  // "Start Order" would accept it
});

// ------------------------------------------------------------------------------------- the detail of an order

test('the notes of an order are what its customer wrote, without who booked it', async ({ page }) => {
  const BY = '[Booked by advertiser: Ana [x]]';
  const said: Said = {
    rolling: [rolling(1, { notes: `${BY}\nAfter 08:00 PM` })], next: [next(2, { notes: `Custom Request: A raid\n\n[Booked by an admin]\nBe quick` })],
    waiting: [waiting(3, { notes: `${BY}\nWhisper me first` }), waiting(4, { notes: `${BY}\n` })], playing: [order(5, 'in_progress', { notes: `${BY}\nWith a warrior` })],
  };
  for (const [path, n, wrote] of [
    ['/booster/queue', 1, 'After 08:00 PM'], ['/booster/queue', 2, /^Custom Request: A raid\s+Be quick$/], ['/booster/orders', 3, 'Whisper me first'], ['/booster/orders', 4, null], ['/booster/orders', 5, 'With a warrior'],
  ] as const) {
    await asBooster(page, path, said);
    await row(page, n).click();
    await expect(detail(page, n)).toBeVisible();

    const notes = main(page).getByText('Notes', { exact: true });
    if (wrote) await expect(notes.locator('xpath=following-sibling::dd')).toHaveText(wrote);
    else await expect(notes).toHaveCount(0);  // nobody asked for anything
    await expect(page.getByText(/Booked by/)).toHaveCount(0);
  }
});

test('what each booster of a team gets is said once, and it is not a total to share', async ({ page }) => {
  const team = { required_boosters: 4, my_payout: 29_250, payout_gold: 29_250, payout_amount: 29_250 };
  const said: Said = { rolling: [rolling(1, team)], next: [next(2, team)], waiting: [waiting(3, { ...team, invitation_id: 'p-1', invitation_role: 'healer', invited_by: 'Ana' })] };
  for (const [path, n] of [['/booster/queue', 1], ['/booster/queue', 2], ['/booster/orders', 3]] as const) {
    await asBooster(page, path, said);
    await row(page, n).click();
    const panel = main(page).getByRole('region', { name: `Order WOW-000${n}` });

    await expect(panel.getByText('29,250g each', { exact: true })).toHaveCount(1);
    await expect(panel.getByText(/29,250g/)).toHaveCount(1);
    await expect(panel.getByText(/Your Payout/)).toHaveCount(1);
    // The list that it is in says what they do with it, and not what the API sends with it
    await expect(panel.getByRole('group', { name: 'Roll as' })).toHaveCount(n === 1 ? 1 : 0);
  }

  await asBooster(page, '/booster/queue', { rolling: [rolling(1)] });
  await row(page, 1).click();
  await expect(main(page).getByRole('region', { name: 'Order WOW-0001' }).getByText(/65,000g/)).toHaveText(['65,000g']);
});

const FACTS = ['Your Payout', 'Total', 'Category', 'Lasts', 'Team', 'Roles', 'Still Free', 'Character', 'Class', 'Requested Time', 'Created', 'Notes'];
const TEAM_OF_4 = {
  required_boosters: 4, my_payout: 29_250, payout_gold: 29_250, payout_amount: 29_250, required_roles: { tank: 1, healer: 1, mdps: 2 }, role_template_override: { tank: 1, healer: 1, mdps: 2 },
  free_roles: { healer: 1, mdps: 2 }, places_taken: 1, character_class: 'mage', scheduled_for: '2126-12-30T20:00:00', notes: 'Any evening, please.',
};
const panelOf = (page: Page, n: number) => main(page).getByRole('region', { name: `Order WOW-${String(n).padStart(4, '0')}` });
const fact = (page: Page, n: number, name: string) => panelOf(page, n).getByRole('definition').and(panelOf(page, n).locator(`dt:text-is("${name}") + dd`));

test('an order says the same, in the same order, before its roll, while it is open and once somebody has won it', async ({ page }) => {
  const said: Said = { rolling: [rolling(1, TEAM_OF_4)], next: [next(2, TEAM_OF_4)], waiting: [waiting(3, { ...TEAM_OF_4, invitation_id: 'p-1', invitation_role: 'healer', invited_by: 'Ana', my_role: 'healer', free_roles: { mdps: 2 } })] };
  for (const [path, n] of [['/booster/queue', 2], ['/booster/queue', 1], ['/booster/orders', 3]] as const) {
    await asBooster(page, path, said);
    await row(page, n).click();

    await expect(panelOf(page, n).getByRole('term')).toHaveText(n === 3 ? [...FACTS.slice(0, 7), 'Your Role', ...FACTS.slice(7)] : FACTS);
    for (const [name, says] of [
      ['Your Payout', '29,250g each'], ['Total', '100,000g'], ['Category', 'Mythic+'], ['Lasts', '~30 min'], ['Team', '1 of 4 places taken'], ['Roles', '1 Tank, 1 Healer, 2 Melee DPS'],
      ['Still Free', n === 3 ? '2 Melee DPS' : '1 Healer, 2 Melee DPS'],  // their own place is kept for them, as the leader reads it
      ['Character', 'Árthás-Argent Dawn (EU Horde)'], ['Class', 'Mage'], ['Notes', 'Any evening, please.'],
    ]) await expect(fact(page, n, name)).toHaveText(says);
    // A number does not stay without its role at the end of a line
    expect(await fact(page, n, 'Roles').textContent()).toBe('1\u00a0Tank, 1\u00a0Healer, 2\u00a0Melee\u00a0DPS');
    for (const name of ['Requested Time', 'Created']) await expect(fact(page, n, name)).toHaveText(/^Dec \d{2}, 2\d26, \d{2}:\d{2}\s[AP]M$/);
    await expect(panelOf(page, n).getByText(/slots|filled|Est\. Duration|Boosters Needed|Tank x1/)).toHaveCount(0);
  }
});

test('an order that they do alone says their role with the rest, and not their own name in a box', async ({ page }) => {
  const place = { id: 'p-1', booster_id: BOOSTER.id, role: 'lead', plays: 'tank', status: 'active', booster_discord_username: BOOSTER.discord_username };
  await asBooster(page, '/booster/orders', { playing: [order(1, 'in_progress', { my_role: 'tank' })], completed: [job(2)], answers: {
    '/orders/o-1/tracking': { current_step: 'preparing', step_updated_at: AT }, '/orders/o-1/screenshots': [],
    '/orders/o-2': { ...order(2, 'completed', { completed_at: AT, my_role: 'tank', order_boosters: [place] }), service_category: undefined, estimated_minutes: undefined, service: { category: 'mythic_plus', estimated_minutes: 30 } },
  } });
  for (const n of [1, 2]) {
    await row(page, n).click();
    await expect(panelOf(page, n).getByRole('term')).toHaveText(['Your Payout', 'Total', 'Category', 'Lasts', 'Your Role', 'Character', 'Created']);
    await expect(fact(page, n, 'Your Role')).toHaveText('Tank');
    await expect(panelOf(page, n).getByRole('heading', { name: 'Booster', exact: true })).toHaveCount(0);
    await expect(panelOf(page, n).getByText(BOOSTER.discord_username, { exact: true })).toHaveCount(0);
  }
});

test('a row says whose character it is with its region, and only what the booster gets', async ({ page }) => {
  await asBooster(page, '/booster/queue', { rolling: [rolling(1)], next: [next(2)] });
  for (const n of [1, 2]) {
    await expect(row(page, n)).toContainText('Árthás-Argent Dawn (EU)');
    await expect(row(page, n).getByText(/^[\d,]+g/)).toHaveText(['65,000g']);
    await expect(row(page, n).getByText(/^[HA]$/)).toHaveCount(0);
  }

  await asBooster(page, '/booster/orders', { waiting: [waiting(3)], confirmed: [order(4, 'confirmed'), order(5, 'confirmed', { required_boosters: 4, assembly_status: 'assembling' })] });
  await expect(row(page, 3)).toContainText('Árthás-Argent Dawn (EU)');
  // The name of the group says it. A team says something else: how it goes
  await expect(row(page, 4).getByText('Confirmed')).toHaveCount(0);
  await expect(row(page, 5)).toContainText('Assembling');
  await row(page, 4).click();
  await expect(panelOf(page, 4).getByText('Ready to Start', { exact: true })).toBeVisible();
  await expect(panelOf(page, 4).getByText('Confirmed', { exact: true })).toHaveCount(0);
});

test('a time of more than an hour is said with its hours, and a roll that is over says so once', async ({ page }) => {
  await page.clock.install();
  await asBooster(page, '/booster/orders', { waiting: [waiting(1, { invitation_expires_at: inMinutes(119.5) }), waiting(2, { invitation_expires_at: inMinutes(25.5) })] });
  await expect(row(page, 1)).toContainText(/1:59:\d\d/);
  await expect(row(page, 2)).toContainText(/\D25:\d\d/);

  await asBooster(page, '/booster/queue', { rolling: [rolling(1, { roll_ends_at: inMinutes(2) })] });
  await row(page, 1).click();
  for (const where of [row(page, 1), panelOf(page, 1)]) await expect(where).toContainText(/Time left: 1:\d\d|Time left: 2:00/);
  await page.clock.fastForward(125_000);

  for (const where of [row(page, 1), panelOf(page, 1)]) await expect(where.getByText('The roll has ended.')).toHaveCount(1);
  await expect(main(page).getByText(/Ended|has ended$|Time left|Open for Roll$/)).toHaveCount(0);
  await expect(page.getByRole('group', { name: 'Roll as' })).toHaveCount(0);
});

// ------------------------------------------------------------------------------------ what they say of an order

/** An order that they do, at this stage. */
const playing = (page: Page, current_step: string, answers: object = {}) => asBooster(page, '/booster/orders?order=WOW-0001', {
  playing: [order(1, 'in_progress')], answers: { '/orders/o-1/tracking': { current_step, step_updated_at: AT }, '/orders/o-1/screenshots': [], ...answers },
});

test('the question of the last stage says who hears it, and that the booster completes the order', async ({ page }) => {
  let step = 'wrapping_up';
  const { asked } = await playing(page, step, {
    '/orders/o-1/tracking': () => ({ json: { current_step: step, step_updated_at: AT } }),
    'PATCH /orders/o-1/tracking': (body: { step: string }) => { step = body.step; return { json: { current_step: step } }; },
  });
  const opens = main(page).getByRole('button', { name: 'Advance to: Waiting for Completion' });
  await opens.click();
  const question = page.getByRole('alertdialog');

  await expect(question).toContainText('WOW-0001');
  await expect(question).toContainText('The admins are told');
  await expect(question).toContainText('you complete it with the next button, Mark Order Complete');
  await expect(question).not.toContainText(/admin review|signals/i);
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(question).toHaveCount(0);
  await expect(opens).toBeFocused();
  expect(asked.filter(({ method }) => method !== 'GET')).toEqual([]);

  await opens.click();
  await question.getByRole('button', { name: 'Mark as Ready' }).click();
  await expect(question).toHaveCount(0);
  await expect(main(page).getByRole('button', { name: 'Mark Order Complete' })).toBeVisible();
});

test('to complete an order asks once, with who is told and where the payout is', async ({ page }) => {
  const { asked } = await playing(page, 'waiting_completion', { 'POST /orders/o-1/complete': order(1, 'completed') });
  await expect(main(page).getByText(/admin processing|queue/i)).toHaveCount(0);
  await main(page).getByRole('button', { name: 'Mark Order Complete' }).click();
  const question = page.getByRole('alertdialog', { name: 'Complete This Order?' });

  await expect(question).toContainText('The customer of WOW-0001 is told, and your payout is in Earnings until an admin pays it.');
  await question.getByRole('button', { name: 'Complete Order' }).click();

  await expect(page.locator('[data-sonner-toast]')).toHaveText(/^\s*Order completed\s*$/);
  await expect(question).toHaveCount(0);
  expect(asked.filter(({ method }) => method === 'POST').map(({ path }) => path)).toEqual(['/orders/o-1/complete']);
});

test('the main button is the gold one, the roles are the second one, and none is green or purple by hand', async ({ page }) => {
  const looks = async (...buttons: Locator[]) => { for (const one of buttons) expect(await one.getAttribute('class'), await one.innerText()).not.toMatch(/bg-(green|emerald|purple|yellow|blue|orange)-/); };
  await asBooster(page, '/booster/queue', { rolling: [rolling(1)] });
  await row(page, 1).click();
  for (const role of await page.getByRole('group', { name: 'Roll as' }).getByRole('button').all()) await expect(role).toHaveClass(/btn-secondary/);

  await asBooster(page, '/booster/orders', { waiting: [waiting(1)] });
  await row(page, 1).click();
  const accept = main(page).getByRole('button', { name: 'Accept Order' }), decline = main(page).getByRole('button', { name: 'Decline', exact: true });
  await expect(accept).toHaveClass(/btn-primary/);
  await expect(decline).toHaveClass(/btn-danger/);
  expect((await accept.boundingBox())!.x).toBeGreaterThan((await decline.boundingBox())!.x);
  await looks(accept, decline);

  for (const [step, name] of [['waiting', 'Advance to: Preparing'], ['waiting_completion', 'Mark Order Complete']]) {
    await playing(page, step);
    await expect(main(page).getByRole('button', { name })).toHaveClass(/btn-primary/);
  }
});

// ------------------------------------------------------------------------------------------------- Earnings

const payout = (n: number, status: string, more: object = {}) => ({
  id: `p-${n}`, amount: 1000 + n, status, admin_name: `By ${n}`, payment_code: null, created_at: '2026-12-20T12:00:00', sent_at: null, confirmed_at: null, expires_at: '2026-12-21T12:00:00', is_expired: false, ...more,
});
const EARNED = { '/orders/my-earnings': { pending_earnings: 100_000, on_its_way: 40_000, confirmed_earnings: 250_000, lifetime_earnings: 350_000 } };
/** A figure, with its name over it. */
const figure = (page: Page, name: string) => main(page).getByText(name, { exact: true }).locator('../..');

test('the payouts that wait for them are first, with the code to enter, and then three numbers', async ({ page }) => {
  await asBooster(page, '/booster/earnings', { answers: {
    ...EARNED, '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: '2026-12-22T12:00:00' }), payout(2, 'pending')], confirmed: [], total_earned: 0 },
    '/booster-payments/my-history': { payments: [payout(3, 'confirmed', { sent_at: '2026-12-22T12:00:00', confirmed_at: '2026-12-23T12:00:00', payment_code: 'PAY-7K3MQW9X' })], total: 1 },
  } });
  const waits = main(page).getByRole('region', { name: 'Active Payouts' });

  const places = [waits, page.getByPlaceholder(/^e\.g\., PAY-/), main(page).getByText('Not paid yet', { exact: true }), main(page).getByRole('heading', { name: 'Payout History' })];
  const tops = [];
  for (const place of places) tops.push(await top(place));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));

  await expect(figure(page, 'Not paid yet')).toHaveText('Not paid yet100,000g40,000g of it is on its way');
  await expect(figure(page, 'Paid')).toHaveText('Paid250,000g');
  await expect(figure(page, 'Total')).toHaveText('Total350,000g');
  await expect(main(page).getByText(/^[\d,]+g$/).filter({ hasText: /^(100|250|350),000g$/ })).toHaveCount(3);  // there was another row of them
  await expect(waits.getByText('1,001g')).toHaveCount(1);
  await expect(main(page).getByText('WOW-', { exact: false })).toHaveCount(0);  // the orders are in My Orders
});

test('without a payout that waits for its code there is nowhere to write one', async ({ page }) => {
  for (const pending of [[], [payout(1, 'pending')], [payout(1, 'expired', { sent_at: '2026-12-22T12:00:00' })]]) {
    await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-payments': { pending, confirmed: [], total_earned: 0 } } });
    await expect(figure(page, 'Total')).toBeVisible();
    await expect(main(page).getByRole('region', { name: 'Active Payouts' })).toHaveCount(pending.length);
    await expect(main(page).getByRole('button', { name: 'Confirm Payout' })).toHaveCount(0);
  }
});

test('a payout that is confirmed leaves the ones that wait, and says that it is', async ({ page }) => {
  let pending = [payout(1, 'awaiting_confirmation', { sent_at: '2026-12-22T12:00:00' })];
  const { asked } = await asBooster(page, '/booster/earnings', { answers: {
    ...EARNED, '/booster-payments/my-payments': () => ({ json: { pending, confirmed: [], total_earned: 0 } }),
    'POST /booster-payments/confirm': () => {
      pending = [];
      return { json: { success: true, amount: 1001 } };
    },
  } });
  await page.getByPlaceholder(/^e\.g\., PAY-/).fill('pay-7k3mqw9x');
  await main(page).getByRole('button', { name: 'Confirm Payout' }).click();

  await expect(page.locator('[data-sonner-toast]')).toHaveText(/^\s*Payout of 1,001g confirmed\s*$/);
  await expect(main(page).getByText('Awaiting Confirmation')).toHaveCount(0);
  await expect(main(page).getByRole('button', { name: 'Confirm Payout' })).toHaveCount(0);
  expect(asked.find(({ path }) => path.endsWith('/confirm'))?.body).toEqual({ payment_code: 'PAY-7K3MQW9X' });
});

test('a code that is wrong says why next to its box, until it is written again', async ({ page }) => {
  await asBooster(page, '/booster/earnings', { answers: {
    ...EARNED, '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT, expires_at: '2126-12-27T18:30:00' })], confirmed: [], total_earned: 0 },
    'POST /booster-payments/confirm': () => ({ status: 404, json: { detail: 'Invalid payout code' } }),
  } });
  const waits = main(page).getByRole('region', { name: 'Active Payouts' }), code = waits.getByLabel(/^Payout Code/);
  await expect(code).toHaveAttribute('aria-required', 'true');
  await expect(waits).toContainText('From By 1');
  await expect(waits).toContainText(/Expires Dec 27, 2126, \d{2}:\d{2}\s[AP]M/);
  await code.fill('PAY-WRONG');
  await waits.getByRole('button', { name: 'Confirm Payout' }).click();

  await expect(waits.getByRole('alert')).toHaveText('Invalid payout code');
  await expect(code).toHaveAttribute('aria-invalid', 'true');
  await hasNoPopUp(page);
  await code.fill('PAY-WRONG2');
  await expect(waits.getByRole('alert')).toHaveCount(0);
});

test('what was not sent of a wrong amount is forgotten when they cancel, and when they write again', async ({ page }) => {
  await asBooster(page, '/booster/earnings', { answers: {
    ...EARNED, '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT })], confirmed: [], total_earned: 0 },
    'POST /booster-payments/p-1/flag-amount': () => ({ status: 409, json: { detail: 'This payout is confirmed already' } }),
  } });
  const waits = main(page).getByRole('region', { name: 'Active Payouts' }), opens = waits.getByRole('button', { name: 'Amount Is Wrong' }), what = waits.getByLabel(/^What did you get\?/);
  await opens.click();
  await expect(what).toHaveAttribute('aria-required', 'true');
  for (const end of [() => what.fill('Less'), async () => { await waits.getByRole('button', { name: 'Cancel' }).click(); await opens.click(); }]) {
    await what.fill('I got 900g');
    await waits.getByRole('button', { name: 'Send', exact: true }).click();
    await expect(waits.getByRole('alert')).toHaveText('This payout is confirmed already');
    await end();
    await expect(what).toBeVisible();
    await expect(waits.getByRole('alert')).toHaveCount(0);
  }
});

test('the history has its boxes with their names, From next to To on a phone, and its pages as every list', async ({ page }) => {
  await page.setViewportSize(PHONE);
  const { asked } = await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-history': { payments: [payout(1, 'confirmed', { confirmed_at: AT })], total: 43 } } });
  for (const name of ['Search by Code', 'From', 'To']) {
    await expect(main(page).locator('label').filter({ hasText: new RegExp(`^${name}$`) })).toBeVisible();
    await expect(main(page).getByLabel(name, { exact: true })).toHaveClass(/\binput\b/);
  }
  const [from, to] = [await top(main(page).getByLabel('From', { exact: true })), await top(main(page).getByLabel('To', { exact: true }))];
  expect(from).toBe(to);

  await expect(main(page).getByText('Page 1 of 3, 43 payouts')).toBeVisible();
  await expect(main(page).getByText(/in all/)).toHaveCount(0);
  await main(page).getByRole('button', { name: 'Next' }).click();
  await expect(main(page).getByText('Page 2 of 3, 43 payouts')).toBeVisible();
  expect(asked.filter(({ path }) => path.endsWith('/my-history')).length).toBeGreaterThan(1);
});

test('each payout that ended has one date, and it says what it is', async ({ page }) => {
  const rows: [object, string, RegExp][] = [
    [payout(1, 'confirmed', { sent_at: '2026-12-22T12:00:00', confirmed_at: '2026-12-23T12:00:00', payment_code: 'PAY-7K3MQW9X' }), 'By 1', /^\+1,001g\s*from By 1\s*PAY-7K3MQW9X\s*Confirmed Dec 23, 2026$/],
    [payout(2, 'expired'), 'By 2', /^1,002g\s*from By 2\s*Expired\s*Dec 21, 2026$/], [payout(3, 'cancelled'), 'By 3', /^1,003g\s*from By 3\s*Cancelled\s*Started Dec 20, 2026$/],
  ];
  await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-history': { payments: rows.map(([one]) => one), total: 3 } } });

  for (const [, by, date] of rows) {
    const line = main(page).getByRole('listitem').filter({ hasText: by });
    await expect(line).toHaveText(date);  // and each word once
    expect((await line.innerText()).match(/\w{3} \d{1,2}, 2026/g)).toHaveLength(1);
  }
});

// ---------------------------------------------------------------------------------------------- Performance

const PERFORMANCE = {
  '/orders/my-performance': { total_completions: 47, average_rating: 4.7, review_count: 23, avg_response_time_minutes: 3.2, acceptance_rate: 1 },
  '/orders/my-performance/trends': {
    data: [{ period: '2026-12-14', completions: 5, avg_rating: 4.6, avg_response_time_minutes: 3.5, earnings: 12000 }, { period: '2026-12-21', completions: 8, avg_rating: 4.8, avg_response_time_minutes: 2.9, earnings: 18500 }],
    comparison: { completions_delta: null, rating_delta: null, response_time_delta: null, earnings_delta: null }, start_date: '2026-10-07', end_date: '2026-12-30', granularity: 'week',
  },
  '/orders/my-performance/places': { completions: { place: 3, of: 4 }, rating: null, response_time: { place: 2, of: 2 }, acceptance_rate: { place: 1, of: 4 } },
};

test('the place of a booster is said, and not a percentage of the others', async ({ page }) => {
  await asBooster(page, '/booster/performance?tab=trends', { answers: PERFORMANCE });
  const card = main(page).getByRole('region', { name: 'Your Rankings' });

  await expect(card.getByRole('listitem')).toHaveText([/^Completed Orders\s*3rd of 4$/, /^Average Rating\s*—$/, /^Response Time\s*2nd of 2$/, /^Acceptance Rate\s*1st of 4$/]);
  await expect(main(page).getByText(/Top \d+%|Completion Rate|Total Completions/)).toHaveCount(0);
  await expect(main(page).getByRole('heading', { name: 'Completed Orders' })).toBeVisible();
});

test('the axis of the response time begins at zero', async ({ page }) => {
  await asBooster(page, '/booster/performance?tab=trends', { answers: PERFORMANCE });
  const axis = main(page).locator('.recharts-yAxis-tick-labels').filter({ hasText: 'min' });

  await expect(axis.getByText('0', { exact: true })).toBeVisible();
  await expect(axis.getByText(/under/)).toHaveCount(0);
});

test('Performance has the numbers, and the orders are in My Orders', async ({ page }) => {
  await asBooster(page, '/booster/performance', { answers: PERFORMANCE });

  await expect(figure(page, 'Completed Orders')).toHaveText('Completed Orders47');
  await expect(figure(page, 'Average Rating')).toHaveText('Average Rating4.723 reviews');
  await expect(figure(page, 'Response Time')).toHaveText('Response Time~3 minto answer an order');
  await expect(figure(page, 'Acceptance Rate')).toHaveText('Acceptance Rate100%of the orders offered to you');
  await expect(main(page).getByText(/Recent Completions|no review/)).toHaveCount(0);
});

for (const [size, viewport] of [['a tablet', TABLET], ['a laptop', LAPTOP]] as const) {
  test(`the figures of a row begin at the same height, also when only some have a line under them, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    for (const [path, names] of [['/booster/performance', ['Completed Orders', 'Average Rating']], ['/booster/earnings', ['Not paid yet', 'Paid']]] as const) {
      await asBooster(page, path, { answers: { ...PERFORMANCE, ...EARNED } });
      await expect(figure(page, names[0])).toHaveText(/\d/);
      const [one, other] = await Promise.all(names.map((name) => top(main(page).getByText(name, { exact: true }))));
      expect(one, path).toBe(other);
    }
  });
}

test('the two parts of Performance are tabs, and what they open is in the address', async ({ page }) => {
  await asBooster(page, '/booster/performance', { answers: PERFORMANCE });
  const tabs = main(page).getByRole('tablist').getByRole('tab');
  await expect(tabs).toHaveText(['Overview', 'Trends']);
  await expect(tabs.first()).toHaveAttribute('aria-selected', 'true');

  await tabs.last().click();

  await expect(page).toHaveURL(/tab=trends/);
  await expect(main(page).getByRole('tabpanel', { name: 'Trends' }).getByRole('heading', { level: 2 })).toHaveText(['Completed Orders', 'Average Rating', 'Response Time', 'Earnings', 'Your Rankings']);
  for (const name of ['From', 'To']) await expect(main(page).locator('label').filter({ hasText: new RegExp(`^${name}$`) })).toBeVisible();
});

test('the charts say a week and a month as people do', async ({ page }) => {
  await asBooster(page, '/booster/performance?tab=trends', { answers: PERFORMANCE });
  const chart = main(page).locator('.recharts-wrapper').first(), axis = chart.locator('.recharts-xAxis-tick-labels');
  await expect(axis).toContainText('Dec 14');
  await expect(main(page).getByText(/\d{4}-\d{2}-\d{2}/)).toHaveCount(0);
  await page.waitForTimeout(600);
  await chart.hover({ position: { x: 90, y: 100 } });
  await expect(chart).toContainText('Week of Dec 14, 2026');

  await asBooster(page, '/booster/performance?tab=trends&granularity=month', { answers: { ...PERFORMANCE, '/orders/my-performance/trends': {
    ...PERFORMANCE['/orders/my-performance/trends'], granularity: 'month', data: [{ period: '2025-11-01', completions: 5, avg_rating: 4.6, avg_response_time_minutes: 3.5, earnings: 12000 }, { period: '2025-12-01', completions: 8, avg_rating: 4.8, avg_response_time_minutes: 2.9, earnings: 18500 }],
  } } });
  await expect(axis).toContainText('December 2025');
});

test('a place is written as it is said', () => {
  expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111, 1002].map(ordinal)).toEqual(
    ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '22nd', '23rd', '101st', '111th', '1,002nd'],
  );
});

// ---------------------------------------------------------------------------------- on a narrow screen

const MANY: Said = {
  waiting: [waiting(1)], playing: [order(2, 'in_progress')], completed: Array.from({ length: 12 }, (_, n) => job(90 - n, { service_name: SERVICE })),
  answers: { '/orders/o-2/tracking': { current_step: 'preparing', step_updated_at: AT }, '/orders/o-2/screenshots': [] },
};
const scrolled = (page: Page) => main(page).evaluate((element) => element.scrollTop);

for (const [size, viewport] of [['a phone', PHONE], ['a tablet', TABLET]] as const) {
  test(`on ${size} an order opens in the place of the list, and going back finds the list where it was`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await asBooster(page, '/booster/orders', MANY);
    const last = row(page, 81);
    await last.scrollIntoViewIfNeeded();
    const before = await scrolled(page);
    expect(before).toBeGreaterThan(100);

    for (const goBack of [() => main(page).getByRole('button', { name: 'My Orders' }).click(), () => page.goBack()]) {
      await last.click();
      await isOnTheScreen(detail(page, 81));
      await isOnTheScreen(main(page).getByRole('button', { name: 'My Orders' }));
      await expect(last).toBeHidden();

      await goBack();
      await expect(detail(page, 81)).toHaveCount(0);
      await expect(page).toHaveURL('/booster/orders');
      await expect(last).toBeFocused();
      expect(Math.abs(await scrolled(page) - before)).toBeLessThan(3);
    }
  });
}

test('the three lists of orders open in the same way, also with the keyboard', async ({ page }) => {
  await page.setViewportSize(PHONE);
  for (const [path, n, back] of [['/booster/queue', 1, 'Available Orders'], ['/booster/queue', 3, 'Available Orders'], ['/booster/orders', 5, 'My Orders']] as const) {
    await asBooster(page, path, { rolling: [rolling(1)], next: [next(3)], waiting: [waiting(5)] });
    await row(page, n).focus();
    await page.keyboard.press('Enter');
    await isOnTheScreen(detail(page, n));
    await expect(main(page).getByRole('region', { name: `Order WOW-000${n}` })).toBeFocused();

    await page.keyboard.press('Shift+Tab');
    await expect(main(page).getByRole('button', { name: back })).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(row(page, n)).toBeFocused();
  }
});

test('an order that ends while it is open on a phone leaves the list there', async ({ page }) => {
  await page.setViewportSize(PHONE);
  const said: Said = { rolling: [rolling(1), rolling(2)] };
  const { tells } = await asBooster(page, '/booster/queue', said);
  await row(page, 1).click();
  await expect(row(page, 2)).toBeHidden();

  said.rolling = [rolling(2)];
  await tells('order_update', { order_id: 'o-1', order_number: 'WOW-0001', status: 'confirmed' });

  await expect(row(page, 2)).toBeVisible();
  await expect(page).toHaveURL('/booster/queue');
});

test('on a laptop the list and the order are side by side, and going back leaves the page', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await asBooster(page, '/booster/earnings', MANY);
  await inMenu(page, 'My Orders').click();
  await row(page, 1).click();
  await row(page, 81).scrollIntoViewIfNeeded();
  await row(page, 81).click();

  await isOnTheScreen(detail(page, 81));  // it opened at the top of the page, over what somebody could see
  await isOnTheScreen(row(page, 81));
  await expect(main(page).getByRole('button', { name: 'My Orders' })).toBeHidden();
  await page.goBack();
  await expect(page).toHaveURL('/booster/earnings');
});

test('each page begins at the same place under its title, and one with a long list is no longer than the screen', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  const under = async () => {
    const title = (await main(page).getByRole('heading', { level: 1 }).boundingBox())!;
    return Math.round(await top(main(page).locator('.card').first()) - title.y - title.height);
  };
  for (const path of ['/booster/queue', '/booster/orders', '/booster/earnings']) {
    await asBooster(page, path, { ...MANY, next: Array.from({ length: 12 }, (_, n) => next(20 + n)), answers: {
      ...MANY.answers, '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT })], confirmed: [], total_earned: 0 },
    } });
    await expect(path === '/booster/queue' ? row(page, 31) : path === '/booster/orders' ? row(page, 81) : main(page).getByRole('region', { name: 'Active Payouts' })).toBeVisible();
    expect(await under(), path).toBe(24);
    if (path !== '/booster/earnings') expect(await main(page).evaluate((element) => element.scrollHeight - element.clientHeight), path).toBe(0);
  }
});

test('an order that is open is still open when the page is loaded again', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await asBooster(page, '/booster/orders', MANY);
  await row(page, 1).click();
  await expect(detail(page, 1)).toBeVisible();

  await page.reload();

  await expect(detail(page, 1)).toBeVisible();
  await main(page).getByRole('button', { name: 'My Orders' }).click();
  await expect(row(page, 1)).toBeVisible();
});

for (const [size, viewport] of [['a phone', PHONE], ['a tablet', TABLET], ['a laptop', LAPTOP]] as const) for (const [name, path, opens] of [
  ['available', '/booster/queue'], ['roll', '/booster/queue', 1], ['next', '/booster/queue', 3], ['mine', '/booster/orders'], ['waiting', '/booster/orders', 5], ['playing', '/booster/orders', 2], ['earnings', '/booster/earnings'],
  ['performance', '/booster/performance'], ['trends', '/booster/performance?tab=trends'],
] as const) {
  test(`nothing of the panel goes over the edge on ${size}: ${name}`, async ({ page }, info) => {
    await page.setViewportSize(viewport);
    const long = { service_name: SERVICE.repeat(2), character_name: LONG, character_realm: 'Aggra (Português)', total_gold: 123_456_789_012, my_payout: 123_456_789_012, payout_gold: 123_456_789_012, payout_amount: 123_456_789_012, required_boosters: 4, notes: `Look at https://example.test/${'a'.repeat(150)}` };
    const said: Said = {
      ...MANY, playing: [order(2, 'in_progress', { ...long, required_boosters: 1 })], rolling: [rolling(1, long)], next: [next(3, { ...long, required_roles: { tank: 1, healer: 1, mdps: 1, rdps: 1 }, free_roles: { tank: 1, healer: 1, mdps: 1, rdps: 1 } }), next(4)],
      waiting: [waiting(5, { ...long, invitation_id: 'p-1', invitation_role: 'rdps', invited_by: LONG.repeat(2) })], completed: [job(6, { ...long, gold_amount: 123_456_789_012, rating: 5, status: 'pending' }), job(7)],
      answers: {
        ...MANY.answers, ...PERFORMANCE, '/orders/my-earnings': { pending_earnings: 1_100_000, on_its_way: 40_000, confirmed_earnings: 12_250_000, lifetime_earnings: 13_350_000 }, '/orders/recommended': [{ ...next(3, long), match_score: 90, reasons: ['You do these often'] }],
        '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT, amount: 123_456_789_012, admin_name: LONG.repeat(2) })], confirmed: [], total_earned: 0 },
        '/booster-payments/my-history': { payments: [payout(2, 'confirmed', { confirmed_at: AT, amount: 123_456_789_012, admin_name: LONG.repeat(2), payment_code: 'PAY-7K3MQW9X' })], total: 1 },
      },
    };
    await asBooster(page, path, said);
    if (opens) {
      if (name === 'next') await expect(row(page, opens)).toContainText('You do these often');  // the two lists come one by one
      await row(page, opens).last().click();
      await isOnTheScreen(detail(page, opens));
    }
    await page.waitForTimeout(600);  // the charts and what comes in slowly
    expect(await fitsTheScreen(page)).toBe(true);
    if (name === 'earnings') {  // a number that breaks reads as two
      for (const says of ['1,100,000g', '12,250,000g', '13,350,000g']) expect((await main(page).getByText(says, { exact: true }).boundingBox())!.height, says).toBeLessThan(35);
    }
    // Nor over its own card: main cuts what does not fit, and the page does not grow
    expect(await main(page).evaluate((element) => [...element.querySelectorAll('.card *, .card')].filter((one) => {
      const box = one.getBoundingClientRect(), edge = element.getBoundingClientRect();
      return box.width > 0 && one.closest('svg') === null && (box.right > edge.right + 1 || box.left < edge.left - 1);
    }).map((one) => `${one.tagName} ${one.className} ${one.textContent?.slice(0, 40)}`))).toEqual([]);
    // A word that is too long goes over it without making its box wider
    expect(await main(page).locator('.card').evaluateAll((cards) => cards.filter((one) => one.scrollWidth > one.clientWidth + 1).map((one) => one.textContent?.slice(0, 40)))).toEqual([]);
    await info.attach(`${name}-${viewport.width}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
  });
}

test('on a phone the button that confirms a code is under it, and the dates and the tabs of Performance are whole', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT })], confirmed: [], total_earned: 0 } } });
  const code = page.getByPlaceholder(/^e\.g\., PAY-/), confirm = main(page).getByRole('button', { name: 'Confirm Payout' });
  await confirm.scrollIntoViewIfNeeded();
  await isOnTheScreen(confirm);
  expect(await top(confirm)).toBeGreaterThanOrEqual(await top(code) + (await code.boundingBox())!.height);

  await asBooster(page, '/booster/performance?tab=trends', { answers: PERFORMANCE });
  await expect(page.locator('input[type="date"]')).toHaveCount(2);
  for (const tab of await page.getByRole('tab').all()) expect((await tab.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  for (const what of [...await page.locator('input[type="date"]').all(), page.getByRole('tab', { name: 'Overview' }), page.getByRole('tab', { name: 'Trends' })]) {
    await isOnTheScreen(what);
    const box = (await what.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(PHONE.width - 24);
    expect(await what.evaluate((element) => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
  }
});
