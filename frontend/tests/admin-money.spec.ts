import { readFileSync } from 'node:fs';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { ADMIN, LONG, manyOfEach, nothingYet, payout } from './panel-lists-data';
import { SCREENS, open } from './shop';

/** The money of the admins: what each page of payouts says and does is the same for the boosters and for the advertisers, a figure is a dash until it
 *  is known, and a part of a page with nothing says it in one line. The API is mocked. */

const BOSS = { ...ADMIN, is_owner: true };
const main = (page: Page) => page.getByRole('main');
const go = (page: Page, path: string, more: object = {}, all: object = manyOfEach().answers) => open(page, path, { user: BOSS, answers: { ...all, ...more } });
const region = (page: Page, name: string) => page.getByRole('region', { name });
const panel = (page: Page, name: string | RegExp = 'Payout Detail') => page.getByRole('dialog', { name });
const queue = (page: Page) => page.getByRole('list', { name: 'Payout Queue' });
/** The number under its name, in a card of figures. */
const figure = (where: Page | Locator, name: string) => where.getByText(name, { exact: true }).locator('xpath=../following-sibling::*[1]');
const failed = () => ({ status: 500, json: { detail: 'No' } });
async function file(page: Page): Promise<string[]> {
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  return readFileSync(await (await download).path(), 'utf8').split('\r\n');
}

const total = (name: string, unpaid: number, more: object = {}) => ({
  booster_id: `b-${name}`, booster_name: name, booster_avatar: null, total_earnings: 90000, total_paid: 90000 - unpaid, total_unpaid: unpaid, pending_payout: 0, order_count: 4, unpaid_order_ids: [], ...more,
});
const earning = (n: number, more: object = {}) => ({
  order_id: `o-${n}`, order_booster_id: `ob-${n}`, order_number: `WOW-000${n}`, status: 'completed', service_name: 'Mythic+ 10', booster_id: 'b-1', booster_name: 'Ana', booster_avatar: null, gold_paid: 100000,
  booster_earnings: 65000, paid_out: 0, unpaid: 65000, payment_status: 'unpaid', payout_status: null, required_boosters: 1, created_at: '2026-12-20T10:00:00', completed_at: null, ...more,
});
const PREPARED = payout(2, { status: 'pending', sent_at: null, confirmed_at: null });

/** What is different in each page: where it is, whose it is, and the answers of its API. */
const PAGES = {
  booster: {
    path: '/admin/payments/booster', who: 'Bea', earnings: '/admin/booster-earnings', api: '/booster-payments', none: 'No boosters to pay',
    active: (...rows: object[]) => ({ '/booster-payments/queue': { queue: manyOfEach().answers['/booster-payments/queue'].queue, active_payments: rows } }),
    paid: { '/admin/booster-earnings': { orders: [], booster_totals: [total('Ana', 0)] } }, owed: { '/admin/booster-earnings': { orders: [], booster_totals: [total('Ana', 15000)] } },
  },
  advertiser: {
    path: '/admin/payments/advertiser', who: 'Bruno', earnings: '/admin/advertiser-earnings', api: '/advertiser-payments', none: 'No advertisers to pay',
    active: (...rows: object[]) => ({ '/advertiser-payments/open': { payments: rows, total: rows.length } }),
    paid: { '/admin/advertiser-earnings': { orders: [], advertisers: [{ id: 'a-1', discord_username: 'Bruno', total_earnings: 90000, total_paid: 90000, unpaid: 0, had: 0, waiting: 0, waiting_order_ids: [], completed_orders: 3 }] } },
    owed: {},
  },
} as const;
const KINDS = ['booster', 'advertiser'] as const;

for (const kind of KINDS) {
  const { path, who, earnings, api, none, active, paid, owed } = PAGES[kind];

  test(`the figures of the payouts of each ${kind} are a dash until they are known, and red only if somebody is owed gold`, async ({ page }) => {
    let answer = () => {};
    const waits = new Promise<void>((resolve) => { answer = resolve; });
    await go(page, '/privacy', owed);
    await page.route((url) => url.pathname === earnings, async (route) => { await waits; await route.fallback(); });
    await page.goto(path);

    for (const name of ['Total Unpaid', 'Total Paid']) await expect(figure(main(page), name), name).toHaveText('—');
    answer();
    await expect(figure(main(page), 'Total Unpaid')).toHaveText(/^\d[\d,]+g$/);
    await expect(figure(main(page), 'Total Unpaid').locator('span').first()).toHaveClass(/text-red-400/);

    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await go(page, path, paid);
    await expect(figure(main(page), 'Total Unpaid')).toHaveText('0g');
    await expect(figure(main(page), 'Total Unpaid').locator('span').first()).not.toHaveClass(/red/);
    await expect(figure(main(page), 'Total Paid')).toHaveText('90,000g');
  });

  test(`a payout of ${kind === 'booster' ? 'a' : 'an'} ${kind} that is started and not sent is only in Active Payouts, where the addon sends it`, async ({ page }) => {
    await go(page, path, active(PREPARED, payout(3, { status: 'awaiting_confirmation', confirmed_at: null })));
    const card = region(page, 'Active Payouts');

    await expect(card.getByRole('listitem').filter({ hasText: who })).toHaveCount(2);
    await expect(card).toContainText('1 payout waiting to be sent. The in-game addon mails the gold of each open payout.');
    await expect(card.getByRole('button', { name: 'Copy for the Addon' })).toBeVisible();
    await expect(card.getByRole('button', { name: 'Paste the Addon Code' })).toBeVisible();
    await expect(main(page).getByRole('heading', { name: 'Payouts to Send' })).toHaveCount(0);
    await expect(queue(page).getByRole('button', { name: 'Manage' })).toHaveCount(0);
    if (kind === 'booster') await expect(queue(page)).not.toContainText('Bea');  // she waits for no more than that

    // Without any, what was sent can still be said: its code can have run out meanwhile
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await go(page, path, active());
    await expect(card).toContainText('No payouts waiting to be sent. The in-game addon mails the gold of each open payout.');
    await expect(card.getByRole('button', { name: 'Paste the Addon Code' })).toBeVisible();
    await expect(card.getByRole('button', { name: 'Copy for the Addon' })).toHaveCount(0);
  });

  test(`to pay ${kind === 'booster' ? 'a' : 'an'} ${kind} begins with Start Payout, and ends in the panel of the payout with its code and its steps`, async ({ page }) => {
    let rows: object[] = [];
    const { asked } = await go(page, path, {
      ...(kind === 'booster' ? { '/booster-payments/queue': () => ({ json: { queue: manyOfEach().answers['/booster-payments/queue'].queue, active_payments: rows } }) }
        : { '/advertiser-payments/open': () => ({ json: { payments: rows, total: rows.length } }) }),
      [`POST ${api}/initiate`]: () => { rows = [payout(9, { status: 'pending', sent_at: null, confirmed_at: null })]; return { json: { id: 'payout-9', payment_code: 'PAY-NEW12345' } }; },
    });
    await queue(page).getByRole('listitem').first().getByRole('button', { name: 'Start Payout' }).click();
    const form = panel(page, /^Start Payout: /);
    await expect(form.getByText('Unpaid', { exact: true })).toBeVisible();
    await form.getByRole('button', { name: 'Start Payout' }).click();

    await expect(panel(page)).toContainText('PAY-NEW12345');
    await expect(panel(page)).toContainText(`Discord sends them the code, and they confirm the payout with it in ${kind === 'booster' ? 'Earnings' : 'Payouts'}.`);
    await expect(panel(page).getByRole('list', { name: 'Steps' }).getByRole('listitem')).toHaveText([/^Started.*by Boss$/, /^Sent.*Pending$/, /^Confirmed.*Pending$/]);
    await expect(panel(page).getByRole('button', { name: 'Mark as Sent' })).toHaveClass(/btn-primary/);
    await expect(panel(page).getByRole('button', { name: 'Cancel Payout' })).toHaveClass(/btn-danger/);
    expect(asked.filter(({ method }) => method === 'POST').map((one) => one.path)).toEqual([`${api}/initiate`]);
    await expect(page.getByText(/initiat|generate code|pay now/i)).toHaveCount(0);
  });

  test(`the codes of several payouts of ${kind}s are where they were started`, async ({ page }) => {
    const results = [
      { [`${kind}_id`]: 'x', [`${kind}_name`]: 'Ana', success: true, payment_id: 'p-1', payment_code: 'PAY-AAAA1111', error: null },
      { [`${kind}_id`]: 'y', [`${kind}_name`]: LONG, success: true, payment_id: 'p-2', payment_code: 'PAY-BBBB2222', error: null },
      { [`${kind}_id`]: 'z', [`${kind}_name`]: null, success: false, payment_id: null, payment_code: null, error: 'They have a payout already' },
    ];
    await go(page, path, { [`POST ${api}/initiate-bulk`]: { results } });
    await page.getByRole('checkbox', { name: 'Select All' }).check();
    const many = await queue(page).getByRole('listitem').count();
    await page.getByRole('button', { name: `Start Selected (${many})` }).click();

    await expect(page.locator('[data-sonner-toast]')).toHaveText(/^2 payouts started1 payout did not start: the list under the queue says why/);
    const list = region(page, 'Selected Payouts').getByRole('listitem');
    await expect(list).toHaveText([/Ana.*PAY-AAAA1111/, new RegExp(`${LONG}.*PAY-BBBB2222`), /Not started: They have a payout already$/]);
    await expect(page.getByRole('checkbox', { name: 'Select All' })).not.toBeChecked();
  });

  test(`when no payout of the ${kind}s could start, no notice says that it went well, and the list says who and why`, async ({ page }) => {
    await go(page, path, {
      // The API does not say the name of who was refused
      [`POST ${api}/initiate-bulk`]: ({ items }: any) => ({ json: { results: items.map((one: any) => ({ [`${kind}_id`]: one[`${kind}_id`], [`${kind}_name`]: null, success: false, payment_id: null, payment_code: null, error: 'Boss opened a payout of 15,000g' })) } }),
    });
    await page.getByRole('checkbox', { name: 'Select All' }).check();
    const names = await queue(page).getByRole('listitem').locator('.font-medium').allTextContents();
    await page.getByRole('button', { name: `Start Selected (${names.length})` }).click();

    await expect(page.locator('[data-sonner-toast]')).toHaveText(/^No payouts started/);
    await expect(page.locator('[data-sonner-toast]')).toHaveAttribute('data-type', 'error');
    await expect(region(page, 'Selected Payouts').getByRole('listitem')).toHaveText(names.map((name) => `${name}Not started: Boss opened a payout of 15,000g`));
  });

  test(`the form that starts the payout of ${kind === 'booster' ? 'a' : 'an'} ${kind} sends the orders of the gold that it shows, also if more is owed meanwhile`, async ({ page }) => {
    let isLater = false;
    const { asked, tells } = await go(page, path, {
      '/booster-payments/queue': () => ({ json: { queue: [{
        booster_id: 'b-1', booster_name: 'Ana', booster_discord_id: '1', total_unpaid_gold: isLater ? 35000 : 15000, order_count: 1, problem: null,
        unpaid_orders: ['o-1', ...(isLater ? ['o-2'] : [])].map((id, n) => ({ order_ids: [id], order_number: `WOW-000${n + 1}`, run_number: null, payout_amount: n ? 20000 : 15000, completed_at: null })),
      }], active_payments: [] } }),
      '/admin/advertiser-earnings': () => ({ json: { orders: [], advertisers: [{
        id: 'a-1', discord_username: 'Bruno', completed_orders: 1, total_earnings: 90000, total_paid: 0, unpaid: 35000, had: 0, waiting: isLater ? 35000 : 15000, waiting_order_ids: isLater ? ['o-1', 'o-2'] : ['o-1'],
      }] } }),
      [`POST ${api}/initiate`]: () => ({ status: 409, json: { detail: 'Boss opened a payout of 15,000g: Open Active Payouts' } }),
    });
    await queue(page).getByRole('button', { name: 'Start Payout' }).click();
    const form = panel(page, /^Start Payout: /);
    await expect(form).toContainText('Unpaid15,000g');
    isLater = true;
    await tells('order_update', { order_id: 'o-2', status: 'completed' });
    await expect(queue(page)).toContainText('35,000g');

    // It is one reading: the gold, what it is for and what is sent
    await expect(form).toContainText('Unpaid15,000g');
    await expect(form).not.toContainText('WOW-0002');
    if (kind === 'advertiser') await form.getByLabel('Amount to Pay').fill('9000');
    await form.getByRole('button', { name: 'Start Payout' }).click();

    // And what failed is said in the form, with what they wrote
    await expect(form.getByRole('alert')).toHaveText('Failed to start the payout. Boss opened a payout of 15,000g: Open Active Payouts');
    expect(asked.find(({ method }) => method === 'POST')!.body).toMatchObject({ amount: kind === 'booster' ? 15000 : 9000, order_ids: ['o-1'] });
    if (kind === 'advertiser') await expect(form.getByLabel('Amount to Pay')).toHaveValue('9000');
    await form.getByRole('button', { name: 'Cancel' }).click();
    await queue(page).getByRole('button', { name: 'Start Payout' }).click();
    await expect(form).toContainText('Unpaid35,000g');
    await expect(form.getByRole('alert')).toHaveCount(0);  // it was of the one before
  });

  test(`if the gold that ${kind}s wait for cannot be read, nobody is paid from what is not there`, async ({ page }) => {
    await go(page, path, { [earnings]: failed });

    const alert = main(page).getByRole('alert').first();
    await expect(alert).toContainText("We couldn't load", { timeout: 20_000 });
    await expect(alert).toContainText('Do not send gold before it loads.');
    await expect(alert.getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(main(page).getByRole('button', { name: /Start|Manage/ })).toHaveCount(0);
    await expect(main(page).getByText(/We couldn't load/)).toHaveCount(1);  // once
    await expect(main(page)).not.toContainText(none);
  });

  test(`the history of the payouts of ${kind}s says when each one was started, sent and confirmed, and its file says the words of the page`, async ({ page }) => {
    const rows = [payout(1), payout(2, { status: 'awaiting_confirmation', confirmed_at: null }), PREPARED].map((one, i) => ({ ...one, id: `h-${i}` }));
    await go(page, `${path}?tab=history`, { [api]: { payments: rows, total: 3 } });
    const table = page.getByRole('tabpanel').getByRole('table');

    await expect(table.getByRole('columnheader')).toHaveText([...(kind === 'booster' ? ['Booster', 'Orders'] : ['Advertiser']), 'Amount', 'Status', 'Started', 'Sent', 'Confirmed', 'Details']);
    await expect(table.getByRole('row').last()).toContainText('—');
    expect((await file(page)).slice(1).map((line) => /Confirmed|Awaiting Confirmation|Code Ready/.exec(line)?.[0])).toEqual(['Confirmed', 'Awaiting Confirmation', 'Code Ready']);
  });

  test(`without anything, the page of the ${kind}s says it in one line, and in each part`, async ({ page }) => {
    await go(page, path, { '/admin/booster-earnings': { orders: [], booster_totals: [] } }, nothingYet());

    await expect(main(page).getByText(none, { exact: true })).toBeVisible();
    if (kind === 'advertiser') await expect(region(page, 'Gold With Advertisers').getByText('No gold with advertisers', { exact: true })).toBeVisible();
    await expect(main(page).getByText(/will appear here|initiated/i)).toHaveCount(0);
    await page.getByRole('tab', { name: 'History' }).click();
    await expect(page.getByRole('tabpanel').getByText(/^No (advertiser )?payouts yet$/)).toBeVisible();
    await page.getByRole('tabpanel').getByRole('button', { name: 'Today' }).click();
    await expect(page.getByRole('tabpanel').getByText('No results match your filters')).toBeVisible();
  });
}

test('what is earned, paid and unpaid has one name in the two pages, without a colon', async ({ page }) => {
  await go(page, '/admin/payments/booster', { '/admin/booster-earnings': { orders: [earning(1), earning(2, { payout_status: 'awaiting_confirmation' }), earning(3, { payment_status: 'paid', unpaid: 0, paid_out: 65000 })], booster_totals: [total('Ana', 15000), total('Bea', 0, { pending_payout: 20000, total_paid: 70000 })] } });
  const tab = page.getByRole('tabpanel');

  await expect(tab.getByText('Ana', { exact: true }).locator('xpath=ancestor::*[contains(@class, "rounded-lg")][1]')).toHaveText(/Earned90,000g\s*Paid75,000g\s*Unpaid15,000g$/);
  // What is on its way is not paid yet, as in the total of the page
  await expect(tab.getByText('Bea', { exact: true }).locator('xpath=ancestor::*[contains(@class, "rounded-lg")][1]')).toHaveText(/Earned90,000g\s*Paid70,000g\s*Unpaid20,000g\s*20,000g of it is in Active Payouts$/);
  await expect(tab).not.toContainText(':');
  await page.getByRole('tab', { name: 'By Order' }).click();
  await expect(tab.getByRole('columnheader', { name: 'Earned' })).toBeVisible();
  expect((await file(page)).slice(1).map((line) => line.split(',').slice(3, 5))).toEqual([['Completed', 'Not paid yet'], ['Completed', 'Awaiting Confirmation'], ['Completed', 'Paid']]);

  await page.goto('/admin/payments/advertiser');
  for (const name of ['Earned', 'Paid', 'Unpaid']) await expect(tab.getByRole('columnheader', { name, exact: true }), name).toBeVisible();
  const lines = await file(page), at = lines[0].split(',').indexOf('Status');
  expect(lines.slice(1).map((line) => line.split(',')[at])).toEqual(Array(lines.length - 1).fill('Waiting to be paid'));  // it was empty
  await expect(main(page).getByText(/Total Earned|Already Paid|Unpaid Balance|Booster Cut/)).toHaveCount(0);
});

test('when the orders of the boosters cannot be read, their table says it, and who waits for gold can still be paid', async ({ page }) => {
  let fails = true;
  const all = { orders: [earning(1)], booster_totals: [total('Ana', 15000)] };
  const { tells } = await go(page, '/admin/payments/booster?tab=orders', {
    '/admin/booster-earnings': (_: unknown, asked: URLSearchParams) => (asked.get('only') === 'totals' ? { json: { ...all, orders: [] } } : fails ? failed() : { json: all }),
  });
  const tab = page.getByRole('tabpanel');

  await expect(tab.getByText("We couldn't load the booster earnings")).toBeVisible({ timeout: 15_000 });
  await expect(tab.getByText('No booster earnings yet')).toHaveCount(0);
  await expect(figure(main(page), 'Total Unpaid')).toHaveText('15,000g');
  await expect(queue(page).getByRole('button', { name: 'Start Payout' }).first()).toBeEnabled();
  const row = tab.getByRole('row').filter({ hasText: 'WOW-0001' });
  fails = false;
  await tab.getByRole('button', { name: 'Try again' }).click();
  await expect(row).toContainText('65,000g');

  // Also one that was read before: what it says is not paid can have been paid since
  fails = true;
  await tells('payout_update', {});
  await expect(tab.getByText("We couldn't load the booster earnings")).toBeVisible({ timeout: 15_000 });
  await expect(row).toHaveCount(0);
  await expect(figure(main(page), 'Total Unpaid')).toHaveText('15,000g');
  fails = false;
  await tab.getByRole('button', { name: 'Try again' }).click();
  await expect(row).toContainText('65,000g');
});

test('a payment that nobody can say any more is a missing payment, and it says when it is used', async ({ page }) => {
  await go(page, '/admin/payments/advertiser');
  await region(page, 'Gold With Advertisers').getByRole('button', { name: 'Add a Missing Payment' }).click();
  const question = page.getByRole('alertdialog', { name: 'Add a Missing Payment' });

  await expect(question).toContainText('Use it when the customer had already paid the advertiser before the order was cancelled or collected by an admin, so neither of them can report it.');
  await question.getByLabel('Order Number').fill('wow-0007');
  await question.getByRole('button', { name: 'Next' }).click();
  await expect(page.getByRole('alertdialog')).toContainText('order WOW-0007');
  await expect(page.getByRole('alertdialog')).toContainText('They are told.');
});

// ------------------------------------------------------------------------------------------------------- Transactions

const FIGURES = {
  total_payments_received: 900000, total_refunds: 40000, total_payouts: 500000, total_advertiser_payouts: 60000, net_gold: 300000, pending_refunds: 5000,
  top_receiving_characters: [{ character: 'Bankalt', realm: 'Draenor', total_gold: 700000, transaction_count: 12 }],
};

test('Transactions begins with the figures and who waits for a refund, and Net Gold says why it is not Platform Earnings', async ({ page }) => {
  await go(page, '/admin/payments/transactions', { '/transactions/stats/summary': FIGURES });

  await expect(main(page).getByRole('heading', { level: 2 })).toHaveText(['Refunds to Send', 'All Transactions', 'Top Receiving Characters']);
  const net = page.getByRole('group', { name: 'The gold of the platform' }).locator(':scope > *').last();
  await expect(net).toContainText('300,000g');
  await expect(net).toContainText('5,000g of it goes back to customers');
  await expect(net).toContainText('Includes unfinished orders and gold still owed, which Platform Earnings leaves out.');
  await expect(region(page, 'Refunds to Send').getByText('No refunds to send', { exact: true })).toBeVisible();
});

test('if the figures of Transactions cannot be read, the page says it and the list stays', async ({ page }) => {
  await go(page, '/admin/payments/transactions', { '/transactions/stats/summary': failed });

  await expect(main(page).getByRole('alert')).toContainText("We couldn't load the gold totals.", { timeout: 20_000 });
  await expect(main(page).getByRole('row').filter({ hasText: 'Payment' }).first()).toBeVisible();
});

// ----------------------------------------------------------------------------------------------------- Gold Receivers

const RECEIVERS = {
  receivers: [{ id: 'r-1', region: 'eu', faction: 'horde', character_name: 'Bankalt', character_realm: 'Draenor', is_active: true, is_shown: true, advertiser: null }],
  missing: ['eu', 'us', 'kr', 'tw'].flatMap((where) => ['alliance', 'horde'].map((faction) => ({ region: where, faction, waiting: where === 'us' && faction === 'alliance' ? 3 : 0 }))).filter((one) => !(one.region === 'eu' && one.faction === 'horde')),
  advertisers: [{ id: 'a-1', name: 'Bruno' }],
};

test('Gold Receivers says once what happens where there is no character', async ({ page }) => {
  await go(page, '/admin/payments/receivers', { '/admin/gold-receivers': RECEIVERS });

  await expect(main(page).getByText('Where there is none, the customer waits for an admin in their ticket.')).toHaveCount(1);
  await expect(main(page).getByText('No character', { exact: true })).toHaveCount(6);
  await expect(region(page, 'US Alliance')).toContainText('No character. 3 unpaid orders wait for one.');
  await expect(main(page).getByRole('button', { name: 'Add a Character for EU Horde' })).toHaveText('Add a Character');
  await expect(main(page).getByRole('button', { name: 'Let an Advertiser Collect' })).toBeVisible();
  await expect(region(page, 'EU Horde').getByRole('button', { name: 'Turn Off Bankalt-Draenor' })).toHaveText('Turn Off');

  await main(page).getByRole('button', { name: 'Let an Advertiser Collect' }).click();
  await expect(main(page).getByLabel('Faction').getByRole('option')).toHaveText(['Choose the faction', 'Alliance', 'Horde']);  // as everywhere
  await expect(main(page).getByLabel('Region').getByRole('option')).toHaveText(['Choose the region', 'EU', 'US', 'KR', 'TW']);
});

// ---------------------------------------------------------------------------------------------------- Rates & Rewards

const AT = '2026-12-28T10:00:00';
const RATES = {
  '/admin/tiers': [{ id: 't', tier_level: 'bronze', display_name: 'Bronze', min_orders_30d: 0, min_completion_rate: 0, how_to_reach: 'From the start', commission_rate_bp: 1500, booster_rate_bp: 6500, platform_rate_bp: 2000, color: '#CD7F32', updated_at: AT }],
  '/admin/loyalty-tiers': [{ id: 'l', tier_level: 'silver', display_name: 'Silver', min_completed_orders: 5, discount_percentage: 3, color: '#C0C0C0', updated_at: AT }],
  '/admin/milestone-configs': [], '/admin/referral-reward': { id: 'reward', rate_bp: 1000, max_gold: 50000, is_active: true, booster_rate_bp: 6500, affiliate_rate_bp: 1500, updated_at: AT },
};

test('Rates & Rewards says what each tier earns in two sentences, its example over the column, and what is about old codes once', async ({ page }) => {
  await go(page, '/admin/payments/rates', RATES);

  await expect(main(page).getByRole('heading', { level: 2 })).toHaveText(['Advertiser Rates', 'Loyalty Tiers', 'Milestones', 'Reward for a Friend']);
  await expect(main(page)).toContainText('Existing orders do not change. The Audit Log shows who changed what.');
  for (const name of ['Advertiser Rates', 'Loyalty Tiers']) {
    await expect(region(page, name).getByText('Example: an order of 1,000,000g', { exact: true }), name).toBeVisible();
    expect((await region(page, name).locator('p').first().textContent())!.match(/\.(\s|$)/g)!.length, name).toBeLessThanOrEqual(3);  // with which orders count
  }
  await expect(main(page).getByText(/before this rule|keeps what it said/)).toHaveCount(0);
  await region(page, 'Reward for a Friend').getByRole('button', { name: /^Edit/ }).click();
  await expect(page.getByRole('dialog')).toContainText('Whoever used a code before gets what they were promised');
});

// ------------------------------------------------------------------------------------------------------------ the look

for (const width of [390, 768, 1024]) {
  test(`no figure and no button of the money breaks in two lines at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const booster_totals = [total('Ana', 1_250_000, { total_earnings: 12_500_000, total_paid: 11_250_000, in_progress: 1_032_500, pending_payout: 1_020_000 })];
    for (const [path, says] of [['/admin/payments/booster', '1,020,000g of it is in Active Payouts'], ['/admin/payments/advertiser', 'Total Unpaid'], ['/admin/payments/transactions', 'Net Gold'], ['/admin/payments/receivers', 'Gold Receivers']]) {
      await go(page, path, {
        '/admin/booster-earnings': { orders: [], booster_totals }, ...PAGES.booster.active(PREPARED), ...PAGES.advertiser.active(PREPARED), '/admin/gold-receivers': RECEIVERS, '/transactions/stats/summary': { ...FIGURES, total_payments_received: 125_000_000 },
      });
      await expect(main(page).getByText(says, { exact: true }).first()).toBeVisible();
      await page.waitForLoadState('networkidle');
      expect(await main(page).evaluate((all) => {
        const texts = document.createTreeWalker(all, NodeFilter.SHOW_TEXT), broken: string[] = [];
        for (let text = texts.nextNode(); text; text = texts.nextNode()) {
          if (!/^[\d,]+g$/.test(text.textContent!) && !text.parentElement!.matches('.btn-primary, .btn-secondary, .btn-danger')) continue;
          const itself = document.createRange();
          itself.selectNodeContents(text);
          if (new Set([...itself.getClientRects()].map(({ top }) => Math.round(top))).size > 1) broken.push(text.textContent!);
        }
        return broken;
      }), path).toEqual([]);
      // Where a button does not fit next to its name it goes under it, and not to the other side
      for (const button of await main(page).getByRole('listitem').getByRole('button', { name: /^(Start Payout|Manage)$/ }).all()) {
        expect(await button.evaluate((one) => {
          const row = one.closest('li')!;
          return Math.round(row.getBoundingClientRect().right - parseFloat(getComputedStyle(row).paddingRight) - 1 - one.getBoundingClientRect().right);
        }), path).toBe(0);
      }
    }
  });
}

test('what is pressed in the pages of the money has room for a finger', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  for (const [path, more] of [['/admin/payments/booster', PAGES.booster.active(PREPARED)], ['/admin/payments/receivers', { '/admin/gold-receivers': RECEIVERS }], ['/admin/payments/rates', RATES]] as const) {
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await go(page, path, more);
    const buttons = main(page).getByRole('button', { name: /Start Payout|Manage|Addon|Turn Off|Remove|Add a Character|^Edit/ });
    await expect(buttons.first()).toBeVisible();
    for (const one of await buttons.all()) expect((await one.boundingBox())!.height, `${path}: ${await one.textContent()}`).toBeGreaterThanOrEqual(43.9);
  }
});

// --------------------------------------------------------------------------- who confirmed the gold that pays them

test('Booster Payouts says it if whoever is paid confirmed that gold, before it goes out', async ({ page }) => {
  const order = (n: number, confirmed_its_gold: boolean) => ({ order_ids: [`o-${n}`], order_number: `WOW-000${n}`, run_number: null, payout_amount: 15000, completed_at: null, confirmed_its_gold });
  const waits = (id: string, booster_name: string, ...unpaid_orders: object[]) => ({
    booster_id: id, booster_name, booster_discord_id: id, total_unpaid_gold: 15000 * unpaid_orders.length, order_count: unpaid_orders.length, problem: null, unpaid_orders,
  });
  const run = { ...order(3, true), order_ids: ['o-3', 'o-4'], order_number: 'RUN-12 (2 seats)', run_number: 12 };
  const pays = (order_number: string, confirmed_its_gold: boolean) => ({ order_number, order_id: 'o-9', run_number: null, confirmed_its_gold });
  const many = waits('b-3', 'Dan', ...[6, 7, 8, 9].map((n) => order(n, true)));
  const draft = { ...PREPARED, booster_name: 'Cid', orders: [pays('WOW-0008', true), pays('WOW-0009', false)], order_numbers: ['WOW-0008', 'WOW-0009'] };
  const { asked } = await go(page, '/admin/payments/booster', {
    '/booster-payments/queue': { queue: [waits('b-1', 'Ana', order(1, true), order(2, false), run), waits('b-2', 'Bea', order(5, false)), many], active_payments: [draft] },
    'POST /booster-payments/initiate': { ...draft, payment_code: 'PAY-1' },
  });
  const says = 'Ana confirmed the gold of WOW-0001, RUN-12 (2 seats): look at it before you pay.';

  await expect(queue(page).getByRole('listitem').filter({ hasText: 'Ana' })).toContainText(says);
  await expect(queue(page).getByRole('listitem').filter({ hasText: 'Bea' })).not.toContainText('confirmed the gold');
  await expect(queue(page).getByRole('listitem').filter({ hasText: 'Dan' })).toContainText('Dan confirmed the gold of WOW-0006, WOW-0007, WOW-0008 and 1 more: look at it before you pay.');
  await expect(region(page, 'Active Payouts').getByRole('listitem')).toContainText('Cid confirmed the gold of WOW-0008: look at it before you pay.');
  await region(page, 'Active Payouts').getByRole('button', { name: 'Manage' }).click();
  await expect(panel(page, 'Payout Detail')).toContainText('Cid confirmed the gold of WOW-0008: look at it before you pay.');
  await panel(page, 'Payout Detail').getByRole('button', { name: 'Close', exact: true }).click();

  // It stops nothing
  await queue(page).getByRole('listitem').filter({ hasText: 'Ana' }).getByRole('button', { name: 'Start Payout' }).click();
  await expect(panel(page, /^Start Payout: /)).toContainText(says);
  await panel(page, /^Start Payout: /).getByRole('button', { name: 'Start Payout' }).click();
  await expect.poll(() => asked.find(({ path }) => path.endsWith('/initiate'))?.body).toMatchObject({ amount: 45000, order_ids: ['o-1', 'o-2', 'o-3', 'o-4'] });
});
