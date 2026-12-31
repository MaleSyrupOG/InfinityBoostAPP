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
];

const futureDate = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
const pastStart = new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString();

const MOCK_ACTIVE_FLASH_SALE = {
  id: '00000000-0000-0000-0000-000000000030',
  name: 'Weekend M+ Sale',
  description: '20% off all Mythic+ services',
  banner_image_url: null,
  discount_type: 'percentage' as const,
  discount_value: 20,
  applies_to: 'all' as const,
  category: null,
  service_ids: null,
  starts_at: pastStart,
  ends_at: futureDate,
  is_active: true,
  times_used: 15,
  time_remaining_seconds: 80000,
  is_available: true,
};

const MOCK_UPCOMING_FLASH_SALE = {
  id: '00000000-0000-0000-0000-000000000031',
  name: 'Holiday Raid Sale',
  description: '30% off raids',
  banner_image_url: null,
  discount_type: 'percentage' as const,
  discount_value: 30,
  applies_to: 'category' as const,
  category: 'RAID',
  service_ids: null,
  starts_at: futureDate,
  ends_at: new Date(Date.now() + 48 * 60 * 60 * 1000).toISOString(),
  is_active: true,
  times_used: 0,
  time_remaining_seconds: 0,
  is_available: false,
};

const MOCK_EXPIRED_FLASH_SALE = {
  id: '00000000-0000-0000-0000-000000000032',
  name: 'Old Flash Sale',
  description: null,
  banner_image_url: null,
  discount_type: 'flat' as const,
  discount_value: 5000,
  applies_to: 'services' as const,
  category: null,
  service_ids: ['00000000-0000-0000-0000-000000000010'],
  starts_at: new Date(Date.now() - 48 * 60 * 60 * 1000).toISOString(),
  ends_at: new Date(Date.now() - 1 * 60 * 60 * 1000).toISOString(),
  is_active: true,
  times_used: 8,
  time_remaining_seconds: 0,
  is_available: false,
};

const ALL_FLASH_SALES = [MOCK_ACTIVE_FLASH_SALE, MOCK_UPCOMING_FLASH_SALE, MOCK_EXPIRED_FLASH_SALE];

async function setupAdminAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-admin-token');
  });
}

async function mockFlashSaleApis(page: Page, flashSales = ALL_FLASH_SALES) {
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

    if (url.includes('/admin/stats')) {
      await route.fulfill({ json: { total_orders: 0, total_gold_earned: 0, orders_today: 0, orders_by_status: {} } });
      return;
    }
    if (url.includes('/reviews')) {
      await route.fulfill({ json: [] });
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

    // Admin flash-sales/all
    if (url.includes('/marketing/flash-sales/all')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ flash_sales: flashSales }),
      });
      return;
    }

    // Flash sale for service
    if (url.includes('/marketing/flash-sales/for-service/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          has_sale: true,
          sale: MOCK_ACTIVE_FLASH_SALE,
        }),
      });
      return;
    }

    // Public flash sales
    if (url.includes('/marketing/flash-sales')) {
      if (method === 'POST') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            flash_sale: { ...MOCK_ACTIVE_FLASH_SALE, id: '00000000-0000-0000-0000-000000000040' },
          }),
        });
        return;
      }
      if (method === 'PUT') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ flash_sale: MOCK_ACTIVE_FLASH_SALE }),
        });
        return;
      }
      if (method === 'DELETE') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ message: 'Flash sale deleted' }),
        });
        return;
      }
      // GET public
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ flash_sales: flashSales.filter(s => s.is_active && new Date(s.ends_at) > new Date()) }),
      });
      return;
    }

    // Admin bundles/all
    if (url.includes('/marketing/bundles/all')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [] }),
      });
      return;
    }

    // Public bundles
    if (url.includes('/marketing/bundles')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [] }),
      });
      return;
    }

    // Admin services
    if (new URL(url).pathname === '/services/all') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_SERVICES),
      });
      return;
    }

    // Single service detail
    if (url.includes('/service/') || url.includes('/services/')) {
      const service = MOCK_SERVICES[0];
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(service),
      });
      return;
    }

    await route.abort();
  };

  await page.route(
    (url) => url.hostname === 'localhost' && url.port === '8000',
    handler,
  );
}


// ---------------------------------------------------------------------------
// Admin Flash Sales Section
// ---------------------------------------------------------------------------

test.describe('Admin Flash Sales Management', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    await setupAdminAuth(page);
    await mockFlashSaleApis(page);
  });

  test('flash sales section renders in Bundles & Sales', async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('Flash Sales')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create Flash Sale' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('flash sale cards display discount and time status', async ({ page }) => {
    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Active sale card
    await expect(page.getByText('Weekend M+ Sale')).toBeVisible();
    await expect(page.getByText('20% off', { exact: true })).toBeVisible();
    await expect(page.getByRole('article', { name: 'Weekend M+ Sale' }).getByText('On', { exact: true })).toBeVisible();

    // Upcoming sale card
    await expect(page.getByText('Holiday Raid Sale')).toBeVisible();
    await expect(page.getByText('Upcoming', { exact: true })).toBeVisible();

    // One that is over
    await expect(page.getByText('Old Flash Sale')).toBeVisible();
    await expect(page.getByText('Over', { exact: true })).toBeVisible();
  });

  test('create form opens with required fields', async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Click add button
    await page.getByRole('button', { name: 'Create Flash Sale' }).click();

    // Verify the form fields are visible
    await expect(page.getByRole('heading', { name: 'Create Flash Sale' })).toBeVisible();
    await expect(page.getByLabel('Sale Name')).toBeVisible();
    await expect(page.getByLabel('Discount Type')).toBeVisible();
    await expect(page.getByLabel('Discount Value')).toBeVisible();
    await expect(page.getByLabel('Start Time')).toBeVisible();
    await expect(page.getByLabel('End Time')).toBeVisible();
    expect(errors).toEqual([]);
  });
});


// ---------------------------------------------------------------------------
// Service Detail Flash Sale Pricing
// ---------------------------------------------------------------------------

test.describe('Service Detail Flash Sale Display', () => {
  test('service detail page shows flash sale pricing when active', async ({ page }) => {
    await page.goto('/');
    await mockFlashSaleApis(page);

    await page.goto(`/service/${MOCK_SERVICES[0].id}`);
    await page.waitForLoadState('networkidle');

    // Should show the discount badge
    await expect(page.getByText('20% off')).toBeVisible();

    // Should show original price crossed out (50K for EU)
    const priceSection = page.locator('.line-through');
    await expect(priceSection).toBeVisible();
  });
});


// ---------------------------------------------------------------------------
// Countdown Timer
// ---------------------------------------------------------------------------

test.describe('Countdown Timer', () => {
  test('countdown timer renders on active flash sale', async ({ page }) => {
    await page.goto('/');
    await setupAdminAuth(page);
    await mockFlashSaleApis(page);
    await page.goto('/admin/catalog/bundles');
    await page.waitForLoadState('networkidle');

    // Active sale should show countdown with "Ends in:" label
    await expect(page.getByText('Ends in:')).toBeVisible();
  });
});
