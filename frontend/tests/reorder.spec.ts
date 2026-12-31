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

const MOCK_CUSTOMER = {
  id: 'customer-001',
  discord_id: '100001',
  discord_username: 'TestCustomer',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

const SERVICE_ID = '00000000-0000-0000-0000-000000000001';

function makeMockOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: '00000000-0000-0000-0000-000000000080',
    order_number: 'WOW-0080',
    verification_code: 'PAY-ABCDEF',
    customer_id: MOCK_CUSTOMER.id,
    booster_id: null,
    advertiser_id: null,
    service_id: SERVICE_ID,
    status: 'completed',
    total_gold: 50000,
    gold_paid: 50000,
    selected_options: { key_level: '15' },
    character_name: 'Thrall',
    character_realm: 'Ragnaros',
    character_class: 'shaman',
    faction: 'horde',
    region: 'eu',
    notes: null,
    discord_channel_id: null,
    created_at: '2026-03-01T12:00:00',
    updated_at: '2026-03-01T14:00:00',
    completed_at: '2026-03-01T14:00:00',
    payment_submitted_at: null,
    payment_rejection_reason: null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
    current_step: null,
    version: 1,
    reorder_from_id: null,
    ...overrides,
  };
}

function makeMockService(overrides: Record<string, unknown> = {}) {
  return {
    id: SERVICE_ID,
    name: 'Mythic+ 10 Carry',
    category: 'mythic_plus',
    description: 'Full Mythic+10 dungeon carry',
    plain_description: 'Fast Mythic+ carry service',
    price_eu: 50000,
    price_us: 45000,
    price_kr: 0,
    price_tw: 0,
    is_active: true,
    sort_order: 1,
    estimated_minutes: 30,
    default_boosters_required: 1,
    image_url: null,
    options: [],
    game: null,
    ...overrides,
  };
}

async function setupAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

async function setupDashboardMocks(page: Page, orders: Record<string, unknown>[]) {
  await setupAuth(page);

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_CUSTOMER),
    });
  });

  await page.route('**/orders/?*', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        orders,
        total: orders.length,
        page: 1,
        page_size: 50,
      }),
    });
  });

  await page.route('**/customer/characters', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/customer/favorites', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });
}

test.describe('One-Click Reorder', () => {

  test('Reorder button visible on completed orders in Dashboard', async ({ page }) => {
    const errors = collectErrors(page);

    const completedOrder = makeMockOrder({ status: 'completed', service_id: SERVICE_ID });
    const pendingOrder = makeMockOrder({
      id: '00000000-0000-0000-0000-000000000081',
      order_number: 'WOW-0081',
      status: 'pending',
      service_id: SERVICE_ID,
      verification_code: 'PAY-GHIJKL',
    });

    await setupDashboardMocks(page, [completedOrder, pendingOrder]);

    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    await page.waitForSelector('text=WOW-0080');

    // Completed order should have Reorder button
    const rows = page.locator('tr');
    const completedRow = rows.filter({ hasText: 'WOW-0080' });
    await expect(completedRow.getByText('Reorder')).toBeVisible();

    // Pending order should NOT have Reorder button
    const pendingRow = rows.filter({ hasText: 'WOW-0081' });
    await expect(pendingRow.getByText('Reorder')).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('Reorder button NOT visible on custom orders (service_id null)', async ({ page }) => {
    const errors = collectErrors(page);

    const customOrder = makeMockOrder({
      status: 'completed',
      service_id: null,
      total_gold: 0,
    });

    await setupDashboardMocks(page, [customOrder]);

    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    await page.waitForSelector('text=WOW-0080');

    const row = page.locator('tr').filter({ hasText: 'WOW-0080' });
    await expect(row.getByText('Reorder')).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('A bundle is ordered again on its own page, and only while it is on sale', async ({ page }) => {
    const errors = collectErrors(page);
    // As the API answers: the first service of the bundle, and in the notes everything that it has.
    const bundle = {
      service_name: '[BUNDLE] Weekly pack', bundle_id: 'bundle-1', selected_options: null,
      notes: '[BUNDLE ORDER: Weekly pack]\n\nIncluded services:\n- 1x Mythic+ 10 Carry\n- 1x Heroic Raid',
    };
    const orders = [
      makeMockOrder({ ...bundle, id: 'on-sale', order_number: 'WOW-0090', bundle_on_sale: true }),
      makeMockOrder({ ...bundle, id: 'over', order_number: 'WOW-0091', bundle_on_sale: false }),
      // Made before the orders kept their bundle, or the bundle was deleted later: only the notes say it.
      makeMockOrder({ ...bundle, id: 'older', order_number: 'WOW-0092', bundle_id: null, bundle_on_sale: false }),
      makeMockOrder({ ...bundle, id: 'unpaid', order_number: 'WOW-0093', status: 'pending', bundle_on_sale: true }),
    ];
    await setupDashboardMocks(page, orders);
    await page.route('**/marketing/bundles/bundle-1*', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({ json: {
        id: 'bundle-1', name: 'Weekly pack', description: 'Two runs.', image_url: null, discount_type: 'percentage',
        discount_value: 10, price: 120000, starts_at: null, ends_at: null, max_purchases: null, times_purchased: 1,
        is_available: true, game_id: null, required_boosters: 1, role_template: null, items: [],
      } });
    });

    await page.goto('/dashboard');

    const reorder = (number: string) => page.locator('tr').filter({ hasText: number }).getByRole('button', { name: 'Reorder' });
    await expect(reorder('WOW-0090')).toBeVisible();
    for (const number of ['WOW-0091', 'WOW-0092', 'WOW-0093']) await expect(reorder(number)).toHaveCount(0);

    await reorder('WOW-0090').click();
    await expect(page).toHaveURL(/\/bundle\/bundle-1\?region=eu$/);  // where the order says that it is sold
    await expect(page.getByRole('button', { name: 'Order This Bundle' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  for (const [name, bundle_id, url] of [
    ['its own page', 'bundle-1', /\/bundle\/bundle-1\?region=eu$/], ['the list of bundles if it was deleted', null, /\/services\?category=bundles$/],
  ] as const) {
    test(`An older link to order a bundle again goes to ${name}`, async ({ page }) => {
      const order = makeMockOrder({ bundle_id, notes: '[BUNDLE ORDER: Weekly pack]\n\nIncluded services:\n- 1x Heroic Raid' });
      await setupDashboardMocks(page, [order]);
      await page.route('**/marketing/**', async (route) => {
        if (!isApiRequest(route)) { await route.fallback(); return; }
        await route.fulfill({ json: { bundles: [] } });
      });
      await page.route(`**/orders/${order.id}`, async (route) => {
        if (!isApiRequest(route)) { await route.fallback(); return; }
        await route.fulfill({ json: order });
      });
      await page.route(`**/services/${SERVICE_ID}`, async (route) => {
        if (!isApiRequest(route)) { await route.fallback(); return; }
        await route.fulfill({ json: makeMockService() });
      });

      await page.goto(`/service/${SERVICE_ID}?reorder=${order.id}`);

      // Not the window of its first service, with the notes of the whole bundle in it.
      await expect(page).toHaveURL(url);
      await expect(page.getByTestId('reorder-banner')).toHaveCount(0);
    });
  }

  test('a favourite says that a team does it, because one click orders it', async ({ page }) => {
    await setupDashboardMocks(page, []);
    const favourite = {
      service_id: SERVICE_ID, character_name: 'Thrall', character_realm: 'Ragnaros', character_class: null, faction: 'horde',
      region: 'eu', selected_options: null, times_used: 3, last_used_at: null, created_at: '2026-03-01T12:00:00',
    };
    await page.route('**/customer/favorites', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({ json: [
        { ...favourite, id: 'favorite-1', name: 'Weekly', service_name: 'Heroic Raid', required_boosters: 5 },
        { ...favourite, id: 'favorite-2', name: 'Key', service_name: 'Mythic+ 10 Carry', required_boosters: 1 },
      ] });
    });

    await page.goto('/dashboard');

    await expect(page.getByText('Mythic+ 10 Carry')).toBeVisible();
    await expect(page.getByText('Team of')).toHaveText(['Team of 5 · price for the whole team']);
  });

  test('a favourite that can no longer be ordered says why', async ({ page }) => {
    const reason = "Value 9 for option 'Extra Runs' exceeds maximum 5";
    let answer = { status: 400, body: JSON.stringify({ detail: reason }) };
    await setupDashboardMocks(page, []);
    await page.route('**/customer/favorites', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([{
          id: 'favorite-1', name: 'Weekly', service_id: SERVICE_ID, service_name: 'Mythic+ 10 Carry', character_name: 'Thrall',
          character_realm: 'Ragnaros', character_class: null, faction: 'horde', region: 'eu', selected_options: { 'Extra Runs': 9 },
          times_used: 3, last_used_at: null, created_at: '2026-03-01T12:00:00',
        }]),
      });
    });
    await page.route('**/customer/favorites/favorite-1/reorder?*', async (route) => {
      await route.fulfill({ ...answer, contentType: 'application/json' });
    });

    await page.goto('/dashboard');
    const reorder = page.getByRole('button', { name: 'Reorder', exact: true });
    await reorder.click();
    await expect(page.getByText(reason)).toBeVisible();

    answer = { status: 502, body: '{}' };
    await reorder.click();
    await expect(page.getByText('Failed to create the order. Please try again.')).toBeVisible();
  });

  test('Clicking Reorder navigates to correct service page with reorder param', async ({ page }) => {
    const errors = collectErrors(page);

    const order = makeMockOrder({ status: 'completed', service_id: SERVICE_ID });

    await setupDashboardMocks(page, [order]);

    // Mock single order GET for ServiceDetail reorder fetch
    await page.route(`**/orders/${order.id}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(order),
      });
    });

    await page.route(`**/services/${SERVICE_ID}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(makeMockService()),
      });
    });

    await page.route('**/marketing/flash-sale*', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_sale: false, sale: null }),
      });
    });

    await page.route('**/marketing/affiliate/balance', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ balance: 0, has_balance: false }),
      });
    });

    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle');
    await page.waitForSelector('text=WOW-0080');

    const row = page.locator('tr').filter({ hasText: 'WOW-0080' });
    await row.getByText('Reorder').click();

    // Should navigate to service detail page
    await page.waitForURL(/\/service\/.*/, { timeout: 5000 });

    expect(errors).toEqual([]);
  });

  test('Reorder info banner visible in OrderModal when reorderData present', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAuth(page);

    const order = makeMockOrder({ status: 'completed', service_id: SERVICE_ID });
    const service = makeMockService();

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CUSTOMER),
      });
    });

    await page.route(`**/orders/${order.id}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(order),
      });
    });

    await page.route(`**/services/${SERVICE_ID}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(service),
      });
    });

    await page.route('**/marketing/flash-sale*', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_sale: false, sale: null }),
      });
    });

    await page.route('**/marketing/affiliate/balance', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ balance: 0, has_balance: false }),
      });
    });

    await page.route('**/customer/characters', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
    });

    await page.goto(`/service/${SERVICE_ID}?reorder=${order.id}`);
    await page.waitForLoadState('networkidle');

    // Wait for the reorder banner to appear in the order modal
    const banner = page.getByTestId('reorder-banner');
    await expect(banner).toBeVisible({ timeout: 10000 });
    await expect(banner).toContainText('Reordering from order WOW-0080');

    expect(errors).toEqual([]);
  });

  test('What the service no longer has is not ordered again', async ({ page }) => {
    await setupAuth(page);
    const order = makeMockOrder({
      selected_options: { key_level: '15', runs: 2, retired_option: 'yes', dungeon: 'retired', route: 'retired' },
    });
    const select = (name: string, value: unknown, is_required: boolean) => ({
      id: name, service_id: SERVICE_ID, name, option_type: 'select',
      choices: { items: [{ value, label: `+${value}`, price_modifier: 1 }] },
      min_value: null, max_value: null, price_per_unit: null, boolean_price: null, is_required, sort_order: 0,
    });
    const service = makeMockService({
      options: [
        select('key_level', 15, true),  // a number in the service, and always text in the order
        select('dungeon', 'other', true),
        select('route', 'other', false),
        { ...select('runs', null, false), option_type: 'number', choices: null },
      ],
    });
    const answers: [string, unknown][] = [
      ['**/auth/me', MOCK_CUSTOMER],
      [`**/orders/${order.id}`, order],
      [`**/services/${SERVICE_ID}`, service],
      ['**/marketing/flash-sale*', { has_sale: false, sale: null }],
      ['**/marketing/affiliate/balance', { balance: 0, has_balance: false }],
      ['**/customer/characters', []],
    ];
    for (const [url, json] of answers) {
      await page.route(url, async (route) => {
        if (!isApiRequest(route)) { await route.fallback(); return; }
        await route.fulfill({ json });
      });
    }
    let priced: unknown = null;
    await page.route(`**/services/${SERVICE_ID}/price`, async (route) => {
      priced = route.request().postDataJSON().selected_options;
      await route.fulfill({ json: { total_gold: 50000, full_price: 50000, sale_name: null } });
    });
    let ordered: unknown = null;
    await page.route(/\/orders\/?$/, async (route) => {
      if (!isApiRequest(route) || route.request().method() !== 'POST') { await route.fallback(); return; }
      ordered = route.request().postDataJSON().selected_options;
      await route.fulfill({ status: 400, json: { detail: 'Not today' } });
    });

    await page.goto(`/service/${SERVICE_ID}?reorder=${order.id}`);

    // The API refuses what it does not know, and the form does not show it.
    await expect(page.getByLabel('key_level')).toHaveValue('15', { timeout: 10000 });
    await expect.poll(() => priced).toEqual({ key_level: '15', runs: 2 });

    const submit = page.locator('form button[type="submit"]');
    await submit.click();
    await expect(page.getByText('dungeon is required')).toBeVisible();
    expect(ordered).toBeNull();

    await page.getByLabel('dungeon').selectOption('other');
    await expect(submit).toBeEnabled();
    await submit.click();
    await expect(page.getByText('Not today')).toBeVisible();
    expect(ordered).toEqual({ key_level: '15', runs: 2, dungeon: 'other' });
  });

  test('Inactive service shows unavailable message with category link', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAuth(page);

    const order = makeMockOrder({ status: 'completed', service_id: SERVICE_ID });
    const inactiveService = makeMockService({ is_active: false });

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CUSTOMER),
      });
    });

    await page.route(`**/orders/${order.id}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(order),
      });
    });

    await page.route(`**/services/${SERVICE_ID}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(inactiveService),
      });
    });

    await page.route('**/marketing/flash-sale*', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_sale: false, sale: null }),
      });
    });

    await page.goto(`/service/${SERVICE_ID}?reorder=${order.id}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('Service Unavailable')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('no longer available')).toBeVisible();

    // Should have a link to browse category services
    const browseLink = page.getByRole('link', { name: /Browse.*Services/i });
    await expect(browseLink).toBeVisible();
    const href = await browseLink.getAttribute('href');
    expect(href).toContain('/services?category=mythic_plus');

    expect(errors).toEqual([]);
  });

  test('Service not found shows appropriate message for reorder', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAuth(page);

    const fakeServiceId = '00000000-0000-0000-0000-999999999999';
    const orderId = '00000000-0000-0000-0000-000000000080';

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CUSTOMER),
      });
    });

    await page.route(`**/orders/${orderId}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(makeMockOrder()),
      });
    });

    await page.route(`**/services/${fakeServiceId}`, async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 404,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Not found' }),
      });
    });

    await page.goto(`/service/${fakeServiceId}?reorder=${orderId}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('Service Not Found')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('original service no longer exists')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
