import { expect, test, type Page } from '@playwright/test';

async function api(page: Page, path: string, method = 'GET', body?: object) {
  const result = await page.evaluate(async ({ path, method, body }) => {
    const response = await fetch('/api' + path, {
      method,
      headers: { Authorization: 'Bearer ' + localStorage.getItem('token'), 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    return { status: response.status, data: await response.json() };
  }, { path, method, body });
  expect(result.status, method + ' ' + path).toBe(200);
  return result.data;
}

test('Reassign an active order across open sessions and queue one payout', async ({ browser, baseURL }, testInfo) => {
  test.skip(!testInfo.project.metadata.disposableDemo, 'Completes an order, requires a disposable database');
  test.setTimeout(75_000);
  expect(baseURL).toBe('http://127.0.0.1:13000');
  async function profile(role: string) {
    const page = await browser.newPage({ baseURL, serviceWorkers: 'block' });
    await page.route('**/*', route =>
      new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort()
    );
    await page.goto('/api/local/profiles');
    const me = page.waitForResponse(r => r.url().endsWith('/api/auth/me'));
    await page.locator('[data-role="' + role + '"]').click();
    const user = await (await me).json();
    return { page, id: user.id as string };
  }
  const customer = await profile('customer');
  const admin = await profile('admin');
  const first = await profile('booster');
  const second = await profile('booster2');
  expect(first.id).not.toBe(second.id);
  const order = await api(customer.page, '/orders/', 'POST', {
    service_id: '11111111-2222-4333-8444-000000000001', character_name: 'Handover',
    character_realm: 'Silvermoon', region: 'eu', faction: 'alliance',
  });
  const path = '/orders/' + order.id;
  await api(admin.page, '/transactions', 'POST', {
    type: 'payment', order_id: order.id, gold_amount: 50000,
    character_received: 'Localtest', realm_received: 'Silvermoon',
  });
  await api(admin.page, '/admin' + path + '/assign?booster_id=' + first.id, 'POST');
  await first.page.reload();
  await first.page.getByText(order.order_number, { exact: true }).first().click();
  await first.page.getByRole('button', { name: /Advance to: Preparing/ }).click();
  await expect(first.page.getByRole('button', { name: /Advance to: In Progress/ })).toBeVisible();

  await admin.page.goto('/admin/orders');
  await admin.page.getByText(order.order_number, { exact: true }).first().click();
  await admin.page.getByRole('button', { name: 'Reassign Booster', exact: true }).click();
  await admin.page.getByLabel('New booster', { exact: true }).selectOption(second.id);
  await admin.page.getByLabel('Reassignment reason').fill('Shift change');
  const handover = admin.page.waitForResponse(r => r.url().endsWith(path + '/reassign'));
  await admin.page.getByRole('button', { name: 'Confirm Reassignment' }).click();
  expect((await handover).status()).toBe(200);
  await expect(first.page.getByText(order.order_number, { exact: true })).toHaveCount(0);
  await expect(first.page.getByRole('button', { name: /Advance to/ })).toHaveCount(0);
  await second.page.getByText(order.order_number, { exact: true }).first().click();
  await second.page.getByRole('button', { name: 'Start Order', exact: true }).click();
  for (const stage of ['Preparing', 'In Progress', 'Final Stage', 'Wrapping Up', 'Waiting for Completion']) {
    await second.page.getByRole('button', { name: 'Advance to: ' + stage }).click();
  }
  await second.page.getByRole('dialog').getByRole('button', { name: 'Confirm', exact: true }).click();
  await second.page.getByRole('button', { name: 'Mark Order Complete' }).click();
  const completed = second.page.waitForResponse(r => r.url().endsWith(path + '/complete'));
  await second.page.getByRole('button', { name: 'Complete Order', exact: true }).click();
  expect((await completed).status()).toBe(200);
  expect(await api(customer.page, path)).toMatchObject({
    status: 'completed', booster_id: second.id, gold_paid: 50000,
  });
  const { queue } = await api(admin.page, '/booster-payments/queue');
  const payouts = queue.flatMap((item: { booster_id: string; unpaid_orders: { order_id: string; payout_amount: number }[] }) =>
    item.unpaid_orders.filter(o => o.order_id === order.id).map(o => [item.booster_id, o.payout_amount]));
  expect(payouts).toEqual([[second.id, 32500]]);
  await Promise.all([customer, admin, first, second].map(({ page }) => page.close()));
});
