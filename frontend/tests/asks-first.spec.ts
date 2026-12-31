import { expect, test, type Page } from '@playwright/test';
import { ADMIN, manyOfEach, order, pages, payout } from './panel-lists-data';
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
  '/services': [{ ...SERVICE, image_url: 'https://pictures.test/b.png' }], '/games/all': [GAME], '/marketing/bundles/all': { bundles: [{ ...BUNDLE, image_url: 'https://pictures.test/c.png' }] },
  '/marketing/flash-sales/all': { flash_sales: [] },
};
const list = pages(() => [DOING], ['order_number'], 'orders');
const doing = { 'GET /orders/': list.answer, [`/orders/${DOING.id}`]: DOING, [`/orders/${DOING.id}/history`]: [], [`/orders/${DOING.id}/screenshots`]: [] };
const draft = payout(1, { status: 'pending', sent_at: null, confirmed_at: null });
const sent = payout(1, { status: 'awaiting_confirmation', confirmed_at: null });

const CASES: { what: string; path: string; answers: object; call: string; press: (page: Page) => Promise<void>; says: (string | RegExp)[]; yes: string }[] = [
  {
    what: 'the key of a partner', path: '/admin/system/partners', answers: { '/admin/partners': [PARTNER] }, call: 'DELETE /admin/partners/g-1', yes: 'Revoke',
    press: (page) => page.getByRole('button', { name: 'Revoke' }).click(), says: ['Guild of Zoë', 'stops working at once', 'cannot be turned on again', 'go on'],
  },
  {
    what: 'the picture of a game', path: '/admin/catalog/games', answers: { '/games/all': [GAME] }, call: 'DELETE /games/game-1/image', yes: 'Delete',
    press: (page) => page.getByRole('button', { name: 'Delete the picture of Retail' }).click(), says: ['Retail', 'without a picture until you upload another one'],
  },
  {
    what: 'the picture of a game, in its form', path: '/admin/catalog/games', answers: { '/games/all': [GAME] }, call: 'DELETE /games/game-1/image', yes: 'Delete',
    press: async (page) => { await page.getByRole('button', { name: 'Edit' }).first().click(); await page.getByRole('dialog').getByRole('button', { name: 'Remove' }).click(); },
    says: ['Retail', 'at once'],
  },
  {
    what: 'the picture of a service', path: '/admin/catalog/services', answers: services, call: `DELETE /services/${SERVICE.id}/image`, yes: 'Delete',
    press: (page) => page.getByRole('button', { name: `Delete the picture of ${SERVICE.name}` }).click(), says: [SERVICE.name, 'without a picture until you upload another one'],
  },
  {
    what: 'a payout of a booster', path: '/admin/payments/booster', answers: { '/booster-payments/queue': { queue: [], active_payments: [draft] } }, call: 'POST /booster-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['Only cancel it if no gold was sent', '20,000g of Bea', 'back to the queue', 'code stops working'], yes: 'Cancel Payout',
  },
  {
    what: 'a payout of an advertiser', path: '/admin/payments/advertiser', answers: { '/advertiser-payments': { payments: [draft], total: 1 } }, call: 'POST /advertiser-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('row').filter({ hasText: /Code Ready|Awaiting Confirmation/ }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['Only cancel it if no gold was sent', '20,000g of Bruno waits in the queue again', 'They hear it'], yes: 'Cancel Payout',
  },
  {
    what: 'a payout of an advertiser whose gold was sent', path: '/admin/payments/advertiser', answers: { '/advertiser-payments': { payments: [sent], total: 1 } }, call: 'POST /advertiser-payments/payout-1/cancel',
    press: async (page) => { await page.getByRole('row').filter({ hasText: /Code Ready|Awaiting Confirmation/ }).click(); await page.getByRole('button', { name: 'Cancel Payout' }).click(); },
    says: ['This gold is marked as sent', 'only if it never arrived', 'could be paid twice'], yes: 'Cancel Payout',
  },
  {
    what: 'an order that is done, in its page', path: `/admin/orders/${DOING.id}`, answers: doing, call: `POST /orders/${DOING.id}/complete`, yes: 'Complete Order',
    press: (page) => page.getByRole('main').getByRole('button', { name: 'Complete', exact: true }).click(), says: ['Whoever boosted WOW-0001 is owed their gold', 'the customer hears it', 'cannot be undone'],
  },
  {
    what: 'an order that is done, in the list', path: '/admin/orders', answers: doing, call: `POST /orders/${DOING.id}/complete`, yes: 'Complete Order',
    press: async (page) => { await page.getByRole('row').filter({ hasText: 'WOW-0001' }).click(); await page.getByRole('dialog').getByRole('button', { name: 'Complete', exact: true }).click(); },
    says: ['Whoever boosted WOW-0001 is owed their gold'],
  },
];

for (const { what, path, answers, call, press, says, yes } of CASES) {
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

    await (isInPanel ? page.getByRole('dialog').getByRole('button', { name: /^(Remove|Cancel Payout|Complete)$/ }).click() : press(page));
    await question(page).getByRole('button', { name: yes, exact: true }).click();
    await expect.poll(calls).toBe(1);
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
    await go(page, '/admin/orders', { ...doing, 'GET /orders/': pages(() => [sold], ['order_number'], 'orders').answer });
    await page.getByRole('row').filter({ hasText: 'WOW-0001' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Complete', exact: true }).click();

    await expect(question(page)).toContainText('Whoever boosted WOW-0001 is owed their gold from now');
    await expect(question(page)).toContainText(says);
    await expect(question(page)).not.toContainText(never);
  });
}

test('the picture of a bundle asks in its form too, and stays if nobody says yes', async ({ page }) => {
  const { asked } = await go(page, '/admin/catalog/bundles', { ...services, 'DELETE /marketing/bundles/bundle-1/image': {} });
  await page.getByText(BUNDLE.name).first().scrollIntoViewIfNeeded();
  await page.locator('div').filter({ hasText: BUNDLE.name }).getByRole('button', { name: 'Edit' }).last().click();
  const form = page.getByRole('dialog', { name: 'Edit Bundle' });
  await form.getByRole('button', { name: 'Remove' }).first().click();

  await expect(question(page)).toContainText(BUNDLE.name);
  await question(page).getByRole('button', { name: 'Cancel' }).click();
  await expect(form.getByRole('img', { name: BUNDLE.name })).toBeVisible();
  expect(asked.filter(({ method }) => method === 'DELETE')).toEqual([]);
  await form.getByRole('button', { name: 'Remove' }).first().click();
  await question(page).getByRole('button', { name: 'Delete' }).click();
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
