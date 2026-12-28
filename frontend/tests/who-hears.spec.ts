import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';

/**
 * What an admin has to do something about shows in their lists, and what a booster writes shows at once.
 * Who gets each notice is in backend/tests/test_who_hears.py.
 */

const person = (role: string) => ({
  id: `${role}-1`, discord_id: '900000000000000002', discord_username: 'Live Person', discord_avatar: null,
  role, roles: [...new Set(['customer', role])], admin_permissions: ['*'], is_guild_member: true, is_banned: false,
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
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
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
  await expect(row('WOW-2')).toContainText('Payment to check');
  await expect(row('WOW-1')).not.toContainText('Payment to check');
  await expect(row('WOW-3')).not.toContainText('Payment to check'); // it was checked
});

test('Booster Pays shows the payout with the wrong amount, and why', async ({ page }) => {
  const payout = (changes: object) => ({
    id: 'p-1', booster_id: 'b-1', booster_name: 'Bruno', admin_id: 'admin-1', admin_name: 'Live Person', amount: 86000,
    status: 'awaiting_confirmation', created_at: '2026-12-28T10:00:00', sent_at: '2026-12-28T11:00:00', confirmed_at: null,
    expires_at: '2099-12-29T10:00:00', order_numbers: ['WOW-1'], wrong_amount: null, ...changes,
  });
  const payouts = [
    payout({ wrong_amount: 'I got 80,000g' }), payout({ id: 'p-2', booster_name: 'Fede', order_numbers: ['WOW-2'] }),
  ];
  await open(page, 'admin', '/admin/payments/booster', {
    '/booster-payments/queue': { queue: [], active_payments: payouts },
    '/booster-payments': { payments: payouts, total: 2 },
    '/admin/booster-earnings': { orders: [], booster_totals: [] },
  });

  await expect(page.getByText('Amount is wrong')).not.toHaveCount(0);
  const row = page.getByRole('row').filter({ hasText: 'WOW-1' });
  await expect(row).toContainText('Amount is wrong');
  await expect(page.getByRole('row').filter({ hasText: 'WOW-2' })).not.toContainText('Amount is wrong');

  await row.click();
  await expect(page.getByText('Bruno says that they got another amount: I got 80,000g')).toBeVisible();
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
    });
    await page.getByText('Bruno').first().click();
    if (what === 'a ban') {
      await page.getByRole('button', { name: 'Ban User' }).click();
      const dialog = page.getByPlaceholder('Enter reason for ban...').locator('xpath=ancestor::div[.//button][1]');
      await dialog.getByRole('button', { name: 'Ban User' }).click();
    } else {
      await page.getByRole('button', { name: 'Delete User' }).click();
      const question = page.getByRole('alertdialog');
      await question.getByRole('textbox').fill('DELETE');
      await question.getByRole('button', { name: 'Delete', exact: true }).click();
    }

    const said = page.getByRole('alert').filter({ hasText: message });
    await expect(said).toHaveClass(discord ? /bg-green-900/ : /bg-yellow-900/);
    await expect(said.getByText('do it in the server')).toHaveCount(discord ? 0 : 1);
  });
}

for (const connection of ['open', 'lost for a moment']) {
  test(`what the booster writes shows in the open page of the order, with the live connection ${connection}`, async ({ page }) => {
    let written: object[] = [];
    const { send, drop } = await open(page, 'customer', '/lookup?order=WOW-1', {
      '/orders/lookup/WOW-1': order({ status: 'in_progress', booster_id: 'b-1', gold_paid: 50000, current_step: 'preparing' }),
      '/customer/orders/order-1/progress': () => written,
    });
    await expect(page.getByText('Order Timeline')).toBeVisible();
    await page.waitForLoadState('networkidle');

    written = [{ id: 'w-1', message: 'Second boss down', progress_percent: 40, booster_name: 'Bruno', created_at: '2026-12-28T12:00:00' }];
    if (connection === 'open') await send({ type: 'progress_update', data: { order_id: 'order-1' } });
    else await drop(); // and the message with it

    await expect(page.getByText('Second boss down')).toBeVisible();
  });
}
