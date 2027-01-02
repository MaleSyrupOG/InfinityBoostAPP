import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

/**
 * Determines whether a console error message is a network/backend error
 * (expected when running without a backend) versus a genuine React/JS
 * rendering error that indicates a broken page.
 *
 * Network errors are expected and filtered out.
 * React rendering errors, uncaught exceptions, and reference errors are flagged.
 */
function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch',
    'NetworkError',
    'ERR_CONNECTION_REFUSED',
    'ERR_CONNECTION_RESET',
    'ERR_NAME_NOT_RESOLVED',
    'net::ERR_',
    'Load failed',
    'fetch',
    'CORS',
    'Access-Control-Allow-Origin',
    'the server responded with a status of',
    '401',
    '403',
    '404',
    '500',
    '502',
    '503',
    'AxiosError',
    'Request failed',
    'Network Error',
    'timeout',
    'AbortError',
    'ERR_CANCELED',
  ];
  const lowerText = text.toLowerCase();
  return networkPatterns.some((pattern) => lowerText.includes(pattern.toLowerCase()));
}

/**
 * Collects console errors from a page, filtering out expected network errors.
 * Returns an object with the collected rendering errors and a cleanup function.
 */
function attachConsoleErrorCollector(page: Page): { errors: string[]; detach: () => void } {
  const errors: string[] = [];
  const handler = (msg: ConsoleMessage) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (!isNetworkError(text)) {
        errors.push(text);
      }
    }
  };
  page.on('console', handler);
  return {
    errors,
    detach: () => page.off('console', handler),
  };
}

/**
 * Navigates to a route, waits for the SPA to settle, and asserts:
 * 1. The page has visible content (not blank)
 * 2. Zero non-network console errors occurred
 */
async function verifyRouteRenders(page: Page, route: string): Promise<void> {
  const { errors, detach } = attachConsoleErrorCollector(page);
  try {
    await page.goto(route, { waitUntil: 'networkidle' });
    // Ensure the page rendered something visible
    const bodyText = await page.locator('body').innerText();
    expect(bodyText.trim().length).toBeGreaterThan(0);
    // Assert no rendering errors
    expect(errors, `Console errors on ${route}: ${JSON.stringify(errors)}`).toEqual([]);
  } finally {
    detach();
  }
}

// ---------------------------------------------------------------------------
// Public Routes
// ---------------------------------------------------------------------------
test.describe('Public routes', () => {
  const publicRoutes = [
    '/',
    '/services',
    '/join-team',
    '/become-advertiser',
    '/bundles',
    '/affiliate',
    '/terms',
    '/privacy',
    '/legal',
  ];

  for (const route of publicRoutes) {
    test(`${route} renders without console errors`, async ({ page }) => {
      await verifyRouteRenders(page, route);
    });
  }
});

// ---------------------------------------------------------------------------
// Auth-required Routes (unauthenticated access)
// ---------------------------------------------------------------------------
test.describe('Auth-required routes (unauthenticated)', () => {
  const authRoutes = [
    '/lookup',
    '/lookup?order=WOW-0001',
    '/dashboard',
    '/booster',
    '/advertiser',
    '/admin',
    '/disputes',
    '/settings',
  ];

  for (const route of authRoutes) {
    test(`${route} renders or redirects without console errors`, async ({ page }) => {
      await verifyRouteRenders(page, route);
    });
  }
});

// ---------------------------------------------------------------------------
// Parameterized Routes
// ---------------------------------------------------------------------------
test.describe('Parameterized routes', () => {
  test('/bundle/:id renders without console errors', async ({ page }) => {
    await verifyRouteRenders(page, '/bundle/test-id');
  });
});

// ---------------------------------------------------------------------------
// OAuth Callback Route
// ---------------------------------------------------------------------------
test.describe('OAuth callback route', () => {
  test('/auth/callback renders without console errors', async ({ page }) => {
    // The callback page will attempt to process an OAuth code that does not exist.
    // It may redirect away. We only care that no React-level errors fire.
    await verifyRouteRenders(page, '/auth/callback');
  });
});

// ---------------------------------------------------------------------------
// SEO Metadata
// ---------------------------------------------------------------------------
test.describe('SEO metadata', () => {
  test('/services has correct title and meta tags', async ({ page }) => {
    const { errors, detach } = attachConsoleErrorCollector(page);
    try {
      await page.goto('/services', { waitUntil: 'networkidle' });

      // Title contains "Infinity Boost"
      const title = await page.title();
      expect(title).toContain('Infinity Boost');

      // Meta description exists
      const metaDescription = page.locator('head meta[name="description"]');
      await expect(metaDescription).toHaveCount(1);

      // OG title exists
      const ogTitle = page.locator('head meta[property="og:title"]');
      await expect(ogTitle).toHaveCount(1);

      expect(errors, `Console errors on /services SEO check: ${JSON.stringify(errors)}`).toEqual([]);
    } finally {
      detach();
    }
  });
});

// ---------------------------------------------------------------------------
// Client-side Navigation
// ---------------------------------------------------------------------------
test.describe('Client-side navigation', () => {
  test('navigating from / to /services is a SPA transition', async ({ page }) => {
    const { errors, detach } = attachConsoleErrorCollector(page);
    try {
      await page.goto('/', { waitUntil: 'networkidle' });

      // Find and click the "Browse Services" link (Link to="/services")
      const servicesLink = page.locator('a[href="/services"]').first();
      await expect(servicesLink).toBeVisible();

      // Listen for full page navigations (non-SPA). A full reload would fire
      // a new 'load' event on the page. We use a flag to detect it.
      let fullReloadDetected = false;
      const onLoad = () => { fullReloadDetected = true; };
      page.on('load', onLoad);

      await servicesLink.click();
      await page.waitForURL('**/services', { timeout: 10_000 });
      await page.waitForLoadState('networkidle');

      page.off('load', onLoad);

      expect(fullReloadDetected, 'Expected SPA navigation, but a full page reload occurred').toBe(false);
      expect(page.url()).toContain('/services');
      expect(errors, `Console errors during navigation: ${JSON.stringify(errors)}`).toEqual([]);
    } finally {
      detach();
    }
  });
});
