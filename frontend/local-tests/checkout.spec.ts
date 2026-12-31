import { expect, test } from '@playwright/test';

test.beforeEach(async ({ context, baseURL }) => {
  await context.route('**/*', route =>
    new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort()
  );
});

for (const role of ['admin', 'customer', 'booster', 'booster2', 'booster3', 'booster4', 'advertiser']) {
  test(`Open the local ${role} profile`, async ({ page }) => {
    await page.goto('/local/');
    const me = page.waitForResponse(r => r.url().endsWith('/api/auth/me'));
    await page.locator(`[data-role="${role}"]`).click();
    const user = await (await me).json();
    expect(user.roles).toContain(role.startsWith('booster') ? 'booster' : role);
    if (/^booster[234]$/.test(role)) expect(user.discord_username).toBe('Local Booster ' + role.slice(-1));
    await expect(page).not.toHaveURL(/\/local\//);
    await page.waitForLoadState('networkidle');
    await page.getByRole('link', { name: 'Switch profile' }).click({ timeout: 3000 });
    await expect(page.getByRole('heading', { name: 'Elige tu perfil de prueba' })).toBeVisible();
    const nextRole = role === 'admin' ? 'customer' : 'admin';
    const switched = page.waitForResponse(r => r.url().endsWith('/api/auth/me'));
    await page.locator(`[data-role="${nextRole}"]`).click();
    expect((await (await switched).json()).role).toBe(nextRole);
  });
}

test('The page of profiles comes back to the page that asked to sign in', async ({ page }) => {
  await page.goto('/settings');
  await expect(page.getByRole('heading', { name: 'Sign In First' })).toBeVisible();
  await page.getByRole('main').getByRole('button', { name: 'Sign in with Discord' }).click();
  await page.locator('[data-role="customer"]').click();
  await expect(page).toHaveURL('/settings');
  await expect(page.getByRole('button', { name: 'Save Changes' })).toBeVisible();
});

test('Customer receives the same payment code as the order API', async ({ page }) => {
  await page.goto('/local/');
  await page.locator('[data-role="customer"]').click();
  await page.getByText('Mythic+ 10 · Local', { exact: true }).first().click();
  await page.getByRole('button', { name: /order now/i }).first().click();
  await page.getByLabel(/character name/i).fill('Localtest');
  await page.getByLabel(/realm/i).fill('Silvermoon');
  await page.getByLabel(/class/i).selectOption('paladin');
  await page.getByRole('radio', { name: 'EU', exact: true }).check();
  await page.getByRole('radio', { name: 'Horde', exact: true }).check();
  const created = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/api/orders/'));
  await page.getByRole('button', { name: /^order for/i }).click();
  const response = await created;
  expect(response.ok()).toBeTruthy();
  const order = await response.json();
  try {
    expect(order.total_gold).toBe(50000);
    expect(order.verification_code).toMatch(/^PAY-[A-Z0-9]{8}$/);
    await expect(page).toHaveURL(new RegExp(`/lookup\\?order=${order.order_number}$`));
    await expect(page.getByText('How to Pay:')).toBeInViewport();
    await expect(page.getByText('Mythic+ 10 · Local', { exact: true })).toBeVisible();
    await expect(page.getByText('Not assigned yet')).toBeVisible();
    await expect(page.locator("dl > div").filter({ hasText: "Payment Code" }).getByText(order.verification_code, { exact: true })).toBeVisible();
  } finally {
    const cancelled = await page.evaluate(async id => {
      const result = await fetch('/api/orders/' + id + '/cancel', {
        method: 'POST', headers: { Authorization: 'Bearer ' + localStorage.getItem('token') },
      });
      return result.ok;
    }, order.id);
    expect(cancelled).toBe(true);
  }
});
