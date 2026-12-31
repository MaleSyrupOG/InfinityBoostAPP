import { expect, test, type Locator, type Page } from '@playwright/test';
import { ordinal } from '../src/utils/format';
import { SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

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
  id: `o-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, status, service_name: 'Mythic+ 10', total_gold: 100_000, needs_price: false, paid_with_balance: false, my_payout: 65_000,
  character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', created_at: AT, updated_at: AT, completed_at: null, notes: null, booster_id: BOOSTER.id,
  required_boosters: 1, assembly_status: null, role_template_override: null, roll_ends_at: null, roll_count: 0, order_boosters: [], ...more,
});
const rolling = (n: number, more: object = {}) => order(n, 'rolling', { booster_id: null, roll_ends_at: inMinutes(4), ...more });
const next = (n: number, more: object = {}) => ({
  ...order(n, 'confirmed'), payout_gold: 65_000, service_category: 'mythic_plus', estimated_minutes: 30, selected_options: null, required_roles: null, filled_roles: null, ...more,
});
const waiting = (n: number, more: object = {}) => ({
  ...order(n, 'confirmed'), character_class: 'mage', payout_amount: 65_000, service_category: 'mythic_plus', estimated_minutes: 30, invitation_expires_at: inMinutes(25), ...more,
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
/** A confirmed order as the list of the API has it, with the place of the booster in it: whoever won it is there before they answer. */
const theirs = (n: number, status: 'invited' | 'accepted') => order(n, 'confirmed', { order_boosters: [{ id: `p-${n}`, booster_id: BOOSTER.id, role: 'lead', status, booster_discord_username: BOOSTER.discord_username }] });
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
  for (const name of ['Open for roll', 'Coming next']) await expect(group(page, name)).toHaveCount(0);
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

test('it says how many are completed really, and Show more brings the rest', async ({ page }) => {
  const { asked } = await asBooster(page, '/booster/orders', { completed: Array.from({ length: 23 }, (_, n) => job(100 - n)) });
  const completed = group(page, 'Completed');

  await expect(completed).toContainText('Completed (23)');
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(10);
  await completed.getByRole('button', { name: 'Show more' }).click();
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(20);
  await completed.getByRole('button', { name: 'Show more' }).click();
  await expect(completed.getByRole('button', { name: /WOW-/ })).toHaveCount(23);
  await expect(completed.getByRole('button', { name: 'Show more' })).toHaveCount(0);

  await row(page, 78).click();
  await expect(detail(page, 78)).toBeVisible();
  expect(asked.filter(({ path }) => path === '/orders/o-78')).not.toHaveLength(0);  // the whole order is read when somebody opens it
});

const showMore = (page: Page) => group(page, 'Completed').getByRole('button', { name: 'Show more' });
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

// ------------------------------------------------------------------------------------------------- Earnings

const payout = (n: number, status: string, more: object = {}) => ({
  id: `p-${n}`, amount: 1000 + n, status, admin_name: `By ${n}`, payment_code: null, created_at: '2026-12-20T12:00:00', sent_at: null, confirmed_at: null, expires_at: '2026-12-21T12:00:00', is_expired: false, ...more,
});
const EARNED = { '/orders/my-earnings': { pending_earnings: 100_000, on_its_way: 40_000, confirmed_earnings: 250_000, lifetime_earnings: 350_000 } };
const figure = (page: Page, name: string) => main(page).getByText(name, { exact: true }).locator('..');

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

  await expect(figure(page, 'Not paid yet')).toHaveText('100,000gNot paid yet40,000g of it is on its way');
  await expect(figure(page, 'Paid')).toHaveText('250,000gPaid');
  await expect(figure(page, 'Total')).toHaveText('350,000gTotal');
  await expect(main(page).getByText(/^[\d,]+g$/).filter({ hasText: /^(100|250|350),000g$/ })).toHaveCount(3);  // there was another row of them
  await expect(waits.getByText('1,001g')).toHaveCount(1);
  await expect(main(page).getByText('WOW-', { exact: false })).toHaveCount(0);  // the orders are in My Orders
});

test('without a payout that waits for its code there is nowhere to write one', async ({ page }) => {
  for (const pending of [[], [payout(1, 'pending')], [payout(1, 'expired', { sent_at: '2026-12-22T12:00:00' })]]) {
    await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-payments': { pending, confirmed: [], total_earned: 0 } } });
    await expect(figure(page, 'Total')).toBeVisible();
    await expect(main(page).getByRole('region', { name: 'Active Payouts' })).toHaveCount(pending.length);
    await expect(main(page).getByRole('button', { name: 'Confirm', exact: true })).toHaveCount(0);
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
  await main(page).getByRole('button', { name: 'Confirm', exact: true }).click();

  await expect(main(page).getByText('Payout of 1,001g confirmed!')).toBeVisible();
  await expect(main(page).getByText('Awaiting Confirmation')).toHaveCount(0);
  await expect(main(page).getByRole('button', { name: 'Confirm', exact: true })).toHaveCount(0);
  expect(asked.find(({ path }) => path.endsWith('/confirm'))?.body).toEqual({ payment_code: 'PAY-7K3MQW9X' });
});

test('each payout that ended has one date, and it says what it is', async ({ page }) => {
  const rows: [object, string, RegExp][] = [
    [payout(1, 'confirmed', { sent_at: '2026-12-22T12:00:00', confirmed_at: '2026-12-23T12:00:00', payment_code: 'PAY-7K3MQW9X' }), 'By 1', /Confirmed Dec 23, 2026/],
    [payout(2, 'expired'), 'By 2', /Expired Dec 21, 2026/], [payout(3, 'cancelled'), 'By 3', /Opened Dec 20, 2026/],
  ];
  await asBooster(page, '/booster/earnings', { answers: { ...EARNED, '/booster-payments/my-history': { payments: rows.map(([one]) => one), total: 3 } } });

  for (const [, by, date] of rows) {
    const line = main(page).getByRole('listitem').filter({ hasText: by });
    await expect(line).toContainText(date);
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

  await expect(card.getByRole('listitem')).toHaveText([/^Completed Orders\s*3rd of 4$/, /^Average Rating\s*N\/A$/, /^Response Time\s*2nd of 2$/, /^Acceptance Rate\s*1st of 4$/]);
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

  await expect(main(page).getByText('Completed Orders').locator('..')).toHaveText('47Completed Orders');
  await expect(main(page).getByText(/Recent Completions|no review/)).toHaveCount(0);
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
      ...MANY, playing: [order(2, 'in_progress', { ...long, required_boosters: 1 })], rolling: [rolling(1, long)], next: [next(3, { ...long, required_roles: { tank: 1, healer: 1, mdps: 1, rdps: 1 }, filled_roles: {} }), next(4)],
      waiting: [waiting(5, { ...long, invitation_id: 'p-1', invitation_role: 'rdps', invited_by: LONG.repeat(2) })], completed: [job(6, { ...long, gold_amount: 123_456_789_012, rating: 5, status: 'pending' }), job(7)],
      answers: {
        ...MANY.answers, ...PERFORMANCE, ...EARNED, '/orders/recommended': [{ ...next(3, long), match_score: 90, reasons: ['You do these often'] }],
        '/booster-payments/my-payments': { pending: [payout(1, 'awaiting_confirmation', { sent_at: AT, amount: 123_456_789_012, admin_name: LONG.repeat(2) })], confirmed: [], total_earned: 0 },
        '/booster-payments/my-history': { payments: [payout(2, 'confirmed', { confirmed_at: AT, amount: 123_456_789_012, admin_name: LONG.repeat(2), payment_code: 'PAY-7K3MQW9X' })], total: 1 },
      },
    };
    await asBooster(page, path, said);
    if (opens) {
      if (name === 'next') await expect(row(page, opens)).toHaveCount(2);  // a recommended one is there twice, and the two lists come one by one
      await row(page, opens).last().click();
      await isOnTheScreen(detail(page, opens));
    }
    await page.waitForTimeout(600);  // the charts and what comes in slowly
    expect(await fitsTheScreen(page)).toBe(true);
    if (name === 'earnings') {  // a number that breaks reads as two
      for (const says of ['100,000g', '250,000g', '350,000g']) expect((await main(page).getByText(says, { exact: true }).boundingBox())!.height, says).toBeLessThan(45);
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
  const code = page.getByPlaceholder(/^e\.g\., PAY-/), confirm = main(page).getByRole('button', { name: 'Confirm', exact: true });
  await confirm.scrollIntoViewIfNeeded();
  await isOnTheScreen(confirm);
  expect(await top(confirm)).toBeGreaterThanOrEqual(await top(code) + (await code.boundingBox())!.height);

  await asBooster(page, '/booster/performance?tab=trends', { answers: PERFORMANCE });
  const card = (await page.locator('.card').first().boundingBox())!;
  for (const what of [...await page.locator('input[type="date"]').all(), page.getByRole('button', { name: 'Overview' }), page.getByRole('button', { name: 'Trends' })]) {
    await isOnTheScreen(what);
    const box = (await what.boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(card.x + card.width - 24);
    expect(await what.evaluate((element) => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
  }
});
