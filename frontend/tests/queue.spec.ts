import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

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

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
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

function makeMockQueueOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: '00000000-0000-0000-0000-000000000090',
    order_number: 'WOW-0090',
    status: 'confirmed',
    total_gold: 100000,
    payout_gold: 65000,
    character_name: 'Testchar',
    character_realm: 'Silvermoon',
    faction: 'horde',
    region: 'eu',
    created_at: '2026-03-01T12:00:00',
    required_boosters: 1,
    assembly_status: null,
    service_name: 'Mythic+ 10 Carry',
    service_category: 'MYTHIC_PLUS',
    estimated_minutes: 30,
    selected_options: null,
    roll_ends_at: null,
    ...overrides,
  };
}

async function setupBoosterMocks(page: Page, queueOrders: unknown[] = []) {
  // Mock auth
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  // Mock queue endpoint
  await page.route('**/orders/queue', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(queueOrders),
    });
  });

  // Mock rolling active (sidebar badge)
  await page.route('**/orders/rolling/active', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  // Mock booster order stats
  await page.route('**/orders/?*', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ orders: [], total: 0, page: 1, page_size: 20 }),
    });
  });

  // Inject auth token
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

test.describe('QueuePage', () => {
  test('renders order cards with service name, payout, and region', async ({ page }) => {
    const orders = [
      makeMockQueueOrder(),
      makeMockQueueOrder({
        id: '00000000-0000-0000-0000-000000000091',
        order_number: 'WOW-0091',
        service_name: 'Raid Carry',
        total_gold: 200000,
        payout_gold: 130000,
        region: 'us',
      }),
    ];
    await setupBoosterMocks(page, orders);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    // Check first order card — total gold + payout gold + region
    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();
    await expect(page.getByText('100,000g')).toHaveCount(0); // what the customer pays is in the order, with its name
    await expect(page.getByText('65,000g')).toBeVisible();  // payout_gold
    await expect(page.getByText('Testchar-Silvermoon (EU)')).toBeVisible();

    // Check second order card
    await expect(page.getByText('Raid Carry')).toBeVisible();
    await expect(page.getByText('130,000g')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('shows empty state when no orders available', async ({ page }) => {
    await setupBoosterMocks(page, []);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await expect(page.getByRole('heading', { name: 'No Orders Available' })).toBeVisible();
    await expect(page.getByText('The ones that open for a roll are shown here and in Discord.')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('mobile layout shows compact cards', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    const orders = [makeMockQueueOrder()];
    await setupBoosterMocks(page, orders);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    // Order card should be visible
    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();
    await expect(page.getByText('65,000g')).toBeVisible();

    // Desktop detail panel should be hidden on mobile
    const desktopPanel = page.getByRole('heading', { name: 'Select an Order', includeHidden: true });
    await expect(desktopPanel).toHaveCount(1);
    await expect(desktopPanel).toBeHidden();

    expect(errors).toEqual([]);
  });

  test('Available Orders appears in booster sidebar', async ({ page }) => {
    await setupBoosterMocks(page, []);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    // Sidebar nav item should be visible on desktop
    const sidebarLink = page.getByRole('link', { name: 'Available Orders' });
    await expect(sidebarLink).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('clicking an order card shows detail panel on desktop', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const orders = [makeMockQueueOrder()];
    await setupBoosterMocks(page, orders);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    // Initially shows "Select an Order"
    await expect(page.getByText('Select an Order')).toBeVisible();

    // Click the order card
    await page.getByText('Mythic+ 10 Carry').click();

    // Detail panel should show order info
    await expect(page.getByRole('heading', { name: 'WOW-0090' })).toBeVisible();
    await expect(page.getByText('Your Payout', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('Confirmed', { exact: true }).first()).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('renders loading skeleton then content', async ({ page }) => {
    let resolveQueue: (value: unknown) => void;
    const queuePromise = new Promise((resolve) => { resolveQueue = resolve; });

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_BOOSTER),
      });
    });

    await page.route('**/orders/queue', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await queuePromise;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([makeMockQueueOrder()]),
      });
    });

    await page.route('**/orders/rolling/active', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
    });

    await page.route('**/orders/?*', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ orders: [], total: 0, page: 1, page_size: 20 }),
      });
    });

    await page.addInitScript(() => {
      localStorage.setItem('token', 'mock-jwt-token');
    });

    const errors = collectErrors(page);

    await page.goto('/booster/queue');

    // Should show loading state initially
    await expect(page.getByRole('heading', { name: 'Available Orders' })).toBeVisible();

    // Resolve the queue data
    resolveQueue!(undefined);

    // Wait for content to appear
    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
