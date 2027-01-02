import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import { anotherWindow } from './shop';

/**
 * A session that nobody uses for 30 minutes ends by itself. The tabs of a browser share the
 * session, so a forgotten tab must neither end the one in use nor keep asking for a logout.
 */

const CUSTOMER = {
  id: 'customer-1', discord_id: '900000000000000001', discord_username: 'Idle Customer',
  role: 'customer', roles: ['customer'], avatar: null, is_banned: false,
};

/** Mocks the API for every tab and counts the logouts that reach it. */
async function mockApi(context: BrowserContext) {
  const logouts: string[] = [];
  await context.routeWebSocket('**/ws/orders', () => {});
  await context.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/auth/logout') logouts.push(pathname);
    const body = pathname === '/auth/me' ? CUSTOMER
      : pathname === '/auth/discord' ? { access_token: 'discord-token', refresh_token: 'discord-refresh', user: CUSTOMER }
        : [];
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await context.clock.install();
  return logouts;
}

const signedIn = (page: Page) => page.getByText(CUSTOMER.discord_username).first();
const token = (page: Page) => page.evaluate(() => localStorage.getItem('token'));

const signIn = (page: Page, value: string) => page.evaluate((value) => {
  localStorage.setItem('token', value);
  localStorage.setItem('refresh_token', value + '-refresh');
}, value);

async function openSignedIn(page: Page) {
  await page.goto('/services');
  await signIn(page, 'first-token');
  await page.reload();
  await expect(signedIn(page)).toBeVisible();
}

/** Every open tab lives these minutes, one by one. In longer steps a timer still looks once in each of them. */
async function pass(context: BrowserContext, minutes: number, step = 1) {
  for (let left = minutes; left > 0; left -= step) await context.clock.fastForward(Math.min(step, left) * 60_000);
}

test.describe('Session timeout', () => {
  test('an unused session ends once, and the old tab leaves the next one alone', async ({ page, context }) => {
    const logouts = await mockApi(context);
    await openSignedIn(page);

    await pass(context, 29);
    await expect(signedIn(page)).toBeVisible();
    await pass(context, 3);
    await expect(signedIn(page)).toHaveCount(0);
    expect(await token(page)).toBeNull();
    await expect.poll(() => logouts.length).toBe(1);

    // Signing in again somewhere else in this browser.
    await signIn(page, 'second-token');
    await pass(context, 5);
    expect(await token(page)).toBe('second-token');
    expect(logouts).toHaveLength(1);
  });

  test('a forgotten tab does not end the session of the one in use', async ({ page, context }) => {
    const logouts = await mockApi(context);
    await openSignedIn(page);
    const inUse = await anotherWindow(page);
    await inUse.goto('/services');
    await expect(signedIn(inUse)).toBeVisible();

    // Five minutes at a time: 72 steps with two pages did not always fit in the time of a test.
    for (let i = 0; i < 4; i++) {
      await pass(context, 10, 5);
      await inUse.keyboard.press('Shift');
    }

    expect(await token(inUse)).toBe('first-token');
    await expect(signedIn(page)).toBeVisible();
    expect(logouts).toHaveLength(0);

    await pass(context, 32, 5);
    expect(await token(inUse)).toBeNull();
  });

  test('the first key after a long sleep does not bring the session back', async ({ page, context }) => {
    await mockApi(context);
    await openSignedIn(page);

    // The computer wakes up 45 minutes later, and the key arrives before the next check of the timer.
    await context.clock.setSystemTime(await page.evaluate(() => Date.now() + 45 * 60_000));
    await page.keyboard.press('Shift');

    await expect(signedIn(page)).toHaveCount(0);
    expect(await token(page)).toBeNull();
  });

  test('a session that starts with Discord also ends when nobody uses it', async ({ page, context }) => {
    const logouts = await mockApi(context);
    await page.goto('/');
    await page.evaluate(() => {
      localStorage.setItem('oauth_sign_ins', JSON.stringify([{ state: 'nonce', to: '/services', at: Date.now() }]));
    });
    await page.goto('/auth/callback?code=code&state=nonce');
    await expect(page).toHaveURL('/services');
    await expect(signedIn(page)).toBeVisible();

    await pass(context, 32);

    await expect(signedIn(page)).toHaveCount(0);
    expect(await token(page)).toBeNull();
    await expect.poll(() => logouts.length).toBe(1);
  });
});
