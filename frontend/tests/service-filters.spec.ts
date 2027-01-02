import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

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

const GAME_ID = '00000000-0000-0000-0000-000000000099';

const MOCK_GAME = {
  id: GAME_ID,
  name: 'World of Warcraft',
  slug: 'wow',
  subtitle: 'The War Within',
  is_active: true,
  image_url: null,
};

const MOCK_CATEGORIES = [
  { name: 'Mythic+', slug: 'MYTHIC_PLUS', icon: '\u{1F525}', service_count: 2 },
  { name: 'Raids', slug: 'RAID', icon: '\u{2694}', service_count: 1 },
];

const MOCK_SERVICES = [
  {
    id: '00000000-0000-0000-0000-000000000001',
    name: 'Mythic+10 Carry',
    category: 'MYTHIC_PLUS',
    description: 'Full Mythic+10 dungeon carry.',
    plain_description: 'Fast M+10 carry service',
    price_eu: 50000,
    price_us: 45000,
    price_kr: 40000,
    price_tw: 40000,
    is_active: true,
    image_url: null,
    sort_order: 1,
    default_boosters_required: 1,
    game_id: GAME_ID,
    created_at: '2026-01-01T00:00:00',
    estimated_minutes: 120,
    options: [],
    game: MOCK_GAME,
  },
  {
    id: '00000000-0000-0000-0000-000000000002',
    name: 'Mythic+15 Carry',
    category: 'MYTHIC_PLUS',
    description: 'Full Mythic+15 dungeon carry with loot.',
    plain_description: null,
    price_eu: 100000,
    price_us: 95000,
    price_kr: 80000,
    price_tw: 80000,
    is_active: true,
    image_url: null,
    sort_order: 2,
    default_boosters_required: 1,
    game_id: GAME_ID,
    created_at: '2026-01-01T00:00:00',
    estimated_minutes: 45,
    options: [],
    game: MOCK_GAME,
  },
  {
    id: '00000000-0000-0000-0000-000000000003',
    name: 'Heroic Raid Full Clear',
    category: 'RAID',
    description: 'Full heroic raid clear with all bosses.',
    plain_description: 'Heroic raid clear',
    price_eu: 150000,
    price_us: 140000,
    price_kr: 120000,
    price_tw: 120000,
    is_active: true,
    image_url: null,
    sort_order: 3,
    default_boosters_required: 1,
    game_id: GAME_ID,
    created_at: '2026-01-01T00:00:00',
    estimated_minutes: 180,
    options: [],
    game: MOCK_GAME,
  },
];

/** Setup API mocks for the services page. */
async function mockServicesApis(page: Page, services = MOCK_SERVICES) {
  // Route handler that intercepts all backend API requests.
  // We register separate route patterns to cover both single-segment
  // and multi-segment API paths (Playwright globs: * matches one segment,
  // ** matches multiple).
  const handler = async (route: import('@playwright/test').Route) => {
    const url = route.request().url();

    // Auth endpoint
    if (url.includes('/auth/')) {
      await route.fulfill({ status: 401, body: 'Unauthorized' });
      return;
    }

    // Games list
    if (url.includes('/games')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([MOCK_GAME]),
      });
      return;
    }

    // Categories — must check before generic /services
    if (url.includes('/services/categories')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_CATEGORIES),
      });
      return;
    }

    // Bundles
    if (url.includes('/marketing/')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ bundles: [], flash_sales: [] }),
      });
      return;
    }

    // Services list — simulate filtering
    if (url.includes('/services')) {
      const parsedUrl = new URL(url);
      const search = parsedUrl.searchParams.get('search');
      const category = parsedUrl.searchParams.get('category');
      const priceMin = parsedUrl.searchParams.get('price_min');
      const priceMax = parsedUrl.searchParams.get('price_max');

      let filtered = [...services];

      if (search) {
        const lower = search.toLowerCase();
        filtered = filtered.filter(
          (s) =>
            s.name.toLowerCase().includes(lower) ||
            s.description.toLowerCase().includes(lower) ||
            (s.plain_description || '').toLowerCase().includes(lower),
        );
      }
      if (category) {
        filtered = filtered.filter((s) => s.category === category);
      }
      if (priceMin) {
        filtered = filtered.filter((s) => s.price_eu >= Number(priceMin));
      }
      if (priceMax) {
        filtered = filtered.filter((s) => s.price_eu <= Number(priceMax));
      }

      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(filtered),
      });
      return;
    }

    // Fallback
    await route.fallback();
  };

  // Match API requests by hostname or path prefix.
  // In dev: VITE_API_URL may point to api.infinityboost.me (production API)
  // or requests may go through the /api/ proxy on localhost.
  await page.route((url) => {
    return url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/');
  }, handler);
}

/** Navigate to services page with game selected. */
async function goToServices(page: Page) {
  await page.goto(`/services?game=${GAME_ID}`);
  // Wait for the search input to confirm services view is loaded
  await page.getByLabel('Search services').waitFor({ state: 'visible', timeout: 10000 });
}

test.describe('Service filters (Story 1.3)', () => {
  test('services page loads without rendering errors', async ({ page }) => {
    const errors = collectErrors(page);
    await mockServicesApis(page);
    await goToServices(page);
    expect(errors).toEqual([]);
  });

  test('search input is visible and has placeholder', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);
    const searchInput = page.getByLabel('Search services');
    await expect(searchInput).toBeVisible();
    await expect(searchInput).toHaveAttribute('placeholder', 'Search services...');
  });

  test('search input filters displayed services', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('heroic');

    // Wait for debounce + refetch
    await page.waitForTimeout(500);
    await page.waitForLoadState('networkidle');

    // Should show only the raid service
    await expect(page.getByText('Heroic Raid Full Clear')).toBeVisible();
  });

  test('search syncs to URL params', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('mythic');

    // Wait for debounce
    await page.waitForTimeout(500);

    const url = new URL(page.url());
    expect(url.searchParams.get('search')).toBe('mythic');
  });

  test('clear search button removes search filter', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('heroic');
    await page.waitForTimeout(500);

    // Click clear button (exact match to avoid matching "Clear search filter" pill)
    const clearButton = page.getByRole('button', { name: 'Clear search', exact: true });
    await expect(clearButton).toBeVisible();
    await clearButton.click();

    await page.waitForTimeout(500);
    const url = new URL(page.url());
    expect(url.searchParams.has('search')).toBe(false);
  });

  test('no results state shows for non-matching search', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('xyznonexistent');
    await page.waitForTimeout(500);
    await page.waitForLoadState('networkidle');

    await expect(page.getByRole('heading', { name: 'No Services Match Your Filters' })).toBeVisible();
  });

  test('price range filter toggle shows inputs', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const priceButton = page.getByRole('button', { name: /price range/i });
    await priceButton.click();

    await expect(page.getByLabel('Minimum price in gold')).toBeVisible();
    await expect(page.getByLabel('Maximum price in gold')).toBeVisible();
  });

  test('price range filter syncs to URL', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    // Open price filter
    await page.getByRole('button', { name: /price range/i }).click();

    // Set max price
    const maxInput = page.getByLabel('Maximum price in gold');
    await maxInput.fill('60000');

    // Apply
    await page.getByRole('button', { name: /apply/i }).click();
    await expect.poll(() => new URL(page.url()).searchParams.get('price_max')).toBe('60000');
    await expect(page.getByRole('button', { name: /price range.*active/i })).toBeVisible();
  });

  test('filter pills show for active search filter', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('raid');
    await page.waitForTimeout(500);

    // Filter pill should appear
    await expect(page.getByText(/search:.*raid/i)).toBeVisible();
  });

  test('filter pill clear button removes that filter', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    const searchInput = page.getByLabel('Search services');
    await searchInput.fill('raid');
    await page.waitForTimeout(500);

    // Clear via the pill's X button
    await page.getByLabel('Clear search filter').click();
    await page.waitForTimeout(500);

    const url = new URL(page.url());
    expect(url.searchParams.has('search')).toBe(false);
  });

  test('region selector reflects in URL', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    // Click US region button
    const usButton = page.getByLabel('US region');
    await usButton.click();
    await page.waitForTimeout(300);

    const url = new URL(page.url());
    expect(url.searchParams.get('region')).toBe('us');
  });

  test('combined search and price filters reflected in URL', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    // Apply search
    await page.getByLabel('Search services').fill('carry');
    await page.waitForTimeout(500);

    // Apply price filter
    await page.getByRole('button', { name: /price range/i }).click();
    const minInput = page.getByLabel('Minimum price in gold');
    await minInput.fill('40000');
    await page.getByRole('button', { name: /apply/i }).click();

    // Wait for URL to update with price_min
    await page.waitForFunction(() => {
      const params = new URLSearchParams(window.location.search);
      return params.has('price_min');
    }, { timeout: 5000 });

    const url = new URL(page.url());
    expect(url.searchParams.get('search')).toBe('carry');
    expect(url.searchParams.get('price_min')).toBe('40000');
  });

  test('Clear All button resets all filters', async ({ page }) => {
    await mockServicesApis(page);
    await goToServices(page);

    // Apply search filter
    await page.getByLabel('Search services').fill('carry');

    // Wait for search to sync to URL
    await page.waitForFunction(() => {
      const params = new URLSearchParams(window.location.search);
      return params.has('search');
    }, { timeout: 5000 });

    // Open and apply price filter to get 2 active filters
    await page.getByRole('button', { name: /price range/i }).click();
    await page.getByLabel('Minimum price in gold').fill('10000');
    await page.getByRole('button', { name: /apply/i }).click();

    // Wait for URL to update with price_min
    await page.waitForFunction(() => {
      const params = new URLSearchParams(window.location.search);
      return params.has('price_min') && params.has('search');
    }, { timeout: 5000 });

    // Let React settle after the URL change
    await page.waitForTimeout(500);

    // Now we have 2+ active filters — Clear All should appear
    await expect(page.getByRole('button', { name: /clear all/i })).toBeVisible();
    await page.getByRole('button', { name: /clear all/i }).click();

    // Wait for URL to clear
    await page.waitForFunction(() => {
      const params = new URLSearchParams(window.location.search);
      return !params.has('search') && !params.has('price_min');
    }, { timeout: 5000 });

    const url = new URL(page.url());
    expect(url.searchParams.has('search')).toBe(false);
    expect(url.searchParams.has('price_min')).toBe(false);
  });

  test('a guest starting a custom order is sent to the real login', async ({ page }) => {
    await mockServicesApis(page);
    await page.route('**/auth/oauth-state', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ state: 'nonce-1' }) }));
    await page.route('https://discord.com/**', (route) => route.fulfill({ status: 200, contentType: 'text/html', body: 'discord' }));
    await page.goto(`/services?game=${GAME_ID}&category=custom_order`);

    const discord = page.waitForRequest(/discord\.com\/api\/oauth2\/authorize\?.*state=nonce-1/);
    await page.getByRole('button', { name: 'Sign In to Order' }).click();
    await discord;
  });

  test('service cards carry no invented popularity or scarcity', async ({ page }) => {
    // These first characters used to produce "Trending", "Only 2 spots left!" and "Best Seller".
    const services = MOCK_SERVICES.map((service, index) => ({ ...service, id: `${index + 4}${service.id.slice(1)}` }));
    await mockServicesApis(page, services);
    await goToServices(page);

    await expect(page.getByText(services[0].name).first()).toBeVisible();
    await expect(page.getByText(/Trending|spots left|Best Seller/)).toHaveCount(0);
  });
});
