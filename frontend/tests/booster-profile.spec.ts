import { test, expect, type ConsoleMessage, type Page, type Route } from '@playwright/test';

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

const BOOSTER_ID = '00000000-0000-0000-0000-000000000099';

const MOCK_BOOSTER = {
  id: BOOSTER_ID,
  discord_username: 'TestBooster',
  discord_avatar: null,
  booster_bio: 'Expert M+ and Raid booster with 5 years experience.',
  booster_specialties: ['mythic_plus', 'raid', 'pvp'],
  total_completed: 42,
  average_rating: 4.8,
  is_available: true,
};

const MOCK_NEW_BOOSTER = {
  ...MOCK_BOOSTER,
  id: '00000000-0000-0000-0000-000000000100',
  discord_username: 'NewBooster',
  total_completed: 0,
  average_rating: null,
  booster_bio: null,
  booster_specialties: [],
};

const MOCK_REVIEWS = {
  reviews: [
    {
      id: '10000000-0000-0000-0000-000000000001',
      order_id: '20000000-0000-0000-0000-000000000001',
      rating: 5,
      comment: 'Amazing booster, fast and professional!',
      is_public: true,
      customer_name: 'HappyCustomer',
      booster_id: BOOSTER_ID,
      booster_name: 'TestBooster',
      service_name: 'Mythic+10 Carry',
      created_at: '2026-02-20T12:00:00',
      communication_rating: 5,
      speed_rating: 5,
      skill_rating: 4,
      would_recommend: true,
    },
    {
      id: '10000000-0000-0000-0000-000000000002',
      order_id: '20000000-0000-0000-0000-000000000002',
      rating: 4,
      comment: 'Good service, slightly delayed start.',
      is_public: true,
      customer_name: 'CasualPlayer',
      booster_id: BOOSTER_ID,
      booster_name: 'TestBooster',
      service_name: 'Heroic Raid Carry',
      created_at: '2026-02-18T15:30:00',
      communication_rating: 4,
      speed_rating: 3,
      skill_rating: 5,
      would_recommend: true,
    },
  ],
  total: 2,
  page: 1,
  page_size: 10,
};

const MOCK_EMPTY_REVIEWS = {
  reviews: [],
  total: 0,
  page: 1,
  page_size: 10,
};

async function mockBoosterApi(
  page: Page,
  boosterData: typeof MOCK_BOOSTER | typeof MOCK_NEW_BOOSTER = MOCK_BOOSTER,
  reviewsData: typeof MOCK_REVIEWS | typeof MOCK_EMPTY_REVIEWS = MOCK_REVIEWS,
) {
  await page.route(
    (url) => url.origin === 'http://localhost:8000' || url.pathname.startsWith('/api/'),
    async (route: Route) => {
      const url = route.request().url();

      // Match booster reviews endpoint
      if (url.includes('/boosters/') && url.includes('/reviews')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(reviewsData),
        });
        return;
      }

      // Match single booster profile
      if (url.includes('/boosters/')) {
        await route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(boosterData),
        });
        return;
      }

      await route.fallback();
    },
  );
}

test.describe('Booster profile page (Story 1.4)', () => {
  test('profile page loads with mocked data', async ({ page }) => {
    const errors = collectErrors(page);
    await mockBoosterApi(page);
    await page.goto(`/boosters/${BOOSTER_ID}`);
    await page.waitForLoadState('networkidle');

    // Verify profile renders
    await expect(page.getByRole('heading', { name: 'TestBooster' })).toBeVisible();
    await expect(page.getByText('Expert M+ and Raid booster')).toBeVisible();
    await expect(page.getByText('42')).toBeVisible(); // total completed
    await expect(page.getByText('4.8').first()).toBeVisible(); // avg rating (shown in profile card + stats)
    await expect(page.getByText('Available', { exact: true })).toBeVisible();

    // Verify specialties (use exact to avoid matching review service names)
    await expect(page.getByText('Mythic+', { exact: true })).toBeVisible();
    await expect(page.locator('span').getByText('Raids', { exact: true })).toBeVisible();  // not the one of the menu
    await expect(page.getByText('PvP', { exact: true })).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('"New Booster" state displays correctly', async ({ page }) => {
    await mockBoosterApi(page, MOCK_NEW_BOOSTER, MOCK_EMPTY_REVIEWS);
    await page.goto(`/boosters/${MOCK_NEW_BOOSTER.id}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('New Booster')).toBeVisible();
    await expect(page.getByText('No reviews yet — this booster is just getting started!')).toBeVisible();
  });

  test('reviews section renders with star ratings', async ({ page }) => {
    await mockBoosterApi(page);
    await page.goto(`/boosters/${BOOSTER_ID}`);
    await page.waitForLoadState('networkidle');

    // Verify reviews header with count
    await expect(page.getByRole('heading', { name: /Reviews/ })).toBeVisible();
    await expect(page.getByText('(2)')).toBeVisible();

    // Verify review content
    await expect(page.getByText('Amazing booster, fast and professional!')).toBeVisible();
    await expect(page.getByText('HappyCustomer')).toBeVisible();
    await expect(page.getByText('Mythic+10 Carry')).toBeVisible();

    // Verify detailed ratings (multiple reviews may have these, use first())
    await expect(page.getByText('Communication:').first()).toBeVisible();
    await expect(page.getByText('Speed:').first()).toBeVisible();
    await expect(page.getByText('Skill:').first()).toBeVisible();
  });

  test('pagination controls work and update URL', async ({ page }) => {
    // Create paginated mock with more reviews
    const manyReviews = {
      reviews: MOCK_REVIEWS.reviews,
      total: 25,
      page: 1,
      page_size: 10,
    };

    await mockBoosterApi(page, MOCK_BOOSTER, manyReviews);
    await page.goto(`/boosters/${BOOSTER_ID}`);
    await page.waitForLoadState('networkidle');

    // Pagination should show (25 total / 10 per page = 3 pages)
    const nextButton = page.getByRole('button', { name: 'Next page' });
    await expect(nextButton).toBeVisible();

    // Click page 2
    const page2Button = page.getByRole('button', { name: '2' });
    await expect(page2Button).toBeVisible();
    await page2Button.click();

    // URL should update
    await page.waitForURL('**/boosters/**?page=2');
    expect(page.url()).toContain('page=2');
  });

  test('empty reviews state message', async ({ page }) => {
    const boosterWithCompletions = {
      ...MOCK_BOOSTER,
      total_completed: 10,
    };
    await mockBoosterApi(page, boosterWithCompletions, MOCK_EMPTY_REVIEWS);
    await page.goto(`/boosters/${BOOSTER_ID}`);
    await page.waitForLoadState('networkidle');

    await expect(page.getByText('No reviews yet for this booster.')).toBeVisible();
  });

  test('mobile layout (375px viewport)', async ({ page }) => {
    const errors = collectErrors(page);
    await page.setViewportSize({ width: 375, height: 812 });
    await mockBoosterApi(page);
    await page.goto(`/boosters/${BOOSTER_ID}`);
    await page.waitForLoadState('networkidle');

    // Profile should still render on mobile
    await expect(page.getByRole('heading', { name: 'TestBooster' })).toBeVisible();
    await expect(page.getByText('42')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
