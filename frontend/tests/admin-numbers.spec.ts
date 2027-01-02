import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LONG, manyOfEach, nothingYet, person } from './panel-lists-data';
import { BUNDLE, SERVICE, isOnTheScreen, open } from './shop';

/** The numbers of the admins say what they count, and each thing has one page: Revenue & Trends, Operations, Bundles & Sales and
 *  Applications. */

const ZONE = 'Asia/Tokyo';
test.use({ timezoneId: ZONE });

/** The one of the page: on the last day of a year it is the next one there already. */
const THIS_YEAR = Number(new Date().toLocaleDateString('en-US', { timeZone: ZONE, year: 'numeric' }));
const block = (page: Page, name: string) => page.getByRole('main').locator('.card').filter({ has: page.getByRole('heading', { name, exact: true }) });
/** The number under its name. */
const figure = (page: Page, name: string, label: string) => block(page, name).getByText(label, { exact: true }).locator('xpath=../following-sibling::*[1]');

/** What goes over an edge: of the page, which scrolls by itself, of the box of a number and of the tabs. */
const over = (page: Page) => page.getByRole('main').evaluate((main) => (
  [document.documentElement, main, ...main.querySelectorAll('.bg-midnight-deep:not(select, input), [role=tablist], .card .rounded-lg.text-center')]
    .filter((one) => one.scrollWidth > one.clientWidth).map((one) => one.textContent!.slice(0, 60))
));

const volume = (more: object = {}) => ({
  period_days: 30, total_orders: 25, completed_orders: 4, cancelled_orders: 16, in_progress_orders: 5, completion_rate: 20, cancellation_rate: 64, orders_change_percent: 12.5,
  completion_rate_change: -4, daily: [], ...more,
});
const revenue = (more: object = {}) => ({ period_days: 30, total_revenue: 225_000, total_orders: 5, average_order_value: 45_000, revenue_change_percent: 30, daily: [], weekly: [], monthly: [], ...more });
const customer = (n: number, more: object = {}) => ({
  id: String(n), name: LONG, tier: 'bronze', tier_name: 'Bronze', total_gold_spent: 200_000, order_count: 4, avg_order_value: 50_000, first_order: '2026-10-01',
  last_order: '2026-12-30', ...more,
});
const TIERS = ['Bronze', 'Silver', 'Gold', 'Platinum', 'Diamond'].map((name, i) => ({ tier: name.toLowerCase(), name, customers: i ? 0 : 2 }));
const customers = (more: object = {}) => ({
  customers: 112, average_gold: 112_500, average_orders: 3.4, average_days_between: 12.5, tiers: TIERS, months: [], top_customers: [customer(1), customer(2, { tier: 'gold', tier_name: 'Gold' })], ...more,
});
const TRENDS = {
  '/analytics/orders': volume(), '/analytics/revenue': revenue(), '/analytics/customers': customers(), '/analytics/booster-performance': [],
  '/analytics/services': { period_days: 30, services: [], by_category: [{ category: 'MYTHIC_PLUS', orders: 4, revenue: 200_000 }, { category: 'PVP', orders: 1, revenue: 25_000 }] },
  '/analytics/peak-hours': { period_days: 30, total_orders: 25, by_hour: [], by_day: [], heatmap: [], peak_hour: '09:00', peak_day: 'Sunday' },
  '/analytics/advertiser-performance': {
    period_days: 30, advertisers: [], tier_summary: [],
    summary: { total_sourced_orders: 5, completed_orders: 2, conversion_rate: 40, total_commission_gold: 9000, avg_commission_per_order: 4500 },
  },
};
/** Revenue & Trends, and what it asked for: the path, the days and the zone. */
async function trends(page: Page, answers: object = {}) {
  const asked: { path: string; days: string | null; zone: string | null }[] = [];
  page.on('request', (request) => {
    const { pathname, searchParams } = new URL(request.url());
    if (/^\/analytics\//.test(pathname)) asked.push({ path: pathname, days: searchParams.get('days'), zone: searchParams.get('time_zone') });
  });
  await open(page, '/admin/analytics/revenue', { user: ADMIN, answers: { ...manyOfEach().answers, ...TRENDS, ...answers } });
  await expect(block(page, 'Customers')).toBeVisible();
  return asked;
}
const WITH_DAYS = ['Order Volume', 'Revenue Overview', 'Top Services by Revenue', 'Revenue by Category', 'Peak Hours Analysis', 'Advertiser Conversion Analytics'];

test('each block says the days that it counts, and the period changes all the ones that say so', async ({ page }) => {
  const asked = await trends(page);
  for (const name of WITH_DAYS) await expect(block(page, name).getByText('Last 30 days', { exact: true }), name).toBeVisible();
  await expect(block(page, 'Customers').getByText('All time, completed orders only', { exact: true })).toBeVisible();
  await expect(block(page, 'Booster Performance').getByText('All time', { exact: true })).toBeVisible();

  asked.length = 0;
  await page.getByRole('combobox', { name: 'Period' }).selectOption('Last 7 days');

  for (const name of WITH_DAYS) await expect(block(page, name).getByText('Last 7 days', { exact: true }), name).toBeVisible();
  await expect(page.getByRole('main').getByText('Last 30 days', { exact: true }).and(page.locator(':not(option)'))).toHaveCount(0);
  expect([...new Set(asked.map(({ days }) => days))]).toEqual(['7']);
  expect(asked.map(({ path }) => path.replace('/analytics/', '')).sort()).toEqual(['advertiser-performance', 'orders', 'peak-hours', 'revenue', 'services']);
});

test('the days of the two charts are written the same', async ({ page }) => {
  const days = ['2026-12-01', '2026-12-02', '2026-12-03'];
  await trends(page, {
    '/analytics/orders': volume({ daily: days.map((date) => ({ date, total: 3, completed: 2, cancelled: 1 })) }), '/analytics/revenue': revenue({ daily: days.map((date) => ({ date, revenue: 9000 })) }),
  });

  for (const name of ['Order Volume', 'Revenue Overview']) {
    await expect(block(page, name).locator('.recharts-xAxis-tick-labels').getByText('Dec 3', { exact: true }), name).toBeVisible();
    await block(page, name).locator('.recharts-wrapper').hover();
    await expect(block(page, name).getByText('Dec 2, 2026', { exact: true }), name).toBeVisible();
    await expect(block(page, name).getByText(/\d{4}-\d\d-\d\d/), name).toHaveCount(0);
  }
});

test('the hours, the days and the months are the ones of whoever looks', async ({ page }) => {
  const asked = await trends(page);

  const zones = Object.fromEntries(asked.map(({ path, zone }) => [path, zone]));
  for (const path of ['orders', 'revenue', 'peak-hours', 'customers']) expect(zones[`/analytics/${path}`], path).toBe(ZONE);
  await expect(block(page, 'Peak Hours Analysis')).toContainText(`Orders by Day & Hour, on your clock (${ZONE})`);
});

test('with nothing before there is nothing to compare, and not "+0%"', async ({ page }) => {
  await trends(page, {
    '/analytics/orders': volume({ completion_rate: null, orders_change_percent: null, completion_rate_change: null }), '/analytics/revenue': revenue({ revenue_change_percent: null }),
    '/analytics/peak-hours': { ...TRENDS['/analytics/peak-hours'], total_orders: 0, peak_hour: null, peak_day: null },
  });
  for (const [name, label] of [
    ['Order Volume', 'Completion Rate'], ['Peak Hours Analysis', 'Busiest Hour'], ['Peak Hours Analysis', 'Busiest Day'],
  ]) await expect(figure(page, name, label), label).toHaveText('—');
  for (const [name, label] of [['Order Volume', 'Orders'], ['Revenue Overview', 'Total Revenue']]) await expect(figure(page, name, label), label).toHaveText(/^[\d,]+g?$/);
  await expect(page.getByRole('main').getByText(/ in the 30 days before/)).toHaveCount(0);

  // One that stayed the same says so
  await page.unrouteAll();
  await trends(page, { '/analytics/orders': volume({ orders_change_percent: 0 }) });
  await expect(block(page, 'Order Volume')).toContainText('the same as in the 30 days before');
  await expect(block(page, 'Order Volume')).toContainText('4 points lower than in the 30 days before');
  await expect(figure(page, 'Revenue Overview', 'Total Revenue')).toHaveText('225,000g+30%');
});

test('one block says who the customers are and whether they come back', async ({ page }) => {
  await trends(page, { '/analytics/customers': customers({ months: [
    { month: `${THIS_YEAR}-10`, customers: 10, came_back: 4, percent: 40 }, { month: `${THIS_YEAR - 1}-09`, customers: 25, came_back: 0, percent: 0 },
    { month: `${THIS_YEAR - 1}-08`, customers: 3, came_back: 3, percent: null }, { month: `${THIS_YEAR - 1}-07`, customers: 2, came_back: 1, percent: null },
    { month: `${THIS_YEAR - 1}-06`, customers: 1, came_back: 0, percent: null },
  ] }) });
  const said = block(page, 'Customers');

  await expect(said.getByRole('list', { name: 'Do they come back? The first orders of the last 6 months' }).getByRole('listitem')).toHaveText([
    'Of the 10 customers who bought for the first time in October, 40% have bought again.',
    `Of the 25 customers who bought for the first time in September ${THIS_YEAR - 1}, 0% have bought again.`,
    `3 customers bought for the first time in August ${THIS_YEAR - 1}, too few for a percentage: 3 have bought again.`,
    `2 customers bought for the first time in July ${THIS_YEAR - 1}, too few for a percentage: 1 has bought again.`,
    `1 customer bought for the first time in June ${THIS_YEAR - 1}, too few for a percentage: nobody has bought again.`,
  ]);
  await expect(page.getByRole('main').getByText(/retention|churn|return rate|returning|VIP|occasional/i)).toHaveCount(0);
  await expect(said.getByText('Customers', { exact: true }).last().locator('xpath=../..')).toHaveText('Customers112');  // the first one is its title
  for (const [label, value] of [['Average Lifetime Value', '112,500g'], ['Average Orders per Customer', '3.4'], ['Average Days Between Orders', '12.5']]) {
    await expect(figure(page, 'Customers', label)).toHaveText(value);
  }
  await expect(said.getByRole('row').filter({ hasText: '200,000g' }).first()).toContainText(/Bronze.*200,000g.*4.*50,000g/);
  await expect(said).toContainText('Top Customers by Gold Paid, the first 2 of 112');
  await expect(said.getByRole('columnheader', { name: 'Gold Paid' })).toBeVisible();  // it is not the price: a dispute can have given some back
});

test('without customers it says so, and without new ones too', async ({ page }) => {
  await trends(page, { '/analytics/customers': customers({ customers: 0, average_gold: 0, average_orders: 0, average_days_between: null, months: [], top_customers: [] }) });
  await expect(block(page, 'Customers')).toContainText('Nobody has a completed order yet');
  await expect(block(page, 'Customers').getByText(/0g|%/)).toHaveCount(0);

  await page.unrouteAll();
  await trends(page, { '/analytics/customers': customers({ customers: 2, average_days_between: null }) });
  await expect(block(page, 'Customers')).toContainText('Nobody bought for the first time in the last 6 months');
  await expect(figure(page, 'Customers', 'Average Days Between Orders')).toHaveText('—');
  await expect(block(page, 'Customers')).not.toContainText('the first 2 of');
});

// ---------------------------------------------------------------------------------------------- Operations

const RULE = { id: 'rule-1', service_id: null, service_name: null, category: null, is_global: true, max_assignment_time: 60, max_start_time: 120, max_completion_time: null, warning_threshold: 75, critical_threshold: 90 };
const operations = (configs: object[]) => ({
  ...manyOfEach().answers, '/operations/sla/config': { configs }, '/operations/sla/breaches': { breaches: [], total: 0 },
  '/operations/sla/stats': { period_days: 30, total_orders: 25, total_breaches: 1, breach_rate: 4, by_type: { assignment: 0, start: 0, completion: 1 } },
  '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
});

for (const [name, configs] of [['no rules', []], ['a rule', [RULE]]] as const) {
  test(`every order is watched with the expected duration of its service, with ${name}`, async ({ page }) => {
    const { asked } = await open(page, '/admin/analytics/operations', { user: ADMIN, answers: operations([...configs]) });
    const watched = block(page, 'Time Limits');

    await expect(watched).toContainText('Each order is watched with the expected duration of its service. A time limit changes it, and also says how long an order can wait to be assigned and to start.');
    await expect(watched.getByText('No time limits yet')).toHaveCount(configs.length ? 0 : 1);
    await expect(watched).not.toContainText('start monitoring');
    await expect(block(page, 'Late Orders')).toContainText('Assignment 0 · Start 0 · Completion 1');
    if (configs.length) await expect(watched).toContainText('Assignment: 1h · Start: 2h · Completion: expected duration of the service');

    await watched.getByRole('button', { name: 'Create Time Limit' }).click();
    await expect(page.getByRole('dialog').getByLabel('Completion (minutes)')).toHaveAccessibleDescription('Empty: the expected duration of the service.');
    // Nobody could make a shift, and nothing read them
    await expect(page.getByText(/shift/i)).toHaveCount(0);
    expect(asked.filter(({ path }) => path.includes('shift'))).toEqual([]);
  });
}

test('a rule whose completion time is emptied goes back to the expected duration of the service', async ({ page }) => {
  let rule = { ...RULE, max_completion_time: 240 as number | null };
  const { asked } = await open(page, '/admin/analytics/operations', { user: ADMIN, answers: {
    ...operations([]), '/operations/sla/config': () => ({ json: { configs: [rule] } }),
    'PUT /operations/sla/config/rule-1': (sent) => { rule = { ...rule, ...sent }; return { json: {} }; },
  } });
  const watched = block(page, 'Time Limits'), time = page.getByRole('dialog').getByLabel('Completion (minutes)');
  await expect(watched).toContainText('Completion: 4h');

  await watched.getByRole('button', { name: 'Edit All Services' }).click();
  await expect(time).toHaveValue('240');
  await time.fill('');
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(watched).toContainText('Completion: expected duration of the service');
  expect(asked.find(({ method }) => method === 'PUT')!.body).toEqual({
    max_assignment_time: 60, max_start_time: 120, max_completion_time: null, warning_threshold: 75, critical_threshold: 90,
  });
});

for (const [width, height] of [[390, 844], [768, 1024], [1366, 768]]) {
  test(`the button of a time limit is in one line at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await open(page, '/admin/analytics/operations', { user: ADMIN, answers: operations([]) });
    const button = page.getByRole('button', { name: 'Create Time Limit' });

    await expect(button).toBeVisible();
    expect(await button.evaluate((element) => {
      const text = document.createRange();
      text.selectNodeContents(element.lastChild!);  // without its icon
      return new Set([...text.getClientRects()].map(({ top }) => Math.round(top))).size;
    })).toBe(1);
    await isOnTheScreen(button);
    expect(await over(page)).toEqual([]);
  });
}

// ------------------------------------------------------------------------------------------------ Bundles & Sales

const SALE = {
  id: 'sale-1', name: 'Winter Sale', description: null, banner_image_url: null, discount_type: 'percentage', discount_value: 15, applies_to: 'all', category: null, service_ids: null,
  starts_at: '2026-12-01T10:00:00', ends_at: '2126-12-01T10:00:00', is_active: true, max_uses: null, times_used: 0, show_on_homepage: true, homepage_priority: 0, time_remaining_seconds: 1800,
  is_available: true, created_at: '2026-12-01T10:00:00',
};
const OTHER_GAME = { id: 'game-2', name: 'Classic', slug: 'classic', subtitle: null, is_active: true, sort_order: 2, service_count: 0, image_url: null };
const CATALOG = {
  ...manyOfEach().answers, '/games/all': [{ ...OTHER_GAME, id: 'game-1', name: 'Retail', slug: 'retail' }, OTHER_GAME],
  '/marketing/bundles/all': { bundles: [{ ...BUNDLE, price_eu: 80000, price_us: 80000, price_kr: 0, price_tw: 0 }] }, '/marketing/flash-sales/all': { flash_sales: [SALE] },
};

test('the bundles and the sales have a page of their own in the menu', async ({ page }) => {
  await open(page, '/admin/catalog/services', { user: ADMIN, answers: CATALOG });
  await page.getByRole('navigation').getByRole('link', { name: 'Bundles & Sales' }).click();

  await expect(page).toHaveURL('/admin/catalog/bundles');
  await expect(page.getByRole('heading', { level: 1, name: 'Bundles & Sales' })).toBeVisible();
  await expect(block(page, 'Bundles')).toContainText(BUNDLE.name);
  await expect(block(page, 'Flash Sales')).toContainText('Winter Sale');
  await expect(page.getByRole('main')).not.toContainText(SERVICE.description);

  // The game is of the bundles: a sale is of all of them
  for (const game of ['Classic', 'Unassigned']) {
    await block(page, 'Bundles').getByRole('combobox', { name: 'Game' }).selectOption(game);
    await expect(block(page, 'Bundles').getByText('No bundles match your filters'), game).toBeVisible();
  }
  await expect(block(page, 'Flash Sales')).toContainText('Winter Sale');

  for (const [button, title] of [['Create Bundle', 'Create Bundle'], ['Create Flash Sale', 'Create Flash Sale']]) {
    await page.getByRole('button', { name: button }).click();
    await isOnTheScreen(page.getByRole('dialog', { name: title }).getByRole('heading', { name: title }));
    await page.keyboard.press('Escape');
    await expect(page.getByRole('dialog')).toHaveCount(0);
  }
});

test('Services has only services', async ({ page }) => {
  const { asked } = await open(page, '/admin/catalog/services', { user: ADMIN, answers: CATALOG });

  await expect(page.getByRole('main').getByRole('heading', { name: SERVICE.name })).toBeVisible();
  await expect(page.getByRole('main').getByText(/bundle|flash sale/i)).toHaveCount(0);
  expect(asked.filter(({ path }) => path.startsWith('/marketing/')).map(({ path }) => path)).toEqual([]);
});

for (const old of ['/admin/catalog/services?bundle=bundle-1', '/admin/catalog/services?sale=sale-1', '/admin/catalog/services#bundles', '/admin/catalog/services#flash-sales']) {
  test(`an old address with a bundle or a sale opens their page: ${old}`, async ({ page }) => {
    await open(page, old, { user: ADMIN, answers: CATALOG });

    await expect(page).toHaveURL('/admin/catalog/bundles');
    await expect(block(page, 'Bundles')).toContainText(BUNDLE.name);
  });
}

// --------------------------------------------------------------------------------------------------- Applications

const tab = (page: Page, name: string) => page.getByRole('tab', { name });
/** The tab says that it is open before its table is there: each kind has a column that the other one does not. */
async function show(page: Page, name: 'Boosters' | 'Advertisers') {
  await tab(page, name).click();
  await expect(page.getByRole('columnheader', { name: name === 'Boosters' ? 'Specialties' : 'Languages' })).toBeVisible();
}
const rows = (page: Page) => page.getByRole('main').getByRole('row').filter({ has: page.getByRole('cell') });

test('the applications are one table with two tabs, each with how many wait', async ({ page }) => {
  await open(page, '/admin/people/applications', { user: ADMIN, answers: manyOfEach().answers });

  await expect(page.getByRole('tab')).toHaveText([/^Boosters\s*3 pending$/, /^Advertisers\s*1 pending$/]);
  await expect(page.getByRole('table')).toHaveCount(1);
  await expect(tab(page, 'Boosters')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('columnheader', { name: 'Specialties' })).toBeVisible();
  await expect(page.getByText('Showing 1-25 of 112 results')).toBeVisible();
  // The numbers that nobody used
  await expect(page.getByRole('main').getByText('Total', { exact: true })).toHaveCount(0);

  await tab(page, 'Advertisers').press('Enter');
  await expect(page).toHaveURL('/admin/people/applications?tab=advertisers');
  await expect(tab(page, 'Advertisers')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('table')).toHaveCount(1);
  await expect(page.getByRole('columnheader', { name: 'Languages' })).toBeVisible();
  await expect(rows(page)).toHaveCount(1);
  await rows(page).first().click();
  await expect(page.getByRole('dialog', { name: 'Advertiser Application' })).toBeVisible();
  await page.keyboard.press('Escape');

  await show(page, 'Boosters');
  await expect(page).toHaveURL('/admin/people/applications');
  await rows(page).first().click();
  await expect(page.getByRole('dialog', { name: 'Booster Application' })).toBeVisible();
});

test('each tab has its filter, and the address of before still opens the ones that wait', async ({ page }) => {
  await open(page, '/admin/people/applications?boosters=pending&advertisers=pending', { user: ADMIN, answers: manyOfEach().answers });
  const status = page.getByRole('combobox', { name: 'Status' });
  await expect(rows(page)).toHaveCount(3);
  await expect(status).toHaveValue('pending');
  await expect(status.getByRole('option')).toHaveText(['All Statuses', 'Pending', 'Approved', 'Rejected']);  // nothing puts one in review

  await status.selectOption('Rejected');
  await expect(page).toHaveURL('/admin/people/applications?boosters=rejected&advertisers=pending');
  await expect(page.getByRole('main')).toContainText('No results match your filters');
  await tab(page, 'Advertisers').click();
  await expect(status).toHaveValue('pending');
  await expect(rows(page)).toHaveCount(1);
});

test('an old address with the ones in review shows all of them, and the filter says so', async ({ page }) => {
  await open(page, '/admin/people/applications?boosters=reviewing&advertisers=reviewing', { user: ADMIN, answers: manyOfEach().answers });
  const status = page.getByRole('combobox', { name: 'Status' });

  await expect(page.getByText('Showing 1-25 of 112 results')).toBeVisible();
  await expect(status).toHaveValue('');
  await status.selectOption('Pending');
  await expect(rows(page)).toHaveCount(3);
});

test('what is answered is not waiting any more', async ({ page }) => {
  const { answers } = manyOfEach();
  let waiting = 1;
  await open(page, '/admin/people/applications?tab=advertisers', { user: ADMIN, answers: {
    ...answers, '/admin/advertiser-applications/stats': () => ({ json: { pending: waiting } }),
    'PATCH /admin/advertiser-applications/app-Advertiser-1/review': () => { waiting = 0; return { json: {} }; },
  } });
  await expect(tab(page, 'Advertisers')).toContainText('1 pending');

  await rows(page).filter({ hasText: 'Advertiser 1' }).click();  // the number of the tab can come before the table
  await page.getByRole('dialog').getByRole('button', { name: 'Approve' }).click();

  await expect(tab(page, 'Advertisers')).toContainText('0 pending');
  await expect(page.getByText('Advertiser application approved')).toBeVisible();
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

/** Ana asked for both. Her booster application waits, and the other one was refused. Bea asked for one. */
const toBoost = { ...person(1, 'Ana'), id: 'to-boost', discord_username: 'Ana', experience_description: 'Ten years of keys', other: { id: 'to-sell', status: 'rejected' } };
const toSell = { ...person(1, 'Ana', 'rejected'), id: 'to-sell', discord_username: 'Ana', hours_per_week: 12, why_join: 'I know many people', other: { id: 'to-boost', status: 'pending' } };
const of = <Row extends { id: string; status: string }>(rows: Row[], kind: string) => ({
  [`/admin/${kind}-applications`]: (_body: unknown, query: URLSearchParams) => ({ json: rows.filter((row) => !query.get('status') || row.status === query.get('status')) }),
  ...Object.fromEntries(rows.map((row) => [`/admin/${kind}-applications/${row.id}`, row])),
});
const bea = { ...person(2, 'Bea'), discord_username: 'Bea' };
const ASKED_FOR_BOTH = { ...nothingYet(), ...of([toBoost, bea], 'booster'), ...of([toSell], 'advertiser') };
const panel = (page: Page, name: 'Booster' | 'Advertiser') => page.getByRole('dialog', { name: `${name} Application` });

for (const [width, height] of [[390, 844], [768, 1024], [1366, 768]]) {
  test(`who asked for both is seen in the list, and one application opens the other, at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    // The other one is not in the list with this filter, and it opens all the same
    await open(page, '/admin/people/applications?boosters=pending&advertisers=pending', { user: ADMIN, answers: ASKED_FOR_BOTH });
    const main = page.getByRole('main'), both = main.getByRole('link', { name: 'Also as an advertiser' });
    await expect(main.getByText('Bea', { exact: true })).toBeVisible();
    await expect(both).toHaveCount(1);
    await both.click();

    await expect(page).toHaveURL('/admin/people/applications?boosters=pending&advertisers=pending&tab=advertisers&application=to-sell');
    await expect(tab(page, 'Advertisers')).toHaveAttribute('aria-selected', 'true');
    await expect(panel(page, 'Advertiser')).toContainText('I know many people');
    await expect(panel(page, 'Advertiser')).toContainText('Rejected');
    const back = panel(page, 'Advertiser').getByRole('link', { name: 'Their booster application' });
    await isOnTheScreen(back);
    await expect(back.locator('xpath=..')).toContainText('Pending');
    await back.click();

    await expect(page).toHaveURL('/admin/people/applications?boosters=pending&advertisers=pending&application=to-boost');
    await expect(panel(page, 'Booster')).toContainText('Ten years of keys');
    await expect(panel(page, 'Advertiser')).toHaveCount(0);
    // It is in the address: it can be sent to another admin
    await page.reload();
    await expect(panel(page, 'Booster')).toContainText('Ten years of keys');
    await page.keyboard.press('Escape');
    await expect(page).toHaveURL('/admin/people/applications?boosters=pending&advertisers=pending');
    await expect(page.getByRole('dialog')).toHaveCount(0);
    expect(await over(page)).toEqual([]);
  });
}

test('what is answered of one is seen in the other one', async ({ page }) => {
  const now = { booster: 'pending' };
  await open(page, '/admin/people/applications?tab=advertisers', { user: ADMIN, answers: {
    ...ASKED_FOR_BOTH, '/admin/booster-applications': () => ({ json: [{ ...toBoost, status: now.booster }] }),
    '/admin/advertiser-applications': () => ({ json: [{ ...toSell, other: { id: 'to-boost', status: now.booster } }] }),
    'PATCH /admin/booster-applications/to-boost/review': () => { now.booster = 'approved'; return { json: {} }; },
  } });
  await page.getByRole('main').getByRole('link', { name: 'Also as a booster' }).click();
  await panel(page, 'Booster').getByRole('button', { name: 'Approve' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);

  await show(page, 'Advertisers');
  await rows(page).first().click();
  await expect(panel(page, 'Advertiser').getByRole('link', { name: 'Their booster application' }).locator('xpath=..')).toContainText('Approved');
});

test('the longest name does not go over what it is called in the panel', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, '/admin/people/applications?application=to-boost', { user: ADMIN, answers: { ...ASKED_FOR_BOTH, ...of([{ ...toBoost, discord_username: 'W'.repeat(32) }], 'booster') } });
  const name = panel(page, 'Booster').getByText('W'.repeat(32), { exact: true });
  await expect(name).toBeVisible();

  // Neither over what it is called, at its left, nor out of the panel
  const room = await name.evaluate((one) => {
    const text = document.createRange();
    text.selectNodeContents(one);
    const its = text.getBoundingClientRect(), row = one.closest('.justify-between')!;
    return [its.left - row.firstElementChild!.getBoundingClientRect().right, row.getBoundingClientRect().right - its.right];
  });
  for (const free of room) expect(free).toBeGreaterThanOrEqual(-0.5);
});

test('a language as long as its box takes stays in its place in the panel', async ({ page }) => {
  const long = 'W'.repeat(200);
  for (const [width, height] of [[390, 844], [1366, 768]]) {
    await page.setViewportSize({ width, height });
    await open(page, '/admin/people/applications?tab=advertisers&application=to-sell', { user: ADMIN, answers: { ...ASKED_FOR_BOTH, ...of([{ ...toSell, languages: ['English', long] }], 'advertiser') } });
    const language = panel(page, 'Advertiser').getByText(long, { exact: true });
    await expect(language).toBeVisible();

    const beyond = await language.evaluate((one) => one.getBoundingClientRect().right - one.parentElement!.getBoundingClientRect().right);
    expect(beyond, `${width}`).toBeLessThanOrEqual(0);
    expect(await over(page), `${width}`).toEqual([]);
  }
});

test('the notes that are written for one application are not in the other', async ({ page }) => {
  const answered = { ...toSell, admin_notes: 'Come back later' };
  await open(page, '/admin/people/applications?application=to-boost', { user: ADMIN, answers: { ...ASKED_FOR_BOTH, ...of([answered], 'advertiser') } });
  const notes = page.getByRole('textbox', { name: 'Admin Notes (optional)' });
  await notes.fill('She is good');
  await panel(page, 'Booster').getByRole('link', { name: 'Their advertiser application' }).click();
  // It was answered: what was written then is only read
  await expect(panel(page, 'Advertiser').getByText('Come back later')).toBeVisible();
  await expect(notes).toHaveCount(0);
  await panel(page, 'Advertiser').getByRole('link', { name: 'Their booster application' }).click();
  await expect(notes).toHaveValue('');
});

test('an application that is not there any more says so, and its panel closes', async ({ page }) => {
  await open(page, '/admin/people/applications?application=gone', { user: ADMIN, answers: ASKED_FOR_BOTH });

  await expect(panel(page, 'Booster')).toContainText("We couldn't load this application.");
  await expect(panel(page, 'Booster').getByRole('button', { name: 'Approve' })).toHaveCount(0);
  await panel(page, 'Booster').getByRole('button', { name: 'Close panel' }).click();
  await expect(page).toHaveURL('/admin/people/applications');
});

test('the two kinds say what both ask in the same way, and nothing that nobody asks', async ({ page }) => {
  await open(page, '/admin/people/applications', { user: ADMIN, answers: ASKED_FOR_BOTH });
  for (const [name, hours, wrote] of [['Boosters', '10h', ['Experience']], ['Advertisers', '12h', ['Experience', 'Why do they want to join?']]] as const) {
    await show(page, name);
    await expect(page.getByRole('columnheader', { name: 'Hours/Week' })).toBeVisible();
    await rows(page).filter({ hasText: 'Ana' }).click();
    const details = page.getByRole('dialog');
    await expect(details.getByText('Hours/Week').locator('xpath=..')).toContainText(hours);
    for (const question of wrote) await expect(details.getByText(question, { exact: true })).toBeVisible();
    await expect(details.getByText(/Payout Preference|Experience Level|Availability/)).toHaveCount(0);
    await page.keyboard.press('Escape');
  }
});

test('the card of Command Center opens the tab that has some', async ({ page }) => {
  await open(page, '/admin', { user: ADMIN, answers: { ...nothingYet(), '/admin/advertiser-applications/stats': { pending: 1 } } });

  await page.getByRole('link', { name: /Open Applications/ }).click();

  await expect(page).toHaveURL('/admin/people/applications?boosters=pending&advertisers=pending&tab=advertisers');
  await expect(tab(page, 'Advertisers')).toHaveAttribute('aria-selected', 'true');
});

test('the box of a service in its chart stays on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const services = [1, 2].map((n) => ({ service_id: `s-${n}`, name: `Mythic+ Keystone Dungeon With Every Bonus Loot Option ${n}`, category: 'MYTHIC_PLUS', completed_orders: n, total_revenue: n * 450_000 }));
  await trends(page, { '/analytics/services': { period_days: 30, services, by_category: [] } });

  const chart = block(page, 'Top Services by Revenue');
  await chart.scrollIntoViewIfNeeded();
  await chart.locator('.recharts-bar-rectangle').first().hover();
  await expect(chart.getByText('900,000g', { exact: true })).toBeVisible();
  expect(await over(page)).toEqual([]);
  // The bars have more room than the names
  const bars = (await chart.locator('.recharts-cartesian-grid').boundingBox())!;
  expect(bars.width).toBeGreaterThan(130);
});

for (const [width, height] of [[390, 844], [768, 1024], [1366, 768]]) {
  test(`no figure of Revenue & Trends goes over the edge at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await trends(page, {
      '/analytics/customers': customers({ customers: 12_345, average_gold: 25_000_000, months: [{ month: `${THIS_YEAR - 1}-09`, customers: 125, came_back: 50, percent: 40 }] }),
      '/analytics/revenue': revenue({ total_revenue: 125_000_000, average_order_value: 25_000_000 }), '/analytics/advertiser-performance': {
        period_days: 30, advertisers: [], tier_summary: [{ tier: 'platinum', name: 'Platinum', count: 12, orders: 345, commission: 25_000_000, rate_display: '30%' }],
        summary: { total_sourced_orders: 1234, completed_orders: 345, conversion_rate: 33.3, total_commission_gold: 25_000_000, avg_commission_per_order: 1_250_000 },
      },
    });
    expect(await over(page)).toEqual([]);
  });

  for (const [path, says] of [['/admin/catalog/bundles', BUNDLE.name], ['/admin/catalog/services', SERVICE.name], ['/admin/people/applications?tab=advertisers', 'Advertiser 1']]) {
    test(`nothing goes over the edge at ${width} pixels: ${path}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      await open(page, path, { user: ADMIN, answers: CATALOG });
      await expect(page.getByRole('main').getByText(says).first()).toBeVisible();
      expect(await over(page)).toEqual([]);
      const game = page.getByRole('main').getByRole('combobox', { name: 'Game' });
      if (path.includes('catalog')) expect((await game.boundingBox())!.width).toBeGreaterThan(100);  // it can be read
    });
  }
}
