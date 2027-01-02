import { expect, test, type Page, type Route, type WebSocketRoute } from '@playwright/test';
import { ADMIN, manyOfEach } from './panel-lists-data';
import { open } from './shop';

/**
 * Live updates: every change on the platform reaches every connected booster, advertiser and
 * admin. Each message must show quickly, and a burst of them must not turn into a burst of
 * requests: the API allows 300 per minute and address.
 */

const BOOSTER = {
  id: 'booster-1', discord_id: '900000000000000002', discord_username: 'Live Booster',
  role: 'booster', roles: ['customer', 'booster'], avatar: null, is_banned: false,
};

const update = (n: number) => JSON.stringify({
  type: 'order_update', data: { order_id: `order-${n}`, order_number: `WOW-${n}` },
});

async function openMyOrders(page: Page) {
  const requests: { at: number; url: string }[] = [];
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-booster-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route: Route) => {
    const url = new URL(route.request().url());
    const booster_list = url.pathname === '/orders/' && url.searchParams.get('status') === 'confirmed';
    if (booster_list) requests.push({ at: Date.now(), url: url.href });
    const body = url.pathname === '/auth/me' ? BOOSTER
      : url.pathname === '/orders/' ? { orders: [], total: 0, page: 1, page_size: 20 }
      : url.pathname === '/orders/my-completed' ? { jobs: [], total: 0, page: 1, page_size: 10 }
        : [];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await page.goto('/booster/orders');
  await expect.poll(() => requests.length).toBeGreaterThan(0);
  await expect.poll(() => socket !== undefined).toBe(true);
  // Let the first load settle, so that what follows is only what the messages cause.
  await page.waitForTimeout(1000);
  requests.length = 0;
  return { requests, send: (message: string) => socket!.send(message) };
}

test.describe('Live updates', () => {
  test('a message refreshes the lists at once', async ({ page }) => {
    const { requests, send } = await openMyOrders(page);

    const sent = Date.now();
    send(update(1));

    await expect.poll(() => requests.length, { intervals: [50] }).toBeGreaterThan(0);
    expect(requests[0].at - sent).toBeLessThan(1000);
  });

  test('a burst of messages is refreshed in groups, and the last one is not lost', async ({ page }) => {
    const { requests, send } = await openMyOrders(page);

    for (let n = 1; n <= 12; n++) {
      send(update(n));
      await page.waitForTimeout(80);
    }
    const last = Date.now();
    await page.waitForTimeout(2600);

    // One refresh at the start and one with everything that came after it.
    expect(requests.length).toBeLessThanOrEqual(3);
    expect(requests.filter((r) => r.at >= last - 80).length).toBeGreaterThan(0);
  });
});

/**
 * What changes for everybody reaches every open page at the same moment. The API says in it which lists can have changed, and a page asks for those and
 * for no others, each page a moment later than the one beside it. What is of whoever looks goes at once, with everything that it had. The clock of
 * these pages moves when a test says it, once they are in.
 */
const person = (role: string, more: object = {}) => ({
  id: 'me', discord_id: '1', discord_username: 'Bruna', discord_avatar: null, role, roles: ['customer', role], is_guild_member: true, has_seen_walkthrough: true,
  said_specialties: ['mythic_plus'], ...more,
});
const AT = '2026-12-26T18:30:00';
const roll = (n: number, more: object = {}) => ({
  id: `o-${n}`, order_number: `WOW-000${n}`, status: 'rolling', service_name: 'Mythic+ 10', service_category: 'mythic_plus', total_gold: 100_000, my_payout: 65_000,
  character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', created_at: AT, updated_at: AT, booster_id: null, required_boosters: 1,
  role_template_override: null, roll_ends_at: new Date(Date.now() + 3_600_000).toISOString(), roll_count: 2, order_boosters: [], ...more,
});
const NONE = { orders: [], total: 0, page: 1, page_size: 20 };
const OF_A_BOOSTER = {
  '/orders/rolling/active': [], '/orders/queue': [], '/orders/assigned': [], '/orders/recommended': [], '/booster/raids': [], 'GET /orders/': NONE,
  '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 }, '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 },
  '/booster-payments/my-payments': { pending: [], confirmed: [], total_earned: 0 }, '/booster-payments/my-history': { payments: [], total: 0 },
  '/orders/o-1/rolls': [], '/orders/o-2/rolls': [],
};
const OF_AN_ADVERTISER = {
  '/advertiser/orders': NONE, '/advertiser/earnings': { total_earnings: 0, paid: 0, unpaid: 0, owes: 0 }, '/advertiser-payments/my-payments': { pending: [], confirmed: [], total_earned: 0 },
};
type Answers = NonNullable<NonNullable<Parameters<typeof open>[2]>['answers']>;

/** `luck`: how much of each wait that is left to chance this page gets, from none to all of it. `isLive`: if the server takes its live connection. If
 *  not, `takes` does it later. */
async function watch(page: Page, role: 'booster' | 'advertiser' | 'admin', path: string, { answers = {}, luck = 0.999999, isLive = true }: {
  answers?: Answers; luck?: number; isLive?: boolean;
} = {}) {
  const asked: string[] = [];
  let socket: WebSocketRoute | undefined;
  await page.clock.install();
  await page.addInitScript((luck) => { Math.random = () => luck; }, luck);
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.origin === 'http://localhost:8000' && request.method() === 'GET') asked.push(url.pathname + decodeURIComponent(url.search));
  });
  await open(page, path, {
    user: role === 'admin' ? ADMIN : person(role),
    answers: { ...(role === 'booster' ? OF_A_BOOSTER : role === 'advertiser' ? OF_AN_ADVERTISER : manyOfEach().answers), ...answers },
    before: () => page.routeWebSocket('**/ws/orders', (ws) => {
      ws.onMessage(() => {
        if (isLive) ws.send(JSON.stringify({ type: 'connected' }));
        socket = ws;
      });
    }),
  });
  await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
  await expect.poll(() => socket !== undefined).toBe(true);
  await page.waitForLoadState('networkidle');
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  await page.waitForTimeout(100);
  const first = asked.splice(0);
  /** So long by the clock of the page, in steps in which the API answers. */
  const wait = async (ms: number, step = 500) => {
    for (let left = ms; left > 0; left -= step) {
      await page.clock.runFor(Math.min(left, step));
      await page.waitForTimeout(15);
    }
    await page.waitForTimeout(50);
  };
  // What it read before the server took it is asked again soon, in half a minute at most, and each test begins after that
  for (let times = isLive ? 3 : 0; times > 0; times--) {
    await page.clock.fastForward(10_000);
    await page.waitForTimeout(50);
  }
  asked.length = 0;
  return {
    /** What it asked for to open. */
    first,
    asked,
    /** What it asked for since the last time, each thing as many times as it did. */
    now: () => asked.splice(0).sort(),
    tells: async (type: string, data: object) => {
      socket!.send(JSON.stringify({ type, data }));
      await page.waitForTimeout(50);  // on its way to the page
    },
    lose: () => socket!.close({ code: 1001 }),
    takes: async () => {
      socket!.send(JSON.stringify({ type: 'connected' }));
      await page.waitForTimeout(50);
    },
    wait,
  };
}

const OTHER = { order_id: 'o-9', order_number: 'WOW-0009', status: 'completed' };
const QUEUE = '/orders/queue', ROLLS = '/orders/rolling/active', WAITING = '/orders/assigned';
const THEIRS = ['/orders/?status=confirmed&booster_orders=true&page_size=100', '/orders/?status=in_progress&booster_orders=true&page_size=100', '/orders/my-completed?page=1&page_size=10'];
const look = (page: Page, state: 'hidden' | 'visible') => page.evaluate((visibility) => {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
  document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
}, state);
/** Moves inside the app, as its links do. */
const go = (page: Page, path: string) => page.evaluate((path) => {
  history.pushState({}, '', path);
  dispatchEvent(new PopStateEvent('popstate'));
}, path);

test.describe('What changed for everybody', () => {
  for (const [lists, reads] of [
    [[], []], [['queue'], [QUEUE]], [['queue', 'rolls'], [QUEUE, ROLLS]], [['owed'], []], [['a word of tomorrow'], []],
  ] as const) {
    test(`an order of somebody else that can have changed ${lists.join(' and ') || 'no list'} makes a booster ask for ${reads.length || 'nothing'}`, async ({ page }) => {
      const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
      await tells('order_update', { ...OTHER, lists });
      await wait(3000);
      expect(now()).toEqual([...reads]);
    });
  }

  test('an order of theirs makes them ask for everything at once, and so does one of an API that does not say what changed', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
    for (const more of [{ lists: [], yours: true }, {}]) {
      await tells('order_update', { ...OTHER, ...more });
      await wait(150);
      expect(now(), JSON.stringify(more)).toEqual([QUEUE, ROLLS, WAITING, ...THEIRS].sort());
      await wait(3000);
      expect(now()).toEqual([]);
    }
  });

  test('an advertiser asks for nothing when an order of somebody else changes, whatever it is, and for theirs when it is theirs', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'advertiser', '/advertiser/orders');
    await tells('order_update', { ...OTHER, lists: ['queue', 'rolls', 'owed'] });
    await wait(3000);
    expect(now()).toEqual([]);

    await tells('order_update', { ...OTHER, lists: ['owed'], yours: true });
    await wait(150);
    expect(now()).toEqual(['/advertiser-payments/my-payments', '/advertiser/earnings', expect.stringMatching('^/advertiser/orders')]);
  });

  for (const [path, lists, reads] of [
    ['/admin/payments/booster', ['queue'], []],
    ['/admin/payments/booster', ['owed'], ['/admin/booster-earnings?only=totals', '/admin/owed', '/booster-payments/queue']],
    ['/admin/payments/advertiser', ['queue'], ['/admin/hand-overs']],
    ['/admin/payments/advertiser', ['owed'], ['/admin/advertiser-earnings?only=totals', '/admin/hand-overs', '/admin/owed', '/advertiser-payments/open']],
  ] as const) {
    test(`${path}: the admins hear every order, and read what is owed only when it can have changed: ${lists}`, async ({ page }) => {
      const { now, tells, wait } = await watch(page, 'admin', path);
      await tells('order_update', { ...OTHER, lists });
      await wait(3000);
      expect(now()).toEqual([...reads, '/orders/?status=pending']);  // the number of their menu too
    });
  }

  test('the page of an order is read again when that one changes, and not with the others', async ({ page }) => {
    const mine = '/orders/00000000-0000-4000-8000-000000000001', id = mine.split('/')[2];
    const { now, tells, wait } = await watch(page, 'admin', `/admin/orders/${id}`);
    await tells('order_update', { ...OTHER, lists: [] });
    await wait(3000);
    expect(now()).toEqual(['/orders/?status=pending']);

    await tells('order_update', { ...OTHER, order_id: id, lists: [] });
    await wait(3000);
    expect(now()).toEqual([mine, `${mine}/history`, '/orders/?status=pending']);
  });

  test('somebody who rolls moves the roll that is on the screen at once, and the others only say how many there are', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/queue?order=WOW-0001', { answers: { '/orders/rolling/active': [roll(1), roll(2)] } });
    const row = (n: number) => page.getByRole('main').getByRole('button', { name: new RegExp(`WOW-000${n}`) });
    await expect(row(1)).toContainText('2 rolls');

    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 3 });
    await wait(150);
    expect(now()).toEqual(['/orders/o-1/rolls']);
    await expect(row(1)).toContainText('3 rolls');

    await tells('rolling_update', { order_id: 'o-2', order_number: 'WOW-0002', rolls: 7 });
    await tells('rolling_update', { order_id: 'o-2', order_number: 'WOW-0002', rolls: 6 });  // one that came later than the next one
    await wait(3000);
    await expect(row(2)).toContainText('7 rolls');
    await expect(row(1)).toContainText('3 rolls');
    expect(now()).toEqual([]);

    // Nobody waits for the roll of before to see this one
    await tells('rolling_update', { order_id: 'o-2', order_number: 'WOW-0002', rolls: 8 });
    await wait(150);
    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 4 });
    await wait(150);
    expect(now()).toEqual(['/orders/o-1/rolls']);
  });

  test('the first roll of a round brings its end near, and everybody reads it', async ({ page }) => {
    let list = [roll(1, { roll_count: 0 }), roll(2, { roll_count: 0 })];
    const { now, tells, wait } = await watch(page, 'booster', '/booster/queue?order=WOW-0001', { answers: { [ROLLS]: () => ({ json: list }) } });
    const row = (n: number) => page.getByRole('main').getByRole('button', { name: new RegExp(`WOW-000${n}`) });
    const ofTheOpenOne = page.getByRole('main').getByText(/^Time left: /).last();
    const endsSoon = async () => ({ roll_ends_at: await page.evaluate(() => new Date(Date.now() + 10_000).toISOString()) });
    for (const where of [row(1), row(2), ofTheOpenOne]) await expect(where).toContainText(/Time left: 59:/);

    list = [roll(1, { roll_count: 1, ...await endsSoon() }), list[1]];
    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 1, lists: ['rolls'] });
    await wait(150);
    expect(now()).toEqual(['/orders/o-1/rolls', ROLLS]);  // they look at it
    for (const where of [row(1), ofTheOpenOne]) await expect(where).toContainText(/Time left: 0:(09|10)/);

    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 2 });
    await wait(2100);
    expect(now()).toEqual(['/orders/o-1/rolls']);
    await expect(row(1)).toContainText('2 rolls');

    // Another one, of which the first notice did not arrive
    list = [list[0], roll(2, { roll_count: 2, ...await endsSoon() })];
    await tells('rolling_update', { order_id: 'o-2', order_number: 'WOW-0002', rolls: 2 });
    await wait(150);
    expect(now()).toEqual([]);
    await wait(2000);
    expect(now()).toEqual([ROLLS]);
    await expect(row(2)).toContainText(/Time left: 0:0[789]/);

    // A new round, and the page still has the rolls of the one before
    list = [roll(1, { roll_count: 1, ...await endsSoon() }), list[1]];
    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 1, lists: ['rolls'] });
    await wait(150);
    expect(now()).toEqual(['/orders/o-1/rolls', ROLLS]);
  });

  test('a list of rolls that was on its way when somebody rolled is asked for again', async ({ page }) => {
    let answers = () => {};
    const { now, tells, wait } = await watch(page, 'booster', '/booster/queue', { answers: { '/orders/rolling/active': [roll(1)] } });
    await page.route((url) => url.pathname === ROLLS, async (route) => {
      await new Promise<void>((resolve) => { answers = resolve; });
      await route.fallback();
    });
    await tells('order_update', { ...OTHER, lists: ['rolls'] });
    await wait(1600);
    expect(now()).toEqual([ROLLS]);

    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', rolls: 3 });
    answers();
    await wait(2100);
    expect(now()).toEqual([ROLLS]);
    answers();
  });

  test('a roll that opens or closes changes the two lists of a booster, and nothing of theirs', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001', lists: ['queue', 'rolls'] });
    await wait(3000);
    expect(now()).toEqual([QUEUE, ROLLS]);

    await tells('rolling_update', { order_id: 'o-1', order_number: 'WOW-0001' });  // an API of before
    await wait(150);
    expect(now()).toEqual([ROLLS, WAITING, ...THEIRS].sort());
  });

  test('a new order is in the list of the boosters once it is paid', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
    for (const [data, reads] of [[{ status: 'pending' }, []], [{ status: 'confirmed' }, [QUEUE]], [{ imported: 12 }, [QUEUE]]] as const) {
      await tells('new_order', data);
      await wait(3000);
      expect(now(), JSON.stringify(data)).toEqual([...reads]);
    }
  });

  test('a new order is in the number of the menu of the admins', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'admin', '/admin');
    await tells('new_order', { order_id: 'o-9', order_number: 'WOW-0009', status: 'pending' });
    await wait(3000);
    expect(now()).toEqual([expect.stringMatching('^/admin/stats'), '/orders/?status=pending']);
  });

  test('each page waits another moment, once for all that comes meanwhile, and then two seconds', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders', { luck: 0.5 });
    const changes = () => tells('order_update', { ...OTHER, lists: ['queue'] });
    await changes();
    await wait(600);
    await changes();
    await wait(100);
    expect(now()).toEqual([]);
    await wait(100);
    expect(now()).toEqual([QUEUE]);

    await changes();
    await wait(1900);
    expect(now()).toEqual([]);
    await wait(150);
    expect(now()).toEqual([QUEUE]);
  });

  test('what is theirs does not wait for what is of everybody, and what it has read is not read twice', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
    await tells('order_update', { ...OTHER, lists: ['queue'] });
    await wait(500);
    await tells('order_update', { ...OTHER, order_id: 'o-1', lists: [], yours: true });
    await wait(150);
    expect(now()).toEqual([QUEUE, ROLLS, WAITING, ...THEIRS].sort());
    await wait(3000);
    expect(now()).toEqual([]);
  });

  test('a page behind another tab asks for nothing until somebody looks at it, and then once', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'booster', '/booster/orders');
    await look(page, 'hidden');
    for (const more of [{ lists: ['queue'] }, { lists: ['queue', 'rolls'] }, { lists: [], yours: true }]) {
      await tells('order_update', { ...OTHER, ...more });
      await wait(3000);
    }
    await wait(60_000, 5000);
    expect(now()).toEqual([]);

    await look(page, 'visible');
    await wait(150);
    expect(now()).toEqual([QUEUE, ROLLS, WAITING, ...THEIRS].sort());
    await look(page, 'hidden');
    await look(page, 'visible');
    await wait(3000);
    expect(now()).toEqual([]);
  });

  test('an answer from before a page went behind another tab does not hide what changed meanwhile', async ({ page }) => {
    let rolls = 2, answers = () => {};
    const { now, tells, wait } = await watch(page, 'booster', '/booster/queue', { answers: { [ROLLS]: () => ({ json: [roll(1, { roll_count: rolls })] }) } });
    await page.route((url) => url.pathname === ROLLS, async (route) => {
      await new Promise<void>((resolve) => { answers = resolve; });
      await route.fallback();
    }, { times: 1 });
    await tells('order_update', { ...OTHER, lists: ['rolls'] });
    await wait(1600);
    expect(now()).toEqual([ROLLS]);  // a server that is slow has not answered it yet

    await look(page, 'hidden');
    await tells('order_update', { ...OTHER, lists: ['rolls'] });
    await wait(3000);
    expect(now()).toEqual([]);
    rolls = 5;
    await look(page, 'visible');
    await wait(150);
    expect(now()).toEqual([ROLLS]);
    rolls = 2;
    answers();
    await wait(150);
    await expect(page.getByRole('main').getByRole('button', { name: /WOW-0001/ })).toContainText('5 rolls');
  });

  test('a page that reads by itself when somebody looks at it does not read twice what it had waiting', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'admin', '/admin/payments/booster');
    await look(page, 'hidden');
    await tells('order_update', { ...OTHER, lists: ['owed'] });
    await wait(3000);
    expect(now()).toEqual([]);
    await look(page, 'visible');
    await wait(150);
    expect(now()).toEqual(['/admin/booster-earnings?only=totals', '/admin/owed', '/booster-payments/queue', '/orders/?status=pending']);
  });

  test('what waited its turn when somebody left the page is read by the next one', async ({ page }) => {
    const { now, tells, wait } = await watch(page, 'admin', '/admin');
    await tells('new_order', { order_id: 'o-9', order_number: 'WOW-0009', status: 'pending' });
    await go(page, '/privacy');  // the website, which has a live connection of its own
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(/Privacy/);
    await go(page, '/admin');
    await wait(300);
    expect(now()).toContain('/orders/?status=pending');  // it was read a moment ago, and it would be good for half a minute
  });

  test('after a connection that was lost each page waits another moment, up to five seconds', async ({ page }) => {
    const { now, lose, wait } = await watch(page, 'booster', '/booster/orders', { luck: 0.5 });
    await lose();
    await wait(1000);  // 0.75 s until it is there again
    await wait(1900);
    expect(now()).toEqual([]);
    await wait(1000);
    expect(now()).toEqual(expect.arrayContaining([QUEUE, ROLLS, WAITING, ...THEIRS]));
  });

  test('what a page read before the server took it is read again soon, once: nobody told it what changed meanwhile', async ({ page }) => {
    const { asked, now, takes, wait } = await watch(page, 'booster', '/booster/orders', { isLive: false });
    const times = () => now().filter((one) => one === WAITING).length;
    await takes();
    await wait(12_000, 1000);
    expect(times()).toBe(1);
    await wait(45_000, 1000);
    expect(times()).toBe(0);

    // The next page of the panel has heard everything since it opened
    for (const [path, reads] of [['/booster/earnings', '/orders/my-earnings'], ['/booster/orders', WAITING]]) {
      await go(page, path);
      await expect.poll(() => asked).toContain(reads);
    }
    now();
    await wait(12_000, 1000);
    expect(times()).toBe(0);
  });
});

/** What a page asks for by itself in a minute, once it is in. Nothing tells of the ones that have the same number in both. */
for (const [name, role, path, every] of [
  ['the orders that they can take', 'booster', '/booster/queue?order=WOW-0001', { [ROLLS]: [10, 60], [QUEUE]: [15, 60], '/orders/recommended': [30, 30], '/orders/o-1/rolls': [5, 15] }],
  ['their orders', 'booster', '/booster/orders', { [WAITING]: [10, 60], ...Object.fromEntries(THEIRS.map((one) => [one, [30, 60]])) }],
  ['what they earn', 'booster', '/booster/earnings', {
    '/orders/my-earnings': [10, 60], '/booster-payments/my-payments': [10, 60], '/booster-payments/my-history?page=1&page_size=20': [10, 60],
  }],
  ['their commissions', 'advertiser', '/advertiser/earnings', { '/advertiser-payments/my-payments': [10, 10] }],
  ['the first page of the admins', 'admin', '/admin', { '/admin/stats': [30, 60], '/orders/?status=pending': [10, 60], '/admin/booster-applications/stats': [10, 10] }],
  // A payout that another admin starts, sends or cancels is only told to that one and to its booster
  ['the payouts', 'admin', '/admin/payments/booster?tab=history', {
    '/admin/booster-earnings?only=totals': [10, 10], '/booster-payments/queue': [10, 10], '/booster-payments?page_size=50': [10, 10],
  }],
] as const) {
  for (const isLive of [true, false]) {
    test(`${name}: how often they ask by themselves ${isLive ? 'while the messages come' : 'without the live connection'}`, async ({ page }) => {
      const { now, wait } = await watch(page, role, path, { isLive, answers: role === 'booster' ? { [ROLLS]: [roll(1)] } : undefined });
      await wait(58_000, 1000);
      const asked = now(), times = (route: string) => asked.filter((one) => one.startsWith(route)).length;
      for (const [route, [alone, live]] of Object.entries(every as Record<string, readonly [number, number]>)) {
        // The first one is counted from when the page opened, a moment before
        expect([Math.floor(58 / (isLive ? live : alone)), Math.floor(60 / (isLive ? live : alone))], `${route} ${times(route)}`).toContain(times(route));
      }
    });
  }
}

test('Booster Payouts asks for the orders of the year only in By Order', async ({ page }) => {
  const { first, asked, now, tells, wait } = await watch(page, 'admin', '/admin/payments/booster');
  expect(first).toContain('/admin/booster-earnings?only=totals');
  expect(first).not.toContain('/admin/booster-earnings');

  await page.getByRole('tab', { name: 'By Order' }).click();
  await expect.poll(() => asked).toContain('/admin/booster-earnings');
  await wait(3000);
  now();
  await wait(50_000, 1000);
  const meanwhile = now(), times = (route: string) => meanwhile.filter((one) => one === route).length;
  expect(times('/admin/booster-earnings')).toBeLessThanOrEqual(1);
  expect(times('/admin/booster-earnings?only=totals')).toBeGreaterThanOrEqual(4);  // what is paid is said there
  await tells('payout_update', {});
  await wait(150);
  expect(now()).toEqual(expect.arrayContaining(['/admin/booster-earnings', '/admin/booster-earnings?only=totals']));

  await page.getByRole('tab', { name: 'By Booster' }).click();
  await wait(3000);
  now();
  await tells('payout_update', {});
  await wait(150);
  expect(now()).not.toContain('/admin/booster-earnings');
});
