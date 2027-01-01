import { expect, type Locator, type Page, type WebSocketRoute } from '@playwright/test';

/** What a customer orders, and the page of their order, with the answers of the API. For the tests that go from one to the other. */

export const BUYER = {
  id: 'user-1', discord_id: '1', discord_username: 'Zoë', discord_avatar: null, role: 'customer', roles: ['customer'], is_guild_member: true,
  has_seen_walkthrough: true,
};
export const SERVICE = {
  id: '00000000-0000-0000-0000-000000000099', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: 'One key.', plain_description: 'One key',
  price_eu: 80000, price_us: 80000, price_kr: 80000, price_tw: 80000, is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1,
  game_id: 'game-1', created_at: '2026-01-01T00:00:00', estimated_minutes: 60, options: [], game: null,
};
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, is_active: true, sort_order: 1, service_count: 1, image_url: null };
export const BUNDLE = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Three keys.', image_url: null, discount_type: 'percentage', discount_value: 10, price: 80000,
  is_active: true, starts_at: null, ends_at: null, max_purchases: null, times_purchased: 0, is_available: true, game_id: 'game-1',
  required_boosters: 1, role_template: null,
  items: ['Mythic+ 10', 'Mythic+ 12', 'A level'].map((service_name, n) => ({ id: `i${n}`, service_id: SERVICE.id, service_name, service_description: 'One of them', quantity: 1 })),
};
/** As GET /orders/lookup gives it to its customer: what is empty is not there. */
export const ORDER = {
  id: 'order-1', order_number: 'WOW-0100', verification_code: 'PAY-ABC123XY', status: 'pending', total_gold: 80000, needs_price: false,
  paid_with_balance: false, gold_paid: 0, character_name: 'Árthás', character_realm: 'Argent Dawn', faction: 'alliance', region: 'eu',
  customer_id: BUYER.id, service_id: SERVICE.id as string | undefined, service_name: SERVICE.name as string | undefined, booster_names: [] as string[],
  created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', payment_due_at: '2126-12-27T18:30:00',
  pay_to: { character: 'Bankalt', realm: 'Draenor', region: 'eu', faction: 'alliance' }, roll_count: 0, required_boosters: 1, version: 1,
};
export const FAVOURITE = {
  id: 'fav-1', name: 'My weekly key', service_id: SERVICE.id, service_name: SERVICE.name, character_name: 'Árthás', character_realm: 'Argent Dawn',
  character_class: null, faction: 'alliance', region: 'eu', selected_options: null, times_used: 1, last_used_at: null, required_boosters: 1,
  created_at: '2026-12-27T10:00:00',
};
/** A laptop and a phone. */
export const SCREENS = { 'a laptop': { width: 1366, height: 768 }, 'a phone': { width: 390, height: 844 } } as const;

type Answer = object | ((body: any, query: URLSearchParams) => { status?: number; json: object });

/** Another page of the same browser, in a window of its own. The browser draws a tab that is behind another once a second, and a busy computer leaves it
 *  for the end: a press there waits until what it presses has been drawn twice. */
export async function anotherWindow(page: Page): Promise<Page> {
  const opens = page.context().waitForEvent('page');
  await page.evaluate(() => { window.open('about:blank', '_blank', 'popup,noopener,width=1280,height=720'); });
  return opens;
}

/** What the browser says when the computer lost its network, or got another one, in the middle of a file. */
const LOST = /ERR_(?:NETWORK_CHANGED|INTERNET_DISCONNECTED)/, SITE = 'http://127.0.0.1:49321';
const opening = new WeakMap<Page, { isOpening: boolean; isLost: boolean }>();

/** Goes to a page, and opens it again if it lost one of its files on the way, as a person does. When the network of the computer changes, the browser drops
 *  every file that is coming, also from this same computer. The page does not ask for it again, and what a test waits for never comes. */
export async function goTo(page: Page, path: string) {
  const before = opening.get(page), state = before ?? { isOpening: false, isLost: false };
  const go = async (load: () => Promise<unknown>) => {
    state.isOpening = true;
    try {
      do {
        state.isLost = false;
        await load().catch((error) => { if (LOST.test(String(error))) state.isLost = true; else throw error; });
      } while (state.isLost);
    } finally {
      state.isOpening = false;
    }
  };
  if (!before) {
    opening.set(page, state);
    page.on('requestfailed', (request) => {
      // Without a picture or a font the page is there
      if (!LOST.test(request.failure()?.errorText ?? '') || !request.url().startsWith(SITE) || ['image', 'font', 'manifest'].includes(request.resourceType())) return;
      state.isLost = true;
      if (!state.isOpening) void go(() => page.reload()).catch(() => {});  // a part that came later. The test can be over
    });
  }
  await go(() => page.goto(path));
}

/** Opens `path` as `user`, or as somebody who is not signed in. `answers` go before these ones, by "METHOD /path" or "/path", and `before` adds what an
 *  answer cannot say. Returns what the page asked for, and how to send it a live message. */
export async function open(page: Page, path: string, { user = BUYER, answers = {}, before }: {
  user?: object | null; answers?: Record<string, Answer>; before?: () => Promise<unknown>;
} = {}) {
  const asked: { method: string; path: string; body: any }[] = [];
  let socket: WebSocketRoute | undefined;
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  if (user) await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  const known: Record<string, Answer> = {
    ...(user ? { '/auth/me': user } : {}), '/games': [GAME], '/services': [SERVICE], '/services/all': [SERVICE], [`/services/${SERVICE.id}`]: SERVICE,
    [`/services/${SERVICE.id}/price`]: { total_gold: 80000, full_price: 80000, sale_name: null }, '/marketing/bundles': { bundles: [BUNDLE] },
    '/marketing/bundles/bundle-1': BUNDLE, '/customer/characters': [], '/customer/favorites': [FAVOURITE], '/customer/boosters': [],
    '/customer/reviews': [], '/config/classes': [], 'GET /orders/': { orders: [], total: 0, page: 1, page_size: 20 }, 'POST /orders/': ORDER,
    [`/orders/lookup/${ORDER.order_number}`]: ORDER, [`/orders/${ORDER.id}/history`]: [], '/notifications/unread-count': { unread_count: 3 },
  };
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname, searchParams } = new URL(request.url()), method = request.method();
    asked.push({ method, path: pathname, body: request.postDataJSON() });
    const answer = answers[`${method} ${pathname}`] ?? answers[pathname] ?? known[`${method} ${pathname}`] ?? known[pathname];
    if (!answer) return route.fulfill({ status: 404, json: { detail: 'Not mocked' } });
    return route.fulfill(typeof answer === 'function' ? answer(request.postDataJSON(), searchParams) : { json: answer });
  });
  await before?.();
  await goTo(page, path);
  return {
    asked,
    tells: async (type: string, data: object) => {
      await expect.poll(() => socket !== undefined).toBe(true);
      socket!.send(JSON.stringify({ type, data }));
    },
  };
}

/** What every form of an order asks for, because nothing of it is chosen for them. */
export async function sayWhere(form: Page | Locator, { region = 'EU', faction = 'Alliance' } = {}) {
  await form.getByRole('radio', { name: region, exact: true }).check();
  await form.getByRole('radio', { name: faction, exact: true }).check();
}

export const fitsTheScreen = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

/** All of it is on the screen, and nothing is over it. */
export async function isOnTheScreen(what: Locator) {
  await expect(what).toBeInViewport({ ratio: 1 });
  expect(await what.evaluate((element) => {
    const { left, top, width, height } = element.getBoundingClientRect();
    const there = document.elementFromPoint(left + width / 2, top + height / 2);
    return !!there && (element.contains(there) || there.contains(element));
  })).toBe(true);
}

/** Nothing popped up. It is looked at once, a moment later: a pop-up goes away by itself, and to wait for none would always be right. */
export async function hasNoPopUp(page: Page) {
  await page.waitForTimeout(500);
  expect(await page.locator('[data-sonner-toast]').count()).toBe(0);
}
