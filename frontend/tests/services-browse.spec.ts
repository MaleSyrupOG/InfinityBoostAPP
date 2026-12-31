import { test, expect, type ConsoleMessage } from '@playwright/test';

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

function collectErrors(page: import('@playwright/test').Page) {
  const errors: string[] = [];
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error' && !isNetworkError(msg.text())) {
      errors.push(msg.text());
    }
  });
  return errors;
}

const game = (id: string, name: string) => ({ id, name, slug: id, subtitle: null, is_active: true, sort_order: 1, service_count: 0, image_url: null });

test.describe('Services page browsing (Story 1.1)', () => {
  // With one game the list opens at once (public-site.spec.ts)
  test.beforeEach(async ({ page }) => {
    await page.route('http://localhost:8000/games', (route) => route.fulfill({ json: [game('fake-uuid', 'Retail'), game('other-uuid', 'Classic')] }));
  });

  test('services page loads without rendering errors', async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto('/services');
    await page.waitForLoadState('networkidle');
    expect(errors).toEqual([]);
  });

  test('game selection view renders on initial load', async ({ page }) => {
    await page.goto('/services');
    await expect(page.getByRole('heading', { name: /choose your game/i })).toBeVisible();
  });

  test('URL params restore game and category selection', async ({ page }) => {
    // Navigate with URL params (even without backend, the UI should read them)
    await page.goto('/services?game=fake-uuid&category=MYTHIC_PLUS');
    await page.waitForLoadState('networkidle');
    // Should NOT show game selection (a game ID is in the URL)
    await expect(page.getByRole('heading', { name: /choose your game/i })).not.toBeVisible();
    // Should show services view (back button visible)
    await expect(page.getByRole('link', { name: '← Games' })).toBeVisible();
  });

  test('back to games button clears URL params', async ({ page }) => {
    await page.goto('/services?game=fake-uuid&category=RAID');
    await page.waitForLoadState('networkidle');
    const backButton = page.getByRole('link', { name: '← Games' });
    await expect(backButton).toBeVisible();
    await backButton.click();
    await expect(page).toHaveURL(/\/services$/);
  });

  test('mobile viewport renders categories vertically', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/services?game=fake-uuid');
    await page.waitForLoadState('networkidle');
    // Category nav should be present
    const nav = page.locator('nav[aria-label="Service categories"]');
    await expect(nav).toBeVisible();
  });

  test('unauthenticated access to services page works', async ({ page }) => {
    const errors = collectErrors(page);
    await page.goto('/services');
    await page.waitForLoadState('networkidle');
    // Should render without redirect or auth wall
    await expect(page.getByRole('heading', { name: /choose your game/i })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('category tabs have proper ARIA attributes', async ({ page }) => {
    await page.goto('/services?game=fake-uuid');
    await page.waitForLoadState('networkidle');
    const tablist = page.locator('[role="tablist"]');
    await expect(tablist).toBeVisible();
    const tabs = tablist.locator('[role="tab"]');
    const count = await tabs.count();
    expect(count).toBeGreaterThan(0);
    // First tab (All Services) should be selected by default
    const firstTab = tabs.first();
    await expect(firstTab).toHaveAttribute('aria-selected', 'true');
  });

  test('region selector is accessible', async ({ page }) => {
    await page.goto('/services?game=fake-uuid');
    await page.waitForLoadState('networkidle');
    const euButton = page.getByLabel('EU region');
    const usButton = page.getByLabel('US region');
    await expect(euButton).toBeVisible();
    await expect(usButton).toBeVisible();
    // EU should be pressed by default
    await expect(euButton).toHaveAttribute('aria-pressed', 'true');
  });
});
