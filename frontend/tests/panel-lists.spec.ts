import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LONG, STATS, dispute, manyOfEach, nothingYet, order, pages, seller } from './panel-lists-data';
import { SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** What the admins see first: each card of Command Center opens the list of what it counts, no list stops without saying it, and a figure is
 *  compared with itself. The API is mocked with more rows than a page: its rules are in backend/tests/test_panel_lists.py. */

const card = (page: Page, name: string) => page.locator('[data-walkthrough="command-center"]').getByRole('link').filter({ hasText: name });
const number = (page: Page, name: string) => card(page, name).locator('.text-3xl');
const menu = (page: Page) => page.getByRole('navigation').filter({ hasText: 'All Orders' }).filter({ visible: true });
const rows = (page: Page) => page.getByRole('main').locator('tbody').getByRole('row');
const search = (page: Page) => page.getByRole('main').getByLabel('Search', { exact: true }).first();
const go = (page: Page, path: string, more: object = {}) => {
  const api = manyOfEach();
  return open(page, path, { user: ADMIN, answers: { ...api.answers, ...more } }).then((server) => ({ ...server, ...api }));
};
async function file(page: Page): Promise<string[]> {
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV' }).click();
  return readFileSync(await (await download).path(), 'utf8').split('\r\n');
}

// ------------------------------------------------------------------------------------- the cards and their lists

test('there is one card for the boosters who wait for gold, with the payouts that were started, and one for the advertisers', async ({ page }) => {
  await go(page, '/admin');

  await expect(number(page, 'Unpaid Boosters')).toHaveText('4');
  await expect(card(page, 'Unpaid Boosters')).toContainText('Waiting for 1,290,000g');
  await expect(card(page, 'Unpaid Boosters')).toContainText(/Ana\s*15,000g\s*Bea\s*20,000g/);
  await expect(card(page, 'Unpaid Boosters')).toContainText(LONG);
  await expect(card(page, 'Unpaid Boosters')).not.toContainText('Cid');  // the three who have waited most
  await expect(card(page, 'Unpaid Boosters')).toContainText('2 payouts started: 60,000g');
  await expect(number(page, 'Unpaid Advertisers')).toHaveText('2');
  await expect(card(page, 'Unpaid Advertisers')).toContainText('Waiting for 22,000g');
  await expect(page.getByRole('main').getByText('Payout Queue')).toHaveCount(0);  // it was the same boosters again
  await expect(menu(page).getByRole('link', { name: /Booster Payouts/ })).toHaveText(/Booster Payouts\s*4/);
});

for (const [name, many, address, how] of [
  ['Pending Orders', 31, '/admin/orders?status=pending', (page) => expect(page.getByText('Showing 1-25 of 31 results')).toBeVisible()],
  ['Late or At Risk', 4, '/admin/orders?sla=late', (page) => expect(rows(page)).toHaveCount(4)],
  ['Disputes Not Settled', 3, '/admin/orders/disputes?status=unresolved', (page) => expect(rows(page)).toHaveCount(3)],
  ['Open Applications', 4, '/admin/people/applications?boosters=pending&advertisers=pending', async (page) => {
    await expect(rows(page)).toHaveCount(3);
    await page.getByRole('tab', { name: /Advertisers/ }).click();
    await expect(rows(page)).toHaveCount(1);
    await page.getByRole('tab', { name: /Boosters/ }).click();
  }],
  ['Unpaid Boosters', 4, '/admin/payments/booster', async (page) => {
    await expect(page.getByRole('list', { name: 'Payout Queue' }).getByRole('listitem')).toHaveCount(3);
    await expect(page.getByRole('region', { name: 'Active Payouts' })).toContainText('1 payout waiting to be sent.');  // the other one: it is started
  }],
  ['Unpaid Advertisers', 2, '/admin/payments/advertiser', (page) => expect(page.getByRole('list', { name: 'Payout Queue' }).getByRole('listitem')).toHaveCount(2)],
] as [string, number, string, (page: Page) => Promise<void>][]) {
  test(`the card of ${name} opens the list of what it counts, and the list has as many`, async ({ page }) => {
    await go(page, '/admin');
    await expect(number(page, name)).toHaveText(String(many));
    await card(page, name).click();
    await expect(page).toHaveURL(address);
    await how(page);
    await page.goBack();
    await expect(page).toHaveURL('/admin');
  });
}

test('a booster whose payout is only prepared is in Active Payouts and not in the queue, and it is not paid twice', async ({ page }) => {
  await go(page, '/admin/payments/booster');
  const queue = page.getByRole('list', { name: 'Payout Queue' }), active = page.getByRole('region', { name: 'Active Payouts' });

  await expect(queue.getByRole('listitem')).toHaveCount(3);
  await expect(queue).not.toContainText('Bea');
  await expect(queue).not.toContainText('Dora');  // her gold was sent: she only has to say that it arrived
  await expect(active.getByRole('listitem').filter({ hasText: 'Bea' })).toContainText(/Code Ready\s*20,000g/);
  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await expect(page.getByRole('button', { name: 'Start Selected (3)' })).toBeVisible();

  await active.getByRole('listitem').filter({ hasText: 'Bea' }).getByRole('button', { name: 'Manage' }).click();
  await expect(page.getByRole('dialog', { name: 'Payout Detail' })).toContainText('Bea');
});

test('on a phone, the queue of the advertisers is on the screen', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await go(page, '/admin');
  await card(page, 'Unpaid Advertisers').click();

  await isOnTheScreen(page.getByRole('heading', { name: 'Payout Queue' }));
  await isOnTheScreen(page.getByRole('list', { name: 'Payout Queue' }).getByRole('listitem').first());
});

test('an advertiser is asked for the gold that nobody has sent, and not for the one that is on its way', async ({ page }) => {
  const sent: object[] = [];
  await go(page, '/admin/payments/advertiser', {
    'POST /advertiser-payments/initiate-bulk': (body: { items: object[] }) => { sent.push(...body.items); return { json: { results: [] } }; },
  });
  const queue = page.getByRole('list', { name: 'Payout Queue' });

  await expect(queue.getByRole('listitem').filter({ hasText: LONG })).toContainText('2,000g');
  await expect(queue).not.toContainText('Eva');  // all of hers was sent
  await queue.getByRole('checkbox', { name: `Select ${LONG}` }).check();
  await page.getByRole('button', { name: 'Start Selected (1)' }).click();

  await expect.poll(() => sent).toEqual([{ advertiser_id: 'a-2', amount: 2000, order_ids: ['00000000-0000-4000-8000-000000000004'] }]);
});

test('more advertisers than the payouts that start at once are not sent, and the page says how many can be', async ({ page }) => {
  const advertisers = Array.from({ length: 21 }, (_, i) => seller(`many-${i}`, `Seller ${i}`, 2000, 2000));
  await go(page, '/admin/payments/advertiser', { '/admin/advertiser-earnings': { orders: [], advertisers } });
  const limit = page.getByText('Choose 20 advertisers at most each time.');

  await page.getByRole('checkbox', { name: 'Select All' }).check();
  await expect(page.getByRole('button', { name: 'Start Selected (21)' })).toBeDisabled();
  await expect(limit).toBeVisible();

  await page.getByRole('checkbox', { name: 'Select Seller 20', exact: true }).uncheck();
  await expect(page.getByRole('button', { name: 'Start Selected (20)' })).toBeEnabled();
  await expect(limit).toHaveCount(0);
});

test('the applications are the ones of the boosters and the ones of the advertisers, each with its name', async ({ page }) => {
  await go(page, '/admin');

  await expect(number(page, 'Open Applications')).toHaveText('4');
  await expect(card(page, 'Open Applications')).toContainText('3 boosters · 1 advertiser');
  await expect(menu(page).getByRole('link', { name: /Applications/ })).toHaveText(/Applications\s*4/);
});

test('one advertiser who applies is not "All clear"', async ({ page }) => {
  await open(page, '/admin', { user: ADMIN, answers: { ...nothingYet(), '/admin/advertiser-applications/stats': { pending: 1 } } });

  await expect(number(page, 'Open Applications')).toHaveText('1');
  await expect(card(page, 'Open Applications')).toContainText('0 boosters · 1 advertiser');
  await expect(card(page, 'Open Applications')).not.toContainText('All clear');
});

test('a card that cannot count one of the two says so, and not a part', async ({ page }) => {
  await go(page, '/admin', { '/admin/advertiser-applications/stats': () => ({ status: 500, json: {} }), '/admin/owed': () => ({ status: 500, json: {} }) });

  for (const name of ['Open Applications', 'Unpaid Boosters', 'Unpaid Advertisers']) {
    await expect(card(page, name)).toContainText('Could not be loaded', { timeout: 15_000 });
    await expect(number(page, name)).toHaveText('—');
  }
});

// ------------------------------------------------------------------------------------- the address keeps the filters

test('the filters of All Orders are in the address, and coming back keeps them', async ({ page }) => {
  const { lists, orders } = await go(page, '/admin/orders?status=pending');
  await expect(page.getByRole('combobox', { name: 'Status', exact: true })).toHaveValue('pending');
  await expect(page.getByText('Showing 1-25 of 31 results')).toBeVisible();

  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(page.getByText('Showing 26-31 of 31 results')).toBeVisible();
  await expect(page).toHaveURL('/admin/orders?status=pending&page=2');
  await expect(rows(page)).toHaveCount(6);

  // To the page of an order, and back with the browser or with its button
  for (const back of [() => page.goBack(), () => page.getByRole('link', { name: '← All Orders' }).click()]) {
    await rows(page).filter({ hasText: 'WOW-0003' }).click();
    await page.getByRole('dialog').getByRole('link', { name: 'Open Order' }).click();
    await expect(page).toHaveURL(`/admin/orders/${orders[2].id}`);
    await expect(page.getByRole('heading', { name: /WOW-0003/, level: 1 })).toBeVisible();  // the list is there until the page comes
    await back();
    await expect(page).toHaveURL('/admin/orders?status=pending&page=2');
    await expect(page.getByText('Showing 26-31 of 31 results')).toBeVisible();
  }

  // Another filter begins at its first page
  await page.getByRole('combobox', { name: 'Status', exact: true }).selectOption('');
  await page.getByRole('combobox', { name: 'Late orders' }).selectOption('late');
  await expect(page).toHaveURL('/admin/orders?sla=late');
  await expect(rows(page)).toHaveCount(4);
  expect(lists.orders.asked.slice(-1)[0]).toEqual({ sla: 'late', page: '1', page_size: '25' });
});

test('the disputes that nobody has settled are a filter in the address, which stays while one is open', async ({ page }) => {
  await go(page, '/admin/orders/disputes?status=unresolved', { '/operations/disputes/dispute-1': { ...dispute(1, 'open'), customer: { id: 'user-1', name: 'Zoë' }, booster: null, resolution: null, evidence: [], messages: [], context: null, description: 'Late' } });
  await expect(page.getByLabel('Status of the disputes')).toHaveValue('unresolved');

  await expect(rows(page)).toHaveCount(3);  // a table has empty ones while it is read
  await rows(page).first().click();
  const panel = page.getByRole('dialog');
  await expect(panel).toBeVisible();
  await panel.getByRole('button', { name: 'Close panel' }).click();

  await expect(page).toHaveURL('/admin/orders/disputes?status=unresolved');
  await expect(rows(page)).toHaveCount(3);
});

// ------------------------------------------------------------------------------------- no list stops without saying it

test('All Orders searches, puts in order and saves all of them, and not the ones on the screen', async ({ page }) => {
  const { lists } = await go(page, '/admin/orders');
  await expect(page.getByText('Showing 1-25 of 130 results')).toBeVisible();

  await search(page).fill('WOW-0001');  // the oldest one
  await expect(rows(page)).toHaveCount(1);
  await expect(page).toHaveURL('/admin/orders?search=WOW-0001');
  await search(page).fill('');
  await expect(page.getByText('Showing 1-25 of 130 results')).toBeVisible();
  await expect(page).toHaveURL('/admin/orders');

  await page.getByRole('columnheader', { name: 'Order' }).click();
  await expect(rows(page).first()).toContainText('WOW-0001');
  await page.getByRole('columnheader', { name: 'Order' }).click();
  await expect(rows(page).first()).toContainText('WOW-0130');
  await expect(page).toHaveURL('/admin/orders?sort=order_number&direction=desc');

  await search(page).fill('zeppelin');
  await expect(page.getByText('18 results', { exact: true })).toBeVisible();
  lists.orders.asked.length = 0;
  const [header, ...lines] = await file(page);
  expect(header).toBe('Order,Service,Customer,Status,Booster,Total,Date');
  expect(lines).toHaveLength(18);
  await search(page).fill('');
  await expect(page.getByText('Showing 1-25 of 130 results')).toBeVisible();
  const whole = await file(page);
  expect(whole).toHaveLength(131);
  expect(new Set(whole).size).toBe(131);
  expect([whole[1], whole[130]].map((line) => line.slice(0, 8))).toEqual(['WOW-0130', 'WOW-0001']);  // in the order of the list
  expect(whole.filter((line) => / · (At Risk|Almost Late|Late),/.test(line))).toHaveLength(4);
});

test('a file that could not be made whole is not made', async ({ page }) => {
  const { lists } = await go(page, '/admin/orders', {});
  await expect(page.getByText('Showing 1-25 of 130 results')).toBeVisible();
  await page.route((url) => url.pathname === '/orders/' && url.searchParams.get('page') === '2', (route) => route.fulfill({ status: 500, json: { detail: 'The database is out' } }));
  let saved = 0;
  page.on('download', () => { saved += 1; });

  await page.getByRole('button', { name: 'Export CSV' }).click();

  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Failed to export the list' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Export CSV' })).toBeEnabled();
  expect([saved, lists.orders.asked.slice(-1)[0].page]).toEqual([0, '1']);
});

test('an order that leaves the list while its file is made does not take another one out of it', async ({ page }) => {
  const all = Array.from({ length: 230 }, (_, i) => order(i + 1, { status: 'pending', gold_paid: 0 }));
  let waiting = all, leaves = 1;
  const list = pages(() => waiting, ['order_number'], 'orders');
  await go(page, '/admin/orders?status=pending', {
    // The newest one is paid while the first page of the file is on its way: the rest move up one place
    'GET /orders/': (body: unknown, query: URLSearchParams) => {
      const said = list.answer(body, query);
      if (query.get('page_size') === '100' && query.get('page') === '1' && leaves > 0) { leaves -= 1; waiting = waiting.slice(0, -1); }
      return said;
    },
  });
  await expect(page.getByText('Showing 1-25 of 230 results')).toBeVisible();

  const [, ...lines] = await file(page);
  expect(lines.map((line) => line.slice(0, 8)).sort()).toEqual(all.slice(0, 229).map((one) => one.order_number));

  // A list that never stays still has no file
  let saved = 0;
  page.on('download', () => { saved += 1; });
  leaves = 100;
  await page.getByRole('button', { name: 'Export CSV' }).click();
  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Failed to export the list' })).toBeVisible();
  expect(saved).toBe(0);
});

test('a file has all of the orders, also if a page of new ones comes while it is made', async ({ page }) => {
  const all = Array.from({ length: 330 }, (_, i) => order(i + 1));
  let there = all.slice(0, 230);
  const list = pages(() => there, ['order_number'], 'orders');
  await go(page, '/admin/orders', {
    'GET /orders/': (body: unknown, query: URLSearchParams) => {
      const said = list.answer(body, query);
      if (query.get('page_size') === '100') there = all;  // an import: the second page is the first one again
      return said;
    },
  });
  await expect(page.getByText('Showing 1-25 of 230 results')).toBeVisible();

  const [, ...lines] = await file(page);
  const numbers = lines.map((line) => line.slice(0, 8));
  expect(new Set(numbers).size).toBe(numbers.length);
  expect(numbers).toEqual(expect.arrayContaining(all.slice(0, 230).map((one) => one.order_number)));
});

for (const [name, path, total, found, looked] of [
  ['Transactions', '/admin/payments/transactions', 230, 1, 'quinn'], ['Audit Log', '/admin/system/audit', 260, 1, 'order_cancelled'],
] as const) {
  test(`${name} has real pages, and its search and its file are of all of them`, async ({ page }) => {
    await go(page, path);
    await expect(page.getByText(`Showing 1-25 of ${total} results`)).toBeVisible();
    await page.getByRole('button', { name: '2', exact: true }).click();
    await expect(page.getByText(`Showing 26-50 of ${total} results`)).toBeVisible();
    await expect(page).toHaveURL(`${path}?page=2`);

    await search(page).fill(looked);  // it is in the last page
    await expect(rows(page)).toHaveCount(found);
    expect(await file(page)).toHaveLength(1 + found);
    await search(page).fill('');
    await expect(page.getByText(`Showing 1-25 of ${total} results`)).toBeVisible();
    expect(await file(page)).toHaveLength(1 + total);
  });
}

test('the filters of the Audit Log say in words what the log has', async ({ page }) => {
  const { lists } = await go(page, '/admin/system/audit', {
    '/admin/audit-logs/actions': { actions: [{ value: 'sla_alert_sent', label: 'Late Order Alert' }, { value: 'refund_issued', label: 'Refund Issued' }] },
    '/admin/audit-logs/resource-types': { resource_types: [{ value: 'booster_payment', label: 'Booster payout' }, { value: 'raid_run', label: 'Raid run' }] },
  });
  const menus = page.getByRole('main').getByRole('combobox');

  await expect(menus.nth(0).getByRole('option')).toHaveText(['All Actions', 'Late Order Alert', 'Refund Issued']);
  await expect(menus.nth(1).getByRole('option')).toHaveText(['All Resources', 'Booster payout', 'Raid run']);
  await menus.nth(1).selectOption({ label: 'Raid run' });

  await expect.poll(() => lists.logs.asked.slice(-1)[0]?.resource_type).toBe('raid_run');
});

test('without any dispute nothing says how many of them were solved', async ({ page }) => {
  await open(page, '/admin/orders/disputes', { user: ADMIN, answers: nothingYet() });

  await expect(page.getByRole('main').getByText('Resolution Rate').locator('../..')).toHaveText('Resolution Rate—of all the disputes');  // it was 0%
});

test('the Audit Log can be filtered by somebody who is not in the page', async ({ page }) => {
  await go(page, '/admin/system/audit');
  await expect(page.getByText('Showing 1-25 of 260 results')).toBeVisible();

  await page.getByRole('combobox').filter({ hasText: 'All Users' }).selectOption(LONG);

  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page)).toContainText('Order Cancelled');
  await page.getByRole('button', { name: 'Clear Filters' }).click();
  await expect(page.getByText('Showing 1-25 of 260 results')).toBeVisible();
});

test('the reviews have pages, and their average is the one of all of them', async ({ page }) => {
  await go(page, '/admin/people/reviews');
  const main = page.getByRole('main');

  await expect(main).toContainText(/Total Reviews\s*60/);
  await expect(main).toContainText(/Average Rating\s*4\.3/);
  await expect(main).toContainText(/Communication\s*—/);  // nobody has rated it: a zero would be the worst there is
  await expect(main.getByText('Opinion number 60')).toBeVisible();
  await expect(page.getByText('Showing 1-25 of 60 results')).toBeVisible();
  await page.getByRole('button', { name: 'Next page' }).click();
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(main.getByText('Opinion number 1', { exact: false }).last()).toBeVisible();
  await expect(page.getByText('Showing 51-60 of 60 results')).toBeVisible();
  await expect(main).toContainText(/Total Reviews\s*60/);
});

for (const [path, first, third, second] of [
  ['/admin/people/reviews', 'Showing 1-25 of 60 results', 'Showing 51-60 of 60 results', 'Showing 26-50 of 60 results'],
  ['/admin/system/audit', 'Showing 1-25 of 260 results', 'Showing 51-75 of 260 results', 'Showing 26-50 of 260 results'],
]) {
  test(`who presses twice in a row goes two pages on, and not one: ${path}`, async ({ page }) => {
    await go(page, path);
    await expect(page.getByText(first)).toBeVisible();

    // Both before the page is painted again, as on a slow computer
    await page.getByRole('button', { name: 'Next page' }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); });
    await expect(page.getByText(third)).toBeVisible();

    await page.getByRole('button', { name: 'Previous page' }).click();
    await expect(page.getByText(second)).toBeVisible();
    await page.getByRole('button', { name: 'Previous page' }).evaluate((button: HTMLButtonElement) => { button.click(); button.click(); });
    await expect(page.getByText(first)).toBeVisible();
    await expect(page).toHaveURL(path);
  });
}

test('without reviews there are no zeros', async ({ page }) => {
  await open(page, '/admin/people/reviews', { user: ADMIN, answers: nothingYet() });
  const main = page.getByRole('main');

  await expect(main.getByText('No reviews yet')).toBeVisible();
  await expect(main).not.toContainText(/\d/);
  await expect(main.getByText('Rating Distribution')).toHaveCount(0);
});

test('a list of payouts that is cut says how many it does not have', async ({ page }) => {
  await go(page, '/admin/payments/booster?tab=history');
  await expect(page.getByText('These are the last 50 of 132')).toBeVisible();
  await page.goto('/admin/payments/advertiser?tab=history');
  await expect(page.getByText('These are the last 50 of 77')).toBeVisible();
  // It is counted by the API, and not in the payouts that came
  await expect(page.getByText('Active Payouts', { exact: true }).first().locator('xpath=../..')).toHaveText('Active Payouts1');
  await expect(page.getByText('No payouts waiting to be sent.', { exact: false })).toBeVisible();
});

test('and so does the one of what is late, and the one of the disputes, which says nothing if it is whole', async ({ page }) => {
  await go(page, '/admin/analytics/operations', {
    '/operations/sla/breaches': { total: 64, breaches: [{ id: 'x', order_id: 'o', order_number: 'WOW-0001', breach_type: 'start', status: 'breached', expected_by: '2026-12-26T10:00:00', actual_time: null, time_over_minutes: 5, admin_notified: true, created_at: '2026-12-26T10:00:00' }] },
  });
  await expect(page.getByText('These are the last 1 of 64')).toBeVisible();
  await go(page, '/admin/orders/disputes', { '/operations/disputes': { disputes: [dispute(1, 'open')], total: 140 } });
  await expect(page.getByText('These are 1 of 140, and the ones to settle go first')).toBeVisible();
  await go(page, '/admin/orders/disputes');
  await expect(rows(page)).toHaveCount(5);
  await expect(page.getByText(/^These are/)).toHaveCount(0);
});

test('the applications and the users come whole, however many there are', async ({ page }) => {
  const people = Array.from({ length: 230 }, (_, i) => ({ ...ADMIN, id: `u-${i}`, discord_id: `${i}`, discord_username: i === 229 ? 'The first one' : `User ${i}`, is_banned: false, created_at: '2026-12-01T10:00:00' }));
  await go(page, '/admin/people/applications', {
    '/admin/users': (_: unknown, query: URLSearchParams) => ({ json: people.slice((Number(query.get('page')) - 1) * 100, Number(query.get('page')) * 100) }),
  });
  await expect(page.getByText('Showing 1-25 of 112 results')).toBeVisible();

  await page.goto('/admin/people/users');
  await expect(page.getByText('Showing 1-25 of 230 results')).toBeVisible();
  await search(page).fill('the first');
  await expect(rows(page)).toHaveCount(1);
});

test('an order can be given to any of the boosters, however many there are', async ({ page }) => {
  const boosters = Array.from({ length: 130 }, (_, i) => ({ ...ADMIN, id: `b-${i}`, discord_username: `Booster ${String(i).padStart(3, '0')}`, roles: ['customer', 'booster'], role: 'booster' }));
  const theirs = order(1, { status: 'in_progress', booster_id: 'b-0', booster_discord_username: 'Booster 000', current_step: 'waiting' });
  await go(page, `/admin/orders/${theirs.id}`, {
    [`/orders/${theirs.id}`]: theirs, '/admin/boosters': (_: unknown, query: URLSearchParams) => {
      const size = Number(query.get('page_size') ?? 50), from = (Number(query.get('page') ?? 1) - 1) * size;
      return { json: boosters.slice(from, from + size) };
    },
  });
  await page.getByRole('button', { name: 'Reassign Booster' }).click();

  const menu = page.getByLabel('New booster');
  await expect(menu.getByRole('option')).toHaveCount(1 + 129);  // the first line, and all of them but the one who has it
  await menu.selectOption('b-129');
  await expect(menu).toHaveValue('b-129');
});

test('a page that is not there any more is the last one', async ({ page }) => {
  await go(page, '/admin/orders?status=pending&page=9');

  await expect(page.getByText('Showing 26-31 of 31 results')).toBeVisible();
  await expect(page).toHaveURL('/admin/orders?status=pending&page=2');
});

test('an order that leaves the list because of what was done in its page says how it is now', async ({ page }) => {
  let now: any = order(1, { status: 'pending', gold_paid: 0, payment_submitted_at: '2026-12-26T10:00:00' });
  const list = pages(() => [now], ['order_number'], 'orders', { status: (row, value) => row.status === value });
  await go(page, '/admin/orders?status=pending', {
    'GET /orders/': list.answer, [`/orders/${now.id}`]: () => ({ json: now }),
    'POST /transactions': () => { now = { ...now, status: 'confirmed', gold_paid: 50000, version: 2 }; return { json: {} }; },
  });
  await rows(page).filter({ hasText: 'WOW-0001' }).click();
  await page.getByRole('dialog', { name: 'Order WOW-0001' }).getByRole('link', { name: 'Open Order' }).click();
  const main = page.getByRole('main');
  await main.getByRole('button', { name: 'Record Payment' }).click();
  await main.locator('[name=character]').fill('Bankalt');
  await main.locator('[name=realm]').fill('Draenor');
  await main.getByPlaceholder(/PAY-/).fill('PAY-ABC123XY');
  await main.locator('form').getByRole('button', { name: 'Record Payment' }).click();

  await expect(main.getByText('Confirmed', { exact: true }).first()).toBeVisible();
  await expect(main.getByRole('button', { name: 'Record Payment' })).toHaveCount(0);
  await page.getByRole('link', { name: '← All Orders' }).click();
  await expect(page).toHaveURL('/admin/orders?status=pending');
  await expect(main.getByText('WOW-0001')).toHaveCount(0);
});

// ------------------------------------------------------------------------------------- the figures

test('the totals have no arrow, and each figure of the week is compared with the same thing of the week before', async ({ page }) => {
  await go(page, '/admin');
  const figures = page.getByRole('region', { name: 'Key Metrics' }), week = figures.getByRole('group', { name: 'Last 7 days' });

  await expect(figures).toContainText(/Total Orders\s*130/i);
  await expect(figures).toContainText('78,750g');
  await expect(figures.getByText('%')).toHaveCount(2);  // only the two of the week
  await expect(week).toContainText(/New Orders\s*12\s*\+50%/i);
  await expect(week).toContainText('8 in the 7 days before');
  await expect(week).toContainText(/Platform Earnings\s*9,000g\s*-25%/i);
  await expect(week).toContainText('12,000g in the 7 days before');
  await expect(page.getByLabel('Compare with')).toHaveCount(0);
});

test('nothing before has no percentage, and a week that lost gold does not turn the arrow', async ({ page }) => {
  await go(page, '/admin', { '/admin/stats': { ...STATS, last_7_days: { orders: { now: 3, before: 0 }, earnings: { now: 1000, before: -2000 } } } });
  const week = page.getByRole('group', { name: 'Last 7 days' });

  await expect(week).toContainText('0 in the 7 days before');
  await expect(week).toContainText('+150%');
  await expect(week.getByText('%')).toHaveCount(1);
});

test.describe('in the evening of New York', () => {
  test.use({ timezoneId: 'America/New_York' });

  test('today is the day of who looks', async ({ page }) => {
    await page.clock.setFixedTime(new Date('2026-12-30T01:30:00Z'));  // the 29th, half past eight
    const asked: (string | null)[] = [];
    await go(page, '/admin', { '/admin/stats': (_: unknown, query: URLSearchParams) => { asked.push(query.get('today')); return { json: STATS }; } });

    await expect(page.getByRole('region', { name: 'Key Metrics' })).toContainText('78,750g');
    expect([...new Set(asked)]).toEqual(['2026-12-29T05:00:00.000Z']);
  });
});

test.describe('at midnight', () => {
  test.use({ timezoneId: 'Europe/Madrid' });

  test('a page that is open goes on to the next day', async ({ page }) => {
    await page.clock.install({ time: new Date('2026-12-30T22:58:00Z') });  // two minutes before
    const asked: (string | null)[] = [];
    await go(page, '/admin', { '/admin/stats': (_: unknown, query: URLSearchParams) => { asked.push(query.get('today')); return { json: STATS }; } });
    await expect(page.getByRole('region', { name: 'Key Metrics' })).toContainText('78,750g');

    await page.clock.fastForward('03:00');

    await expect.poll(() => new Set(asked).size).toBe(2);
    expect([...new Set(asked)]).toEqual(['2026-12-29T23:00:00.000Z', '2026-12-30T23:00:00.000Z']);
  });
});

// ------------------------------------------------------------------------------------- the words, and how it looks

test('Reviews and Bulk Import say what they do', async ({ page }) => {
  await go(page, '/admin/orders/import', { '/admin/bulk-import/template': { columns: [], example: 'a', max_rows: 500, max_mb: 5 } });

  await expect(page.getByText('Select CSV file')).toBeVisible();
  await expect(page.getByRole('main')).not.toContainText(/drag/i);
  await page.locator('aside').first().getByText('People', { exact: true }).locator('svg').hover();
  await expect(page.getByText('read the reviews or hide them', { exact: false })).toBeVisible();
  await expect(page.getByText(/moderate/i)).toHaveCount(0);
});

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const path of ['/admin', '/admin/orders?status=pending&sla=late', '/admin/people/reviews', '/admin/payments/booster', '/admin/payments/advertiser', '/admin/payments/transactions', '/admin/system/audit']) {
    test(`nothing goes over the edge on ${size}: ${path}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      for (const answers of [manyOfEach().answers, nothingYet()]) {
        await page.unrouteAll({ behavior: 'ignoreErrors' });
        await open(page, path, { user: ADMIN, answers });
        await expect(page.getByRole('main').getByRole('heading').first()).toBeVisible();
        await page.waitForLoadState('networkidle');
        expect(await fitsTheScreen(page)).toBe(true);
        expect(await page.getByRole('main').evaluate((main) => main.scrollWidth <= main.clientWidth)).toBe(true);
      }
    });
  }
}

test('what is late does not make the page of a tablet wider than its screen', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  const late = manyOfEach().orders.slice(31, 35).map(({ id, order_number }) => ({
    order_id: id, order_number, sla_status: 'critical', booster_name: null, config: null, breaches: [{ type: 'completion', status: 'critical', expected_by: '2026-12-01T10:00:00', percentage: 1250 }],
  }));
  await go(page, '/admin/orders?sla=late', { '/operations/sla/active': { orders: late, total: 4, by_status: { critical: 4 }, limit: 200, offset: 0 } });

  await expect(page.getByRole('main').getByText('1,250% of its time').first()).toBeVisible();
  expect(await fitsTheScreen(page)).toBe(true);
});

test('with the keyboard: the next page is on the screen, and it is there when it comes', async ({ page }) => {
  await go(page, '/admin/people/reviews');
  const next = page.getByRole('button', { name: 'Next page' });
  await expect(page.getByText('Showing 1-25 of 60 results')).toBeVisible();

  await next.focus();
  await page.keyboard.press('Enter');

  await expect(page.getByText('Showing 26-50 of 60 results')).toBeVisible();
  await expect(next).toBeFocused();
  await isOnTheScreen(next);
});

test('the first day of the panel: everything is clear', async ({ page }) => {
  await open(page, '/admin', { user: ADMIN, answers: nothingYet() });

  await expect(page.getByRole('main').getByText('All clear')).toHaveCount(4);
  await expect(page.getByRole('main').getByText('Nobody waits for gold')).toHaveCount(2);
  await expect(card(page, 'Unpaid Boosters')).not.toContainText('started');
});
