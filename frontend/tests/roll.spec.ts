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

const futureDate = new Date(Date.now() + 5 * 60 * 1000).toISOString();

function makeMockRollingOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: '00000000-0000-0000-0000-000000000100',
    order_number: 'WOW-0100',
    verification_code: 'ABC123',
    customer_id: 'cust-001',
    booster_id: null,
    advertiser_id: null,
    service_id: 'svc-001',
    status: 'rolling',
    total_gold: 100000,
    gold_paid: 0,
    selected_options: null,
    character_name: 'Rollchar',
    character_realm: 'Silvermoon',
    character_class: 'Warrior',
    faction: 'horde',
    region: 'eu',
    notes: null,
    discord_channel_id: null,
    created_at: '2026-03-01T12:00:00',
    updated_at: '2026-03-01T12:00:00',
    completed_at: null,
    payment_submitted_at: null,
    payment_rejection_reason: null,
    roll_ends_at: futureDate,
    roll_count: 2,
    service_name: 'Mythic+ 10 Carry',
    customer_discord_username: null,
    customer_discord_avatar: null,
    assembly_status: null,
    required_boosters: 1,
    current_step: null,
    order_boosters: [],
    version: 1,
    reorder_from_id: null,
    ...overrides,
  };
}

function makeMockRolls(includeMyRoll = false) {
  const rolls = [
    {
      id: 'roll-001',
      booster_id: 'booster-002',
      booster_username: 'OtherBooster',
      roll_value: 87,
      rolled_at: '2026-03-01T12:01:00',
    },
    {
      id: 'roll-002',
      booster_id: 'booster-003',
      booster_username: 'ThirdBooster',
      roll_value: 42,
      rolled_at: '2026-03-01T12:02:00',
    },
  ];

  if (includeMyRoll) {
    rolls.push({
      id: 'roll-003',
      booster_id: 'booster-001',
      booster_username: 'TestBooster',
      roll_value: 73,
      rolled_at: '2026-03-01T12:03:00',
    });
    rolls.sort((a, b) => b.roll_value - a.roll_value);
  }

  return rolls;
}

async function setupRollingMocks(
  page: Page,
  rollingOrders: unknown[] = [],
  rolls: unknown[] = [],
) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/rolling/active', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(rollingOrders),
    });
  });

  await page.route('**/orders/*/rolls', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(rolls),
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

test.describe('RollingPage — Roll UI', () => {
  test('shows "Roll for this Order" button when order is selected and not yet rolled', async ({ page }) => {
    const order = makeMockRollingOrder();
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();
    await expect(page.getByRole('button', { name: /Roll for this Order/i })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('payout amount is visible in detail panel for rolling orders (AC #1)', async ({ page }) => {
    const order = makeMockRollingOrder();
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();

    // Payout should be visible: Math.floor(100000 * 0.65) = 65000
    await expect(page.getByText('Your Payout')).toBeVisible();
    // Use the roll section's payout display (text-2xl font-bold)
    await expect(page.locator('.text-2xl.font-bold.text-green-400')).toContainText('65,000g');

    expect(errors).toEqual([]);
  });

  test('after mock roll success, shows "You Rolled: XX" state', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rollsAfter = makeMockRolls(true);

    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    // Mock roll endpoint
    await page.route('**/orders/*/roll', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      if (route.request().method() !== 'POST') return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          order_id: order.id,
          order_number: order.order_number,
          roll_value: 73,
          current_rolls: rollsAfter,
          roll_ends_at: futureDate,
        }),
      });
    });

    // After roll, update the rolls endpoint to include my roll
    let rolled = false;
    await page.route('**/orders/*/rolls', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(rolled ? rollsAfter : []),
      });
    });

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();
    await expect(page.getByRole('button', { name: /Roll for this Order/i })).toBeVisible();

    // Click roll
    rolled = true;
    await page.getByRole('button', { name: /Roll for this Order/i }).click();

    // Should show rolled state (exact match to avoid toast collision)
    await expect(page.getByText('You Rolled', { exact: true })).toBeVisible();
    await expect(page.locator('.text-4xl.font-bold.text-wow-gold')).toContainText('73');

    expect(errors).toEqual([]);
  });

  test('roll leaderboard displays ranked entries', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rolls = makeMockRolls(true);

    await setupRollingMocks(page, [order], rolls);
    const errors = collectErrors(page);

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();

    // Leaderboard should show entries
    await expect(page.getByText('3 boosters have rolled')).toBeVisible();
    // Use main content area to avoid sidebar collision
    const main = page.getByRole('main');
    await expect(main.getByText('OtherBooster')).toBeVisible();
    await expect(main.getByText('ThirdBooster')).toBeVisible();
    await expect(main.getByText('TestBooster')).toBeVisible();

    // Rank indicators
    await expect(page.getByText('#1')).toBeVisible();
    await expect(page.getByText('#2')).toBeVisible();
    await expect(page.getByText('#3')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('roll button not shown after rolling — shows result instead', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rolls = makeMockRolls(true);

    await setupRollingMocks(page, [order], rolls);
    const errors = collectErrors(page);

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();

    // Should show rolled result, NOT the roll button
    await expect(page.getByText('You Rolled')).toBeVisible();
    const rollButton = page.getByRole('button', { name: /Roll for this Order/i });
    await expect(rollButton).toBeHidden();

    expect(errors).toEqual([]);
  });

  test('empty rolls state shows "No one has rolled yet"', async ({ page }) => {
    const order = makeMockRollingOrder({ roll_count: 0 });
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/rolling');
    await page.waitForSelector('text=Orders Open for Roll');

    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByText('No one has rolled yet')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
