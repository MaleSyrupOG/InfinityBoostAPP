import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page, type Request } from '@playwright/test';

/** What each admin finds in the panel: the pages and the buttons of the permissions of their account, and nothing that the API
 *  would refuse. The API is mocked, with the permission that each route asks for in backend/app/routers. */

const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const ROUTES: Record<string, string[]> = {
  MANAGE_ORDERS: ['/orders/', '/admin/orders', '/admin/stats', '/admin/reviews', '/admin/boosters', '/admin/bulk-import', '/analytics', '/operations', '/admin/partners'],
  MANAGE_PAYMENTS: [
    '/transactions', '/admin/booster-earnings', '/admin/advertiser-earnings', '/admin/gold-receivers', '/booster-payments', '/advertiser-payments',
  ],
  MANAGE_USERS: ['/admin/users'],
  MANAGE_RECRUITMENT: ['/admin/booster-applications', '/admin/advertiser-applications'],
  MANAGE_TIERS: ['/admin/tiers', '/admin/loyalty-tiers', '/admin/milestone-configs', '/admin/referral-reward'],
  VIEW_AUDIT_LOGS: ['/admin/audit-logs', '/admin/webhooks'],
  MANAGE_CATALOG: ['/games/all', '/marketing/bundles/all', '/marketing/flash-sales/all'],
};

const needs = (path: string) => Object.keys(ROUTES).find((permission) => ROUTES[permission].some((one) => path.startsWith(one)));

/** Opens a page of the panel. Returns what the page asked for and the account cannot read or do. */
async function open(page: Page, path: string, permissions: string[], known: Record<string, unknown> = {}, user: object = ADMIN) {
  const refused: string[] = [];
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const permission = needs(pathname);
    if (permission && !permissions.includes(permission)) {
      refused.push(pathname);
      return route.fulfill({ status: 403, json: { detail: 'Your admin account has no permission' } });
    }
    if (pathname === '/auth/me') return route.fulfill({ json: { ...user, admin_permissions: permissions } });
    const answer = known[`${route.request().method()} ${pathname}`] ?? known[pathname];
    await route.fulfill(answer ? { json: answer } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return refused;
}

const PAGES: Record<string, Record<string, string>> = {
  MANAGE_ORDERS: {
    'Stats Overview': '/admin/stats', 'All Orders': '/admin/orders', 'Bulk Import': '/admin/orders/import', Reviews: '/admin/people/reviews',
    'Revenue & Trends': '/admin/analytics/revenue', 'Operations & SLA': '/admin/analytics/operations', Partners: '/admin/system/partners',
  },
  MANAGE_PAYMENTS: {
    'Booster Pays': '/admin/payments/booster', 'Advertiser Pays': '/admin/payments/advertiser', Transactions: '/admin/payments/transactions',
    'Gold Receivers': '/admin/payments/receivers',
  },
  MANAGE_USERS: { Users: '/admin/people/users' },
  MANAGE_RECRUITMENT: { Applications: '/admin/people/applications' },
  MANAGE_TIERS: { 'Rates & Rewards': '/admin/payments/rates' },
  VIEW_AUDIT_LOGS: { Webhooks: '/admin/system/webhooks', 'Audit Log': '/admin/system/audit' },
  MANAGE_CATALOG: { Games: '/admin/catalog/games', Services: '/admin/catalog/services' },
  MANAGE_SYSTEM: {},
};
const CARDS: Record<string, string[]> = {
  MANAGE_ORDERS: ['Pending Orders', 'SLA Alerts', 'Active Disputes'],
  MANAGE_PAYMENTS: ['Payment Queue', 'Unpaid Boosters'],
  MANAGE_RECRUITMENT: ['Open Applications'],
};
const EVERY_CARD = Object.values(CARDS).flat();

for (const [permission, pages] of Object.entries(PAGES)) {
  test(`the menu and the start of the panel have what ${permission} allows`, async ({ page }) => {
    const refused = await open(page, '/admin', [permission]);

    const menu = page.locator('aside').first().getByRole('link');
    await expect(menu.first()).toHaveText('Command Center');
    expect((await menu.allTextContents()).sort()).toEqual(['Command Center', ...Object.keys(pages)].sort());
    const cards = CARDS[permission] ?? [];
    for (const card of EVERY_CARD) {
      await expect(page.locator('main').getByText(card, { exact: true })).toHaveCount(cards.includes(card) ? 1 : 0);
    }
    await expect(page.getByText('Nothing here for the permissions of your account')).toHaveCount(cards.length ? 0 : 1);
    await expect(page.getByText('Total Orders', { exact: true })).toHaveCount(permission === 'MANAGE_ORDERS' ? 1 : 0);
    expect(refused).toEqual([]);
  });
}

for (const [permission, pages] of Object.entries(PAGES)) {
  for (const [name, path] of Object.entries(pages)) {
    test(`${name} asks the API for nothing else than what ${permission} allows`, async ({ page }) => {
      const reads = page.waitForRequest((request) => needs(new URL(request.url()).pathname) === permission);
      const refused = await open(page, path, [permission]);

      await reads;
      await page.waitForLoadState('networkidle');

      await expect(page.locator('main').getByText("You don't have permission to")).toHaveCount(0);
      expect(refused).toEqual([]);
    });
  }
}

test('a page that the account cannot use says what it needs', async ({ page }) => {
  const refused = await open(page, '/admin', ['MANAGE_SYSTEM']);
  await expect(page.getByText('Nothing here for the permissions of your account')).toBeVisible();

  for (const [permission, pages] of Object.entries(PAGES)) {
    const name = permission.split('_').map((word) => word[0] + word.slice(1).toLowerCase()).join(' ');
    for (const path of [...Object.values(pages), ...(permission === 'MANAGE_ORDERS' ? ['/admin/orders/order-1'] : [])]) {
      await page.evaluate((to) => { history.pushState({}, '', to); dispatchEvent(new PopStateEvent('popstate')); }, path);

      const alert = page.locator('main').getByRole('alert');
      await expect(alert, path).toContainText(`A superadmin can give you “${name}” in Users.`);
      await expect(alert, path).toContainText("You don't have permission to");
    }
  }
  expect(refused).toEqual([]);
});

// ------------------------------------------------------------------------------------------- an admin who is something else too

for (const path of [...Object.values(PAGES).flatMap((pages) => Object.values(pages)), '/admin/orders/order-1']) {
  test(`${path} reads the same for an admin whose main role is another one`, async ({ page }) => {
    const read = async (user: object) => {
      const tab = await page.context().newPage();
      const asked = new Set<string>();
      tab.on('request', (request: Request) => {
        const { pathname } = new URL(request.url());
        if (needs(pathname)) asked.add(pathname);
      });
      const first = tab.waitForRequest((request) => new URL(request.url()).pathname === '/auth/me');
      await open(tab, path, Object.keys(ROUTES), {}, user);
      await first;
      await tab.waitForLoadState('networkidle');
      return asked;
    };

    const asAdmin = await read(ADMIN);
    const asAnother = await read({ ...ADMIN, role: 'advertiser', roles: ['customer', 'advertiser', 'admin'] });

    // A slow machine can be quiet for a moment before a page asks for the rest, so both tabs stay open meanwhile.
    await expect(() => {
      expect(asAdmin.size).toBeGreaterThan(0);
      expect([...asAnother].sort()).toEqual([...asAdmin].sort());
    }).toPass({ timeout: 10_000 });
  });
}

test('no page asks for the main role of an account: it can have others', () => {
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' }).map((file) => join('src', file)).filter((file) => /\.tsx?$/.test(file));
  const found = sources.flatMap((file) => readFileSync(file, 'utf8').split('\n').flatMap(
    (line, index) => (/\.role\s*[!=]==?\s*'(?:customer|booster|advertiser|admin)'/.test(line) ? [`${file}:${index + 1} ${line.trim()}`] : []),
  ));

  expect(sources.length).toBeGreaterThan(100);
  expect(found).toEqual([]);
});

// ------------------------------------------------------------------------------------------- the gold of an order

const ORDER = {
  id: 'order-1', order_number: 'WOW-0100', verification_code: 'PAY-ABC123', status: 'pending', total_gold: 80000, gold_paid: 0,
  needs_price: false, paid_with_balance: false, character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'alliance',
  region: 'eu', customer_id: 'user-1', booster_id: null, advertiser_id: null, service_id: 's-1', service_name: 'A raid', selected_options: null,
  notes: null, discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, payment_due_at: null, roll_ends_at: null, roll_count: 0, current_step: null,
  assembly_status: null, required_boosters: 1, order_boosters: [], version: 1,
};
const REFUND = { status: 'pending', amount: 80000, expires_at: null, confirmed_at: null };

for (const permissions of [['MANAGE_ORDERS'], ['MANAGE_ORDERS', 'MANAGE_PAYMENTS']]) {
  const pays = permissions.includes('MANAGE_PAYMENTS');

  for (const where of ['its page', 'the list']) {
    test(`an admin ${pays ? 'who manages the payments' : 'without the payments'} ${pays ? 'moves' : 'does not move'} the gold of an order in ${where}`, async ({ page }) => {
      let order: object = ORDER;
      const known = {
        get '/orders/order-1'() { return order; }, '/orders/order-1/history': [],
        get '/orders/'() { return { orders: [order], total: 1, page: 1, page_size: 100 }; },
      };
      const show = async () => {
        if (where === 'the list') await page.getByRole('row').filter({ hasText: 'WOW-0100' }).click();
        await expect(page.getByText('80,000g').first()).toBeVisible();
      };
      const path = where === 'the list' ? '/admin/orders' : '/admin/orders/order-1';

      const refused = await open(page, path, permissions, known);
      await show();
      await expect(page.getByRole('button', { name: 'Cancel' }).first()).toBeVisible();  // the buttons are there
      const record = where === 'the list' ? 'Confirm Payment' : 'Record Payment';
      await expect(page.getByRole('button', { name: record })).toHaveCount(pays ? 1 : 0);

      order = { ...ORDER, status: 'cancelled', gold_paid: 80000, refund: REFUND };
      await page.goto(path);
      await show();
      const refund = page.getByRole('region', { name: 'Order refund' });
      await expect(refund).toContainText('Pending Refund');
      await expect(refund.getByRole('button', { name: 'Generate refund code' })).toHaveCount(pays ? 1 : 0);
      expect(refused).toEqual([]);
    });
  }
}

test('an admin without the payments confirms the one that the customer says they sent, from the list too', async ({ page }) => {
  const sent = { ...ORDER, payment_submitted_at: '2026-12-26T19:00:00' };
  const refused = await open(page, '/admin/orders', ['MANAGE_ORDERS'], {
    '/orders/order-1': sent, '/orders/order-1/history': [], '/orders/': { orders: [sent], total: 1, page: 1, page_size: 100 },
    'POST /admin/orders/order-1/confirm-payment': { ...sent, status: 'confirmed', gold_paid: 80000 },
  });
  await page.getByRole('row').filter({ hasText: 'WOW-0100' }).click();
  await page.getByRole('button', { name: 'Confirm Payment' }).click();

  // On its page, where what the customer sent can be seen.
  await expect(page).toHaveURL(/\/admin\/orders\/order-1$/);
  await expect(page.getByText('Submitted', { exact: false }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Confirm Payment' }).first().click();
  const confirmed = page.waitForRequest((request) => request.url().endsWith('/admin/orders/order-1/confirm-payment'));
  await page.getByRole('alertdialog').getByRole('button', { name: /confirm/i }).click();
  await confirmed;
  expect(refused).toEqual([]);
});

// ------------------------------------------------------------------------------------------- the people

const SELLER = {
  id: 'user-2', discord_id: '900000000000000555', discord_username: 'Seller', discord_avatar: null, role: 'advertiser', roles: ['customer', 'advertiser'],
  is_available: true, is_banned: false, is_guild_member: true, total_completed: 0, average_rating: null, advertiser_tier: 'bronze',
  total_advertised_gold: 0, battle_tag: null, email: null, created_at: '2026-12-01T10:00:00', admin_permissions: null,
};

for (const permissions of [['MANAGE_USERS'], ['MANAGE_USERS', 'MANAGE_TIERS']]) {
  const can = permissions.length > 1;
  test(`the tier of an advertiser ${can ? 'is changed with' : 'is only read without'} its permission`, async ({ page }) => {
    await open(page, '/admin/people/users', permissions, { '/admin/users': [SELLER] });
    await page.getByRole('row').filter({ hasText: 'Seller' }).click();

    await expect(page.getByText('Advertiser Tier', { exact: true })).toBeVisible();
    await expect(page.getByText('Override', { exact: true })).toHaveCount(can ? 1 : 0);
  });
}

test('an admin reads why somebody cannot be deleted', async ({ page }) => {
  const why = 'Seller brought orders, and their gold and their history say who. Ban them instead';
  await open(page, '/admin/people/users', ['MANAGE_USERS'], { '/admin/users': [SELLER] });
  await page.route('http://localhost:8000/admin/users/user-2', (route) => route.fulfill({ status: 400, json: { detail: why } }));
  await page.getByRole('row').filter({ hasText: 'Seller' }).click();

  await page.getByRole('button', { name: 'Delete User' }).click();
  const sure = page.getByRole('alertdialog');
  await sure.getByRole('textbox').fill('DELETE');
  await sure.getByRole('button', { name: 'Delete', exact: true }).click();

  await expect(page.getByText(why)).toBeVisible();
});

test('and why somebody cannot be banned', async ({ page }) => {
  await open(page, '/admin/people/users', ['MANAGE_USERS'], { '/admin/users': [SELLER] });
  await page.route('http://localhost:8000/admin/users/user-2/ban?**', (route) => route.fulfill({ status: 400, json: { detail: 'Cannot ban an admin' } }));
  await page.getByRole('row').filter({ hasText: 'Seller' }).click();

  await page.getByRole('button', { name: 'Ban User' }).click();
  await page.locator('div').filter({ hasText: 'Are you sure you want to ban' }).getByRole('button', { name: 'Ban User' }).first().click();

  await expect(page.getByText('Cannot ban an admin')).toBeVisible();
});

// ------------------------------------------------------------------------------------------- the payouts of the advertisers

for (const sent of [true, false]) {
  test(`a payout that ran out ${sent ? 'after its gold was sent is cancelled' : 'before it was sent is not: another one takes its place'}`, async ({ page }) => {
    await open(page, '/admin/payments/advertiser', ['MANAGE_PAYMENTS'], {
      '/admin/advertiser-earnings': { advertisers: [] },
      '/advertiser-payments': { total: 1, page: 1, page_size: 50, payments: [{
        id: 'pay-1', advertiser_id: 'user-2', advertiser_name: 'Seller', amount: 12000, status: 'expired', admin_name: 'Boss',
        created_at: '2026-12-20T10:00:00', sent_at: sent ? '2026-12-20T11:00:00' : null, confirmed_at: null, expires_at: '2026-12-22T10:00:00',
        is_expired: true, order_ids: ['order-1'],
      }] },
      'POST /advertiser-payments/pay-1/cancel': { message: 'Payment cancelled', status: 'cancelled' },
    });
    await page.getByRole('row').filter({ hasText: '12,000g' }).click();

    await expect(page.getByRole('button', { name: 'Close', exact: true }).last()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel Payment' })).toHaveCount(sent ? 1 : 0);
    if (!sent) return;
    await page.getByRole('button', { name: 'Cancel Payment' }).click();
    await expect(page.getByText('Payment cancelled')).toBeVisible();
  });
}

// ------------------------------------------------------------------------------------------- an order for somebody

const RATE = { '/advertiser/earnings': { current_rate: 0.15, current_rate_display: '15.00%', current_tier: 'Bronze' }, '/services': [], '/marketing/bundles': { bundles: [] } };

test.describe('the form of the advertisers', () => {
  const gold = (page: Page) => page.locator('input[type="number"]');
  const send = (page: Page) => page.getByRole('button', { name: 'Create Order' });

  test('says to an admin that they earn nothing', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_ORDERS'], RATE);
    await gold(page).fill('70000');

    await expect(page.getByText('You book it as an admin, so nobody earns a commission')).toBeVisible();
    await expect(page.getByText('Your earnings:')).toHaveCount(0);
    await expect(send(page)).toBeEnabled();
  });

  test('is not for an admin without the orders', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_USERS'], RATE);

    await expect(page.getByText("You don't have permission to manage the orders. A superadmin can give you “Manage Orders” in Users.")).toBeVisible();
    await expect(send(page)).toBeDisabled();
  });

  test('says to an advertiser what they earn, also if they are an admin', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_USERS'], RATE, { ...ADMIN, roles: ['customer', 'advertiser', 'admin'] });
    await gold(page).fill('70000');

    await expect(page.getByText('Your earnings: 10,500g (15.00%, Bronze)')).toBeVisible();
    await expect(send(page)).toBeEnabled();
  });
});
