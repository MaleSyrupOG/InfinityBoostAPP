import { test, expect, type Page, type Response, type Route } from '@playwright/test';

const MOCK_ADMIN = {
  id: 'admin-001',
  discord_id: '100003',
  discord_username: 'TestAdmin',
  discord_avatar: null,
  role: 'admin',
  roles: ['customer', 'admin'],
  admin_permissions: ['*'],
  has_seen_walkthrough: true,
  is_guild_member: true,
};

const AUDIT_LOG = {
  id: 'log-001',
  user_id: 'admin-001',
  user_name: 'AuditedAdmin',
  user_role: 'admin',
  action: 'order_updated',
  resource_type: 'order',
  resource_id: '00000000-0000-0000-0000-000000000077',
  resource_name: 'WOW-0077',
  details: {},
  ip_address: null,
  created_at: '2026-12-20T10:00:00Z',
};

const TRANSACTION = {
  id: 'tx-001',
  order_id: '00000000-0000-0000-0000-000000000078',
  type: 'payment',
  gold_amount: 8125,
  paid_by_discord_id: null,
  paid_by_character: 'Payerchar',
  paid_by_realm: 'Silvermoon',
  character_received: 'Bankchar',
  realm_received: 'Silvermoon',
  payment_method: 'trade',
  confirmed_by_discord_id: '100003',
  confirmed_by_discord_username: 'TestAdmin',
  confirmed_at: '2026-12-20T10:05:00Z',
  notes: null,
  created_at: '2026-12-20T10:00:00Z',
  order_number: 'WOW-0078',
  service_name: 'Mythic+ 10 Carry',
};

const TRANSACTION_STATS = {
  total_payments_received: 8125,
  total_refunds: 0,
  total_payouts: 0,
  net_gold: 8125,
  pending_refunds: 0,
  available_gold: 8125,
  top_receiving_characters: [],
};

const STATS = {
  total_orders: 3,
  orders_by_status: { completed: 2, pending: 1 },
  total_gold_earned: 40625,
  orders_today: 1,
};

interface Tab {
  name: string;
  path: string;
  /** The tab's main query. */
  api: RegExp;
  okBody: unknown;
  /** What the shared error message calls this data. */
  what: string;
  /** Text the tab showed when the load failed, as if there were simply no data. */
  emptyText: string;
  /** Text that proves the data loaded. */
  loadedText: string;
}

const TABS: Tab[] = [
  {
    name: 'Audit Log',
    path: '/admin/system/audit',
    api: /\/admin\/audit-logs(\?.*)?$/,
    okBody: { logs: [AUDIT_LOG], total: 1 },
    what: 'the audit log',
    emptyText: 'No audit logs found',
    loadedText: 'WOW-0077',
  },
  {
    name: 'Transactions',
    path: '/admin/payments/transactions',
    api: /\/transactions(\?.*)?$/,
    okBody: { transactions: [TRANSACTION], total: 1 },
    what: 'the transactions',
    emptyText: 'No transactions recorded yet',
    loadedText: 'WOW-0078',
  },
  {
    name: 'Stats',
    path: '/admin/stats',
    api: /\/admin\/stats$/,
    okBody: STATS,
    what: 'the statistics',
    emptyText: 'Gold paid in completed orders, less what their boosters and advertisers earn',
    loadedText: '40,625g',
  },
];

function isApiRequest(of: Route | Response): boolean {
  const type = of.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
}

/**
 * Opens an admin tab whose main query answers with whatever `status()` returns at that moment.
 *
 * It comes back when that query has its first answer, not when the page has loaded: the layout, the session and the
 * tab come after that, one behind another. This is the first file of the suite, so its pages open while every browser
 * starts, and one of them can stay frozen for several seconds. An assertion that also waited for all of that ran out of
 * time with the right message about to appear. From here on, each one only waits for what it checks.
 */
async function openTab(page: Page, tab: Tab, status: () => number) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-admin-token');
  });
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    await json(route, MOCK_ADMIN);
  });
  await page.route('**/admin/audit-logs/actions', (route) => json(route, { actions: [] }));
  await page.route('**/admin/audit-logs/resource-types', (route) => json(route, { resource_types: [] }));
  await page.route('**/transactions/stats/summary', (route) => json(route, TRANSACTION_STATS));
  // Some tabs live at the same path as their API call, so only answer API requests.
  await page.route(tab.api, async (route) => {
    if (!isApiRequest(route)) { await route.fallback(); return; }
    const code = status();
    await json(route, code === 200 ? tab.okBody : { detail: 'Request failed' }, code);
  });
  await Promise.all([
    page.waitForResponse((response) => tab.api.test(response.url()) && isApiRequest(response)),
    page.goto(tab.path),
  ]);
}

for (const tab of TABS) {
  test.describe(`Admin ${tab.name}: a failed load is not "no data"`, () => {
    test('a 403 says the admin lacks permission', async ({ page }) => {
      await openTab(page, tab, () => 403);

      const alert = page.getByRole('alert').filter({ hasText: `You don't have permission to view ${tab.what}.` });
      await expect(alert).toBeVisible();
      // Retrying cannot grant a permission.
      await expect(alert.getByRole('button')).toHaveCount(0);
      await expect(page.getByText(tab.emptyText)).toHaveCount(0);
    });

    test('a server error can be retried', async ({ page }) => {
      let code = 500;
      await openTab(page, tab, () => code);

      await expect(page.getByRole('alert').filter({ hasText: `We couldn't load ${tab.what}.` })).toBeVisible();
      await expect(page.getByText(tab.emptyText)).toHaveCount(0);

      code = 200;
      await page.getByRole('alert').filter({ hasText: tab.what }).getByRole('button', { name: 'Try again' }).click();
      await expect(page.getByText(tab.loadedText).first()).toBeVisible();
      await expect(page.getByRole('alert').filter({ hasText: tab.what })).toHaveCount(0);
    });
  });
}

test('the admin header shows no figures it could not load', async ({ page }) => {
  // The header bar reads the same /admin/stats as the Stats tab.
  await openTab(page, TABS[2], () => 500);

  const bar = page.locator('[data-walkthrough="stats-bar"]');
  await expect(bar.getByText('Total Orders')).toBeVisible();
  await expect(bar.getByText('0g')).toHaveCount(0);
  await expect(bar.getByText('—', { exact: true })).toHaveCount(4);
});
