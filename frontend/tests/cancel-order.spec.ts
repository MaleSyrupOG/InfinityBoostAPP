import { test, expect, type Page } from '@playwright/test';

const MOCK_USER = {
  id: 'user-001',
  discord_id: '123456789',
  discord_username: 'TestUser',
  discord_avatar: null,
  role: 'customer',
  roles: ['customer'],
  is_guild_member: true,
};

const MOCK_PENDING_ORDER = {
  id: 'order-cx-001',
  order_number: 'WOW-CX01',
  verification_code: 'PAY-CX1234',
  status: 'pending',
  total_gold: 50000,
  character_name: 'Testchar',
  character_realm: 'Silvermoon',
  faction: 'horde',
  region: 'eu',
  character_class: 'warrior',
  customer_id: 'user-001',
  booster_id: null,
  advertiser_id: null,
  service_id: '00000000-0000-0000-0000-000000000001',
  gold_paid: 0,
  selected_options: null,
  notes: null,
  discord_channel_id: null,
  created_at: '2026-03-01T00:00:00',
  updated_at: '2026-03-01T00:00:00',
  completed_at: null,
  payment_submitted_at: null,
  payment_rejection_reason: null,
  roll_ends_at: null,
  roll_count: 0,
  assembly_status: null,
  required_boosters: 1,
  current_step: null,
  order_boosters: [],
};

async function setupAuth(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

async function setupOrderLookup(page: Page, orderData: Record<string, unknown> = MOCK_PENDING_ORDER) {
  await setupAuth(page);

  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_USER),
    });
  });

  await page.route('**/orders/lookup/**', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(orderData),
    });
  });

  await page.route('**/customer/orders/*/has-review', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ has_review: false }),
    });
  });

  await page.route('**/orders/*/history', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });
}

async function lookupOrder(page: Page) {
  await page.goto('/lookup');
  await page.waitForLoadState('networkidle');
  await page.getByPlaceholder(/enter.*order/i).fill('WOW-CX01');
  await page.getByRole('button', { name: /look.*up|search|find/i }).click();
  await expect(page.getByRole('heading', { name: 'WOW-CX01' })).toBeVisible();
}

test('order lookup shows confirmed team places without booster payouts', async ({ page }) => {
  const order = { ...MOCK_PENDING_ORDER, status: 'confirmed', required_boosters: 4, filled_slots: 2,
    assembly_status: 'assembling', gold_paid: MOCK_PENDING_ORDER.total_gold };
  await setupOrderLookup(page, order);
  await lookupOrder(page);
  const group = page.getByRole('region', { name: 'Group Composition' });
  await expect(group).toContainText('2/4 boosters');
  await expect(group).toContainText('The leader is recruiting the team.');
  await expect(group).not.toContainText('Payout');
});

for (const [name, reason, shown] of [
  ['says why', 'The raid is closed this week', 'Reason: The raid is closed this week'],
  ['says nothing else if nobody wrote it', null, null],
  ['does not give what the bot writes by itself as the reason', 'Bot order update', null],
] as const) {
  test(`an order that was cancelled ${name}`, async ({ page }) => {
    await setupOrderLookup(page, { ...MOCK_PENDING_ORDER, status: 'cancelled' });
    const change = { order_id: MOCK_PENDING_ORDER.id, transition_type: 'status', created_at: '2026-03-01T01:00:00' };
    await page.route('**/orders/*/history', (route) => route.fulfill({ json: [
      { ...change, id: 'h1', from_value: null, to_value: 'pending', actor_type: 'customer', reason: null },
      { ...change, id: 'h2', from_value: 'pending', to_value: 'cancelled', actor_type: 'admin', reason },
    ] }));

    await lookupOrder(page);

    await expect(page.getByText('Order Cancelled').first()).toBeVisible();
    if (shown) await expect(page.getByText(shown, { exact: true })).toBeVisible();
    else await expect(page.getByText('Reason:')).toHaveCount(0);
  });
}

test.describe('Cancel order (Story 2.8)', () => {
  test('customer confirms a refund only after acknowledging receipt', async ({ page }) => {
    const refund = { status: 'awaiting_confirmation', amount: 50000 };
    const order = { ...MOCK_PENDING_ORDER, status: 'cancelled', gold_paid: 50000, refund };
    await setupOrderLookup(page, order);
    await page.route('**/orders/*/refund/confirm', async route => {
      if (route.request().postDataJSON().code !== 'REF-000000000001') {
        return route.fulfill({ status: 400, json: { detail: 'Invalid refund code.' } });
      }
      order.gold_paid = 0;
      refund.status = 'refunded';
      await route.fulfill({ json: refund });
    });
    await lookupOrder(page);
    const confirm = page.getByRole('button', { name: 'Confirm refund' });
    await expect(confirm).toBeDisabled();
    const code = page.getByLabel('Refund code', { exact: true });
    await code.fill('REF-INVALID');
    await expect(confirm).toBeDisabled();
    await page.getByRole('checkbox', { name: /I received/ }).check();
    await confirm.click();
    await expect(page.getByText('Invalid refund code.')).toBeVisible();
    await code.fill('REF-000000000001');
    await confirm.click();
    await expect(page.getByText('Refunded', { exact: true }).first()).toBeVisible();
    await expect(confirm).toHaveCount(0);
    await expect(code).toHaveCount(0);
  });

  test('cancel button visible on PENDING order', async ({ page }) => {
    await setupOrderLookup(page);
    await lookupOrder(page);

    await expect(page.getByRole('button', { name: /cancel.*order/i })).toBeVisible();
  });

  test('cancel button NOT visible on non-PENDING orders', async ({ page }) => {
    const confirmedOrder = { ...MOCK_PENDING_ORDER, status: 'confirmed' };
    await setupOrderLookup(page, confirmedOrder);
    await lookupOrder(page);

    await expect(page.getByRole('button', { name: /cancel.*order/i })).not.toBeVisible();
  });

  test('cancel flow with confirmation dialog', async ({ page }) => {
    await setupOrderLookup(page);

    // Mock cancel endpoint
    await page.route('**/orders/*/cancel', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...MOCK_PENDING_ORDER, status: 'cancelled' }),
      });
    });

    // Re-mock lookup to return cancelled order after cancel
    let cancelled = false;
    await page.route('**/orders/lookup/**', async (route) => {
      if (!isApiRequest(route)) { await route.fallback(); return; }
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(
          cancelled
            ? { ...MOCK_PENDING_ORDER, status: 'cancelled' }
            : MOCK_PENDING_ORDER
        ),
      });
    });

    await lookupOrder(page);

    // Click cancel button
    await page.getByRole('button', { name: /cancel.*order/i }).click();

    // Confirmation dialog should appear
    await expect(page.getByText(/are you sure.*cancel/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /yes, cancel order/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /keep order/i })).toBeVisible();

    // Confirm cancellation
    cancelled = true;
    await page.getByRole('button', { name: /yes, cancel order/i }).click();

    // Should show cancelled status
    await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
  });
});
