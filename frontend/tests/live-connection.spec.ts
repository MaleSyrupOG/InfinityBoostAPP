import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';

/**
 * The live connection belongs to the page that is open and to whoever is signed in. One that
 * stays behind repeats every message and every refresh, and keeps receiving after a logout.
 */

const BOOSTER = {
  id: 'booster-1', discord_id: '900000000000000002', discord_username: 'Live Booster',
  role: 'booster', roles: ['customer', 'booster'], avatar: null, is_banned: false, is_guild_member: true,
};

async function mockApi(page: Page) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const body = pathname === '/auth/me' ? BOOSTER
      : pathname === '/auth/discord' ? { access_token: 'discord-token', refresh_token: 'discord-refresh', user: BOOSTER }
        : pathname === '/orders/' ? { orders: [], total: 0, page: 1, page_size: 20 }
          : [];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  // Keeps every live connection the page opens, to see how many are still in use.
  await page.addInitScript(() => {
    const opened: WebSocket[] = [];
    Object.assign(window, { opened });
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(target, args: [string]) {
        const socket = new target(...args);
        if (args[0].includes('/ws/orders')) opened.push(socket);
        return socket;
      },
    });
  });
}

const connections = (page: Page) => page.evaluate(() =>
  (window as unknown as { opened: WebSocket[] }).opened.filter((s) => s.readyState <= WebSocket.OPEN).length);

/** Moves inside the app, as its links do, without loading the page again. */
const go = (page: Page, path: string) => page.evaluate((path) => {
  history.pushState({}, '', path);
  dispatchEvent(new PopStateEvent('popstate'));
}, path);

test.describe('Live connection', () => {
  test('moving between sections leaves only one open', async ({ page }) => {
    await mockApi(page);
    await page.addInitScript(() => localStorage.setItem('token', 'fake-booster-jwt-token'));
    await page.goto('/booster/orders');
    await expect.poll(() => connections(page)).toBeGreaterThan(0);

    for (const path of ['/services', '/booster/orders', '/services', '/booster/orders']) {
      await go(page, path);
      await expect(page).toHaveURL(path);
      await page.waitForTimeout(300);
    }

    // One left behind would connect again a second after it was closed.
    await page.waitForTimeout(1500);
    expect(await connections(page)).toBe(1);
  });

  test('it opens when a session starts with Discord and closes when they sign out', async ({ page }) => {
    await mockApi(page);
    await page.goto('/');
    await page.evaluate(() => {
      localStorage.setItem('oauth_sign_ins', JSON.stringify([{ state: 'nonce', to: '/services', at: Date.now() }]));
    });
    await page.goto('/auth/callback?code=code&state=nonce');
    await expect(page).toHaveURL('/services');
    await expect.poll(() => connections(page)).toBe(1);

    await page.getByText(BOOSTER.discord_username).first().click();
    await page.getByRole('button', { name: 'Sign Out' }).first().click();
    await expect(page.getByText(BOOSTER.discord_username)).toHaveCount(0);

    await page.waitForTimeout(1500);
    expect(await connections(page)).toBe(0);
  });
});

/**
 * The dashboard of somebody, whose orders are only read again when the live connection says so. Its clock moves when a test says it, once
 * the page is in. `server.takes`: if it takes the pages that ask from now on. `refuses`: when it says no. `luck`: how much of the part of
 * its wait that is left to chance it gets, from none to all of it.
 */
async function openDashboard(page: Page, refuses: 'at once' | 'once it knows who it is', luck = 0.999999) {
  const server = { takes: true, asked: 0, reads: 0, socket: undefined as WebSocketRoute | undefined };
  await page.clock.install();
  await page.addInitScript((luck) => { Math.random = () => luck; }, luck);
  await mockApi(page);
  await page.routeWebSocket('**/ws/orders', (ws) => {
    server.asked += 1;
    if (!server.takes && refuses === 'at once') return void ws.close({ code: 1008 });
    ws.onMessage(() => {
      if (!server.takes) return void ws.close({ code: 1008 });
      server.socket = ws;
      ws.send(JSON.stringify({ type: 'connected' }));
    });
  });
  await page.route((url) => url.origin === 'http://localhost:8000' && url.pathname === '/orders/', async (route) => {
    server.reads += 1;
    await route.fulfill({ json: { orders: [], total: 0, page: 1, page_size: 25 } });
  });
  await page.route('http://localhost:8000/customer/**', (route) => route.fulfill({ status: 404, json: { detail: 'None yet' } }));  // no tier, no milestones
  await page.addInitScript(() => localStorage.setItem('token', 'fake-booster-jwt-token'));
  await page.goto('/dashboard');
  await expect.poll(() => server.socket !== undefined && server.reads > 0).toBe(true);
  await expect(page.getByRole('heading', { name: 'My Orders' })).toBeVisible();
  await page.waitForLoadState('networkidle');
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  return server;
}

/** The server closes the page, and has no room for it when it asks again. */
async function loseIt(page: Page, server: Awaited<ReturnType<typeof openDashboard>>) {
  server.takes = false;
  await server.socket!.close({ code: 1001 });
  Object.assign(server, { asked: 0, reads: 0, socket: undefined });
  await expect.poll(() => connections(page)).toBe(0);
}

/** This much after the last time that it was closed it asks once more, and not half a second before. */
async function asksAgainAfter(page: Page, server: { asked: number }, seconds: number) {
  const { asked } = server;
  await page.clock.fastForward(seconds * 1000 - 500);
  expect(server.asked).toBe(asked);
  // In short steps: what is left of the last one is a part of the next wait
  for (let step = 0; step < 6 && server.asked === asked; step++) {
    await page.clock.runFor(100);
    await page.waitForTimeout(20);
  }
  await expect.poll(() => server.asked).toBe(asked + 1);
}

test.describe('A page that the server does not take', () => {
  for (const refuses of ['at once', 'once it knows who it is'] as const) {
    test(`asks again later each time, up to a minute, and never gives up: refused ${refuses}`, async ({ page }) => {
      const server = await openDashboard(page, refuses);
      await loseIt(page, server);

      for (const seconds of [1, 2, 4, 8, 16, 32, ...Array(18).fill(60)]) {
        await asksAgainAfter(page, server, seconds);
        await expect.poll(() => connections(page)).toBe(0);  // refused again
      }
    });
  }

  test('does not come back at the same moment as the others: it can wait half as long', async ({ page }) => {
    const server = await openDashboard(page, 'at once', 0);
    await loseIt(page, server);

    for (const seconds of [0.5, 1, 2, 4, 8, 16, 30, 30]) {
      await asksAgainAfter(page, server, seconds);
      await expect.poll(() => connections(page)).toBe(0);
    }
  });

  test('reads its data once a minute, and not each time that it asks', async ({ page }) => {
    const server = await openDashboard(page, 'once it knows who it is');
    await loseIt(page, server);

    for (const seconds of [1, 2, 4, 8, 16]) {
      await asksAgainAfter(page, server, seconds);
      await expect.poll(() => connections(page)).toBe(0);
    }
    expect(server.reads).toBe(0);
    for (const minute of [1, 2, 3]) {
      await page.clock.fastForward(minute === 1 ? 30_000 : 60_000);
      await page.clock.runFor(200);  // the messages that come together are read together
      await expect.poll(() => server.reads).toBe(minute);
    }

    // In a tab that nobody looks at it waits until they do, and then it does not wait for the next minute.
    const look = (state: string) => page.evaluate((visibility) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }, state);
    await look('hidden');
    for (const _ of [1, 2, 3]) await page.clock.fastForward(60_000);
    await page.clock.runFor(200);
    expect(server.reads).toBe(3);
    await look('visible');
    await page.clock.runFor(200);
    await expect.poll(() => server.reads).toBe(4);

    // Back before a minute has gone by there is nothing to read.
    await look('hidden');
    await look('visible');
    await page.clock.runFor(3000);
    expect(server.reads).toBe(4);
  });

  test('reads what it missed once it is in, and starts from one second if it is lost again', async ({ page }) => {
    const server = await openDashboard(page, 'once it knows who it is');
    await loseIt(page, server);
    for (const seconds of [1, 2, 4]) {
      await asksAgainAfter(page, server, seconds);
      await expect.poll(() => connections(page)).toBe(0);
    }

    server.takes = true;
    await asksAgainAfter(page, server, 8);
    await expect.poll(() => server.socket !== undefined).toBe(true);
    await page.clock.runFor(5000);  // as late as it can be: all the pages come back at the same moment
    await expect.poll(() => server.reads).toBe(1);
    for (const _ of [1, 2, 3]) await page.clock.fastForward(60_000);  // live again: it only reads what a message says
    await page.clock.runFor(200);
    expect(server.reads).toBe(1);
    expect(await connections(page)).toBe(1);

    await loseIt(page, server);
    await asksAgainAfter(page, server, 1);
  });
});
