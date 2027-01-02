import { readFileSync } from 'node:fs';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { ADMIN, LONG, manyOfEach, nothingYet, person } from './panel-lists-data';
import { SCREENS, fitsTheScreen, open } from './shop';

/** What the admins read of the people and of what was done: Users, Applications, Reviews, the Audit Log and Revenue & Trends. In words, with the dates
 *  and the gold of every page, and nothing that is not about who it says. The API is mocked. */

const BOSS = { ...ADMIN, is_owner: true };
const main = (page: Page) => page.getByRole('main');
const go = (page: Page, path: string, more: object = {}, all: object = manyOfEach().answers) => open(page, path, { user: BOSS, answers: { ...all, ...more } });
const rows = (page: Page) => main(page).locator('tbody').getByRole('row');
/** What something is worth, next to its name. */
const fact = (where: Locator, name: string) => where.getByText(name, { exact: true }).locator('xpath=following-sibling::*[1]');
const nothingOver = async (page: Page) => {
  expect(await fitsTheScreen(page)).toBe(true);
  expect(await main(page).evaluate((one) => one.scrollWidth <= one.clientWidth)).toBe(true);
};
async function file(page: Page, where: Page | Locator = page): Promise<string[]> {
  const download = page.waitForEvent('download');
  await where.getByRole('button', { name: 'Export CSV' }).first().click();
  return readFileSync(await (await download).path(), 'utf8').split('\r\n');
}

// ------------------------------------------------------------------------------------------------------------- Users

const user = (name: string, more: object = {}) => ({
  id: `u-${name}`, discord_id: '900000000000000001', discord_username: name, discord_avatar: null, email: null, role: 'customer', roles: ['customer'], is_banned: false, ban_reason: null, is_guild_member: true,
  is_available: true, total_completed: 0, average_rating: null, battle_tag: 'Zoe#2134', advertiser_tier: 'bronze', created_at: '2025-12-22T10:00:00', affiliate: null, referral_code: null, said_specialties: null, ...more,
});
const USERS = [user('Zoë'), user(LONG, { role: 'booster', roles: ['customer', 'booster', 'advertiser'], total_completed: 7, average_rating: 4.5 }), user('Bruno', { is_guild_member: false }), user('Old Hand', { total_completed: 3 })];
const ofUser = async (page: Page, name: string) => {
  await rows(page).filter({ hasText: name }).click();
  return page.getByRole('dialog', { name });
};

test('Users says who is not in the Discord server, and the day that each one joined', async ({ page }) => {
  await go(page, '/admin/people/users', { '/admin/users': USERS });

  await expect(rows(page).filter({ hasText: 'Bruno' })).toContainText('Not in the Discord server');
  await expect(rows(page).filter({ hasText: 'Zoë' })).not.toContainText('Discord server');
  await expect(rows(page).filter({ hasText: 'Zoë' })).toContainText(/Dec 22, 2025$/);
  await expect(page.getByText(/guild/i)).toHaveCount(0);
  await expect(main(page).getByRole('combobox', { name: 'Role' })).toBeVisible();
  expect((await file(page)).slice(1).map((line) => /"?(Customer|Booster, Advertiser)"?,Active/.exec(line)?.[1])).toEqual(['Customer', 'Booster, Advertiser', 'Customer', 'Customer']);  // every role
});

test('the panel of somebody has all their roles, and what is of a booster only for who boosts', async ({ page }) => {
  await go(page, '/admin/people/users', { '/admin/users': USERS });
  const OF_A_BOOSTER = ['Available', 'Completed as a Booster', 'Average Rating'];

  const zoe = await ofUser(page, 'Zoë');
  await expect(fact(zoe, 'Roles')).toHaveText('Customer');
  await expect(fact(zoe, 'In the Discord Server')).toHaveText('Yes');
  await expect(fact(zoe, 'Joined')).toHaveText('Dec 22, 2025');
  await expect(fact(zoe, 'BattleTag')).toHaveText('Zoe#2134');
  for (const name of OF_A_BOOSTER) await expect(zoe.getByText(name, { exact: true }), name).toHaveCount(0);
  await page.keyboard.press('Escape');

  const booster = await ofUser(page, LONG);
  await expect(fact(booster, 'Roles')).toHaveText(/^Booster\s*Advertiser$/);
  await expect(fact(booster, 'Completed as a Booster')).toHaveText('7');
  await expect(fact(booster, 'Average Rating')).toHaveText('4.5');
  await expect(booster.getByRole('combobox', { name: 'Advertiser Tier' })).toBeVisible();
  await page.keyboard.press('Escape');

  const old = await ofUser(page, 'Old Hand');
  await expect(fact(old, 'Completed as a Booster')).toHaveText('3');  // they do not boost now, and they did
  await expect(old.getByText('Average Rating')).toHaveCount(0);  // nobody rated them
});

test('the buttons of an application are the ones of the design, and what they wrote has its box', async ({ page }) => {
  await go(page, '/admin/people/applications', { '/admin/booster-applications': [person(1, 'Ana')] });
  await rows(page).filter({ hasText: 'Ana 1' }).click();
  const panel = page.getByRole('dialog', { name: 'Booster Application' });

  await expect(panel.getByRole('button', { name: 'Approve' })).toHaveClass(/btn-primary/);
  for (const name of ['Reject', 'Delete']) await expect(panel.getByRole('button', { name }), name).toHaveClass(/btn-danger/);
  await expect(fact(panel, 'Hours/Week')).toHaveText('10h');
  expect(await panel.getByText('Years of it').evaluate((text) => getComputedStyle(text).backgroundColor)).toBe('rgb(15, 10, 26)');
});

// -------------------------------------------------------------------------------------------------- empty and filtered

const ANALYTICS = {
  '/analytics/orders': { period_days: 30, total_orders: 25, completed_orders: 4, cancelled_orders: 16, in_progress_orders: 5, completion_rate: 20, cancellation_rate: 64, orders_change_percent: 12.5, completion_rate_change: -4, daily: [{ date: '2026-12-19', total: 9, completed: 2, cancelled: 1 }] },
  '/analytics/revenue': { period_days: 30, total_revenue: 225_000, total_orders: 5, average_order_value: 45_000, revenue_change_percent: 30, daily: [{ date: '2026-12-19', revenue: 9000 }], weekly: [], monthly: [] },
  '/analytics/services': { period_days: 30, services: [], by_category: [] },
  '/analytics/peak-hours': { period_days: 30, total_orders: 25, by_hour: [], by_day: [], heatmap: [{ day: 0, day_name: 'Monday', hour: 20, orders: 3 }], peak_hour: '20:00', peak_day: 'Sunday' },
  '/analytics/customers': {
    customers: 2, average_gold: 112_500, average_orders: 3.4, average_days_between: 12.5, months: [], tiers: [{ tier: 'gold', name: 'Gold', customers: 2 }],
    top_customers: [{ id: 'c-1', name: LONG, tier: 'gold', tier_name: 'Gold', total_gold_spent: 200_000, order_count: 4, avg_order_value: 50_000, first_order: '2025-10-01', last_order: '2026-12-30' }],
  },
  '/analytics/advertiser-performance': {
    period_days: 30, advertisers: [{ id: 'a-1', name: 'Bruno', tier: 'silver', tier_name: 'Silver', orders_sourced: 5, completed: 2, conversion_rate: 40, total_commission: 9000, avg_order_value: 45000 }],
    tier_summary: [{ tier: 'silver', name: 'Silver', count: 1, orders: 5, commission: 9000, rate_display: '20%' }], summary: { total_sourced_orders: 5, completed_orders: 2, conversion_rate: 40, total_commission_gold: 9000, avg_commission_per_order: 4500 },
  },
  '/analytics/booster-performance': [
    { id: 'b-1', name: 'Ana', avatar: null, total_completed: 12, average_rating: 4.8, avg_response_minutes: 12, acceptance_rate: 0.9, active_orders: 1, specialties: [], is_available: true },
    { id: 'b-2', name: LONG, avatar: null, total_completed: 0, average_rating: null, avg_response_minutes: null, acceptance_rate: null, active_orders: 0, specialties: [], is_available: false },
  ],
  '/analytics/booster-performance/b-1/trends': { data: ['2026-12-01', '2026-12-08'].map((period, i) => ({ period, completions: 2 + i, avg_rating: 4.5, avg_response_minutes: 20, earnings: 9000 })), start_date: '', end_date: '', granularity: 'week' },
};

for (const [path, none, narrow] of [
  ['/admin/people/users', 'No users yet', async (page: Page) => { await main(page).getByRole('combobox', { name: 'Role' }).selectOption('Admin'); }],
  ['/admin/people/applications', 'No booster applications yet', async (page: Page) => { await main(page).getByRole('combobox', { name: 'Status' }).selectOption('Pending'); }],
  ['/admin/system/audit', 'Nothing in the log yet', async (page: Page) => { await main(page).getByLabel('From', { exact: true }).fill('2026-12-01'); }],
  ['/admin/payments/transactions', 'No transactions yet', null], ['/admin/system/partners', 'No partners yet', null], ['/admin/orders', 'No orders yet', async (page: Page) => { await main(page).getByRole('combobox', { name: 'Status' }).selectOption('Pending'); }],
  ['/admin/orders/disputes', 'No disputes yet', async (page: Page) => { await main(page).getByRole('combobox', { name: 'Status of the disputes' }).selectOption('Closed'); }],
] as const) {
  test(`an empty list says it once, and one that a filter leaves empty says that: ${path}`, async ({ page }) => {
    await go(page, path, { '/admin/users': [], '/admin/partners': [] }, nothingYet());

    await expect(main(page).getByText(none, { exact: true })).toBeVisible();
    await expect(main(page).getByText(/will appear here|submitted yet|registered yet/)).toHaveCount(0);
    if (!narrow) return;
    await narrow(page);
    await expect(main(page).getByText('No results match your filters')).toBeVisible();
    await expect(main(page).getByText(none, { exact: true })).toHaveCount(0);
  });
}

// ----------------------------------------------------------------------------------------------------- the Audit Log

const log = (n: number, action: string, action_name: string, type: string, type_name: string, resource_name: string, details: object, more: object = {}) => ({
  id: `log-${n}`, user_id: ADMIN.id, user_name: 'Boss', user_role: 'admin', action, action_name, resource_type: type, resource_type_name: type_name, resource_id: `id-${n}`, resource_name, details, ip_address: '203.0.113.7',
  created_at: `2025-12-30T10:0${n}:00`, ...more,
});
const LOGS = [
  log(9, 'refund_issued', 'Refund Issued', 'order', 'Order', 'WOW-0027', { type: 'loyalty_balance_refund', refunded_gold: 5000, new_loyalty_balance: 12500, reason: 'RUN-3 was cancelled' }, { user_id: null, user_name: null, user_role: null, ip_address: null }),
  log(8, 'raid_run_scheduled', 'Raid Run Scheduled', 'raid_run', 'Raid run', 'RUN-3', { region: 'eu', start_at: '2027-01-03T19:00:00', boosters_rate_bp: 6500, leader_id: 'id-of-ana', sells: [{ name: 'VIP', price: 120000, max_sold: 2 }, { name: 'Shared loot', price: 80000, max_sold: null }] }),
  log(7, 'admin_setting_changed', 'Setting Changed', 'customer_loyalty_tier_config', 'Loyalty tier', 'Silver', { tier: 'silver', changes: { discount_percentage: { before: 3, after: 5 }, price_eu: { old: 80000, new: 90000 } } }),
  log(6, 'transaction', 'Payment Received', 'transaction', 'Transaction', 'WOW-0030 - 50000g', { source: 'web', gold_amount: 50000, without_code: true }), log(5, 'user_banned', 'User Banned', 'user', 'User', 'mira_healz', { reason: null }),
];
const AUDIT = { '/admin/audit-logs': { logs: LOGS, total: 5, orders: { 'WOW-0027': 'id-9', 'WOW-0030': 'id-30' } }, '/admin/audit-logs/actions': { actions: [{ value: 'refund_issued', label: 'Refund Issued' }] } };

test.describe('the Audit Log', () => {
  test.use({ timezoneId: 'Europe/Madrid' });

  test('speaks in words in its table, in what a row opens and in its file', async ({ page }) => {
    await go(page, '/admin/system/audit', AUDIT);
    const line = (text: string) => rows(page).filter({ hasText: text });

    await expect(line('WOW-0027')).toHaveText(/^Dec 30, 2025, 11:09 AM\s*System\s*Refund Issued\s*WOW-0027Order\s*Refunded Gold: 5,000g · New Loyalty Balance: 12,500g · Type: Loyalty balance refund/);
    await expect(line('RUN-3').last()).toContainText("Region: EU · Starts: Jan 3, 2027, 08:00 PM · Boosters' Part: 65%");
    await expect(line('Silver')).toContainText('Loyalty tier');
    await expect(line('Silver')).toContainText('Discount Percentage: 3% → 5%');
    await expect(line('Silver')).toContainText('Price EU: 80,000g → 90,000g');
    await expect(line('WOW-0030')).toContainText('WOW-0030 · 50,000g');
    await expect(line('mira_healz')).toContainText('mira_healz');  // somebody chose it
    await expect(main(page).getByRole('table')).not.toContainText(/[{}"]|raid_run|refund_issued|id-of-ana/);

    await line('WOW-0027').getByRole('button', { name: 'Details' }).click();
    const panel = page.getByRole('dialog', { name: 'Audit Log Detail' });
    await expect(fact(panel, 'User')).toHaveText('System');
    await expect(fact(panel, 'New Loyalty Balance')).toHaveText('12,500g');
    await expect(panel.getByText(/Role|IP Address/)).toHaveCount(0);  // it has none
    await expect(panel).not.toContainText(/[{}"]|JSON/);
    await page.keyboard.press('Escape');
    await line('RUN-3').last().getByRole('button', { name: 'Details' }).click();
    await expect(fact(panel, 'Leader ID')).toHaveText('id-of-ana');
    await expect(fact(panel, 'Sells')).toHaveText('Name: VIP · Price: 120,000g · At Most: 2; Name: Shared loot · Price: 80,000g');
    await page.keyboard.press('Escape');

    const lines = await file(page);
    expect(lines[1]).toContain('System,Refund Issued,Order: WOW-0027,');
    expect(lines.join('\n')).not.toMatch(/[{}]|raid_run|\(\)/);
  });

  test('says each detail as the pages have it, and leaves in the row what it does not say yet', async ({ page }) => {
    const says = (n: number, details: object, more: object = {}) => log(n, 'x', `Line ${n}`, 'thing', 'Thing', `Thing ${n}`, details, more);
    const lines: [ReturnType<typeof log>, string | RegExp][] = [
      [says(1, { change: 'created', permissions: ['catalog:read'], rate_limit_per_minute: 60, max_unpaid_orders: 20 }), 'Change: Created · Permissions: Read the catalog · Requests per Minute: 60 · Unpaid Orders at Once: 20'],
      [says(2, { step: 'moved', was_paid_to: 'Bankchar-Argent Dawn' }), 'Step: Moved · Was Paid To: Bankchar-Argent Dawn'],  // a name is as they wrote it
      [says(3, { total_gold: 80000, reorder_from: '6f9c2d54-0000-4000-8000-000000000001' }), 'Total: 80,000g'],
      [says(4, { milestone: 'fifth_order', threshold: 5, reward_type: 'bonus_gold', reward_value: 50000 }), 'Reward Value: 50,000g · Milestone: Fifth order · Completed Orders: 5 · Reward Type: Bonus gold'],
      [says(5, { changes: { discount_type: { old: 'percentage', new: 'flat' }, discount_value: { old: 15, new: 5000 } } }), 'Discount Type: Percentage → Flat · Discount Value: 15% → 5,000g'],
      // Who it is about and who did it are in the line already, and `bulk` is of the program
      [says(6, { booster_name: LONG, admin_username: 'Boss', bulk: false, amount: 50000, order_ids: ['a', 'b'] }, { resource_name: LONG }), 'Amount: 50,000g'],
      [says(7, { old_booster_id: 'id-of-ana', new_booster_id: 'id-of-bea', reason: 'Shift change' }), 'Reason: Shift change'],
      [says(8, { gold_amount: 50000 }, { user_name: 'System', user_role: 'system' }), 'Gold Amount: 50,000g'],
      [says(9, { limit: 50000, min_completion_rate: 0.8, history_kept: true }), 'Limit: 50,000g · Completion Rate Needed: 80% · History Kept: Yes'],
      [says(10, { old_total_gold: 80000, new_total_gold: 70000 }), 'Old Total: 80,000g · New Total: 70,000g'],
    ];
    await go(page, '/admin/system/audit', { ...AUDIT, '/admin/audit-logs': { logs: lines.map(([line]) => line), total: lines.length, orders: {} } });

    for (const [n, [line, said]] of lines.entries()) await expect(rows(page).filter({ hasText: line.action_name }).getByRole('cell').nth(4), String(n + 1)).toHaveText(said);
    await expect(rows(page).filter({ hasText: 'Line 8' }).getByRole('cell').nth(1)).toHaveText('System');  // once
    // The file is the only place with all of them at once: it says who had the order, and who has it
    const saved = await file(page);
    expect(saved[7]).toContain('Old Booster ID: id-of-ana · New Booster ID: id-of-bea · Reason: Shift change');
    expect(saved[8]).toContain(',System,Line 8,');
  });

  test('leads to the transcript of a ticket that was closed, and to no other address', async ({ page }) => {
    const inDiscord = 'https://discord.com/channels/912345678901234500/912345678901234560/912345678901234599', another = 'https://discord.com.boost.test/channels/1/2/3';
    const closed = (n: number, whose: string, details: object, more: object = {}) => log(n, 'ticket_closed', 'Ticket Closed', 'ticket', 'Ticket', whose, details, more);
    for (const width of [1366, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await go(page, '/admin/system/audit', { ...AUDIT, '/admin/audit-logs': { logs: [
        closed(1, LONG, { transcript: inDiscord }), closed(2, 'bruno', { reason: 'Nobody wrote in it for 48 hours', transcript: inDiscord }, { user_id: null, user_name: null, user_role: null }),
        closed(3, 'mira_healz', { transcript: another }), closed(4, 'cid', { transcript: 'This server keeps none' }),
      ], total: 4, orders: {} } });
      const line = (whose: string) => main(page).locator('tbody tr, li').filter({ hasText: whose }).filter({ visible: true });

      await expect(line(LONG)).toContainText('Transcript: In Discord');
      await expect(line('bruno')).toContainText('Reason: Nobody wrote in it for 48 hours · Transcript: In Discord');
      await nothingOver(page);
      if (width === 1366) expect(await main(page).getByRole('table').evaluate((table) => table.scrollWidth <= table.parentElement!.clientWidth)).toBe(true);

      await line(LONG).getByRole('button', { name: 'Details' }).click();
      const panel = page.getByRole('dialog', { name: 'Audit Log Detail' });
      await expect(panel.getByRole('link', { name: 'Open in Discord' })).toHaveAttribute('href', inDiscord);
      await page.keyboard.press('Escape');
      await line('mira_healz').getByRole('button', { name: 'Details' }).click();
      await expect(fact(panel, 'Transcript')).toHaveText(another);
      await expect(panel.getByRole('link')).toHaveCount(0);
      await page.keyboard.press('Escape');
    }
    await page.setViewportSize({ width: 1366, height: 900 });
    expect((await file(page))[1]).toContain(`Transcript: ${inDiscord}`);
  });

  test('leads to the orders and to the raid run that its lines name, also when only their number was saved', async ({ page }) => {
    const made = log(3, 'order_created', 'Order Created', 'order', 'Order', 'WOW-0041 - Mythic+ 10', {}, { resource_id: 'WOW-0041' }), paid = log(2, 'payment_confirmed', 'Payment Confirmed', 'order', 'Order', 'WOW-0042', {}, { resource_id: 'WOW-0042' });
    await go(page, '/admin/system/audit', { ...AUDIT, '/admin/audit-logs': {
      logs: [...LOGS, made, paid, log(1, 'order_cancelled', 'Order Cancelled', 'order', 'Order', 'WOW-0099', {})], total: 8, orders: { 'WOW-0027': 'id-9', 'WOW-0030': 'id-30', 'WOW-0041': 'id-41', 'WOW-0042': 'id-42' },
    } });

    for (const [name, id] of [['WOW-0027', 'id-9'], ['WOW-0030', 'id-30'], ['WOW-0041', 'id-41'], ['WOW-0042', 'id-42']]) {
      await expect(rows(page).getByRole('link', { name })).toHaveAttribute('href', `/admin/orders/${id}`);
    }
    await expect(rows(page).filter({ hasText: 'WOW-0099' })).toBeVisible();
    await expect(rows(page).getByRole('link', { name: 'WOW-0099' })).toHaveCount(0);  // it is not there any more
    await expect(rows(page).getByRole('link', { name: 'RUN-3', exact: true }).first()).toHaveAttribute('href', '/admin/raids/3');
    await rows(page).filter({ hasText: 'WOW-0027' }).getByRole('button', { name: 'Details' }).click();
    await expect(page.getByRole('dialog').getByRole('link', { name: 'WOW-0027' })).toBeVisible();
  });

  test('on a phone its menus go two by two, its dates say which is which, and the first row is on the screen', async ({ page }) => {
    await page.setViewportSize(SCREENS['a phone']);
    await go(page, '/admin/system/audit', AUDIT);
    const box = async (what: Locator) => (await what.boundingBox())!;
    const [action, resource, from, to] = await Promise.all([
      box(main(page).getByRole('combobox', { name: 'Action' })), box(main(page).getByRole('combobox', { name: 'Resource' })), box(main(page).getByLabel('From', { exact: true })), box(main(page).getByLabel('To', { exact: true })),
    ]);

    await expect(main(page).getByRole('combobox', { name: 'User' })).toBeVisible();
    expect([resource.y - action.y, to.y - from.y]).toEqual([0, 0]);
    await expect(main(page).getByRole('listitem').first()).toBeInViewport();
    await expect(main(page).getByRole('listitem').first()).toContainText('Refund Issued');
    await nothingOver(page);
  });

  test('from a tablet on, each date has its name before it, and the two of them are in one line', async ({ page }) => {
    for (const width of [768, 1024, 1366]) {
      await page.setViewportSize({ width, height: 900 });
      await go(page, '/admin/system/audit', AUDIT);
      const [from, to] = ['From', 'To'].map((name) => main(page).getByLabel(name, { exact: true }));
      await expect(from).toBeVisible();

      expect((await from.boundingBox())!.y, String(width)).toBe((await to.boundingBox())!.y);
      for (const day of [from, to]) {
        expect(await day.evaluate((box: HTMLInputElement) => {
          const name = document.createRange();
          name.selectNodeContents(box.labels![0].firstChild!);
          return box.getBoundingClientRect().left - name.getBoundingClientRect().right;
        }), String(width)).toBeGreaterThanOrEqual(6);
      }
    }
  });
});

// ----------------------------------------------------------------------------------------------------------- Reviews

const REVIEW = { id: 'r-1', order_id: 'o-1', order_number: 'WOW-0026', customer_id: 'u', customer_name: 'Zoë', customer_avatar: null, booster_id: 'b', booster_name: 'Bea', booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', rating: 4, communication_rating: 5, speed_rating: null, skill_rating: null, would_recommend: true, comment: 'Fast', is_public: true, hidden: null, created_at: '2026-12-20T10:00:00', updated_at: null };

for (const width of [390, 768, 1024]) {
  test(`the name of who wrote a review has room next to its stars and its badges at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await go(page, '/admin/people/reviews', { '/admin/reviews': { reviews: [{ ...REVIEW, customer_name: LONG, updated_at: '2026-12-21T10:00:00', is_public: false }], total: 1, stats: null } });
    const name = main(page).getByText(LONG, { exact: true });

    await expect(main(page).getByText('Edited', { exact: true })).toBeVisible();
    expect((await name.boundingBox())!.width).toBeGreaterThan(200);
    await nothingOver(page);
  });
}

test('a review has the stars of the app, and nothing that every one of them has', async ({ page }) => {
  await go(page, '/admin/people/reviews', { '/admin/reviews': { reviews: [REVIEW], total: 1, stats: { total_reviews: 3, average_rating: 4.25, average_communication: null, average_speed: 3.5, average_skill: 4, recommend_rate: 66.7, rating_distribution: { 1: 1, 2: 0, 3: 0, 4: 0, 5: 2 } } } });

  await expect(main(page).getByRole('img', { name: '4 of 5 stars' })).toBeVisible();
  await expect(main(page)).toContainText('WOW-0026 · Mythic+ 10');
  await expect(main(page)).not.toContainText(/Verified|\||\u2B50|Avg/);
  await expect(main(page).getByRole('heading', { name: 'Rating Distribution' }).locator('xpath=../..')).toContainText(/5 stars2.*1 star1$/);
  await main(page).getByText('Fast').click();
  const panel = page.getByRole('dialog', { name: 'Review Detail' });
  await expect(panel.getByRole('img', { name: '4 of 5 stars' })).toBeVisible();
  await expect(fact(panel, 'Communication')).toHaveText('5 of 5');
  await expect(panel).not.toContainText('Skill');
});

// -------------------------------------------------------------------------------------------------- Revenue & Trends

const block = (page: Page, name: string) => main(page).locator('.card').filter({ has: page.getByRole('heading', { name, exact: true }) });
const card = (where: Locator, name: string) => where.getByText(name, { exact: true }).locator('xpath=../..');

test('a figure of Revenue & Trends has next to it how much it changed, and since when', async ({ page }) => {
  await go(page, '/admin/analytics/revenue', ANALYTICS);

  await expect(card(block(page, 'Order Volume'), 'Orders')).toHaveText(/^Orders25\+12\.5%compared with the 30 days before$/);
  await expect(card(block(page, 'Order Volume'), 'Completion Rate')).toContainText('20%of the orders that ended, 4 points lower than in the 30 days before');
  await expect(card(block(page, 'Revenue Overview'), 'Total Revenue')).toHaveText(/^Total Revenue225,000g\+30%compared with the 30 days before$/);
  await expect(main(page).getByText(/vs Previous Period|Completion Rate Change/)).toHaveCount(0);
  await expect(main(page)).not.toContainText(/\bAvg\b|Conv\.|Sourced|N\/A|In Progress/i);
  await expect(card(block(page, 'Peak Hours Analysis'), 'Busiest Hour')).toHaveText('Busiest Hour08:00 PM');
  await expect(card(block(page, 'Advertiser Conversion Analytics'), 'Orders They Brought')).toContainText('5');
  for (const name of ['Orders', 'Completion Rate', 'Commission', 'Average Order']) await expect(block(page, 'Advertiser Conversion Analytics').getByRole('columnheader', { name })).toBeVisible();
  await expect(block(page, 'Order Volume').getByText('Not Finished')).toBeVisible();
  await expect(block(page, 'Customers').getByRole('row').last()).toContainText(/Oct 1, 2025\s*Dec 30, 2026/);

  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await go(page, '/admin/analytics/revenue', { ...ANALYTICS, '/analytics/orders': { ...ANALYTICS['/analytics/orders'], completion_rate: null, orders_change_percent: null, completion_rate_change: null } });
  await expect(card(block(page, 'Order Volume'), 'Orders')).toHaveText('Orders25');
  await expect(card(block(page, 'Order Volume'), 'Completion Rate')).toContainText('—');
});

/** Revenue & Trends with these tiers of advertisers, each one with an advertiser: their key and how the settings call it. */
const withTiers = (...tiers: [name: string, tier: string, tier_name: string][]) => {
  const one = ANALYTICS['/analytics/advertiser-performance'], [theirs] = one.advertisers, [summary] = one.tier_summary;
  return { ...ANALYTICS, '/analytics/advertiser-performance': {
    ...one, advertisers: tiers.map(([name, tier, tier_name], n) => ({ ...theirs, id: `a-${n}`, name, tier, tier_name })),
    tier_summary: tiers.map(([, tier, name]) => ({ ...summary, tier, name })),
  } };
};

test('a tier of an advertiser is called by the name that its settings give it, in Users and in Revenue & Trends', async ({ page }) => {
  const named = (tier: string, name: string) => ({ tier, name, rate_display: '20%', how_to_reach: 'From the start' });
  const names = { '/config': { booster_earnings_rate: 0.65, schedule_max_days: 60, advertiser_rates: [named('bronze', 'Bronze'), named('silver', 'VIP of the guild'), named('gold', 'Ñandú')] } };
  const bruno = user('Bruno', { role: 'advertiser', roles: ['customer', 'advertiser'], advertiser_tier: 'silver' });

  await go(page, '/admin/people/users', { ...names, '/admin/users': () => ({ json: [bruno] }), [`POST /admin/tiers/override/${bruno.id}`]: () => { bruno.advertiser_tier = 'gold'; return { json: { changed: true } }; } });
  const panel = await ofUser(page, 'Bruno'), menu = panel.getByRole('combobox', { name: 'Advertiser Tier' });
  await expect(fact(panel, 'Advertiser Tier')).toHaveText('VIP of the guild');
  await expect(fact(panel, 'Advertiser Tier')).toHaveCSS('text-transform', 'none');  // as it was written
  await expect(menu.getByRole('option')).toHaveText(['Bronze', 'VIP of the guild', 'Ñandú', 'Platinum', 'Diamond']);  // the last two are off: they have the name of their key
  await menu.selectOption('Ñandú');
  await expect(page.getByText('Advertiser tier changed to Ñandú')).toBeVisible();
  await expect(fact(panel, 'Advertiser Tier')).toHaveText('Ñandú');

  await go(page, '/admin/analytics/revenue', withTiers(['Bruno', 'silver', 'VIP of the guild']));
  const list = block(page, 'Advertiser Conversion Analytics');
  await expect(list.getByRole('row').filter({ hasText: 'Bruno' })).toContainText('VIP of the guild');
  await expect(list.locator('.text-center').filter({ hasText: '1 advertiser' })).toContainText('VIP of the guild');
  await expect(list.getByText('Silver')).toHaveCount(0);
  expect((await file(page, list))[1]).toMatch(/^Bruno,VIP of the guild,/);
});

test('Users says the tier of an advertiser by its key when the names cannot be read', async ({ page }) => {
  await go(page, '/admin/people/users', { '/config': () => ({ status: 503, json: {} }), '/admin/users': [user('Bruno', { role: 'advertiser', roles: ['customer', 'advertiser'], advertiser_tier: 'silver' })] });
  const panel = await ofUser(page, 'Bruno');

  await expect(fact(panel, 'Advertiser Tier')).toHaveText('Silver');
  await expect(panel.getByRole('combobox', { name: 'Advertiser Tier' }).getByRole('option')).toHaveText(['Bronze', 'Silver', 'Gold', 'Platinum', 'Diamond']);
});

test('the tiers of Revenue & Trends are put in the order of what is read', async ({ page }) => {
  const [customer] = ANALYTICS['/analytics/customers'].top_customers;
  await go(page, '/admin/analytics/revenue', {
    ...withTiers(['Ana', 'bronze', 'Starter'], ['Bruno', 'silver', 'VIP of the guild'], ['Cid', 'gold', 'Ñandú']),
    '/analytics/customers': { ...ANALYTICS['/analytics/customers'], top_customers: [['bronze', 'Newcomer'], ['silver', 'Regular'], ['gold', 'Friend']].map(([tier, tier_name], n) => ({ ...customer, id: `c-${n}`, tier, tier_name })) },
  });

  for (const [title, names] of [['Advertiser Conversion Analytics', ['Ñandú', 'Starter', 'VIP of the guild']], ['Customers', ['Friend', 'Newcomer', 'Regular']]] as const) {
    const table = block(page, title).getByRole('table').last();
    await table.getByRole('columnheader', { name: 'Tier', exact: true }).click();
    await expect(table.locator('tbody').getByRole('row').getByRole('cell').filter({ hasText: new RegExp(`^(${names.join('|')})$`) })).toHaveText([...names]);
  }
});

test('the longest name of a tier of an advertiser stays in its place', async ({ page }) => {
  const long = { '/config': { booster_earnings_rate: 0.65, schedule_max_days: 60, advertiser_rates: [{ tier: 'silver', name: 'Ñ'.repeat(50), rate_display: '20%', how_to_reach: 'From the start' }] } };
  const isInside = async (where: Locator) => {
    for (const width of [390, 768, 1366]) {
      await page.setViewportSize({ width, height: 900 });
      for (const name of await where.getByText('Ñ'.repeat(50), { exact: true }).filter({ visible: true }).all()) {
        if (await name.evaluate((one) => one.tagName === 'OPTION')) continue;
        expect(await name.evaluate((one) => one.scrollWidth <= one.clientWidth + 1 && one.getBoundingClientRect().right <= one.parentElement!.getBoundingClientRect().right + 1), `${width}`).toBe(true);
      }
      await nothingOver(page);
    }
    await page.setViewportSize({ width: 1366, height: 900 });
  };

  await go(page, '/admin/people/users', { ...long, '/admin/users': [user('Bruno', { role: 'advertiser', roles: ['customer', 'advertiser'], advertiser_tier: 'silver' })] });
  const panel = await ofUser(page, 'Bruno');
  await expect(fact(panel, 'Advertiser Tier')).toHaveText('Ñ'.repeat(50));
  await isInside(panel);
  await go(page, '/admin/analytics/revenue', withTiers(['Bruno', 'silver', 'Ñ'.repeat(50)]));
  const list = block(page, 'Advertiser Conversion Analytics');
  await expect(list.getByText('Ñ'.repeat(50), { exact: true }).first()).toBeVisible();
  await isInside(list);
});

test('Booster Performance says in words if somebody is available, and with a dash what nobody knows', async ({ page }) => {
  await go(page, '/admin/analytics/revenue', ANALYTICS);
  const list = block(page, 'Booster Performance');

  await expect(list.getByRole('row').filter({ hasText: 'Ana' })).toContainText(/Ana\s*Available.*90%/);
  await expect(list.getByRole('row').filter({ hasText: LONG })).toContainText(/Unavailable.*———/);
  await expect(list.getByRole('columnheader', { name: 'Acceptance Rate' })).toBeVisible();

  // The first thing after the name: a table that does not fit is cut at the right
  await page.setViewportSize({ width: 768, height: 1024 });
  const edge = (await list.boundingBox())!, badge = (await list.getByText('Unavailable', { exact: true }).boundingBox())!;
  expect(badge.x + badge.width).toBeLessThan(edge.x + edge.width);

  // And its files say the words of the page
  await page.setViewportSize({ width: 1366, height: 900 });
  expect((await file(page, block(page, 'Advertiser Conversion Analytics')))[1]).toMatch(/^Bruno,Silver,/);
});

test('the lines of the trends of a booster have a name and a day, and if they cannot be read it says so', async ({ page }) => {
  await go(page, '/admin/analytics/revenue', ANALYTICS);
  await block(page, 'Booster Performance').getByRole('row').filter({ hasText: 'Ana' }).click();
  const panel = page.getByRole('dialog', { name: /Ana/ });
  for (const [n, name, value] of [[0, 'Completions', '3'], [1, 'Average Rating', '4.5'], [2, 'Response Time', '~20 min']] as const) {
    const chart = panel.locator('.recharts-wrapper').nth(n);
    await expect(chart.getByText('Dec 8', { exact: true })).toBeVisible();
    const box = (await chart.boundingBox())!;
    await chart.hover({ position: { x: box.width - 14, y: box.height / 2 } });
    await expect(chart.locator('.recharts-tooltip-wrapper')).toHaveText(`Dec 8, 2026${name} : ${value}`);
  }

  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await go(page, '/admin/analytics/revenue', { ...ANALYTICS, '/analytics/booster-performance/b-1/trends': () => ({ status: 500, json: {} }) });
  await block(page, 'Booster Performance').getByRole('row').filter({ hasText: 'Ana' }).click();
  await expect(panel.getByRole('alert')).toContainText("We couldn't load the trends of Ana.", { timeout: 20_000 });
  await expect(panel.getByRole('button', { name: 'Try again' })).toBeVisible();
});

// ------------------------------------------------------------------------------------------------------------ the look

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const [path, says] of [['/admin/people/users', LONG], ['/admin/system/audit', 'WOW-0027'], ['/admin/analytics/revenue', 'Booster Performance']] as const) {
    test(`nothing goes over the edge on ${size}: ${path}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await go(page, path, { ...ANALYTICS, ...AUDIT, '/admin/users': USERS });
      await expect(main(page).getByText(says).first()).toBeVisible();
      await nothingOver(page);
      // The title of a page is in one line
      expect(await main(page).getByRole('heading', { level: 1 }).evaluate((title) => title.getBoundingClientRect().height)).toBeLessThan(40);
    });
  }
}
