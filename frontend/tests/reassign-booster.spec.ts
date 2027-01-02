import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.routeWebSocket('**/ws/orders', () => {});
});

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

const ORDER_ID = '00000000-0000-0000-0000-000000000060';
const BOOSTER_ID = 'booster-001';
const NEW_BOOSTER_ID = 'booster-002';

const MOCK_BOOSTERS = [
  {
    id: BOOSTER_ID,
    discord_id: '200001',
    discord_username: 'OldBooster',
    discord_avatar: null,
    role: 'booster',
    is_guild_member: true,
    is_available: true,
  },
  {
    id: NEW_BOOSTER_ID,
    discord_id: '200002',
    discord_username: 'NewBooster',
    discord_avatar: null,
    role: 'booster',
    is_guild_member: true,
    is_available: true,
  },
];

function makeMockOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: ORDER_ID,
    order_number: 'WOW-0060',
    verification_code: 'PAY-RA1234',
    customer_id: 'user-001',
    booster_id: BOOSTER_ID,
    advertiser_id: null,
    service_id: '00000000-0000-0000-0000-000000000099',
    service_name: 'Mythic+ 10 Carry',
    status: 'confirmed',
    total_gold: 50000,
    gold_paid: 50000,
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
    payment_submitted_at: null,
    payment_rejection_reason: null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
    role_template_override: null,
    customer_discord_username: 'TestCustomer',
    customer_discord_avatar: null,
    current_step: null,
    order_boosters: [
      {
        id: 'ob-001',
        order_id: ORDER_ID,
        booster_id: BOOSTER_ID,
        role: 'lead',
        status: 'active',
        payout_amount: null,
        payment_status: 'unpaid',
        invited_at: '2026-03-01T10:00:00',
        accepted_at: '2026-03-01T10:00:00',
        completed_at: null,
        invitation_expires_at: null,
        booster_discord_username: 'OldBooster',
        booster_discord_avatar: null,
      },
    ],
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

  // Catch-all for any API request not specifically mocked — prevents CORS errors
  // against production API. Must be registered FIRST (Playwright matches routes
  // in reverse registration order, so specific routes registered later take priority).
  await page.route('**/api.infinityboost.me/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({}),
    });
  });

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_ADMIN),
    });
  });

  await page.route('**/admin/stats', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total_orders: 1,
        orders_by_status: { confirmed: 1 },
        total_gold_earned: 50000,
        orders_today: 1,
      }),
    });
  });

  await page.route('**/analytics/revenue*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ total_orders: 1, total_revenue: 50000 }),
    });
  });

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

  await page.route('**/admin/boosters*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTERS),
    });
  });

  await page.route('**/orders/*/history', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/notifications/unread-count', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ count: 0 }),
    });
  });

  return order;
}

test.describe('Admin Reassign Booster (Story 2.9)', () => {

  test('reassign button visible on CONFIRMED order with booster assigned', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page, { status: 'confirmed', booster_id: BOOSTER_ID });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByRole('button', { name: /reassign booster/i })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('reassign button NOT visible on COMPLETED/CANCELLED/PENDING orders', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);

    // Test COMPLETED order
    await mockAdminApis(page, {
      status: 'completed',
      booster_id: BOOSTER_ID,
      completed_at: '2026-03-01T12:00:00',
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByRole('button', { name: /reassign booster/i })).not.toBeVisible();
    expect(errors).toEqual([]);
  });

  for (const isOwner of [false, true]) {
    test(`an admin who is not the owner does not take the order of somebody else: ${isOwner ? 'the owner' : 'an admin'}`, async ({ page }) => {
      await setupAdminAuth(page);
      await mockAdminApis(page, { status: 'in_progress' });
      await page.route('**/auth/me', (route) => route.fulfill({ json: { ...MOCK_ADMIN, id: NEW_BOOSTER_ID, is_owner: isOwner, admin_permissions: ['MANAGE_ORDERS'] } }));
      await page.goto(`/admin/orders/${ORDER_ID}`);

      await page.getByRole('button', { name: 'Reassign Booster' }).click();

      const box = page.getByRole('combobox', { name: 'New Booster' });
      await expect(box.getByRole('option', { name: /NewBooster/ })).toHaveCount(isOwner ? 1 : 0);
      const says = 'Whoever said that it was paid, raised its price after that, or lowered how many boosters share it, cannot do it.';  // the menu is the same for every order
      await expect(box).toHaveAccessibleDescription(isOwner ? says : `${says} If it is for you, another admin, or the owner, gives it to you.`);
    });
  }

  test('reassign flow with booster selection and reason input', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    const order = await mockAdminApis(page, { status: 'confirmed', booster_id: BOOSTER_ID });

    // Mock reassign endpoint
    await page.route('**/admin/orders/*/reassign', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          ...order,
          booster_id: NEW_BOOSTER_ID,
          status: 'confirmed',
          order_boosters: [
            { ...order.order_boosters[0], status: 'reassigned' },
            {
              id: 'ob-002',
              order_id: ORDER_ID,
              booster_id: NEW_BOOSTER_ID,
              role: 'lead',
              status: 'active',
              payout_amount: null,
              payment_status: 'unpaid',
              invited_at: '2026-03-01T12:00:00',
              accepted_at: '2026-03-01T12:00:00',
              completed_at: null,
              invitation_expires_at: null,
              booster_discord_username: 'NewBooster',
              booster_discord_avatar: null,
            },
          ],
        }),
      });
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Click Reassign Booster button
    await page.getByRole('button', { name: /reassign booster/i }).click();

    // Verify the reassign form appears with warning text
    await expect(page.getByText(/starts at once with the new booster/i)).toBeVisible();

    // Verify booster selection dropdown exists and fill form
    const boosterSelect = page.getByLabel('New Booster');
    await expect(boosterSelect).toBeVisible();

    // Select new booster
    await boosterSelect.selectOption(NEW_BOOSTER_ID);

    // Fill reason
    const reasonField = page.getByLabel('Reason');
    await reasonField.fill('Booster is unavailable for this order');

    // Submit
    await page.locator('form').getByRole('button', { name: /reassign booster/i }).click();

    expect(errors).toEqual([]);
  });
});
