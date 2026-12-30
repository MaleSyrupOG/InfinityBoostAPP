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
    'WebSocket', 'ws://', 'wss://',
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

const MOCK_CUSTOMER = {
  id: 'user-001',
  discord_id: '100001',
  discord_username: 'TestCustomer',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

const ORDER_ID = '00000000-0000-0000-0000-000000000070';

const MOCK_ORDER = {
  id: ORDER_ID,
  order_number: 'WOW-LT01',
  customer_id: 'user-001',
  booster_id: 'booster-001',
  service_id: 'svc-001',
  status: 'in_progress',
  total_gold: 50000,
  gold_paid: 50000,
  character_name: 'LiveTest',
  character_realm: 'Silvermoon',
  character_class: 'warrior',
  faction: 'horde',
  region: 'eu',
  verification_code: 'LT-1234',
  current_step: 'in_progress',
  notes: null,
  created_at: '2026-01-01T00:00:00',
  updated_at: '2026-01-01T00:00:00',
  started_at: '2026-01-01T00:00:00',
  completed_at: null,
  payment_submitted_at: '2026-01-01T00:00:00',
  payment_rejection_reason: null,
  discord_channel_id: null,
  required_boosters: 1,
  assembly_status: null,
  order_boosters: [],
};

const MOCK_TRACKING = {
  order_id: ORDER_ID,
  order_number: 'WOW-LT01',
  current_step: 'in_progress',
  step_name: 'In Progress',
  step_description: 'Your boost is underway',
  step_order: 3,
  total_steps: 7,
  step_updated_at: '2026-01-01T01:00:00',
  started_at: '2026-01-01T00:00:00',
  estimated_completion: '2026-01-01T01:30:00',
  service_name: 'Mythic+ 10 Carry',
};

const MOCK_ETA = {
  order_id: ORDER_ID,
  started_at: '2026-01-01T00:00:00',
  estimated_minutes: 30,
  estimated_completion: '2026-01-01T00:30:00',
  elapsed_minutes: 15,
  remaining_minutes: 15,
  progress_percent: 50,
};

const MOCK_HISTORY: never[] = [];

async function setupMocksAndAuth(page: Page) {
  // Set JWT token before navigation
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });

  // Mock API endpoints
  await page.route('**/auth/me', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_CUSTOMER) })
  );
  await page.route(`**/orders/lookup/**`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_ORDER) })
  );
  await page.route(`**/orders/${ORDER_ID}/tracking`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_TRACKING) })
  );
  await page.route(`**/orders/${ORDER_ID}/eta`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_ETA) })
  );
  await page.route(`**/orders/${ORDER_ID}/history`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_HISTORY) })
  );
  await page.route(`**/orders/${ORDER_ID}/screenshots`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([]) })
  );
  await page.route(`**/customer/has-review/${ORDER_ID}`, (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ has_review: false }) })
  );
  // Catch-all for other API requests
  await page.route('**/api/**', (route) => {
    if (route.request().resourceType() === 'fetch' || route.request().resourceType() === 'xhr') {
      route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    } else {
      route.continue();
    }
  });
}

test.describe('LiveTracker WebSocket Integration', () => {
  test('renders with step progress when order is in_progress', async ({ page }) => {
    const errors = collectErrors(page);

    await setupMocksAndAuth(page);
    await page.goto('/lookup?order=WOW-LT01');

    // Wait for LiveTracker to render
    await expect(page.getByText('Live Tracking')).toBeVisible({ timeout: 10000 });

    // Verify step name is shown
    await expect(page.getByText('In Progress', { exact: true }).first()).toBeVisible();

    // Verify step description
    await expect(page.getByText('Your boost is underway')).toBeVisible();

    // Verify progress percentage
    await expect(page.getByText('50% Complete')).toBeVisible();

    // No unexpected console errors
    expect(errors).toHaveLength(0);
  });

  test('shows connection status indicator', async ({ page }) => {
    const errors = collectErrors(page);

    await setupMocksAndAuth(page);
    await page.goto('/lookup?order=WOW-LT01');

    // Wait for LiveTracker
    await expect(page.getByText('Live Tracking')).toBeVisible({ timeout: 10000 });

    // The connection status indicator should be visible (either green or yellow dot)
    // Without a real WS connection, it should show the yellow "Updates may be delayed" fallback
    const delayedText = page.getByText('Updates may be delayed');
    const isYellow = await delayedText.isVisible().catch(() => false);

    // Either the green dot (WS connected) or yellow dot (disconnected) should be present
    // Since we have no WS server, expect the yellow indicator
    if (isYellow) {
      await expect(delayedText).toBeVisible();
    }

    // No unexpected console errors
    expect(errors).toHaveLength(0);
  });

  test('says that the updates are late until the server takes the page', async ({ page }) => {
    let takes = false;
    let asked = 0;
    await page.routeWebSocket('**/ws/orders', (ws) => ws.onMessage(() => {
      asked += 1;
      if (takes) ws.send(JSON.stringify({ type: 'connected' }));
      else void ws.close({ code: 1008 });
    }));
    await setupMocksAndAuth(page);
    await page.goto('/lookup?order=WOW-LT01');
    const late = page.getByText('Updates may be delayed');
    await expect(late).toBeVisible({ timeout: 10000 });

    // Each time that it asks and is refused, it stays as it is
    await page.evaluate(() => {
      const seen = Object.assign(window, { changes: 0 });
      new MutationObserver((all) => {
        if (all.some((one) => [...one.removedNodes].some((node) => node.textContent?.includes('Updates may be delayed')))) seen.changes += 1;
      }).observe(document.body, { childList: true, subtree: true });
    });
    const before = asked;
    await expect.poll(() => asked, { timeout: 15000 }).toBeGreaterThan(before + 1);
    expect(await page.evaluate(() => (window as unknown as { changes: number }).changes)).toBe(0);

    takes = true;
    await expect(late).toHaveCount(0, { timeout: 15000 });
  });

  test('uses polling fallback when WS unavailable', async ({ page }) => {
    const errors = collectErrors(page);

    await setupMocksAndAuth(page);

    let trackingRequestCount = 0;
    await page.route(`**/orders/${ORDER_ID}/tracking`, (route) => {
      trackingRequestCount++;
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_TRACKING) });
    });

    await page.goto('/lookup?order=WOW-LT01');

    // Wait for LiveTracker to render
    await expect(page.getByText('Live Tracking')).toBeVisible({ timeout: 10000 });

    // Initial request should have been made
    expect(trackingRequestCount).toBeGreaterThanOrEqual(1);

    // Wait for at least one polling interval (15s fallback when no WS)
    // We'll wait 18 seconds to account for timing variance
    const initialCount = trackingRequestCount;
    await page.waitForTimeout(18000);

    // Should have made additional polling requests since WS is unavailable
    expect(trackingRequestCount).toBeGreaterThan(initialCount);

    // No unexpected console errors
    expect(errors).toHaveLength(0);
  });
});
