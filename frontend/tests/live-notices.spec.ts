import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';

/**
 * Live notices: a message about an order becomes a pop-up only for the person it concerns.
 * The staff also receive the messages of everybody else's orders.
 */

// The API sends UTC without an offset, and this browser is five hours behind it.
test.use({ timezoneId: 'America/New_York' });

const person = (role: string) => ({
  id: `${role}-1`, discord_id: '900000000000000002', discord_username: 'Live Person', discord_avatar: null,
  role, roles: [...new Set(['customer', role])], is_guild_member: true, is_banned: false, has_seen_walkthrough: true,
  is_owner: role === 'admin',
});

const inMinutes = (minutes: number) => new Date(Date.now() + minutes * 60_000).toISOString().replace('Z', '000');

const ASSIGNED = {
  id: 'order-7', order_number: 'WOW-7', status: 'confirmed', total_gold: 50000, payout_amount: 32500,
  character_name: 'Livetest', character_realm: 'Silvermoon', character_class: null, faction: 'alliance', region: 'eu',
  notes: null, created_at: '2026-12-26T12:00:00', required_boosters: 1, selected_options: null,
  service_name: 'Mythic+ 10 Carry', service_category: 'mythic_plus', estimated_minutes: 30,
  invitation_expires_at: inMinutes(25),
};

const won = (invitation_expires_at: string | null = inMinutes(12)) => ({
  type: 'booster_assigned', data: { order_id: 'order-7', order_number: 'WOW-7', booster_id: 'booster-1', invitation_expires_at },
});

const step = (n: number) => ({
  type: 'step_update', data: { order_id: `order-${n}`, order_number: `WOW-${n}`, step: 'preparing', step_name: 'Preparing' },
});

// As the bot route sends it: this message calls the order `id`.
const created = (n: number) => ({ type: 'new_order', data: { id: `order-${n}`, order_number: `WOW-${n}`, status: 'pending' } });

const notice = (n: number, title: string, notification_type = 'order_in_progress') => ({
  type: 'notification',
  data: { id: `notice-${title}`, notification_type, title, message: `About order WOW-${n}.`, order_id: `order-${n}`, order_number: `WOW-${n}` },
});

const changed = (data: object) => ({ type: 'order_update', data: { order_number: 'WOW-7', ...data } });

/** Opens a page as somebody with this role. `unread` is what the API answers to the bell. */
async function open(page: Page, role: string, path: string) {
  const api = { unread: 1 };
  let socket: WebSocketRoute | undefined;
  // React's strict mode opens one connection that it closes at once. The page signs in on the other.
  await page.routeWebSocket('**/ws/orders', (ws) => { ws.onMessage(() => { socket = ws; }); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const body = pathname === '/auth/me' ? person(role)
      : pathname === '/notifications/unread-count' ? { unread_count: api.unread }
        : pathname === '/orders/assigned' ? [ASSIGNED]
          : pathname === '/orders/' ? { orders: [], total: 0, page: 1, page_size: 20 }
          : pathname === '/orders/my-completed' ? { jobs: [], total: 0, page: 1, page_size: 10 }
            : [];
    await route.fulfill({ json: body });
  });
  await page.goto(path);
  await expect.poll(() => socket !== undefined).toBe(true);
  return { api, send: (message: object) => socket!.send(JSON.stringify(message)) };
}

const popups = (page: Page) => page.locator('[data-sonner-toast]');
const popup = (page: Page, text: string | RegExp) => popups(page).filter({ hasText: text });

test.describe('The winner of a roll', () => {
  test('reads how long they have to answer, and the button opens their page without loading it again', async ({ page }) => {
    const { send } = await open(page, 'booster', '/services');
    await page.evaluate(() => { Object.assign(window, { sameDocument: true }); });

    send(won());

    const winner = popup(page, 'WOW-7');
    await expect(winner).toContainText(/assigned order WOW-7!.* 1[12]:\d\d/);
    await expect(winner).not.toContainText('30 minutes');

    // It goes with them to the dashboard, which has its own live connection.
    await page.getByRole('link', { name: 'Booster', exact: true }).click();
    await expect(page).toHaveURL('/booster/queue');
    await winner.getByRole('button', { name: 'Review' }).click();
    await expect(page).toHaveURL('/booster/orders');
    await expect(page.getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
    expect(await page.evaluate(() => 'sameDocument' in window)).toBe(true);
    await expect(popups(page)).toHaveCount(0);
  });

  test('is told about the order when the message has no deadline', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');

    send(won(null));

    const winner = popup(page, 'WOW-7');
    await expect(winner.getByRole('button', { name: 'Review' })).toBeVisible();
    await expect(winner).not.toContainText(/\d:\d\d|null|NaN|Ended/);
  });

  test('has longer to see it, and no other notice hides or replaces it', async ({ page }) => {
    await page.clock.install();
    const { send } = await open(page, 'booster', '/booster/queue');

    send(won());
    await expect(popup(page, 'WOW-7')).toHaveCount(1);
    send(notice(7, 'Booster Assigned'));
    send(notice(8, 'Payment Confirmed'));
    await expect(popups(page)).toHaveCount(3);

    // The rest pile up on each other. This one can still be read and pressed.
    const review = page.getByRole('button', { name: 'Review' });
    await review.click({ trial: true, timeout: 2000 });
    await page.mouse.move(0, 0); // a pointer over them stops their time

    await page.clock.runFor(9_000);
    await expect(popups(page)).toHaveCount(1);
    await expect(review).toBeVisible();
    await page.clock.runFor(8_000);
    await expect(popups(page)).toHaveCount(0);
  });

  test('no longer sees it once their time is over', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

    // As the backend sends it: without a number and without a notification of its own.
    send({ type: 'notification', data: {
      notification_type: 'assignment_expired', title: 'Assignment Expired',
      message: 'Your assignment for order WOW-7 has expired.', order_id: 'order-7',
    } });

    await expect(popup(page, 'Assignment Expired')).toBeVisible();
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(0);
  });

  test('no longer sees it once their time is over, even if no message says so', async ({ page }) => {
    await page.clock.install();
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won(inMinutes(0.1)));
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

    await page.clock.runFor(8_000); // of the 15 that it stays

    await expect(popups(page)).toHaveCount(0);
  });

  // As the backend sends each of them: only some carry the status, and they call the order `id` or `order_id`.
  for (const [what, data] of [
    ['they answered in Discord or in another tab', { order_id: 'order-7', status: 'in_progress' }],
    ['the order is offered again', { id: 'order-7', status: 'rolling' }],
    ['an admin cancelled it', { order_id: 'order-7' }],
  ] as const) {
    test(`no longer sees it when ${what}`, async ({ page }) => {
      const { send } = await open(page, 'booster', '/booster/queue');
      send(won());
      // Every roll that closes sends this one behind it, and the staff hear of the other orders too.
      send(changed({ id: 'order-7', status: 'confirmed' }));
      send(changed({ order_id: 'order-8', order_number: 'WOW-8', status: 'in_progress' }));
      send(notice(8, 'Payment Confirmed'));
      await expect(popup(page, 'Payment Confirmed')).toBeVisible();
      await page.waitForTimeout(500); // what a pop-up needs to leave
      await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

      send(changed(data));

      await expect(popup(page, 'assigned order WOW-7')).toHaveCount(0);
      await expect(popup(page, 'Payment Confirmed')).toHaveCount(1);
    });
  }

  test('is only told that they lost it when an admin gives it to somebody else', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

    send(notice(7, 'Order Reassigned', 'progress_update'));
    send(changed({ id: 'order-7', status: 'confirmed', booster_id: 'booster-2', reassigned: true }));

    await expect(popup(page, 'Order Reassigned')).toBeVisible();
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(0);
  });

  test('finds the last one when they win it twice with the tab in the background', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);
    // A hidden tab paints nothing: what waits for the next frame waits until somebody looks.
    await page.evaluate(() => {
      const paint = window.requestAnimationFrame;
      const waiting: FrameRequestCallback[] = [];
      window.requestAnimationFrame = (callback) => waiting.push(callback);
      Object.assign(window, { showTab: () => {
        window.requestAnimationFrame = paint;
        waiting.forEach((callback) => paint(callback));
      } });
    });

    send(changed({ id: 'order-7', status: 'rolling' }));
    send(won(inMinutes(28)));
    await expect(popup(page, / 2[78]:\d\d/)).toHaveCount(1);
    await page.evaluate(() => (window as unknown as { showTab: () => void }).showTab());

    await expect(popup(page, / 1[12]:\d\d/)).toHaveCount(0);
    await page.waitForTimeout(500);
    await expect(popup(page, / 2[78]:\d\d/)).toHaveCount(1);
  });

  test('sees only the last one when the end of the first never arrived', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

    const again = won(inMinutes(28));
    send(again);

    await expect(popup(page, / 2[78]:\d\d/)).toBeVisible();
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);

    send(again); // the same one twice is still one
    await page.waitForTimeout(500);
    await expect(popup(page, 'assigned order WOW-7')).toHaveCount(1);
  });

  test('does not find it over the buttons that answer', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(popup(page, 'WOW-7')).toHaveCount(1);
    // The tests against the real API look for an order by its number alone.
    await expect(page.getByText('WOW-7', { exact: true })).toHaveCount(0);

    // They go by the menu, not by the button of the pop-up.
    await page.getByRole('link', { name: /^My Orders/ }).click();
    await page.getByText('WOW-7', { exact: true }).first().click();
    await expect(popups(page)).toHaveCount(0);
    await page.getByRole('button', { name: 'Accept Order' }).click({ trial: true, timeout: 2000 });

    // They declined it and won the next round: it comes back, with the new time.
    send(won(inMinutes(28)));
    await expect(popup(page, 'assigned order WOW-7')).toContainText(/ 2[78]:\d\d/);
  });

  test('can still open the menu of a phone', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { send } = await open(page, 'booster', '/booster/queue');
    send(won());
    await expect(page.getByRole('button', { name: 'Review' })).toBeInViewport({ ratio: 1 });

    await page.getByRole('button', { name: 'Open navigation' }).click({ timeout: 2000 });
    await page.getByRole('link', { name: /^My Orders/ }).click({ timeout: 2000 });
    await expect(page).toHaveURL('/booster/orders');
  });
});

test.describe('Everybody else', () => {
  // The advertiser section has no live connection of its own.
  for (const [role, path] of [['booster', '/booster/queue'], ['advertiser', '/services']]) {
    test(`the ${role} sees nothing of the new orders and the progress of others`, async ({ page }) => {
      const { send } = await open(page, role, path);

      send(created(1));
      send(step(2));
      send(notice(3, 'Payment Confirmed'));

      // The last one is theirs: when it shows, the other two have been read.
      await expect(popup(page, 'Payment Confirmed')).toBeVisible();
      await expect(popups(page)).toHaveCount(1);
    });
  }

  test('a customer sees each step of their order', async ({ page }) => {
    const { send } = await open(page, 'customer', '/services');

    send(step(2));

    await expect(popup(page, 'Order WOW-2: Preparing')).toBeVisible();
  });

  test('an admin sees a new order and not the progress of the rest', async ({ page }) => {
    const { send } = await open(page, 'admin', '/admin/orders');

    send(step(2));
    send(created(1));

    await expect(popup(page, 'Order WOW-1 has been created')).toBeVisible();
    await expect(popups(page)).toHaveCount(1);
  });

  test('an admin sees one pop-up for all the orders of a file, and their list loads again', async ({ page }) => {
    const { send } = await open(page, 'admin', '/admin/orders');
    await expect(page.getByRole('button', { name: 'Create Order' })).toBeVisible();
    await page.waitForLoadState('networkidle');

    const list = page.waitForRequest((request) => new URL(request.url()).pathname === '/orders/', { timeout: 5000 });
    send({ type: 'new_order', data: { imported: 12 } });

    await expect(popup(page, '12 orders have been imported')).toBeVisible();
    await expect(popups(page)).toHaveCount(1);
    await expect(popup(page, 'undefined')).toHaveCount(0);
    await list;

    send({ type: 'new_order', data: { imported: 1 } });
    await expect(popup(page, '1 order has been imported')).toBeVisible();
  });

  test('an admin can press the buttons of a panel on a phone under a new order', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const { send } = await open(page, 'admin', '/admin/orders');
    await page.getByRole('button', { name: 'Create Order' }).click();
    const panel = page.getByRole('dialog', { name: 'Create Order' });
    await expect(panel).toBeInViewport();

    send(created(1));

    await expect(popup(page, 'Order WOW-1 has been created')).toBeInViewport({ ratio: 1 });
    await panel.getByRole('button', { name: 'Cancel' }).click({ timeout: 2000 });
    await expect(panel).toHaveCount(0);
  });

  test('two notices about one order leave one pop-up, with the last one', async ({ page }) => {
    const { send } = await open(page, 'customer', '/services');

    send(notice(3, 'Booster Assigned', 'booster_assigned'));
    await expect(popup(page, 'Booster Assigned')).toBeVisible();
    send(step(3));
    send(notice(3, 'Order In Progress'));
    send(notice(4, 'Payment Confirmed'));

    // Another order keeps its own.
    await expect(popup(page, 'Payment Confirmed')).toBeVisible();
    await expect(popup(page, 'Order In Progress')).toHaveCount(1);
    await expect(popups(page)).toHaveCount(2);
  });

  for (const { alert, copy, title, text } of [
    { alert: { alert_status: 'breached', minutes_over: 12 }, copy: 'sla_breach', title: 'SLA BREACHED: Order #WOW-5', text: 'completion (12 min over)' },
    { alert: { alert_status: 'warning', percentage: 80 }, copy: 'sla_warning', title: 'SLA Warning: Order #WOW-5', text: 'completion at 80%' },
  ]) {
    test(`an order late for its time shows one alert, not also its ${copy} in the bell`, async ({ page }) => {
      const { send } = await open(page, 'admin', '/admin/orders');

      send({ type: 'sla_alert', data: { order_id: 'order-5', order_number: 'WOW-5', breach_type: 'completion', ...alert } });
      send({ type: 'notification', data: {
        id: 'notice-sla', notification_type: copy, title: 'The copy for the bell',
        message: 'Order #WOW-5 (completion)', order_id: 'order-5', order_number: 'WOW-5',
      } });
      send(created(1));

      await expect(popup(page, 'WOW-1')).toBeVisible();
      await expect(popup(page, 'WOW-5')).toHaveCount(1);
      await expect(popup(page, title)).toContainText(text);
    });
  }

  test('what an order gives when it ends has a pop-up for each thing', async ({ page }) => {
    const { send } = await open(page, 'customer', '/services');

    // One after another, as announce_end sends them. Each one took the place of the one before.
    send(notice(3, 'Order Completed', 'order_completed'));
    send(notice(3, 'You Are Silver Now', 'milestone_achieved'));
    send(notice(3, 'You got 10,000g', 'referral_reward'));

    for (const title of ['You got 10,000g', 'You Are Silver Now', 'Order Completed']) {
      await expect(popup(page, title)).toHaveCount(1);
    }
    await expect(popups(page)).toHaveCount(3);
  });

  test('the booster who loses an order is told once', async ({ page }) => {
    const { send } = await open(page, 'booster', '/booster/queue');

    send(notice(6, 'Order Reassigned', 'progress_update'));  // it is in the bell too
    send({ type: 'order_update', data: { id: 'order-6', order_number: 'WOW-6', status: 'confirmed', reassigned: true } });

    await expect(popup(page, 'Order Reassigned')).toHaveCount(1);
    await page.waitForTimeout(300);
    await expect(popup(page, 'WOW-6')).toHaveCount(1);
    await expect(popup(page, 'has been reassigned to another booster')).toHaveCount(0);
  });
});

test.describe('The bell', () => {
  const badge = (page: Page) => page.getByRole('button', { name: 'Notifications' });

  // On its own it asks every 30 seconds.
  for (const message of [notice(3, 'Payment Confirmed'), { type: 'milestone', data: { label: 'First Boost', description: 'One done.' } }]) {
    test(`counts a ${message.type} as soon as its pop-up shows`, async ({ page }) => {
      const { api, send } = await open(page, 'customer', '/services');
      await expect(badge(page)).toHaveText('1');

      api.unread = 2;
      send(message);

      await expect(popups(page)).toHaveCount(1);
      await expect(badge(page)).toHaveText('2', { timeout: 1500 });
    });
  }

  test('also counts a notification that is saved after its message', async ({ page }) => {
    const { api, send } = await open(page, 'customer', '/services');
    await expect(badge(page)).toHaveText('1');

    // The backend writes to Discord and by email between the message and the commit.
    const early = page.waitForResponse('**/notifications/unread-count');
    send(notice(3, 'Payment Confirmed'));
    await early;
    api.unread = 2;

    await expect(badge(page)).toHaveText('2', { timeout: 4000 });
  });
});
