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
  admin_permissions: ['*'],
  has_seen_walkthrough: true,
  is_guild_member: true,
  avatar_url: null,
  created_at: '2026-01-01T00:00:00',
};

const MOCK_ACTIVE_SERVICE = {
  id: '00000000-0000-0000-0000-000000000010',
  name: 'Mythic+10 Carry',
  category: 'MYTHIC_PLUS',
  description: 'Full M+10 carry.',
  plain_description: 'Fast M+10 service',
  price_eu: 50000,
  price_us: 45000,
  price_kr: 0,
  price_tw: 0,
  is_active: true,
  image_url: null,
  sort_order: 1,
  default_boosters_required: 1,
  game_id: null,
  created_at: '2026-01-01T00:00:00',
  estimated_minutes: 60,
  options: [],
  game: null,
};

const MOCK_INACTIVE_SERVICE = {
  ...MOCK_ACTIVE_SERVICE,
  id: '00000000-0000-0000-0000-000000000011',
  name: 'Disabled PvP Boost',
  category: 'PVP',
  is_active: false,
};

const ALL_SERVICES = [MOCK_ACTIVE_SERVICE, MOCK_INACTIVE_SERVICE];

/**
 * Mock all API routes for admin services tests.
 * Uses the established pattern: match api.infinityboost.me hostname or /api/ prefix.
 */
async function mockAdminApis(page: Page, services = ALL_SERVICES) {
  const handler = async (route: Route) => {
    const url = route.request().url();
    const method = route.request().method();

    // Auth — return admin user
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

    // Bundles / marketing
    if (url.includes('/marketing/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [], flash_sales: [] }),
      });
      return;
    }

    // Single service by ID (PUT/DELETE/GET)
    if (/\/services\/[0-9a-f-]+/.test(url) && !url.includes('/image')) {
      if (method === 'PUT') {
        const body = route.request().postDataJSON();
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ ...MOCK_ACTIVE_SERVICE, ...body }),
        });
        return;
      }
      if (method === 'DELETE') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ message: 'Service deleted successfully' }),
        });
        return;
      }
      // GET single service
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_ACTIVE_SERVICE),
      });
      return;
    }

    // Service list (GET) or create (POST)
    if (url.includes('/services')) {
      if (method === 'POST') {
        const body = route.request().postDataJSON();
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            ...MOCK_ACTIVE_SERVICE,
            id: '00000000-0000-0000-0000-000000000099',
            ...body,
          }),
        });
        return;
      }
      // GET list
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(services),
      });
      return;
    }

    await route.fallback();
  };

  await page.route((url) => {
    return url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/');
  }, handler);
}

/**
 * Set admin auth token in localStorage before page load.
 */
async function setupAdminAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'fake-admin-jwt-token');
  });
}


/** The panel, with what the API says about deleting its first service. Returns what the page asks to change. */
async function openToDelete(page: Page, refusal: string | null, service: object = {}) {
  const asked: string[] = [];
  await setupAdminAuth(page);
  await mockAdminApis(page, [{ ...MOCK_ACTIVE_SERVICE, ...service }]);
  await page.route((url) => url.pathname.endsWith('/delete-check'), (route) => route.fulfill({ json: { refusal } }));
  page.on('request', (request) => {
    if (['PUT', 'DELETE'].includes(request.method())) asked.push(`${request.method()} ${request.postData() ?? ''}`.trim());
  });
  await page.goto('/admin/catalog/services');
  await page.getByRole('button', { name: 'Delete' }).click();
  return asked;
}

test.describe('Deleting a service', () => {
  const SOLD = 'This service was sold, and its orders take their name from it. Disable the service instead';

  test('that was sold offers to disable it before anybody confirms', async ({ page }) => {
    const asked = await openToDelete(page, SOLD);
    const question = page.getByRole('alertdialog', { name: 'This Service Cannot Be Deleted' });
    await expect(question).toContainText(SOLD);
    await expect(question.getByText('to confirm')).toHaveCount(0);  // it is easy to undo: nothing to type

    await question.getByRole('button', { name: 'Disable' }).click();

    await expect(question).toHaveCount(0);
    expect(asked).toEqual(['PUT {"is_active":false}']);
  });

  test('that was sold and is disabled only says it', async ({ page }) => {
    const asked = await openToDelete(page, SOLD, { is_active: false });
    const question = page.getByRole('alertdialog', { name: 'This Service Cannot Be Deleted' });
    await expect(question).toContainText('It is disabled already');

    await expect(question.getByRole('button')).toHaveText(['Close']);
    await question.getByRole('button', { name: 'Close' }).click();

    await expect(question).toHaveCount(0);
    expect(asked).toEqual([]);
  });

  test('that nobody bought deletes it', async ({ page }) => {
    const asked = await openToDelete(page, null);
    const question = page.getByRole('alertdialog', { name: 'Delete Service' });
    await question.getByRole('textbox').fill('DELETE');

    await question.getByRole('button', { name: 'Delete' }).click();

    await expect(question).toHaveCount(0);
    expect(asked).toEqual(['DELETE']);
  });

  test('that is sold while they decide says why it stays', async ({ page }) => {
    await openToDelete(page, null);
    await page.route((url) => /\/services\/[0-9a-f-]+$/.test(url.pathname), (route) => (
      route.request().method() === 'DELETE' ? route.fulfill({ status: 409, json: { detail: SOLD } }) : route.fallback()
    ));
    const question = page.getByRole('alertdialog', { name: 'Delete Service' });
    await question.getByRole('textbox').fill('DELETE');

    await question.getByRole('button', { name: 'Delete' }).click();

    await expect(page.getByText(SOLD)).toBeVisible();
  });
});

test.describe('Admin Services Tab (Story 1.5)', () => {

  test('services tab loads with service list', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Should see the active service name
    await expect(page.getByText('Mythic+10 Carry')).toBeVisible({ timeout: 10000 });
    expect(errors).toEqual([]);
  });

  test('inactive service shows disabled indicator in admin view', async ({ page }) => {
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Should see "Inactive" badge for disabled service
    await expect(page.getByText('Inactive').first()).toBeVisible({ timeout: 10000 });
  });

  test('create form opens and has required fields', async ({ page }) => {
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Click create service button
    const createBtn = page.getByRole('button', { name: /add service/i });
    await expect(createBtn).toBeVisible({ timeout: 10000 });
    await createBtn.click();

    // Verify key form fields exist
    await expect(page.locator('input[name="name"]')).toBeVisible();
    await expect(page.locator('select[name="category"]')).toBeVisible();
    await expect(page.locator('textarea[name="description"]')).toBeVisible();
    await expect(page.locator('input[name="price_eu"]')).toBeVisible();
    await expect(page.locator('input[name="price_us"]')).toBeVisible();
    await expect(page.locator('input[name="estimated_minutes"]')).toBeVisible();
    await expect(page.locator('select[name="is_active"]')).toBeVisible();
  });

  test('create form validates that at least one price must be greater than 0', async ({ page }) => {
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Open create form
    const createBtn = page.getByRole('button', { name: /add service/i });
    await expect(createBtn).toBeVisible({ timeout: 10000 });
    await createBtn.click();

    // Fill required fields but leave all prices at 0
    await page.locator('input[name="name"]').fill('Zero Price Service');
    await page.locator('textarea[name="description"]').fill('Test description');

    // Submit the form
    const submitBtn = page.getByRole('button', { name: /^create$/i });
    await submitBtn.click();

    // Should show price validation toast
    await expect(page.getByText(/at least one regional price/i)).toBeVisible({ timeout: 5000 });
  });

  test('disable button is visible for active services', async ({ page }) => {
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Should have a Disable button for the active service
    await expect(page.getByRole('button', { name: /^disable$/i }).first()).toBeVisible({ timeout: 10000 });
  });

  test('enable button is visible for inactive services', async ({ page }) => {
    await setupAdminAuth(page);
    await mockAdminApis(page);

    await page.goto('/admin/catalog/services');
    await page.waitForLoadState('networkidle');

    // Should have an Enable button for the inactive service
    await expect(page.getByRole('button', { name: /^enable$/i }).first()).toBeVisible({ timeout: 10000 });
  });
});


test.describe('Disabled service at direct URL (Story 1.5 AC#4)', () => {

  test('disabled service shows unavailable message at direct URL', async ({ page }) => {
    const errors = collectErrors(page);

    // Mock the service endpoint to return an inactive service
    await page.route((url) => {
      return url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/');
    }, async (route) => {
      const url = route.request().url();

      if (url.includes('/auth/me')) {
        await route.fulfill({ status: 401, body: 'Unauthorized' });
        return;
      }

      if (url.includes('/services/')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_INACTIVE_SERVICE),
        });
        return;
      }

      await route.fallback();
    });

    await page.goto(`/service/${MOCK_INACTIVE_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Should show unavailable message
    await expect(page.getByText(/Service Unavailable/i)).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/no longer available/i)).toBeVisible();

    // Should NOT show order button
    await expect(page.getByRole('button', { name: /order/i })).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('active service shows normal content at direct URL', async ({ page }) => {
    const errors = collectErrors(page);

    await page.route((url) => {
      return url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/');
    }, async (route) => {
      const url = route.request().url();

      if (url.includes('/auth/me')) {
        await route.fulfill({ status: 401, body: 'Unauthorized' });
        return;
      }

      if (url.includes('/services/')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_ACTIVE_SERVICE),
        });
        return;
      }

      await route.fallback();
    });

    await page.goto(`/service/${MOCK_ACTIVE_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Should show the service name
    await expect(page.getByText('Mythic+10 Carry')).toBeVisible({ timeout: 10000 });

    // Should NOT show unavailable message
    await expect(page.getByText(/Service Unavailable/i)).not.toBeVisible();

    expect(errors).toEqual([]);
  });
});
