import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.routeWebSocket('**/ws/orders', () => {});
});

/**
 * Network errors are expected when running without a backend.
 */
function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch', 'NetworkError', 'ERR_CONNECTION_REFUSED',
    'net::ERR_', 'Load failed', 'AxiosError', 'Request failed',
    'Network Error', '401', '403', '404', '500',
    'CORS policy', 'Access-Control-Allow-Origin',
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

const MOCK_ADMIN = {
  id: 'admin-001',
  discord_id: '100003',
  discord_username: 'TestAdmin',
  discord_avatar: null,
  role: 'admin',
  roles: ['customer', 'admin'],
  is_owner: true,
  has_seen_walkthrough: true,
  is_guild_member: true,
};

const MOCK_CUSTOMER = {
  id: 'user-001',
  discord_id: '100001',
  discord_username: 'TestCustomer',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

const ORDER_ID = '00000000-0000-0000-0000-000000000050';

function makeMockOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: ORDER_ID,
    order_number: 'WOW-0050',
    verification_code: 'PAY-ABC123',
    customer_id: 'user-001',
    booster_id: null,
    advertiser_id: null,
    service_id: '00000000-0000-0000-0000-000000000099',
    service_name: 'Mythic+ 10 Carry',
    status: 'pending',
    total_gold: 50000,
    gold_paid: 0,
    character_name: 'Testchar',
    character_realm: 'Silvermoon',
    character_class: 'Warrior',
    faction: 'horde',
    region: 'eu',
    notes: null,
    selected_options: null,
    discord_channel_id: null,
    created_at: '2026-03-01T10:00:00',
    updated_at: '2026-03-01T10:00:00',
    completed_at: null,
    payment_submitted_at: '2026-03-01T11:00:00',
    payment_rejection_reason: null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
    role_template_override: null,
    customer_discord_username: 'TestCustomer',
    customer_discord_avatar: null,
    order_boosters: [],
    ...overrides,
  };
}

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

async function setupAdminAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-admin-token');
  });
}

async function mockAdminApis(page: Page, orderOverrides: Record<string, unknown> = {}) {
  const order = makeMockOrder(orderOverrides);

  // Mock auth /me
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_ADMIN),
    });
  });

  // Mock admin stats
  await page.route('**/admin/stats', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total_orders: 1, pending_orders: 1, confirmed_orders: 0,
        in_progress_orders: 0, completed_orders: 0, cancelled_orders: 0,
        total_gold_earned: 50000, orders_today: 1, total_users: 2, total_boosters: 1,
      }),
    });
  });

  // Mock orders list
  await page.route(`**/orders/${ORDER_ID}`, async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({ json: order });
  });

  await page.route('**/orders/?*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ orders: [order], total: 1, page: 1, page_size: 100 }),
    });
  });

  // Mock boosters list
  await page.route('**/admin/boosters*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  return order;
}

test.describe('Admin Payment Confirm/Reject (Story 2.5)', () => {

  test('admin sees payment submission info on order detail', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Verify payment submission panel is visible
    const panel = page.locator('.card').filter({ hasText: 'Customer Payment Submission' });
    await expect(panel).toBeVisible();
    await expect(panel.getByText('PAY-ABC123')).toBeVisible();
    await expect(panel.getByText('50,000g')).toBeVisible();

    // Verify confirm/reject buttons are present
    await expect(page.getByRole('button', { name: /confirm payment/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /reject payment/i })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('admin confirms payment advances order status', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    const order = await mockAdminApis(page);

    // Mock confirm-payment endpoint
    await page.route('**/admin/orders/*/confirm-payment', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...order, status: 'confirmed', gold_paid: 50000 }),
      });
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Click Confirm Payment button
    await page.getByRole('button', { name: /confirm payment/i }).click();

    // Confirmation dialog should appear
    await expect(page.getByText(/confirm that gold was received/i)).toBeVisible();

    // Confirm, with the code that came with the gold
    await page.getByLabel('Code that came with the gold').fill('PAY-ABC123');
    const sent = page.waitForRequest('**/confirm-payment');
    await page.getByRole('button', { name: /confirm payment/i }).last().click();
    expect((await sent).postDataJSON()).toEqual({ payment_code: 'PAY-ABC123' });

    expect(errors).toEqual([]);
  });

  test('admin rejects payment with reason', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    const order = await mockAdminApis(page);

    // Mock reject-payment endpoint
    await page.route('**/admin/orders/*/reject-payment', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          ...order,
          payment_submitted_at: null,
          payment_rejection_reason: 'Gold not received',
        }),
      });
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Click Reject Payment button
    await page.getByRole('button', { name: /reject payment/i }).click();

    // Rejection form should appear
    await expect(page.getByLabel(/rejection reason/i)).toBeVisible();

    // Fill in reason and submit
    await page.getByLabel(/rejection reason/i).fill('Gold not received');
    await page.getByRole('button', { name: /confirm rejection/i }).click();

    expect(errors).toEqual([]);
  });

  test('customer sees rejection reason on order lookup', async ({ page }) => {
    const errors = collectErrors(page);

    await page.addInitScript(() => {
      localStorage.setItem('token', 'mock-customer-token');
    });

    const rejectedOrder = makeMockOrder({
      payment_submitted_at: null,
      payment_rejection_reason: 'Gold was sent to wrong character',
    });

    // Mock auth
    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CUSTOMER),
      });
    });

    // Mock order lookup
    await page.route('**/orders/lookup/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(rejectedOrder),
      });
    });

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    // Search for order
    await page.getByPlaceholder(/enter order number/i).fill('WOW-0050');
    await page.getByRole('button', { name: /search/i }).click();

    // Wait for results
    await expect(page.getByText('WOW-0050')).toBeVisible();

    // Should show rejection banner
    await expect(page.getByText('Payment Rejected')).toBeVisible();
    await expect(page.getByText('Gold was sent to wrong character')).toBeVisible();

    // Should show payment instructions again (resubmission flow)
    await expect(page.getByText('How to Pay:')).toBeVisible();
    await expect(page.getByRole('button', { name: /mark payment as submitted/i })).toBeVisible();

    expect(errors).toEqual([]);
  });
});
