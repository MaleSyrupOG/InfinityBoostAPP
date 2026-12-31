import { test, expect, type Page } from '@playwright/test';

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
  options: [],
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

const MOCK_CHARACTERS = [
  {
    id: 'char-001',
    name: 'Arthas',
    realm: 'Silvermoon',
    region: 'eu',
    faction: 'alliance',
    character_class: 'paladin',
    is_default: true,
  },
  {
    id: 'char-002',
    name: 'Thrall',
    realm: 'Draenor',
    region: 'us',
    faction: 'horde',
    character_class: 'shaman',
    is_default: false,
  },
];

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

async function setupAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

async function mockOrderModalApis(page: Page) {
  await page.route('**/services/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    const url = route.request().url();
    if (url.includes('/services/categories')) { await route.fallback(); return; }
    if (url.includes('/price')) { await route.fulfill({ json: { total_gold: 100000, full_price: 100000, sale_name: null } }); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_SERVICE),
    });
  });

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_USER),
    });
  });

  await page.route('**/customer/characters', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    if (route.request().method() === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CHARACTERS),
      });
    } else {
      await route.fallback();
    }
  });

  await page.route('**/marketing/affiliate/balance', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ balance: 0, has_balance: false }),
    });
  });

  await page.route('**/marketing/flash-sales/for-service/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ has_sale: false, sale: null }),
    });
  });
}

async function mockDashboardApis(page: Page) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_USER),
    });
  });

  await page.route('**/customer/characters', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    if (route.request().method() === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CHARACTERS),
      });
    } else {
      await route.fallback();
    }
  });

  await page.route('**/orders/my-orders**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/customer-experience/favorites', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });
}

test.describe('Character selector in OrderModal (Story 2.2)', () => {

  test('character selector renders saved characters when available', async ({ page }) => {
    await setupAuth(page);
    await mockOrderModalApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: /order now/i }).click();

    const selector = page.getByLabel(/saved character/i);
    await expect(selector).toBeVisible();

    // Verify characters appear in the dropdown
    const options = selector.locator('option');
    await expect(options).toHaveCount(3); // "New Character" + 2 saved chars
    await expect(options.nth(0)).toHaveText('New Character');
    await expect(options.nth(1)).toContainText('Arthas');
    await expect(options.nth(2)).toContainText('Thrall');
  });

  test('selecting a character auto-fills form fields', async ({ page }) => {
    await setupAuth(page);
    await mockOrderModalApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: /order now/i }).click();

    // Select "Arthas" character
    await page.getByLabel(/saved character/i).selectOption('char-001');

    // Verify auto-fill
    await expect(page.getByLabel(/character name/i)).toHaveValue('Arthas');
    await expect(page.getByLabel(/realm/i)).toHaveValue('Silvermoon');
    await expect(page.getByLabel(/class/i)).toHaveValue('paladin');

    // Verify Alliance faction is selected
    await expect(page.getByRole('radio', { name: 'Alliance', exact: true })).toBeChecked();
  });

  test('"New Character" clears form fields', async ({ page }) => {
    await setupAuth(page);
    await mockOrderModalApis(page);

    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await page.waitForLoadState('networkidle');

    await page.getByRole('button', { name: /order now/i }).click();

    // Select a character first
    await page.getByLabel(/saved character/i).selectOption('char-001');
    await expect(page.getByLabel(/character name/i)).toHaveValue('Arthas');

    // Select "New Character" (empty value)
    await page.getByLabel(/saved character/i).selectOption('');

    // Verify fields are cleared
    await expect(page.getByLabel(/character name/i)).toHaveValue('');
    await expect(page.getByLabel(/realm/i)).toHaveValue('');
    await expect(page.getByLabel(/class/i)).toHaveValue('');
  });
});

test.describe('Edit mode in SavedCharacters (Story 2.2)', () => {

  test('edit mode in SavedCharacters component works', async ({ page }) => {
    await setupAuth(page);
    await mockDashboardApis(page);

    // Mock PATCH endpoint for character update
    await page.route('**/customer/characters/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      if (route.request().method() === 'PATCH') {
        const body = route.request().postDataJSON();
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            ...MOCK_CHARACTERS[0],
            ...body,
          }),
        });
      } else {
        await route.fallback();
      }
    });

    await page.goto('/settings');
    await page.waitForLoadState('networkidle');

    // Verify characters are displayed
    await expect(page.getByText('Arthas')).toBeVisible();
    await expect(page.getByText('Thrall')).toBeVisible();

    // Click Edit on first character
    await page.getByRole('button', { name: /edit arthas/i }).click();

    // Verify edit form appeared with character data
    const nameInput = page.getByRole('textbox', { name: 'Name', exact: true });
    await expect(nameInput).toBeVisible();
    await expect(nameInput).toHaveValue('Arthas');

    // Verify Save and Cancel buttons are visible
    await expect(page.getByRole('button', { name: 'Save Character' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible();

    // Cancel returns to view mode
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(nameInput).not.toBeVisible();
    await expect(page.getByText('Arthas')).toBeVisible();
  });
});
