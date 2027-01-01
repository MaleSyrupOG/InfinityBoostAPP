import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { PERMISSIONS } from '../src/utils/permissions';
import { goTo } from './shop';

/** What each admin finds in the panel: the pages and the buttons of the permissions of their account, and nothing that the API
 *  would refuse. The API is mocked, with the permission that each route asks for in backend/app/routers. */

const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true,
  has_seen_walkthrough: true,
};
/** The only one who gives permissions. Nothing is saved in their account for it. */
const OWNER = { ...ADMIN, id: 'owner-1', discord_id: '900000000000000801', discord_username: 'Olga', is_owner: true };
const ROUTES: Record<string, string[]> = {
  MANAGE_ORDERS: ['/orders/', '/admin/orders', '/admin/stats', '/admin/reviews', '/admin/boosters', '/admin/bulk-import', '/admin/raids', '/analytics', '/operations'],
  MANAGE_PAYMENTS: [
    '/transactions', '/admin/refunds', '/admin/booster-earnings', '/admin/advertiser-earnings', '/admin/owed', '/admin/gold-receivers', '/booster-payments', '/advertiser-payments',
  ],
  MANAGE_USERS: ['/admin/users'],
  MANAGE_RECRUITMENT: ['/admin/booster-applications', '/admin/advertiser-applications'],
  MANAGE_TIERS: ['/admin/tiers', '/admin/loyalty-tiers', '/admin/milestone-configs', '/admin/referral-reward'],
  VIEW_AUDIT_LOGS: ['/admin/audit-logs'],
  MANAGE_SYSTEM: ['/admin/partners'],
  MANAGE_CATALOG: ['/services/all', '/games/all', '/marketing/bundles/all', '/marketing/flash-sales/all'],
};

const needs = (path: string) => Object.keys(ROUTES).find((permission) => ROUTES[permission].some((one) => path.startsWith(one)));

/** Opens a page of the panel. Returns what the page asked for and the account cannot read or do. The API refuses nothing to the
 *  owner, whose account says no permission. */
async function open(page: Page, path: string, permissions: string[], known: Record<string, unknown> = {}, user: object = ADMIN) {
  const refused: string[] = [];
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const permission = needs(pathname);
    if (permission && user !== OWNER && !permissions.includes(permission)) {
      refused.push(pathname);
      return route.fulfill({ status: 403, json: { detail: 'Your admin account has no permission' } });
    }
    if (pathname === '/auth/me') return route.fulfill({ json: { ...user, admin_permissions: user === OWNER ? null : permissions } });
    const answer = known[`${route.request().method()} ${pathname}`] ?? known[pathname];
    await route.fulfill(answer ? { json: answer } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await goTo(page, path);
  return refused;
}

const PAGES: Record<string, Record<string, string>> = {
  MANAGE_ORDERS: {
    'All Orders': '/admin/orders', Disputes: '/admin/orders/disputes', 'Bulk Import': '/admin/orders/import', 'Raid Runs': '/admin/raids', Reviews: '/admin/people/reviews',
    'Revenue & Trends': '/admin/analytics/revenue', Operations: '/admin/analytics/operations',
  },
  MANAGE_PAYMENTS: {
    'Booster Payouts': '/admin/payments/booster', 'Advertiser Payouts': '/admin/payments/advertiser', Transactions: '/admin/payments/transactions',
    'Gold Receivers': '/admin/payments/receivers',
  },
  MANAGE_USERS: { Users: '/admin/people/users' },
  MANAGE_RECRUITMENT: { Applications: '/admin/people/applications' },
  MANAGE_TIERS: { 'Rates & Rewards': '/admin/payments/rates' },
  VIEW_AUDIT_LOGS: { 'Audit Log': '/admin/system/audit' },
  MANAGE_CATALOG: { Games: '/admin/catalog/games', Services: '/admin/catalog/services', 'Bundles & Sales': '/admin/catalog/bundles' },
  MANAGE_SYSTEM: { Partners: '/admin/system/partners' },
};
const CARDS: Record<string, string[]> = {
  MANAGE_ORDERS: ['Pending Orders', 'Late or At Risk', 'Disputes Not Settled'],
  MANAGE_PAYMENTS: ['Unpaid Boosters', 'Unpaid Advertisers'],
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

test('the permissions have the names of the API, and each one says what it opens', () => {
  // What the API refuses in Discord and on the web says the same word as the panel, where the owner looks for it.
  const code = readFileSync('../backend/app/permissions.py', 'utf8');
  const all = code.match(/^ALL_PERMISSIONS = \[([^\]]*)\]/m)![1].match(/\w+/g)!;
  const words = Object.fromEntries([...code.match(/^WHAT_IT_OPENS = \{(.*)\}/m)![1].matchAll(/(\w+): "([^"]*)"/g)].map(([, name, says]) => [name, says]));

  expect(Object.keys(PERMISSIONS)).toEqual(all);
  for (const name of all) expect(PERMISSIONS[name].toLowerCase()).toBe(words[name] ?? name.replace(/_/g, ' ').toLowerCase());
  expect(PERMISSIONS.MANAGE_SYSTEM).toBe('Manage Partners');
});

test('the owner has the whole panel without any permission in their account', async ({ page }) => {
  await open(page, '/admin', [], {}, OWNER);

  const menu = page.locator('aside').first().getByRole('link');
  await expect(menu.first()).toHaveText('Command Center');
  expect((await menu.allTextContents()).sort()).toEqual(['Command Center', ...Object.values(PAGES).flatMap(Object.keys)].sort());
});

test('a page that the account cannot use says what it needs', async ({ page }) => {
  const refused = await open(page, '/admin', []);
  await expect(page.getByText('Nothing here for the permissions of your account')).toBeVisible();

  for (const [permission, pages] of Object.entries(PAGES)) {
    const name = PERMISSIONS[permission];
    for (const path of [...Object.values(pages), ...(permission === 'MANAGE_ORDERS' ? ['/admin/orders/order-1'] : [])]) {
      await page.evaluate((to) => { history.pushState({}, '', to); dispatchEvent(new PopStateEvent('popstate')); }, path);

      const alert = page.locator('main').getByRole('alert');
      await expect(alert, path).toContainText(`The owner of the website can give you “${name}” in Users.`);
      await expect(alert, path).toContainText("You don't have permission to");
    }
  }
  expect(refused).toEqual([]);
});

// ------------------------------------------------------------------------------------------- an admin who is something else too

/** What every page of the panel reads for its menu, and what each one reads besides. */
const OF_THE_MENU = [
  '/admin/advertiser-applications/stats', '/admin/booster-applications/stats', '/admin/gold-receivers', '/admin/owed', '/operations/disputes/stats', '/orders/',
];
const READS: Record<string, string[]> = {
  '/admin/orders': ['/admin/boosters', '/operations/sla/active'],
  '/admin/orders/order-1': ['/orders/order-1'],
  '/admin/orders/disputes': ['/operations/disputes'],
  '/admin/orders/import': ['/admin/bulk-import/template'],
  '/admin/raids': ['/admin/raids'],
  '/admin/people/reviews': ['/admin/reviews'],
  '/admin/people/users': ['/admin/users'],
  '/admin/people/applications': ['/admin/booster-applications'],
  '/admin/analytics/revenue': ['revenue', 'orders', 'services', 'customers', 'peak-hours', 'booster-performance', 'advertiser-performance'].map((one) => `/analytics/${one}`),
  '/admin/analytics/operations': ['booster-recommendations', 'sla/breaches', 'sla/config', 'sla/stats'].map((one) => `/operations/${one}`),
  '/admin/payments/booster': ['/admin/booster-earnings', '/booster-payments/queue'],
  '/admin/payments/advertiser': ['/admin/advertiser-earnings', '/advertiser-payments/open'],
  '/admin/payments/transactions': ['/admin/refunds', '/transactions', '/transactions/stats/summary'],
  '/admin/payments/receivers': [],
  '/admin/payments/rates': ['/admin/loyalty-tiers', '/admin/milestone-configs', '/admin/referral-reward', '/admin/tiers'],
  '/admin/system/audit': ['', '/actions', '/resource-types', '/users'].map((one) => `/admin/audit-logs${one}`),
  '/admin/system/partners': ['/admin/partners'],
  '/admin/catalog/games': ['/games/all'],
  '/admin/catalog/services': ['/games/all', '/services/all'],
  '/admin/catalog/bundles': ['/games/all', '/marketing/bundles/all', '/marketing/flash-sales/all', '/services/all'],
};
const WHO = { 'an admin': ADMIN, 'an admin whose main role is another one': { ...ADMIN, role: 'advertiser', roles: ['customer', 'advertiser', 'admin'] } };

test('what each page of the menu reads is known here', () => {
  expect(Object.keys(READS).sort()).toEqual([...Object.values(PAGES).flatMap((pages) => Object.values(pages)), '/admin/orders/order-1'].sort());
});

for (const [path, reads] of Object.entries(READS)) {
  for (const [who, user] of Object.entries(WHO)) {
    test(`${path} reads the same for ${who}`, async ({ page }) => {
      const all = [...OF_THE_MENU, ...reads].sort(), asked = new Set<string>();
      page.on('request', (request) => {
        const { origin, pathname } = new URL(request.url());
        if (origin === 'http://localhost:8000' && needs(pathname)) asked.add(pathname);
      });
      await open(page, path, Object.keys(ROUTES), {}, user);

      // All that it reads is what says that it is there: a slow machine can be quiet for a moment before a page asks for the rest
      await page.waitForLoadState('networkidle');
      await expect.poll(() => all.filter((one) => !asked.has(one)), { timeout: 10_000 }).toEqual([]);
      await page.waitForLoadState('networkidle');
      expect([...asked].sort()).toEqual(all);
    });
  }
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

  test(`an admin ${pays ? 'who manages the payments' : 'without the payments'} ${pays ? 'moves' : 'does not move'} the gold of an order in its page`, async ({ page }) => {
    let order: object = ORDER;
    const known = { get '/orders/order-1'() { return order; }, '/orders/order-1/history': [] };
    const path = '/admin/orders/order-1';

    const refused = await open(page, path, permissions, known);
    await expect(page.getByText('80,000g').first()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel Order' })).toBeVisible();  // the buttons are there
    await expect(page.getByRole('button', { name: 'Record Payment' })).toHaveCount(pays ? 1 : 0);

    order = { ...ORDER, status: 'cancelled', gold_paid: 80000, refund: REFUND };
    await page.goto(path);
    await expect(page.getByText('80,000g').first()).toBeVisible();
    const refund = page.getByRole('region', { name: 'Order refund' });
    await expect(refund).toContainText('Pending Refund');
    await expect(refund.getByRole('button', { name: 'Generate Refund Code' })).toHaveCount(pays ? 1 : 0);
    expect(refused).toEqual([]);
  });
}

test('an admin without the payments confirms the one that the customer says they sent', async ({ page }) => {
  const sent = { ...ORDER, payment_submitted_at: '2026-12-26T19:00:00' };
  const refused = await open(page, '/admin/orders', ['MANAGE_ORDERS'], {
    '/orders/order-1': sent, '/orders/order-1/history': [], '/orders/': { orders: [sent], total: 1, page: 1, page_size: 100 },
    'POST /admin/orders/order-1/confirm-payment': { ...sent, status: 'confirmed', gold_paid: 80000 },
  });
  await page.getByRole('row').filter({ hasText: 'WOW-0100' }).click();
  await page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();

  // On its page, where what the customer sent can be seen.
  await expect(page).toHaveURL(/\/admin\/orders\/order-1$/);
  await expect(page.getByText('Submitted', { exact: false }).first()).toBeVisible();
  await page.getByRole('button', { name: 'Confirm Payment' }).first().click();
  await page.getByRole('checkbox', { name: /It came without a code/ }).check();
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
  // Something can be open since they read the question
  const why = 'This account cannot be deleted yet. An order is not over: WOW-1.';
  await open(page, '/admin/people/users', ['MANAGE_USERS'], { '/admin/users': [SELLER] });
  await page.route('http://localhost:8000/admin/users/user-2/deletion', (route) => route.fulfill({ json: { open: [], has_history: true, balance: 0 } }));
  await page.route('http://localhost:8000/admin/users/user-2', (route) => route.fulfill({ status: 409, json: { detail: why } }));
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
  await page.getByRole('alertdialog', { name: 'Ban User' }).getByRole('button', { name: 'Ban User' }).click();

  await expect(page.getByText('Cannot ban an admin')).toBeVisible();
});

const PERSON = {
  discord_avatar: null, is_available: true, is_banned: false, is_guild_member: true, total_completed: 0, average_rating: null,
  advertiser_tier: 'bronze', total_advertised_gold: 0, battle_tag: null, email: null, created_at: '2026-12-01T10:00:00',
};
const HELPER = {
  ...PERSON, id: 'admin-2', discord_id: '900000000000000802', discord_username: 'Hugo', role: 'admin', roles: ['customer', 'admin'],
  is_owner: false, admin_permissions: ['MANAGE_ORDERS'],
};
const PEOPLE = { '/admin/users': [{ ...PERSON, ...OWNER, admin_permissions: null }, HELPER, { ...HELPER, ...ADMIN, is_owner: false }] };
const detail = (page: Page) => page.getByRole('dialog');

test('the owner gives an admin each permission by its name, or all of them', async ({ page }) => {
  await open(page, '/admin/people/users', [], { ...PEOPLE, 'PATCH /admin/users/admin-2/permissions': { message: 'Permissions updated' } }, OWNER);
  await page.getByRole('row').filter({ hasText: 'Hugo' }).click();
  const given = async (press: () => Promise<void>) => {
    const sent = page.waitForRequest((request) => request.method() === 'PATCH' && request.url().endsWith('/permissions'));
    await press();
    return (await sent).postDataJSON().permissions;
  };
  const marks = Object.values(PERMISSIONS).map((name) => detail(page).getByRole('checkbox', { name, exact: true }));
  for (const mark of marks) await expect(mark).toBeVisible();
  await expect(detail(page).getByText(/superadmin/i)).toHaveCount(0);
  // The one that does not open all of its page (who_changes_the_rates in backend/app/permissions.py)
  await expect(detail(page).getByRole('checkbox', { name: 'Manage Tiers' })).toHaveAccessibleDescription(
    'They read Rates & Rewards, and give a tier to somebody else. Only you change what is in it.',
  );

  // Also the last one that is left
  expect(await given(() => marks[0].click())).toEqual([]);
  await expect(marks[0]).not.toBeChecked();
  expect(await given(() => marks[0].click())).toEqual(['MANAGE_ORDERS']);
  expect(await given(() => marks[6].click())).toEqual(['MANAGE_ORDERS', 'MANAGE_SYSTEM']);
  const all = detail(page).getByRole('button', { name: 'Mark all of them' });
  expect(await given(() => all.click())).toEqual(Object.keys(PERMISSIONS));
  for (const mark of marks) await expect(mark).toBeChecked();
  await expect(all).toHaveCount(0);
});

test('the owner signs somebody out everywhere, after a question', async ({ page }) => {
  const asked: string[] = [];
  await open(page, '/admin/people/users', [], PEOPLE, OWNER);
  await page.route('http://localhost:8000/admin/users/*/sign-out', (route) => {
    asked.push(`${route.request().method()} ${new URL(route.request().url()).pathname}`);
    return route.fulfill({ json: { message: 'Hugo is signed out everywhere' } });
  });
  await page.getByRole('row').filter({ hasText: 'Hugo' }).click();
  const press = () => detail(page).getByRole('button', { name: 'Sign Out Everywhere' }).click();
  const question = page.getByRole('alertdialog');

  await press();
  await expect(question).toContainText('Hugo is signed out of every computer and phone. They can sign in again with Discord. '
    + 'To keep them out, take away their admin role in the Discord server, and then ban them.');
  await question.getByRole('button', { name: 'Cancel' }).click();
  expect(asked).toEqual([]);
  await press();
  await question.getByRole('button', { name: 'Sign Out Everywhere' }).click();

  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Hugo is signed out everywhere' })).toBeVisible();
  await expect(question).toHaveCount(0);
  expect(asked).toEqual(['POST /admin/users/admin-2/sign-out']);
});

test('the question about somebody who is no admin says that a ban keeps them out', async ({ page }) => {
  await open(page, '/admin/people/users', [], { '/admin/users': [SELLER] }, OWNER);
  await page.getByRole('row').filter({ hasText: 'Seller' }).click();
  await detail(page).getByRole('button', { name: 'Sign Out Everywhere' }).click();

  await expect(page.getByRole('alertdialog')).toContainText('They can sign in again with Discord. To keep them out, ban them.');
});

test('no other admin signs somebody out, and the owner does it from Settings for themselves', async ({ page }) => {
  await open(page, '/admin/people/users', Object.keys(PERMISSIONS), { '/admin/users': [SELLER] });
  await page.getByRole('row').filter({ hasText: 'Seller' }).click();
  await expect(detail(page).getByRole('button', { name: 'Ban User' })).toBeVisible();
  await expect(detail(page).getByRole('button', { name: 'Sign Out Everywhere' })).toHaveCount(0);

  await page.unrouteAll();
  await open(page, '/admin/people/users', [], PEOPLE, OWNER);
  await page.getByRole('row').filter({ hasText: 'Olga' }).click();
  await expect(detail(page)).toContainText('The owner of the website');
  await expect(detail(page).getByRole('button', { name: 'Sign Out Everywhere' })).toHaveCount(0);
});

test('nobody else changes the owner, and the panel says who they are', async ({ page }) => {
  await open(page, '/admin/people/users', Object.keys(PERMISSIONS), PEOPLE);
  const row = page.getByRole('row').filter({ hasText: 'Olga' });
  await expect(row.getByText('Owner', { exact: true })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'Hugo' }).getByText('Owner', { exact: true })).toHaveCount(0);
  await row.click();

  await expect(detail(page)).toContainText('The owner of the website');
  // Only what the API refuses to the others (refuse_to_touch in backend/app/owner.py).
  await expect(detail(page)).toContainText('Nobody else can change their roles, their tier or their character, ban them or delete their account');
  await expect(detail(page).getByRole('checkbox')).toHaveCount(0);
  for (const name of ['Ban User', 'Delete User', 'Mark all of them']) await expect(detail(page).getByRole('button', { name })).toHaveCount(0);
});

test('the tier of an advertiser is chosen by the admins of the tiers, and the one of the owner only by them', async ({ page }) => {
  const seller = { ...PERSON, id: 'user-2', discord_id: '3', discord_username: 'Sara', role: 'advertiser', roles: ['customer', 'advertiser'] };
  const boss = { ...PERSON, ...OWNER, roles: ['customer', 'advertiser', 'admin'], admin_permissions: null };
  const people = { '/admin/users': [boss, seller] };
  const tiers = () => detail(page).getByRole('combobox');
  const look = async (name: string) => {
    await page.getByRole('row').filter({ hasText: name }).click();
    await expect(detail(page)).toContainText('Advertiser Tier'); // everybody reads which one it is
  };

  await open(page, '/admin/people/users', Object.keys(PERMISSIONS), people);
  await look('Sara');
  await expect(tiers()).toHaveCount(1);
  await page.keyboard.press('Escape');
  await look('Olga');
  await expect(tiers()).toHaveCount(0);

  // Nor their own, as an advertiser
  await page.unrouteAll();
  await open(page, '/admin/people/users', ['MANAGE_USERS', 'MANAGE_TIERS'], { '/admin/users': [{ ...seller, ...ADMIN, roles: ['customer', 'advertiser', 'admin'], is_owner: false }, seller] });
  await look(ADMIN.discord_username);
  await expect(detail(page)).toContainText('Nobody changes their own tier: another admin, or the owner, does it.');
  await expect(tiers()).toHaveCount(0);

  await page.unrouteAll();
  await open(page, '/admin/people/users', [], { ...people, 'POST /admin/tiers/override/owner-1': { changed: true } }, OWNER);
  await look('Olga');
  const sent = page.waitForRequest((request) => request.method() === 'POST' && request.url().includes('/admin/tiers/'));
  await tiers().selectOption('gold');
  expect((await sent).postDataJSON()).toMatchObject({ new_tier: 'gold' });
});

test('the owner changes their own other roles, and cannot ban or delete themselves', async ({ page }) => {
  await open(page, '/admin/people/users', [], { ...PEOPLE, 'PATCH /admin/users/owner-1': { roles_in_discord: true } }, OWNER);
  await page.getByRole('row').filter({ hasText: 'Olga' }).click();
  const sent = page.waitForRequest((request) => request.method() === 'PATCH');

  await detail(page).getByRole('checkbox', { name: 'Booster' }).click();

  expect((await sent).postDataJSON()).toEqual({ roles: ['customer', 'admin', 'booster'] });
  await expect(detail(page).getByRole('checkbox', { name: 'Booster' })).toBeChecked();
  await expect(detail(page)).toContainText('The owner is always an admin');
  for (const name of ['Ban User', 'Delete User']) await expect(detail(page).getByRole('button', { name })).toHaveCount(0);
});

test('an admin reads in their own account who gives them their permissions', async ({ page }) => {
  await open(page, '/admin/people/users', ['MANAGE_USERS'], PEOPLE);
  await page.getByRole('row').filter({ hasText: 'Boss' }).click();

  await expect(detail(page)).toContainText('Only the owner of the website can change your permissions');
  await expect(detail(page).getByText(/superadmin/i)).toHaveCount(0);
  await expect(detail(page).getByRole('checkbox')).toHaveCount(0);
});

const APPLICATION = {
  id: 'app-1', discord_id: OWNER.discord_id, discord_username: 'Olga', character_name: 'Thrall', character_realm: 'Draenor', region: 'EU',
  status: 'pending', admin_notes: null, reviewed_by: null, reviewed_at: null, created_at: '2026-12-28T10:00:00', updated_at: '2026-12-28T10:00:00',
  experience_description: 'Years', specialties: ['raid'], hours_per_week: 10, raiderio_url: null, warcraftlogs_url: null,
  previous_communities: null, languages: ['English'], why_join: 'To sell', other: null,
};

for (const kind of ['booster', 'advertiser']) {
  test(`an admin reads why an application is not approved: ${kind}`, async ({ page }) => {
    const why = 'This is the account of the owner of the website, and only they can change it';
    await open(page, `/admin/people/applications?tab=${kind}s`, ['MANAGE_RECRUITMENT'], { [`/admin/${kind}-applications`]: [APPLICATION] });
    await page.route(`http://localhost:8000/admin/${kind}-applications/app-1/review`, (route) => route.fulfill({ status: 403, json: { detail: why } }));
    await page.getByRole('row').filter({ hasText: 'Olga' }).click();

    await detail(page).getByRole('button', { name: 'Approve' }).click();

    await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Failed to answer the application' })).toContainText(why);
    await expect(detail(page).getByRole('button', { name: 'Reject' })).toBeEnabled();  // which is what they can still do
  });
}

// ------------------------------------------------------------------------------------------- the payouts of the advertisers

for (const sent of [true, false]) {
  test(`a payout that ran out ${sent ? 'after its gold was sent is cancelled' : 'before it was sent is not: another one takes its place'}`, async ({ page }) => {
    await open(page, '/admin/payments/advertiser', ['MANAGE_PAYMENTS'], {
      '/admin/advertiser-earnings': { advertisers: [] },
      '/admin/hand-overs': { orders: [] }, '/advertiser-payments': { total: 0, payments: [] }, '/advertiser-payments/open': { total: 1, payments: [{
        id: 'pay-1', advertiser_id: 'user-2', advertiser_name: 'Seller', amount: 12000, status: 'expired', admin_id: 'admin-1', admin_name: 'Boss',
        created_at: '2026-12-20T10:00:00', sent_at: sent ? '2026-12-20T11:00:00' : null, confirmed_at: null, expires_at: '2026-12-22T10:00:00',
        is_expired: true, order_ids: ['order-1'],
      }] },
      'POST /advertiser-payments/pay-1/cancel': { message: 'Payout cancelled', status: 'cancelled' },
    });
    await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click();

    await expect(page.getByRole('button', { name: 'Close', exact: true }).last()).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel Payout' })).toHaveCount(sent ? 1 : 0);
    if (!sent) return;
    await page.getByRole('button', { name: 'Cancel Payout' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel Payout' }).click();
    await expect(page.getByText('Payout of 12,000g for Seller cancelled')).toBeVisible();
  });
}

// ------------------------------------------------------------------------------------------- an order for somebody

const RATE = { '/advertiser/earnings': { current_rate: 0.15, current_rate_display: '15%', current_tier: 'Bronze' }, '/services': [], '/marketing/bundles': { bundles: [] } };

test.describe('the form of the advertisers', () => {
  const gold = (page: Page) => page.locator('input[type="number"]');
  const send = (page: Page) => page.getByRole('button', { name: 'Book Order' });
  const fill = async (page: Page) => {
    await page.getByLabel(/^Customer Discord ID/).fill('900000000000000001');
    for (const name of ['EU', 'Horde']) await page.getByRole('radio', { name, exact: true }).check();
    for (const name of [/^Character Name/, /^Realm/]) await page.getByLabel(name).fill('Thrall');
    await gold(page).fill('70000');
  };

  test('says to an admin that they earn nothing', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_ORDERS'], RATE);
    await fill(page);

    await expect(page.getByText('You book it as an admin, so nobody earns a commission')).toBeVisible();
    await expect(page.getByText('Your commission:')).toHaveCount(0);
    await expect(send(page)).toBeEnabled();
  });

  test('is not for an admin without the orders', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_USERS'], RATE);
    await fill(page);

    await expect(page.getByText("You don't have permission to manage the orders. The owner of the website can give you “Manage Orders” in Users.")).toBeVisible();
    await expect(send(page)).toBeDisabled();
  });

  test('says to an advertiser what they earn, also if they are an admin', async ({ page }) => {
    await open(page, '/advertiser/create', ['MANAGE_USERS'], RATE, { ...ADMIN, roles: ['customer', 'advertiser', 'admin'] });
    await fill(page);

    await expect(page.getByText('Your commission: 10,500g (15%, Bronze)')).toBeVisible();
    await expect(send(page)).toBeEnabled();
  });
});
