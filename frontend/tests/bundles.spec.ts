import { test, expect, type Page, type ConsoleMessage, type Route } from '@playwright/test';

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

const MOCK_ADMIN_USER = {
  id: '00000000-0000-0000-0000-000000000099',
  discord_id: '999999999',
  discord_username: 'TestAdmin',
  role: 'admin',
  roles: ['customer', 'admin'],
  is_owner: true,
  has_seen_walkthrough: true,
  is_guild_member: true,
  avatar_url: null,
  created_at: '2026-01-01T00:00:00',
};

const MOCK_SERVICES = [
  {
    id: '00000000-0000-0000-0000-000000000010',
    name: 'Mythic+10 Carry',
    category: 'MYTHIC_PLUS',
    description: 'Full M+10 carry.',
    plain_description: null,
    price_eu: 50000,
    price_us: 45000,
    price_kr: 0,
    price_tw: 0,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    game_id: null,
    estimated_minutes: 60,
    options: [],
    game: null,
  },
  {
    id: '00000000-0000-0000-0000-000000000011',
    name: 'Raid Carry Normal',
    category: 'RAID',
    description: 'Normal raid carry.',
    plain_description: null,
    price_eu: 80000,
    price_us: 72000,
    price_kr: 0,
    price_tw: 0,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    game_id: null,
    estimated_minutes: 120,
    options: [],
    game: null,
  },
  {
    id: '00000000-0000-0000-0000-000000000012',
    name: 'Disabled PvP Boost',
    category: 'PVP',
    description: 'PvP boost (disabled).',
    plain_description: null,
    price_eu: 30000,
    price_us: 27000,
    price_kr: 0,
    price_tw: 0,
    is_active: false,
    image_url: null,
    sort_order: 3,
    default_boosters_required: 1,
    game_id: null,
    estimated_minutes: 45,
    options: [],
    game: null,
  },
];

const MOCK_ACTIVE_BUNDLE = {
  id: '00000000-0000-0000-0000-000000000020',
  name: 'Weekly M+ Pack',
  description: 'Get 3 M+10 runs at a discount.',
  image_url: null,
  discount_type: 'percentage',
  discount_value: 15,
  price_eu: 120000,
  price_us: 108000,
  price_kr: 0,
  price_tw: 0,
  is_active: true,
  starts_at: null,
  ends_at: null,
  max_purchases: null,
  times_purchased: 5,
  game_id: null,
  created_at: '2026-01-15T00:00:00',
  is_available: true,
  items: [
    { id: 'item-1', service_id: '00000000-0000-0000-0000-000000000010', service_name: 'Mythic+10 Carry', quantity: 3, preset_options: null },
  ],
};

const MOCK_DISABLED_SVC_BUNDLE = {
  id: '00000000-0000-0000-0000-000000000021',
  name: 'PvP+Raid Combo',
  description: 'Combined PvP and Raid boost.',
  image_url: null,
  discount_type: 'flat',
  discount_value: 20000,
  price_eu: 90000,
  price_us: 81000,
  price_kr: 0,
  price_tw: 0,
  is_active: true,
  starts_at: null,
  ends_at: null,
  max_purchases: null,
  times_purchased: 0,
  game_id: null,
  created_at: '2026-01-20T00:00:00',
  is_available: true,
  items: [
    { id: 'item-2', service_id: '00000000-0000-0000-0000-000000000011', service_name: 'Raid Carry Normal', quantity: 1, preset_options: null },
    { id: 'item-3', service_id: '00000000-0000-0000-0000-000000000012', service_name: 'Disabled PvP Boost', quantity: 1, preset_options: null },
  ],
};

const ALL_BUNDLES = [MOCK_ACTIVE_BUNDLE, MOCK_DISABLED_SVC_BUNDLE];

async function mockBundleApis(page: Page, bundles = ALL_BUNDLES) {
  const handler = async (route: Route) => {
    const url = route.request().url();
    const method = route.request().method();

    // Auth
    if (url.includes('/auth/me')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_ADMIN_USER),
      });
      return;
    }

    // Games
    if (url.includes('/games')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
      return;
    }

    // Categories
    if (url.includes('/services/categories')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([]),
      });
      return;
    }

    // Admin bundles/all
    if (url.includes('/marketing/bundles/all')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles }),
      });
      return;
    }

    // Bundle CRUD
    if (url.includes('/marketing/bundles')) {
      if (method === 'POST') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ id: '00000000-0000-0000-0000-000000000030', message: 'Bundle created successfully' }),
        });
        return;
      }
      if (method === 'PUT') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ message: 'Bundle updated successfully' }),
        });
        return;
      }
      if (method === 'DELETE') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ message: 'Bundle deleted successfully' }),
        });
        return;
      }
      // GET bundles (public)
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles }),
      });
      return;
    }

    // Other marketing
    if (url.includes('/marketing/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ flash_sales: [], events: [] }),
      });
      return;
    }

    // Services list
    if (url.includes('/services')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_SERVICES),
      });
      return;
    }

    await route.fallback();
  };

  await page.route((url) => {
    return url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/');
  }, handler);
}

async function setupAdminAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'fake-admin-jwt-token');
  });
}


test.describe('Admin Bundles (Story 1.6)', () => {

  test('bundle section loads with bundle cards', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Should see both bundles
    await expect(page.getByText('Weekly M+ Pack')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('PvP+Raid Combo')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('bundle cards show discount info', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Check discount display
    await expect(page.getByText('15% off')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('20,000g off')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('bundle cards show service count', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Check service counts
    await expect(page.getByText('1 service included')).toBeVisible({ timeout: 10000 });
    await expect(page.getByText('2 services included')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('add bundle button opens form', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: 'Create Bundle' }).click();

    // Form should open with key fields
    await expect(page.getByRole('heading', { name: 'Create Bundle' })).toBeVisible({ timeout: 5000 });
    await expect(page.getByText('Bundle Name')).toBeVisible();
    await expect(page.getByText('Discount Type')).toBeVisible();
    await expect(page.getByText('Included Services')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('bundle form shows service checkboxes', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: 'Create Bundle' }).click();
    await expect(page.getByRole('heading', { name: 'Create Bundle' })).toBeVisible({ timeout: 5000 });

    // Active services should appear as checkboxes in the form panel
    const panel = page.locator('[class*="SlidePanel"], [role="dialog"]').or(page.locator('form').filter({ hasText: 'Included Services' }));
    await expect(panel.getByText('Included Services')).toBeVisible({ timeout: 5000 });

    // Service checkboxes should be present
    const checkboxes = page.getByRole('dialog').getByRole('checkbox');
    await expect(checkboxes).toHaveCount(2, { timeout: 5000 }); // Only active services (Mythic+10, Raid)

    // Price validation hint should be visible
    await expect(page.getByText('You get a warning if the bundle does not cost less than its services')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('bundle active/inactive badge renders correctly', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Both bundles are active
    const activeBadges = page.locator('.bg-green-500\\/20.text-green-400');
    await expect(activeBadges.first()).toBeVisible({ timeout: 10000 });
    expect(errors).toEqual([]);
  });

  test('bundle edit button opens edit form', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Wait for bundle cards to render
    await expect(page.getByText('Weekly M+ Pack')).toBeVisible({ timeout: 10000 });

    // The bundle card is a bg-wow-accent div containing the bundle name and Edit button
    // Use the card container that has the bundle name text
    const bundleCard = page.locator('.bg-wow-accent').filter({ hasText: 'Weekly M+ Pack' }).first();
    await bundleCard.locator('button', { hasText: 'Edit' }).click();

    await expect(page.getByText('Edit Bundle')).toBeVisible({ timeout: 5000 });
    expect(errors).toEqual([]);
  });

  test('bundle sold count is displayed', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockBundleApis(page);

    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // MOCK_ACTIVE_BUNDLE has times_purchased=5
    await expect(page.getByText('5 sold')).toBeVisible({ timeout: 10000 });
    expect(errors).toEqual([]);
  });
});
