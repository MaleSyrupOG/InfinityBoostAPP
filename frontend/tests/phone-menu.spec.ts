import { expect, test, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, isOnTheScreen, open } from './shop';

/** On a phone, who is signed in has the bell in the header of every page, and the menu of each panel ends with Settings and Sign Out. */

const ADMIN = { ...BUYER, id: 'admin-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const BOOSTER = { ...BUYER, id: 'booster-1', discord_username: 'Áña', role: 'booster', roles: ['customer', 'booster'] };
const SELLER = { ...BUYER, id: 'seller-1', discord_username: 'Bruno', role: 'advertiser', roles: ['customer', 'advertiser'] };
const PANELS = { 'the admins': ['/admin', ADMIN], 'the boosters': ['/booster/queue', BOOSTER], 'the advertisers': ['/advertiser/orders', SELLER] } as const;
const LONG = 'Ñandúàéîõü'.repeat(12);
const notice = (n: number) => ({
  id: `n-${n}`, type: 'progress_update', title: n ? 'Progress' : LONG, message: n ? 'Half of it is done' : `${LONG} is ready`, is_read: n > 2,
  created_at: '2026-12-30T10:00:00', order_number: 'WOW-0100', url: null,
});
const ANSWERS = {
  '/notifications': { notifications: Array.from({ length: 10 }, (_, n) => notice(n)), total: 10 }, '/notifications/unread-count': { unread_count: 3 },
  '/admin/stats': { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 },
};
const bell = (page: Page) => page.getByRole('banner').getByRole('button', { name: 'Notifications' });

const PAGES: Record<string, readonly [string, object]> = {
  ...PANELS, 'the web': ['/', BUYER], 'My Orders': ['/dashboard', BUYER], 'the page of an order': ['/lookup?order=WOW-0100', BUYER],
};
for (const [where, [path, user]] of Object.entries(PAGES)) {
  for (const width of [320, 390]) {
    test(`the bell is in the header of ${where} at ${width} px, with its number and its notices`, async ({ page }) => {
      await page.setViewportSize({ width, height: 700 });
      await open(page, path, { user, answers: ANSWERS });

      await expect(bell(page)).toHaveCount(1);
      await isOnTheScreen(bell(page));
      await expect(bell(page)).toHaveText('3');
      await bell(page).click();

      const list = page.getByRole('heading', { name: 'Notifications' }).locator('../..');
      await expect(list.getByText('Half of it is done').first()).toBeVisible();
      const { x, y, width: wide, height } = (await list.boundingBox())!;
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x + wide).toBeLessThanOrEqual(width);
      expect(y + height).toBeLessThanOrEqual(700);
      await isOnTheScreen(list.getByRole('button', { name: 'Mark All as Read' }));
      // Nobody passes a mouse over a phone
      await expect(list.getByRole('button', { name: 'Delete notification' }).first()).toHaveCSS('opacity', '1');
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }
}

for (const width of [390, 1366]) {
  test(`View Order in the bell closes the list, says that the notice was read and opens the order at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const { asked } = await open(page, '/services', { answers: ANSWERS });
    await bell(page).click();
    const list = page.getByRole('heading', { name: 'Notifications' });
    await expect(list).toBeVisible();

    await page.getByRole('link', { name: 'View Order' }).nth(1).focus();  // also with the keyboard
    await page.keyboard.press('Enter');

    await expect(page).toHaveURL('/lookup?order=WOW-0100');
    await expect(list).toHaveCount(0);
    await expect.poll(() => asked.filter(({ method, path }) => method !== 'GET' && path.startsWith('/notifications/')).map(({ path }) => path)).toEqual(['/notifications/n-1/read']);
  });
}

test('with the menu of the web open, the notices are still on the screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, '/', { answers: ANSWERS });
  await page.getByRole('button', { name: 'Toggle menu' }).click();

  await bell(page).click();

  await isOnTheScreen(page.getByRole('heading', { name: 'Notifications' }));
});

test('who is not signed in has no bell', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, '/', { user: null });

  await expect(page.getByRole('button', { name: 'Toggle menu' })).toBeVisible();
  await expect(bell(page)).toHaveCount(0);
});

const menu = (page: Page) => page.getByRole('complementary').filter({ has: page.getByRole('button', { name: 'Close navigation' }) });

for (const [whose, [path, user]] of Object.entries(PANELS)) {
  test(`the menu of ${whose} ends with Settings and Sign Out on a phone, and they work`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 700 });
    await open(page, path, { user, answers: ANSWERS });
    await page.getByRole('button', { name: 'Open navigation' }).click();

    const last = menu(page).locator('a, button').filter({ hasText: /\S/ });
    const ends = whose === 'the admins' ? ['Settings', 'Help & Guide', 'Sign Out'] : ['Settings', 'Sign Out'];
    expect((await last.allInnerTexts()).slice(-ends.length)).toEqual(ends);
    await expect.poll(async () => (await menu(page).boundingBox())!.x).toBe(0);  // it has stopped moving
    for (const name of ends) await isOnTheScreen(menu(page).getByText(name, { exact: true }));

    await menu(page).getByRole('link', { name: 'Settings' }).click();
    await expect(page).toHaveURL('/settings');
    await page.goto(path);
    await page.getByRole('button', { name: 'Open navigation' }).click();
    await menu(page).getByRole('button', { name: 'Sign Out' }).click();
    await expect(page).toHaveURL('/');
    expect(await page.evaluate(() => localStorage.getItem('token'))).toBeNull();
  });

  test(`a pop-up does not cover the menu of ${whose} on a phone`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 700 });
    const { tells } = await open(page, path, { user, answers: ANSWERS });
    await expect(bell(page)).toBeVisible();
    for (const n of [1, 2, 3]) await tells('notification', { id: `n-${n}`, notification_type: 'payment_confirmed', title: `Payment Confirmed ${n}`, message: 'It arrived', order_id: `o-${n}`, order_number: `WOW-000${n}` });
    const popups = page.locator('[data-sonner-toast]');
    await expect(popups.first()).toBeVisible();

    await page.getByRole('button', { name: 'Open navigation' }).click();
    await expect.poll(async () => (await menu(page).boundingBox())!.x).toBe(0);

    const last = menu(page).getByRole('button', { name: 'Sign Out' });
    const [popup, end] = [(await popups.last().boundingBox())!, (await menu(page).boundingBox())!];
    expect(popup.x).toBeLessThan(end.x + end.width);  // it is in the way
    for (const one of await menu(page).locator('a, button').filter({ hasText: /\S/ }).all()) { await one.scrollIntoViewIfNeeded(); await isOnTheScreen(one); }
    await last.click();
    await expect(page).toHaveURL('/');
  });

  test(`on a computer the menu of ${whose} does not repeat them, and the closed one of the phone is out of the way of the keyboard`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await open(page, path, { user, answers: ANSWERS });
    await expect(bell(page)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign Out' })).toHaveCount(0);  // it is under their name
    await page.getByRole('banner').getByText(user.discord_username).click();
    await expect(page.getByRole('button', { name: 'Sign Out' })).toHaveCount(1);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: 'Open navigation' }).focus();
    for (let times = 0; times < 60; times += 1) {
      await page.keyboard.press('Shift+Tab');
      expect(await page.evaluate(() => { const at = document.activeElement!.getBoundingClientRect(); return document.activeElement === document.body || at.right > 0; })).toBe(true);
    }
  });
}

test('the help of a section in the menu of the admins is over the menu on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await open(page, '/admin', { user: ADMIN, answers: ANSWERS });
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await expect.poll(async () => (await menu(page).boundingBox())!.x).toBe(0);

  const helps = await menu(page).getByRole('button', { name: 'Help', exact: true }).all();
  expect(helps.length).toBeGreaterThan(3);
  for (const help of helps) {
    await help.hover();
    const says = page.locator('body > div.fixed');
    await expect(says).toHaveText(/\w{3}/);
    await isOnTheScreen(says);
    await page.mouse.move(380, 690);
    await expect(says).toHaveCount(0);
  }
});

/** What the guide points at now: what the light is around. */
const lit = (page: Page) => page.locator('div[style*="box-shadow"].fixed').boundingBox();

for (const [size, viewport] of Object.entries({ 'a computer': { width: 1366, height: 768 }, 'a phone': { width: 390, height: 844 } })) {
  for (const path of ['/admin', '/admin/people/users']) {
    test(`the guide goes from beginning to end on ${size} from ${path}, and ends at something on the screen`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.emulateMedia({ reducedMotion: 'reduce' });
      await open(page, path, { user: ADMIN, answers: ANSWERS });
      if (size === 'a phone') await page.getByRole('button', { name: 'Open navigation' }).click();
      else await page.getByRole('banner').getByText('Boss').click();
      await page.getByRole('button', { name: 'Help & Guide' }).click();

      for (const [step, title] of ['Command Center', 'Navigation', 'Key Metrics', 'Your Profile & Help'].entries()) {
        const box = page.getByText(`${step + 1} of 4`).locator('../..');
        await expect(box.getByRole('heading', { name: title })).toBeVisible();
        const { x, y, width, height } = (await box.boundingBox())!;
        expect(x).toBeGreaterThanOrEqual(0);
        expect(y).toBeGreaterThanOrEqual(0);
        expect(x + width).toBeLessThanOrEqual(viewport.width);
        expect(y + height).toBeLessThanOrEqual(viewport.height);
        if (step === 3) break;
        await box.getByRole('button', { name: 'Next' }).click();
      }

      const there = (await bell(page).boundingBox())!;
      await expect.poll(async () => (await lit(page))!.y).toBeLessThan(there.y);  // around the bell and what is next to it
      const light = (await lit(page))!;
      expect(light.x).toBeGreaterThanOrEqual(-8);
      expect(light.x + light.width).toBeLessThanOrEqual(viewport.width + 8);
      expect(light.x).toBeLessThan(there.x);
      expect(light.x + light.width).toBeGreaterThan(there.x + there.width);
      await page.getByRole('button', { name: 'Got it!' }).click();
      await expect(page.getByText('4 of 4')).toHaveCount(0);
    });
  }
}
