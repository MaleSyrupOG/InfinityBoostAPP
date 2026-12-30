import { expect, test, type Page } from '@playwright/test';
import { fitsTheScreen, isOnTheScreen, open, ORDER, SCREENS } from './shop';
import { RUN } from './raids-data';

/** The page of an order says what was bought and who does it, and how to pay it is the first thing while there is something to pay.
 *  What the API gives is in backend/tests/test_order_page.py. */

const PATH = '/lookup?order=WOW-0100', LOOKUP = '/orders/lookup/WOW-0100';
const LONG = 'Ñandúàéîõü'.repeat(3);
const lookup = (page: Page, more: object = {}, answers = {}) => open(page, PATH, { answers: { [LOOKUP]: { ...ORDER, ...more }, ...answers } });
/** What the page says next to this name. */
const fact = (page: Page, name: string) => page.locator('dl > div').filter({ has: page.getByText(name, { exact: true }) }).locator('dd');
const team = (page: Page) => page.getByRole('region', { name: 'Team', exact: true });
const pay = (page: Page) => page.getByRole('button', { name: 'Mark payment as submitted' });
const PAID = { status: 'confirmed', gold_paid: 80000 };

// ------------------------------------------------------------------------------------ what was bought, and who does it

for (const [what, order, name] of [
  ['a service', {}, 'Mythic+ 10'], ['a pack', { bundle_id: 'bundle-1', service_name: '[BUNDLE] Weekly Pack' }, '[BUNDLE] Weekly Pack'],
  ['a custom request that nobody named', { service_id: undefined, service_name: undefined }, 'Custom Order'],
] as const) {
  test(`the page of ${what} says it under its number`, async ({ page }) => {
    await lookup(page, order);

    await expect(page.getByRole('heading', { name: 'WOW-0100', level: 1 })).toBeVisible();
    await expect(page.getByText(name, { exact: true })).toBeVisible();
  });
}

for (const [who, order, says] of [
  ['its booster', { ...PAID, status: 'in_progress', booster_id: 'b-1', booster_names: ['Áña'] }, 'Áña'],
  ['that nobody is assigned', PAID, 'Not assigned yet'],
  // The winner of a roll has not answered: the API does not name them
  ['that nobody is assigned while a winner thinks about it', { ...PAID, booster_id: 'b-1' }, 'Not assigned yet'],
  ['who did it', { ...PAID, status: 'completed', completed_at: ORDER.created_at, booster_id: 'b-1', booster_names: ['Áña'] }, 'Áña'],
] as const) {
  test(`it says ${who}`, async ({ page }) => {
    await lookup(page, order);

    await expect(fact(page, 'Booster')).toHaveText(says);
    await expect(page.getByText(/Assigned Booster|Waiting for invite|Slot 1/)).toHaveCount(0);
    await expect(team(page)).toHaveCount(0);
  });
}

test('it names each one of the team, and says while there is nobody', async ({ page }) => {
  const order = { ...ORDER, ...PAID, status: 'rolling', required_boosters: 4, filled_slots: 0 };
  const answers = { [LOOKUP]: order as object };
  const { tells } = await open(page, PATH, { answers });
  await expect(team(page)).toContainText('0/4 boosters');
  await expect(team(page)).toContainText('Not assigned yet');
  await expect(team(page)).toContainText('Finding a team leader');

  answers[LOOKUP] = { ...order, status: 'confirmed', assembly_status: 'assembling', filled_slots: 3, booster_names: ['Áña', LONG, 'Cid'] };
  await tells('order_update', { order_id: ORDER.id, order_number: ORDER.order_number });

  await expect(team(page).getByRole('listitem')).toHaveText(['Áña', LONG, 'Cid']);
  await expect(team(page)).not.toContainText('Not assigned yet');
  await expect(fact(page, 'Booster')).toHaveCount(0);
});

for (const [what, more] of [['an order', {}], ['the order of a team', { required_boosters: 4, filled_slots: 2 }]] as const) {
  test(`${what} that was cancelled says nothing of who was going to do it`, async ({ page }) => {
    await lookup(page, { status: 'cancelled', booster_id: 'b-1', ...more });

    await expect(page.getByText('Order Cancelled').first()).toBeVisible();
    await expect(page.getByText(/Not assigned yet|Waiting for invite|Assigned Booster|boosters/)).toHaveCount(0);
    await expect(fact(page, 'Booster')).toHaveCount(0);
    await expect(team(page)).toHaveCount(0);
  });
}

test('a favourite is saved with the name of its service, and not with the number of the order', async ({ page }) => {
  await lookup(page);

  await page.getByRole('button', { name: 'Save as Favorite' }).click();

  await expect(page.getByPlaceholder('Mythic+ 10 - Árthás')).toBeVisible();
  await expect(page.getByText('Will save:').locator('..')).toContainText('Mythic+ 10Árthás');
});

// ------------------------------------------------------------------------------------------------ how to pay it

for (const [name, size] of Object.entries(SCREENS)) {
  test.describe(`on ${name}`, () => {
    test.use({ viewport: size });

    test('how to pay is the first thing, all of it on the screen', async ({ page }) => {
      await lookup(page, { notes: LONG.repeat(20) });

      await isOnTheScreen(page.getByRole('heading', { name: 'How to Pay:' }));
      await isOnTheScreen(pay(page));
      const y = async (text: string) => (await page.getByText(text, { exact: true }).first().boundingBox())!.y;
      for (const after of ['Order Details', 'Payment Confirmed', 'Notes']) expect(await y(after)).toBeGreaterThan(await y('How to Pay:'));
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
      expect(await fitsTheScreen(page)).toBe(true);
    });

    test('what the button answers is where it was pressed', async ({ page }) => {
      const answers = { [LOOKUP]: { ...ORDER } as object, [`/orders/${ORDER.id}/submit-payment`]: { ...ORDER, booster_names: undefined, payment_submitted_at: '2026-12-30T10:00:00' } };
      await open(page, PATH, { answers });

      await pay(page).click();
      await isOnTheScreen(page.getByRole('button', { name: "Yes, I've Paid" }));
      answers[LOOKUP] = { ...ORDER, payment_submitted_at: '2026-12-30T10:00:00' };
      await page.getByRole('button', { name: "Yes, I've Paid" }).click();

      await isOnTheScreen(page.getByText('Payment Submitted', { exact: true }));
      await expect(page.getByText('How to Pay:')).toHaveCount(0);
      await expect(page.getByText('Mythic+ 10', { exact: true })).toBeVisible();
      await expect(fact(page, 'Booster')).toHaveText('Not assigned yet');
    });

    test('cancelling is a small link, away from the button that says that the gold was sent', async ({ page }) => {
      const { asked } = await lookup(page, {}, { [`/orders/${ORDER.id}/cancel`]: { ...ORDER, status: 'cancelled' } });
      const cancel = page.getByRole('button', { name: 'Cancel this order' });
      const [link, button] = [(await cancel.boundingBox())!, (await pay(page).boundingBox())!];
      expect(link.width).toBeLessThan(140);
      expect(link.y - (button.y + button.height)).toBeGreaterThan(150);

      await cancel.click();
      await isOnTheScreen(page.getByRole('button', { name: 'Keep Order' }));
      await page.getByRole('button', { name: 'Keep Order' }).click();
      expect(asked.filter(({ path }) => path.endsWith('/cancel'))).toEqual([]);

      await cancel.click();
      await page.getByRole('button', { name: 'Yes, Cancel Order' }).click();
      await expect(page.getByText('Order Cancelled').first()).toBeVisible();
      await expect(cancel).toHaveCount(0);
    });

    test('a request that waits for its price says so first', async ({ page }) => {
      await lookup(page, { service_id: undefined, service_name: undefined, total_gold: 0, needs_price: true });

      await isOnTheScreen(page.getByText('Custom Order - Awaiting Quote:'));
      await expect(page.getByText('How to Pay:')).toHaveCount(0);
    });

    const SEAT = {
      run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Abyss', start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until,
      sales_close_at: RUN.sales_close_at, seat: 'VIP', description: null, item: null, item_description: null, leader: 'Ana', leader_character: null,
      can_cancel: true, can_say_absent: false, is_absent: false, can_pay: true, hold: false, no_seat_left: null,
    };

    test('a seat is paid first too, and says to wait when it has to', async ({ page }) => {
      const answers = { [LOOKUP]: { ...ORDER, service_name: 'The Abyss · RUN-12', seat: SEAT } as object };
      const { tells } = await open(page, PATH, { answers });
      await isOnTheScreen(page.getByRole('heading', { name: 'How to Pay:' }));
      await isOnTheScreen(pay(page));
      await expect(page.getByText(/Not assigned yet|The Abyss · RUN-12/)).toHaveCount(0);  // it has its own words

      answers[LOOKUP] = { ...ORDER, seat: { ...SEAT, hold: true, can_pay: false } };
      await tells('order_update', { order_id: ORDER.id, order_number: ORDER.order_number });

      const wait = page.getByText('Wait, do not send the gold yet');
      await isOnTheScreen(wait);
      await expect(page.getByText('How to Pay:')).toHaveCount(0);
      const sent = page.getByRole('button', { name: 'I had sent it already' });
      expect((await sent.boundingBox())!.y).toBeGreaterThan((await wait.boundingBox())!.y);
    });

    test('an order that is looked for from the end of another one is on the screen', async ({ page }) => {
      await lookup(page, { ...PAID, status: 'completed', notes: LONG.repeat(20) }, { '/orders/lookup/WOW-0200': { ...ORDER, id: 'order-2', order_number: 'WOW-0200' } });
      await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();

      const search = page.getByPlaceholder(/Enter order number/);
      await search.fill('wow-0200');
      await search.press('Enter');

      await isOnTheScreen(page.getByRole('heading', { name: 'WOW-0200' }));
      await isOnTheScreen(pay(page));
      await expect(page.getByText('WOW-0100', { exact: true })).toHaveCount(0);
    });
  });
}

test('a notice opens its order from the page of another one', async ({ page }) => {
  const notice = { id: 'n-1', type: 'booster_assigned', title: 'Booster Assigned', message: 'It has a booster', is_read: false, created_at: '2026-12-30T10:00:00', order_number: 'WOW-0200', url: null };
  await lookup(page, {}, {
    '/notifications': { notifications: [notice], total: 1 },
    '/orders/lookup/WOW-0200': { ...ORDER, ...PAID, id: 'order-2', order_number: 'WOW-0200', booster_names: ['Áña'] },
  });
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();

  await page.getByRole('button', { name: 'Notifications' }).click();
  await page.getByRole('link', { name: 'View Order' }).click();

  await expect(page.getByRole('heading', { name: 'WOW-0200' })).toBeVisible();
  // It is paid and has a booster: it does not look for one
  await expect(page.getByText('Your order starts soon.')).toBeVisible();
  await expect(page.getByText('will be assigned to a booster soon')).toHaveCount(0);
});

test('a notice opens its order when they looked for another one from its page', async ({ page }) => {
  const notice = { id: 'n-1', type: 'order_confirmed', title: 'Order Confirmed', message: 'It is paid', is_read: false, created_at: '2026-12-30T10:00:00', order_number: 'WOW-0100', url: null };
  await lookup(page, {}, {
    '/notifications': { notifications: [notice], total: 1 },
    '/orders/lookup/WOW-0200': { ...ORDER, id: 'order-2', order_number: 'WOW-0200' },
  });
  const search = page.getByPlaceholder(/Enter order number/);
  const openNotice = async () => {
    await page.getByRole('button', { name: 'Notifications' }).click();
    await page.getByRole('link', { name: 'View Order' }).click();
    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  };
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();

  await search.fill('wow-0200');
  await search.press('Enter');
  await expect(page.getByRole('heading', { name: 'WOW-0200' })).toBeVisible();
  await page.reload();  // the address is the one of what is on the screen
  await expect(page.getByRole('heading', { name: 'WOW-0200' })).toBeVisible();
  await openNotice();

  // The same after one that does not exist
  await search.click();
  await search.fill('WOW-9999');
  await search.press('Enter');
  await expect(page.getByText('Order not found. Please check the order number.')).toBeVisible();
  await openNotice();
  await expect(page.getByText('Order not found. Please check the order number.')).toHaveCount(0);
});

test('an order that could not be read is asked for again with the same number', async ({ page }) => {
  let isBack = false;
  await open(page, PATH, { answers: { [LOOKUP]: () => (isBack ? { json: ORDER } : { status: 503, json: { detail: 'No' } }) } });
  await expect(page.getByText('Order not found. Please check the order number.')).toBeVisible();

  isBack = true;
  await page.getByRole('button', { name: 'Search' }).click();

  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
});

test('an order without anything to pay shows no payment code', async ({ page }) => {
  await lookup(page, { total_gold: 0 });

  await expect(page.getByText('Nothing to pay:')).toBeVisible();
  await expect(page.getByText(/Verification Code|PAY-/)).toHaveCount(0);
});

test('long names stay next to what they are, on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await lookup(page, { ...PAID, booster_names: [LONG], character_name: LONG, character_realm: LONG, service_name: LONG.repeat(3) });

  for (const name of ['Booster', 'Name', 'Realm']) {
    const [label, value] = [await page.getByText(name, { exact: true }).boundingBox(), await fact(page, name).boundingBox()];
    expect(value!.x).toBeGreaterThan(label!.x + label!.width);
  }
  expect(await fitsTheScreen(page)).toBe(true);
});

test('without an order the page is to look for one, and says when there is none', async ({ page }) => {
  await open(page, '/lookup');
  await expect(page.getByRole('heading', { name: 'Order Lookup', level: 1 })).toBeVisible();

  const search = page.getByPlaceholder(/Enter order number/);
  await search.fill('WOW-9999');
  await search.press('Enter');

  await expect(page.getByText('Order not found. Please check the order number.')).toBeVisible();
  await expect(search).toHaveValue('WOW-9999');
  await expect(search).toBeFocused();  // to correct it
  await expect(page.getByRole('heading', { name: 'Order Lookup', level: 1 })).toBeVisible();
});

test('what the balance paid of an order is on its page', async ({ page }) => {
  await lookup(page, { affiliate_balance_used: 40000, loyalty_balance_used: 5000, loyalty_discount_display: '5% Silver tier discount (-4,000g)' });

  await expect(fact(page, 'Affiliate Balance')).toHaveText('-40,000g');
  await expect(fact(page, 'Milestone Balance')).toHaveText('-5,000g');
  await expect(fact(page, 'Loyalty Discount')).toContainText('-4,000g');
});

test('My Orders says what each order is and who does it with the same words', async ({ page }) => {
  const row = (order_number: string, more: object) => ({ ...ORDER, id: order_number, order_number, booster_discord_username: null, ...more });
  await open(page, '/dashboard', { answers: { 'GET /orders/': { orders: [
    row('WOW-0001', PAID), row('WOW-0002', { ...PAID, booster_discord_username: 'Áña' }), row('WOW-0003', { status: 'cancelled' }),
    row('WOW-0004', { service_id: null, service_name: null }),
  ], total: 4, page: 1, page_size: 25 } } });

  for (const [number, says] of [['WOW-0001', 'Not assigned yet'], ['WOW-0002', 'Áña'], ['WOW-0003', '—']]) {
    await expect(page.getByRole('row').filter({ hasText: number }).getByRole('cell').nth(2)).toHaveText(says);
  }
  // What was bought too: this one is a request that was written on the web
  await expect(page.getByRole('row').filter({ hasText: 'WOW-0004' }).getByRole('cell').nth(1)).toHaveText('Custom Order');
});
