import { expect, test, type Page } from '@playwright/test';

test('Active Orders elects a leader who recruits three boosters', { tag: '@team' }, async ({ browser, baseURL }, testInfo) => {
  test.skip(!testInfo.project.metadata.disposableDemo, 'Needs a fresh disposable local stack');
  test.setTimeout(100_000);
  expect(baseURL).toBe('http://127.0.0.1:13000');

  async function profile(role: string) {
    const page = await browser.newPage({ baseURL, serviceWorkers: 'block', locale: 'en-US', timezoneId: 'Europe/Madrid' });
    await page.route('**/*', route =>
      new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort());
    await page.goto('/api/local/profiles');
    await expect(page.locator('[data-role="' + role + '"]')).toBeVisible();
    // Log in without loading six initial dashboards against the same IP rate limit.
    const id = await page.evaluate(async role => {
      const session = await fetch('/api/local/session/' + role, { method: 'POST', headers: { 'X-Local-Demo': '1' } });
      const { access_token, refresh_token } = await session.json();
      localStorage.setItem('token', access_token);
      localStorage.setItem('refresh_token', refresh_token);
      const me = await fetch('/api/auth/me', { headers: { Authorization: 'Bearer ' + access_token } });
      return (await me.json()).id as string;
    }, role);
    expect(id).toBeTruthy();
    return { page, id };
  }

  async function api(page: Page, path: string, body?: object) {
    const result = await page.evaluate(async ({ path, body }) => {
      const r = await fetch('/api' + path, {
        method: body ? 'POST' : 'GET',
        headers: { Authorization: 'Bearer ' + localStorage.getItem('token'), 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      return { status: r.status, data: await r.json() };
    }, { path, body });
    expect(result.status, path).toBe(200);
    return result.data;
  }

  const customer = await profile('customer');
  const admin = await profile('admin');
  const order = await api(customer.page, '/orders/', {
    service_id: '11111111-2222-4333-8444-000000000004', character_name: 'Teamtest',
    character_realm: 'Silvermoon', region: 'eu', faction: 'alliance',
  });
  await customer.page.close();
  const path = '/orders/' + order.id;
  expect(order.required_boosters).toBe(4);
  await api(admin.page, '/transactions', {
    type: 'payment', order_id: order.id, gold_amount: 50000, arrived_before: 0,
    character_received: 'Localtest', realm_received: 'Silvermoon', without_code: true,
  });
  await expect.poll(async () => (await api(admin.page, path)).status, { timeout: 18000 }).toBe('rolling');
  // Keep the idle profiles off the dashboard, just like switching demo profiles.
  const boosters = [];
  for (const role of ['booster', 'booster2', 'booster3', 'booster4']) {
    const person = await profile(role);
    boosters.push(person);
    await person.page.goto('/booster/queue');
    await person.page.getByText(order.order_number, { exact: true }).first().click();
    const roll = person.page.waitForResponse(r => r.url().endsWith(path + '/roll'));
    await person.page.getByRole('button', { name: 'Healer', exact: true }).click();
    expect((await roll).status()).toBe(200);
    await person.page.goto('/api/local/profiles');
  }
  await admin.page.goto('/admin/orders');
  await admin.page.getByText(order.order_number, { exact: true }).first().click();
  await admin.page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();
  await expect(admin.page.getByRole('button', { name: 'End Roll' })).toBeVisible();
  await expect(admin.page.getByRole('button', { name: 'Assign Booster', exact: true })).toHaveCount(0);
  const close = admin.page.waitForResponse(r => r.url().endsWith(path + '/end-roll'));
  await admin.page.getByRole('button', { name: 'End Roll' }).click();
  const result = await (await close).json();
  await admin.page.goto('/api/local/profiles');
  expect(result.all_rolls.map((r: { role: string }) => r.role)).toEqual(Array(4).fill('healer'));
  expect(result.winning_roll).toEqual(Math.max(...result.all_rolls.map((r: { roll_value: number }) => r.roll_value)));
  const lead = boosters.find(b => b.id === result.winner_id)!;
  await lead.page.goto('/booster/orders');
  await lead.page.getByText(order.order_number, { exact: true }).first().click();
  const team = lead.page.getByRole('region', { name: 'Order team' });
  await expect(team).toContainText('1 of 4 places taken');
  await expect(lead.page.getByText('8,125g each', { exact: true }).first()).toBeVisible();
  const guests = boosters.filter(b => b.id !== lead.id);
  for (const [i, guest] of guests.entries()) {
    await lead.page.bringToFront();
    await team.getByRole('combobox', { name: 'Booster', exact: true }).selectOption({ value: guest.id });
    await team.getByRole('combobox', { name: 'Role', exact: true }).selectOption(['tank', 'healer', 'rdps'][i]);
    const created = lead.page.waitForResponse(r => r.url().endsWith('/team/invite'));
    await team.getByRole('button', { name: 'Send Invitation' }).click();
    expect((await created).status()).toBe(200);
    await expect(team.getByRole('button', { name: 'Start Team' })).toHaveCount(0);
    await guest.page.goto('/booster/orders');
    await guest.page.getByText(order.order_number, { exact: true }).first().click();
    const accepted = guest.page.waitForResponse(r => r.url().endsWith('/accept'));
    await guest.page.getByRole('button', { name: 'Accept Invitation' }).click();
    expect((await accepted).status()).toBe(200);
    await guest.page.goto('/api/local/profiles');
    await lead.page.bringToFront();
    await expect(team).toContainText((i + 2) + ' of 4 places taken', { timeout: 15000 });
  }
  const starting = lead.page.waitForResponse(r => r.url().endsWith('/team/start'));
  await team.getByRole('button', { name: 'Start Team' }).click();
  expect((await starting).status()).toBe(200);
  for (const stage of ['Preparing', 'Boosting', 'Final Stage', 'Wrapping Up', 'Waiting for Completion']) {
    await lead.page.getByRole('button', { name: 'Advance to: ' + stage }).click();
  }
  await lead.page.getByRole('alertdialog', { name: 'Mark as Ready?' }).getByRole('button', { name: 'Mark as Ready' }).click();
  await lead.page.getByRole('button', { name: 'Mark Order Complete' }).click();
  const completed = lead.page.waitForResponse(r => r.url().endsWith(path + '/complete'));
  await lead.page.getByRole('button', { name: 'Complete Order', exact: true }).click();
  expect((await completed).status()).toBe(200);
  await expect(team).toContainText('Completed');
  // Check a non-leader dashboard and verify every guest's own projection.
  for (const guest of guests) {
    const { orders } = await api(guest.page, '/orders/?status=completed&booster_orders=true');
    expect(orders).toContainEqual(expect.objectContaining({ id: order.id, my_payout: 8125 }));
    if (guest !== guests[0]) {
      await guest.page.close();
      continue;
    }
    await guest.page.goto('/booster/orders');
    await guest.page.getByText(order.order_number, { exact: true }).first().click();
    await expect(guest.page.getByRole('region', { name: 'Order team' })).toContainText('4 of 4 places taken');
    await expect(guest.page.getByText('8,125g each', { exact: true }).first()).toBeVisible();
    await guest.page.close();
  }
  const payments = (await api(admin.page, '/booster-payments/queue')).queue;
  expect(payments).toHaveLength(4);
  for (const booster of boosters) {
    const payment = payments.find((row: { booster_id: string }) => row.booster_id === booster.id);
    expect(payment.unpaid_orders).toContainEqual(expect.objectContaining({ order_ids: [order.id], payout_amount: 8125 }));
  }
  await Promise.all([admin, lead].map(({ page }) => page.close()));
});
