import { expect, test, type Page } from '@playwright/test';

/** What an admin does from the panel is what they can do from Discord: cancelling with a reason, starting only what has a
 *  booster, and the admin role, which only the server gives. The API is mocked. */

const ADMIN = {
  id: 'admin-1', discord_id: '100003', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'],
  admin_permissions: ['*'], has_seen_walkthrough: true, is_guild_member: true,
};
const ORDER = {
  id: 'order-1', order_number: 'WOW-0060', verification_code: 'PAY-1', customer_id: 'c-1', booster_id: null as string | null, advertiser_id: null,
  service_id: 's-1', service_name: 'Mythic+ 10', status: 'confirmed', total_gold: 50000, gold_paid: 50000, character_name: 'Thrall',
  character_realm: 'Draenor', character_class: null, faction: 'horde', region: 'eu', notes: null, selected_options: null,
  discord_channel_id: null, created_at: '2026-12-01T10:00:00', updated_at: '2026-12-01T10:00:00', completed_at: null,
  payment_submitted_at: null, payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, assembly_status: null,
  required_boosters: 1, role_template_override: null, current_step: null, version: 3, order_boosters: [] as object[],
};
const person = (id: string, name: string, roles: string[]) => ({
  id, discord_id: `90000000000000000${id.length}`, discord_username: name, discord_avatar: null, role: roles[roles.length - 1], roles,
  is_available: true, is_banned: false, is_guild_member: true, total_completed: 0, average_rating: null, total_advertised_gold: 0,
  advertiser_tier: 'bronze', battle_tag: null, email: null, created_at: '2026-12-01T10:00:00', admin_permissions: [],
});

async function open(page: Page, path: string, order: Partial<typeof ORDER> = {}, answers: Record<string, unknown> = {}) {
  const state = { ...ORDER, ...order };
  const sent: { method: string; path: string; body: Record<string, unknown> }[] = [];
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname === '/auth/me') return route.fulfill({ json: ADMIN });
    if (request.method() !== 'GET') {
      sent.push({ method: request.method(), path: pathname, body: request.postDataJSON() });
      return route.fulfill({ json: answers[pathname] ?? state });
    }
    const known: Record<string, unknown> = {
      '/orders/order-1': state, '/orders/order-1/history': [], '/orders/': { orders: [state], total: 1, page: 1, page_size: 100 },
      '/admin/stats': { total_orders: 9, orders_by_status: { pending: 4 }, total_gold_earned: 0, orders_today: 1 },
      '/admin/boosters': [person('b-1', 'Ana', ['customer', 'booster']), person('b-22', 'Bea', ['customer', 'booster'])], ...answers,
    };
    return route.fulfill({ json: known[pathname] ?? known[`${pathname}/`] ?? [] });
  });
  await page.goto(path);
  return sent;
}

const dialog = (page: Page) => page.getByRole('alertdialog');

for (const where of ['the order', 'the list'] as const) {
  for (const reason of ['  The raid is closed  ', '']) {
    test(`an admin cancels from ${where} ${reason ? 'and says why' : 'without a reason'}`, async ({ page }) => {
      const sent = await open(page, where === 'the order' ? '/admin/orders/order-1' : '/admin/orders');
      if (where === 'the list') await page.getByText('WOW-0060', { exact: true }).first().click();
      await page.getByRole('button', { name: where === 'the order' ? 'Cancel' : 'Cancel Order', exact: true }).click();

      await expect(dialog(page)).toContainText('The customer and the boosters of the order read it, here and in Discord');
      if (reason) await dialog(page).getByLabel('Reason (optional)').fill(reason);
      await dialog(page).getByRole('textbox', { name: 'Type CANCEL to confirm' }).fill('CANCEL');
      await dialog(page).getByRole('button', { name: 'Cancel Order', exact: true }).click();

      await expect(page.getByText('Order cancelled')).toBeVisible();
      expect(sent).toEqual([{
        method: 'PATCH', path: '/orders/order-1', body: { status: 'cancelled', ...(reason ? { reason: 'The raid is closed' } : {}) },
      }]);
    });
  }
}

test('a reason that was written for one order is not there for the next', async ({ page }) => {
  await open(page, '/admin/orders/order-1');
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  await dialog(page).getByLabel('Reason (optional)').fill('Wrong order');
  await dialog(page).getByRole('button', { name: 'Cancel', exact: true }).click();

  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  await expect(dialog(page).getByLabel('Reason (optional)')).toHaveValue('');
});

for (const booster of [null, 'b-1']) {
  test(`an order ${booster ? 'with' : 'without'} a booster ${booster ? 'can' : 'cannot'} be started by hand`, async ({ page }) => {
    await open(page, '/admin/orders/order-1', { booster_id: booster });
    await page.getByRole('button', { name: 'Override Status', exact: true }).first().click();

    const options = page.getByLabel('Target status').getByRole('option');
    await expect(options.filter({ hasText: 'In Progress' })).toHaveCount(booster ? 1 : 0);
    await expect(page.getByText('Nobody has this order yet: assign a booster to start it.')).toHaveCount(booster ? 0 : 1);
  });
}

for (const status of ['pending', 'confirmed', 'in_progress']) {
  test(`the booster of an order that is ${status} can be changed, and it says what happens`, async ({ page }) => {
    const sent = await open(page, '/admin/orders/order-1', { booster_id: 'b-1', status });
    await page.getByRole('button', { name: 'Reassign Booster' }).click();

    await expect(page.getByText(status === 'pending'
      ? 'The order starts with the new booster when it is paid.'
      : 'The order starts at once with the new booster, from its first stage.')).toBeVisible();
    await page.getByLabel('New booster').selectOption('b-22');
    await page.getByLabel('Reassignment reason').fill('Shift change');
    await page.getByRole('button', { name: 'Confirm Reassignment' }).click();
    await expect.poll(() => sent.map(({ path }) => path)).toEqual(['/admin/orders/order-1/reassign']);
  });
}

test('the panel shows who is an admin and says where it is changed', async ({ page }) => {
  const chief = person('u-1', 'Chief', ['customer', 'admin']);
  await open(page, '/admin/people/users', {}, { '/admin/users': [chief] });
  await page.getByText('Chief', { exact: true }).click();

  const box = page.getByRole('checkbox', { name: 'Admin' });
  await expect(box).toBeChecked();
  await expect(box).toBeDisabled();
  await expect(page.getByText('The Admin role is given and taken away in the Discord server')).toBeVisible();
});

for (const discord of [true, false, null]) {
  test(`changing a role says ${discord === false ? 'that Discord did not do it' : 'that it is done'} (${discord})`, async ({ page }) => {
    const user = person('u-1', 'Bruno', ['customer', 'booster']);
    const sent = await open(page, '/admin/people/users', {}, {
      '/admin/users': [user], '/admin/users/u-1': { ...user, roles: ['customer', 'booster', 'advertiser'], roles_in_discord: discord },
    });
    await page.getByText('Bruno', { exact: true }).click();
    await page.getByRole('checkbox', { name: 'Advertiser' }).click();

    await expect(page.getByText(discord === false
      ? 'Discord did not change it, and the website follows the server: change it there, or it goes back in some minutes.'
      : 'User roles updated.')).toBeVisible();
    expect(sent.map(({ body }) => body)).toEqual([{ roles: ['customer', 'booster', 'advertiser'] }]);
  });
}

test('the card of the pending orders has no arrow', async ({ page }) => {
  // It compared all the orders of two periods: more orders looked like something bad, with none pending
  await open(page, '/admin/people/users');
  await page.route('**/analytics/revenue**', (route) => route.fulfill({
    json: { total_orders: new URL(route.request().url()).searchParams.get('days') === '7' ? 30 : 40, total_revenue: 0, data: [] },
  }));
  await page.reload();

  const card = (name: string) => page.getByText(name, { exact: true }).locator('xpath=ancestor::div[contains(@class, "bg-wow-card")][1]');
  await expect(card('Total Orders')).toContainText('+200.0%');
  await expect(card('Pending')).toContainText('4');
  await expect(card('Pending')).not.toContainText('%');
});
