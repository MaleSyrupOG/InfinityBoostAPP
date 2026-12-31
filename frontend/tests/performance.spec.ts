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

const MOCK_PERFORMANCE = {
  total_completions: 47,
  average_rating: 4.7,
  review_count: 23,
  avg_response_time_minutes: 3.2,
  acceptance_rate: 0.92,
};

const MOCK_PERFORMANCE_EMPTY = {
  total_completions: 0,
  average_rating: null,
  review_count: 0,
  avg_response_time_minutes: null,
  acceptance_rate: null,
};

async function setupPerformanceMocks(
  page: Page,
  performanceData: unknown = MOCK_PERFORMANCE,
) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/my-performance', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(performanceData),
    });
  });

  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

test.describe('PerformancePage — Performance', () => {
  test('summary cards render with correct labels and formatted values', async ({ page }) => {
    await setupPerformanceMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Four summary cards
    await expect(page.getByText('47')).toBeVisible();
    await expect(page.getByText('Completed Orders')).toBeVisible();

    await expect(page.getByText('4.7', { exact: false })).toBeVisible();
    await expect(page.getByText('Average Rating')).toBeVisible();
    await expect(page.getByText('23 reviews')).toBeVisible();

    await expect(page.getByText('~3 min')).toBeVisible();
    await expect(page.getByText('Avg Response Time')).toBeVisible();

    await expect(page.getByText('92%')).toBeVisible();
    await expect(page.getByText('Acceptance Rate')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('star rating displays with one decimal precision', async ({ page }) => {
    await setupPerformanceMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Rating should show "4.7" with one decimal precision
    const ratingCard = page.locator('text=Average Rating').locator('..');
    await expect(ratingCard).toContainText('4.7');

    expect(errors).toEqual([]);
  });

  test('empty state displays when no completed orders', async ({ page }) => {
    await setupPerformanceMocks(page, MOCK_PERFORMANCE_EMPTY);
    const errors = collectErrors(page);

    await page.goto('/booster/performance');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Empty state message
    await expect(page.getByText('No Figures Yet')).toBeVisible();
    await expect(page.getByText('They start with your first completed order.')).toBeVisible();
    await expect(page.getByRole('link', { name: 'See Available Orders' })).toBeVisible();

    // No misleading zero values — the metric cards should NOT be visible
    await expect(page.getByText('Completed Orders')).not.toBeVisible();
    await expect(page.getByText('Average Rating')).not.toBeVisible();

    expect(errors).toEqual([]);
  });
});
