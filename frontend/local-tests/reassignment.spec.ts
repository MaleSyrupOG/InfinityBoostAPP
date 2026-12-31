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

test('Reassign an active order across open sessions and queue one payout', { tag: '@payout' }, async ({ browser, baseURL }, testInfo) => {
  test.skip(!testInfo.project.metadata.disposableDemo, 'Completes an order, requires a disposable database');
  test.setTimeout(75_000);
  expect(baseURL).toBe('http://127.0.0.1:13000');
  async function profile(role: string, path?: string) {
    const page = await browser.newPage({ baseURL, serviceWorkers: 'block' });
    await page.route('**/*', route =>
      new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort()
    );
    await page.goto('/api/local/profiles');
    await expect(page.locator('[data-role="' + role + '"]')).toBeVisible();
    // Four people share one address here, and the API counts requests per address:
    // log in without loading a dashboard that this test does not look at.
    const id = await page.evaluate(async role => {
      const session = await fetch('/api/local/session/' + role, { method: 'POST', headers: { 'X-Local-Demo': '1' } });
      const { access_token, refresh_token } = await session.json();
      localStorage.setItem('token', access_token);
      localStorage.setItem('refresh_token', refresh_token);
      const me = await fetch('/api/auth/me', { headers: { Authorization: 'Bearer ' + access_token } });
      return (await me.json()).id as string;
    }, role);
    expect(id).toBeTruthy();
    if (path) await page.goto(path);
    return { page, id };
  }
  const customer = await profile('customer');
  const admin = await profile('admin');
  const first = await profile('booster', '/booster/orders');
  const second = await profile('booster2', '/booster/orders');
  expect(first.id).not.toBe(second.id);
  const order = await api(customer.page, '/orders/', 'POST', {
    service_id: '11111111-2222-4333-8444-000000000001', character_name: 'Handover',
    character_realm: 'Silvermoon', region: 'eu', faction: 'alliance',
  });
  const path = '/orders/' + order.id;
  await api(admin.page, '/transactions', 'POST', {
    type: 'payment', order_id: order.id, gold_amount: 50000, arrived_before: 0,
    character_received: 'Localtest', realm_received: 'Silvermoon', without_code: true,
  });
  // The local bot opens the roll of a paid order. Naming the booster ends it and starts the order.
  await expect.poll(async () => (await api(admin.page, path)).status, { timeout: 18_000 }).toBe('rolling');
  await api(admin.page, '/admin' + path + '/assign?booster_id=' + first.id, 'POST');
  expect(await api(admin.page, path)).toMatchObject({
    status: 'in_progress', booster_id: first.id, roll_ends_at: null, roll_winner_id: null,
  });
  await first.page.reload();
  await first.page.getByText(order.order_number, { exact: true }).first().click();
  await first.page.getByRole('button', { name: /Advance to: Preparing/ }).click();
  await expect(first.page.getByRole('button', { name: /Advance to: Boosting/ })).toBeVisible();

  await admin.page.goto('/admin/orders');
  await admin.page.getByText(order.order_number, { exact: true }).first().click();
  await admin.page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();
  await admin.page.getByRole('button', { name: 'Reassign Booster', exact: true }).click();
  await admin.page.getByLabel('New Booster').selectOption(second.id);
  await admin.page.getByLabel('Reason').fill('Shift change');
  const handover = admin.page.waitForResponse(r => r.url().endsWith(path + '/reassign'));
  await admin.page.locator('#order-form').getByRole('button', { name: 'Reassign Booster' }).click();
  expect((await handover).status()).toBe(200);
  await expect(first.page.getByText(order.order_number, { exact: true })).toHaveCount(0);
  await expect(first.page.getByRole('button', { name: /Advance to/ })).toHaveCount(0);
  await second.page.getByText(order.order_number, { exact: true }).first().click();
  // The order goes on with its new booster: there is nothing to start again.
  await expect(second.page.getByRole('button', { name: 'Start Order', exact: true })).toHaveCount(0);
  for (const stage of ['Preparing', 'Boosting', 'Final Stage', 'Wrapping Up', 'Waiting for Completion']) {
    await second.page.getByRole('button', { name: 'Advance to: ' + stage }).click();
  }
  await second.page.getByRole('alertdialog', { name: 'Mark as Ready?' }).getByRole('button', { name: 'Mark as Ready' }).click();
  await second.page.getByRole('button', { name: 'Mark Order Complete' }).click();
  const completed = second.page.waitForResponse(r => r.url().endsWith(path + '/complete'));
  await second.page.getByRole('button', { name: 'Complete Order', exact: true }).click();
  expect((await completed).status()).toBe(200);
  expect(await api(customer.page, path)).toMatchObject({
    status: 'completed', booster_id: second.id, gold_paid: 50000,
  });
  const { queue } = await api(admin.page, '/booster-payments/queue');
  const payouts = queue.flatMap((item: { booster_id: string; unpaid_orders: { order_ids: string[]; payout_amount: number }[] }) =>
    item.unpaid_orders.filter(o => o.order_ids[0] === order.id).map(o => [item.booster_id, o.payout_amount]));
  expect(payouts).toEqual([[second.id, 32500]]);
  await test.step('One payout stays reserved until the correct booster confirms', async () => {
    const panel = admin.page;
    const listing = panel.waitForResponse(r => new URL(r.url()).pathname === '/api/booster-payments');
    await panel.goto('/admin/payments/booster?tab=history');
    const historyResponse = await listing;
    expect(historyResponse.status()).toBe(200);
    expect(historyResponse.headers()['cache-control']).toContain('no-store');
    expect(historyResponse.request().headers()['cache-control']).toContain('no-cache');
    const pay = panel.getByRole('button', { name: 'Start Payout', exact: true });
    await expect(pay).toHaveCount(1);
    await pay.click();
    const initiated = panel.waitForResponse(r => r.url().endsWith('/booster-payments/initiate'));
    await panel.getByRole('dialog').getByRole('button', { name: 'Start Payout' }).click();
    const { id, payment_code } = await (await initiated).json();
    await expect(panel.getByText('Payout Detail', { exact: true })).toBeVisible();
    await expect(pay).toHaveCount(0);
    await panel.reload();
    const active = panel.getByRole('region', { name: 'Active Payouts' });
    await expect(active).toContainText(order.order_number);
    await expect(pay).toHaveCount(0);
    await active.getByRole('button', { name: 'Manage' }).click();
    await panel.getByRole('button', { name: 'View Code' }).click();
    await expect(panel.getByText(payment_code, { exact: true })).toBeVisible();
    const sent = panel.waitForResponse(r => r.url().endsWith('/' + id + '/mark-sent'));
    await panel.getByRole('button', { name: 'Mark as Sent', exact: true }).click();
    await panel.getByRole('alertdialog', { name: 'Mark as Sent?' }).getByRole('button', { name: 'Mark as Sent', exact: true }).click();
    expect((await sent).status()).toBe(200);
    await expect(active).toContainText('Awaiting Confirmation');
    await expect(pay).toHaveCount(0);
    // Whoever lost the order has no payout to confirm, and its code is not for them
    await first.page.goto('/booster/earnings');
    await expect(first.page.getByText('Not paid yet', { exact: true })).toBeVisible();
    await expect(first.page.getByPlaceholder(/^e\.g\., PAY-/)).toHaveCount(0);
    expect(await first.page.evaluate(async code => (await fetch('/api/booster-payments/confirm', {
      method: 'POST', headers: { Authorization: 'Bearer ' + localStorage.getItem('token'), 'Content-Type': 'application/json' }, body: JSON.stringify({ payment_code: code }),
    })).status, payment_code)).toBe(403);
    await second.page.goto('/booster/earnings');
    await second.page.getByPlaceholder(/^e\.g\., PAY-/).fill(payment_code);
    const confirmation = second.page.waitForResponse(r => r.url().endsWith('/booster-payments/confirm'));
    await second.page.getByRole('button', { name: 'Confirm Payout' }).click();
    expect((await confirmation).status()).toBe(200);
    await panel.bringToFront();
    await expect(active).not.toContainText(order.order_number, { timeout: 15_000 });
    const receiptRow = panel.getByRole('row').filter({ hasText: order.order_number })
      .filter({ hasText: 'Confirmed' });
    await expect(receiptRow).toHaveCount(1);
    await expect(pay).toHaveCount(0);
    const history = await api(panel, '/booster-payments');
    const records = history.payments.filter((payment: { id: string }) => payment.id === id);
    expect(records).toHaveLength(1);
    expect(records[0]).toMatchObject({ status: 'confirmed', amount: 32500, order_numbers: [order.order_number] });
    const transactions = await api(panel, '/transactions/order/' + order.order_number);
    expect(transactions.filter((t: { type: string }) => t.type === 'payout')).toHaveLength(1);
  });
  await Promise.all([customer, admin, first, second].map(({ page }) => page.close()));
});
