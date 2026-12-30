import { test, expect, type ConsoleMessage, type Page, type Route } from '@playwright/test';

function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch', 'NetworkError', 'ERR_CONNECTION_REFUSED',
    'net::ERR_', 'Load failed', 'AxiosError', 'Request failed',
    'Network Error', '401', '403', '404', '500',
    'CORS policy', 'Access-Control-Allow-Origin',
    'WebSocket error', 'WebSocket connection',
  ];
  const lower = text.toLowerCase();
  return networkPatterns.some((p) => lower.includes(p.toLowerCase()));
}

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error' && !isNetworkError(msg.text())) {
      errors.push(msg.text());
    }
  });
  return errors;
}

function isApiRequest(route: Route): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

const MOCK_BOOSTER = {
  id: 'booster-001',
  discord_id: '200001',
  discord_username: 'TestBooster',
  discord_avatar: null,
  role: 'booster',
  roles: ['customer', 'booster'],
  is_guild_member: true,
};

const MOCK_EARNINGS = { pending_earnings: 450000, on_its_way: 0, confirmed_earnings: 1200000, lifetime_earnings: 1650000 };
const MOCK_EARNINGS_EMPTY = { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 };

const MOCK_PAYMENTS = {
  total_earned: 0,
  pending: [],
  confirmed: [],
};

async function setupEarningsMocks(
  page: Page,
  earningsData: unknown = MOCK_EARNINGS,
  paymentsData: unknown = MOCK_PAYMENTS,
) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/my-earnings', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(earningsData),
    });
  });

  await page.route('**/booster-payments/my-payments', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(paymentsData),
    });
  });

  await page.route('**/booster-payments/my-history**', (route) => route.fulfill({ json: { payments: [], total: 0 } }));

  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

test.describe('EarningsPage — Earnings', () => {
  test('summary cards render with correct labels and gold formatting', async ({ page }) => {
    await setupEarningsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/earnings');
    await expect(page.getByRole('heading', { name: 'Earnings', exact: true })).toBeVisible();

    // Three summary cards with gold formatting
    await expect(page.getByText('450,000g')).toBeVisible();
    await expect(page.getByText('Not paid yet')).toBeVisible();

    await expect(page.getByText('1,200,000g')).toBeVisible();
    await expect(page.getByText('Paid', { exact: true })).toBeVisible();

    await expect(page.getByText('1,650,000g')).toBeVisible();
    await expect(page.getByText('Total', { exact: true })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('empty state displays when no earnings', async ({ page }) => {
    await setupEarningsMocks(page, MOCK_EARNINGS_EMPTY);
    const errors = collectErrors(page);

    await page.goto('/booster/earnings');
    await expect(page.getByRole('heading', { name: 'Earnings', exact: true })).toBeVisible();

    // Zero values
    await expect(page.getByText('0g').first()).toBeVisible();

    // Empty state message
    await expect(page.getByText('No Payouts Yet')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('on a phone the button that confirms a payout is whole', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await setupEarningsMocks(page, MOCK_EARNINGS, { ...MOCK_PAYMENTS, pending: [{
      id: 'p-1', amount: 154375, status: 'awaiting_confirmation', admin_name: 'Boss', created_at: '2026-12-26T10:00:00', sent_at: '2026-12-26T11:00:00', confirmed_at: null, expires_at: '2126-12-27T10:00:00',
    }] });
    await page.goto('/booster/earnings');

    const confirm = page.getByRole('button', { name: 'Confirm', exact: true });
    const place = (await confirm.boundingBox())!, card = (await page.locator('.card', { has: confirm }).boundingBox())!;
    expect(place.x + place.width).toBeLessThanOrEqual(card.x + card.width);
  });
});
