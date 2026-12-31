import { expect, test, type Page } from '@playwright/test';
import { SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** The orders of an advertiser and what each one gives them are one page, My Orders. What the API answers is in
 *  backend/tests/test_commission_states.py: here it is mocked. */

const SELLER = {
  id: 'seller-1', discord_id: '1', discord_username: 'Bruno', discord_avatar: null, role: 'advertiser', roles: ['customer', 'advertiser'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const LONG = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý';
const row = (n: number, more: object = {}) => ({
  id: `sold-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, service_name: 'Heroic Raid', customer_name: LONG, booster_name: null, status: 'completed', total_gold: 100_000, gold_paid: 100_000,
  advertiser_cut: 20_000, commission_state: 'waiting', commission_paid: 0, commission_rate: 0.2, commission_rate_display: '20%', character_name: 'Áççentüatêdn', character_realm: 'Argent Dawn',
  region: 'eu', faction: 'horde', created_at: '2026-12-26T18:30:00', completed_at: null, hand_over: null, ...more,
});
const EARNINGS = {
  commissions: { not_done: 1_240_000, waiting: 72_000, paid: 612_000 }, unpaid: 72_000, owes: 0, pay_back_to: null, to_hand_over: { gold: 0, orders: 0 }, collects_in: [],
  current_tier: 'Silver', current_rate: 0.2, current_rate_display: '20%',
};
const PAGE = 25;

/** Opens an address of the panel. The API has these orders, and gives the page and the filter that it is asked for. */
async function openPanel(page: Page, path: string, orders: object[] = [row(1)], more: object = {}) {
  const asked: string[] = [];
  const server = await open(page, path, { user: SELLER, answers: {
    '/advertiser/earnings': { ...EARNINGS, ...more }, '/advertiser/tier': (_, __) => ({ status: 404, json: {} }),
    '/advertiser/orders': (_, query) => {
      asked.push(query.toString());
      const [number, size] = [Number(query.get('page') ?? 1), Number(query.get('page_size') ?? 20)];
      const found = orders.filter((one: any) => (['status', 'commission'] as const).every((name) => (
        !query.get(name) || one[name === 'status' ? 'status' : 'commission_state'] === query.get(name))));
      return { json: { orders: found.slice((number - 1) * size, number * size), total: found.length, page: number, page_size: size } };
    },
    '/advertiser-payments/my-payments': { pending: [], confirmed: [], total_earned: 0 },
  } });
  return { ...server, asked };
}

const totals = (page: Page) => page.getByRole('region', { name: 'Your commissions' });
const of = (page: Page, number: string) => page.getByRole('main').locator('tr, li').filter({ hasText: number });
const filter = (page: Page, name: string) => page.getByRole('main').getByLabel(name, { exact: true });

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`My Orders says the three totals, and in each order its commission and if it was paid, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openPanel(page, '/advertiser/orders', [
      row(1, { status: 'in_progress', commission_state: 'not_done' }), row(2), row(3, { commission_state: 'paid', commission_paid: 20_000 }),
      row(4, { commission_paid: 5_000 }), row(5, { status: 'cancelled', advertiser_cut: 0, commission_state: null }),
    ]);

    await expect(totals(page).locator('dl > div')).toHaveText([/^Not done yet\s*1,240,000g$/, /^Waiting to be paid\s*72,000g$/, /^Paid\s*612,000g$/]);
    for (const [number, says] of [['WOW-0001', 'Not done yet'], ['WOW-0002', 'Waiting to be paid'], ['WOW-0003', 'Paid']]) {
      await expect(of(page, number)).toContainText('20,000g');
      await expect(of(page, number).getByText(says, { exact: true })).toBeVisible();
    }
    await expect(of(page, 'WOW-0004')).toContainText('5,000g of it is paid');
    await expect(of(page, 'WOW-0005').getByText(/^(Not done yet|Waiting to be paid|Paid)$/)).toHaveCount(0);
    await expect(page.getByText(/Your Cut|Confirmed Commissions|of 20,000g is paid/)).toHaveCount(0);
    for (const what of [totals(page).getByText('1,240,000g'), of(page, 'WOW-0002').getByText('Waiting to be paid'), of(page, 'WOW-0002').getByText(LONG).filter({ visible: true })]) {
      await what.scrollIntoViewIfNeeded();
      await isOnTheScreen(what);
    }
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('the address of Commissions opens the orders whose commission waits, and the menu has one page less', async ({ page }) => {
  const { asked } = await openPanel(page, '/advertiser/commissions', [row(1), row(2, { status: 'in_progress', commission_state: 'not_done' })]);

  await expect(page).toHaveURL('/advertiser/orders?commission=waiting');
  await expect(page.getByRole('heading', { name: 'My Orders', level: 1 })).toBeVisible();
  await expect(filter(page, 'Commission')).toHaveValue('waiting');
  await expect(of(page, 'WOW-0001')).toBeVisible();
  await expect(of(page, 'WOW-0002')).toHaveCount(0);
  expect(asked.some((query) => query.includes('commission=waiting'))).toBe(true);
  await expect(page.getByRole('complementary').getByRole('link', { name: 'Commissions' })).toHaveCount(0);

  await filter(page, 'Commission').selectOption('Not done yet');
  await expect(page).toHaveURL('/advertiser/orders?commission=not_done');
  await expect(of(page, 'WOW-0002')).toBeVisible();
  await filter(page, 'Commission').selectOption('All Commissions');
  await expect(of(page, 'WOW-0001')).toBeVisible();
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`all of the orders are there, page after page, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openPanel(page, '/advertiser/orders', Array.from({ length: 2 * PAGE + 3 }, (_, n) => row(n + 1, { status: n === 4 ? 'cancelled' : 'completed' })));
    const [previous, next] = ['Previous', 'Next'].map((name) => page.getByRole('main').getByRole('button', { name, exact: true }));
    await expect(of(page, 'WOW-0001')).toBeVisible();
    await expect(previous).toBeDisabled();
    await expect(page.getByText('Page 1 of 3, 53 orders')).toBeVisible();

    await next.click();
    await expect(of(page, 'WOW-0026')).toBeVisible();
    await isOnTheScreen(page.getByRole('heading', { name: 'My Orders' }));  // from its beginning
    await page.reload();
    await expect(of(page, 'WOW-0026')).toBeVisible();
    await next.click();
    await expect(of(page, 'WOW-0053')).toBeVisible();
    await expect(next).toBeDisabled();
    await previous.click();
    await expect(of(page, 'WOW-0026')).toBeVisible();

    // A filter begins at its first page, and the cancelled ones have one
    await filter(page, 'Status').selectOption('Cancelled');
    await expect(of(page, 'WOW-0005')).toBeVisible();
    await expect(page).toHaveURL('/advertiser/orders?status=cancelled');
    await expect(next).toHaveCount(0);  // it is one page
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('an address with a page that is not there any more opens the last one', async ({ page }) => {
  await openPanel(page, '/advertiser/orders?page=9', Array.from({ length: PAGE + 1 }, (_, n) => row(n + 1)));

  await expect(of(page, 'WOW-0026')).toBeVisible();
  await expect(page.getByText('Page 2 of 2, 26 orders')).toBeVisible();
});

test('what waits to be paid is once in My Orders, and has one name in the whole panel', async ({ page }) => {
  await openPanel(page, '/advertiser/orders', []);
  await expect(page.getByText('72,000g')).toHaveCount(1);
  await expect(totals(page)).toContainText('72,000g');

  await openPanel(page, '/advertiser/earnings');

  await expect(page.getByRole('region', { name: 'Your commission', exact: true })).toContainText('Waiting to be paid 72,000g');
  await expect(page.getByText('Unpaid')).toHaveCount(0);
});
