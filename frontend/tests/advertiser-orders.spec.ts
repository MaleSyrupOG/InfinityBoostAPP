import { test, expect, type Page, type Response, type Route } from '@playwright/test';

const MOCK_ADVERTISER = {
  id: 'adv-001',
  discord_id: '100004',
  discord_username: 'TestAdvertiser',
  discord_avatar: null,
  role: 'advertiser',
  roles: ['customer', 'advertiser'],
  has_seen_walkthrough: true,
  is_guild_member: true,
};

const ORDER = {
  id: '00000000-0000-0000-0000-000000000101',
  order_number: 'WOW-0101',
  service_name: 'Mythic+ 10 Carry',
  customer_name: 'TestCustomer',
  booster_name: null,
  status: 'confirmed',
  total_gold: 50000,
  gold_paid: 50000,
  advertiser_cut: 5000,
  commission_state: 'not_done',
  commission_paid: 0,
  commission_rate: 0.1,
  commission_rate_display: '10%',
  character_name: 'Testchar',
  character_realm: 'Silvermoon',
  region: 'eu',
  faction: 'horde',
  created_at: '2026-12-20T10:00:00Z',
  completed_at: null,
};

/** What the orders endpoint answers for a given `status` filter (null when unfiltered). */
type OrdersReply = (statusFilter: string | null) => { code: number; orders?: unknown[] };

function isApiRequest(of: Route | Response): boolean {
  const type = of.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

/**
 * Opens the page of the orders. It comes back when they have their first answer: the session, the layout and the page come one
 * behind another, and in a browser that is still starting one assertion that also waited for all of that ran out of time
 * (as `openTab` in admin-errors.spec.ts).
 */
async function openMyOrders(page: Page, reply: OrdersReply) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-advertiser-token');
  });
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_ADVERTISER) });
  });
  // The page itself lives at /advertiser/orders, so only answer API calls.
  await page.route(/\/advertiser\/orders(\?.*)?$/, async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    const statusFilter = new URL(route.request().url()).searchParams.get('status');
    const { code, orders = [] } = reply(statusFilter);
    const body = code === 200
      ? { orders, total: orders.length, page: 1, page_size: 20 }
      : { detail: 'Internal Server Error' };
    await route.fulfill({ status: code, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await Promise.all([
    page.waitForResponse((response) => /\/advertiser\/orders(\?.*)?$/.test(response.url()) && isApiRequest(response)),
    page.goto('/advertiser/orders'),
  ]);
}

const statusFilter = (page: Page) => page.locator('select').filter({ hasText: 'All Statuses' });

test.describe('Advertiser: My Orders', () => {
  test('a filter with no results says so and offers to clear it', async ({ page }) => {
    await openMyOrders(page, (filter) => ({ code: 200, orders: filter ? [] : [ORDER] }));
    await expect(page.getByText('WOW-0101')).toBeVisible();

    await statusFilter(page).selectOption('completed');

    await expect(page.getByRole('heading', { name: 'No Orders Match Your Filters' })).toBeVisible();
    await expect(page.getByText('No Orders Yet')).toHaveCount(0);

    await page.getByRole('button', { name: 'Clear Filters' }).click();
    await expect(page.getByText('WOW-0101')).toBeVisible();
    await expect(statusFilter(page)).toHaveValue('');
  });

  for (const width of [390, 768, 1366]) {
    test(`the total of an order is gold, as every amount, at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await openMyOrders(page, () => ({ code: 200, orders: [ORDER] }));

      const main = page.getByRole('main'), colour = (text: string) => main.getByText(text, { exact: true }).filter({ visible: true }).evaluate((one) => getComputedStyle(one).color);
      await expect(main.getByText('50,000g', { exact: true }).filter({ visible: true })).toBeVisible();
      expect(await colour('50,000g')).toBe(await colour('5,000g'));  // their commission
    });
  }

  test('a failed load is reported as an error and can be retried', async ({ page }) => {
    let failing = true;
    await openMyOrders(page, () => (failing ? { code: 500 } : { code: 200, orders: [ORDER] }));

    await expect(page.getByRole('alert').filter({ hasText: "We couldn't load your orders." })).toBeVisible();
    await expect(page.getByText('No Orders Yet')).toHaveCount(0);

    failing = false;
    // The layout's tier card has its own "Try again" when its request fails: use this page's.
    await page.getByRole('alert').filter({ hasText: 'your orders' }).getByRole('button', { name: 'Try again' }).click();
    await expect(page.getByText('WOW-0101')).toBeVisible();
  });

  test('an advertiser with no orders is invited to book the first one', async ({ page }) => {
    await openMyOrders(page, () => ({ code: 200, orders: [] }));

    await expect(page.getByRole('heading', { name: 'No Orders Yet' })).toBeVisible();
    await expect(page.getByRole('main').getByRole('link', { name: 'Book Order' })).toHaveAttribute('href', '/advertiser/create');
    await expect(page.getByRole('button', { name: 'Clear Filters' })).toHaveCount(0);
  });
});
