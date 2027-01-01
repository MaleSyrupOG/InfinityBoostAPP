import { expect, test, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, isOnTheScreen, open, ORDER, SCREENS } from './shop';
import { RUN } from './raids-data';

/** The page of an order says what was bought and who does it, and how to pay it is the first thing while there is something to pay. After that,
 *  one line of steps says how it goes. What the API gives is in backend/tests/test_order_page.py. */

const PATH = '/lookup?order=WOW-0100', LOOKUP = '/orders/lookup/WOW-0100';
const LONG = 'Ñandúàéîõü'.repeat(3);
const lookup = (page: Page, more: object = {}, answers = {}) => open(page, PATH, { answers: { [LOOKUP]: { ...ORDER, ...more }, ...answers } });
/** What the page says next to this name. */
const fact = (page: Page, name: string) => page.locator('dl > div').filter({ has: page.getByText(name, { exact: true }) }).locator('dd');
const team = (page: Page) => page.getByRole('region', { name: 'Team', exact: true });
const pay = (page: Page) => page.getByRole('button', { name: 'I Sent the Gold' });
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

test('its booster reads how it goes, and nothing of what was paid', async ({ page }) => {
  const booster = { ...BUYER, id: 'b-1', role: 'booster', roles: ['customer', 'booster'] };
  // As the API gives it to who does it: what is empty is not there
  const { gold_paid, verification_code, pay_to, ...order } = ORDER;
  for (const more of [{ status: 'in_progress', customer_id: 'user-9' }, { status: 'confirmed', customer_id: undefined }]) {
    await open(page, PATH, { user: booster, answers: { [LOOKUP]: { ...order, ...more, booster_id: 'b-1', booster_names: ['Zoë'] } } });

    await expect(page.getByRole('heading', { name: 'WOW-0100', level: 1 })).toBeVisible();
    await expect(fact(page, 'Total')).toHaveText('80,000g');
    await expect(page.getByText(/Gold Paid|Given Back|NaN|undefined/)).toHaveCount(0);
    await expect(page.getByRole('link', { name: '← My Orders' })).toHaveAttribute('href', '/booster/orders');
  }
});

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

    await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
    await expect(page.getByText(/Not assigned yet|Waiting for invite|Assigned Booster|boosters/)).toHaveCount(0);
    await expect(fact(page, 'Booster')).toHaveCount(0);
    await expect(team(page)).toHaveCount(0);
  });
}

test('a favourite is saved with the name of its service, and not with the number of the order', async ({ page }) => {
  await lookup(page);

  await page.getByRole('button', { name: 'Save as Favorite' }).click();

  await expect(page.getByPlaceholder('Mythic+ 10 - Árthás')).toBeVisible();
  await expect(page.getByRole('dialog')).toContainText('Mythic+ 10Árthás-Argent Dawn (EU Alliance)');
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
      await isOnTheScreen(page.getByRole('button', { name: "Yes, I Sent It" }));
      answers[LOOKUP] = { ...ORDER, payment_submitted_at: '2026-12-30T10:00:00' };
      await page.getByRole('button', { name: "Yes, I Sent It" }).click();

      await isOnTheScreen(page.getByText(/sent the gold\. An admin is checking it\.$/));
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
      await isOnTheScreen(page.getByRole('button', { name: 'Keep It' }));
      await page.getByRole('button', { name: 'Keep It' }).click();
      expect(asked.filter(({ path }) => path.endsWith('/cancel'))).toEqual([]);

      await cancel.click();
      await page.getByRole('button', { name: 'Yes, Cancel Order' }).click();
      await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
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
  await expect(fact(page, 'Booster')).toHaveText('Áña');
  await expect(page.getByText('Not assigned yet')).toHaveCount(0);
});

test('a notice opens its order from the end of another one, at its beginning', async ({ page }) => {
  const notice = { id: 'n-1', type: 'order_created', title: 'Order Created', message: 'It waits for its gold', is_read: false, created_at: '2026-12-30T10:00:00', order_number: 'WOW-0200', url: null };
  await lookup(page, { ...PAID, status: 'completed', notes: LONG.repeat(60) }, {
    '/notifications': { notifications: [notice], total: 1 }, '/orders/lookup/WOW-0200': { ...ORDER, id: 'order-2', order_number: 'WOW-0200' },
  });
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));

  await page.getByRole('button', { name: 'Notifications' }).click();
  await page.getByRole('link', { name: 'View Order' }).click();

  await isOnTheScreen(page.getByRole('heading', { name: 'WOW-0200' }));
  await expect(page.getByText('WOW-0100', { exact: true })).toHaveCount(0);
});

test('an order without anything to pay shows no payment code', async ({ page }) => {
  await lookup(page, { total_gold: 0 });

  await expect(page.getByText('Nothing to pay:')).toBeVisible();
  await expect(page.getByText(/Payment Code|PAY-/)).toHaveCount(0);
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

// ------------------------------------------------------------------------------------------------ the way back, and no order

const PERSON = { ...BUYER, id: 'other-1' };
for (const [who, user, more, name, path] of [
  ['its customer', BUYER, {}, 'My Orders', '/dashboard'],
  ['its customer, who works here too', { ...BUYER, roles: ['customer', 'admin'], is_owner: true }, {}, 'My Orders', '/dashboard'],
  ['who booked it', { ...PERSON, roles: ['customer', 'advertiser'] }, { advertiser_id: 'other-1' }, 'My Orders', '/advertiser/orders'],
  ['its booster', { ...PERSON, roles: ['customer', 'booster'] }, { booster_id: 'other-1' }, 'My Orders', '/booster/orders'],
  ['an admin', { ...PERSON, roles: ['customer', 'admin'], is_owner: true }, {}, 'All Orders', '/admin/orders'],
] as const) {
  test(`${who} goes back to the list where they have the order`, async ({ page }) => {
    await open(page, PATH, { user, answers: { [LOOKUP]: { ...ORDER, ...PAID, ...more } } });
    const back = page.getByRole('main').getByRole('link', { name: `← ${name}` });

    await isOnTheScreen(back);
    await back.click();

    await expect(page).toHaveURL(path);
  });
}

for (const width of [390, 1366]) {
  test(`no menu has a page to look for an order, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await open(page, '/dashboard');
    await page.getByRole('button', { name: width < 1024 ? 'Toggle menu' : BUYER.discord_username }).click();
    await expect(page.getByRole('link', { name: /Disputes/ })).toBeVisible();

    await expect(page.getByRole('link', { name: /Order Lookup/ })).toHaveCount(0);
  });
}

test('the address without an order is My Orders, and one that does not exist says so', async ({ page }) => {
  await open(page, '/lookup');
  await expect(page).toHaveURL('/dashboard');

  await page.goto('/lookup?order=WOW-9999');
  await expect(page.getByRole('heading', { name: 'Order Not Found', level: 1 })).toBeVisible();
  await expect(page.getByText('There is no order WOW-9999. Check its number.')).toBeVisible();
  await expect(page.getByRole('main').getByRole('textbox')).toHaveCount(0);
  await page.getByRole('main').getByRole('link', { name: 'My Orders' }).click();
  await expect(page).toHaveURL('/dashboard');
});

test('an order that could not be read is not one that does not exist, and is asked for again', async ({ page }) => {
  let isBack = false;
  await open(page, PATH, { answers: { [LOOKUP]: () => (isBack ? { json: ORDER } : { status: 503, json: { detail: 'No' } }) } });
  await expect(page.getByRole('alert')).toContainText("We couldn't load this order.");
  await expect(page.getByText('Order Not Found')).toHaveCount(0);

  isBack = true;
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
});

test('the order of somebody else says why it is not there', async ({ page }) => {
  await open(page, PATH, { answers: { [LOOKUP]: () => ({ status: 403, json: { detail: 'No' } }) } });

  await expect(page.getByText('You can only view your own orders.')).toBeVisible();
});

// ------------------------------------------------------------------------------------------------ one way to follow it

const PLAYING = { ...PAID, status: 'in_progress', current_step: 'preparing', booster_id: 'b-1', booster_names: ['Áña'] };
const step = (to_value: string, created_at: string, transition_type = 'step') => ({ id: to_value, order_id: ORDER.id, transition_type, from_value: null, to_value, actor_type: 'booster', reason: null, created_at });
const HISTORY = [step('pending', '2026-12-26T18:30:00', 'status'), step('confirmed', '2026-12-26T19:00:00', 'status'), step('waiting', '2026-12-26T20:00:00'), step('preparing', '2026-12-26T20:10:00')];
const ETA = { order_id: ORDER.id, started_at: '2026-12-26T20:00:00', estimated_minutes: 120, estimated_completion: '2026-12-26T22:00:00', elapsed_minutes: 30, remaining_minutes: 90, progress_percent: 25 };
const WRITTEN = [
  { id: 'w-1', message: 'I am in the dungeon', progress_percent: null, booster_name: 'Áña', created_at: '2026-12-26T20:15:00' },
  { id: 'w-2', message: `Two bosses left. ${LONG}`, progress_percent: 60, booster_name: LONG, created_at: '2026-12-26T21:15:00' },
];
const FOLLOWED = { [`/orders/${ORDER.id}/history`]: HISTORY, [`/orders/${ORDER.id}/eta`]: ETA, [`/customer/orders/${ORDER.id}/progress`]: WRITTEN };
const now = (page: Page) => page.getByRole('main').locator('[aria-current="step"]');

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`the line of steps is the only one, with the time that is left and what the booster wrote, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await lookup(page, PLAYING, FOLLOWED);

    await expect(now(page)).toHaveCount(1);
    await expect(now(page)).toContainText('Preparing');
    await expect(page.getByText('Time left: ~1h 30m')).toBeVisible();
    const updates = page.getByRole('region', { name: 'Progress Updates' });
    await expect(updates.getByRole('listitem')).toHaveText([/Two bosses left/, /I am in the dungeon/]);  // the last one first
    await expect(updates.getByRole('listitem').first()).toContainText('60%');
    await expect(page.getByText(/Live Tracking|Order Timeline|Est\. Completion|Updates may be delayed|Order Created/)).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const [what, more, step] of [
    ['is paid', PAID, 'Payment Confirmed'], ['is paid and has its booster', { ...PAID, booster_id: 'b-1', booster_names: [LONG] }, 'Payment Confirmed'],
    ['is being done', PLAYING, 'Preparing'], ['is done', { ...PLAYING, status: 'completed', completed_at: '2026-12-26T22:00:00' }, null],
  ] as const) {
    test(`an order that ${what} says it in the line, and in no box at the end, on ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await lookup(page, more, FOLLOWED);
      const steps = page.getByRole('main').getByRole('list').filter({ hasText: 'Booster Assigned' });
      await expect(steps.getByRole('listitem').last()).toContainText('Completed');
      await expect(now(page)).toHaveCount(step ? 1 : 0);
      if (step) await expect(now(page)).toContainText(step);

      await expect(page.getByText(/Payment Confirmed!|In Progress:|Completed!|in queue|starts soon|currently working|has been completed|Thank you/)).toHaveCount(0);
      // Nothing is left where they were, not even the line over it
      const card = page.locator('.card').filter({ has: page.getByRole('heading', { name: 'WOW-0100' }) });
      const under = await card.evaluate((box) => box.getBoundingClientRect().bottom - Math.max(...[...box.querySelectorAll('dl')].map((facts) => facts.getBoundingClientRect().bottom)));
      expect(under).toBeLessThan(40);
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }
}

test('its customer reads by the line that they hear when it is done, and nobody else does', async ({ page }) => {
  const says = page.getByText("You'll be notified when it's completed.");
  await lookup(page, PLAYING, FOLLOWED);
  await isOnTheScreen(says);

  await open(page, PATH, { user: { ...BUYER, id: 'b-1', roles: ['customer', 'booster'] }, answers: { ...FOLLOWED, [LOOKUP]: { ...ORDER, ...PLAYING } } });
  await expect(now(page)).toContainText('Preparing');
  await expect(says).toHaveCount(0);

  await lookup(page, { ...PLAYING, status: 'completed', completed_at: '2026-12-26T22:00:00' }, FOLLOWED);
  await expect(fact(page, 'Completed')).toBeVisible();
  await expect(says).toHaveCount(0);
});

test('without a time to work out, or once it is over, nothing is said of it', async ({ page }) => {
  await lookup(page, PLAYING, { ...FOLLOWED, [`/orders/${ORDER.id}/eta`]: { ...ETA, remaining_minutes: 0 }, [`/customer/orders/${ORDER.id}/progress`]: [] });
  await expect(now(page)).toContainText('Preparing');

  await expect(page.getByText('Time left')).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Progress Updates' })).toHaveCount(0);
});

test('the line moves when the booster does, and what they wrote stays after the end', async ({ page }) => {
  const answers: Record<string, object> = { ...FOLLOWED, [LOOKUP]: { ...ORDER, ...PLAYING } };
  const { tells } = await open(page, PATH, { answers });
  await expect(now(page)).toContainText('Preparing');

  answers[LOOKUP] = { ...ORDER, ...PLAYING, current_step: 'final_stage' };
  await tells('step_update', { order_id: ORDER.id, order_number: ORDER.order_number, step: 'final_stage' });
  await expect(now(page)).toContainText('Final Stage');

  answers[LOOKUP] = { ...ORDER, ...PLAYING, status: 'completed', completed_at: '2026-12-26T22:00:00' };
  await tells('order_update', { order_id: ORDER.id, order_number: ORDER.order_number, status: 'completed' });
  await expect(fact(page, 'Completed')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Progress Updates' })).toContainText('I am in the dungeon');
  await expect(page.getByText('Time left')).toHaveCount(0);
});

test('a page without a live connection reads the order by itself', async ({ page }) => {
  await page.clock.install();
  const answers: Record<string, object> = { ...FOLLOWED, [LOOKUP]: { ...ORDER, ...PLAYING } };
  await open(page, PATH, { answers });  // nobody answers to the page that it is connected
  await expect(now(page)).toContainText('Preparing');

  answers[LOOKUP] = { ...ORDER, ...PLAYING, current_step: 'final_stage' };
  await page.clock.runFor(20_000);

  await expect(now(page)).toContainText('Final Stage');
});

test('nothing covers an order that is done to ask for a review: the card is there', async ({ page }) => {
  await page.clock.install();
  await lookup(page, { ...PLAYING, status: 'completed', completed_at: '2026-12-26T22:00:00' }, { [`/customer/orders/${ORDER.id}/has-review`]: { has_review: false } });
  const ask = page.getByRole('button', { name: 'Leave a Review' });
  await expect(ask).toBeVisible();

  await page.clock.runFor(5_000);

  await expect(page.getByRole('group', { name: 'Overall Rating' })).toHaveCount(0);
  await ask.click();
  await expect(page.getByRole('group', { name: 'Overall Rating' })).toBeVisible();
});

test('a new review is in Home when its customer goes there', async ({ page }) => {
  const said: object[] = [], DONE = { ...ORDER, ...PLAYING, status: 'completed', completed_at: '2026-12-26T22:00:00' };
  await open(page, '/', { answers: {
    [LOOKUP]: DONE, 'GET /orders/': { orders: [DONE], total: 1, page: 1, page_size: 20 }, 'GET /customer/reviews': () => ({ json: said }),
    [`/customer/orders/${ORDER.id}/has-review`]: () => ({ json: { has_review: said.length > 0 } }),
    'POST /customer/reviews': ({ rating, comment }) => {
      said.push({ id: 'r-1', order_id: ORDER.id, rating, comment, is_public: true, customer_name: BUYER.discord_username, booster_id: null, created_at: DONE.completed_at });
      return { json: said[0] };
    },
    '/customer/boosters': () => ({ json: [{
      id: 'b-1', discord_username: 'Áña', discord_avatar: null, booster_bio: null, booster_specialties: [], badges: [], is_available: true, total_completed: 1,
      average_rating: said.length ? 5 : null,
    }] }),
  } });
  const card = page.getByRole('link', { name: /Áña/ }).filter({ hasText: 'completed' });
  await expect(card).toBeVisible();
  await expect(card).not.toContainText('5.0');
  await expect(page.getByRole('region', { name: 'Reviews' })).toHaveCount(0);

  await page.getByRole('banner').getByText(BUYER.discord_username).click();
  await page.getByRole('link', { name: 'My Orders' }).click();
  await page.getByRole('link', { name: /WOW-0100/ }).first().click();
  await page.getByRole('button', { name: 'Leave a Review' }).click();
  await page.locator('form').filter({ hasText: 'Overall Rating' }).getByRole('button').nth(4).click();
  await page.getByPlaceholder('What did you like?').fill('Fast and kind');
  await page.getByRole('button', { name: 'Submit Review' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('banner').getByRole('link', { name: 'Home', exact: true }).click();

  await expect(page.getByRole('region', { name: 'Reviews' })).toContainText('Fast and kind');
  await expect(card).toContainText('5.0');
});

// ------------------------------------------------------------------------------------------ an order that is over, or that went back

const CANCELLED = { ...step('cancelled', '2026-12-26T19:00:00', 'status'), reason: 'Nobody could do it' };
for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`a cancelled order says it once, with the reason, and nothing to pay with, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await lookup(page, { status: 'cancelled' }, { [`/orders/${ORDER.id}/history`]: [CANCELLED] });

    await expect(page.getByText('Reason: Nobody could do it')).toBeVisible();
    await expect(page.getByRole('main').getByText(/cancelled/i)).toHaveCount(1);
    await expect(page.getByText(/PAY-|Payment Code|Gold Paid/)).toHaveCount(0);
  });
}

test('the code and what was paid are there while there is something to pay', async ({ page }) => {
  await lookup(page, { gold_paid: 30_000 });
  await expect(fact(page, 'Payment Code')).toContainText('PAY-ABC123XY');
  await expect(fact(page, 'Gold Paid')).toHaveText('30,000g');

  await lookup(page, PAID);
  await expect(now(page)).toHaveText('Payment Confirmed');
  await expect(page.getByText(/PAY-|Payment Code|Gold Paid/)).toHaveCount(0);
});

test('an order that was given back says what went back', async ({ page }) => {
  const refund = { status: 'refunded', amount: 80_000, sent_at: null, expires_at: null, confirmed_at: '2026-12-27T10:00:00' };
  await lookup(page, { status: 'cancelled', gold_paid: 0, given_back: 80_000, refund });
  await expect(page.getByText(/^You got 80,000g back on /)).toBeVisible();
  await expect(page.getByText(/Gold Paid|Given Back/)).toHaveCount(0);  // that line says it

  // A dispute had given back a part before it was cancelled: the receipt is of the rest
  await lookup(page, { status: 'cancelled', gold_paid: 60_000, given_back: 20_000, refund: { ...refund, status: 'pending', amount: 60_000, confirmed_at: null } });
  await expect(page.getByRole('region', { name: 'Order refund' })).toContainText('60,000g');
  await expect(fact(page, 'Given Back')).toHaveText('20,000g');
  // Once that one is confirmed the gold that went back is all of it, and its line has said its part already
  await lookup(page, { status: 'cancelled', gold_paid: 0, given_back: 80_000, refund: { ...refund, amount: 60_000 } });
  await expect(page.getByText(/^You got 60,000g back on /)).toBeVisible();
  await expect(fact(page, 'Given Back')).toHaveText('20,000g');

  // By a dispute, of an order that goes on: there is no receipt
  await lookup(page, { ...PLAYING, gold_paid: 60_000, given_back: 20_000 });
  await expect(fact(page, 'Given Back')).toHaveText('20,000g');
  await expect(page.getByText('Gold Paid')).toHaveCount(0);
});

test('what went back before stays the same when its customer confirms the rest', async ({ page }) => {
  const refund = { status: 'awaiting_confirmation', amount: 60_000, sent_at: '2026-12-27T10:00:00', expires_at: '2126-12-28T10:00:00', confirmed_at: null };
  const { asked } = await lookup(page, { status: 'cancelled', gold_paid: 60_000, given_back: 20_000, refund }, {
    [`/orders/${ORDER.id}/refund/confirm`]: { ...refund, status: 'refunded', confirmed_at: '2026-12-27T11:00:00' },
  });
  await expect(fact(page, 'Given Back')).toHaveText('20,000g');
  // The order is not read again: what the page shows is what it works out
  await page.route((url) => url.pathname === LOOKUP, () => {});

  const box = page.getByRole('region', { name: 'Order refund' });
  await box.getByRole('textbox').fill('REF-ABCDEF123456');
  await box.getByRole('checkbox').check();
  await box.getByRole('button', { name: 'Confirm Refund', exact: true }).click();

  await expect(page.getByText(/^You got 60,000g back on /)).toBeVisible();
  await expect(fact(page, 'Given Back')).toHaveText('20,000g');
  expect(asked.filter(({ path }) => path.endsWith('/refund/confirm'))).toHaveLength(1);
});

test('a seat that was cancelled says it once too, with the reason', async ({ page }) => {
  const seat = {
    run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Abyss', start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until, sales_close_at: RUN.sales_close_at, seat: 'VIP',
    description: null, item: null, item_description: null, leader: 'Ana', leader_character: null, can_cancel: false, can_say_absent: false, is_absent: false, can_pay: false, hold: false, no_seat_left: null,
  };
  await lookup(page, { status: 'cancelled', seat }, { [`/orders/${ORDER.id}/history`]: [{ ...CANCELLED, reason: 'No seat was left in RUN-12' }] });

  await expect(page.getByText('Reason: No seat was left in RUN-12')).toBeVisible();
  await expect(page.getByRole('main').getByText(/cancelled/i)).toHaveCount(1);
});

test('the button to pay and its question are the ones of Discord', async ({ page }) => {
  const { asked } = await lookup(page, {}, { [`/orders/${ORDER.id}/submit-payment`]: { ...ORDER, payment_submitted_at: '2026-12-30T10:00:00' } });
  await expect(page.getByText('Press I Sent the Gold below. A screenshot is optional')).toBeVisible();

  await pay(page).click();

  await expect(page.getByRole('alertdialog')).toHaveText('Have you made the trade for order WOW-0100 in the game? Say it only if you did.Not YetYes, I Sent It');
  expect(asked.filter(({ path }) => path.endsWith('/submit-payment'))).toEqual([]);
  await page.getByRole('button', { name: 'Yes, I Sent It' }).click();
  await expect(page.getByText(/sent the gold\. An admin is checking it\.$/)).toBeVisible();
});

test('the notes are what its customer wrote, without who booked it', async ({ page }) => {
  await lookup(page, { notes: '[Booked by advertiser: Bruno]\nAfter 08:00 PM' });
  await expect(page.getByRole('heading', { name: 'Notes' }).locator('xpath=following-sibling::p')).toHaveText('After 08:00 PM');

  await lookup(page, { notes: '[Booked by an admin]\n' });
  await expect(page.getByRole('heading', { name: 'Order Details' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Notes' })).toHaveCount(0);
});

test('what the balance paid of an order is on its page', async ({ page }) => {
  await lookup(page, { total_gold: 145000, affiliate_balance_used: 40000, loyalty_balance_used: 5000, loyalty_discount_gold: 10000, loyalty_discount_percentage: 5, loyalty_tier_at_creation: 'silver', loyalty_discount_display: 'VIP of the guild discount (5%)' });

  await expect(fact(page, 'Affiliate balance')).toHaveText('−40,000g');
  await expect(fact(page, 'Milestone balance')).toHaveText('−5,000g');
  await expect(fact(page, 'VIP of the guild discount (5%)')).toHaveText('−10,000g');  // the name that the tier has now
  // Before the Total, which has all of it taken off already
  expect((await page.getByRole('main').getByRole('term').allTextContents()).filter((name) => /discount|balance|Total/.test(name))).toEqual(['VIP of the guild discount (5%)', 'Affiliate balance', 'Milestone balance', 'Total']);
  await expect(page.getByText(/tier discount|Loyalty Discount/)).toHaveCount(0);
});

const SILVER = { loyalty_discount_gold: 3_600, loyalty_discount_percentage: 3, loyalty_discount_display: 'Silver discount (3%)' };
const IN_A_RUN = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Abyss', start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until, sales_close_at: RUN.sales_close_at, seat: 'VIP',
  description: '', item: null, item_description: null, leader: 'Ana', leader_character: null, can_cancel: false, can_say_absent: false, is_absent: false, can_pay: false, hold: false, no_seat_left: null, returned: 0, return_why: '',
};
const RUN_IS_OVER = { ...IN_A_RUN, run_status: 'completed', bosses_killed: 6, bosses_total: 8, item_result: null, returned: 20_000, return_why: '2 of 8 bosses were left' };
for (const [what, more, says] of [
  ['a service with a discount and a balance', { ...SILVER, total_gold: 115_900, loyalty_balance_used: 500 }, 'Service 120,000g|Silver discount (3%) −3,600g|Milestone balance −500g|Total 115,900g'],
  ['a service with only a balance', { total_gold: 80_000, affiliate_balance_used: 40_000 }, 'Service 120,000g|Affiliate balance −40,000g|Total 80,000g'],
  ['one whose price an admin wrote later', { ...SILVER, total_gold: 100_000, loyalty_balance_used: 500 }, 'Service 104,100g|Silver discount −3,600g|Milestone balance −500g|Total 100,000g'],  // it is not 3% of that
  ['a bundle', { ...SILVER, total_gold: 116_400, bundle_id: 'bundle-1', service_name: '[BUNDLE] Weekly Pack' }, 'Bundle 120,000g|Silver discount (3%) −3,600g|Total 116,400g'],
  ['a seat', { ...SILVER, total_gold: 116_400, seat: IN_A_RUN }, 'Seat 120,000g|Silver discount (3%) −3,600g|Total 116,400g'],
  ['a seat with its item', { ...SILVER, total_gold: 116_400, seat: { ...IN_A_RUN, item: 'Voidheart' } }, 'Seat and item 120,000g|Silver discount (3%) −3,600g|Total 116,400g'],
  ['a seat that gave back a part of what it cost', { ...SILVER, ...PAID, status: 'completed', gold_paid: 96_400, total_gold: 96_400, seat: RUN_IS_OVER }, 'Seat 120,000g|Silver discount (3%) −3,600g|Given back −20,000g|Total 96,400g'],
  ['a seat whose gold is still on its way back', { ...SILVER, ...PAID, status: 'completed', gold_paid: 116_400, total_gold: 96_400, seat: RUN_IS_OVER, refund: { status: 'pending', amount: 20_000, sent_at: null, expires_at: null, confirmed_at: null } },
    'Seat 120,000g|Silver discount (3%) −3,600g|Given back −20,000g|Total 96,400g'],
  ['a seat that gave a part back twice, and the second one is on its way', { ...SILVER, ...PAID, status: 'completed', gold_paid: 96_400, total_gold: 86_400, given_back: 20_000, seat: { ...RUN_IS_OVER, returned: 30_000 }, refund: { status: 'pending', amount: 10_000, sent_at: null, expires_at: null, confirmed_at: null } },
    'Seat 120,000g|Silver discount (3%) −3,600g|Given back −30,000g|Total 86,400g'],
  // 100,000g of gold, 200,000g of milestone balance and 50,000g of the 100,000g of affiliate balance: the API takes them off what it used
  ['a seat that gave back balance too', { ...PAID, status: 'completed', gold_paid: 100_000, total_gold: 0, paid_with_balance: true, affiliate_balance_used: 50_000, loyalty_balance_used: 0, seat: { ...RUN_IS_OVER, returned: 350_000 }, refund: { status: 'pending', amount: 100_000, sent_at: null, expires_at: null, confirmed_at: null } },
    'Seat 400,000g|Affiliate balance −50,000g|Given back −350,000g|Total Paid with balance'],
  ['one that a balance paid whole', { ...SILVER, ...PAID, gold_paid: 0, total_gold: 0, paid_with_balance: true, loyalty_balance_used: 116_400 }, 'Service 120,000g|Silver discount (3%) −3,600g|Milestone balance −116,400g|Total Paid with balance'],
  ['one that was cancelled', { ...SILVER, status: 'cancelled', total_gold: 115_900, loyalty_balance_used: 500 }, 'Service 120,000g|Silver discount (3%) −3,600g|Milestone balance −500gBack in your account|Total 115,900g'],
  ['one that nothing came off', { total_gold: 120_000 }, 'Total 120,000g'],
  ['a seat that nothing came off, and that gave a part back', { ...PAID, status: 'completed', total_gold: 100_000, seat: RUN_IS_OVER }, 'Total 100,000g'],
] as const) {
  test(`the sum of an order says what it starts from, and adds up to its Total: ${what}`, async ({ page }) => {
    await lookup(page, more);
    await expect(fact(page, 'Total')).toBeVisible();

    const lines = await page.getByRole('heading', { name: 'Order Details' }).locator('xpath=following-sibling::dl/div').evaluateAll((all) => all.map((one) => [...one.children].map((part) => part.textContent)));
    const sum = lines.slice(0, lines.findIndex(([name]) => name === 'Total') + 1).filter(([name]) => name !== 'Booster' && name !== 'Payment Code');
    expect(sum.map((line) => line.join(' ')).join('|')).toBe(says);
    const gold = sum.map(([, value]) => Number(/^−?[\d,]+(?=g)/.exec(value!)?.[0].replace('−', '-').replace(/,/g, '') ?? 0)), total = gold.pop();
    if (gold.length) expect(gold.reduce((all, one) => all + one)).toBe(total);
    await expect(page.getByText('Given Back', { exact: true })).toHaveCount(0);  // it is said once
  });
}

for (const width of [390, 768, 1366]) {
  test(`the longest name of a tier goes to the next line, and the gold that comes off stays whole, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const name = `${'Ñandúàéîõü of the guild of the north '.repeat(2).slice(0, 50).trim()} discount (12.5%)`;
    await lookup(page, { loyalty_discount_gold: 1_250_000, loyalty_discount_display: name });

    const gold = fact(page, name);
    await expect(gold).toHaveText('−1,250,000g');
    expect((await gold.boundingBox())!.height).toBeLessThan(30);  // one line
    expect(await gold.evaluate((one) => one.scrollWidth <= one.clientWidth && one.getBoundingClientRect().right <= one.closest('dl')!.getBoundingClientRect().right + 1)).toBe(true);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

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

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`the three lists of facts have one size, with the value at the right, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const seat = {
      run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Abyss', start_at: RUN.start_at, estimated_minutes: 60, cancel_until: RUN.cancel_until, sales_close_at: RUN.sales_close_at, seat: 'VIP',
      description: null, item: null, item_description: null, leader: 'Ana', leader_character: null, can_cancel: true, can_say_absent: false, is_absent: false, can_pay: true, hold: false, no_seat_left: null,
    };
    await lookup(page, { ...PAID, seat, character_class: 'mage' });
    const lists = page.getByRole('main').locator('dl');
    await expect(lists).toHaveCount(3);

    const looks = await lists.evaluateAll((all) => all.map((list) => [...list.children].map((line) => {
      const [name, says] = [...line.children].map((one) => ({ size: getComputedStyle(one).fontSize, box: one.getBoundingClientRect() }));
      return { sizes: `${name.size} ${says.size}`, isBeside: says.box.top < name.box.bottom, toTheEdge: Math.round(list.getBoundingClientRect().right - says.box.right) };
    })));
    expect(new Set(looks.flat().map(({ sizes }) => sizes)).size).toBe(1);
    expect(looks.flat().filter(({ isBeside, toTheEdge }) => !isBeside || toTheEdge > 1)).toEqual([]);
    await expect(fact(page, 'Lasts')).toHaveText('~1h');
    await expect(page.getByText(/Lasts about/)).toHaveCount(0);
  });
}

test('the refund says what it is, who sends it and what to do, as the payouts', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const box = page.getByRole('region', { name: 'Order refund' });
  const refund = { status: 'awaiting_confirmation', amount: 12_345_678, sent_at: '2026-12-27T10:00:00', expires_at: '2126-12-28T10:00:00', confirmed_at: null };
  await lookup(page, { status: 'cancelled', gold_paid: 12_345_678, refund });
  await expect(box.getByRole('heading', { name: 'Refund', exact: true })).toBeVisible();
  // Its gold is at the other end of the line of its title, also with a long state
  const [title, gold] = [box.getByRole('heading', { name: 'Refund', exact: true }), box.getByText('12,345,678g', { exact: true })].map((what) => what.boundingBox());
  expect((await gold)!.y).toBeLessThan((await title)!.y + (await title)!.height);
  await expect(box.getByLabel(/^Refund Code/)).toHaveClass(/\binput\b/);
  await expect(box.getByRole('button')).toHaveText(['Confirm Refund']);

  await lookup(page, { status: 'cancelled', gold_paid: 80_000, refund: { ...refund, status: 'expired', expires_at: '2026-12-28T10:00:00' } });
  await expect(box).toContainText('Its gold was sent. Ask an admin for a new code.');
  await lookup(page, { status: 'cancelled', gold_paid: 80_000, refund: { ...refund, status: 'pending', sent_at: null, expires_at: null } });
  await expect(box).toContainText('An admin gives this gold back in the game, and then a code confirms it.');
  await expect(box.getByText(/administrator|in-game|receipt/)).toHaveCount(0);
});
