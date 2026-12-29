import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';
import { CLASSES } from './raids-data';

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

const MOCK_SERVICE = {
  id: '00000000-0000-0000-0000-000000000099',
  name: 'Heroic Raid Carry',
  category: 'RAID',
  description: 'Full heroic raid carry with personal loot.',
  plain_description: 'Heroic raid carry service',
  price_eu: 80000,
  price_us: 70000,
  price_kr: 60000,
  price_tw: 60000,
  is_active: true,
  image_url: null,
  sort_order: 1,
  default_boosters_required: 1,
  game_id: null,
  created_at: '2026-01-01T00:00:00',
  estimated_minutes: 180,
  options: [
    {
      id: 'opt-001',
      service_id: '00000000-0000-0000-0000-000000000099',
      name: 'Armor Stack',
      option_type: 'select',
      choices: { items: [
        { value: 'cloth', label: 'Cloth', price_modifier: 1 },
        { value: 'leather', label: 'Leather', price_modifier: 1 },
        { value: 'plate', label: 'Plate', price_modifier: 1.5 },
      ]},
      min_value: null,
      max_value: null,
      price_per_unit: null,
      boolean_price: null,
      is_required: false,
      sort_order: 1,
    },
    {
      id: 'opt-002',
      service_id: '00000000-0000-0000-0000-000000000099',
      name: 'Timed Run',
      option_type: 'boolean',
      choices: null,
      min_value: null,
      max_value: null,
      price_per_unit: null,
      boolean_price: 10000,
      is_required: false,
      sort_order: 2,
    },
  ],
  game: null,
};

const MOCK_USER = {
  id: 'user-001',
  discord_id: '123456789',
  discord_username: 'TestUser',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

/** Set up auth state in localStorage to simulate authenticated user. */
async function setupAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

/** Check if request is an API call (fetch/xhr), not a Vite module import. */
function isApiRequest(route: { request: () => { resourceType: () => string; url: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

/** Mock both service detail and auth endpoints. Filters by resourceType to avoid intercepting Vite module requests. */
async function mockApis(page: Page, serviceData = MOCK_SERVICE) {
  // Mock service detail
  await page.route('**/services/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    const url = route.request().url();
    if (url.includes('/services/categories')) {
      await route.fallback();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(url.endsWith('/price')
        ? { total_gold: serviceData.price_eu, full_price: serviceData.price_eu, sale_name: null }
        : serviceData),
    });
  });

  // Mock auth /me endpoint
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_USER),
    });
  });

  // The classes of the game: the only list is the one of the API
  await page.route('**/config/classes', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({ json: CLASSES });
  });

  // Mock affiliate balance
  await page.route('**/marketing/affiliate/balance', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ balance: 0, has_balance: false }),
    });
  });

  // Mock flash sale (no active sale)
  await page.route('**/marketing/flash-sales/for-service/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ has_sale: false, sale: null }),
    });
  });
}

test.describe('Order creation form (Story 2.1)', () => {

  test('order form renders with all fields when "Order Now" clicked', async ({ page }) => {
    const errors = collectErrors(page);
    await setupAuth(page);
    await mockApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Click Order Now button
    await page.getByRole('button', { name: /order now/i }).click();

    // Verify modal opened with form fields
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();

    // Check all expected form fields exist
    await expect(page.getByLabel(/character name/i)).toBeVisible();
    await expect(page.getByLabel(/realm/i)).toBeVisible();
    await expect(page.getByLabel(/class/i)).toBeVisible();
    await expect(page.getByText('Alliance')).toBeVisible();
    await expect(page.getByText('Horde')).toBeVisible();

    // Check service-specific options rendered inside the order modal
    const modal = page.getByLabel('Place Order');
    await expect(modal.getByText('Service Options')).toBeVisible();
    await expect(modal.getByLabel(/armor stack/i)).toBeVisible();
    await expect(modal.getByText('Timed Run')).toBeVisible();

    // No unexpected console errors
    expect(errors).toEqual([]);
  });

  test('form submission with valid data shows confirmation', async ({ page }) => {
    await setupAuth(page);
    await mockApis(page);

    // Mock order creation endpoint
    await page.route('**/orders/', async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 'order-001',
            order_number: 'WOW-0042',
            status: 'pending',
            total_gold: 80000,
            character_name: 'Arthas',
            character_realm: 'Silvermoon',
            faction: 'alliance',
            region: 'eu',
            character_class: 'paladin',
            customer_id: 'user-001',
            booster_id: null,
            advertiser_id: null,
            service_id: MOCK_SERVICE.id,
            gold_paid: 0,
            selected_options: null,
            notes: null,
            discord_channel_id: null,
            created_at: '2026-03-01T00:00:00',
            updated_at: '2026-03-01T00:00:00',
            completed_at: null,
            verification_code: 'PAY-ABC123',
            roll_ends_at: null,
            roll_count: 0,
            assembly_status: null,
            required_boosters: 1,
          }),
        });
      } else {
        await route.fallback();
      }
    });

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Open order form
    await page.getByRole('button', { name: /order now/i }).click();

    // Fill in the form
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    await page.getByLabel(/class/i).selectOption('paladin');

    // Submit the form
    await page.getByRole('button', { name: /^order for/i }).click();

    // Verify confirmation shown
    await expect(page.getByText('Order Created!')).toBeVisible();
    await expect(page.getByText('WOW-0042')).toBeVisible();

    // Verify character details summary in confirmation
    await expect(page.getByText('Arthas')).toBeVisible();
    await expect(page.getByText('Silvermoon')).toBeVisible();
    await expect(page.getByText('Pending Payment')).toBeVisible();

    // Verify "View My Orders" button exists
    await expect(page.getByRole('button', { name: /view my orders/i })).toBeVisible();
  });

  test('inline validation errors display for empty required fields', async ({ page }) => {
    await setupAuth(page);
    await mockApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Open order form
    await page.getByRole('button', { name: /order now/i }).click();

    // Clear character name (it starts empty, but make sure)
    const nameInput = page.getByLabel(/character name/i);
    await nameInput.fill('');

    // Try to submit with empty fields
    await page.getByRole('button', { name: /^order for/i }).click();

    // Verify inline error messages
    await expect(page.getByText('Character name is required')).toBeVisible();
    await expect(page.getByText('Realm is required')).toBeVisible();
  });

  test('form retains data after validation failure', async ({ page }) => {
    await setupAuth(page);
    await mockApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Open order form
    await page.getByRole('button', { name: /order now/i }).click();

    // Fill in character name but leave realm empty
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/class/i).selectOption('paladin');

    // Submit (will fail because realm is empty)
    await page.getByRole('button', { name: /^order for/i }).click();

    // Verify realm error shown
    await expect(page.getByText('Realm is required')).toBeVisible();

    // Verify previously entered data is preserved
    await expect(page.getByLabel(/character name/i)).toHaveValue('Arthas');
    await expect(page.getByLabel(/class/i)).toHaveValue('paladin');
  });

  test('loading state during submission (button disabled)', async ({ page }) => {
    await setupAuth(page);
    await mockApis(page);

    // Mock order creation with a delayed response
    await page.route('**/orders/', async (route) => {
      if (route.request().method() === 'POST') {
        // Delay response to observe loading state
        await new Promise((resolve) => setTimeout(resolve, 500));
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            id: 'order-002',
            order_number: 'WOW-0043',
            status: 'pending',
            total_gold: 80000,
            character_name: 'Thrall',
            character_realm: 'Silvermoon',
            faction: 'horde',
            region: 'eu',
            character_class: null,
            customer_id: 'user-001',
            booster_id: null,
            advertiser_id: null,
            service_id: MOCK_SERVICE.id,
            gold_paid: 0,
            selected_options: null,
            notes: null,
            discord_channel_id: null,
            created_at: '2026-03-01T00:00:00',
            updated_at: '2026-03-01T00:00:00',
            completed_at: null,
            verification_code: 'PAY-XYZ789',
            roll_ends_at: null,
            roll_count: 0,
            assembly_status: null,
            required_boosters: 1,
          }),
        });
      } else {
        await route.fallback();
      }
    });

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    // Open order form and fill required fields
    await page.getByRole('button', { name: /order now/i }).click();
    await page.getByLabel(/character name/i).fill('Thrall');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    // Switch to Horde
    await page.getByText('Horde').click();

    // Submit
    await page.getByRole('button', { name: /^order for/i }).click();

    // Verify loading state shown
    await expect(page.getByText('Creating...')).toBeVisible();

    // Wait for order confirmation
    await expect(page.getByText('Order Created!')).toBeVisible({ timeout: 5000 });
  });
});

test.describe('Payment verification code display (Story 2.3)', () => {
  const MOCK_ORDER_RESPONSE = {
    id: 'order-vc-001',
    order_number: 'WOW-0099',
    verification_code: 'PAY-TK7HW3',
    status: 'pending',
    total_gold: 80000,
    character_name: 'Arthas',
    character_realm: 'Silvermoon',
    faction: 'alliance',
    region: 'eu',
    character_class: 'paladin',
    customer_id: 'user-001',
    booster_id: null,
    advertiser_id: null,
    service_id: '00000000-0000-0000-0000-000000000099',
    gold_paid: 0,
    selected_options: null,
    notes: null,
    discord_channel_id: null,
    created_at: '2026-03-01T00:00:00',
    updated_at: '2026-03-01T00:00:00',
    completed_at: null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
  };

  async function submitOrder(page: Page) {
    await setupAuth(page);
    await mockApis(page);

    await page.route('**/orders/', async (route) => {
      if (route.request().method() === 'POST') {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_ORDER_RESPONSE),
        });
      } else {
        await route.fallback();
      }
    });

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: /order now/i }).click();
    await page.getByLabel(/character name/i).fill('Arthas');
    await page.getByLabel(/realm/i).fill('Silvermoon');
    await page.getByLabel(/class/i).selectOption('paladin');
    await page.getByRole('button', { name: /^order for/i }).click();

    await expect(page.getByText('Order Created!')).toBeVisible();
  }

  test('order confirmation displays verification code', async ({ page }) => {
    await submitOrder(page);

    // Verify the verification code section is visible
    const codeSection = page.getByLabel('Payment verification code');
    await expect(codeSection).toBeVisible();

    // Verify the code text is displayed
    await expect(codeSection.getByText('PAY-TK7HW3')).toBeVisible();

    // Verify the label text
    await expect(codeSection.getByText('Payment Verification Code:')).toBeVisible();

    // Verify copy button exists with correct aria-label
    await expect(codeSection.getByRole('button', { name: 'Copy verification code' })).toBeVisible();
  });

  test('copy button copies verification code to clipboard', async ({ page, context }) => {
    // Grant clipboard permission
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);

    await submitOrder(page);

    const codeSection = page.getByLabel('Payment verification code');
    const copyButton = codeSection.getByRole('button', { name: 'Copy verification code' });

    // Click copy button
    await copyButton.click();

    // Verify clipboard content
    const clipboardText = await page.evaluate(() => navigator.clipboard.readText());
    expect(clipboardText).toBe('PAY-TK7HW3');

    // Verify the button title changed to "Copied!"
    await expect(copyButton).toHaveAttribute('title', 'Copied!');
  });

  test('order lookup page displays verification code', async ({ page }) => {
    await setupAuth(page);

    // Mock auth /me endpoint
    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_USER),
      });
    });

    // Mock order lookup endpoint
    await page.route('**/orders/lookup/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_ORDER_RESPONSE),
      });
    });

    // Mock customer review check (order lookup page checks this)
    await page.route('**/customer/orders/*/has-review', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_review: false }),
      });
    });

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    // Enter order number and search
    await page.getByPlaceholder(/enter.*order/i).fill('WOW-0099');
    await page.getByRole('button', { name: /look.*up|search|find/i }).click();

    // Wait for order to load
    await expect(page.getByText('WOW-0099')).toBeVisible();

    // Verify verification code is displayed
    const codeSection = page.getByLabel('Payment verification code');
    await expect(codeSection).toBeVisible();
    await expect(codeSection.getByText('PAY-TK7HW3')).toBeVisible();

    // Verify copy button exists
    await expect(codeSection.getByRole('button', { name: 'Copy verification code' })).toBeVisible();
  });
});

test.describe('Payment submission (Story 2.4)', () => {
  const MOCK_PENDING_ORDER = {
    id: 'order-ps-001',
    order_number: 'WOW-0100',
    verification_code: 'PAY-ABC123',
    status: 'pending',
    total_gold: 80000,
    character_name: 'Arthas',
    character_realm: 'Silvermoon',
    faction: 'alliance',
    region: 'eu',
    character_class: 'paladin',
    customer_id: 'user-001',
    booster_id: null,
    advertiser_id: null,
    service_id: '00000000-0000-0000-0000-000000000099',
    gold_paid: 0,
    selected_options: null,
    notes: null,
    discord_channel_id: null,
    created_at: '2026-03-01T00:00:00',
    updated_at: '2026-03-01T00:00:00',
    completed_at: null,
    payment_submitted_at: null as string | null,
    roll_ends_at: null,
    roll_count: 0,
    assembly_status: null,
    required_boosters: 1,
  };

  async function setupOrderLookup(page: Page, orderData = MOCK_PENDING_ORDER) {
    await setupAuth(page);

    await page.route('**/auth/me', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_USER),
      });
    });

    await page.route('**/orders/lookup/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(orderData),
      });
    });

    await page.route('**/customer/orders/*/has-review', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ has_review: false }),
      });
    });
  }

  test('payment instructions displayed for pending order', async ({ page }) => {
    await setupOrderLookup(page);

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    await page.getByPlaceholder(/enter.*order/i).fill('WOW-0100');
    await page.getByRole('button', { name: /look.*up|search|find/i }).click();

    await expect(page.getByText('WOW-0100')).toBeVisible();

    // Verify payment instructions are displayed
    await expect(page.getByText('How to Pay:')).toBeVisible();
    await expect(page.getByText('Verification Code', { exact: true })).toBeVisible();
    await expect(page.getByLabel('Payment verification code').getByText('PAY-ABC123')).toBeVisible();
    await expect(page.getByText('80,000g', { exact: true }).first()).toBeVisible();

    // Verify the submit button is present
    await expect(page.getByRole('button', { name: /mark payment as submitted/i })).toBeVisible();
  });

  test('mark payment submitted button updates UI', async ({ page }) => {
    await setupOrderLookup(page);

    // Mock submit-payment endpoint
    await page.route('**/orders/*/submit-payment', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          ...MOCK_PENDING_ORDER,
          payment_submitted_at: '2026-03-01T14:30:00',
        }),
      });
    });

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    await page.getByPlaceholder(/enter.*order/i).fill('WOW-0100');
    await page.getByRole('button', { name: /look.*up|search|find/i }).click();

    await expect(page.getByText('WOW-0100')).toBeVisible();

    // Click mark payment submitted
    await page.getByRole('button', { name: /mark payment as submitted/i }).click();

    // Confirmation dialog should appear
    await expect(page.getByText(/are you sure/i)).toBeVisible();

    // Confirm
    await page.getByRole('button', { name: /yes, i've paid/i }).click();

    // After confirmation, should show submitted state
    await expect(page.getByText(/payment submitted/i)).toBeVisible();
    await expect(page.locator('p').filter({ hasText: /awaiting admin confirmation/i })).toBeVisible();
  });

  test('already submitted order shows submitted state', async ({ page }) => {
    const submittedOrder = {
      ...MOCK_PENDING_ORDER,
      payment_submitted_at: '2026-03-01T14:30:00',
    };
    await setupOrderLookup(page, submittedOrder);

    await page.goto('/lookup');
    await page.waitForLoadState('networkidle');

    await page.getByPlaceholder(/enter.*order/i).fill('WOW-0100');
    await page.getByRole('button', { name: /look.*up|search|find/i }).click();

    await expect(page.getByText('WOW-0100')).toBeVisible();

    // Should show submitted state, not the submit button
    await expect(page.getByText(/payment submitted/i)).toBeVisible();
    await expect(page.locator('p').filter({ hasText: /awaiting admin confirmation/i })).toBeVisible();

    // Mark Payment Submitted button should NOT be visible
    await expect(page.getByRole('button', { name: /mark payment as submitted/i })).not.toBeVisible();
  });
});
