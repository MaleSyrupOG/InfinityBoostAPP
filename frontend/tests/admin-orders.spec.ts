import { readFileSync, readdirSync } from 'node:fs';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { stateOf } from '../src/utils/status';
import { ADMIN, LONG, dispute, manyOfEach, nothingYet, order } from './panel-lists-data';
import { SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

declare const Buffer: { from(text: string): any };

/** The orders as the admins see and change them: the page of one with its buttons, its forms and its questions, the lists, the disputes, the time
 *  limits and Command Center. One look and one name for each thing. The API is mocked. */

const BOSS = { ...ADMIN, is_owner: true };
const ONE = order(1), PAGE = `/admin/orders/${ONE.id}`;
const main = (page: Page) => page.getByRole('main');
const form = (page: Page) => page.locator('#order-form');
const button = (page: Page, name: string) => main(page).getByRole('button', { name, exact: true }).first();  // a form has one with its name
const rows = (page: Page) => main(page).locator('tbody').getByRole('row');
/** What something is worth, next to its name. */
const fact = (where: Page | Locator, name: string) => where.getByText(name, { exact: true }).locator('xpath=following-sibling::*[1]');
const go = (page: Page, path: string, more: object = {}, user: object = BOSS) => open(page, path, { user, answers: { ...manyOfEach().answers, ...more } });
const place = (name: string, more: object = {}) => ({
  id: `place-${name}`, booster_id: `b-${name}`, role: 'lead', plays: null, status: 'active', payment_status: 'unpaid', payout_amount: 32500, booster_discord_username: name, booster_discord_avatar: null, ...more,
});
const DOING = { status: 'in_progress', current_step: 'preparing', booster_id: 'b-Bea', booster_discord_username: 'Bea', order_boosters: [place('Bea')] };
const PAYS = { status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T18:30:00' };
const seat = (more: object = {}) => ({
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Raid', start_at: '2126-12-30T20:00:00', cancel_until: '2126-12-29T20:00:00', seat: 'VIP', item: null, returned: 0, return_why: '', ...more,
});
/** The page of the first order, and the list with it alone. */
const answersOf = (one: ReturnType<typeof order>) => ({
  'GET /orders/': { orders: [one], total: 1, page: 1, page_size: 25 }, [`/orders/${one.id}`]: one, [`/orders/${one.id}/history`]: [], [`/orders/${one.id}/screenshots`]: [],
});
const onPage = (page: Page, values: object, more: object = {}, user?: object) => go(page, PAGE, { ...answersOf(order(1, values)), ...more }, user);
const inPanel = async (page: Page, values: object) => {
  await go(page, '/admin/orders', answersOf(order(1, values)));
  await rows(page).filter({ hasText: 'WOW-0001' }).click();
  return page.getByRole('dialog', { name: 'Order WOW-0001' });
};
/** A state is drawn as the table of the states says, and by nobody else. */
async function isBadge(what: Locator, kind: Parameters<typeof stateOf>[0], state: string) {
  const { label, className } = stateOf(kind, state);
  await expect(what.getByText(label, { exact: true })).toHaveClass(new RegExp(className.replace(/[/]/g, '.')));
}
/** The number of an order with what goes next to it. */
const heading = (page: Page) => main(page).getByRole('heading', { level: 1 }).locator('xpath=..');
const nothingOver = async (page: Page) => {
  expect(await fitsTheScreen(page)).toBe(true);
  expect(await main(page).evaluate((one) => one.scrollWidth <= one.clientWidth)).toBe(true);
};

// ----------------------------------------------------------------------------------------------- how it is laid out

for (const [what, values, columns] of [
  ['that was cancelled before anybody had it', { status: 'cancelled', gold_paid: 0 }, 2], ['that waits for its payment', { status: 'pending', gold_paid: 0 }, 2],
  ['that was cancelled with its booster', { ...DOING, status: 'cancelled' }, 3], ['that its booster does', DOING, 3],
] as const) {
  test(`the cards of an order ${what} are as tall as what they say, and fill the width`, async ({ page }) => {
    for (const width of [1024, 1366, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await onPage(page, values);
      const grid = main(page).getByRole('heading', { name: 'Progress', exact: true }).locator('xpath=ancestor::div[contains(@class, "grid-cols-1")][1]');
      await expect(grid.getByRole('heading', { name: 'Financials' })).toBeVisible();
      const { left, right, cards } = await grid.evaluate((one) => {
        const { left, right } = one.getBoundingClientRect();
        return { left, right, cards: [...one.querySelectorAll('.card')].map((card) => {
          const box = card.getBoundingClientRect(), last = card.lastElementChild!.getBoundingClientRect();
          return { left: Math.round(box.left), right: Math.round(box.right), empty: Math.round(box.bottom - last.bottom) };
        }) };
      });

      for (const { empty } of cards) expect(empty).toBeLessThanOrEqual(25);  // the room around what it says
      expect(new Set(cards.map((card) => card.left)).size).toBe(columns);
      expect([Math.min(...cards.map((card) => card.left)), Math.max(...cards.map((card) => card.right))]).toEqual([Math.round(left), Math.round(right)]);
      await nothingOver(page);
    }
  });
}

// ----------------------------------------------------------------------------------------------- what an order says

const GAVE_BACK = { status: 'completed', total_gold: 90000, gold_paid: 60000, refund: { status: 'refunded', amount: 30000, sent_at: null, expires_at: null, confirmed_at: null } };

test('only an order that waits for its payment says what remains', async ({ page }) => {
  await onPage(page, GAVE_BACK);
  await expect(fact(main(page), 'Net Gold Paid')).toHaveText('60,000g');
  await expect(main(page).getByText('Remaining')).toHaveCount(0);  // 30,000g went back: nobody owes them
  await isBadge(heading(page), 'refund', 'partly_refunded');  // and why the net is less than the total
  const panel = await inPanel(page, GAVE_BACK);
  await expect(fact(panel, 'Total')).toHaveText('90,000g');
  await expect(panel.getByText('Remaining')).toHaveCount(0);

  await onPage(page, { status: 'pending', gold_paid: 20000 });
  await expect(fact(main(page), 'Remaining')).toHaveText('30,000g');
  await expect(fact(await inPanel(page, { status: 'pending', gold_paid: 20000 }), 'Remaining')).toHaveText('30,000g');
});

/** The lines of the gold of an order, each one with its name, on its page and in the panel of All Orders. */
const linesOf = (where: Page | Locator, heading: string) => where.getByRole('heading', { name: heading, exact: true }).locator('xpath=following::*[contains(@class, "space-y-3")][1]/div')
  .evaluateAll((all) => all.map((one) => [...one.children].map((part) => part.textContent).join(' ')));

for (const [what, more, says] of [
  ['a service', { service_id: 's-1' }, ['Service 50,000g', 'VIP of the guild Discount (3%) −1,500g', 'Affiliate Balance −3,000g', 'Milestone Balance −500g', 'Total 45,000g']],
  ['a seat that gave back a part of it', { status: 'completed', seat: seat({ item: 'Voidheart', run_status: 'completed', returned: 10_000, return_why: '2 of 8 bosses were left' }) },
    ['Seat and Item 60,000g', 'VIP of the guild Discount (3%) −1,500g', 'Affiliate Balance −3,000g', 'Milestone Balance −500g', 'Given Back −10,000g', 'Total 45,000g']],
  ['an order that was cancelled', { status: 'cancelled' },
    ['Service 50,000g', 'VIP of the guild Discount (3%) −1,500g', 'Affiliate Balance −3,000gGiven back', 'Milestone Balance −500gGiven back', 'Total 45,000g']],
] as const) {
  test(`an admin reads what the Total of an order starts from, as its customer does: ${what}`, async ({ page }) => {
    const sold = { total_gold: 45_000, gold_paid: 45_000, loyalty_discount_gold: 1_500, loyalty_discount_display: 'VIP of the guild discount (3%)', affiliate_balance_used: 3_000, loyalty_balance_used: 500, ...more };
    await onPage(page, sold);
    await expect(main(page).getByRole('heading', { name: 'Financials' })).toBeVisible();
    await expect(main(page).getByText(/^(Goes|Went) Back$/)).toHaveCount(0);  // Order Details calls it Given Back, with its reason
    expect((await linesOf(main(page), 'Financials')).slice(0, says.length)).toEqual(says);

    const panel = await inPanel(page, sold);
    await expect(panel.getByRole('heading', { name: 'Gold', exact: true })).toBeVisible();
    expect((await linesOf(panel, 'Gold')).slice(0, says.length)).toEqual(says);
  });
}

test('the longest name of a tier goes to the next line there too, and its gold stays whole', async ({ page }) => {
  const sold = { ...DOING, loyalty_discount_gold: 125_000_000, loyalty_discount_display: `${'Ñ'.repeat(50)} discount (12.5%)` };
  const fits = async (where: Page | Locator) => {
    const gold = where.getByText('−125,000,000g', { exact: true });
    for (const width of [1366, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await expect(gold).toBeVisible();
      const { y, height } = (await gold.boundingBox())!;
      expect(height).toBeLessThan(25);  // one line
      expect(y - (await where.getByText(sold.loyalty_discount_display.replace(' discount', ' Discount'), { exact: true }).boundingBox())!.y).toBeLessThan(5);  // the first one of its name
      expect(await gold.evaluate((one) => one.getBoundingClientRect().right <= one.parentElement!.getBoundingClientRect().right + 1)).toBe(true);
      expect(await fitsTheScreen(page)).toBe(true);
    }
  };
  await onPage(page, sold);
  await fits(main(page));
  await page.setViewportSize({ width: 1366, height: 900 });
  await fits(await inPanel(page, sold));
});

test('what its advertiser has still to hand over is red once it is late, on the page of an order and in the panel', async ({ page }) => {
  for (const [is_late, colour] of [[false, /text-wow-gold/], [true, /text-red-400/]] as const) {
    const held = { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: { ...GOLD, is_late } };
    await onPage(page, held);
    await expect(fact(main(page), 'Left to Hand Over')).toHaveClass(colour);
    // The list has the short of it, as the API gives it there
    const { state, left, kept, is_cancelled } = GOLD;
    await expect(fact(await inPanel(page, { ...held, hand_over: { state, left, kept, is_cancelled, before: null, is_late } }), 'Left to Hand Over')).toHaveClass(colour);
  }
});

test('the page of an order says next to its number what its row says', async ({ page }) => {
  await onPage(page, PAYS);
  await isBadge(heading(page), 'to_check', 'payment');
  await onPage(page, { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: { state: 'handed_over', left: 40000, kept: 0 } });
  await isBadge(heading(page), 'to_check', 'hand_over');
  await onPage(page, { status: 'pending', gold_paid: 0 });
  await expect(heading(page)).toHaveText('WOW-0001Pending');
});

test('the heading of an order is its number, and what goes next to it is no part of it', async ({ page }) => {
  await onPage(page, { ...DOING, current_step: null });

  await expect(main(page).getByRole('heading', { level: 1 })).toHaveText('WOW-0001');
  await expect(main(page).getByRole('heading', { level: 1 })).toHaveCSS('font-family', /Cinzel/);
  const back = main(page).getByRole('link', { name: '← All Orders' });
  await expect(back).toHaveAttribute('href', '/admin/orders');
  expect((await back.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  // The same moment has the same name at the top and in Progress, and it is the one of the staff
  await expect(page.getByRole('status', { name: 'Current stage' })).toContainText('Waiting to Start');
  await expect(main(page).getByRole('list').first().getByRole('listitem')).toHaveText(['Done: Pending', 'Done: Confirmed', 'Waiting to Start', 'Preparing', 'Boosting', 'Final Stage', 'Wrapping Up', 'Waiting for Completion', 'Completed']);
});

test('a seat has the steps of its run, with the names of the staff', async ({ page }) => {
  await onPage(page, { status: 'confirmed', seat: seat({ returned: 5000, return_why: 'One boss is missing' }) });

  await expect(main(page).getByRole('list').first().getByRole('listitem')).toHaveText(['Done: Pending', 'Confirmed', 'In Progress', 'Completed']);
  await expect(fact(main(page), 'Given Back')).toHaveText('5,000g. One boss is missing');
  await expect(main(page).getByText('Cancel With a Refund Until', { exact: true })).toBeVisible();
});

test('each fact of an order has a name with capitals, and nothing is said twice', async ({ page }) => {
  for (const values of [
    { ...PAYS, scheduled_for: '2026-12-30T10:00:00', payment_rejection_reason: 'It was less', notes: 'Hi', collected_by: { name: 'Bruno', has: 0, until: '2026-12-27T10:00:00' } },
    { status: 'confirmed', seat: seat() },
  ]) {
    await onPage(page, values);
    await expect(fact(main(page), 'Region and Faction')).toHaveText('EU Alliance');
    await expect(fact(main(page), 'Payment Code')).toHaveText('PAY-ABC123XY');
    await expect(fact(main(page), 'Total')).toHaveText('50,000g');
    const names = await main(page).locator('.justify-between > span.text-gray-400').allTextContents();
    expect(names.length).toBeGreaterThan(8);
    expect(names.filter((name) => name.split(' ').some((word, n) => /^[a-z]/.test(word) && (n === 0 || !['and', 'a', 'to', 'by'].includes(word))))).toEqual([]);
    await expect(main(page).getByText(/PAY-ABC123XY/)).toHaveCount(1);  // it was at the end of the page again
    await expect(main(page).getByText(/ALLIANCE|Verification/)).toHaveCount(0);
  }
});

test('an admin reads who booked an order, over what its customer wrote', async ({ page }) => {
  // No other page says it: a booster and the customer only read what was written for them (booster-panel.spec.ts, order-page.spec.ts)
  await onPage(page, { ...DOING, notes: '[Booked by advertiser: Bruno]\nAfter 08:00 PM' });
  await expect(fact(main(page), 'Notes')).toHaveText('[Booked by advertiser: Bruno] After 08:00 PM');
});

test('who records the gold is said with the name of the permission', async ({ page }) => {
  const gold = { state: 'handed_over', left: 40000, kept: 0, price: 50000, keep: 10000, commission: 10000, arrived: 0, is_late: false, to: null, customer: 'Zoë' };
  await onPage(page, { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: gold }, {}, { ...ADMIN, admin_permissions: ['MANAGE_ORDERS'] });

  await expect(page.getByText('An admin with Manage Payments records this gold. The owner of the website can give you “Manage Payments” in Users.')).toBeVisible();
});

// ------------------------------------------------------------------------------------------------- its buttons

const NEXT: [string, object, string | null, string[]][] = [
  ['has a payment to check', PAYS, 'Confirm Payment', ['Reject Payment', 'Cancel Order']], ['waits for its payment', { status: 'pending', gold_paid: 0 }, 'Record Payment', ['Cancel Order']],
  ['is paid', { status: 'confirmed' }, 'Assign Booster', ['Cancel Order']],
  // The roll ends by itself. To assign somebody throws away what was rolled
  ['has its roll open', { status: 'rolling' }, null, ['Cancel Order']], ['is being done', DOING, 'Advance to: Boosting', ['Cancel Order']],
  ['is at its last stage', { ...DOING, current_step: 'waiting_completion' }, 'Complete', ['Cancel Order']], ['is a seat that is played', { status: 'in_progress', seat: seat() }, null, []],
  ['is done', { status: 'completed' }, null, []],
];
for (const [name, values, next, serious] of NEXT) {
  test(`the main button of an order is its next step, and what is serious looks like it: one that ${name}`, async ({ page }) => {
    await onPage(page, values);
    await expect(button(page, 'Change Status')).toBeVisible();

    await expect(main(page).locator('button.btn-primary')).toHaveText(next ? [next] : []);
    expect((await main(page).locator('button.btn-danger').allTextContents()).sort()).toEqual([...serious].sort());
    await expect(button(page, 'Change Status')).toHaveClass(/btn-secondary/);
  });
}

test('Change Status and Partly Done say what they are for, and the question says from what to what', async ({ page }) => {
  const { asked } = await onPage(page, DOING, { [`POST /admin/orders/${ONE.id}/override-status`]: {} });
  await button(page, 'Partly Done').click();
  await expect(form(page)).toContainText('Use it when only a part of the order was done: it can end as it is, go to another booster or go on.');
  await expect(form(page).getByRole('radio')).toHaveCount(3);
  await expect(form(page).getByRole('radio', { name: 'Let It Go On' })).toBeChecked();

  await button(page, 'Change Status').click();
  await expect(form(page)).toContainText('It changes the status without the usual checks. The reason goes to the Audit Log.');
  await expect(form(page)).toContainText('Still missing: New Status, Reason');
  await form(page).getByLabel('New Status').selectOption('Completed');
  await form(page).getByLabel('Reason').fill('It is done');
  await expect(form(page)).not.toContainText('Still missing');
  await form(page).getByRole('button', { name: 'Change Status' }).click();
  const question = page.getByRole('alertdialog', { name: 'Change Status' });
  await expect(question).toContainText('WOW-0001 goes from In Progress to Completed, without the usual checks. Whoever boosted it is owed their gold from now, and the customer is told.');
  await question.getByRole('button', { name: 'Change Status' }).click();

  await expect(page.getByText('Status changed to Completed')).toBeVisible();
  expect(asked.find(({ path }) => path.endsWith('/override-status'))!.body).toMatchObject({ status: 'completed', reason: 'It is done' });
});

// --------------------------------------------------------------------------------------------------- its forms

/** Who gave the gold changes the form, and what it asks for has the same names in the three. */
const GOLD = { state: 'to_hand_over', left: 40000, kept: 0, price: 50000, keep: 10000, commission: 10000, arrived: 0, is_late: false, is_cancelled: false, to: null, customer: 'Zoë', code: 'PAY-ABC123XY' };
const NOBODY = ['Character that received it', 'Its realm', 'Payment Code'];
for (const [name, values, missing] of [
  ['of its customer', { status: 'pending', gold_paid: 0 }, NOBODY],
  ['that its advertiser collects', { status: 'pending', gold_paid: 0, advertiser_id: 'a-1', collected_by: { name: LONG, has: 0 }, hand_over: GOLD }, ['Who gave you this gold', 'Gold that arrived', ...NOBODY]],
  ['that is cancelled', { status: 'cancelled', gold_paid: 0 }, ['Gold that arrived', ...NOBODY]],
] as const) {
  test(`a payment is recorded with the same names and the same button in an order ${name}`, async ({ page }) => {
    await page.setViewportSize(SCREENS['a phone']);
    await onPage(page, values);
    await button(page, 'Record Payment').click();
    const record = main(page).getByRole('form', { name: 'Record Payment' });

    for (const field of ['Gold that arrived', 'Character that received it', 'Its realm', 'Payment Code that came with the gold']) await expect(record.getByLabel(field)).toBeVisible();
    await expect(record.getByRole('group', { name: 'Whose gold it is' })).toContainText('Payment CodePAY-ABC123XY');
    await expect(record).toContainText('Payment Code');
    await expect(record.getByRole('button')).toHaveText(['Cancel', 'Record Payment']);
    await expect(record.getByRole('button', { name: 'Record Payment' })).toHaveClass(/btn-primary/);
    await nothingOver(page);

    // Each box that is empty is said, until none is
    const left: string[] = [...missing];
    const says = async () => {
      if (left.length) await expect(record.getByText(/^Still missing/)).toHaveText(`Still missing: ${left.join(', ')}`);
      else await expect(record.getByText(/^Still missing/)).toHaveCount(0);
      await expect(record.getByRole('button', { name: 'Record Payment' })).toBeEnabled({ enabled: !left.length });
    };
    await says();
    for (const box of missing) {
      if (box === 'Who gave you this gold') await record.getByRole('radio', { name: 'Zoë, its customer' }).check();
      else await record.getByLabel(box === 'Payment Code' ? 'Payment Code that came with the gold' : box).fill(box === 'Gold that arrived' ? '40000' : 'Bank');
      left.shift();
      await says();
    }
    await record.getByRole('button', { name: 'Cancel' }).click();
    await expect(record).toHaveCount(0);
  });
}

test('another price says what it changes', async ({ page }) => {
  await onPage(page, { status: 'pending', gold_paid: 0 });
  await button(page, 'Record Payment').click();

  await expect(form(page).getByLabel('Total (optional)')).toHaveAccessibleDescription('Change it if the final price is another one: what the boosters earn changes too.');
});

test('a payment of an order without a service waits for its boosters and their roles too', async ({ page }) => {
  await onPage(page, { status: 'pending', gold_paid: 0, service_id: null, service_name: null });
  await button(page, 'Record Payment').click();
  const left = form(page).getByText(/^Still missing/);

  await form(page).getByLabel('Boosters Needed').fill('');
  await expect(left).toHaveText('Still missing: Character that received it, Its realm, Payment Code, Boosters Needed');
  await form(page).getByLabel('Boosters Needed').fill('3');
  await form(page).getByRole('button', { name: 'Add Tank' }).click();
  await expect(left).toHaveText('Still missing: Character that received it, Its realm, Payment Code, Roles');
  await form(page).getByRole('button', { name: 'Remove Tank' }).click();
  await expect(left).toHaveText('Still missing: Character that received it, Its realm, Payment Code');
});

test('Partly Done asks before it ends an order, as Complete does', async ({ page }) => {
  const { asked } = await onPage(page, DOING, { [`POST /admin/orders/${ONE.id}/review-partial-completion`]: {} });
  const sent = () => asked.filter(({ path }) => path.endsWith('/review-partial-completion')).map(({ body }) => body.decision);
  await button(page, 'Partly Done').click();
  await form(page).getByLabel('Reason').fill('The customer has enough');
  await form(page).getByRole('radio', { name: 'Mark as Complete' }).check();
  await form(page).getByRole('button', { name: 'Save' }).click();

  const question = page.getByRole('alertdialog', { name: 'Complete Order' });
  await expect(question).toContainText('Whoever boosted WOW-0001 is owed their gold from now.');
  expect(sent()).toEqual([]);
  await question.getByRole('button', { name: 'Cancel' }).click();
  await expect(form(page).getByLabel('Reason')).toHaveValue('The customer has enough');
  await form(page).getByRole('button', { name: 'Save' }).click();
  await question.getByRole('button', { name: 'Complete Order' }).click();
  await expect(page.getByText('Order completed')).toBeVisible();
  await expect(question).toHaveCount(0);
  expect(sent()).toEqual(['complete']);

  await button(page, 'Partly Done').click();  // what changes nothing does not ask
  await form(page).getByLabel('Reason').fill('She goes on');
  await form(page).getByRole('button', { name: 'Save' }).click();
  await expect(page.getByText('The order goes on')).toBeVisible();
  expect(sent()).toEqual(['complete', 'continue']);
});

for (const [name, opener, values, saves] of [
  ['Reject Payment', 'Reject Payment', PAYS, 'Reject Payment'], ['Change Status', 'Change Status', { status: 'confirmed' }, 'Change Status'], ['Change Boosters Needed', 'Change Boosters Needed', { status: 'confirmed' }, 'Save'],
  ['Partly Done', 'Partly Done', DOING, 'Save'], ['Reassign Booster', 'Reassign Booster', DOING, 'Reassign Booster'], ['Open a Dispute', 'Open a Dispute', DOING, 'Open Dispute'],
] as const) {
  test(`the form of ${name} has one Cancel, next to the button that sends, and each box has its name`, async ({ page }) => {
    await onPage(page, values);
    await button(page, opener).click();

    await expect(form(page).getByRole('heading', { level: 2 })).toHaveText(name);
    await expect(form(page).locator('button.btn-secondary, button.btn-primary, button.btn-danger')).toHaveText(['Cancel', saves]);
    await expect(form(page).getByRole('button', { name: 'Cancel' })).toHaveCount(1);
    for (const one of await form(page).locator('input, select, textarea').all()) await expect(one).toHaveAccessibleName(/\w/);
    await form(page).getByRole('button', { name: 'Cancel' }).click();
    await expect(form(page)).toHaveCount(0);
  });
}

const recommended = (n: number, name: string, more: object = {}) => ({
  booster_id: `b-${n}`, booster_name: name, booster_avatar: null, score: 90 - n, points: { specialty: 35 }, unknown: [], rating: 4.8, total_orders: 3, current_orders: 2, max_concurrent: 3, has_specialty: false,
  at_capacity: false, below_min_rating: false, is_eligible: true, flags: { top_choice: n === 1, capacity_warning: false }, ...more,
});
const RECOMMENDED = `/operations/booster-recommendations/${ONE.id}`;
const three = { order_id: ONE.id, order_number: 'WOW-0001', service_name: 'Mythic+ 10', service_category: 'MYTHIC_PLUS', total_available: 3, recommendations: [
  recommended(1, 'Ana', { has_specialty: true }), recommended(2, LONG, { rating: null }), recommended(3, 'Dan', { rating: 2.1, below_min_rating: true, is_eligible: false }),
] };

test('the recommended boosters say what each number and each mark is', async ({ page }) => {
  await onPage(page, { status: 'confirmed' }, { [RECOMMENDED]: three });
  await button(page, 'Assign Booster').click();
  const list = form(page).getByRole('list', { name: 'Recommended boosters' }).getByRole('listitem');

  await expect(form(page)).toContainText('3 boosters available');
  await expect(list.nth(0)).toContainText('2 of 3 orders');
  await expect(list.nth(0)).toContainText('Boosts this');
  await expect(list.nth(1)).toContainText('Rating: —');
  await expect(list.nth(2)).toContainText('Rating too low');
  await expect(form(page).getByRole('button', { name: 'Cancel' })).toHaveCount(1);

  await page.route((url) => url.pathname.endsWith('/assign'), () => new Promise(() => {}));
  await list.nth(1).getByRole('button', { name: 'Assign' }).click();
  await expect(list.nth(1).getByRole('button')).toHaveText('Assigning...');
  await expect(list.nth(0).getByRole('button')).toHaveText('Assign');  // only the one that was pressed
  await expect(list.nth(0).getByRole('button')).toBeDisabled();
});

test('recommended boosters that cannot be read are not an empty form', async ({ page }) => {
  let fails = true;
  await onPage(page, { status: 'confirmed' }, { [RECOMMENDED]: () => (fails ? { status: 500, json: {} } : { json: three }) });
  await button(page, 'Assign Booster').click();
  await expect(form(page).getByRole('alert')).toContainText("We couldn't load the recommended boosters.", { timeout: 15_000 });
  fails = false;
  await form(page).getByRole('button', { name: 'Try again' }).click();

  await expect(form(page).getByRole('list', { name: 'Recommended boosters' }).getByRole('listitem')).toHaveCount(3);
});

test('the menu of Reassign Booster has every booster, and says who takes orders now', async ({ page }) => {
  const booster = (id: string, discord_username: string, is_available: boolean, is_banned = false) => ({ id, discord_username, discord_id: '1', discord_avatar: null, roles: ['booster'], is_available, is_banned, said_specialties: [] });
  await onPage(page, DOING, { '/admin/boosters': [booster('b-1', 'Ana', true), booster('b-Bea', 'Bea', true), booster('b-2', LONG, false), booster('b-3', 'Cid', true, true)] });
  await button(page, 'Reassign Booster').click();

  await expect(form(page).getByLabel('New Booster').getByRole('option')).toHaveText(['Choose the booster', 'Ana · Available', `${LONG} · Unavailable`, 'Cid · Banned']);
  await expect(form(page)).toContainText('Still missing: New Booster, Reason');
});

test('Create Order has one style of name, the menus of the design and what it still waits for', async ({ page }) => {
  await go(page, '/admin/orders');
  await main(page).getByRole('button', { name: 'Create Order' }).click();
  const create = page.getByRole('dialog', { name: 'Create Order' });

  for (const one of await create.locator('input, select, textarea').all()) await expect(one).toHaveAccessibleName(/\w/);
  await expect(create.getByLabel('Faction').getByRole('option')).toHaveText(['Choose the faction', 'Alliance', 'Horde']);
  await expect(create.getByLabel('Region').getByRole('option')).toHaveText(['Choose the region', 'EU', 'US', 'KR', 'TW']);
  await expect(create.getByLabel('Service').getByRole('option').first()).toHaveText('Choose the service');
  await expect(create).toContainText('Still missing: Customer Discord ID, Service, Total, Name, Realm, Faction, Region');
  await create.getByRole('spinbutton', { name: 'Total', exact: true }).fill('100000');
  await expect(create).toContainText('Platform Earnings');
  await expect(create).not.toContainText(/Platform Cut|Total Gold/);
  await expect(create).toContainText('Still missing: Customer Discord ID, Service, Name, Realm, Faction, Region');
  await create.getByLabel('Customer Discord ID').fill('12');
  await expect(create.getByLabel('Customer Discord ID')).toHaveAccessibleDescription('A Discord ID has 17 to 20 digits');
});

test('on a phone, more or fewer of a role has room for a finger', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await onPage(page, { status: 'confirmed', required_boosters: 5 });
  await button(page, 'Change Boosters Needed').click();

  for (const name of ['Add Tank', 'Remove Tank']) {
    const { width, height } = (await form(page).getByRole('button', { name }).boundingBox())!;
    expect(Math.min(width, height), name).toBeGreaterThanOrEqual(44);
  }
  await nothingOver(page);
});

/** A button by hand of another colour is a button that the design does not have. */
test('the pages of the orders have only the three buttons of the design', () => {
  const inside = (folder: string) => readdirSync(folder, { recursive: true, encoding: 'utf8' }).filter((name) => /^\w+\.tsx$/.test(name)).map((name) => `${folder}/${name}`);
  const files = [...inside('src/pages/admin'), ...inside('src/components/admin'), ...['OrdersTab', 'DisputesTab', 'OperationsTab', 'GoldWithAdvertisers'].map((name) => `src/pages/admin/tabs/${name}.tsx`)];

  expect(files.length).toBeGreaterThan(30);
  expect(files.filter((name) => /\bbg-(green|red|blue|yellow|orange|purple|gray)-(600|700)\b[^'"`]*\bhover:bg-|\bhover:bg-(green|red|blue|yellow|orange|purple|gray)-(600|700)\b/.test(readFileSync(name, 'utf8')))).toEqual([]);
});

// ------------------------------------------------------------------------------------- a dispute for its customer

const OPENS = 'POST /operations/disputes';
const files = (...names: string[]) => names.map((name) => ({ name, mimeType: name.endsWith('.txt') ? 'text/plain' : 'image/png', buffer: Buffer.from('png') }));
/** The page of an order that answers with a dispute from the moment that one is opened. `refuses`: why each of the first files is not taken. */
const untilItHasOne = async (page: Page, values: object, more: object = {}, refuses: string[] = []) => {
  let opened: string | null = null;
  const evidence: string[] = [];
  const { asked } = await onPage(page, values, {
    [`/orders/${ONE.id}`]: () => ({ json: { ...order(1, values), open_dispute_id: opened } }),
    [OPENS]: () => { opened = 'dispute-9'; return { json: { message: 'Dispute created', id: 'dispute-9', status: 'open', discord_channel_id: '1' } }; },
    '/operations/disputes/dispute-9': { ...dispute(9, 'open'), customer: { id: 'user-1', name: 'Leo' }, description: 'Nobody came', evidence: [], context: null }, ...more,
  });
  // A file is no JSON, which is what the other answers read
  await page.route((url) => url.port === '8000' && url.pathname === '/operations/disputes/dispute-9/evidence', async (route) => {
    evidence.push(/filename="([^"]+)"/.exec(route.request().postData() ?? '')?.[1] ?? '');
    const why = refuses.shift();
    await route.fulfill(why ? { status: 400, json: { detail: why } } : { json: { id: 'e-1' } });
  });
  return { asked, evidence };
};
const writes = async (page: Page) => {
  await button(page, 'Open a Dispute').click();
  await form(page).getByLabel('Category').selectOption('Timing');
  await form(page).getByLabel('Subject').fill('It is late');
  await form(page).getByLabel('Description').fill('They have waited for two days');
};
const notice = (page: Page, title: string) => page.locator('[data-sonner-toast]').filter({ hasText: title });

for (const [name, values] of [['an order that is being done', DOING], ['a seat of a raid run', { status: 'completed', seat: seat({ run_status: 'completed' }) }]] as const) {
  for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
    test(`an admin opens a dispute for the customer of ${name} from its page, on ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      const { asked, evidence } = await untilItHasOne(page, values), long = `${'a-long-name-of-a-picture-'.repeat(5)}.png`;
      await button(page, 'Open a Dispute').click();

      await expect(form(page).getByRole('heading', { level: 2 })).toHaveText('Open a Dispute');
      await expect(form(page)).toContainText('Leo is told. They read everything you write here in My Disputes, and can add pictures or files. The dispute also gets a Discord ticket for them, the boosters of the order and the admins.');
      await expect(form(page)).toContainText('Still missing: Category, Subject, Description');
      await expect(form(page).getByLabel('Category').locator('option')).toHaveText([
        'Choose the category', 'Service Quality', 'Wrong Service', 'Communication', 'Timing', 'Payment', 'Account Issue', 'Behavior', 'Other']);
      const send = form(page).getByRole('button', { name: 'Open Dispute' });
      await expect(send).toBeDisabled();
      if (viewport.width > 1000) await isOnTheScreen(send);  // the whole form, without moving the page
      await form(page).getByLabel('Category').selectOption('Timing');
      await form(page).getByLabel('Subject').fill('It is late');
      await form(page).getByLabel('Description').fill('Too short');
      await expect(form(page)).toContainText('Still missing: Description');
      await form(page).getByLabel('Description').fill('They have waited for two days');
      await form(page).locator('input[type=file]').setInputFiles(files('trade.png', long));
      await expect(form(page).getByRole('list', { name: 'Evidence' }).getByRole('listitem')).toHaveCount(2);
      await expect(form(page)).not.toContainText('Still missing');
      await nothingOver(page);
      await send.click();

      await expect(notice(page, 'Dispute opened for Leo')).toBeVisible();
      await expect(form(page)).toHaveCount(0);
      expect(asked.filter(({ method }) => method === 'POST')).toEqual([
        { method: 'POST', path: '/operations/disputes', body: { order_id: ONE.id, category: 'timing', subject: 'It is late', description: 'They have waited for two days' } },
      ]);
      expect(evidence).toEqual(['trade.png', long]);
      // And from then on its button goes there
      await expect(button(page, 'Open a Dispute')).toHaveCount(0);
      await main(page).getByRole('link', { name: 'See the Dispute' }).click();
      await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-9');
      await expect(page.getByRole('dialog', { name: 'open 9' })).toBeVisible();
    });
  }
}

for (const [name, values, opens, sees] of [
  ['waits for its payment', PAYS, false, false], ['is paid', { status: 'confirmed' }, true, false], ['has its roll open', { status: 'rolling' }, true, false], ['is done', { status: 'completed' }, true, false],
  ['is cancelled', { status: 'cancelled' }, false, false], ['has one', { ...DOING, open_dispute_id: 'dispute-1' }, false, true], ['was cancelled with one', { status: 'cancelled', open_dispute_id: 'dispute-1' }, false, true],
] as const) {
  test(`an order that ${name} ${opens ? 'can have a dispute' : sees ? 'opens the one that it has' : 'has no dispute to open'}`, async ({ page }) => {
    await onPage(page, values);
    await expect(button(page, 'Change Status')).toBeVisible();

    await expect(button(page, 'Open a Dispute')).toHaveCount(opens ? 1 : 0);
    const link = main(page).getByRole('link', { name: 'See the Dispute' });
    await expect(link).toHaveCount(sees ? 1 : 0);
    if (sees) await expect(link).toHaveAttribute('href', '/admin/orders/disputes?dispute=dispute-1');
  });
}

test('a dispute that somebody opened meanwhile is not opened twice, and the button goes to it', async ({ page }) => {
  let opened: string | null = null;
  await untilItHasOne(page, DOING, {
    [`/orders/${ONE.id}`]: () => ({ json: { ...order(1, DOING), open_dispute_id: opened } }),
    [OPENS]: () => { opened = 'dispute-9'; return { status: 409, json: { detail: 'This order has a dispute open already. Add to it in Disputes.' } }; },
  });
  await writes(page);
  await form(page).getByRole('button', { name: 'Open Dispute' }).click();

  await expect(notice(page, 'Failed to open the dispute')).toContainText('This order has a dispute open already. Add to it in Disputes.');
  await expect(main(page).getByRole('link', { name: 'See the Dispute' })).toBeVisible();
  await expect(form(page)).toHaveCount(0);
});

for (const saved of [true, false]) {
  test(`when the answer is lost the admin looks before they try again, and ${saved ? 'finds the dispute' : 'has what they wrote'}`, async ({ page }) => {
    let opened: string | null = null;
    await untilItHasOne(page, DOING, {
      [`/orders/${ONE.id}`]: () => ({ json: { ...order(1, DOING), open_dispute_id: opened } }),
      [OPENS]: () => { opened = saved ? 'dispute-9' : null; return { status: 502, body: 'Bad Gateway' }; },
    });
    await writes(page);
    await form(page).locator('input[type=file]').setInputFiles(files('a.png'));
    await form(page).getByRole('button', { name: 'Open Dispute' }).click();

    await expect(notice(page, 'It may be open already')).toContainText('No answer came. If the button says See the Dispute now, it is open, and you have to add your files there. If not, try again.');
    await expect(main(page).getByRole('link', { name: 'See the Dispute' })).toHaveCount(saved ? 1 : 0);
    await expect(form(page)).toHaveCount(saved ? 0 : 1);
    if (!saved) {
      await expect(form(page).getByLabel('Subject')).toHaveValue('It is late');
      await expect(form(page).getByRole('list', { name: 'Evidence' }).getByRole('listitem')).toHaveText([/^a\.png/]);
    }
  });
}

for (const [name, more, says] of [
  ['of their own', { customer_id: BOSS.id, customer_discord_username: 'Boss' }, 'This is your own order, so the dispute is yours: it is in My Disputes too. The dispute also gets a Discord ticket for you, the boosters of the order and the admins.'],
  ['whose customer was deleted', { customer_discord_username: 'Deleted user', customer_is_deleted: true }, 'The account of the customer was deleted, so they are not told. The dispute also gets a Discord ticket for the boosters of the order and the admins.'],
] as const) {
  for (const ticket of ['777', null]) {
    test(`the dispute of an order ${name} is told to nobody else, ${ticket ? 'with' : 'without'} its Discord ticket`, async ({ page }) => {
      await untilItHasOne(page, { ...DOING, ...more }, { [OPENS]: { message: 'Dispute created', id: 'dispute-9', status: 'open', discord_channel_id: ticket } });
      await writes(page);
      await expect(form(page)).toContainText(says);
      await expect(form(page)).not.toContainText('is told');
      await form(page).getByRole('button', { name: 'Open Dispute' }).click();

      await expect(notice(page, 'Dispute opened')).toHaveText(ticket ? 'Dispute opened' : 'Dispute openedIts Discord ticket could not be opened.');
    });
  }
}

test('a file that was not sent with the dispute is added where the notice says', async ({ page }) => {
  const { evidence } = await untilItHasOne(page, DOING, {}, ['This is no picture']);
  await writes(page);
  await form(page).locator('input[type=file]').setInputFiles(files('a.png'));
  await form(page).getByRole('button', { name: 'Open Dispute' }).click();
  await expect(notice(page, 'Failed to send a.png')).toContainText('This is no picture');
  await main(page).getByRole('link', { name: 'See the Dispute' }).click();
  const panel = page.getByRole('dialog', { name: 'open 9' });

  await panel.getByLabel('Add Evidence').setInputFiles(files('b.png', 'notes.txt', 'c.png'));

  await expect(notice(page, '2 files added')).toBeVisible();
  await expect(page.getByText('notes.txt is not a JPG, PNG, GIF, WebP or PDF')).toBeVisible();
  expect(evidence).toEqual(['a.png', 'b.png', 'c.png']);
});

test('without its Discord ticket, and with a file that is refused, the admin reads it', async ({ page }) => {
  await untilItHasOne(page, DOING, {
    [OPENS]: { message: 'Dispute created', id: 'dispute-9', status: 'open', discord_channel_id: null },
  }, ['This is no picture']);
  await writes(page);
  const chosen = form(page).getByRole('list', { name: 'Evidence' }).getByRole('listitem');
  await form(page).locator('input[type=file]').setInputFiles(files('a.png', 'notes.txt'));
  await expect(page.getByText('notes.txt is not a JPG, PNG, GIF, WebP or PDF')).toBeVisible();  // it is not sent
  await expect(chosen).toHaveText([/^a\.png/]);
  await form(page).locator('input[type=file]').setInputFiles(files(...Array.from({ length: 20 }, (_, n) => `b-${n}.png`)));
  await expect(page.getByText('A dispute takes 20 files at most')).toBeVisible();
  await expect(chosen).toHaveCount(20);
  for (let n = 19; n > 0; n -= 1) await chosen.last().getByRole('button', { name: /^Remove b-/ }).click();
  await expect(chosen).toHaveText([/^a\.png/]);
  await form(page).getByRole('button', { name: 'Open Dispute' }).click();

  await expect(notice(page, 'Dispute opened for Leo')).toContainText('Its Discord ticket could not be opened, so write to them.');
  await expect(notice(page, 'Failed to send a.png')).toContainText('This is no picture');
});

// ---------------------------------------------------------------------------------------------- the states of the lists

test('a list of orders draws each state with the badge of its table', async ({ page }) => {
  const late = [{ order_id: order(4).id, order_number: 'WOW-0004', sla_status: 'critical', breaches: [{ type: 'completion', status: 'critical', expected_by: '2026-12-30T10:00:00', percentage: 93 }], config: null }];
  const some = [
    order(1, PAYS), order(2, GAVE_BACK), order(3, { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: { state: 'handed_over', left: 40000, kept: 0 } }), order(4, DOING),
    order(5, { status: 'confirmed', seat: seat(), service_name: 'The Raid · RUN-12' }), order(6, { status: 'pending', total_gold: 0, gold_paid: 0, needs_price: true }),
  ];
  await page.setViewportSize({ width: 1366, height: 900 });
  await go(page, '/admin/orders', { 'GET /orders/': { orders: some, total: 6, page: 1, page_size: 25 }, '/operations/sla/active': { total: 1, by_status: { critical: 1 }, limit: 200, offset: 0, orders: late } });
  const row = (n: number) => rows(page).filter({ hasText: `WOW-000${n}` });

  await expect(page.getByRole('columnheader')).toHaveText(['Order', 'Service', 'Customer', 'Status', 'Booster', 'Total', 'Date', 'Details']);
  await isBadge(row(1), 'to_check', 'payment');
  await isBadge(row(2), 'refund', 'partly_refunded');
  await isBadge(row(3), 'to_check', 'hand_over');
  await isBadge(row(4), 'sla', 'critical');
  await expect(row(4).getByRole('cell').nth(3)).toContainText('93% of its time');  // under how it is
  await expect(row(1).getByText('WOW-0001')).toHaveClass(/text-wow-gold/);
  const colour = (what: Locator) => what.evaluate((one) => getComputedStyle(one).color);
  expect(await colour(row(4).getByText('Bea'))).toBe(await colour(row(4).getByText('Bruno')));  // as the customer: it is no link
  await expect(row(5).getByRole('cell').nth(4)).toHaveText('Raid team');  // which run it is, its service says
  await expect(row(2).getByRole('cell').nth(5)).toHaveText('90,000g');
  await expect(row(6).getByRole('cell').nth(5)).toHaveText('Price TBD');
  await expect(main(page).getByLabel('Search', { exact: true })).toHaveAttribute('placeholder', 'Order, customer or service');
  const create = main(page).getByRole('button', { name: 'Create Order' });
  await expect(create).toHaveClass(/btn-primary/);
  await expect(create.locator('svg')).toHaveCount(1);
  await expect(main(page).getByLabel('Late orders').getByRole('option')).toHaveText(['Late or On Time', 'Late or At Risk']);

  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  const [head, ...lines] = readFileSync(await (await download).path(), 'utf8').split('\r\n');
  expect(head).toBe('Order,Service,Customer,Status,Booster,Total,Date');
  expect([lines[1], lines[3]].map((line) => line.split(',').slice(3, 6))).toEqual([['Completed', 'Unassigned', '90000'], ['In Progress · Almost Late', 'Bea', '50000']]);
});

test('what a booster is owed is not done yet, then not paid yet, and nothing of an order that was cancelled', async ({ page }) => {
  const booster = main(page).getByRole('list', { name: 'Booster' }).getByRole('listitem');
  for (const [status, state] of [['in_progress', 'not_done'], ['completed', 'pending']] as const) {
    await onPage(page, { ...DOING, status });
    await isBadge(booster, 'earning', state);
    await isBadge((await inPanel(page, { ...DOING, status })).getByRole('list', { name: 'Booster' }), 'earning', state);
  }
  await onPage(page, { ...DOING, status: 'completed', order_boosters: [place('Bea', { payment_status: 'paid' })] });
  await isBadge(booster, 'earning', 'confirmed');
  await onPage(page, { ...DOING, status: 'cancelled' });
  await expect(booster).toHaveText('Bea32,500g');
});

test('users, partners, reviews and advertisers have the badges of the table too', async ({ page }) => {
  const user = (n: number, name: string, is_banned: boolean) => ({ id: `u-${n}`, discord_id: `9${n}`, discord_username: name, discord_avatar: null, role: 'customer', roles: ['customer'], is_banned, is_available: true, total_completed: 0, average_rating: null, advertiser_tier: 'bronze', created_at: '2026-12-01T10:00:00', affiliate: null });
  await go(page, '/admin/people/users', { '/admin/users': [user(1, 'Ana', false), user(2, 'Bruno', true)] });
  await isBadge(rows(page).filter({ hasText: 'Ana' }), 'user', 'active');
  await isBadge(rows(page).filter({ hasText: 'Bruno' }), 'user', 'banned');
  await rows(page).filter({ hasText: 'Bruno' }).click();
  await isBadge(page.getByRole('dialog'), 'user', 'banned');
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Unban User' })).toHaveClass(/btn-secondary/);

  const partner = (id: string, name: string, is_active: boolean) => ({ id, name, permissions: [], rate_limit_per_minute: 60, max_unpaid_orders: 20, is_active, created_at: '2026-12-01T10:00:00', revoked_at: null, last_used_at: null, order_count: 0, unpaid_orders: 0 });
  await go(page, '/admin/system/partners', { '/admin/partners': [partner('p-1', 'Community XYZ', true), partner('p-2', 'Old Friends', false)] });
  await isBadge(rows(page).filter({ hasText: 'Community XYZ' }), 'partner', 'active');
  await isBadge(rows(page).filter({ hasText: 'Old Friends' }), 'partner', 'revoked');  // the word of its button: nobody turns it on again

  const review = { order_id: ONE.id, order_number: 'WOW-0001', customer_id: 'user-1', customer_name: 'Zoë', customer_avatar: null, booster_id: null, booster_name: null, booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', rating: 5, communication_rating: null, speed_rating: null, skill_rating: null, would_recommend: null, created_at: '2026-12-26T10:00:00', updated_at: null, hidden: null };
  const reviews = [{ ...review, id: 'r-1', comment: 'First', is_public: true }, { ...review, id: 'r-2', comment: 'Second', is_public: false }, { ...review, id: 'r-3', comment: 'Third', is_public: true, updated_at: '2026-12-27T10:00:00', hidden: { by: 'Boss', at: '2026-12-27T10:00:00' } }];
  await go(page, '/admin/people/reviews', { '/admin/reviews': { reviews, stats: null, total: 3 } });
  const card = (says: string) => main(page).locator('.cursor-pointer').filter({ hasText: says });
  await isBadge(card('First'), 'review', 'public');
  await isBadge(card('Second'), 'review', 'private');
  await isBadge(card('Third'), 'review', 'hidden');
  await isBadge(card('Third'), 'review', 'edited');

  const seller = (n: number, name: string, unpaid: number, owes: number) => ({ id: `a-${n}`, discord_username: name, completed_orders: 3, total_earnings: 50000, total_paid: 50000 - unpaid, unpaid, had: 0, waiting: 0, waiting_order_ids: [], owes, is_advertiser: true, is_banned: false });
  await go(page, '/admin/payments/advertiser', { '/admin/advertiser-earnings': { orders: [], advertisers: [seller(1, 'Bruno', 20000, 0), seller(2, 'Eva', 0, 0), seller(3, LONG, 0, 5000)] } });
  await isBadge(rows(page).filter({ hasText: 'Bruno' }), 'commission', 'waiting');
  await isBadge(rows(page).filter({ hasText: 'Eva' }), 'commission', 'paid');
  await isBadge(rows(page).filter({ hasText: LONG }), 'debt', 'owes');
});

// ---------------------------------------------------------------------------------------------------- the questions

test('the button that does not cancel an order says Keep It, as in a run and in a payout', async ({ page }) => {
  await onPage(page, { status: 'confirmed' });
  await button(page, 'Cancel Order').click();
  await expect(page.getByRole('alertdialog').getByRole('button')).toHaveText(['Keep It', 'Cancel Order']);

  await page.getByRole('alertdialog').getByRole('button', { name: 'Keep It' }).click();
  await button(page, 'Change Status').click();
  await form(page).getByLabel('New Status').selectOption('Cancelled');
  await form(page).getByLabel('Reason').fill('Nobody can do it');
  await form(page).getByRole('button', { name: 'Change Status' }).click();
  await expect(page.getByRole('alertdialog').getByRole('button')).toHaveText(['Keep It', 'Change Status']);
  await expect(page.getByRole('alertdialog')).toContainText('Gold paid: 50,000g.');

  // In every file of the website
  const files = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((name) => /pages.admin|components.admin|CloseRun/.test(name) && name.endsWith('.tsx'));
  expect(files.filter((name) => readFileSync(`src/${name}`, 'utf8').includes('Keep it'))).toEqual([]);
});

const OPENED = {
  id: 'dispute-1', order_id: ONE.id, order_number: 'WOW-0001', customer: { id: 'user-1', name: 'Zoë', avatar: null }, booster: { id: 'b-Bea', name: 'Bea' }, team: null, category: 'account_issue', subject: 'Half of the keys',
  description: 'Only two of the four', status: 'under_review', assigned_to: null, resolution: null, evidence: [], messages: [], context: null, created_at: '2026-12-26T10:00:00', run: null,
  gives_back: { gold: 50000, balance: 10000, is_cancelled: false }, opened_by: null as object | null,
};
const settle = (page: Page) => page.getByRole('dialog', { name: 'Half of the keys' });
const openDispute = (page: Page, more: object = {}, answers: object = {}) => go(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': { ...OPENED, ...more }, ...answers });

for (const [name, more, answer, gold, says] of [
  ['all of it goes back', {}, 'Full Refund', '', '60,000g goes back to Zoë: 50,000g of gold and 10,000g of balance. Zoë and Bea are told. This cannot be undone.'],
  ['a part goes back', {}, 'Partial Refund', '20000', '20,000g goes back to Zoë. Zoë and Bea are told. This cannot be undone.'],
  ['a part goes back when the run is closed', { run: { name: 'RUN-12', is_closed: false, price: 60000 } }, 'Partial Refund', '20000', '20,000g goes back to Zoë when RUN-12 is closed. Zoë and Bea are told. This cannot be undone.'],
  ['nothing goes back', { booster: null }, 'No Action Needed', '', 'No gold goes back. Zoë is told. This cannot be undone.'],
  ['somebody is warned', {}, 'Booster Warning', '', 'No gold goes back. Bea gets a warning, and Zoë is told. This cannot be undone.'],
  ['an admin opened it', { opened_by: { id: 'admin-2', name: 'Carla' } }, 'No Action Needed', '', 'No gold goes back. Zoë, Bea and Carla are told. This cannot be undone.'],
  // It goes back because the order is cancelled, now and whatever the answer is
  ['a seat that is cancelled', { run: { name: 'RUN-12', is_closed: false, price: 60000 }, gives_back: { gold: 50000, balance: 0, is_cancelled: true } }, 'Full Refund', '',
    'The order is cancelled, so all of its gold, 50,000g, goes back to Zoë in Refund, on the page of the order. Zoë and Bea are told. This cannot be undone.'],
  ['a cancelled order, without a refund', { gives_back: { gold: 50000, balance: 0, is_cancelled: true } }, 'No Action Needed', '',
    'The order is cancelled, so all of its gold, 50,000g, goes back to Zoë in Refund, on the page of the order. Zoë and Bea are told. This cannot be undone.'],
  ['a cancelled order whose gold went back', { gives_back: { gold: 0, balance: 0, is_cancelled: true } }, 'No Action Needed', '',
    'The order is cancelled, and nothing is left to give back. Zoë and Bea are told. This cannot be undone.'],
] as const) {
  test(`to resolve a dispute asks first, with how much goes back and who is told: ${name}`, async ({ page }) => {
    const { asked } = await openDispute(page, more, { 'POST /operations/disputes/dispute-1/resolve': {} });
    const sent = () => asked.filter(({ path }) => path.endsWith('/resolve')).map(({ body }) => body);
    await settle(page).getByRole('combobox', { name: 'Resolution' }).selectOption(answer);
    await settle(page).getByLabel('Resolution Notes').fill('They are right about it');
    const amount = settle(page).getByLabel('Refund Amount');
    await expect(amount).toHaveAccessibleName(gold ? /^Refund Amount/ : 'Refund Amount (optional)');
    await expect(amount).toHaveAccessibleDescription(answer === 'Full Refund' ? 'Leave it empty to give back everything that is left.' : '');
    if (gold) {
      await expect(settle(page)).toContainText('Still missing: Refund Amount');  // the API asks for it
      await expect(amount).toHaveAttribute('aria-required', 'true');
      await expect(settle(page).getByText('(optional)')).toHaveCount(0);
      await settle(page).getByLabel('Refund Amount').fill(gold);
    }
    await settle(page).getByRole('button', { name: 'Resolve Dispute' }).click();

    const question = page.getByRole('alertdialog', { name: 'Resolve Dispute' });
    await expect(question).toContainText(`The dispute about WOW-0001 ends with “${answer}”. ${says}`);
    expect(sent()).toEqual([]);
    await question.getByRole('button', { name: 'Cancel' }).click();
    await expect(settle(page).getByLabel('Resolution Notes')).toHaveValue('They are right about it');  // to write it better
    await settle(page).getByRole('button', { name: 'Resolve Dispute' }).click();
    await question.getByRole('button', { name: 'Resolve Dispute' }).click();

    await expect(page.getByText('Dispute resolved')).toBeVisible();
    await expect(question).toHaveCount(0);
    expect(sent()).toHaveLength(1);
    if (gold) expect(sent()[0].refund_amount).toBe(Number(gold));
    else expect(sent()[0]).not.toHaveProperty('refund_amount');
  });
}

test('somebody is banned with the question of the design, with the reason inside', async ({ page }) => {
  const zoe = { id: 'u-1', discord_id: '91', discord_username: LONG, discord_avatar: null, role: 'customer', roles: ['customer'], is_banned: false, is_available: true, total_completed: 0, average_rating: null, advertiser_tier: 'bronze', created_at: '2026-12-01T10:00:00', affiliate: null };
  await go(page, '/admin/people/users', { '/admin/users': [zoe] });
  let reason: string | null = '';
  await page.route((url) => url.pathname === '/admin/users/u-1/ban', (route) => {
    reason = new URL(route.request().url()).searchParams.get('reason');
    return route.fulfill({ json: { message: 'Done', discord: true, has_gold: null } });
  });
  await rows(page).filter({ hasText: LONG }).click();
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Ban User' })).toHaveClass(/btn-danger/);
  await page.getByRole('dialog').getByRole('button', { name: 'Ban User' }).click();
  const question = page.getByRole('alertdialog', { name: 'Ban User' });

  await expect(question).toContainText(`This signs ${LONG} out, blocks them from the website and bans them from the Discord server.`);
  await expect(question.getByLabel('Reason (optional)')).toHaveAccessibleDescription('Only the admins read it, here and in the audit log of the Discord server.');
  await expect(question.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await question.getByLabel('Reason (optional)').fill('He took gold');
  await question.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Ban User' }).click();
  await expect(question.getByLabel('Reason (optional)')).toHaveValue('');
  await question.getByLabel('Reason (optional)').fill('He took gold');
  await question.getByRole('button', { name: 'Ban User' }).click();

  await expect(page.getByText('User banned')).toBeVisible();
  await expect(question).toHaveCount(0);
  expect(reason).toBe('He took gold');
});

test('a game with services says why it cannot be deleted, and one without them asks with its name', async ({ page }) => {
  const game = (n: number, name: string, service_count: number, is_active = true) => ({ id: `g-${n}`, name, slug: `g-${n}`, subtitle: null, description: null, is_active, sort_order: 0, service_count, image_url: null });
  const { asked } = await go(page, '/admin/catalog/games', { '/games/all': [game(1, 'World of Warcraft', 3), game(2, 'Ñandú Quest', 0), game(3, 'Old Game', 1, false)], 'DELETE /games/g-2': {}, 'PUT /games/g-1': {}, 'PATCH /games/g-1': {} });
  const remove = (n: number) => main(page).getByRole('button', { name: 'Delete', exact: true }).nth(n);

  await remove(0).click();
  const refused = page.getByRole('alertdialog', { name: 'This Game Cannot Be Deleted' });
  await expect(refused).toContainText('World of Warcraft has 3 services. Move them to another game or delete them first. Or turn it off: it leaves the list of games, and its services stay as they are.');
  await expect(refused.getByRole('button')).toHaveText(['Cancel', 'Turn Off']);  // as a service that was sold
  await refused.getByRole('button', { name: 'Cancel' }).click();
  await remove(2).click();
  await expect(refused).toContainText('Old Game has 1 service. Move it to another game or delete it first. It is off already.');
  await expect(refused.getByRole('button')).toHaveText(['Close']);
  await refused.getByRole('button', { name: 'Close' }).click();

  await remove(1).click();
  const question = page.getByRole('alertdialog', { name: 'Delete Game' });
  await expect(question).toContainText('This deletes Ñandú Quest for good.');
  await question.getByLabel('Type DELETE to confirm').fill('DELETE');
  await question.getByRole('button', { name: 'Delete' }).click();
  await expect.poll(() => asked.filter(({ method }) => method === 'DELETE').map(({ path }) => path)).toEqual(['/games/g-2']);
});

test('each question says the name of what it deletes', async ({ page }) => {
  const bundle = { id: 'bundle-1', name: 'Weekly Pack', description: '', image_url: null, discount_type: 'percentage', discount_value: 10, price_eu: 80000, price_us: 0, price_kr: 0, price_tw: 0, is_active: true, times_purchased: 0, game_id: null, required_boosters: 1, items: [] };
  const sale = { id: 'sale-1', name: 'Winter Sale', description: '', discount_type: 'percentage', discount_value: 10, applies_to: 'all', category: null, service_ids: [], starts_at: '2026-12-01T10:00:00', ends_at: '2126-12-01T10:00:00', is_active: true, times_used: 0 };
  const service = { id: 's-1', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: '', price_eu: 1, price_us: 1, price_kr: 1, price_tw: 1, is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1, game_id: null, estimated_minutes: 60, options: [] };
  const question = page.getByRole('alertdialog');
  await go(page, '/admin/catalog/bundles', { '/marketing/bundles/all': { bundles: [bundle] }, '/marketing/flash-sales/all': { flash_sales: [sale] } });
  for (const [n, name] of ['Weekly Pack', 'Winter Sale'].entries()) {
    await main(page).getByRole('button', { name: 'Delete', exact: true }).nth(n).click();
    await expect(question).toContainText(`This deletes ${name} for good.`);
    await question.getByRole('button', { name: 'Cancel' }).click();
  }
  await go(page, '/admin/catalog/services', { '/services/all': [service], '/services/s-1/delete-check': { refusal: null } });
  await main(page).getByRole('button', { name: 'Delete', exact: true }).first().click();
  await expect(question).toContainText('This deletes Mythic+ 10 for good.');

  const refusal = 'This service was sold, and its orders take their name from it. Turn it off instead';
  await go(page, '/admin/catalog/services', { '/services/all': [service], '/services/s-1/delete-check': { refusal } });
  await main(page).getByRole('button', { name: 'Delete', exact: true }).first().click();
  await expect(page.getByRole('alertdialog', { name: 'This Service Cannot Be Deleted' })).toContainText(`Mythic+ 10: ${refusal}`);
});

// ------------------------------------------------------------------------------------------------------ the disputes

test('what waits in a dispute is Not Settled everywhere, and Open is only a state', async ({ page }) => {
  await go(page, '/admin');
  await main(page).getByRole('link', { name: /Disputes Not Settled/ }).click();
  await expect(page).toHaveURL('/admin/orders/disputes?status=unresolved');
  const filter = page.getByLabel('Status of the disputes'), figures = main(page).locator('.bg-midnight-deep:not(select, input)');

  await expect(filter.locator('option:checked')).toHaveText('Not Settled');
  await expect(figures).toHaveText([/^Total Disputes5$/, /^Not Settled3$/, /^Resolved1$/, /^Resolution Rate20%of all the disputes$/]);
});

test('figures of the disputes that cannot be read say so, and are a dash until they are', async ({ page }) => {
  let fail: () => void = () => {};
  const isHeld = new Promise<void>((done) => { fail = done; });
  await go(page, '/terms');
  await page.route((url) => url.pathname === '/operations/disputes/stats', async (route) => { await isHeld; await route.fulfill({ status: 500, json: {} }); });
  await page.goto('/admin/orders/disputes');
  await expect(main(page).getByText('—')).toHaveCount(4);
  fail();
  await expect(main(page).getByRole('alert')).toContainText("We couldn't load the figures of the disputes.", { timeout: 15_000 });
  await expect(rows(page)).toHaveCount(5);  // and the list is there
});

test('the panel of a dispute has the names and the badges of the list, and no button for the state that it has', async ({ page }) => {
  const listed = { ...dispute(1, 'under_review'), category: 'account_issue', subject: 'Half of the keys' };
  await openDispute(page, {}, { '/operations/disputes': { disputes: [listed], total: 1 } });

  await expect(rows(page).filter({ hasText: 'Half of the keys' })).toContainText('Account Issue');
  await expect(fact(settle(page), 'Category')).toHaveText('Account Issue');
  await isBadge(settle(page), 'dispute', 'under_review');
  await expect(settle(page).getByRole('button', { name: 'Mark Under Review' })).toHaveCount(0);
  await expect(settle(page).getByRole('button', { name: 'Escalate' })).toBeVisible();
  await expect(settle(page).getByRole('button', { name: /^(Cancel|Close)$/ })).toHaveText(['Cancel']);  // Closed is a state of it
  await expect(settle(page)).toContainText('Still missing: Resolution, Resolution Notes');
  await expect(settle(page).getByRole('combobox', { name: 'Resolution' }).getByRole('option')).toHaveText(['Choose the resolution', 'Full Refund', 'Partial Refund', 'Redo Service', 'Booster Warning', 'No Action Needed']);

  const ended = { status: 'resolved', booster: null, gives_back: null, resolution: { type: 'no_action', notes: 'They talked', refund_amount: null, resolved_at: '2026-12-27T10:00:00' } };
  await openDispute(page, ended);
  await isBadge(settle(page), 'resolution', 'no_action');
  await isBadge(settle(page), 'dispute', 'resolved');
  await expect(settle(page).getByText(/N\/A|Booster/)).toHaveCount(0);
});

test('the gold of a cancelled order goes back in Refund, which is a part of its page', async ({ page }) => {
  await openDispute(page, { gives_back: { gold: 50000, balance: 0, is_cancelled: true } });
  await expect(settle(page)).toContainText('The order is cancelled, so its gold goes back in Refund, on the page of the order, and the customer confirms it with a code.');
  await expect(settle(page)).not.toContainText('Return gold');

  await onPage(page, { status: 'cancelled', refund: { status: 'pending', amount: 50000, sent_at: null, expires_at: null, confirmed_at: null } });
  await expect(main(page).getByRole('region', { name: 'Order refund' }).getByRole('heading', { name: 'Refund' })).toBeVisible();
  expect(readFileSync('../backend/app/services/payment_confirmation.py', 'utf8')).not.toContain('Return gold');
});

// -------------------------------------------------------------------------------------------------- the time limits

const RULE = { id: 'rule-1', service_id: null, service_name: null, category: null, is_global: true, max_assignment_time: 60, max_start_time: 150, max_completion_time: null, warning_threshold: 75, critical_threshold: 90 };
const LIMITS = [RULE, { ...RULE, id: 'rule-2', is_global: false, category: 'MYTHIC_PLUS', max_completion_time: 240 }, { ...RULE, id: 'rule-3', is_global: false, service_id: '3f2a1b9c-0000-4000-8000-000000000000', service_name: LONG, max_completion_time: 2000 }];
const operations = (configs: object[] = LIMITS) => ({
  '/operations/sla/config': { configs }, '/operations/sla/breaches': { breaches: [{ id: 'b-1', order_id: ONE.id, order_number: 'WOW-0001', breach_type: 'completion', status: 'breached', expected_by: '2026-12-30T10:00:00', actual_time: null, time_over_minutes: 70, admin_notified: true, created_at: '2026-12-30T10:00:00' }], total: 1 },
  '/operations/sla/stats': { period_days: 30, total_orders: 23, total_breaches: 3, breach_rate: 13, by_type: { assignment: 1, start: 0, completion: 2 } },
  '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
});

test('the late orders are a number, with the three kinds under it, and the list says which ones it has', async ({ page }) => {
  await go(page, '/admin/analytics/operations', operations());
  const late = main(page).locator('.card').filter({ has: page.getByRole('heading', { name: 'Late Orders', exact: true }) });

  await expect(late.locator('.bg-midnight-deep').filter({ hasText: 'Late Orders' })).toHaveText('Late Orders3Assignment 1 · Start 0 · Completion 2');
  await expect(main(page).getByRole('heading', { name: 'The Last 50 Late Orders' })).toBeVisible();
  await expect(rows(page).filter({ hasText: 'WOW-0001' })).toContainText('Completion');
  await expect(main(page).getByText(/SLA|[Bb]reach/)).toHaveCount(0);
  // The three names are in one line, also with something under one of them
  await page.setViewportSize({ width: 1366, height: 900 });
  const tops = await late.locator('.bg-midnight-deep .uppercase').evaluateAll((all) => all.map((one) => Math.round(one.getBoundingClientRect().top)));
  expect(tops).toEqual([tops[0], tops[0], tops[0]]);
});

test('a time limit says whose it is, its times and when it warns, and its buttons have room for a finger', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await go(page, '/admin/analytics/operations', { ...operations(), 'DELETE /operations/sla/config/rule-3': {} });
  const limits = main(page).getByRole('list', { name: 'Time Limits' }).getByRole('listitem');

  await expect(limits).toHaveText([
    /^All ServicesAssignment: 1h · Start: 2h 30m · Completion: expected duration of the serviceAt Risk from 75% · Almost Late from 90%/, /^Mythic\+Assignment: 1h · Start: 2h 30m · Completion: 4h/, new RegExp(`^${LONG}.*Completion: 33h 20m`),
  ]);
  for (const name of [`Edit ${LONG}`, `Delete ${LONG}`]) {
    const { width, height } = (await limits.getByRole('button', { name }).boundingBox())!;
    expect(Math.min(width, height), name).toBeGreaterThanOrEqual(44);
  }
  await nothingOver(page);
  await limits.getByRole('button', { name: `Delete ${LONG}` }).click();
  await expect(page.getByRole('alertdialog', { name: 'Delete Time Limit' })).toContainText(`This deletes the time limit of ${LONG} for good. Its orders will follow another one that covers them or, without it, the expected duration of their service.`);
});

test('while the time limits are read nobody says that there are none', async ({ page }) => {
  let answer: () => void = () => {};
  const waits = new Promise<void>((done) => { answer = done; });
  const none = main(page).getByText('No time limits yet', { exact: true });
  await go(page, '/terms', operations([]));
  await page.route((url) => url.pathname === '/operations/sla/config', async (route) => { await waits; await route.fallback(); });
  await page.goto('/admin/analytics/operations');
  await expect(main(page).getByText('13%')).toBeVisible();

  await expect(none).toHaveCount(0);
  answer();
  await expect(none).toBeVisible();
});

test('a time limit is made and changed with the same boxes, each with its name', async ({ page }) => {
  await go(page, '/admin/analytics/operations', operations());
  await main(page).getByRole('button', { name: 'Create Time Limit' }).click();
  const create = page.getByRole('dialog', { name: 'Create Time Limit' }), names = ['Assignment (minutes)', 'Start (minutes)', 'Completion (minutes)'];
  await expect(create.getByLabel('Services').getByRole('option').first()).toHaveText('All Services');
  for (const name of names) await expect(create.getByLabel(name)).toBeVisible();
  await create.getByRole('button', { name: 'Cancel' }).click();

  await main(page).getByRole('button', { name: `Edit ${LONG}` }).click();
  const edit = page.getByRole('dialog', { name: 'Edit Time Limit' });
  await expect(edit).toContainText(LONG);
  for (const name of [...names, 'At Risk From (%)', 'Almost Late From (%)']) await expect(edit.getByLabel(name)).toBeVisible();
});

// --------------------------------------------------------------------------------------------------- Command Center

test('a card with nothing to do has the plain look, and one with something its colour', async ({ page }) => {
  const cards = page.locator('[data-walkthrough="command-center"]').getByRole('link'), plain = /bg-midnight-deep/;
  await go(page, '/admin', nothingYet());
  await expect(cards).toHaveCount(6);
  await expect(cards.filter({ hasText: 'All clear' })).toHaveCount(4);
  for (const one of await cards.all()) await expect(one).toHaveClass(plain);

  await go(page, '/admin');
  await expect(cards.filter({ hasText: 'Unpaid Boosters' }).locator('.text-3xl')).toHaveText('4');
  for (const one of await cards.all()) await expect(one).not.toHaveClass(plain);
  const look = (name: string) => cards.filter({ hasText: name }).evaluate((one) => getComputedStyle(one).borderTopColor);
  expect(await look('Unpaid Boosters')).toBe(await look('Unpaid Advertisers'));  // gold that is owed
  expect(await cards.evaluateAll((all) => all.map((one) => getComputedStyle(one).animationName))).toEqual(Array(6).fill('none'));
  const late = cards.filter({ hasText: 'Late or At Risk' });  // the name of the filter that it opens. The late ones alone are in Operations
  await expect(late).toContainText(/1\s*At Risk\s*1\s*Almost Late\s*2\s*Late/);
  for (const state of ['warning', 'critical', 'breached']) await isBadge(late, 'sla', state);
});

test('the menu counts the advertisers who wait for their gold too', async ({ page }) => {
  await go(page, '/admin');
  const menu = page.getByRole('navigation').filter({ hasText: 'All Orders' }).filter({ visible: true });

  await expect(menu.getByRole('link', { name: /Advertiser Payouts/ })).toHaveText(/Advertiser Payouts\s*2/);
});

test('Key Metrics does not say again how many orders are pending', async ({ page }) => {
  await go(page, '/admin');
  const metrics = page.getByRole('region', { name: 'Key Metrics' });

  await expect(metrics.getByText('Total Orders')).toBeVisible();
  await expect(metrics.getByText('Pending', { exact: true })).toHaveCount(1);  // in Orders by Status
  for (const width of [390, 768, 1024, 1280, 1366, 1536]) {  // the three that are left have room, also next to the menu
    await page.setViewportSize({ width, height: 900 });
    expect((await metrics.getByText('78,750g', { exact: true }).boundingBox())!.height, String(width)).toBeLessThan(35);
    expect((await metrics.getByText('Platform Earnings', { exact: true }).first().boundingBox())!.height, String(width)).toBeLessThan(20);
  }
});

test('on a tablet, next to the menu, the state of each order is whole', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  const some = [
    order(1, { ...PAYS, customer_discord_username: LONG }), order(2, { status: 'pending', gold_paid: 0, collected_by: { name: 'Bruno', has: 50000 }, hand_over: { state: 'handed_over', left: 40000, kept: 0 } }),
    order(3, { ...DOING, service_name: 'Mythic+ Keystone Dungeon With Every Bonus Loot Option' }),
  ];
  await go(page, '/admin/orders', { 'GET /orders/': { orders: some, total: 3, page: 1, page_size: 25 } });

  for (const says of ['Payment to Check', 'Hand-over to Check', 'In Progress']) await expect(rows(page).getByText(says, { exact: true })).toBeInViewport({ ratio: 1 });
  await nothingOver(page);
});

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`nothing of an order goes over the edge with long names, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await onPage(page, { ...DOING, service_name: 'Mythic+ Keystone Dungeon With Every Bonus Loot Option', customer_discord_username: LONG, booster_discord_username: LONG, order_boosters: [place(LONG)] }, {
      '/admin/boosters': [{ id: 'b-9', discord_username: LONG, discord_id: '1', discord_avatar: null, roles: ['booster'], is_available: false, is_banned: false, said_specialties: [] }],
    });
    for (const name of ['Reassign Booster', 'Partly Done', 'Change Status']) {
      await button(page, name).click();
      await expect(form(page)).toBeVisible();
      await nothingOver(page);
    }
  });
}
