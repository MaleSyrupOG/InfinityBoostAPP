import { expect, test, type Page, type Route, type WebSocketRoute } from '@playwright/test';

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
