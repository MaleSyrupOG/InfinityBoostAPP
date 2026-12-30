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
  recent_completions: [
    {
      order_id: '00000000-0000-0000-0000-000000000401',
      order_number: 'WOW-1234',
      service_name: 'Mythic+ 15 Key',
      completed_at: '2026-03-01T12:00:00',
      rating: 5,
    },
    {
      order_id: '00000000-0000-0000-0000-000000000402',
      order_number: 'WOW-1230',
      service_name: 'PvP Rating Boost',
      completed_at: '2026-02-28T10:00:00',
      rating: 4,
    },
    {
      order_id: '00000000-0000-0000-0000-000000000403',
      order_number: 'WOW-1228',
      service_name: 'Heroic Raid Clear',
      completed_at: '2026-02-27T08:00:00',
      rating: null,
    },
  ],
};

const MOCK_PERFORMANCE_EMPTY = {
  total_completions: 0,
  average_rating: null,
  review_count: 0,
  avg_response_time_minutes: null,
  acceptance_rate: null,
  recent_completions: [],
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
    await expect(page.getByText('Total Completions')).toBeVisible();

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
    await expect(page.getByText('No Performance Data Yet')).toBeVisible();
    await expect(page.getByText('Complete your first order')).toBeVisible();
    await expect(page.getByText('Browse Available Orders')).toBeVisible();

    // No misleading zero values — the metric cards should NOT be visible
    await expect(page.getByText('Total Completions')).not.toBeVisible();
    await expect(page.getByText('Average Rating')).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('recent completions list renders entries with order number and stars', async ({ page }) => {
    await setupPerformanceMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Recent Completions heading
    await expect(page.getByText('Recent Completions')).toBeVisible();

    // Entries
    await expect(page.getByText('WOW-1234')).toBeVisible();
    await expect(page.getByText('Mythic+ 15 Key')).toBeVisible();

    await expect(page.getByText('WOW-1230')).toBeVisible();
    await expect(page.getByText('PvP Rating Boost')).toBeVisible();

    await expect(page.getByText('WOW-1228')).toBeVisible();
    await expect(page.getByText('Heroic Raid Clear')).toBeVisible();

    // Entry without rating shows "no review"
    await expect(page.getByText('no review')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
