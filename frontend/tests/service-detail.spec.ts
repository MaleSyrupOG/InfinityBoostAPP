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

const MOCK_SERVICE = {
  id: '00000000-0000-0000-0000-000000000001',
  name: 'Mythic+10 Carry',
  category: 'MYTHIC_PLUS',
  description: 'Full Mythic+10 dungeon carry with loot trading.',
  plain_description: 'Fast M+10 carry service',
  price_eu: 50000,
  price_us: 45000,
  price_kr: 40000,
  price_tw: 40000,
  is_active: true,
  image_url: null,
  sort_order: 1,
  default_boosters_required: 1,
  game_id: null,
  created_at: '2026-01-01T00:00:00',
  estimated_minutes: 120,
  options: [],
  game: null,
};

/** Intercept the service detail API and return mock data. */
async function mockServiceApi(page: Page, serviceData = MOCK_SERVICE) {
  await page.route('**/services/**', async (route) => {
    if (!['fetch', 'xhr'].includes(route.request().resourceType())) return route.fallback();
    const url = route.request().url();
    if (url.includes('/services/categories')) {
      await route.fallback();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(serviceData),
    });
  });
}

/** What the page tells the search engines about the service: the offer, or nothing if it has none. */
const offered = async (page: Page) => {
  const about = (await page.locator('script[type="application/ld+json"]').allTextContents()).map((text) => JSON.parse(text));
  return about.find((one) => one['@type'] === 'Product')?.offers;
};

for (const [what, raid, price] of [
  ['a service', {}, { '@type': 'Offer', price: '50000' }],
  ['a raid', { raid_max_players: 30, raid_prices: [] }, { '@type': 'AggregateOffer', lowPrice: '50000' }],
] as const) {
  test(`${what} is not offered for nothing in a region where it is not sold`, async ({ page }) => {
    await mockServiceApi(page, { ...MOCK_SERVICE, price_us: 0, ...raid });
    await page.goto(`/service/${MOCK_SERVICE.id}`);
    await expect.poll(() => offered(page)).toMatchObject(price);

    await page.getByRole('button', { name: 'US region' }).first().click();

    await expect.poll(() => offered(page)).toBeUndefined();
    await expect.poll(async () => (await page.locator('script[type="application/ld+json"]').allTextContents()).join()).toContain(MOCK_SERVICE.name);
  });
}

test.describe('Service detail page (Story 1.2)', () => {

  test('service detail route loads without rendering errors', async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto('/service/00000000-0000-0000-0000-000000000001');
    await page.waitForLoadState('networkidle');
    expect(errors).toEqual([]);
  });

  test('detail page shows not-found state when there is no such service', async ({ page }) => {
    await page.route('http://localhost:8000/services/**', (route) => route.fulfill({ status: 404, json: { detail: 'Service not found' } }));
    await page.goto('/service/00000000-0000-0000-0000-000000000001');
    await page.waitForLoadState('networkidle');
    await expect(page.getByRole('heading', { name: /service not found/i })).toBeVisible();
    const backLink = page.getByRole('link', { name: 'Browse services' });
    await expect(backLink).toBeVisible();
  });

  test('back link preserves URL params in href', async ({ page }) => {
    await page.route('http://localhost:8000/services/**', (route) => route.fulfill({ status: 404, json: { detail: 'Service not found' } }));
    await page.goto('/service/00000000-0000-0000-0000-000000000001?game=test-game&category=RAID');
    await page.waitForLoadState('networkidle');
    const backLink = page.getByRole('link', { name: 'Browse services' });
    await expect(backLink).toBeVisible();
    const href = await backLink.getAttribute('href');
    expect(href).toContain('game=test-game');
    expect(href).toContain('category=RAID');
  });

  test('mobile viewport (375px) loads without errors', async ({ page }) => {
    const errors = collectErrors(page);
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/service/00000000-0000-0000-0000-000000000001');
    await page.waitForLoadState('networkidle');
    expect(errors).toEqual([]);
  });

  test('region selector toggles price display', async ({ page }) => {
    await mockServiceApi(page);
    await page.goto('/service/00000000-0000-0000-0000-000000000001');
    await page.waitForLoadState('networkidle');

    // Verify service loaded with EU price by default
    await expect(page.getByRole('heading', { name: 'Mythic+10 Carry' })).toBeVisible();
    await expect(page.getByText('50,000g')).toBeVisible();

    // Click US region button
    await page.getByRole('button', { name: 'US' }).click();

    // Verify US price is now shown
    await expect(page.getByText('45,000g')).toBeVisible();
    // EU button should no longer be pressed
    const euButton = page.getByRole('button', { name: 'EU' });
    await expect(euButton).toHaveAttribute('aria-pressed', 'false');

    // Switch back to EU
    await euButton.click();
    await expect(page.getByText('50,000g')).toBeVisible();
  });

  test('detail page renders service info with mocked API', async ({ page }) => {
    await mockServiceApi(page);
    await page.goto('/service/00000000-0000-0000-0000-000000000001');
    await page.waitForLoadState('networkidle');

    // Verify core service details render
    await expect(page.getByRole('heading', { name: 'Mythic+10 Carry' })).toBeVisible();
    await expect(page.getByText('Fast M+10 carry service')).toBeVisible();
    await expect(page.getByText('Mythic+', { exact: true }).first()).toBeVisible();
    await expect(page.getByText('~2h')).toBeVisible();

    // Verify breadcrumb back link
    const backLink = page.getByRole('link', { name: /back to services/i });
    await expect(backLink).toBeVisible();
  });

  test('service card on services page links to detail page', async ({ page }) => {
    // Mock both categories and services list endpoints
    await page.route('**/services/categories**', async (route) => {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          { name: 'MYTHIC_PLUS', slug: MOCK_SERVICE.category, icon: 'sword', service_count: 1 },
        ]),
      });
    });
    await page.route('**/services?**', async (route) => {
      if (!['fetch', 'xhr'].includes(route.request().resourceType())) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([MOCK_SERVICE]),
      });
    });

    await page.goto('/services?game=test-uuid');
    await page.waitForLoadState('networkidle');

    // ServiceCard should render with a link to the detail page
    const cardLink = page.locator(`a[href="/service/${MOCK_SERVICE.id}"]`);
    await expect(cardLink.first()).toBeVisible();

    // Click the card link to navigate
    await cardLink.first().click();
    await page.waitForURL(`**/service/${MOCK_SERVICE.id}`);
    expect(page.url()).toContain(`/service/${MOCK_SERVICE.id}`);
  });
});
