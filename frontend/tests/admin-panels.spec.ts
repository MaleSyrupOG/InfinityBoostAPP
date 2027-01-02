import { expect, test, type Page } from '@playwright/test';
import { SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** The pages of the admins: Disputes in Orders, the page of an order with its forms under the buttons, the numbers only in Command
 *  Center, and the list that says which booster is recommended and why. The API is mocked: its rules are in
 *  backend/tests/test_disputes.py and test_booster_ranking.py. */

const ADMIN = {
  id: 'admin-1', discord_id: '1', discord_username: 'Boss', discord_avatar: null, role: 'admin', roles: ['customer', 'admin'], is_guild_member: true,
  is_owner: false, admin_permissions: ['MANAGE_ORDERS', 'MANAGE_PAYMENTS'], has_seen_walkthrough: true,
};
const ID = '00000000-0000-4000-8000-000000000020';
const LONG = 'Ángela-Sofía de los Ríos y Peñaranda III';
const place = (n: number, name: string, role: string, plays: string | null, more: object = {}) => ({
  id: `place-${n}`, order_id: ID, booster_id: `booster-${n}`, role, plays, status: 'completed', payout_amount: 8125, payment_status: 'unpaid',
  booster_discord_username: name, booster_discord_avatar: null, invited_at: null, accepted_at: null, completed_at: null, invitation_expires_at: null, ...more,
});
const ORDER = {
  id: ID, order_number: 'WOW-0020', verification_code: 'PAY-ABC123XY', customer_id: 'user-1', customer_discord_username: 'Zoë', booster_id: null as string | null,
  booster_discord_username: null as string | null, advertiser_id: null, service_id: 'service-1', service_name: 'Mythic+ 10', status: 'confirmed', total_gold: 50000, gold_paid: 50000,
  needs_price: false, paid_with_balance: false, selected_options: null, character_name: 'Árthás', character_realm: 'Argent Dawn', character_class: null,
  faction: 'alliance', region: 'eu', notes: null, discord_channel_id: null, created_at: '2026-12-26T10:00:00', updated_at: '2026-12-26T10:00:00',
  completed_at: null, payment_submitted_at: null as string | null, payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, roll_winner_id: null, assembly_status: null as string | null,
  assembly_timeout_at: null, required_boosters: 1, role_template_override: null, current_step: null as string | null, version: 1, reorder_from_id: null,
  order_boosters: [] as object[], pay_to: null,
};
const TEAM = {
  ...ORDER, status: 'completed', assembly_status: 'completed', required_boosters: 4, booster_id: 'booster-1', booster_discord_username: LONG,
  order_boosters: [
    place(1, LONG, 'lead', 'tank', { payment_status: 'paid' }), place(2, 'Bea', 'healer', 'healer'), place(3, 'Cid', 'mdps', 'mdps', { payment_status: 'paid' }),
    place(4, 'Dan', 'rdps', 'rdps', { payout_amount: 1_250_000 }), place(5, 'Eva', 'rdps', 'rdps', { status: 'declined' }),
  ],
};
const STATS = { total_orders: 25, orders_by_status: { completed: 20, pending: 3, cancelled: 2 }, total_gold_earned: 78750, orders_today: 1, last_7_days: { orders: { now: 3, before: 2 }, earnings: { now: 900, before: 1000 } } };
const DISPUTE = {
  id: 'dispute-1', order_id: ID, order_number: 'WOW-0020', customer_id: 'user-1', customer_name: 'Zoë', booster_id: 'booster-1', booster_name: 'Ana', team: null,
  category: 'service_quality', subject: 'Half of the keys', status: 'open', assigned_to: null, assigned_name: null, resolution_type: null,
  created_at: '2026-12-26T10:00:00', resolved_at: null, evidence_count: 0,
};
const DETAIL = {
  id: 'dispute-9', order_id: ID, order_number: 'WOW-0009', customer: { id: 'user-1', name: 'Zoë', avatar: null }, booster: { id: 'booster-1', name: 'Ana' }, team: null,
  category: 'timing', subject: 'An old one', description: 'Late', status: 'closed', assigned_to: null, resolution: null, evidence: [], messages: [],
  context: null, created_at: '2026-12-20T10:00:00',
};
const points = (specialty: number, rating: number, workload: number, response: number) => ({ specialty, rating, workload, response });
const booster = (n: number, name: string, given: ReturnType<typeof points>, more: object = {}) => ({
  booster_id: `booster-${n}`, booster_name: name, booster_avatar: null, score: Math.round(Object.values(given).reduce((sum, one) => sum + one) * 10) / 10, points: given,
  unknown: [], rating: 4.8, total_orders: 3, current_orders: 0, max_concurrent: 5, has_specialty: given.specialty === 35, at_capacity: false, below_min_rating: false,
  is_eligible: true, flags: { top_choice: n === 1, capacity_warning: false }, ...more,
});
const RANKED = [
  booster(1, 'Ana', points(35, 24, 20, 12)), booster(2, LONG, points(17.5, 15, 20, 7.5), { rating: null, unknown: ['specialty', 'rating', 'response'] }),
  booster(3, 'Cid', points(35, 30, 0, 15), { rating: 5, current_orders: 5, at_capacity: true, is_eligible: false }),
];
const FACTORS = [
  { key: 'specialty', name: 'Specialty', points: 35, about: 'What they said that they boost.' }, { key: 'rating', name: 'Rating', points: 30, about: 'Their reviews.' },
  { key: 'workload', name: 'Workload', points: 20, about: 'The orders that they have now.' }, { key: 'response', name: 'Response', points: 15, about: 'How long they take to answer.' },
];
const RANKING = { factors: FACTORS, about_unknown: 'What nobody knows yet gives 50% of its points.', min_rating: 4, max_orders: 5 };
const ANSWERS = {
  '/admin/stats': STATS, '/orders/': { orders: [ORDER], total: 1, page: 1, page_size: 100 },
  'GET /orders/': { orders: [ORDER], total: 1, page: 1, page_size: 100 }, [`/orders/${ID}`]: ORDER, [`/orders/${ID}/history`]: [], [`/orders/${ID}/screenshots`]: [], '/admin/boosters': [],
  '/admin/booster-earnings': { booster_totals: [] }, '/booster-payments/queue': { queue: [], active_payments: [] }, '/admin/gold-receivers': { receivers: [], missing: [] },
  '/operations/sla/active': { total: 0, limit: 50, offset: 0, orders: [] }, '/operations/sla/stats': { period_days: 30, total_orders: 0, total_breaches: 0, breach_rate: 0, by_type: {} },
  '/operations/sla/config': { configs: [] }, '/operations/sla/breaches': { breaches: [] },
  '/operations/disputes': { disputes: [DISPUTE] }, '/operations/disputes/stats': { total: 7, open: 3, resolved: 3, resolution_rate: 42.9, by_category: {} },
  '/operations/disputes/dispute-1': { ...DETAIL, ...DISPUTE }, '/operations/disputes/dispute-9': DETAIL,
  '/operations/booster-recommendations': { ...RANKING, recommendations: RANKED },
  [`/operations/booster-recommendations/${ID}`]: {
    order_id: ID, order_number: 'WOW-0020', service_name: 'Mythic+ 10', service_category: 'MYTHIC_PLUS', recommendations: RANKED, total_available: 2,
  },
};
const as = (page: Page, path: string, answers: object = {}, user: object = ADMIN) => open(page, path, { user, answers: { ...ANSWERS, ...answers } });
/** Sends the answer to the dispute that is open, and says yes to what is asked first. */
async function answers(page: Page) {
  await page.getByRole('dialog').getByRole('button', { name: 'Resolve Dispute' }).click();
  await page.getByRole('alertdialog', { name: 'Resolve Dispute' }).getByRole('button', { name: 'Resolve Dispute' }).click();
}
const menu = (page: Page) => page.getByRole('navigation').filter({ hasText: 'All Orders' }).filter({ visible: true });

// ------------------------------------------------------------------------------------------------- the disputes

test('from a dispute to the gold that was given: the order says how much is left, and takes it off', async ({ page }) => {
  const order = { ...ORDER, status: 'completed', gold_to_give: 0 };
  let dispute: object = { ...DETAIL, ...DISPUTE, run: null, gives_back: { gold: 50000, balance: 0, is_cancelled: false } };
  const { asked } = await as(page, '/admin/orders/disputes?dispute=dispute-1', {
    [`/orders/${ID}`]: () => ({ json: order }), '/operations/disputes/dispute-1': () => ({ json: dispute }),
    'POST /operations/disputes/dispute-1/resolve': () => { order.gold_to_give = 50000; dispute = SETTLED; return { json: {} }; },
    'POST /transactions': ({ gold_amount }: { gold_amount: number }) => { order.gold_to_give -= gold_amount; order.gold_paid -= gold_amount; return { json: {} }; },
  });
  // The order was open before: what it said then is not what it says now
  const panel = page.getByRole('dialog', { name: 'Half of the keys' }), link = panel.getByRole('link', { name: 'WOW-0020' });
  await link.click();
  await expect(page.getByRole('heading', { name: /WOW-0020/ })).toBeVisible();
  await expect(page.getByRole('form', { name: 'Gold of a dispute' })).toHaveCount(0);
  await page.goBack();
  await expect(panel).toContainText('Give the gold in the game, and write it down in the order as a refund.');
  await panel.locator('select[name=resolution_type]').selectOption('Full Refund');
  await panel.getByLabel('Resolution Notes').fill('They are right about it');
  await answers(page);
  await expect(page.getByText('Dispute resolved')).toBeVisible();
  await page.getByRole('row').filter({ hasText: 'Half of the keys' }).click();
  await link.click();

  const form = page.getByRole('form', { name: 'Gold of a dispute' });
  await expect(form).toContainText('A dispute gave back 50,000g of this order');
  await expect(form.getByLabel('Gold that you gave')).toHaveValue('50000');
  await expect(form.getByLabel('Character that got it')).toHaveValue('Árthás');
  await form.getByLabel('Gold that you gave').fill('20000');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();
  await expect(form).toContainText('A dispute gave back 30,000g of this order');
  await expect(form.getByLabel('Gold that you gave')).toHaveValue('30000');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();
  await expect(form).toHaveCount(0);

  const refund = { order_id: ID, type: 'refund', character_received: 'Árthás', realm_received: 'Argent Dawn' };
  expect(asked.filter(({ method, path }) => method === 'POST' && path === '/transactions').map(({ body }) => body)).toEqual([
    { ...refund, gold_amount: 20000, arrived_before: ORDER.gold_paid }, { ...refund, gold_amount: 30000, arrived_before: ORDER.gold_paid - 20000 },
  ]);
});

test('all the gold of an order that nobody does goes back by cancelling it, and the dispute says so with its link', async ({ page }) => {
  const waits = { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back: { gold: 50000, balance: 10000, is_cancelled: false, cancel_first: true } };
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': waits });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel).toContainText(
    'Nobody is doing WOW-0020 now. To give everything back, cancel it: 60,000g goes back with that, and it leaves the queue. Then solve the dispute.');
  await expect(panel).not.toContainText('Give the gold in the game');
  await expect(panel.locator('select[name=resolution_type] option')).toHaveText([
    'Choose the resolution', 'Partial Refund', 'Redo Service', 'Booster Warning', 'No Action Needed']);
  await panel.getByRole('link', { name: 'Open WOW-0020 to Cancel It' }).click();

  await expect(page).toHaveURL(new RegExp(`/admin/orders/${ID}$`));
  await expect(page.getByRole('button', { name: 'Cancel Order' })).toBeVisible();
});

test('and the balance of one that waits for its payment too', async ({ page }) => {
  const gives_back = { gold: 20000, balance: 40000, is_cancelled: false, cancel_first: true, is_recorded: true, waits_for_payment: true };
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back } });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel).toContainText(
    'WOW-0020 waits for its payment. To give back everything that has arrived, cancel it: 60,000g goes back with that, 40,000g of it as balance. Then solve the dispute.');
  await expect(panel.locator('select[name=resolution_type] option', { hasText: 'Full Refund' })).toHaveCount(0);
  await expect(panel.getByRole('link', { name: 'Open WOW-0020 to Cancel It' })).toBeVisible();
});

const RECORDS_IT = 'an admin with Manage Payments records its gold on its page, and it goes back with a refund code. Then solve the dispute.';
for (const [balance, says] of [
  [10000, 'cancel it: its 10,000g of balance goes back with that. After that, '], [0, 'cancel it. After that, '],
] as const) {
  test(`if nobody wrote that gold down, it says that it comes after: with ${balance} of balance`, async ({ page }) => {
    const waits = { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back: { gold: 50000, balance, is_cancelled: false, cancel_first: true, is_recorded: false } };
    await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': waits });
    const panel = page.getByRole('dialog', { name: 'Half of the keys' });

    await expect(panel).toContainText(`Nobody is doing WOW-0020 now, and its gold is not written down. To give everything back, ${says}${RECORDS_IT}`);
    await expect(panel.locator('select[name=resolution_type] option', { hasText: 'Full Refund' })).toHaveCount(0);
    await expect(panel.getByRole('link', { name: 'Open WOW-0020 to Cancel It' })).toBeVisible();
  });
}

test('a part of an order whose gold nobody wrote down waits for that, and the dispute says where', async ({ page }) => {
  const plays = { ...DETAIL, ...DISPUTE, run: null, gives_back: { gold: 50000, balance: 0, is_cancelled: false, cancel_first: false, is_recorded: false } };
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': plays });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel).toContainText(
    'A full refund of WOW-0020 is 50,000g of gold. Nobody has written down the gold of the order: once it is solved, an admin with Manage Payments records that first in Refunds to Send, and then gives this back.');
  await expect(panel).not.toContainText('Give the gold in the game');
  await expect(panel.locator('select[name=resolution_type] option', { hasText: 'Full Refund' })).toHaveCount(1);
});

for (const [name, user] of [['who manages the payments', ADMIN], ['who does not', { ...ADMIN, admin_permissions: ['MANAGE_ORDERS'] }]] as const) {
  test(`the gold of a cancelled order that its advertiser still has is not nothing, for an admin ${name}`, async ({ page }) => {
    const with_them = { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back: { gold: 0, balance: 0, is_cancelled: true, cancel_first: false, is_recorded: true }, with_advertiser: { name: 'Bruno', gold: 50000 } };
    await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': with_them }, user);
    const panel = page.getByRole('dialog', { name: 'Half of the keys' }), link = panel.getByRole('link', { name: 'Open Gold With Advertisers' });

    await expect(panel).toContainText(
      'WOW-0020 is cancelled, and Bruno still has 50,000g of it. Once an admin with Manage Payments writes down that it was handed over, it goes back with a refund code. Then solve the dispute.');
    await expect(panel).not.toContainText('Nothing is left');
    await expect(panel.locator('select[name=resolution_type] option', { hasText: 'Refund' })).toHaveCount(0);
    await panel.locator('select[name=resolution_type]').selectOption('No Action Needed');
    await panel.getByLabel('Resolution Notes').fill('They talk about it with him');
    await panel.getByRole('button', { name: 'Resolve Dispute' }).click();
    await expect(page.getByRole('alertdialog', { name: 'Resolve Dispute' })).toContainText('The order is cancelled, and Bruno still has its gold.');
    await page.getByRole('alertdialog', { name: 'Resolve Dispute' }).getByRole('button', { name: 'Cancel' }).click();

    if (user === ADMIN) await expect(link).toHaveAttribute('href', '/admin/payments/advertiser#gold-with-advertisers');
    else await expect(link).toHaveCount(0);
  });
}

test('and if a part of it has arrived, all of it goes back at once when the rest does', async ({ page }) => {
  const with_them = { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back: { gold: 20000, balance: 0, is_cancelled: true, cancel_first: false, is_recorded: true }, with_advertiser: { name: 'Bruno', gold: 30000 } };
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': with_them });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel).toContainText('WOW-0020 is cancelled, and Bruno still has 30,000g of it. Once an admin with Manage Payments writes down that it was handed over, it goes back with a refund code, and the 20,000g that arrived with it.');
  await expect(panel.locator('select[name=resolution_type] option', { hasText: 'Full Refund' })).toHaveCount(1);

  // The last question says the same
  await panel.locator('select[name=resolution_type]').selectOption('No Action Needed');
  await panel.getByLabel('Resolution Notes').fill('They talk about it with him');
  await panel.getByRole('button', { name: 'Resolve Dispute' }).click();
  const asks = page.getByRole('alertdialog', { name: 'Resolve Dispute' });
  await expect(asks).toContainText('The order is cancelled, and Bruno still has 30,000g of it: once they hand it over, it goes back to Zoë with the 20,000g that arrived.');
  await expect(asks).not.toContainText('all of its gold');
});

test('once it is cancelled the dispute still says that its gold waits for an admin who records it', async ({ page }) => {
  const cancelled = { ...DETAIL, ...DISPUTE, run: null, booster: null, gives_back: { gold: 0, balance: 0, is_cancelled: true, cancel_first: false, is_recorded: false } };
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': cancelled });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel).toContainText(`WOW-0020 is cancelled, and its gold is not written down. First ${RECORDS_IT}`);
  await expect(panel).not.toContainText('Nothing is left');
  await expect(panel.locator('select[name=resolution_type] option')).toHaveText(['Choose the resolution', 'Redo Service', 'Booster Warning', 'No Action Needed']);
  await expect(panel.getByLabel('Refund Amount')).toHaveCount(0);
  await panel.locator('select[name=resolution_type]').selectOption('No Action Needed');
  await panel.getByLabel('Resolution Notes').fill('They got it in another way');
  await panel.getByRole('button', { name: 'Resolve Dispute' }).click();
  await expect(page.getByRole('alertdialog', { name: 'Resolve Dispute' })).toContainText('The order is cancelled, and none of its gold goes back until an admin records it.');
});

test('only an admin of the payments writes down the gold of a dispute, and not of an order that they do', async ({ page }) => {
  const order = { ...ORDER, status: 'completed', gold_to_give: 50000 };
  for (const [user, more, says] of [
    [{ ...ADMIN, admin_permissions: ['MANAGE_ORDERS'] }, {}, 'An admin with Manage Payments records it in Transactions.'], [ADMIN, { another_writes: 'You do this order, or rolled for it: another admin, or the owner, writes down its gold and its price.' }, 'You do this order'],
  ] as const) {
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: { ...order, ...more } }, user);

    await expect(page.getByText('A dispute gave back 50,000g of this order')).toBeVisible();
    await expect(page.getByText(says)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Write Down the Refund' })).toHaveCount(0);
  }
});

test('a refund that is refused says why, and keeps what was written', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`, {
    [`/orders/${ID}`]: { ...ORDER, status: 'completed', gold_to_give: 50000 },
    'POST /transactions': () => ({ status: 400, json: { detail: 'A refund cannot be of more gold than the customer has paid: 0g' } }),
  });
  const form = page.getByRole('form', { name: 'Gold of a dispute' });
  await form.getByLabel('Its realm').fill('Silvermoon');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();

  await expect(form.getByRole('alert')).toHaveText('A refund cannot be of more gold than the customer has paid: 0g');
  await expect(form.getByLabel('Its realm')).toHaveValue('Silvermoon');
});

test('a refund whose answer was lost may be written down already, and the form has what is left', async ({ page }) => {
  const order = { ...ORDER, status: 'completed', gold_paid: 80000, gold_to_give: 50000 };
  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: () => ({ json: order }) });
  await page.route('**/transactions', (route) => {
    Object.assign(order, { gold_paid: 60000, gold_to_give: 30000 });
    return route.abort('connectionreset');
  });
  const form = page.getByRole('form', { name: 'Gold of a dispute' });
  await form.getByLabel('Gold that you gave').fill('20000');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();

  await expect(form.getByRole('alert')).toHaveText('No answer came, so this gold may be written down already. Look at what there is now before you write more.');
  await expect(form.getByLabel('Gold that you gave')).toHaveValue('30000');
});

test('gold that another admin gave meanwhile is read before more of it is written', async ({ page }) => {
  const order = { ...ORDER, status: 'completed', gold_paid: 80000, gold_to_give: 50000 };
  const { asked } = await as(page, `/admin/orders/${ID}`, {
    [`/orders/${ID}`]: () => ({ json: order }),
    'POST /transactions': () => {
      if (order.gold_paid === 60000) return { json: {} };
      Object.assign(order, { gold_paid: 60000, gold_to_give: 30000 });
      return { status: 409, json: { detail: 'The gold of this order changed a moment ago. Look at it again before you write more.' } };
    },
  });
  const form = page.getByRole('form', { name: 'Gold of a dispute' });
  await expect(form.getByLabel('Gold that you gave')).toHaveValue('50000');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();

  await expect(form.getByRole('alert')).toContainText('Look at it again');
  await expect(form.getByLabel('Gold that you gave')).toHaveValue('30000');
  await form.getByRole('button', { name: 'Write Down the Refund' }).click();
  await expect.poll(() => asked.filter(({ method, path }) => method === 'POST' && path === '/transactions').map(({ body }) => [body.gold_amount, body.arrived_before]))
    .toEqual([[50000, 80000], [30000, 60000]]);
});

test('Disputes is in the menu of Orders with the number of the open ones, and Command Center opens it', async ({ page }) => {
  await as(page, '/admin');
  const link = menu(page).getByRole('link', { name: /Disputes/ });

  await expect(link).toHaveAttribute('href', '/admin/orders/disputes');
  await expect(link).toHaveText(/Disputes\s*3/);
  await page.locator('[data-walkthrough="command-center"]').getByRole('link', { name: /Disputes Not Settled/ }).click();

  await expect(page).toHaveURL('/admin/orders/disputes?status=unresolved');
  await expect(page.getByRole('row').filter({ hasText: 'Half of the keys' })).toContainText('WOW-0020');
  await expect(page.getByRole('main').getByRole('heading', { name: 'Disputes', exact: true })).toBeVisible();
  await expect(page.locator('body')).toContainText('Admin>Orders>Disputes');
  await expect(menu(page).getByRole('link', { name: 'All Orders' })).not.toHaveClass(/text-wow-gold/);  // only one page is open
});

test('who cannot settle them has neither the link nor the page', async ({ page }) => {
  const { asked } = await as(page, '/admin/orders/disputes', {}, { ...ADMIN, admin_permissions: ['MANAGE_PAYMENTS'] });

  await expect(page.getByRole('alert')).toContainText("You don't have permission to manage the orders.");
  await expect(page.getByRole('link', { name: /Disputes/ })).toHaveCount(0);
  expect(asked.filter(({ path }) => path.startsWith('/operations/disputes'))).toEqual([]);
});

test('the filter has every state, and asks for the one that is chosen', async ({ page }) => {
  const states: string[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname === '/operations/disputes' && url.searchParams.has('status')) states.push(url.searchParams.get('status')!);
  });
  await as(page, '/admin/orders/disputes');
  const filter = page.getByLabel('Status of the disputes');

  await expect(filter.getByRole('option')).toHaveText(['All Statuses', 'Not Settled', 'Open', 'Under Review', 'Awaiting Response', 'Escalated', 'Resolved', 'Closed']);
  await filter.selectOption('Closed');
  await expect.poll(() => states).toEqual(['closed']);
});

test('an address with a dispute opens it, also one that the list does not have, and closing it leaves the list', async ({ page }) => {
  await as(page, '/admin/orders/disputes?dispute=dispute-9');
  const panel = page.getByRole('dialog', { name: 'An old one' });

  await expect(panel).toContainText('WOW-0009');
  await expect(panel).toContainText('Zoë');
  await expect(panel.getByText('Closed', { exact: true })).toBeVisible();
  // The API settles nothing of one that is over
  await expect(panel.getByRole('button', { name: /Resolve Dispute|Escalate|Mark Under Review/ })).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page).toHaveURL('/admin/orders/disputes');
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await page.getByText('Half of the keys').click();
  await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-1');
  await expect(page.getByRole('dialog', { name: 'Half of the keys' }).getByRole('button', { name: 'Resolve Dispute' })).toBeVisible();
});

test('a dispute that cannot be read says so', async ({ page }) => {
  await as(page, '/admin/orders/disputes?dispute=dispute-404');

  await expect(page.getByRole('dialog', { name: 'Dispute' }).getByRole('alert')).toContainText("We couldn't load this dispute.");
});

test('the panel says the state that an admin has just given to a dispute', async ({ page }) => {
  let status = 'open';
  await as(page, '/admin/orders/disputes?dispute=dispute-1', {
    '/operations/disputes': () => ({ json: { disputes: [{ ...DISPUTE, status }] } }),
    '/operations/disputes/dispute-1': () => ({ json: { ...DETAIL, ...DISPUTE, status } }),
    'PATCH /operations/disputes/dispute-1/status': (body: { status: string }) => { status = body.status; return { json: { status } }; },
  });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });
  await panel.getByRole('button', { name: 'Escalate' }).click();

  await expect(panel.getByText('Escalated', { exact: true })).toBeVisible();
});

test('when another admin has settled it meanwhile, the panel says why it did not change and how it ended', async ({ page }) => {
  let isOver = false;
  await as(page, '/admin/orders/disputes?dispute=dispute-1', {
    '/operations/disputes/dispute-1': () => ({ json: isOver ? SETTLED : { ...DETAIL, ...DISPUTE } }),
    'PATCH /operations/disputes/dispute-1/status': () => { isOver = true; return { status: 409, json: { detail: 'Dispute is already resolved or closed' } }; },
  });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });
  await panel.getByRole('button', { name: 'Mark Under Review' }).click();

  await expect(page.getByText('Dispute is already resolved or closed')).toBeVisible();
  await expect(panel.getByText('They talked about it')).toBeVisible();
  await expect(panel.getByRole('button', { name: /Resolve Dispute|Escalate|Mark Under Review/ })).toHaveCount(0);
});

const SETTLED = {
  ...DETAIL, ...DISPUTE, description: 'Only two of the four', status: 'resolved',
  resolution: { type: 'partial_refund', notes: 'They talked about it', refund_amount: 12500, resolved_at: '2026-12-27T10:00:00' },
};

test('a dispute that another admin has settled is not settled again, even if the list is old', async ({ page }) => {
  await as(page, '/admin/orders/disputes', { '/operations/disputes/dispute-1': SETTLED });
  const row = page.getByRole('row').filter({ hasText: 'Half of the keys' });
  await expect(row).toContainText('Open');
  await row.click();
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel.getByText('Resolved', { exact: true }).first()).toBeVisible();
  await expect(panel.getByRole('button', { name: /Resolve Dispute|Escalate|Mark Under Review/ })).toHaveCount(0);
});

test('the panel has what the customer wrote, and how it ended: a long text in Discord sends here for the rest', async ({ page }) => {
  const long = `Only two of the four. ${'Ñandú'.repeat(200)}`;
  await page.setViewportSize({ width: 390, height: 844 });
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': { ...SETTLED, description: long } });
  const panel = page.getByRole('dialog', { name: 'Half of the keys' });

  await expect(panel.getByText(long)).toBeVisible();
  await expect(panel.getByText('They talked about it')).toBeVisible();
  await expect(panel).toContainText('12,500g');
  expect(await panel.getByText(long).evaluate((text) => text.scrollWidth <= text.clientWidth)).toBe(true);
});

test('the old address with a dispute goes to the new one, and Operations has nothing of them', async ({ page }) => {
  await as(page, '/admin/analytics/operations?dispute=dispute-1');
  await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-1');
  await expect(page.getByRole('dialog', { name: 'Half of the keys' })).toBeVisible();

  const { asked } = await as(page, '/admin/analytics/operations');
  await expect(page.getByRole('heading', { name: 'Late Orders', exact: true })).toBeVisible();
  await expect(page.getByRole('main').getByText(/dispute/i)).toHaveCount(0);
  expect(asked.filter(({ path }) => path === '/operations/disputes')).toEqual([]);
});

const MINE = {
  id: 'dispute-1', order_id: ID, order_number: 'WOW-0020', category: 'service_quality', subject: 'Half of the keys', description: 'Only two of the four', status: 'resolved',
  resolution_type: 'no_action', resolution_notes: 'They talked about it', refund_amount: null, discord_channel_id: null, created_at: '2026-12-26T10:00:00',
  updated_at: '2026-12-26T10:00:00', resolved_at: '2026-12-27T10:00:00',
};

test('the link of a dispute in Discord opens it for whoever is in it, and takes an admin to where it is settled', async ({ page }) => {
  await open(page, '/disputes?dispute=dispute-1', { answers: { '/operations/disputes/my': { disputes: [MINE] }, '/operations/disputes/dispute-1': SETTLED } });
  await expect(page.getByText('They talked about it')).toBeVisible();
  await expect(page).toHaveURL('/disputes');

  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await as(page, '/disputes?dispute=dispute-1');
  await expect(page).toHaveURL('/admin/orders/disputes?dispute=dispute-1');
});

test('the notice of how a dispute ended says it also to who had the page open before', async ({ page }) => {
  let isOver = false;
  await open(page, '/disputes', { answers: {
    '/operations/disputes/my': () => ({ json: { disputes: [isOver ? MINE : { ...MINE, status: 'open', resolution_type: null, resolution_notes: null, resolved_at: null }] } }),
    '/operations/disputes/dispute-1': () => ({ json: isOver ? SETTLED : { ...SETTLED, status: 'open', resolution: null } }),
    '/notifications': { notifications: [{
      id: 'n-1', title: 'Dispute Resolved: No Action', message: 'Your dispute has been resolved.', type: 'dispute_resolved', is_read: true,
      created_at: '2026-12-27T10:00:00', order_number: 'WOW-0020', url: '/disputes?dispute=dispute-1',
    }], total: 1, unread_count: 0 },
  } });
  await page.getByText('Half of the keys').click();
  await expect(page.getByRole('button', { name: '+ Add Evidence' })).toBeVisible();
  await page.getByRole('button', { name: 'Close' }).click();

  isOver = true;
  await page.getByRole('button', { name: 'Notifications' }).click();
  await page.getByRole('link', { name: 'Open', exact: true }).click();

  await expect(page.getByText('They talked about it')).toBeVisible();
  await expect(page.getByRole('button', { name: '+ Add Evidence' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByText('No Action Needed', { exact: true })).toBeVisible();  // and so does the list behind it
});

test('the link of a dispute opens one that is not among the last ones, and says so if it cannot be read', async ({ page }) => {
  const answers = { '/operations/disputes/my': { disputes: [] }, '/operations/disputes/dispute-1': SETTLED };
  await open(page, '/disputes?dispute=dispute-1', { answers });
  await expect(page.getByText('Only two of the four')).toBeVisible();
  await expect(page.getByText('They talked about it')).toBeVisible();

  await open(page, '/disputes?dispute=dispute-404', { answers });
  await expect(page.getByRole('alert')).toContainText("We couldn't load this dispute.");
  await page.getByRole('button', { name: 'Close' }).click();
  await expect(page.getByRole('alert')).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------ the page of an order

/** Each button of the page that opens a form, with an order that has it and something of the form. */
const FORMS: [string, object, string][] = [
  ['Record Payment', { ...ORDER, status: 'pending', gold_paid: 0 }, 'Gold that arrived'],
  ['Change Boosters Needed', { ...ORDER, status: 'pending', gold_paid: 0 }, 'They can change until'],
  ['Reject Payment', { ...ORDER, status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T11:00:00' }, 'The customer reads it.'],
  ['Change Status', ORDER, 'New Status'],
  ['Assign Booster', ORDER, '2 boosters available'],
  ['Reassign Booster', { ...ORDER, status: 'in_progress', booster_id: 'booster-1', booster_discord_username: 'Ana' }, 'New Booster'],
  ['Partly Done', { ...ORDER, status: 'in_progress', booster_id: 'booster-1', booster_discord_username: 'Ana' }, 'Decision'],
];

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const [name, order, says] of FORMS) {
    test(`the form of ${name} opens under the buttons of its order, on the screen of ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: order });
      const button = page.getByRole('main').getByRole('button', { name, exact: true }).first();  // a form can have one with its name
      await button.click();

      const form = page.locator('#order-form');
      await expect(form.getByText(says).first()).toBeVisible();
      await expect(button).toHaveAttribute('aria-expanded', 'true');
      const box = (await form.boundingBox())!;
      const there = (await button.boundingBox())!;
      expect(box.y, name).toBeGreaterThan(there.y);  // under it
      const details = (await page.getByRole('heading', { name: 'Order Details' }).boundingBox())!;
      expect(box.y + box.height, name).toBeLessThan(details.y);  // and before everything else
      await expect(form.getByText(says).first(), name).toBeInViewport({ ratio: 1 });
      // The list of the boosters can be longer than a phone: then it starts on the screen
      if (box.height < viewport.height - 200) await isOnTheScreen(form);
      expect(await fitsTheScreen(page)).toBe(true);
      await button.click();
      await expect(form).toHaveCount(0);
    });
  }
}

test('only one form is open at a time, and what was written in the other one is gone', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: { ...ORDER, status: 'in_progress', booster_id: 'booster-1', booster_discord_username: 'Ana' } });
  const press = (name: string) => page.getByRole('main').getByRole('button', { name, exact: true }).first().click();

  await press('Change Status');
  await page.getByLabel('Reason').fill('By mistake');
  await press('Partly Done');
  await expect(page.getByRole('heading', { name: 'Partly Done' })).toBeVisible();
  await expect(page.getByLabel('Reason')).toHaveValue('');
  await press('Reassign Booster');
  await expect(page.getByRole('heading', { name: 'Partly Done' })).toHaveCount(0);
  await expect(page.locator('#order-form')).toHaveCount(1);

  await press('Change Status');
  await expect(page.getByLabel('Reason')).toHaveValue('');

  // And with the keyboard: the form is the next thing after the buttons
  const button = page.getByRole('main').getByRole('button', { name: 'Change Status', exact: true }).first();
  await button.press('Enter');
  await expect(page.locator('#order-form')).toHaveCount(0);
  await button.press('Enter');
  await page.keyboard.press('Tab');
  await expect(page.getByLabel('New Status')).toBeFocused();
});

test('a form that is saved late does not close the one that was opened meanwhile', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: { ...ORDER, status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T11:00:00' } });
  let answer = () => {};
  const waits = new Promise<void>((resolve) => { answer = resolve; });
  await page.route((url) => url.pathname === `/admin/orders/${ID}/reject-payment`, async (route) => { await waits; await route.fulfill({ json: {} }); });
  const press = (name: string) => page.getByRole('main').getByRole('button', { name, exact: true }).first().click();

  await press('Reject Payment');
  await page.getByLabel('Reason').fill('It did not come');
  await page.locator('#order-form').getByRole('button', { name: 'Reject Payment' }).click();
  await press('Change Status');
  await page.getByLabel('Reason').fill('By mistake');
  answer();

  await expect(page.getByText('Payment rejected')).toBeVisible();
  await expect(page.getByLabel('Reason')).toHaveValue('By mistake');
});

test('a review that ends in another booster opens the form of the booster with the reason', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`, {
    [`/orders/${ID}`]: { ...ORDER, status: 'in_progress', booster_id: 'booster-1', booster_discord_username: 'Ana' },
    [`POST /admin/orders/${ID}/review-partial-completion`]: {},
  });
  await page.getByRole('main').getByRole('button', { name: 'Partly Done' }).click();
  await page.getByText('Reassign to Another Booster').click();
  await page.getByLabel(/Reason/).fill('She is ill');
  await page.getByRole('button', { name: 'Choose the Booster' }).click();

  await expect(page.getByRole('heading', { name: 'Reassign Booster' })).toBeVisible();
  await expect(page.getByLabel('Reason')).toHaveValue('She is ill');
});

test('the page of an order is called by its number, and never by its inner code', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`);

  await expect(page.getByRole('main').getByRole('heading', { name: 'WOW-0020' })).toBeVisible();
  await expect(page.locator('body')).toContainText('Admin>Orders>WOW-0020');
  await expect(page).toHaveTitle(/^WOW-0020/);
  await expect(page.getByText(/00000000[- ]0000/)).toHaveCount(0);

  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: () => ({ status: 500, json: { detail: 'No' } }) });
  await expect(page.getByRole('main').getByRole('alert')).toBeVisible();
  await expect(page.getByText(/00000000[- ]0000/)).toHaveCount(0);  // nor while it is not known
});

for (const where of ['its page', 'the panel of the list'] as const) {
  test(`a team is one row for each booster, with their name, role, gold and if it is paid: ${where}`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await as(page, where === 'its page' ? `/admin/orders/${ID}` : '/admin/orders', { [`/orders/${ID}`]: TEAM, 'GET /orders/': { orders: [TEAM], total: 1, page: 1, page_size: 100 } });
    if (where !== 'its page') await page.getByRole('row').filter({ hasText: 'WOW-0020' }).click();
    const rows = page.getByRole('list', { name: 'Team' }).getByRole('listitem');

    await expect(rows).toHaveText([
      new RegExp(`${LONG}.*Leader · Tank.*8,125g.*Paid`), /Bea.*Healer.*8,125g.*Not paid yet/, /Cid.*Melee DPS.*8,125g.*Paid/, /Dan.*Ranged DPS.*1,250,000g.*Not paid yet/,
    ]);
    await expect(page.getByText('Bea', { exact: true })).toHaveCount(1);
    await expect(page.getByText('Booster Payments')).toHaveCount(0);
    for (const row of await rows.all()) {
      expect(await row.evaluate((one) => [...one.querySelectorAll('*'), one].every((part) => part.scrollWidth <= part.clientWidth + 1 || getComputedStyle(part).display === 'inline'))).toBe(true);
    }
  });
}

test('the order of one booster has one row too, and one without anybody has none', async ({ page }) => {
  const solo = { ...ORDER, status: 'completed', booster_id: 'booster-1', booster_discord_username: 'Ana', order_boosters: [place(1, 'Ana', 'lead', null)] };
  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: solo });
  await expect(page.getByRole('list', { name: 'Booster' }).getByRole('listitem')).toHaveText([/^Ana\s*8,125g\s*Not paid yet$/]);  // they lead nobody
  await expect(page.getByText('Assigned Booster')).toHaveCount(0);

  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: { ...solo, order_boosters: [] } });  // from before there were places
  await expect(page.getByRole('list', { name: 'Booster' }).getByRole('listitem')).toHaveText(['Ana']);

  await as(page, `/admin/orders/${ID}`);
  await expect(page.getByRole('heading', { name: 'Order Details' })).toBeVisible();
  await expect(page.getByRole('list', { name: 'Booster' })).toHaveCount(0);
});

test('a team that plays says the gold of each one in the panel that changes it', async ({ page }) => {
  const playing = { ...TEAM, status: 'in_progress', assembly_status: 'in_progress', required_boosters: 2, order_boosters: [
    place(1, 'Ana', 'lead', 'tank', { status: 'active', payout_amount: 16250 }), place(2, 'Bea', 'healer', 'healer', { status: 'active', payout_amount: 16250, payment_status: 'paid' }),
  ] };
  const member = (n: number, name: string, role: string, plays: string) => ({
    id: `place-${n}`, booster_id: `booster-${n}`, name, role, plays, status: 'active', mine: false, delivery: null, problem: null,
  });
  await as(page, `/admin/orders/${ID}`, { [`/orders/${ID}`]: playing, [`/orders/${ID}/team`]: {
    leader: false, manager: true, admin: true, required: 2, status: 'in_progress', deadline: null, free: null, candidates: [],
    members: [member(1, 'Ana', 'lead', 'tank'), member(2, 'Bea', 'healer', 'healer')],
  } });
  const team = page.getByRole('region', { name: 'Order team' });

  await expect(team.locator('div.rounded-lg').filter({ hasText: 'Ana' })).toHaveText(/Ana.*Leader · Tank.*16,250g\s*Not done yet/);
  await expect(team.locator('div.rounded-lg').filter({ hasText: 'Bea' })).toHaveText(/Bea.*Healer.*16,250g\s*Paid/);
  await expect(page.getByText('Bea', { exact: true })).toHaveCount(1);
});

// ------------------------------------------------------------------------------------------------- the numbers

test('the three numbers are in Command Center, with the orders by status', async ({ page }) => {
  const { asked } = await as(page, '/admin');
  const numbers = page.getByRole('region', { name: 'Key Metrics' });

  for (const name of ['Total Orders', 'Today', 'Platform Earnings']) await expect(numbers.getByText(name, { exact: true }).first()).toBeVisible();
  await expect(numbers).toContainText('78,750g');
  await expect(numbers.getByRole('list', { name: 'Orders by Status' }).getByRole('listitem')).toHaveText([/^Pending\s*3$/, /^Completed\s*20$/, /^Cancelled\s*2$/]);
  expect(asked.some(({ path }) => path === '/admin/stats')).toBe(true);
});

for (const path of ['/admin/orders', '/admin/analytics/operations', `/admin/orders/${ID}`]) {
  test(`${path} neither has the three numbers nor asks for them`, async ({ page }) => {
    const { asked } = await as(page, path);
    await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(asked.map((one) => one.path)).not.toContain('/admin/stats');
    expect(asked.map((one) => one.path)).not.toContain('/analytics/revenue');
    await expect(page.getByText('Platform Earnings')).toHaveCount(0);
  });
}

test('the address of Stats Overview sends to Command Center, and the menu does not have it', async ({ page }) => {
  await as(page, '/admin/stats');

  await expect(page).toHaveURL('/admin');
  await expect(page.getByRole('region', { name: 'Key Metrics' })).toBeVisible();
  await expect(page.getByText('Stats Overview')).toHaveCount(0);
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`the guide shows the numbers on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await as(page, '/admin', {}, { ...ADMIN, has_seen_walkthrough: false });
    const box = page.getByText('3 of 4').locator('../..');
    await page.getByRole('button', { name: 'Next' }).click();
    await page.getByRole('button', { name: 'Next' }).click();

    await expect(box.getByRole('heading', { name: 'Key Metrics' })).toBeVisible();
    await expect(box).toContainText('In Command Center');  // the guide opens from any page, and they are only there
    await expect(page.getByRole('region', { name: 'Key Metrics' }).getByText('Total Orders')).toBeInViewport({ ratio: 1 });
    const { x, y, width, height } = (await box.boundingBox())!;
    expect([x >= 0, y >= 0, x + width <= viewport.width, y + height <= viewport.height]).toEqual([true, true, true, true]);
  });
}

// ------------------------------------------------------------------------------------- which booster to assign

test('Assign Booster says how many points came from each thing, and what nobody knows yet', async ({ page }) => {
  await as(page, `/admin/orders/${ID}`);
  await page.getByRole('main').getByRole('button', { name: 'Assign Booster' }).click();
  const rows = page.getByRole('list', { name: 'Recommended boosters' }).getByRole('listitem');

  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText('91 points');
  for (const said of ['Specialty 35', 'Rating 24', 'Workload 20', 'Response 12']) await expect(rows.nth(0)).toContainText(said);
  await expect(rows.nth(0)).not.toContainText('Not known yet');
  await expect(rows.nth(1)).toContainText('60 points');
  await expect(rows.nth(1)).toContainText('Not known yet: specialty, rating, response');
  await expect(rows.nth(2)).toContainText('At capacity');
  await expect(rows.nth(2).getByRole('button', { name: 'Assign' })).toBeDisabled();
});

test('Operations explains the points with the real ones, and who would be first for each kind of order', async ({ page }) => {
  const kinds: (string | null)[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname === '/operations/booster-recommendations') kinds.push(url.searchParams.get('category'));
  });
  await as(page, '/admin/analytics/operations');
  const block = page.getByRole('region', { name: 'Booster Recommendation Algorithm' });

  for (const { name, points: most, about } of FACTORS) await expect(block.getByRole('term').filter({ hasText: name })).toHaveText(new RegExp(`${name}\\s*${most} points`)), await expect(block).toContainText(about);
  await expect(block).toContainText('The best possible is 100. What nobody knows yet gives 50% of its points.');
  await expect(block).toContainText('4.0 stars');
  await expect(block).toContainText('5 orders');
  await expect(block).not.toContainText(/Availability|Fallback/);
  const rows = block.getByRole('list', { name: 'Recommended boosters' }).getByRole('listitem');
  await expect(rows.nth(0)).toContainText('Specialty 35');
  await expect(rows.getByRole('button')).toHaveCount(0);  // there is no order to assign

  await block.getByLabel('Kind of order').selectOption('PvP');
  await expect.poll(() => kinds.slice(-2)).toEqual(['mythic_plus', 'pvp']);
});

test('without anybody available the page says so', async ({ page }) => {
  await as(page, '/admin/analytics/operations', { '/operations/booster-recommendations': { ...RANKING, recommendations: [] } });

  await expect(page.getByRole('region', { name: 'Booster Recommendation Algorithm' })).toContainText('No boosters available');
});

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const [path, says] of [['/admin', 'Pending Orders'], ['/admin/orders/disputes', 'Half of the keys'], ['/admin/analytics/operations', '91 points'], [`/admin/orders/${ID}`, 'Order Details']]) {
    test(`nothing goes over the edge on ${size}: ${path}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await as(page, path, { [`/orders/${ID}`]: TEAM });
      await expect(page.getByRole('main').getByText(says).first()).toBeVisible();
      expect(await fitsTheScreen(page)).toBe(true);
      // The tables move sideways inside their own box
      expect(await page.getByRole('main').evaluate((main) => main.scrollWidth <= main.clientWidth)).toBe(true);
    });
  }
}

// --------------------------------------------------------------------------------------------- the answers of a dispute

const OPENED = { ...DETAIL, ...DISPUTE, description: 'Only two of the four', customer: DETAIL.customer, booster: DETAIL.booster, resolution: null };
const OWNER = { ...ADMIN, is_owner: true };  // the other admin of this file does not manage the users
const settle = (page: Page) => page.getByRole('dialog', { name: 'Half of the keys' });

test('a dispute bans nobody and has no priority, and the admins read which of them opened it for the customer', async ({ page }) => {
  await as(page, '/admin/orders/disputes', { '/operations/disputes/dispute-1': { ...OPENED, opened_by: { id: 'admin-2', name: LONG } } });
  await expect(page.getByRole('row').filter({ hasText: 'Half of the keys' })).toBeVisible();
  await expect(page.getByText(/priority/i)).toHaveCount(0);
  await page.getByRole('row').filter({ hasText: 'Half of the keys' }).click();

  await expect(settle(page)).toContainText(`Opened By${LONG}, for the customer`);
  await expect(settle(page).locator('select[name=resolution_type] option')).toHaveText([
    'Choose the resolution', 'Full Refund', 'Partial Refund', 'Redo Service', 'Booster Warning', 'No Action Needed',
  ]);
  await expect(page.getByText(/priority/i)).toHaveCount(0);
});

test('one that the customer opened does not say who did', async ({ page }) => {
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': { ...OPENED, opened_by: null } });

  await expect(settle(page)).toContainText('Only two of the four');
  await expect(settle(page)).not.toContainText('Opened By');
});

for (const width of [390, 768, 1366]) {
  test(`after a warning, its notice leads to that booster in Users, where they are banned, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    const ana = { id: 'booster-1', discord_id: '7', discord_username: 'Ana', discord_avatar: null, role: 'booster', roles: ['customer', 'booster'], is_banned: false, is_available: true, total_completed: 3, average_rating: null, advertiser_tier: 'bronze', created_at: '2026-12-01T10:00:00', affiliate: null };
    await as(page, '/admin/orders/disputes?dispute=dispute-1', {
      '/operations/disputes/dispute-1': OPENED, 'POST /operations/disputes/dispute-1/resolve': { message: 'Dispute resolved', resolution_type: 'booster_warning', refund_amount: null },
      '/admin/users': [{ ...ana, id: 'other', discord_username: 'Bea' }, ana],
    }, OWNER);
    await settle(page).locator('select[name=resolution_type]').selectOption('Booster Warning');
    await settle(page).locator('textarea[name=resolution_notes]').fill('They never came');
    await answers(page);

    const notice = page.locator('[data-sonner-toast]').filter({ hasText: 'Dispute resolved' });
    await expect(notice).toContainText('Ana got a warning, and can still take orders. To stop them, ban them in Users.');
    await expect.poll(async () => {  // it comes in from the right, and does not touch the edge of a phone
      const { x, width: wide } = (await notice.boundingBox())!;
      return [x >= 16, x + wide <= width - 16];
    }).toEqual([true, true]);
    await notice.getByRole('link', { name: 'Open Ana in Users' }).click();

    await expect(page.getByRole('dialog', { name: 'Ana' }).getByRole('button', { name: 'Ban User' })).toBeVisible();
    await expect(page).toHaveURL('/admin/people/users');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);  // it is opened once
  });
}

test('any other answer has a notice without a link, and so has a warning for who does not manage the users', async ({ page }) => {
  const settled = { '/operations/disputes/dispute-1': OPENED, 'POST /operations/disputes/dispute-1/resolve': { message: 'Dispute resolved', resolution_type: 'x', refund_amount: null } };
  for (const [how, user, says] of [
    ['No Action Needed', OWNER, 'Dispute resolved'],
    ['Booster Warning', ADMIN, 'Dispute resolvedAna got a warning, and can still take orders. An admin who manages the users can ban them.'],
  ] as const) {
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await open(page, '/admin/orders/disputes?dispute=dispute-1', { user, answers: { ...ANSWERS, '/operations/disputes': { disputes: [DISPUTE], total: 1 }, ...settled } });
    await settle(page).locator('select[name=resolution_type]').selectOption(how);
    await settle(page).locator('textarea[name=resolution_notes]').fill('They talked about it');
    await answers(page);

    const notice = page.locator('[data-sonner-toast]').filter({ hasText: 'Dispute resolved' });
    await expect(notice.locator('[data-content]')).toHaveText(says);
    await expect(notice.getByRole('link')).toHaveCount(0);
  }
});

test('the notice of a warning is of the dispute that was answered, also if another one is open when the answer comes', async ({ page }) => {
  await as(page, '/admin/orders/disputes?dispute=dispute-1', {
    '/operations/disputes/dispute-1': OPENED, '/operations/disputes/dispute-2': { ...OPENED, id: 'dispute-2', subject: 'Another one', booster: { id: 'booster-2', name: 'Bruno' } },
  }, OWNER);
  let answer = () => {};
  const waits = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('**/operations/disputes/dispute-1/resolve', async (route) => {
    await waits;
    await route.fulfill({ json: { message: 'Dispute resolved', resolution_type: 'booster_warning', refund_amount: null } });
  });
  await settle(page).locator('select[name=resolution_type]').selectOption('Booster Warning');
  await settle(page).locator('textarea[name=resolution_notes]').fill('They never came');
  await answers(page);
  await page.evaluate(() => { history.pushState({}, '', '?dispute=dispute-2'); dispatchEvent(new PopStateEvent('popstate')); });
  await expect(page.getByRole('dialog', { name: 'Another one' })).toContainText('Bruno');
  answer();

  const notice = page.locator('[data-sonner-toast]').filter({ hasText: 'Dispute resolved' });
  await expect(notice).toContainText('Ana got a warning');
  await expect(notice.getByRole('link', { name: 'Open Ana in Users' })).toHaveAttribute('href', '/admin/people/users?user=booster-1');
});

for (const [name, affiliate, says] of [
  ['owes', { balance: 0, owes: 5_000 }, 'Owes 5,000g, of commissions that were taken back after they had used them. It comes off their next ones.'], ['has a balance', { balance: 7_500, owes: 0 }, '7,500g'],
] as const) {
  test(`in Users an admin reads what an affiliate who ${name} has`, async ({ page }) => {
    const ana = { id: 'booster-1', discord_id: '7', discord_username: 'Ana', discord_avatar: null, role: 'customer', roles: ['customer'], is_banned: false, is_available: true, total_completed: 0, average_rating: null, advertiser_tier: 'bronze', created_at: '2026-12-01T10:00:00', affiliate };
    await as(page, '/admin/people/users?user=booster-1', { '/admin/users': [ana, { ...ana, id: 'other', discord_username: 'Bea', affiliate: null }] }, OWNER);
    const panel = page.getByRole('dialog', { name: 'Ana' });

    await expect(panel).toContainText('Affiliate Balance');
    await expect(panel).toContainText(says);
    if (affiliate.owes) await expect(panel.getByText(says)).toHaveClass(/text-red-400/);  // as they read it on their own page
    else await expect(panel).not.toContainText('Owes');
    if (!affiliate.owes) await expect(panel.getByRole('button', { name: 'Forgive Debt' })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await page.getByRole('row').filter({ hasText: 'Bea' }).click();
    await expect(page.getByRole('dialog', { name: 'Bea' })).not.toContainText('Affiliate');
  });
}

// ----------------------------------------------------------------------------------------- what an affiliate owes

const DEBTOR = {
  id: 'booster-1', discord_id: '7', discord_username: LONG, discord_avatar: null, role: 'customer', roles: ['customer'], is_banned: false, is_available: true, total_completed: 0, average_rating: null,
  advertiser_tier: 'bronze', created_at: '2026-12-01T10:00:00', affiliate: { balance: 0, owes: 1_250_000 },
};
const forgive = (page: Page) => page.getByRole('dialog', { name: LONG }).getByRole('button', { name: 'Forgive Debt' });
const FORGIVES = 'POST /admin/users/booster-1/forgive-debt';

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`an admin of the payments forgives what an affiliate owes, with a reason and after one question, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    let debtor = DEBTOR;
    const { asked } = await as(page, '/admin/people/users?user=booster-1', {
      '/admin/users': () => ({ json: [debtor] }), [FORGIVES]: () => { debtor = { ...DEBTOR, affiliate: { balance: 0, owes: 0 } }; return { json: { forgiven: 1_250_000 } }; },
    }, OWNER);
    const sent = () => asked.filter(({ method }) => method === 'POST');
    await forgive(page).click();
    const question = page.getByRole('alertdialog', { name: 'Forgive Debt?' }), yes = question.getByRole('button', { name: 'Forgive Debt' });

    await expect(question).toContainText(`${LONG} owes 1,250,000g as an affiliate. This clears the whole debt, and they keep their next commissions. They are told, and read the reason. This cannot be undone.`);
    await expect(yes).toBeDisabled();
    await question.getByLabel('Reason').fill('   ');
    await expect(yes).toBeDisabled();
    await isOnTheScreen(yes);
    expect(await fitsTheScreen(page)).toBe(true);
    await question.getByRole('button', { name: 'Cancel' }).click();
    await expect(question).toHaveCount(0);
    expect(sent()).toEqual([]);

    await forgive(page).click();
    await expect(question.getByLabel('Reason')).toHaveValue('');  // what was written before was of the other time
    await question.getByLabel('Reason').fill(' We cancelled that order by mistake ');
    await yes.click();

    await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Debt of 1,250,000g forgiven' })).toContainText(`${LONG} owes nothing now`);
    await expect(question).toHaveCount(0);
    expect(sent().map(({ path, body }) => [path, body])).toEqual([['/admin/users/booster-1/forgive-debt', { owes: 1_250_000, reason: 'We cancelled that order by mistake' }]]);
    await expect(page.getByRole('dialog', { name: LONG })).toContainText('Affiliate Balance');
    await expect(page.getByRole('dialog', { name: LONG })).not.toContainText('Owes');
    await expect(forgive(page)).toHaveCount(0);
  });
}

test('a debt that changed meanwhile is not forgiven, and the panel says how much it is now', async ({ page }) => {
  const why = `${LONG} owes 3,000g now, and not 1,250,000g. Look at it again before you forgive it.`;
  let debtor = DEBTOR;
  await as(page, '/admin/people/users?user=booster-1', {
    '/admin/users': () => ({ json: [debtor] }), [FORGIVES]: () => { debtor = { ...DEBTOR, affiliate: { balance: 0, owes: 3_000 } }; return { status: 409, json: { detail: why } }; },
  }, OWNER);
  await forgive(page).click();
  const question = page.getByRole('alertdialog', { name: 'Forgive Debt?' });
  await question.getByLabel('Reason').fill('By mistake');
  await question.getByRole('button', { name: 'Forgive Debt' }).click();

  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Failed to forgive the debt' })).toContainText(why);
  await expect(question).toHaveCount(0);
  await expect(page.getByRole('dialog', { name: LONG })).toContainText('Owes 3,000g');
});

for (const saved of [false, true]) {
  test(`when the answer is lost, the question ${saved ? 'goes away with the debt' : 'stays with its reason while they owe the same'}`, async ({ page }) => {
    let debtor = DEBTOR;
    await as(page, '/admin/people/users?user=booster-1', {
      '/admin/users': () => ({ json: [debtor] }),
      [FORGIVES]: () => { if (saved) debtor = { ...DEBTOR, affiliate: { balance: 0, owes: 0 } }; return { status: 502, body: 'Bad Gateway' }; },
    }, OWNER);
    await forgive(page).click();
    const question = page.getByRole('alertdialog', { name: 'Forgive Debt?' });
    await question.getByLabel('Reason').fill('By mistake');
    await question.getByRole('button', { name: 'Forgive Debt' }).click();

    await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'It may be forgiven already' })).toContainText('Look at what they owe before you try again.');
    if (saved) {
      await expect(question).toHaveCount(0);
      await expect(page.getByRole('dialog', { name: LONG })).not.toContainText('Owes');
    } else {
      await expect(question.getByRole('button', { name: 'Forgive Debt' })).toBeEnabled();
      await expect(question.getByLabel('Reason')).toHaveValue('By mistake');
    }
  });
}

test('an admin adds files to a dispute that goes on, and not to one that is over', async ({ page }) => {
  await as(page, '/admin/orders/disputes?dispute=dispute-1', { '/operations/disputes/dispute-1': SETTLED });
  const evidence = page.getByRole('dialog').getByText(/^Evidence \(\d+\)$/), add = page.getByRole('dialog').getByLabel('Add Evidence');
  await expect(evidence).toBeVisible();
  await expect(add).toHaveCount(0);

  await as(page, '/admin/orders/disputes?dispute=dispute-1');
  await expect(evidence).toBeVisible();
  await expect(add).toBeEnabled();
});

for (const [who, admin, says] of [
  ['without the permission of the payments', { admin_permissions: ['MANAGE_USERS'] }, 'An admin who has Manage Payments too can forgive it here. The owner of the website can give you “Manage Payments” in Users.'],
  ['of their own', { id: 'booster-1', admin_permissions: ['MANAGE_USERS', 'MANAGE_PAYMENTS'] }, 'Another admin who has Manage Payments too can forgive it here.'],
] as const) {
  test(`an admin does not forgive a debt ${who}, and reads who does`, async ({ page }) => {
    await as(page, '/admin/people/users?user=booster-1', { '/admin/users': [DEBTOR] }, { ...ADMIN, ...admin });
    const panel = page.getByRole('dialog', { name: LONG });

    await expect(panel).toContainText('Owes 1,250,000g');
    await expect(panel).toContainText(says);
    await expect(forgive(page)).toHaveCount(0);
  });
}
