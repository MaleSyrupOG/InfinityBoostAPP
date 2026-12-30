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

const MOCK_EARNINGS = {
  pending_earnings: 450000,
  confirmed_earnings: 1200000,
  lifetime_earnings: 1650000,
  recent_entries: [
    {
      order_id: '00000000-0000-0000-0000-000000000301',
      order_number: 'WOW-1234',
      service_name: 'Mythic+ 15 Key',
      gold_amount: 195000,
      status: 'pending',
      completed_at: '2026-03-01T12:00:00',
    },
    {
      order_id: '00000000-0000-0000-0000-000000000302',
      order_number: 'WOW-1230',
      service_name: 'PvP Rating Boost',
      gold_amount: 120000,
      status: 'confirmed',
      completed_at: '2026-02-28T10:00:00',
    },
    {
      order_id: '00000000-0000-0000-0000-000000000303',
      order_number: 'WOW-1228',
      service_name: 'Heroic Raid Clear',
      gold_amount: 85000,
      status: 'confirmed',
      completed_at: '2026-02-27T08:00:00',
    },
  ],
};

const MOCK_EARNINGS_EMPTY = {
  pending_earnings: 0,
  confirmed_earnings: 0,
  lifetime_earnings: 0,
  recent_entries: [],
};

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

  await page.route('**/payments/my-payments', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(paymentsData),
    });
  });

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
    await expect(page.getByText('Pending Earnings')).toBeVisible();

    await expect(page.getByText('1,200,000g')).toBeVisible();
    await expect(page.getByText('Confirmed Earnings')).toBeVisible();

    await expect(page.getByText('1,650,000g')).toBeVisible();
    await expect(page.getByText('Lifetime Earnings')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('earnings list renders entries with order number, service, amount, status', async ({ page }) => {
    await setupEarningsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/earnings');
    await expect(page.getByRole('heading', { name: 'Earnings', exact: true })).toBeVisible();

    // Recent Earnings heading
    await expect(page.getByText('Recent Earnings')).toBeVisible();

    // First entry: WOW-1234, Mythic+ 15 Key, 195,000g, pending
    await expect(page.getByText('WOW-1234')).toBeVisible();
    await expect(page.getByText('Mythic+ 15 Key')).toBeVisible();
    await expect(page.getByText('195,000g')).toBeVisible();
    await expect(page.getByText('pending').first()).toBeVisible();

    // Second entry: confirmed
    await expect(page.getByText('WOW-1230')).toBeVisible();
    await expect(page.getByText('PvP Rating Boost')).toBeVisible();

    // Third entry
    await expect(page.getByText('WOW-1228')).toBeVisible();
    await expect(page.getByText('Heroic Raid Clear')).toBeVisible();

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
    await expect(page.getByText('No Earnings Yet')).toBeVisible();
    await expect(page.getByText('Complete orders to start earning gold')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('on a phone the button that confirms a payout is whole, and a run is read in one line', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await setupEarningsMocks(page, { ...MOCK_EARNINGS, recent_entries: [{
      ...MOCK_EARNINGS.recent_entries[0], order_number: 'RUN-12', run_number: 12, service_name: 'The Venomous Abyss Heroic', gold_amount: 154375,
    }] });
    await page.goto('/booster/earnings');

    const confirm = page.getByRole('button', { name: 'Confirm', exact: true });
    const place = (await confirm.boundingBox())!, card = (await page.locator('.card', { has: confirm }).boundingBox())!;
    expect(place.x + place.width).toBeLessThanOrEqual(card.x + card.width);
    expect((await page.getByRole('link', { name: 'RUN-12' }).boundingBox())!.height).toBeLessThan(30);
  });
});
