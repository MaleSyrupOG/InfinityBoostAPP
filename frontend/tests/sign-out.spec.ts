import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { anotherWindow, BUYER, fitsTheScreen, open, SCREENS } from './shop';

/** Signing out ends the session on the server too, and the notices of this browser: whoever uses it afterwards reads nothing of whoever left.
 *  From Settings somebody ends all of their sessions. What the API does with it is in backend/tests/test_end_of_a_session.py. */

const ENDPOINT = 'https://fcm.googleapis.com/fcm/send/of-this-browser';
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*' };

/** A browser that gets the notices, or one without them. `window.unsubscribed` says how many times they were turned off. */
async function withNotices(page: Page, has = true) {
  await page.addInitScript(([endpoint, isOn]) => {
    const browser = window as unknown as { unsubscribed: number };
    browser.unsubscribed = 0;
    const subscription = {
      endpoint, toJSON: () => ({ endpoint, keys: { p256dh: 'a-key', auth: 'a-secret' } }),
      unsubscribe: async () => { browser.unsubscribed += 1; localStorage.setItem('is_off', 'yes'); return true; },
    };
    const registration = { pushManager: { getSubscription: async () => (isOn && !localStorage.getItem('is_off') ? subscription : null) } };
    Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: {
      ready: Promise.resolve(registration), getRegistration: async () => registration, register: async () => registration, addEventListener: () => {},
    } });
    Object.defineProperty(Notification, 'permission', { configurable: true, get: () => 'granted' });
    Notification.requestPermission = async () => 'granted';
  }, [ENDPOINT, has] as const);
}

/** Opens a page of somebody who is signed in, with both tokens. Returns each logout that reaches the API, with what it carries. */
async function signedIn(page: Page, path: string, answers: Record<string, object> = {}, before?: () => Promise<unknown>) {
  const outs: { authorization?: string; body: unknown }[] = [];
  await page.addInitScript(() => { if (!sessionStorage.getItem('began')) { localStorage.setItem('refresh_token', 'again'); sessionStorage.setItem('began', 'yes'); } });
  const { asked, tells } = await open(page, path, { answers, before: async () => {
    await page.route('http://localhost:8000/auth/logout', (route) => {
      if (route.request().method() === 'POST') outs.push({ authorization: route.request().headers().authorization, body: route.request().postDataJSON() });
      return route.fulfill({ json: { detail: 'Logged out successfully' } });
    });
    await before?.();
  } });
  await expect(name(page)).toBeVisible();
  return { outs, asked, tells };
}

const name = (page: Page) => page.getByRole('banner').getByText(BUYER.discord_username);
const tokens = (page: Page) => page.evaluate(() => [localStorage.getItem('token'), localStorage.getItem('refresh_token')]);
const signOut = async (page: Page) => {
  await name(page).click();
  await page.getByRole('button', { name: 'Sign Out' }).filter({ visible: true }).click();
};

test('signing out sends the token of the session that ends', async ({ page }) => {
  const { outs } = await signedIn(page, '/services');

  await signOut(page);

  await expect.poll(() => outs).toEqual([{ authorization: 'Bearer fake-jwt-token', body: { refresh_token: 'again' } }]);
  await expect(name(page)).toHaveCount(0);
  expect(await tokens(page)).toEqual([null, null]);
});

test('it turns off the notices of this browser, and asks for them again to who signs in', async ({ page }) => {
  await withNotices(page);
  const { outs } = await signedIn(page, '/services');
  await page.evaluate(() => localStorage.setItem('notification-prompt-dismissed', new Date().toISOString()));

  await signOut(page);

  await expect.poll(() => outs).toEqual([{ authorization: 'Bearer fake-jwt-token', body: { refresh_token: 'again', push_endpoint: ENDPOINT } }]);
  await expect.poll(() => page.evaluate(() => (window as unknown as { unsubscribed: number }).unsubscribed)).toBe(1);
  expect(await page.evaluate(() => localStorage.getItem('notification-prompt-dismissed'))).toBeNull();
});

test('a session that nobody uses ends in the same way', async ({ page }) => {
  await page.clock.install();
  await withNotices(page);
  const { outs } = await signedIn(page, '/services');

  await page.clock.fastForward(31 * 60_000);

  await expect(name(page)).toHaveCount(0);
  await expect.poll(() => outs).toEqual([{ authorization: 'Bearer fake-jwt-token', body: { refresh_token: 'again', push_endpoint: ENDPOINT } }]);
});

test('without an answer of the server nobody stays signed in here', async ({ page }) => {
  await withNotices(page);
  await signedIn(page, '/services');
  await page.route('http://localhost:8000/auth/logout', (route) => route.abort());

  await signOut(page);

  await expect(name(page)).toHaveCount(0);
  expect(await tokens(page)).toEqual([null, null]);
  await expect.poll(() => page.evaluate(() => localStorage.getItem('is_off'))).toBe('yes');
});

test('a session that is over turns off the notices of this browser', async ({ page }) => {
  await withNotices(page);
  await signedIn(page, '/services');
  for (const path of ['me', 'refresh']) {
    await page.route(`http://localhost:8000/auth/${path}`, (route) => route.fulfill({ status: 401, json: { detail: 'Refresh token has been revoked' }, headers: CORS }));
  }

  await page.goto('/dashboard');

  await expect(page.getByRole('heading', { level: 1, name: 'Sign In First' })).toBeVisible();
  await expect.poll(() => page.evaluate(() => localStorage.getItem('is_off'))).toBe('yes');
});

test('nobody reads the notices of a browser where nobody is signed in', async ({ page }) => {
  await withNotices(page);

  await open(page, '/services', { user: null });

  await expect.poll(() => page.evaluate(() => localStorage.getItem('is_off'))).toBe('yes');
});

test('the other tabs forget whoever signed out', async ({ page }) => {
  await signedIn(page, '/services');
  const other = await anotherWindow(page);
  await signedIn(other, '/dashboard');

  await signOut(page);

  await expect(name(other)).toHaveCount(0);
  await expect(other.getByRole('heading', { level: 1, name: 'Sign In First' })).toBeVisible();
});

test('a tab that was still asking who they are forgets them too', async ({ page }) => {
  await signedIn(page, '/services');
  const other = await anotherWindow(page);
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  const asks = other.waitForRequest('http://localhost:8000/auth/me');
  await open(other, '/services', { before: () => other.route('http://localhost:8000/auth/me', async (route) => { await held; await route.fulfill({ json: BUYER }); }) });
  await asks;

  await signOut(page);
  await expect.poll(() => tokens(other)).toEqual([null, null]);
  answer();

  await expect(other.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' }).first()).toBeVisible();
  await expect(name(other)).toHaveCount(0);
});

test('a browser that gets the notices of who signed in before gets the ones of who signs in now', async ({ page }) => {
  await withNotices(page);
  const { asked } = await signedIn(page, '/services', { 'POST /push/subscribe': { id: 's-1' } });

  await expect.poll(() => asked.filter((one) => one.path === '/push/subscribe').map((one) => one.body)).toContainEqual(
    expect.objectContaining({ endpoint: ENDPOINT, p256dh_key: 'a-key', auth_key: 'a-secret' }),
  );
});

// ------------------------------------------------------------------------------------------------- while it is renewed

/** On a busy computer, what another tab writes in localStorage is read here later. What this one writes is read at once. */
const readsLate = (page: Page) => page.addInitScript(() => {
  const { getItem, setItem, removeItem } = Storage.prototype, shown = new Map<string, { value: string | null; until: number }>();
  Storage.prototype.getItem = function (key) {
    const value = getItem.call(this, key), before = shown.get(key);
    if (before && value !== before.value && !before.until) before.until = Date.now() + 1_000;
    if (before && value !== before.value && Date.now() < before.until) return before.value;
    shown.set(key, { value, until: 0 });
    return value;
  };
  Storage.prototype.setItem = function (key, value) { shown.set(key, { value, until: 0 }); setItem.call(this, key, value); };
  Storage.prototype.removeItem = function (key) { shown.set(key, { value: null, until: 0 }); removeItem.call(this, key); };
});

/** What a tab reads of the locks reaches it when the test says it. `hold`: what it reads from now on waits, and what waited goes on. `hasRead`: it has
 *  read them since then. */
type OfTheLocks = { held?: Promise<void>; letGo?: () => void; hasRead?: boolean };
const readsTheLocksLate = (page: Page) => page.addInitScript(() => {
  const seen = window as unknown as OfTheLocks, { query } = LockManager.prototype;
  LockManager.prototype.query = async function () { const read = await query.call(this); seen.hasRead = true; await seen.held; return read; };
});
const letGo = (tab: Page) => tab.evaluate(() => (window as unknown as OfTheLocks).letGo!());
const hold = (tab: Page) => tab.evaluate(() => {
  const seen = window as unknown as OfTheLocks, before = seen.letGo;
  seen.hasRead = false;
  seen.held = new Promise((resolve) => { seen.letGo = resolve; });
  before?.();
});
const hasRead = (tab: Page) => expect.poll(() => tab.evaluate(() => (window as unknown as OfTheLocks).hasRead)).toBe(true);

/** Tabs of one browser with the same session, whose live connections the server closes at once because their token is over. The one that renews
 *  it is for one use, as in the API. With `isHeld` the renewal waits for `goOn`, and with `isInTurn` each tab is closed once the one of before has
 *  renewed it. `known`: each tab has asked who they are with a token that is good. */
async function tabsThatRenew(tabs: Page[], { isHeld = false, isInTurn = false } = {}) {
  const state = { isOver: false, taken: [] as string[], goOn: () => {}, outs: [] as unknown[], known: Promise.resolve<unknown>(null) };
  const held = isHeld ? new Promise<void>((resolve) => { state.goOn = resolve; }) : undefined;
  const sockets: WebSocketRoute[][] = [], known: Promise<void>[] = [];
  for (const [at, tab] of tabs.entries()) {
    sockets.push([]);
    let isConnected = () => {}, isKnown = () => {};
    const connected = new Promise<void>((resolve) => { isConnected = resolve; });
    known.push(new Promise((resolve) => { isKnown = resolve; }));
    state.outs = (await signedIn(tab, '/legal', {}, async () => {
      await tab.routeWebSocket('**/ws/orders', (ws) => ws.onMessage(() => { sockets[at].push(ws); ws.send(JSON.stringify({ type: 'connected' })); isConnected(); }));
      await tab.route('http://localhost:8000/auth/me', async (route) => {
        const isOld = route.request().headers().authorization === 'Bearer fake-jwt-token';
        await route.fulfill(state.isOver && isOld ? { status: 401, json: { detail: 'Token has expired' }, headers: CORS } : { json: BUYER });
        if (!isOld) isKnown();
      });
      await tab.route('http://localhost:8000/auth/refresh', async (route) => {
        const sent = route.request().postDataJSON().refresh_token, isUsed = state.taken.includes(sent);
        if (!isUsed) state.taken.push(sent);
        const next = state.taken.length;
        await (held ?? new Promise((resolve) => setTimeout(resolve, 300)));
        await route.fulfill(isUsed ? { status: 401, json: { detail: 'Refresh token has been revoked' }, headers: CORS }
          : { json: { access_token: `token-${next}`, refresh_token: `renewal-${next}`, user: BUYER }, headers: CORS });
      });
    })).outs;
    await connected;
  }
  state.known = Promise.all(known);
  state.isOver = true;
  for (const [at, ofTab] of sockets.entries()) {
    for (const socket of [...ofTab]) await socket.close({ code: 4001 });
    if (isInTurn) await known[at];
  }
  await expect.poll(() => state.taken.length).toBeGreaterThan(0);
  return state;
}

test('two tabs whose token is over at the same moment stay signed in', async ({ page }) => {
  const tabs = [page, await anotherWindow(page)];
  const state = await tabsThatRenew(tabs);

  await state.known;

  const last = state.taken.length;  // once for both, or once more if one of them was slow to know
  for (const tab of tabs) {
    await expect(name(tab)).toBeVisible();
    await expect.poll(() => tokens(tab)).toEqual([`token-${last}`, `renewal-${last}`]);
  }
});

test('a tab that reads late what another one has just renewed does not end the session', async ({ page }) => {
  const tabs = [page, await anotherWindow(page)];
  await readsLate(tabs[1]);
  const state = await tabsThatRenew(tabs, { isInTurn: true });
  await state.known;

  expect(state.taken).toEqual(['again']);
  for (const tab of tabs) {
    await expect(name(tab)).toBeVisible();
    await expect.poll(() => tokens(tab)).toEqual(['token-1', 'renewal-1']);
  }
});

test('a session that is being renewed when they sign out does not come back', async ({ page }) => {
  const state = await tabsThatRenew([page], { isHeld: true });

  await signOut(page);
  await expect(name(page)).toHaveCount(0);
  state.goOn();

  // The new ones end too: nobody has them
  await expect.poll(() => state.outs).toEqual([
    { authorization: 'Bearer fake-jwt-token', body: { refresh_token: 'again' } }, { authorization: 'Bearer token-1', body: { refresh_token: 'renewal-1' } },
  ]);
  expect(await tokens(page)).toEqual([null, null]);
});

test('whoever signs out in one tab is signed out in another one that is renewing the session, however late it hears', async ({ page }) => {
  const { outs } = await signedIn(page, '/services');
  const other = await anotherWindow(page);
  await readsLate(other);
  const state = await tabsThatRenew([other], { isHeld: true });

  await signOut(page);
  await expect.poll(() => outs.length).toBe(1);
  state.goOn();

  // What it was given is of nobody, and ends too
  await expect.poll(() => state.outs).toEqual([{ authorization: 'Bearer token-1', body: { refresh_token: 'renewal-1' } }]);
  for (const tab of [page, other]) {
    await expect(name(tab)).toHaveCount(0);
    await expect.poll(() => tokens(tab)).toEqual([null, null]);
  }
});

test('and also if they do it right before that tab writes down what it was given', async ({ page }) => {
  const { outs } = await signedIn(page, '/services');
  const other = await anotherWindow(page);
  await readsLate(other);
  await readsTheLocksLate(other);
  const state = await tabsThatRenew([other], { isHeld: true });
  await hold(other);
  state.goOn();
  await hasRead(other);

  await signOut(page);
  await expect.poll(() => outs.length).toBe(1);
  await letGo(other);

  await expect.poll(() => state.outs).toEqual([{ authorization: 'Bearer token-1', body: { refresh_token: 'renewal-1' } }]);
  for (const tab of [page, other]) {
    await expect(name(tab)).toHaveCount(0);
    await expect.poll(() => tokens(tab)).toEqual([null, null]);
  }
});

test('and the one who signs in after them stays signed in', async ({ page }) => {
  await signedIn(page, '/services');
  const other = await anotherWindow(page);
  await readsLate(other);
  const state = await tabsThatRenew([other], { isHeld: true });

  await signOut(page);
  await expect(name(page)).toHaveCount(0);
  await page.evaluate(() => { localStorage.setItem('refresh_token', 'of-the-next-one'); localStorage.setItem('token', 'the-next-one'); });
  state.goOn();

  await expect.poll(() => state.outs).toEqual([{ authorization: 'Bearer token-1', body: { refresh_token: 'renewal-1' } }]);
  await expect(name(other)).toHaveCount(0);  // whose it was is not there any more
  for (const tab of [page, other]) await expect.poll(() => tokens(tab)).toEqual(['the-next-one', 'of-the-next-one']);
});

test('and so does the one who signs in right after that tab wrote down what it was given', async ({ page }) => {
  const { outs } = await signedIn(page, '/services');
  const other = await anotherWindow(page);
  await readsLate(other);
  await readsTheLocksLate(other);
  const state = await tabsThatRenew([other], { isHeld: true });
  await hold(other);
  state.goOn();
  await hasRead(other);
  await signOut(page);
  await expect.poll(() => outs.length).toBe(1);
  await hold(other);  // it writes its tokens, and asks again
  await hasRead(other);

  await page.evaluate(() => { localStorage.setItem('refresh_token', 'of-the-next-one'); localStorage.setItem('token', 'the-next-one'); });
  await expect.poll(() => tokens(other)).toEqual(['the-next-one', 'of-the-next-one']);
  await letGo(other);

  await expect.poll(() => state.outs).toEqual([{ authorization: 'Bearer token-1', body: { refresh_token: 'renewal-1' } }]);
  await expect(name(other)).toHaveCount(0);
  for (const tab of [page, other]) expect(await tokens(tab)).toEqual(['the-next-one', 'of-the-next-one']);
});

// --------------------------------------------------------------------------------------------------- everywhere

const everywhere = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Sign Out Everywhere' });
const question = (page: Page) => page.getByRole('alertdialog');
const presses = (asked: { method: string; path: string }[]) => asked.filter((one) => one.path === '/auth/logout-everywhere').length;

test('from Settings they sign out everywhere, after a question', async ({ page }) => {
  await withNotices(page);
  const { asked, outs } = await signedIn(page, '/settings', { 'POST /auth/logout-everywhere': { detail: 'Signed out everywhere' } });

  await everywhere(page).click();
  await expect(question(page)).toContainText('You will be signed out here and on every other computer and phone. You can sign in again with Discord.');
  await question(page).getByRole('button', { name: 'Cancel' }).click();
  await expect(question(page)).toHaveCount(0);
  expect(presses(asked)).toBe(0);
  await everywhere(page).click();
  await question(page).getByRole('button', { name: 'Sign Out Everywhere' }).click();

  await expect(page.getByRole('heading', { level: 1, name: 'Sign In First' })).toBeVisible();
  expect(await tokens(page)).toEqual([null, null]);
  expect(presses(asked)).toBe(1);
  expect(outs).toEqual([]);  // that session is over already
  await expect.poll(() => page.evaluate(() => localStorage.getItem('is_off'))).toBe('yes');
});

test('if it could not be done they read it, and are still signed in', async ({ page }) => {
  await signedIn(page, '/settings', { 'POST /auth/logout-everywhere': () => ({ status: 500, json: { detail: 'Internal server error (ConnectionError)' } }) });
  await everywhere(page).click();
  await question(page).getByRole('button', { name: 'Sign Out Everywhere' }).click();

  await expect(page.getByRole('alert').filter({ hasText: 'We could not sign you out everywhere. Please try again.' })).toBeVisible();
  await expect(question(page)).toHaveCount(0);
  await expect(name(page)).toBeVisible();
  expect(await tokens(page)).toEqual(['fake-jwt-token', 'again']);
});

for (const [screen, size] of Object.entries(SCREENS)) {
  test(`the button and its question are on the screen, and the keyboard uses them, on ${screen}`, async ({ page }) => {
    await page.setViewportSize(size);
    await open(page, '/settings', { answers: { 'POST /auth/logout-everywhere': { detail: 'Signed out everywhere' } } });
    await everywhere(page).focus();
    await page.keyboard.press('Enter');

    for (const button of ['Cancel', 'Sign Out Everywhere']) await expect(question(page).getByRole('button', { name: button })).toBeInViewport({ ratio: 1 });
    await expect(question(page).getByRole('button', { name: 'Cancel' })).toBeFocused();
    expect(await fitsTheScreen(page)).toBe(true);
    await page.keyboard.press('Escape');
    await expect(everywhere(page)).toBeFocused();
  });
}

/** The server closes the live connection of a page whose session it ended. */
async function closedByTheServer(page: Page, refresh: { status: number; json: object }) {
  const state = { ended: false, sockets: 0 };
  await page.addInitScript(() => { if (!sessionStorage.getItem('began')) { localStorage.setItem('refresh_token', 'again'); sessionStorage.setItem('began', 'yes'); } });
  await open(page, '/legal');
  await page.routeWebSocket('**/ws/orders', (ws) => {
    ws.onMessage((message) => {
      state.sockets += 1;
      if (state.ended && String(message).includes('fake-jwt-token')) return void ws.close({ code: 4001 });
      ws.send(JSON.stringify({ type: 'connected' }));
      if (!state.ended) setTimeout(() => { state.ended = true; ws.close({ code: 4001 }); }, 300);
    });
  });
  await page.route('http://localhost:8000/auth/me', (route) => (state.ended && route.request().headers().authorization === 'Bearer fake-jwt-token'
    ? route.fulfill({ status: 401, json: { detail: 'Token has been revoked' }, headers: { 'Access-Control-Allow-Origin': '*' } })
    : route.fulfill({ json: BUYER })));
  await page.route('http://localhost:8000/auth/refresh', (route) => route.fulfill({ ...refresh, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*' } }));
  await page.goto('/dashboard');
  return state;
}

test('a page whose session was ended somewhere else forgets whose it was', async ({ page }) => {
  await closedByTheServer(page, { status: 401, json: { detail: 'Refresh token has been revoked' } });

  await expect(page.getByRole('heading', { level: 1, name: 'Sign In First' })).toBeVisible();
  await expect(name(page)).toHaveCount(0);
  expect(await tokens(page)).toEqual([null, null]);
});

test('a page whose token was only over gets another one, and goes on', async ({ page }) => {
  const state = await closedByTheServer(page, { status: 200, json: { access_token: 'the-next-one', refresh_token: 'again-2', user: BUYER } });

  await expect.poll(() => tokens(page)).toEqual(['the-next-one', 'again-2']);
  await expect.poll(() => state.sockets).toBeGreaterThan(1);
  await expect(name(page)).toBeVisible();
});
