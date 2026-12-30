import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';
import { formatLocalTime } from '../src/utils/orderTime';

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

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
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

const ORDER_ID = '00000000-0000-0000-0000-000000000060';

function makeMockOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: ORDER_ID,
    order_number: 'WOW-0060',
    verification_code: 'PAY-SM001',
    customer_id: 'user-001',
    booster_id: null,
    advertiser_id: null,
    service_id: '00000000-0000-0000-0000-000000000099',
    service_name: 'Mythic+ 10 Carry',
    status: 'in_progress',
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
    updated_at: '2026-03-01T12:00:00',
    completed_at: null,
    payment_submitted_at: '2026-03-01T10:30:00',
    payment_rejection_reason: null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
    role_template_override: null,
    current_step: 'in_progress',
    customer_discord_username: 'TestCustomer',
    customer_discord_avatar: null,
    order_boosters: [],
    ...overrides,
  };
}

function makeMockHistory() {
  return [
    {
      id: '00000000-0000-0000-0000-000000000101',
      order_id: ORDER_ID,
      transition_type: 'status',
      from_value: null,
      to_value: 'pending',
      actor_type: 'customer',
      actor_id: 'user-001',
      actor_display_name: 'TestCustomer',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T10:00:00',
    },
    {
      id: '00000000-0000-0000-0000-000000000102',
      order_id: ORDER_ID,
      transition_type: 'status',
      from_value: 'pending',
      to_value: 'confirmed',
      actor_type: 'admin',
      actor_id: 'admin-001',
      actor_display_name: 'TestAdmin',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T11:00:00',
    },
    {
      id: '00000000-0000-0000-0000-000000000103',
      order_id: ORDER_ID,
      transition_type: 'status',
      from_value: 'confirmed',
      to_value: 'in_progress',
      actor_type: 'admin',
      actor_id: 'admin-001',
      actor_display_name: 'TestAdmin',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T12:00:00',
    },
    {
      id: '00000000-0000-0000-0000-000000000104',
      order_id: ORDER_ID,
      transition_type: 'step',
      from_value: null,
      to_value: 'waiting',
      actor_type: 'booster',
      actor_id: 'booster-001',
      actor_display_name: 'TestBooster',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T12:05:00',
    },
    {
      id: '00000000-0000-0000-0000-000000000105',
      order_id: ORDER_ID,
      transition_type: 'step',
      from_value: 'waiting',
      to_value: 'preparing',
      actor_type: 'booster',
      actor_id: 'booster-001',
      actor_display_name: 'TestBooster',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T12:10:00',
    },
    {
      id: '00000000-0000-0000-0000-000000000106',
      order_id: ORDER_ID,
      transition_type: 'step',
      from_value: 'preparing',
      to_value: 'in_progress',
      actor_type: 'booster',
      actor_id: 'booster-001',
      actor_display_name: 'TestBooster',
      reason: null,
      is_override: false,
      created_at: '2026-03-01T12:15:00',
    },
  ];
}

async function setupAdminAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-admin-token');
  });
}

async function setupCustomerAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-customer-token');
  });
}

async function mockAdminApis(page: Page, orderOverrides: Record<string, unknown> = {}) {
  const order = makeMockOrder(orderOverrides);
  const history = makeMockHistory();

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
        total_orders: 1, pending_orders: 0, confirmed_orders: 0,
        in_progress_orders: 1, completed_orders: 0, cancelled_orders: 0,
        total_gold_earned: 50000, orders_today: 1, total_users: 2, total_boosters: 1,
      }),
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

  await page.route('**/orders/*/history', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(history),
    });
  });

  await page.route('**/admin/boosters*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  return { order, history };
}

test.describe('Order Progress Tracker (Story 2.6)', () => {
  test('admin sends a refund once and can replace a lost receipt code', async ({ page }) => {
    await setupAdminAuth(page);
    const refund = { status: 'pending', amount: 50000 };
    await mockAdminApis(page, { status: 'cancelled', refund });
    const requests: unknown[] = [];
    await page.route('**/orders/*/refund/send', async route => {
      requests.push(route.request().postDataJSON());
      refund.status = 'awaiting_confirmation';
      await route.fulfill({ json: { refund, code: 'REF-00000000000' + requests.length } });
    });
    await page.goto('/admin/orders/' + ORDER_ID);
    const send = page.getByRole('button', { name: 'Generate refund code' });
    await expect(send).toBeDisabled();
    await page.getByRole('checkbox', { name: /I returned/ }).check();
    await send.click();
    await expect(page.getByText('REF-000000000001')).toBeVisible();
    await expect(send).toHaveCount(0);
    await page.reload();
    await expect(page.getByText('REF-000000000001')).toHaveCount(0);
    await page.getByRole('checkbox', { name: /Invalidate/ }).check();
    await page.getByRole('button', { name: 'Replace code' }).click();
    await expect(page.getByText('REF-000000000002')).toBeVisible();
    expect(requests).toEqual([{ amount: 50000, reissue: false }, { amount: 50000, reissue: true }]);
    // The customer confirms on another device without a WebSocket notification.
    refund.status = 'refunded';
    await expect(page.getByText('Refunded', { exact: true })).toBeVisible({ timeout: 9000 });
    await expect(page.getByText('REF-000000000002')).toHaveCount(0);
  });

  for (const view of ['panel', 'detail']) {
    test(`admin can cancel a paid order from the ${view} without issuing a refund`, async ({ page }) => {
      await setupAdminAuth(page);
      const { order, history } = await mockAdminApis(page, { status: 'confirmed', current_step: null });
      history.splice(2);
      const changes: string[] = [];
      await page.route(`**/orders/${ORDER_ID}**`, async route => {
        const request = route.request();
        if (request.method() === 'GET') return route.fallback();
        const path = new URL(request.url()).pathname;
        changes.push(request.method() + ' ' + path.slice(path.indexOf('/orders/')));
        if (request.method() !== 'PATCH' || request.postDataJSON().status !== 'cancelled') {
          return route.fulfill({ status: 403, json: { detail: 'Customer only' } });
        }
        order.status = 'cancelled';
        await route.fulfill({ json: order });
      });
      if (view === 'panel') {
        await page.goto('/admin/orders');
        await page.getByText('WOW-0060', { exact: true }).first().click();
        await page.getByRole('button', { name: 'Cancel Order', exact: true }).click();
      } else {
        await page.goto('/admin/orders/' + ORDER_ID);
        await page.getByRole('button', { name: 'Cancel', exact: true }).click();
      }
      const dialog = page.getByRole('alertdialog');
      await expect(dialog).toContainText('Cancelling does not refund in-game gold.');
      await dialog.getByRole('textbox', { name: 'Type CANCEL to confirm' }).fill('CANCEL');
      await dialog.getByRole('button', { name: 'Cancel Order', exact: true }).click();
      await expect.poll(() => changes.length).toBe(1);
      expect(changes).toEqual(['PATCH /orders/' + ORDER_ID]);
      await expect(dialog).toBeHidden();
      await expect(page.locator('span').filter({ hasText: /^Cancelled$/ }).first()).toBeVisible();
    });
  }

  test('admin panel shows the current stage separately and refreshes on a step event', async ({ page }) => {
    await setupAdminAuth(page);
    const { order } = await mockAdminApis(page, {
      current_step: 'waiting', updated_at: '2026-03-01T12:44:00', booster_id: 'booster-001',
    });
    let sendUpdate: (() => void) | undefined;
    await page.routeWebSocket('**/ws/orders', socket => {
      sendUpdate = () => socket.send(JSON.stringify({
        type: 'step_update', data: { order_id: ORDER_ID, step: 'preparing' },
      }));
    });
    await page.goto('/admin/orders');
    await page.getByText('WOW-0060', { exact: true }).first().click();
    const stage = page.getByRole('status', { name: 'Current stage' });
    await expect(stage).toContainText('Waiting to Start');
    await expect(page.getByText(formatLocalTime('2026-03-01T11:00:00'), { exact: true })).toBeVisible();
    await expect(page.getByText(formatLocalTime('2026-03-01T12:44:00'), { exact: true })).toHaveCount(0);
    await expect.poll(() => !!sendUpdate).toBe(true);
    order.current_step = 'preparing';
    sendUpdate!();
    await expect(stage).toContainText('Preparing');
    await page.getByTitle('Open full page view').click();
    await expect(page).toHaveURL(new RegExp('/admin/orders/' + ORDER_ID));
    await expect(stage).toContainText('Preparing');
  });

  test('admin order detail shows progress tracker with stages', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Progress section heading visible
    await expect(page.getByRole('heading', { name: 'Progress', exact: true })).toBeVisible();

    // Key stages should be visible (compact mode uses role=list)
    const progressList = page.getByRole('list').first();
    await expect(progressList).toBeVisible();

    // Stages are rendered as listitems
    const items = progressList.getByRole('listitem');
    await expect(items).not.toHaveCount(0);

    // Specific stage labels should be visible
    await expect(page.getByRole('listitem').getByText('Pending Payment', { exact: true })).toBeVisible();
    await expect(page.getByRole('listitem').getByText('Payment Confirmed', { exact: true })).toBeVisible();
    await expect(page.getByRole('listitem').getByText('In Progress', { exact: true })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('admin override status button shows form', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Override button should be visible
    const overrideBtn = page.getByRole('button', { name: /override status/i });
    await expect(overrideBtn).toBeVisible();

    // Click to open override form
    await overrideBtn.click();

    // Override form elements
    await expect(page.getByText('Override Order Status')).toBeVisible();
    await expect(page.getByLabel(/target status/i)).toBeVisible();
    await expect(page.getByLabel(/reason/i)).toBeVisible();

    // Current status (in_progress) should NOT appear in dropdown
    const select = page.getByLabel(/target status/i);
    const options = await select.locator('option').allTextContents();
    const nonEmptyOptions = options.filter((o) => o !== 'Select status...');
    expect(nonEmptyOptions).not.toContain('In Progress');
    // Other statuses should be available
    expect(nonEmptyOptions.length).toBeGreaterThan(0);

    expect(errors).toEqual([]);
  });

  test('admin override submits successfully', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    const { order } = await mockAdminApis(page);

    // Mock the override endpoint
    await page.route('**/admin/orders/*/override-status', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...order, status: 'completed' }),
      });
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Open override form
    await page.getByRole('button', { name: /override status/i }).click();

    // Fill in the form
    await page.getByLabel(/target status/i).selectOption('completed');
    await page.getByLabel(/reason/i).fill('Boost completed manually');

    // Submit should not be disabled
    await page.locator('form').getByRole('button', { name: /override status/i }).click();
    const submitBtn = page.getByRole('button', { name: /confirm override/i });
    await expect(submitBtn).toBeEnabled();
    await submitBtn.click();

    expect(errors).toEqual([]);
  });

  test('customer order lookup shows progress tracker', async ({ page }) => {
    const errors = collectErrors(page);
    await setupCustomerAuth(page);

    const order = makeMockOrder();
    const history = makeMockHistory();

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CUSTOMER),
      });
    });

    await page.route('**/orders/lookup/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(order),
      });
    });

    await page.route('**/orders/*/history', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(history),
      });
    });

    // Mock the review check
    await page.route('**/customers/orders/*/has-review', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_review: false }),
      });
    });

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    // Search for order
    await page.getByPlaceholder(/enter order number/i).fill('WOW-0060');
    await page.getByRole('button', { name: /search/i }).click();

    // Wait for order to render
    await expect(page.getByText('WOW-0060')).toBeVisible();

    // Progress tracker should be rendered (full mode, not compact)
    // Check for stage labels
    await expect(page.getByRole('listitem').getByText('Pending Payment', { exact: true })).toBeVisible();
    await expect(page.getByRole('listitem').getByText('Payment Confirmed', { exact: true })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('cancelled order shows cancelled state in tracker', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page, { status: 'cancelled', current_step: null });

    // Also mock history for cancelled order
    await page.route('**/orders/*/history', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: '00000000-0000-0000-0000-000000000201',
            order_id: ORDER_ID,
            transition_type: 'status',
            from_value: null,
            to_value: 'pending',
            actor_type: 'customer',
            actor_id: 'user-001',
            actor_display_name: 'TestCustomer',
            reason: null,
            is_override: false,
            created_at: '2026-03-01T10:00:00',
          },
          {
            id: '00000000-0000-0000-0000-000000000202',
            order_id: ORDER_ID,
            transition_type: 'status',
            from_value: 'pending',
            to_value: 'cancelled',
            actor_type: 'admin',
            actor_id: 'admin-001',
            actor_display_name: 'TestAdmin',
            reason: 'Customer request',
            is_override: false,
            created_at: '2026-03-01T11:00:00',
          },
        ]),
      });
    });

    await page.goto(`/admin/orders/${ORDER_ID}`);
    await page.waitForLoadState('networkidle');

    // Cancelled state shows the red banner
    await expect(page.getByText('Order Cancelled')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
