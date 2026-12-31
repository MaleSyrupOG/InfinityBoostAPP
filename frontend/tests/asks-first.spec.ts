import { expect, test, type Page } from '@playwright/test';
import { ADMIN, manyOfEach, order, payout, person } from './panel-lists-data';
import { BUNDLE, SERVICE, open } from './shop';

/** What cannot be undone asks first, with the dialog of the app, and the question says what happens. */

const question = (page: Page) => page.getByRole('alertdialog');
const PICTURE = '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20"><rect width="40" height="20" fill="teal"/></svg>';
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, description: null, is_active: true, sort_order: 1, service_count: 1, image_url: 'https://pictures.test/a.png' };
const PARTNER = {
  id: 'g-1', name: 'Guild of Zoë', permissions: ['orders:read'], rate_limit_per_minute: 60, max_unpaid_orders: 3, is_active: true, created_at: '2026-12-01T10:00:00', revoked_at: null,
  last_used_at: null, order_count: 2, unpaid_orders: 1,
};
const DOING = order(1, { status: 'in_progress', booster_id: 'b-1', booster_discord_username: 'Ana', current_step: 'waiting_completion' });

const go = async (page: Page, path: string, more: object = {}) => {
  await page.route('https://pictures.test/**', (route) => route.fulfill({ contentType: 'image/svg+xml', body: PICTURE }));
  return open(page, path, { user: ADMIN, answers: { ...manyOfEach().answers, ...more } });
};
const services = {
  '/services/all': [{ ...SERVICE, image_url: 'https://pictures.test/b.png' }], '/games/all': [GAME], '/marketing/bundles/all': { bundles: [{ ...BUNDLE, image_url: 'https://pictures.test/c.png' }] },
  '/marketing/flash-sales/all': { flash_sales: [] },
};
const doing = { [`/orders/${DOING.id}`]: DOING, [`/orders/${DOING.id}/history`]: [], [`/orders/${DOING.id}/screenshots`]: [] };
const draft = payout(1, { status: 'pending', sent_at: null, confirmed_at: null });
const sent = payout(1, { status: 'awaiting_confirmation', confirmed_at: null });
const applies = (kind: 'Booster' | 'Advertiser') => {
  const one = { ...person(1, kind), id: 'app-1', discord_username: 'Ana', other: null };
  return { [`/admin/${kind.toLowerCase()}-applications`]: [one], [`/admin/${kind.toLowerCase()}-applications/app-1`]: one };
};
const EARNER = {
  id: 'a-9', discord_username: 'Eva', discord_avatar: null, advertiser_tier: 'silver', is_advertiser: true, is_banned: false, total_earnings: 50000, total_paid: 20000, had: 0, unpaid: 30000, owes: 0,
  completed_orders: 3, in_progress_orders: 0, unpaid_order_ids: ['o-1'], waiting: 30000, waiting_order_ids: ['o-1'],
};

const CASES: { what: string; path: string; answers: object; call: string; press: (page: Page) => Promise<void>; says: (string | RegExp)[]; yes: string; body?: object }[] = [
  {
    what: 'the key of a partner', path: '/admin/system/partners', answers: { '/admin/partners': [PARTNER] }, call: 'DELETE /admin/partners/g-1', yes: 'Revoke',
    press: (page) => page.getByRole('button', { name: 'Revoke' }).click(), says: ['Guild of Zoë', 'stops working at once', 'cannot be turned on again', 'go on'],
  },
  {
    what: 'the image of a game', path: '/admin/catalog/games', answers: { '/games/all': [GAME] }, call: 'DELETE /games/game-1/image', yes: 'Remove Image',
    press: (page) => page.getByRole('button', { name: 'Remove the image of Retail' }).click(), says: ['Retail', 'without an image until you upload another one'],
  },
  {
    what: 'the image of a game, in its form', path: '/admin/catalog/games', answers: { '/games/all': [GAME] }, call: 'DELETE /games/game-1/image', yes: 'Remove Image',
    press: async (page) => { await page.getByRole('button', { name: 'Edit' }).first().click(); await page.getByRole('dialog').getByRole('button', { name: 'Remove Image' }).click(); },
    says: ['Retail', 'at once'],
  },
  {
    what: 'the image of a service', path: '/admin/catalog/services', answers: services, call: `DELETE /services/${SERVICE.id}/image`, yes: 'Remove Image',
    press: (page) => page.getByRole('button', { name: `Remove the image of ${SERVICE.name}` }).click(), says: [SERVICE.name, 'without an image until you upload another one'],
  },
  {
    what: 'a payout of a booster', path: '/admin/payments/booster', answers: { '/booster-payments/queue': { queue: [], active_payments: [draft] } }, call: 'POST /booster-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['Only cancel it if no gold was sent', '20,000g of Bea', 'waits in the queue again', 'code stops working'], yes: 'Cancel Payout',
  },
  {
    what: 'a payout of an advertiser', path: '/admin/payments/advertiser', answers: { '/advertiser-payments/open': { payments: [draft], total: 1 } }, call: 'POST /advertiser-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['Only cancel it if no gold was sent', '20,000g of Bruno waits in the queue again', 'They are told'], yes: 'Cancel Payout',
  },
  {
    what: 'a payout of an advertiser whose gold was sent', path: '/admin/payments/advertiser', answers: { '/advertiser-payments/open': { payments: [sent], total: 1 } }, call: 'POST /advertiser-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['This gold is marked as sent', 'only if it never arrived', 'could be paid twice'], yes: 'Cancel Payout', body: { never_arrived: true },
  },
  {
    what: 'the gold of a booster', path: '/admin/payments/booster', answers: { '/booster-payments/queue': { queue: [], active_payments: [draft] } }, call: 'POST /booster-payments/payout-1/mark-sent',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Mark as Sent' }).click(); },
    says: ['Have you given 20,000g to Bea in the game?', 'They are told in Discord, with the code to confirm it.', 'Once it is marked as sent, this payout cannot be cancelled.'], yes: 'Mark as Sent',
  },
  {
    what: 'the gold of an advertiser', path: '/admin/payments/advertiser', answers: { '/advertiser-payments/open': { payments: [draft], total: 1 } }, call: 'POST /advertiser-payments/payout-1/mark-sent',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Mark as Sent' }).click(); },
    says: ['Have you given 20,000g to Bruno in the game?', 'They are told in Discord, with the code to confirm it.', 'Once it is marked as sent, this payout can only be cancelled if the gold never arrived.'], yes: 'Mark as Sent',
  },
  ...(['Booster', 'Advertiser'] as const).map((kind) => ({
    what: `the application of a ${kind.toLowerCase()}`, path: `/admin/people/applications?application=app-1${kind === 'Advertiser' ? '&tab=advertisers' : ''}`, answers: applies(kind),
    call: `PATCH /admin/${kind.toLowerCase()}-applications/app-1/review`, yes: 'Reject Application', body: { approved: false, admin_notes: 'Come back with more keys' },
    press: async (page: Page) => { await page.getByLabel('Admin Notes (optional)').fill('Come back with more keys'); await page.getByRole('dialog').getByRole('button', { name: 'Reject' }).click(); },
    says: ['Reject Application?', 'Ana is told in Discord, with your notes.', 'This answer cannot be changed, but they can apply again.'],
  })),
  {
    what: 'an order that is done, in its page', path: `/admin/orders/${DOING.id}`, answers: doing, call: `POST /orders/${DOING.id}/complete`, yes: 'Complete Order',
    press: (page) => page.getByRole('main').getByRole('button', { name: 'Complete', exact: true }).click(), says: ['Whoever boosted WOW-0001 is owed their gold', 'the customer is told', 'cannot be undone'],
  },
];

/** The button of the panel that asks, where another one asks too. */
const again: Record<string, string> = { 'Mark as Sent': 'Mark as Sent', 'Reject Application': 'Reject' };
for (const { what, path, answers, call, press, says, yes, body } of CASES) {
  test(`it asks before: ${what}`, async ({ page }) => {
    let grey = 0;
    page.on('dialog', (dialog) => { grey += 1; dialog.dismiss(); });
    const { asked } = await go(page, path, { ...answers, [call]: { status: 'cancelled' } });
    const calls = () => asked.filter((one) => `${one.method} ${one.path}` === call).length;

    await press(page);
    for (const text of says) await expect(question(page)).toContainText(text);
    expect([calls(), grey]).toEqual([0, 0]);

    // To say no is one key, and what was open is still there
    const isInPanel = await page.getByRole('dialog').count();
    await page.keyboard.press('Escape');
    await expect(question(page)).toHaveCount(0);
    await expect(page.getByRole('dialog')).toHaveCount(isInPanel);
    expect(calls()).toBe(0);

    await (isInPanel ? page.getByRole('dialog').getByRole('button', { name: again[yes] ?? /^(Remove Image|Cancel Payout|Complete)$/ }).click() : press(page));
    await question(page).getByRole('button', { name: yes, exact: true }).click();
    await expect.poll(calls).toBe(1);
    if (body) expect(asked.find((one) => `${one.method} ${one.path}` === call)!.body).toEqual(body);
    await expect(question(page)).toHaveCount(0);
  });
}

const SOLD = order(1, { ...DOING, advertiser_id: 'a-1' });
const KEPT = { state: 'arrived', is_cancelled: false, kept: 20000, left: 0, before: null };
for (const [what, sold, says, never] of [
  ['its advertiser waits for all of their commission', SOLD, 'and its advertiser their commission', 'already'],
  ['its advertiser kept their commission', order(1, { ...SOLD, hand_over: KEPT }), 'Its advertiser has 20,000g of their commission already', 'and its advertiser their commission'],
] as const) {
  test(`before an order is completed, it says who is owed gold: ${what}`, async ({ page }) => {
    await go(page, `/admin/orders/${DOING.id}`, { ...doing, [`/orders/${DOING.id}`]: sold });
    await page.getByRole('main').getByRole('button', { name: 'Complete', exact: true }).click();

    await expect(question(page)).toContainText('Whoever boosted WOW-0001 is owed their gold from now');
    await expect(question(page)).toContainText(says);
    await expect(question(page)).not.toContainText(never);
  });
}

test('the image of a bundle asks in its form too, and stays if nobody says yes', async ({ page }) => {
  let image_url: string | null = 'https://pictures.test/c.png';
  const { asked } = await go(page, '/admin/catalog/bundles', {
    ...services, '/marketing/bundles/all': () => ({ json: { bundles: [{ ...BUNDLE, image_url }] } }), 'DELETE /marketing/bundles/bundle-1/image': () => { image_url = null; return { json: {} }; },
  });
  await page.getByText(BUNDLE.name).first().scrollIntoViewIfNeeded();
  await page.locator('div').filter({ hasText: BUNDLE.name }).getByRole('button', { name: 'Edit' }).last().click();
  const form = page.getByRole('dialog', { name: 'Edit Bundle' });
  await form.getByRole('button', { name: 'Remove Image' }).click();

  await expect(question(page)).toContainText(BUNDLE.name);
  await question(page).getByRole('button', { name: 'Cancel' }).click();
  await expect(form.getByRole('img', { name: BUNDLE.name })).toBeVisible();
  expect(asked.filter(({ method }) => method === 'DELETE')).toEqual([]);
  await form.getByRole('button', { name: 'Remove Image' }).click();
  await question(page).getByRole('button', { name: 'Remove Image' }).click();
  await expect.poll(() => asked.filter(({ method }) => method === 'DELETE').map((one) => one.path)).toEqual(['/marketing/bundles/bundle-1/image']);
  await expect(form.getByRole('img', { name: BUNDLE.name })).toHaveCount(0);
});

test('with the keyboard, the question has the focus and gives it back', async ({ page }) => {
  await go(page, `/admin/orders/${DOING.id}`, doing);
  const complete = page.getByRole('main').getByRole('button', { name: 'Complete', exact: true });
  await complete.focus();
  await page.keyboard.press('Enter');

  await expect(question(page).getByRole('button', { name: 'Cancel' })).toBeFocused();  // a second Enter does nothing that cannot be undone
  await page.keyboard.press('Enter');
  await expect(question(page)).toHaveCount(0);
  await expect(complete).toBeFocused();
});

test('an application that is rejected without notes does not say that there are some, and one that is approved asks nothing', async ({ page }) => {
  const { asked } = await go(page, '/admin/people/applications?application=app-1', { ...applies('Booster'), 'PATCH /admin/booster-applications/app-1/review': {} });
  const panel = page.getByRole('dialog', { name: 'Booster Application' });

  await panel.getByRole('button', { name: 'Reject' }).click();
  await expect(question(page)).toContainText('Ana is told in Discord. This answer cannot be changed, but they can apply again.');
  await question(page).getByRole('button', { name: 'Cancel' }).click();
  await panel.getByRole('button', { name: 'Approve' }).click();

  await expect.poll(() => asked.filter(({ method }) => method === 'PATCH').map(({ body }) => body)).toEqual([{ approved: true }]);
  await expect(question(page)).toHaveCount(0);
});

test('the question to reject goes with the application that it is about', async ({ page }) => {
  const { '/admin/booster-applications': [ana] } = applies('Booster') as Record<string, object[]>;
  await go(page, '/admin/people/applications?application=app-1', { '/admin/booster-applications': [ana, { ...ana, id: 'app-2', discord_username: 'Zoë' }] });
  await page.getByRole('dialog', { name: 'Booster Application' }).getByRole('button', { name: 'Reject' }).click();
  await expect(question(page)).toContainText('Ana is told');

  await page.evaluate(() => { history.pushState({}, '', '?application=app-2'); dispatchEvent(new PopStateEvent('popstate')); });

  await expect(page.getByRole('dialog', { name: 'Booster Application' })).toContainText('Zoë');
  await expect(question(page)).toHaveCount(0);
});

test('a payout that was started a moment ago asks too before its gold is marked as sent', async ({ page }) => {
  const { asked } = await go(page, '/admin/payments/advertiser', {
    '/admin/advertiser-earnings': { advertisers: [EARNER] }, '/advertiser-payments/open': { payments: [{ ...draft, id: 'payout-9', advertiser_id: 'a-9', advertiser_name: 'Eva', amount: 30000 }], total: 1 },
    'POST /advertiser-payments/initiate': { id: 'payout-9', payment_code: 'PAY-NEW12345' }, 'POST /advertiser-payments/payout-9/mark-sent': {},
  });
  await page.getByRole('list', { name: 'Payout Queue' }).getByRole('listitem').filter({ hasText: 'Eva' }).getByRole('button', { name: 'Start Payout' }).click();
  await page.getByRole('dialog', { name: 'Start Payout: Eva' }).getByRole('button', { name: 'Start Payout' }).click();
  const panel = page.getByRole('dialog', { name: 'Payout Detail' });
  await expect(panel).toContainText('PAY-NEW12345');

  await panel.getByRole('button', { name: 'Mark as Sent' }).click();

  await expect(question(page)).toContainText('Have you given 30,000g to Eva in the game? They are told in Discord, with the code to confirm it.');
  expect(asked.filter(({ path }) => path.endsWith('/mark-sent'))).toEqual([]);
  await question(page).getByRole('button', { name: 'Mark as Sent' }).click();
  await expect.poll(() => asked.filter(({ path }) => path.endsWith('/mark-sent')).length).toBe(1);
});
