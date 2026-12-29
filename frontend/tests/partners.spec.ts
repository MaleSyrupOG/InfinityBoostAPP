import { expect, test, type Page } from '@playwright/test';

/** Partners: how many orders of each one can wait for their payment at once. The API is mocked. */

const OWNER = {
  id: 'owner-1', discord_id: '900000000000000801', discord_username: 'Olga', role: 'admin', roles: ['customer', 'admin'], is_owner: true,
  is_guild_member: true, has_seen_walkthrough: true,
};
const GUILD = {
  id: 'p-1', name: 'Guild', permissions: ['catalog:read', 'orders:create'], rate_limit_per_minute: 60, max_unpaid_orders: 35, unpaid_orders: 12,
  is_active: true, created_at: '2026-12-01T10:00:00', revoked_at: null, last_used_at: null, order_count: 40,
};

/** Opens Partners. Returns what the page sends. */
async function open(page: Page) {
  const sent: { method: string; path: string; body: Record<string, unknown> }[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request(), { pathname } = new URL(request.url());
    if (pathname === '/auth/me') return route.fulfill({ json: OWNER });
    if (!pathname.startsWith('/admin/partners')) return route.fulfill({ status: 404, json: { detail: 'Not mocked' } });
    if (request.method() === 'GET') return route.fulfill({ json: [GUILD] });
    const body = request.postDataJSON();
    sent.push({ method: request.method(), path: pathname, body });
    await route.fulfill({ json: { ...GUILD, ...body, api_key: 'ib_key_42' } });
  });
  await page.goto('/admin/system/partners');
  await expect(page.getByRole('row').filter({ hasText: 'Guild' })).toBeVisible();
  return sent;
}

test('the list says how many orders wait for their payment, and how many can', async ({ page }) => {
  await open(page);

  await expect(page.getByRole('columnheader', { name: 'Unpaid Orders' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'Guild' }).getByText('12 / 35', { exact: true })).toBeVisible();
});

test('a new partner can have 20, or what the owner writes', async ({ page }) => {
  const sent = await open(page);
  for (const [written, saved] of [[null, 20], ['7', 7]] as const) {
    await page.getByRole('button', { name: 'Create Partner' }).first().click();
    const form = page.getByRole('dialog', { name: 'Create API Partner' });
    await form.getByPlaceholder('e.g., Community XYZ').fill('New guild');
    await expect(form.getByLabel('Unpaid Orders at Once')).toHaveValue('20');
    await expect(form.getByText('Each one has a payment ticket in Discord, whose category takes 50 from everybody.')).toBeVisible();
    if (written) await form.getByLabel('Unpaid Orders at Once').fill(written);
    await form.getByRole('button', { name: 'Create Partner' }).click();
    await form.getByRole('button', { name: 'Done' }).click();

    expect(sent[sent.length - 1]).toMatchObject({ method: 'POST', path: '/admin/partners', body: { max_unpaid_orders: saved, rate_limit_per_minute: 60 } });
  }
});

test('the owner changes the number of a partner', async ({ page }) => {
  const sent = await open(page);
  await page.getByRole('row').filter({ hasText: 'Guild' }).click();
  const form = page.getByRole('dialog', { name: 'Edit: Guild' });
  await expect(form.getByLabel('Unpaid Orders at Once')).toHaveValue('35');

  await form.getByLabel('Unpaid Orders at Once').fill('50');
  await form.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Partner updated')).toBeVisible();
  expect(sent).toEqual([{ method: 'PUT', path: '/admin/partners/p-1', body: { max_unpaid_orders: 50 } }]);
});

test('a change of something else does not send the number, which another admin can have changed since', async ({ page }) => {
  const sent = await open(page);
  await page.getByRole('row').filter({ hasText: 'Guild' }).click();
  const form = page.getByRole('dialog', { name: 'Edit: Guild' });

  await form.getByRole('textbox').first().fill('Old guild');
  await form.getByLabel('orders:read').check();
  await form.getByLabel('orders:create').uncheck();
  await form.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Partner updated')).toBeVisible();
  expect(sent.map(({ body }) => body)).toEqual([{ name: 'Old guild', permissions: ['catalog:read', 'orders:read'] }]);
});

for (const number of ['0', '501', '']) {
  test(`the form does not take a number that the API refuses: ${number || 'nothing'}`, async ({ page }) => {
    const sent = await open(page);
    await page.getByRole('row').filter({ hasText: 'Guild' }).click();
    const form = page.getByRole('dialog', { name: 'Edit: Guild' });

    await form.getByLabel('Unpaid Orders at Once').fill(number);
    await form.getByRole('button', { name: 'Save Changes' }).click();

    expect(await form.getByLabel('Unpaid Orders at Once').evaluate((field: HTMLInputElement) => field.validity.valid)).toBe(false);
    expect(sent).toEqual([]);
  });
}
