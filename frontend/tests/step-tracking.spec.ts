import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch', 'NetworkError', 'ERR_CONNECTION_REFUSED',
    'net::ERR_', 'Load failed', 'AxiosError', 'Request failed',
    'Network Error', '400', '401', '403', '404', '409', '500',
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

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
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

const ORDER_ID = '00000000-0000-0000-0000-000000000300';

function makeMockOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: ORDER_ID,
    order_number: 'WOW-0300',
    status: 'in_progress',
    total_gold: 100000,
    character_name: 'StepTestChar',
    character_realm: 'Silvermoon',
    faction: 'horde',
    region: 'eu',
    notes: null,
    created_at: '2026-03-01T12:00:00',
    booster_id: MOCK_BOOSTER.id,
    service_name: 'Mythic+ 10 Carry',
    required_boosters: 1,
    order_boosters: [{
      booster_id: MOCK_BOOSTER.id,
      booster_username: 'TestBooster',
      status: 'active',
      payout_amount: 65000,
    }],
    assembly_status: null,
    roll_ends_at: null,
    selected_options: null,
    ...overrides,
  };
}

function makeMockTracking(step: string) {
  return {
    order_id: ORDER_ID,
    current_step: step,
    step_updated_at: '2026-03-01T12:05:00',
    started_at: '2026-03-01T12:00:00',
    completed_at: null,
  };
}

async function setupMyOrdersMocks(
  page: Page,
  options: {
    orders?: unknown[];
    tracking?: unknown | null;
    trackingPatchStatus?: number;
    trackingPatchBody?: unknown;
  } = {},
) {
  const {
    orders = [makeMockOrder()],
    tracking = makeMockTracking('waiting'),
    trackingPatchStatus = 200,
    trackingPatchBody = { success: true, current_step: 'preparing' },
  } = options;

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/?*', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    const url = route.request().url();
    // Only return orders for the in_progress query; completed query gets empty list
    const isInProgress = url.includes('status=in_progress');
    const responseOrders = isInProgress ? orders : [];
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ orders: responseOrders, total: responseOrders.length, page: 1, page_size: 20 }),
    });
  });

  await page.route(`**/orders/${ORDER_ID}/tracking`, async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    const method = route.request().method();
    if (method === 'PATCH') {
      await route.fulfill({
        status: trackingPatchStatus,
        contentType: 'application/json',
        body: JSON.stringify(trackingPatchBody),
      });
    } else {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(tracking),
      });
    }
  });

  await page.route(`**/orders/${ORDER_ID}/screenshots`, async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  // Mock routes needed by booster layout
  await page.route('**/orders/assigned', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/orders/rolling/active', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/orders/queue', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

test.describe('Step Tracking — Progress Timeline & Advance', () => {
  test('does not offer an incorrect step while loading progress', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('preparing') });
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    await page.route(`**/orders/${ORDER_ID}/tracking`, async route => {
      await pending;
      await route.fallback();
    });
    await page.goto('/booster/orders');
    await page.getByText('Mythic+ 10 Carry').click();
    try {
      await expect(page.getByText('Update Progress')).toBeVisible();
      await expect(page.getByText('Loading progress...')).toBeVisible();
      await expect(page.getByRole('button', { name: /Advance to:/ })).toHaveCount(0);
      await expect(page.getByText('CURRENT', { exact: true })).toHaveCount(0);
    } finally {
      release();
    }
    await expect(page.getByRole('button', { name: 'Advance to: Boosting' })).toBeVisible();
  });

  test('does not offer to restart an order if progress is unavailable', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: null });
    await page.goto('/booster/orders');
    await page.getByText('Mythic+ 10 Carry').click();
    await expect(page.getByText("We couldn't load the progress of this order.")).toBeVisible();
    await expect(page.getByRole('button', { name: /Advance to:/ })).toHaveCount(0);
  });

  test('shows step progress timeline with correct states', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('in_progress') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();

    // Click the in-progress order
    await page.getByText('Mythic+ 10 Carry').click();

    // Timeline should show: WAITING (completed), PREPARING (completed), IN_PROGRESS (current), FINAL_STAGE (future)
    await expect(page.getByText('Update Progress').first()).toBeVisible();
    await expect(page.getByText('CURRENT').first()).toBeVisible();
    await expect(page.getByText('Boosting').first()).toBeVisible();
    // A screen reader does not see the colours
    await expect(page.getByText('Done: ').locator('..')).toHaveText(['Done: Waiting to Start', 'Done: Preparing']);
    await expect(page.locator('[aria-current="step"]')).toHaveText(/Boosting.*CURRENT/);

    expect(errors).toEqual([]);
  });

  test('advance button shows correct next step name and sends correct API payload', async ({ page }) => {
    await setupMyOrdersMocks(page, {
      tracking: makeMockTracking('preparing'),
      trackingPatchBody: { success: true, current_step: 'in_progress' },
    });
    const errors = collectErrors(page);

    // Intercept PATCH requests to verify the payload
    const patchRequests: { url: string; body: string }[] = [];
    page.on('request', (req) => {
      if (req.method() === 'PATCH' && req.url().includes('/tracking')) {
        patchRequests.push({ url: req.url(), body: req.postData() || '' });
      }
    });

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    // When at PREPARING, next step is IN_PROGRESS
    const advanceBtn = page.getByRole('button', { name: 'Advance to: Boosting' }).first();
    await expect(advanceBtn).toBeVisible();

    // Click advance and verify API call
    await advanceBtn.click();
    await page.waitForTimeout(500);

    expect(patchRequests.length).toBe(1);
    expect(patchRequests[0].url).toContain(`/orders/${ORDER_ID}/tracking`);
    const body = JSON.parse(patchRequests[0].body);
    expect(body.step).toBe('in_progress');

    expect(errors).toEqual([]);
  });

  test('advance button is hidden when at waiting_completion', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting_completion') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    // The advance button should not be visible (next step is 'completed', which is hidden)
    await expect(page.getByText('Update Progress').first()).toBeVisible();
    await expect(page.getByRole('button', { name: /Advance to/ }).first()).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('confirmation dialog appears before advancing to waiting_completion', async ({ page }) => {
    await setupMyOrdersMocks(page, {
      tracking: makeMockTracking('wrapping_up'),
      trackingPatchBody: { success: true, current_step: 'waiting_completion' },
    });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    // Advance button should say "Advance to: Waiting for Completion"
    const advanceBtn = page.getByRole('button', { name: 'Advance to: Waiting for Completion' }).first();
    await expect(advanceBtn).toBeVisible();

    // Click it — confirmation dialog should appear
    await advanceBtn.click();
    await expect(page.getByText('Mark as Ready for Completion?')).toBeVisible();
    await expect(page.getByText('boost is finished and ready for admin review')).toBeVisible();

    // Cancel closes dialog
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByText('Mark as Ready for Completion?')).not.toBeVisible();

    expect(errors).toEqual([]);
  });

  test('step update error shows toast with error message', async ({ page }) => {
    await setupMyOrdersMocks(page, {
      tracking: makeMockTracking('waiting'),
      trackingPatchStatus: 400,
      trackingPatchBody: { detail: 'Invalid step transition: WAITING -> FINAL_STAGE' },
    });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    // Click advance button
    const advanceBtn = page.getByRole('button', { name: 'Advance to: Preparing' }).first();
    await expect(advanceBtn).toBeVisible();
    await advanceBtn.click();

    // Toast error should appear (sonner toast)
    await expect(page.getByText('Invalid step transition').first()).toBeVisible({ timeout: 5000 });

    expect(errors).toEqual([]);
  });

  for (const [status, detail, said] of [
    [400, 'Invalid step transition: WAITING -> FINAL_STAGE', 'Invalid step transition: WAITING -> FINAL_STAGE'],
    [409, 'Expected version 1, current version is 2', 'This order has been reassigned'],
  ] as const) {
    test(`the page of the rolls says why a stage is refused with a ${status} too`, async ({ page }) => {
      await setupMyOrdersMocks(page, { trackingPatchStatus: status, trackingPatchBody: { detail } });
      await page.route('**/orders/rolling/active', (route) => route.fulfill({ json: [makeMockOrder()] }));
      let reads = 0;
      page.on('request', (request) => { if (request.method() === 'GET' && request.url().endsWith('/tracking')) reads += 1; });

      await page.goto('/booster/queue');
      await page.getByText('Mythic+ 10 Carry').click();
      await page.getByRole('button', { name: 'Advance to: Preparing' }).first().click();

      await expect(page.getByText(said).first()).toBeVisible();
      await expect.poll(() => reads).toBeGreaterThan(1); // it shows the stage that the order has now
    });
  }

  test('timeline renders all six booster-visible steps', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    // Should show all 6 steps (BOOST_STEPS.slice(0, -1) excludes 'completed')
    await expect(page.getByText('Waiting to Start').first()).toBeVisible();
    await expect(page.getByText('Preparing').first()).toBeVisible();
    await expect(page.getByText('Boosting').first()).toBeVisible();
    await expect(page.getByText('Final Stage').first()).toBeVisible();
    await expect(page.getByText('Wrapping Up').first()).toBeVisible();
    await expect(page.getByText('Waiting for Completion').first()).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('reassigned order shows error toast on 409', async ({ page }) => {
    await setupMyOrdersMocks(page, {
      tracking: makeMockTracking('waiting'),
      trackingPatchStatus: 409,
      trackingPatchBody: { detail: 'This order has been reassigned to another booster.' },
    });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    const advanceBtn = page.getByRole('button', { name: 'Advance to: Preparing' }).first();
    await advanceBtn.click();

    // Should show reassignment toast
    await expect(page.getByText('reassigned').first()).toBeVisible({ timeout: 5000 });

    expect(errors).toEqual([]);
  });
});

test.describe('Story 3.5 — Mark Order Complete', () => {
  test('Mark Complete button visible when step is waiting_completion', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting_completion') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByRole('button', { name: 'Mark Order Complete' })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('Mark Complete button NOT visible when step is in_progress', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('in_progress') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByText('Update Progress').first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Mark Order Complete' })).not.toBeVisible();
    expect(errors).toEqual([]);
  });

  test('clicking Mark Complete shows confirmation dialog', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting_completion') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    await page.getByRole('button', { name: 'Mark Order Complete' }).click();
    await expect(page.getByText('Complete This Order?')).toBeVisible();
    await expect(page.getByText('payout will be queued for admin processing')).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('confirmation dialog can be dismissed', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting_completion') });
    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    await page.getByRole('button', { name: 'Mark Order Complete' }).click();
    await expect(page.getByText('Complete This Order?')).toBeVisible();

    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByText('Complete This Order?')).not.toBeVisible();
    expect(errors).toEqual([]);
  });

  test('confirming dialog triggers POST to complete endpoint', async ({ page }) => {
    await setupMyOrdersMocks(page, { tracking: makeMockTracking('waiting_completion') });

    // Mock the complete endpoint
    await page.route(`**/orders/${ORDER_ID}/complete`, async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(makeMockOrder({ status: 'completed', current_step: 'completed' })),
      });
    });

    const postRequests: string[] = [];
    page.on('request', (req) => {
      if (req.method() === 'POST' && req.url().includes('/complete')) {
        postRequests.push(req.url());
      }
    });

    const errors = collectErrors(page);

    await page.goto('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    await page.getByText('Mythic+ 10 Carry').click();

    await page.getByRole('button', { name: 'Mark Order Complete' }).click();
    await page.getByRole('button', { name: 'Complete Order' }).click();

    await page.waitForTimeout(500);
    expect(postRequests.length).toBe(1);
    expect(postRequests[0]).toContain(`/orders/${ORDER_ID}/complete`);
    expect(errors).toEqual([]);
  });
});
