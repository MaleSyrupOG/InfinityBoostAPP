import { expect, test, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, isOnTheScreen, open } from './shop';

/** Moving around the panels: a page has one name, in the menu, in its title and in the tab. The admins also have the route to it. One
 *  link goes to the website, "My Orders" under the name of somebody is what they bought, and who has two roles goes from one panel to
 *  the other. The API is mocked. */

const LONG = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý';  // as long as a name of Discord can be
const BOSS = { ...BUYER, id: 'admin-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const BOOSTER = { ...BUYER, id: 'booster-1', discord_username: 'Áña', role: 'booster', roles: ['customer', 'booster'] };
const SELLER = { ...BUYER, id: 'seller-1', discord_username: 'Bruno', role: 'advertiser', roles: ['customer', 'advertiser'] };
const BOTH = { ...BOOSTER, roles: ['customer', 'booster', 'advertiser'] };
const PANELS = { 'the admins': ['/admin', BOSS], 'the boosters': ['/booster/queue', BOOSTER], 'the advertisers': ['/advertiser/orders', SELLER] } as const;
const ORDER_ID = '00000000-0000-4000-8000-000000000020';
const ANSWERS = {
  '/admin/stats': { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 }, '/raids/crew': [], '/admin/raids': [],
  '/booster-payments/queue': { queue: [], active_payments: [] }, '/admin/booster-earnings': { orders: [], booster_totals: [] },
  [`/orders/${ORDER_ID}`]: { id: ORDER_ID, order_number: 'WOW-0020', status: 'pending', total_gold: 5000, gold_paid: 0, created_at: '2026-12-26T18:30:00', required_boosters: 1, character_name: 'A', character_realm: 'B', region: 'eu', faction: 'horde' },
};
const menu = (page: Page) => page.getByRole('complementary').filter({ visible: true }).getByRole('navigation');
const route = (page: Page) => page.getByRole('navigation', { name: 'Breadcrumb' });

for (const [whose, [start, user]] of Object.entries(PANELS)) {
  test(`a page of ${whose} has one name: in the menu, in its title and in the tab, and the header does not say it again`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.setViewportSize({ width: 1366, height: 768 });
    await open(page, start, { user, answers: ANSWERS });
    const links = menu(page).getByRole('link');
    await expect(links.first()).toBeVisible();
    const names = await links.allInnerTexts();
    expect(names.length).toBe({ 'the admins': 20, 'the boosters': 5, 'the advertisers': 4 }[whose]);
    expect(new Set(names).size).toBe(names.length);

    for (const name of names) {
      await links.filter({ hasText: new RegExp(`^${name}$`) }).click();
      await expect(page.getByRole('main').getByRole('heading', { name, exact: true }).first()).toBeVisible();
      await expect(page).toHaveTitle(`${name} | Infinity Boost`);
      await expect(page.getByRole('banner')).not.toContainText(name);
    }
  });
}

const HOME = ['Admin', '/admin'], ORDERS = ['Orders', '/admin/orders'];
for (const [path, expected] of [
  ['/admin', [HOME, ['Command Center', '/admin']]],
  ['/admin/orders', [HOME, ORDERS]],
  ['/admin/orders/disputes', [HOME, ORDERS, ['Disputes', '/admin/orders/disputes']]],
  [`/admin/orders/${ORDER_ID}`, [HOME, ORDERS, ['WOW-0020', `/admin/orders/${ORDER_ID}`]]],
  ['/admin/raids/12', [HOME, ORDERS, ['Raid Runs', '/admin/raids'], ['RUN-12', '/admin/raids/12']]],
  ['/admin/payments/advertiser', [HOME, ['Payments', '/admin/payments/booster'], ['Advertiser Payouts', '/admin/payments/advertiser']]],
  ['/admin/system/audit', [HOME, ['System', '/admin/system/partners'], ['Audit Log', '/admin/system/audit']]],
] as const) {
  test(`each part of the route opens its page: ${path}`, async ({ page }) => {
    await open(page, path, { user: BOSS, answers: ANSWERS });
    await expect.poll(() => route(page).getByRole('link').evaluateAll((all) => all.map((one) => [one.textContent, one.getAttribute('href')]))).toEqual(expected);
    await expect(route(page)).toHaveText(expected.map(([name]) => name).join('>'));

    await route(page).getByRole('link', { name: 'Admin' }).click();
    await expect(page).toHaveURL('/admin');
    await expect(page.locator('body')).not.toContainText('Dashboard>');
  });
}

for (const whose of ['the boosters', 'the advertisers'] as const) {
  test(`the route is only for the admins, and not for ${whose}`, async ({ page }) => {
    const [path, user] = PANELS[whose];
    await open(page, path, { user, answers: ANSWERS });
    await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
    await expect(route(page)).toHaveCount(0);
  });
}

test('a part of the route opens the first page of it that the account can use', async ({ page }) => {
  await open(page, '/admin/payments/rates', { user: { ...BOSS, is_owner: false, admin_permissions: ['MANAGE_TIERS'] }, answers: ANSWERS });

  await expect(route(page).getByRole('link', { name: 'Payments' })).toHaveAttribute('href', '/admin/payments/rates');
  await page.goto('/admin/system/audit');  // and of a page that it cannot use, only the names
  await expect(route(page)).toHaveText('Admin>System>Audit Log');
  await expect(route(page).getByRole('link')).toHaveText(['Admin']);
});

for (const [whose, [start, user]] of Object.entries(PANELS)) {
  for (const width of [320, 390, 768, 1366]) {
    test(`the header of ${whose} has one link to the website and nothing over another thing at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await open(page, start, { user: { ...user, discord_username: LONG, discord_avatar: '/logo.webp' }, answers: ANSWERS });
      const header = page.getByRole('banner');
      const website = header.getByRole('link', { name: 'View website' });

      await isOnTheScreen(website);
      await expect(website).toHaveAttribute('href', '/');
      await expect(page.locator('a[href="/"], a[href="/services"]').filter({ visible: true })).toHaveCount(1);
      const row = [header.getByRole('link', { name: 'Infinity Boost' }).locator('img, span').filter({ visible: true }).last(), website, header.getByRole('button', { name: 'Notifications' }),
        ...(width >= 768 ? [header.getByRole('button', { name: LONG })] : [header.getByRole('button', { name: 'Open navigation' })])];
      const boxes = await Promise.all(row.map(async (one) => (await one.boundingBox())!));
      for (const [n, box] of boxes.entries()) {
        if (n) expect(box.x, `${n}`).toBeGreaterThanOrEqual(boxes[n - 1].x + boxes[n - 1].width);
        expect(box.x + box.width).toBeLessThanOrEqual(width);
      }
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }
}

for (const [path, user] of [...Object.values(PANELS), ['/', BUYER] as const]) {
  test(`"My Orders" under the name of somebody opens what they bought, also from ${path}`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await open(page, path, { user, answers: ANSWERS });
    await page.getByRole('banner').getByRole('button', { name: user.discord_username }).click();
    await page.getByRole('banner').getByRole('link', { name: 'My Orders' }).click();

    await expect(page).toHaveURL('/dashboard');
  });
}

for (const [size, viewport] of Object.entries({ 'a computer': { width: 1366, height: 768 }, 'a phone': { width: 390, height: 700 } })) {
  test(`who has two roles goes from one panel to the other on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const others = page.getByRole('link', { name: /^(Booster Dashboard|Advertiser Dashboard|Admin Panel)$/ }).filter({ visible: true });
    const openMenu = (name: string) => (size === 'a phone' ? page.getByRole('button', { name: 'Open navigation' }) : page.getByRole('banner').getByRole('button', { name })).click();
    await open(page, '/booster/queue', { user: BOTH, answers: ANSWERS });

    await openMenu('Áña');
    await expect(others).toHaveText([/Advertiser Dashboard$/]);
    await expect.poll(async () => (await others.boundingBox())!.x).toBeGreaterThanOrEqual(0);  // the menu of a phone comes from the side
    await isOnTheScreen(others);
    await others.click();
    await expect(page).toHaveURL('/advertiser/orders');
    await openMenu('Áña');
    await expect(others).toHaveText([/Booster Dashboard$/]);
    await others.click();
    await expect(page).toHaveURL('/booster/queue');

    await open(page, '/admin', { user: BOSS, answers: ANSWERS });
    await openMenu('Boss');
    await expect(others).toHaveText([/Booster Dashboard$/, /Advertiser Dashboard$/]);  // an admin has the three
    await open(page, '/booster/queue', { user: BOOSTER, answers: ANSWERS });
    await openMenu('Áña');
    await expect(page.getByRole('link', { name: 'Settings' }).filter({ visible: true })).toHaveCount(1);
    await expect(others).toHaveCount(0);
  });
}

test('the foot of the website has the raids, and Discord once', async ({ page }) => {
  await open(page, '/legal', { user: null });
  const foot = page.getByRole('contentinfo');

  await expect(foot.getByRole('link', { name: /discord/i })).toHaveCount(1);
  await foot.getByRole('link', { name: 'Raids', exact: true }).click();
  await expect(page).toHaveURL('/raids');
});
