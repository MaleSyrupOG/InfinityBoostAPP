import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';

/**
 * What an admin has to do something about shows in their lists, and what a booster writes shows at once.
 * Who gets each notice is in backend/tests/test_who_hears.py.
 */

const person = (role: string) => ({
  id: `${role}-1`, discord_id: '900000000000000002', discord_username: 'Live Person', discord_avatar: null,
  role, roles: [...new Set(['customer', role])], is_owner: role === 'admin', is_guild_member: true, is_banned: false,
  has_seen_walkthrough: true,
});

const order = (changes: object = {}) => ({
  id: 'order-1', order_number: 'WOW-1', status: 'pending', total_gold: 50000, gold_paid: 0, customer_id: 'customer-1',
  booster_id: null, service_id: 's-1', service_name: 'Mythic+ 10', character_name: 'Thrall', character_realm: 'Draenor',
  character_class: null, faction: 'horde', region: 'eu', notes: null, selected_options: null, required_boosters: 1,
  assembly_status: null, role_template_override: null, order_boosters: [], created_at: '2026-12-28T10:00:00',
  updated_at: '2026-12-28T10:00:00', completed_at: null, payment_submitted_at: null, payment_rejection_reason: null,
  customer_discord_username: 'Carla', ...changes,
});

/** Opens a page as somebody with this role. `answers` are the ones of the API, by path: a value, or what makes it. */
async function open(page: Page, role: string, path: string, answers: Record<string, unknown>) {
  let socket: WebSocketRoute | undefined;
  // React's strict mode opens one connection that it closes at once. The page signs in on the other.
  await page.routeWebSocket('**/ws/orders', (ws) => {
    ws.onMessage(() => {
      socket = ws;
      ws.send(JSON.stringify({ type: 'connected' }));
    });
  });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const answer = pathname in answers ? answers[pathname]
      : pathname === '/auth/me' ? person(role)
        : pathname === '/notifications/unread-count' ? { unread_count: 0 }
          : [];
    await route.fulfill({ json: typeof answer === 'function' ? answer() : answer });
  });
  await page.goto(path);
  const connected = async () => {
    await expect.poll(() => socket !== undefined).toBe(true);
    return socket!;
  };
  return {
    send: async (message: object) => (await connected()).send(JSON.stringify(message)),
    /** The live connection is lost. The page opens another one by itself. */
    drop: async () => {
      const lost = await connected();
      socket = undefined;
      await lost.close();
    },
  };
}

test('the list of orders says which payment waits for an admin', async ({ page }) => {
  await open(page, 'admin', '/admin/orders', {
    '/orders/': { orders: [
      order(), order({ id: 'order-2', order_number: 'WOW-2', payment_submitted_at: '2026-12-28T11:00:00' }),
      order({ id: 'order-3', order_number: 'WOW-3', status: 'confirmed', payment_submitted_at: '2026-12-28T11:00:00' }),
    ], total: 3, page: 1, page_size: 20 },
  });

  const row = (number: string) => page.getByRole('row').filter({ hasText: number });
  await expect(row('WOW-2')).toContainText('Payment to Check');
  await expect(row('WOW-1')).not.toContainText('Payment to Check');
  await expect(row('WOW-3')).not.toContainText('Payment to Check'); // it was checked
});

test('Booster Payouts shows the payout with the wrong amount, and why', async ({ page }) => {
  const payout = (changes: object) => ({
    id: 'p-1', booster_id: 'b-1', booster_name: 'Bruno', admin_id: 'admin-1', admin_name: 'Live Person', amount: 86000,
    status: 'awaiting_confirmation', created_at: '2026-12-28T10:00:00', sent_at: '2026-12-28T11:00:00', confirmed_at: null,
    expires_at: '2099-12-29T10:00:00', order_numbers: ['WOW-1'], orders: [{ order_number: 'WOW-1', order_id: 'order-1', run_number: null }], wrong_amount: null, ...changes,
  });
  const payouts = [
    payout({ wrong_amount: 'I got 80,000g' }), payout({ id: 'p-2', booster_name: 'Fede', order_numbers: ['WOW-2'], orders: [{ order_number: 'WOW-2', order_id: 'order-2', run_number: null }] }),
  ];
  await open(page, 'admin', '/admin/payments/booster?tab=history', {
    '/booster-payments/queue': { queue: [], active_payments: payouts },
    '/booster-payments': { payments: payouts, total: 2 },
    '/admin/booster-earnings': { orders: [], booster_totals: [] },
  });

  await expect(page.getByText('Amount Is Wrong')).not.toHaveCount(0);
  const row = page.getByRole('row').filter({ hasText: 'WOW-1' });
  await expect(row).toContainText('Amount Is Wrong');
  await expect(page.getByRole('row').filter({ hasText: 'WOW-2' })).not.toContainText('Amount Is Wrong');

  await row.click();
  await expect(page.getByText('Bruno says that they got another amount: I got 80,000g')).toBeVisible();
});

test('a notice of the bell opens the page that it is about', async ({ page }) => {
  const notice = (id: string, title: string, more: object) => ({
    id, title, message: 'Something happened', type: 'progress_update', is_read: true, created_at: '2026-12-28T10:00:00', order_number: null,
    url: null, ...more,
  });
  await open(page, 'admin', '/admin/orders', { '/orders/': { orders: [], total: 0 }, '/notifications': { notifications: [
    notice('n-1', 'No Gold Receiver for a Scheduled Order', { url: '/admin/payments/receivers' }),
    notice('n-2', 'Payment Marked as Sent', { url: '/admin/orders/order-1', order_number: 'WOW-1' }),
    notice('n-3', 'Order Completed', { order_number: 'WOW-2' }), notice('n-4', 'Gold Receivers Changed', {}),
    notice('n-5', 'No Dispute Ticket', { url: '/admin/orders/disputes?dispute=dispute-1', order_number: 'WOW-3' }),
  ], total: 5, unread_count: 0 } });
  await page.getByRole('button', { name: 'Notifications' }).click();
  const links = async (title: string) => page.getByText(title, { exact: true }).locator('xpath=ancestor::div[contains(@class, "group")][1]')
    .getByRole('link').evaluateAll((all) => all.map((link) => [link.textContent, link.getAttribute('href')]));

  await expect(page.getByText('Payment Marked as Sent')).toBeVisible();
  expect(await links('Payment Marked as Sent')).toEqual([['View Order', '/admin/orders/order-1']]);
  expect(await links('Order Completed')).toEqual([['View Order', '/lookup?order=WOW-2']]);
  expect(await links('Gold Receivers Changed')).toEqual([]);
  expect(await links('No Gold Receiver for a Scheduled Order')).toEqual([['Open', '/admin/payments/receivers']]);
  expect(await links('No Dispute Ticket')).toEqual([['Open', '/admin/orders/disputes?dispute=dispute-1']]);  // it is not the order

  await page.getByRole('link', { name: 'Open', exact: true }).first().click();
  await expect(page).toHaveURL('/admin/payments/receivers');
});

test('the bell has the whole list of who waits for their gold, one in each line', async ({ page }) => {
  const people = Array.from({ length: 20 }, (_, number) => `Booster ${number + 1} · 65,000g of WOW-${number + 1} · since Dec 27, 2026, 10:00 UTC`);
  await open(page, 'admin', '/admin/orders', { '/orders/': { orders: [], total: 0 }, '/notifications': { notifications: [{
    id: 'n-1', title: 'Payouts Are Waiting', message: ['20 people have waited for their gold for more than 24 hours: 1,300,000g in all.', ...people].join('\n'),
    type: 'progress_update', is_read: true, created_at: '2026-12-29T09:00:00', order_number: null, url: '/admin/payments/booster',
  }], total: 1, unread_count: 0 } });
  await page.getByRole('button', { name: 'Notifications' }).click();
  const message = page.getByText('20 people have waited for their gold');

  await expect(message).toHaveCSS('white-space-collapse', 'preserve-breaks');
  // It does not cover the other notices, and the last person can be read
  expect((await message.boundingBox())!.height).toBeLessThan(200);
  await message.hover();
  await page.mouse.wheel(0, 5000);
  await expect.poll(() => message.evaluate((text) => text.scrollHeight - text.clientHeight - text.scrollTop)).toBeLessThan(2);
  await expect(page.getByRole('link', { name: 'Open', exact: true })).toBeVisible();
});

for (const [what, discord, message] of [
  ['a ban', true, 'Bruno has been banned, here and in Discord'],
  ['a ban', false, 'Bruno has been banned here. Discord did not do it'],
  ['a deletion', true, 'Bruno has been removed, here and in Discord'],
  ['a deletion', false, 'Bruno has been removed here. Discord did not do it'],
] as const) {
  test(`${what} says ${discord ? 'that Discord did it too' : 'that Discord did not do it'}`, async ({ page }) => {
    await open(page, 'admin', '/admin/people/users', {
      '/admin/users': [{
        ...person('booster'), id: 'b-1', discord_username: 'Bruno', admin_permissions: null, advertiser_tier: 'bronze',
        average_rating: null, ban_reason: null, battle_tag: null, email: null, is_available: true, referral_code: null,
        total_advertised_gold: 0, total_completed: 0, created_at: '2026-12-01T10:00:00',
      }],
      '/admin/users/b-1/ban': { message, discord },
      '/admin/users/b-1': { message, discord },
      '/admin/users/b-1/deletion': { open: [], orders: {}, has_history: true, balance: 0 },
    });
    await page.getByText('Bruno').first().click();
    if (what === 'a ban') {
      await page.getByRole('button', { name: 'Ban User' }).click();
      const dialog = page.getByRole('alertdialog', { name: 'Ban User' });
      await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();  // the keyboard leaves the panel that is under the question
      await dialog.getByRole('button', { name: 'Ban User' }).click();
    } else {
      await page.getByRole('button', { name: 'Delete User' }).click();
      const question = page.getByRole('alertdialog');
      await question.getByRole('textbox').fill('DELETE');
      await question.getByRole('button', { name: 'Delete', exact: true }).click();
    }

    const said = page.locator('[data-sonner-toast]').filter({ hasText: message });
    await expect(said).toHaveAttribute('data-type', discord ? 'success' : 'warning');
    await expect(said.getByText('do it in the server')).toHaveCount(discord ? 0 : 1);
  });
}

for (const [kind, title] of [['booster', 'Booster Application'], ['advertiser', 'Advertiser Application']] as const) {
  test(`the admin knows who reads the notes of an application: ${kind}`, async ({ page }) => {
    await open(page, 'admin', `/admin/people/applications?tab=${kind}s`, { [`/admin/${kind}-applications`]: [{
      id: 'app-1', discord_id: '900000000000000009', discord_username: 'Hopeful', created_at: '2026-12-28T10:00:00', reviewed_at: null,
      reviewed_by: null, updated_at: '2026-12-28T10:00:00', admin_notes: null, character_name: 'Thrall', character_realm: 'Illidan', region: 'eu',
      status: 'pending', experience_description: 'Years', specialties: ['raid'], hours_per_week: 10, raiderio_url: null, warcraftlogs_url: null,
      previous_communities: null, languages: ['English'], why_join: 'To sell', other: null,
    }] });
    await page.getByRole('row').filter({ hasText: 'Hopeful' }).click();

    // The form of Discord says it too (bot/cogs/applications.py).
    await expect(page.getByRole('dialog', { name: title }).getByRole('textbox', { name: 'Admin Notes (optional)' }))
      .toHaveAccessibleDescription('If you reject it, the applicant reads these notes.');
  });
}

/** A page that lost its connection opens it again within a second, and then reads what it shows by chance in the next five (liveRefresh.ts). */
const ONCE_IT_IS_BACK = { timeout: 10_000 };

for (const connection of ['open', 'lost for a moment']) {
  test(`what the booster writes shows in the open page of the order, with the live connection ${connection}`, async ({ page }) => {
    let written: object[] = [];
    const { send, drop } = await open(page, 'customer', '/lookup?order=WOW-1', {
      '/orders/lookup/WOW-1': order({ status: 'in_progress', booster_id: 'b-1', gold_paid: 50000, current_step: 'preparing' }),
      '/customer/orders/order-1/progress': () => written,
    });
    await expect(page.getByText('Preparing', { exact: true })).toBeVisible();
    await page.waitForLoadState('networkidle');

    written = [{ id: 'w-1', message: 'Second boss down', progress_percent: 40, booster_name: 'Bruno', created_at: '2026-12-28T12:00:00' }];
    if (connection === 'open') await send({ type: 'progress_update', data: { order_id: 'order-1' } });
    else await drop(); // and the message with it

    await expect(page.getByText('Second boss down')).toBeVisible(connection === 'open' ? undefined : ONCE_IT_IS_BACK);
  });
}

/** The number of the order with its status. The stages below have words of their own, and one is Completed. */
const statusOf = (page: Page) => page.getByRole('heading', { name: 'WOW-1', exact: true }).locator('../../..');

for (const [before, name, after, shown] of [
  ['pending', 'Pending Payment', 'cancelled', 'Cancelled'], ['in_progress', 'In Progress', 'completed', 'Completed'],
] as const) {
  test(`a change that was made while the connection was lost shows in the page of an order: ${name}`, async ({ page }) => {
    let now = order({ status: before, booster_id: before === 'pending' ? null : 'booster-1' });
    const { drop } = await open(page, 'customer', '/lookup?order=WOW-1', { '/orders/lookup/WOW-1': () => now });
    await expect(statusOf(page)).toContainText(name);
    await page.waitForLoadState('networkidle');

    now = order({ status: after, booster_id: now.booster_id });
    await drop(); // and the message with it. An unpaid order is asked for every 15 seconds, which is later than this waits

    // One that is cancelled says it under its number, with the reason
    await expect(after === 'cancelled' ? page.getByText('Cancelled', { exact: true }) : statusOf(page)).toContainText(shown, ONCE_IT_IS_BACK);
  });
}

test('the page of an order that is being played shows a change as soon as its message arrives', async ({ page }) => {
  let now = order({ status: 'in_progress', booster_id: 'booster-1' });
  const { send } = await open(page, 'customer', '/lookup?order=WOW-1', { '/orders/lookup/WOW-1': () => now });
  await expect(statusOf(page)).toContainText('In Progress');
  await page.waitForLoadState('networkidle');

  now = order({ status: 'completed', booster_id: 'booster-1' });
  await send({ type: 'order_update', data: { order_id: 'order-1', order_number: 'WOW-1', status: 'completed' } });

  await expect(statusOf(page)).toContainText('Completed');
});

test('a change that was made while the connection was lost shows in the panel of the team', async ({ page }) => {
  // In progress: the panel does not ask by itself.
  const theirs = order({ status: 'in_progress', required_boosters: 2, booster_id: 'booster-1', my_payout: 13000 });
  const member = (id: string, name: string) => ({
    id, name, role: 'mdps', plays: 'mdps', status: 'active', mine: false, delivery: null, problem: null,
  });
  let members = [{ ...member('place-1', 'Ana'), role: 'lead', mine: true }];
  const { drop } = await open(page, 'booster', '/booster/orders', {
    '/orders/': { orders: [theirs], total: 1, page: 1, page_size: 20 }, '/orders/order-1': theirs, '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 },
    '/orders/order-1/team': () => ({
      leader: true, manager: true, admin: false, deadline: null, required: 2, status: 'in_progress', free: null, candidates: [], members,
    }),
  });
  await page.getByText('WOW-1', { exact: true }).first().click();
  const team = page.getByRole('region', { name: 'Order team' });
  await expect(team.getByText('Ana').first()).toBeVisible();
  await page.waitForLoadState('networkidle');

  members = [...members, member('place-2', 'Bea')];
  await drop();

  await expect(team.getByText('Bea').first()).toBeVisible(ONCE_IT_IS_BACK);
});
