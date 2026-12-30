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

const MOCK_QUEUE = [
  {
    id: '00000000-0000-0000-0000-000000000501',
    order_number: 'WOW-5001',
    status: 'confirmed',
    total_gold: 100000,
    payout_gold: 65000,
    character_name: 'TestChar',
    character_realm: 'Silvermoon',
    faction: 'horde',
    region: 'eu',
    created_at: '2026-03-01T12:00:00',
    required_boosters: 1,
    assembly_status: null,
    service_name: 'Mythic+ 15 Key',
    service_category: 'MYTHIC_PLUS',
    estimated_minutes: 30,
    selected_options: null,
    roll_ends_at: null,
    required_roles: null,
    filled_roles: null,
  },
];

const MOCK_RECOMMENDATIONS = [
  {
    id: '00000000-0000-0000-0000-000000000501',
    order_number: 'WOW-5001',
    status: 'confirmed',
    total_gold: 100000,
    payout_gold: 65000,
    character_name: 'TestChar',
    character_realm: 'Silvermoon',
    faction: 'horde',
    region: 'eu',
    created_at: '2026-03-01T12:00:00',
    required_boosters: 1,
    assembly_status: null,
    service_name: 'Mythic+ 15 Key',
    service_category: 'MYTHIC_PLUS',
    estimated_minutes: 30,
    selected_options: null,
    roll_ends_at: null,
    required_roles: null,
    filled_roles: null,
    match_score: 87,
    reasons: ['Specialist in Mythic+', 'Top Rated'],
  },
  {
    id: '00000000-0000-0000-0000-000000000502',
    order_number: 'WOW-5002',
    status: 'confirmed',
    total_gold: 80000,
    payout_gold: 52000,
    character_name: 'AnotherChar',
    character_realm: 'Draenor',
    faction: 'alliance',
    region: 'eu',
    created_at: '2026-03-01T14:00:00',
    required_boosters: 1,
    assembly_status: null,
    service_name: 'Heroic Raid Carry',
    service_category: 'RAID',
    estimated_minutes: 120,
    selected_options: null,
    roll_ends_at: null,
    required_roles: null,
    filled_roles: null,
    match_score: 62,
    reasons: ['Available', 'Fast Responder'],
  },
];

const MOCK_ROLE_RECOMMENDATIONS = [
  {
    id: '00000000-0000-0000-0000-000000000601',
    order_number: 'WOW-6001',
    status: 'confirmed',
    total_gold: 200000,
    payout_gold: 26000,
    character_name: 'GroupChar',
    character_realm: 'Silvermoon',
    faction: 'horde',
    region: 'eu',
    created_at: '2026-03-01T12:00:00',
    required_boosters: 5,
    assembly_status: 'recruiting',
    service_name: 'Mythic+ 20 Key Group',
    service_category: 'MYTHIC_PLUS',
    estimated_minutes: 45,
    selected_options: null,
    roll_ends_at: null,
    required_roles: { tank: 1, healer: 1, dps: 3 },
    filled_roles: { tank: 1, dps: 1 },
    match_score: 91,
    reasons: ['Role Match', 'Specialist in Mythic+'],
  },
];

async function setupQueueMocks(
  page: Page,
  opts: {
    recommendations?: unknown;
    queue?: unknown;
  } = {},
) {
  const recData = opts.recommendations ?? MOCK_RECOMMENDATIONS;
  const queueData = opts.queue ?? MOCK_QUEUE;

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/recommended**', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(recData),
    });
  });

  await page.route('**/orders/queue', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(queueData),
    });
  });

  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

test.describe('QueuePage — Recommendations', () => {
  test('recommendations section renders with match badges for established booster', async ({ page }) => {
    await setupQueueMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await page.waitForSelector('text=Recommended For You');

    // Section heading visible
    await expect(page.getByText('Recommended For You')).toBeVisible();

    // Match score badges visible
    await expect(page.getByText('87%').first()).toBeVisible();
    await expect(page.getByText('62%').first()).toBeVisible();

    // Order names visible
    await expect(page.getByText('Mythic+ 15 Key').first()).toBeVisible();
    await expect(page.getByText('Heroic Raid Carry').first()).toBeVisible();

    // Payout visible
    await expect(page.getByText('65,000g').first()).toBeVisible();

    expect(errors).toHaveLength(0);
  });

  test('reason tags display correctly', async ({ page }) => {
    await setupQueueMocks(page);

    await page.goto('/booster/queue');
    await page.waitForSelector('text=Recommended For You');

    // Reason tags from first recommendation
    await expect(page.getByText('Specialist in Mythic+').first()).toBeVisible();
    await expect(page.getByText('Top Rated').first()).toBeVisible();

    // Reason tags from second recommendation
    await expect(page.getByText('Available', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('Fast Responder').first()).toBeVisible();
  });

  test('no recommendations section for new booster (empty response)', async ({ page }) => {
    await setupQueueMocks(page, { recommendations: [] });

    await page.goto('/booster/queue');
    // Wait for queue to load instead
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    // Recommendations section should NOT be visible
    await expect(page.getByText('Recommended For You')).not.toBeVisible();

    // Queue should still render normally
    await expect(page.getByRole('heading', { name: 'Available Orders' })).toBeVisible();
  });

  test('loading skeleton during fetch', async ({ page }) => {
    // Delay the recommendations response to observe loading state
    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_BOOSTER),
      });
    });

    await page.route('**/orders/recommended**', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      // Delay response by 2 seconds
      await new Promise((resolve) => setTimeout(resolve, 2000));
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_RECOMMENDATIONS),
      });
    });

    await page.route('**/orders/queue', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_QUEUE),
      });
    });

    await page.addInitScript(() => {
      localStorage.setItem('token', 'mock-jwt-token');
    });

    await page.goto('/booster/queue');

    // Loading skeleton should be visible while recommendations are pending
    const skeleton = page.getByTestId('recommendations-skeleton');
    await expect(skeleton).toBeVisible({ timeout: 3000 });
    // Verify it has the pulse animation class
    await expect(skeleton).toHaveClass(/animate-pulse/);

    // After delay, recommendations should replace the skeleton
    await page.waitForSelector('text=Recommended For You', { timeout: 5000 });
    await expect(skeleton).not.toBeVisible();
    await expect(page.getByText('87%').first()).toBeVisible();
  });

  test('"Role Match" reason badge appears on recommendations', async ({ page }) => {
    await setupQueueMocks(page, { recommendations: MOCK_ROLE_RECOMMENDATIONS });

    await page.goto('/booster/queue');
    await page.waitForSelector('text=Recommended For You');

    // Role Match reason tag visible
    await expect(page.getByText('Role Match').first()).toBeVisible();
  });

  test('fill status badge renders for group content orders', async ({ page }) => {
    await setupQueueMocks(page, { recommendations: MOCK_ROLE_RECOMMENDATIONS });

    await page.goto('/booster/queue');
    await page.waitForSelector('text=Recommended For You');

    // Fill status visible (2 out of 5 total: tank=1 + dps=1 filled)
    await expect(page.getByText('2/5 filled').first()).toBeVisible();
  });

  test('required roles pills render on recommended orders', async ({ page }) => {
    await setupQueueMocks(page, { recommendations: MOCK_ROLE_RECOMMENDATIONS });

    await page.goto('/booster/queue');
    await page.waitForSelector('text=Recommended For You');

    // Role pills visible
    await expect(page.getByText('Tank x1').first()).toBeVisible();
    await expect(page.getByText('Healer x1').first()).toBeVisible();
    await expect(page.getByText('DPS x3').first()).toBeVisible();
  });
});

test.describe('Settings — WoW Roles', () => {
  test('WoW role checkboxes render on Settings page for booster users', async ({ page }) => {
    const MOCK_BOOSTER_FULL = {
      ...MOCK_BOOSTER,
      battle_tag: null,
      email: null,
      is_available: true,
      is_banned: false,
      ban_reason: null,
      discord_roles: null,
      referral_code: null,
      total_completed: 5,
      average_rating: 4.5,
      advertiser_tier: 'bronze',
      total_advertised_gold: 0,
      email_order_updates: true,
      email_marketing: false,
      wow_roles: ['tank', 'healer'],
      created_at: '2026-01-01T00:00:00',
      updated_at: '2026-03-01T00:00:00',
    };

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_BOOSTER_FULL),
      });
    });

    await page.addInitScript(() => {
      localStorage.setItem('token', 'mock-jwt-token');
    });

    await page.goto('/settings');
    await page.waitForSelector('text=WoW Roles');

    // Section heading visible
    await expect(page.getByRole('heading', { name: 'WoW Roles' })).toBeVisible();

    // All four role checkboxes visible
    await expect(page.getByText('Tank')).toBeVisible();
    await expect(page.getByText('Healer')).toBeVisible();
    await expect(page.getByText('Melee DPS')).toBeVisible();
    await expect(page.getByText('Ranged DPS')).toBeVisible();
  });
});
