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

const MOCK_CUSTOMER = {
  id: 'customer-001',
  discord_id: '300001',
  discord_username: 'TestCustomer',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

const futureExpiry = new Date(Date.now() + 25 * 60 * 1000).toISOString();
const pastExpiry = new Date(Date.now() - 5 * 60 * 1000).toISOString();

function makeMockAssignedOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: '00000000-0000-0000-0000-000000000200',
    order_number: 'WOW-0200',
    status: 'confirmed',
    total_gold: 100000,
    character_name: 'AssignTestChar',
    character_realm: 'Silvermoon',
    character_class: 'Warrior',
    faction: 'horde',
    region: 'eu',
    notes: null,
    created_at: '2026-03-01T12:00:00',
    required_boosters: 1,
    selected_options: null,
    service_name: 'Mythic+ 10 Carry',
    service_category: 'mythic_plus',
    estimated_minutes: 30,
    payout_amount: 65000,
    invitation_expires_at: futureExpiry,
    ...overrides,
  };
}

async function setupAssignedMocks(
  page: Page,
  assignedOrders: unknown[] = [],
  mockUser: unknown = MOCK_BOOSTER,
) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(mockUser),
    });
  });

  await page.route('**/orders/assigned', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(assignedOrders),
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

  await page.route('**/orders/queue', async (route) => {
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
}

test.describe('AssignedPage — Assignment UI', () => {
  test('shows empty state when no assignments exist', async ({ page }) => {
    await setupAssignedMocks(page, []);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    await expect(page.getByText('No Pending Assignments')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('displays assigned order with payout and countdown', async ({ page }) => {
    const order = makeMockAssignedOrder();
    await setupAssignedMocks(page, [order]);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    // Order should be visible in the list
    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();
    await expect(page.getByText('WOW-0200')).toBeVisible();
    // Payout in list: 65,000g
    await expect(page.getByText('65,000g').first()).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('shows order detail panel with accept/decline buttons when clicked', async ({ page }) => {
    const order = makeMockAssignedOrder();
    await setupAssignedMocks(page, [order]);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    // Click the order
    await page.getByText('Mythic+ 10 Carry').click();

    // Detail panel should show (use .first() — responsive layout renders both desktop & mobile)
    await expect(page.getByText('AWAITING ACCEPTANCE').first()).toBeVisible();
    await expect(page.getByText('Your Payout').first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Accept Order' }).first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Decline' }).first()).toBeVisible();

    // Character info
    await expect(page.getByText('AssignTestChar').first()).toBeVisible();
    await expect(page.getByText('Silvermoon').first()).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('expired assignment shows EXPIRED badge and disables buttons', async ({ page }) => {
    const order = makeMockAssignedOrder({ invitation_expires_at: pastExpiry });
    await setupAssignedMocks(page, [order]);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    // List shows "Expired" text
    await expect(page.getByText('Expired').first()).toBeVisible();

    // Click to view detail
    await page.getByText('Mythic+ 10 Carry').click();

    // EXPIRED badge (use exact match + first to avoid strict mode with responsive layout)
    await expect(page.getByText('EXPIRED', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('Assignment Expired').first()).toBeVisible();

    // Buttons should be disabled (first — desktop panel)
    await expect(page.getByRole('button', { name: 'Accept Order' }).first()).toBeDisabled();
    await expect(page.getByRole('button', { name: 'Decline' }).first()).toBeDisabled();

    expect(errors).toEqual([]);
  });

  test('decline button shows confirmation dialog', async ({ page }) => {
    const order = makeMockAssignedOrder();
    await setupAssignedMocks(page, [order]);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    // Click order, then decline
    await page.getByText('Mythic+ 10 Carry').click();
    await page.getByRole('button', { name: 'Decline' }).click();

    // Confirmation dialog should appear
    await expect(page.getByText('Decline Assignment?')).toBeVisible();
    await expect(page.getByText('Declining frees your place for another booster.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Decline Order' })).toBeVisible();

    // Cancel closes the dialog
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByText('Decline Assignment?')).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('assignment count badge shows in sidebar', async ({ page }) => {
    const orders = [
      makeMockAssignedOrder(),
      makeMockAssignedOrder({
        id: '00000000-0000-0000-0000-000000000201',
        order_number: 'WOW-0201',
        service_name: 'Heroic Raid Carry',
      }),
    ];
    await setupAssignedMocks(page, orders);
    const errors = collectErrors(page);

    await page.goto('/booster/assigned');
    await expect(page.getByRole('heading', { name: 'Assigned', exact: true })).toBeVisible();

    // Badge should show 2 in the sidebar
    const badge = page.getByText('2').first();
    await expect(badge).toBeVisible();

    // Both orders visible in list
    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();
    await expect(page.getByText('Heroic Raid Carry')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
