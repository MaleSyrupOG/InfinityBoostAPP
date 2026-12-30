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
  ],
};

const MOCK_TRENDS = {
  data: [
    { period: '2026-02-17', completions: 5, avg_rating: 4.6, avg_response_time_minutes: 3.5, earnings: 12000 },
    { period: '2026-02-24', completions: 8, avg_rating: 4.8, avg_response_time_minutes: 2.9, earnings: 18500 },
    { period: '2026-03-03', completions: 6, avg_rating: 4.5, avg_response_time_minutes: 3.1, earnings: 14200 },
  ],
  comparison: {
    completions_delta: 20.0,
    rating_delta: -2.1,
    response_time_delta: -11.4,
    earnings_delta: 18.3,
  },
  start_date: '2025-12-08',
  end_date: '2026-03-01',
  granularity: 'week',
};

const MOCK_TRENDS_EMPTY = {
  data: [],
  comparison: {
    completions_delta: null,
    rating_delta: null,
    response_time_delta: null,
    earnings_delta: null,
  },
  start_date: '2025-12-08',
  end_date: '2026-03-01',
  granularity: 'week',
};

const MOCK_PERCENTILES = {
  completions_percentile: 0.82,
  rating_percentile: 0.91,
  response_time_percentile: 0.75,
  acceptance_rate_percentile: 0.88,
  peer_count: 24,
};

async function setupTrendsMocks(
  page: Page,
  opts: {
    trends?: unknown;
    percentiles?: unknown;
    performance?: unknown;
  } = {},
) {
  const trendsData = opts.trends ?? MOCK_TRENDS;
  const percentilesData = opts.percentiles ?? MOCK_PERCENTILES;
  const performanceData = opts.performance ?? MOCK_PERFORMANCE;

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/my-performance/trends**', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(trendsData),
    });
  });

  await page.route('**/orders/my-performance/percentiles', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(percentilesData),
    });
  });

  await page.route('**/orders/my-performance', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    const url = route.request().url();
    if (url.includes('/trends') || url.includes('/percentiles')) {
      return route.fallback();
    }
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

test.describe('PerformancePage — Trends Tab', () => {
  test('trends tab renders 4 chart containers with correct titles', async ({ page }) => {
    await setupTrendsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance?tab=trends');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    await expect(page.getByText('Completions').first()).toBeVisible();
    await expect(page.getByText('Average Rating').first()).toBeVisible();
    await expect(page.getByText('Response Time').first()).toBeVisible();
    await expect(page.getByText('Earnings').first()).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('a fast booster reads each time once', async ({ page }) => {
    // The axis had a label for each half minute, and they are written in whole minutes
    const data = MOCK_TRENDS.data.map((week, at) => ({ ...week, avg_response_time_minutes: [1.2, 0.4, 1.9][at] }));
    await setupTrendsMocks(page, { trends: { ...MOCK_TRENDS, data } });
    await page.goto('/booster/performance?tab=trends');

    const times = page.getByRole('heading', { name: 'Response Time' }).locator('../..').getByText(/^~\d+ min$/);
    await expect(times.first()).toBeVisible();
    const said = await times.allTextContents();
    expect(said.length).toBeGreaterThan(1);
    expect(new Set(said).size).toBe(said.length);
  });

  test('delta badges display percentage changes', async ({ page }) => {
    await setupTrendsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance?tab=trends');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    await expect(page.getByText('+20%')).toBeVisible();
    await expect(page.getByText('+18.3%')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('percentile card renders with peer count and progress bars', async ({ page }) => {
    await setupTrendsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance?tab=trends');
    await page.waitForSelector('text=Your Rankings');

    await expect(page.getByText('vs. 24 active boosters')).toBeVisible();

    await expect(page.getByText('Completion Rate')).toBeVisible();
    await expect(page.getByText('Top 18%')).toBeVisible();

    // Percentile "Top X%" labels are unique to the percentile card
    await expect(page.getByText('Top 9%')).toBeVisible();   // rating: 0.91 → Top 9%
    await expect(page.getByText('Top 25%')).toBeVisible();  // response_time: 0.75
    await expect(page.getByText('Top 12%')).toBeVisible();  // acceptance: 0.88

    expect(errors).toEqual([]);
  });

  test('a booster without reviews has no place in the ratings', async ({ page }) => {
    await setupTrendsMocks(page, { percentiles: { ...MOCK_PERCENTILES, rating_percentile: null } });

    await page.goto('/booster/performance?tab=trends');
    await page.waitForSelector('text=Your Rankings');

    const card = page.getByRole('heading', { name: 'Your Rankings' }).locator('xpath=../..');
    await expect(card.getByText('Average Rating').locator('..')).toContainText('N/A');
    await expect(card.getByText('Completion Rate').locator('..')).toContainText('Top 18%');
  });

  test('empty trends state displays call-to-action', async ({ page }) => {
    await setupTrendsMocks(page, { trends: MOCK_TRENDS_EMPTY });
    const errors = collectErrors(page);

    await page.goto('/booster/performance?tab=trends');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    await expect(page.getByText('No trend data available for this period.')).toBeVisible();
    await expect(page.getByText('Browse Available Orders')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('tab switching between Overview and Trends preserves content', async ({ page }) => {
    await setupTrendsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Overview tab should be active by default
    await expect(page.getByText('Total Completions')).toBeVisible();

    // Click Trends tab
    await page.getByRole('button', { name: 'Trends' }).click();
    await expect(page.getByText('Completions').first()).toBeVisible();
    await expect(page.getByText('Total Completions')).not.toBeVisible();

    // Click back to Overview
    await page.getByRole('button', { name: 'Overview' }).click();
    await expect(page.getByText('Total Completions')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('date range filter shows presets and granularity toggle', async ({ page }) => {
    await setupTrendsMocks(page);
    const errors = collectErrors(page);

    await page.goto('/booster/performance?tab=trends');
    await expect(page.getByRole('heading', { name: 'Performance', exact: true })).toBeVisible();

    // Date range presets
    await expect(page.getByText('Last 4 Weeks')).toBeVisible();
    await expect(page.getByText('Last 3 Months')).toBeVisible();
    await expect(page.getByText('Last 6 Months')).toBeVisible();
    await expect(page.getByText('Year to Date')).toBeVisible();

    // Granularity toggle
    await expect(page.getByRole('button', { name: 'Weekly' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Monthly' })).toBeVisible();

    expect(errors).toEqual([]);
  });
});
