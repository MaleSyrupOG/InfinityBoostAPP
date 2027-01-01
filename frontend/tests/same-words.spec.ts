/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { BOOST_STEPS } from '../src/utils/boostSteps';
import { assemblyStatus, orderStatus, stateOf } from '../src/utils/status';
import { ADMIN, manyOfEach } from './panel-lists-data';
import { BUYER, open as openShop, ORDER as BOUGHT } from './shop';
import { LEADER, ORDER, TEAM_PATH, member, open, panel } from './team-page';

/** The same thing has the same name, colour and icon on every page, and in Discord: bot/tests/test_looks.py reads the tables of
 *  this web. The API is mocked. */

const STATES = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'];

test('an icon means one thing', () => {
  const icons = STATES.map((status) => orderStatus(status).icon);

  expect(new Set(icons).size).toBe(STATES.length);
  // The stage where an order is being done and the last one have the icon of its status, and the tick is only of what is paid.
  for (const status of ['in_progress', 'completed']) {
    expect(BOOST_STEPS.find((step) => step.value === status)?.icon).toBe(orderStatus(status).icon);
  }
  // A stage has another name than every status while the order goes on: "In Progress" said nothing of where it is
  const names = STATES.map((status) => orderStatus(status).label);
  expect(BOOST_STEPS.filter(({ value, label }) => value !== 'completed' && names.includes(label))).toEqual([]);
  expect(BOOST_STEPS.map((step) => step.icon)).not.toContain(orderStatus('confirmed').icon);
});

test('no text calls a team a group or a party, nor its leader a lead', () => {
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' }).map((file) => join('src', file)).filter((file) => /\.tsx?$/.test(file));
  // Between tags or between quotes. The rest are classes, imports and what a screen reader is told of a <div>, and "You Lead a
  // Team" is what they do.
  const said = />[^<>{}]*\b(?:[Gg]roups?|[Pp]arty|Lead)\b[^<>{}]*<|(['"])(?:(?!\1).)*\b(?:[Gg]roups?|[Pp]arty|Lead)\b(?! a Team)(?:(?!\1).)*\1/;
  const unsaid = /className=(?:"[^"]*"|{`[^`]*`}|{[^}]*})|role="group"/g;
  const found = sources.flatMap((file) => readFileSync(file, 'utf8').split('\n').flatMap(
    (line, index) => (said.test(line.replace(unsaid, '')) && !/import /.test(line) ? [`${file}:${index + 1} ${line.trim()}`] : []),
  ));

  expect(sources.length).toBeGreaterThan(100);
  expect(found).toEqual([]);
});

/** What people read of a file: between tags or between quotes, without its comments and its imports. */
function said(file: string): string[] {
  const text = readFileSync(file, 'utf8').replace(/\{?\/\*[\s\S]*?\*\/\}?|(?<!:)\/\/.*$|^import .*$/gm, '');
  return [...text.matchAll(/>([^<>{}]+)[<{]|(['"`])((?:(?!\2)[^\n])+)\2/g)].map((match) => (match[1] ?? match[3]).replace(/\$\{[^}]*(\}|$)/g, '…').trim())
    .filter((words) => /\s/.test(words) || words !== words.toLowerCase());
}
const SOURCES = readdirSync('src', { recursive: true, encoding: 'utf8' }).map((file) => join('src', file)).filter((file) => /\.tsx?$/.test(file));

test('gold is no kind of service', () => {
  const api = readFileSync(join('src', 'services', 'api', 'services.ts'), 'utf8'), [table] = /export const CATEGORY_DISPLAY[\s\S]*?^}/m.exec(api)!;
  expect([...table.matchAll(/^ {2}(\w+): '([^']+)',$/gm)].map(([, , name]) => name)).toEqual(['Mythic+', 'Raids', 'PvP', 'Leveling', 'Achievements']);
  expect(api).toContain('WORK_CATEGORIES = Object.keys(CATEGORY_DISPLAY)');  // the ones that a form offers are the same
});

test('what is late is late, an admin helps, and an order has no sign before its number', () => {
  // The pages of the admins that still say SLA take these words with their own change
  const before = /\bSLA\b|\bBREACHED\b|\b[Oo]rder #|\b(?:[Tt]he|by an?) administrator\b|\b[Cc]ontact (?:an admin|support)\b|[Aa]dmins? of the payments|Paste the Code of the Addon/;
  const later = /pages.admin.|components.admin.(?!shared)/;
  const shared = SOURCES.filter((file) => !later.test(file));
  expect(shared.length).toBeGreaterThan(100);
  expect(shared.flatMap((file) => said(file).filter((words) => before.test(words)).map((words) => `${file}: ${words}`))).toEqual([]);
});

test('one signs in and signs out, and joins Discord: each of the three has one name', () => {
  const before = /\blog(ged|ging)? ?(in|out)\b|\bjoin (our discord|server|discord server)\b(?! server)|discord membership/i;
  // That one has to be in the server first is said with the whole of it: "Join Our Discord Server First"
  expect(SOURCES.flatMap((file) => said(file).filter((words) => before.test(words)).map((words) => `${file}: ${words}`))).toEqual([]);
});

test('a payment is what a customer sends, and a payout what the platform sends', () => {
  // The pages of what the platform sends: none of their texts calls it a payment
  const payouts = SOURCES.filter((file) => /(MyPayouts|EarningsPage|PaymentsPage|BoosterPays\w*|AdvertiserPaysTab|PayoutPanel|PayoutQueue|PayoutFigures|ActivePayouts|StartPayoutPanel|EarningDetailPanel|BoosterEarningsSummary)\.tsx$/.test(file));
  expect(payouts.length).toBe(13);
  expect(payouts.flatMap((file) => said(file).filter((words) => /\bpayments?\b/i.test(words)).map((words) => `${file}: ${words}`))).toEqual([]);

  // And no page has the names of before
  const before = /(Booster|Advertiser) Pays\b|Payment Queue|Flag Amount|Submit Flag|Paid to Advertisers|Payment Preference|Preferred Payment|Cancel Draft|[Cc]ancelled attempt/;
  expect(SOURCES.flatMap((file) => said(file).filter((words) => before.test(words)).map((words) => `${file}: ${words}`))).toEqual([]);
});

test('the state of a payout has one name, for a booster, for an advertiser and for the admins', async ({ page }) => {
  const states = ['pending', 'awaiting_confirmation', 'confirmed', 'expired', 'cancelled'];
  const at = ORDER.created_at;
  const row = (status: string, more: object) => ({
    id: `p-${status}`, amount: 5000, admin_id: 'admin-9', admin_name: `By ${status}`, booster_id: `b-${status}`, booster_name: `Who ${status}`, advertiser_id: `a-${status}`,
    advertiser_name: `Who ${status}`, status, payment_code: null, order_numbers: ['WOW-1'], orders: [{ order_number: 'WOW-1', order_id: 'order-1', run_number: null }], wrong_amount: null, created_at: at, sent_at: at, confirmed_at: null,
    expires_at: '2126-12-27T18:30:00', ...more,
  });
  const rows = states.map((status) => row(status, {})), colourOf = (status: string) => /bg-(\w+)-/.exec(stateOf('payout', status).className)![1];

  const NOTHING = { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 };
  const ended = states.filter((status) => status !== 'pending' && status !== 'awaiting_confirmation');
  await open(page, 'booster', '/booster/earnings', { answers: {
    '/orders/my-earnings': NOTHING,
    '/booster-payments/my-payments': { total_earned: 0, pending: rows.filter(({ status }) => status !== 'confirmed' && status !== 'cancelled'), confirmed: [] },
    '/booster-payments/my-history': { payments: rows.filter(({ status }) => ended.includes(status)), total: 3 },
  } });
  await expect(page.getByRole('listitem').filter({ hasText: 'from By confirmed' })).toContainText(/Confirmed Dec \d+, 2026$/);  // most of them are: only another end has a badge
  for (const status of ended.filter((one) => one !== 'confirmed')) await reads(page.getByText(`from By ${status}`, { exact: true }).locator('../..'), stateOf('payout', status).label, colourOf(status));
  // The ones that wait for them are said in the same words, also the one whose code ran out
  const waiting = page.locator('.card').filter({ has: page.getByRole('heading', { name: 'Active Payouts' }) });
  for (const status of ['pending', 'awaiting_confirmation', 'expired']) await reads(waiting, stateOf('payout', status).label, colourOf(status));
  await expect(waiting).toContainText('Ask an admin for a new code');
  // And where its code is: Discord gives it to the two when the gold is sent. The ticket of an order has the one of its booster too
  const where = (also: string) => `Once you have the gold, enter your payout code. It comes in a private message in Discord when the gold is sent${also}. No message? Ask an admin with /ticket in Discord.`;
  await expect(waiting.getByRole('textbox', { name: 'Payout Code' })).toHaveAccessibleDescription(where(', and in the ticket of the order if it is still open'));

  await open(page, 'advertiser', '/advertiser/earnings', { answers: { '/advertiser-payments/my-payments': {
    total_earned: 5000, pending: rows.slice(0, 2), confirmed: [{ ...rows[2], confirmed_at: at }],
  } } });
  for (const status of states.slice(0, 2)) await reads(page.locator('main'), stateOf('payout', status).label, colourOf(status));
  await expect(page.getByRole('listitem').filter({ hasText: 'from By confirmed' })).toContainText(/Confirmed Dec \d+, 2026$/);
  await expect(page.locator('main').getByRole('textbox', { name: 'Payout Code' })).toHaveAccessibleDescription(where(''));

  for (const kind of ['booster', 'advertiser']) {
    await open(page, 'admin', `/admin/payments/${kind}?tab=history`, { answers: {
      '/booster-payments/queue': { queue: [], active_payments: [] }, '/admin/booster-earnings': { orders: [], booster_totals: [] }, '/admin/advertiser-earnings': { advertisers: [] },
      [`/${kind}-payments`]: { payments: rows, total: 5 },
    } });
    for (const status of states) await reads(page.getByRole('row').filter({ hasText: `Who ${status}` }), stateOf('payout', status).label, colourOf(status));
  }
});

/** The number of a card of figures. */
const figure = (page: Page, name: string) => page.locator('main').getByText(name, { exact: true }).locator('xpath=../following-sibling::div[1]/span[1]');
const GOLD = 'rgb(255, 209, 0)', WHITE = 'rgb(255, 255, 255)';
const BOOSTER = { ...BUYER, id: 'b-1', role: 'booster', roles: ['customer', 'booster'] }, SELLER = { ...BUYER, id: 'a-1', role: 'advertiser', roles: ['customer', 'advertiser'] };

for (const gold of [5_000, 0]) {
  const says = gold ? 'an amount of gold is gold, and red only if it is owed' : 'no gold is white', amount = gold ? '5,000g' : '0g';
  for (const [where, path, user, answers, names, owed] of [
    ['the Earnings of a booster', '/booster/earnings', BOOSTER, { '/orders/my-earnings': { pending_earnings: gold, on_its_way: 0, confirmed_earnings: gold, lifetime_earnings: gold } }, ['Not paid yet', 'Paid', 'Total'], null],
    ['the orders of an advertiser', '/advertiser/orders', SELLER, { '/advertiser/earnings': {
      owes: 0, unpaid: gold, pay_back_to: null, current_rate: 0.15, to_hand_over: { gold: 0, orders: 0 }, commissions: { not_done: gold, waiting: gold, paid: gold }, collects_in: [],
    } }, ['Not done yet', 'Waiting to be paid', 'Paid'], null],
    ['Booster Payouts', '/admin/payments/booster', ADMIN, { '/admin/booster-earnings': { orders: [], booster_totals: [
      { booster_id: 'b-1', booster_name: 'Ana', booster_avatar: null, order_count: 1, total_earnings: 2 * gold, total_paid: gold, total_unpaid: gold, pending_payout: 0 },
    ] } }, ['Total Paid'], 'Total Unpaid'],
    ['Advertiser Payouts', '/admin/payments/advertiser', ADMIN, { '/admin/advertiser-earnings': { orders: [], advertisers: [
      { id: 'a-1', discord_username: 'Bruno', completed_orders: 1, total_earnings: 2 * gold, total_paid: gold, unpaid: gold, had: 0, waiting: gold, waiting_order_ids: [] },
    ] } }, ['Total Paid'], 'Total Unpaid'],
    ['Command Center', '/admin', ADMIN, { '/admin/stats': { ...manyOfEach().answers['/admin/stats'], total_gold_earned: gold } }, ['Platform Earnings'], null],
  ] as const) {
    test(`${says}, in ${where}`, async ({ page }) => {
      await openShop(page, path, { user, answers: { ...(user === ADMIN ? manyOfEach().answers : {}), ...answers } as Record<string, object> });

      for (const name of names) {
        await expect(figure(page, name).first()).toHaveText(amount);
        await expect(figure(page, name).first(), name).toHaveCSS('color', gold ? GOLD : WHITE);
      }
      if (!owed) return;
      await expect(figure(page, owed)).toHaveText(amount);
      if (gold) await expect(figure(page, owed)).toHaveClass(/text-red-400/);
      else await expect(figure(page, owed)).toHaveCSS('color', WHITE);
    });
  }
}

/** The colours of every amount that is written like this, in the page and in the panel that is open over it. */
const coloursOf = (page: Page, amount: string) => page.getByText(amount, { exact: true }).evaluateAll((all) => all.map((one) => getComputedStyle(one).color));

for (const gold of [5_000, 0]) {
  const colour = gold ? GOLD : WHITE, amount = gold ? '5,000g' : '0g', says = gold ? 'gold is gold' : 'no gold is white';
  const mine = (more: object) => ({ orders: [{ ...BOUGHT, gold_paid: gold, ...more }], total: 1, page: 1, page_size: 10 });

  test(`${says}, in the orders of a customer: what they paid and their balance`, async ({ page }) => {
    await openShop(page, '/dashboard', { answers: { 'GET /orders/': mine({}), '/customer/loyalty-balance': { balance: gold, has_balance: gold > 0 }, '/customer/milestones': { achievements: [], available_milestones: [], orders_that_count: 0 } } });
    await expect(page.getByText(`Paid: ${amount}`)).toBeVisible();
    await expect(page.getByText(`Milestone balance: ${amount}`)).toBeVisible();
    expect(await coloursOf(page, amount)).toEqual([colour, colour]);

    await openShop(page, '/lookup?order=WOW-0100', { answers: { '/orders/lookup/WOW-0100': { ...BOUGHT, gold_paid: gold } } });
    await expect(page.getByText(amount, { exact: true })).toBeVisible();
    expect(await coloursOf(page, amount)).toEqual([colour]);
  });

  test(`${says}, in an order of the admins: in its row and in its panel`, async ({ page }) => {
    await openShop(page, '/admin/orders', { user: ADMIN, answers: { ...manyOfEach().answers, 'GET /orders/': mine({ status: 'completed', total_gold: gold, booster_id: null, order_boosters: [] }) } });
    await page.getByRole('row').filter({ hasText: 'WOW-0100' }).click();
    const panel = page.getByRole('dialog');
    for (const name of ['Total', 'Gold Paid']) await expect(panel.getByText(name, { exact: true }).locator('xpath=following-sibling::*')).toHaveText(amount);
    expect(await coloursOf(page, amount)).toEqual([colour, colour, colour]);
  });
}

test('a booster says that the amount of a payout is wrong with the words of Discord', async ({ page }) => {
  const payout = {
    id: 'p-1', amount: 86000, admin_name: 'Boss', status: 'awaiting_confirmation', created_at: ORDER.created_at, sent_at: ORDER.created_at, confirmed_at: null,
    expires_at: '2126-12-27T18:30:00',
  };
  const { sent } = await open(page, 'booster', '/booster/earnings', { answers: {
    '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 },
    '/booster-payments/my-payments': { total_earned: 0, pending: [payout], confirmed: [] },
    '/booster-payments/my-history': { payments: [], total: 0, page: 1, page_size: 20 },
  } });

  await page.getByRole('button', { name: 'Amount Is Wrong' }).click();
  await page.getByLabel('What did you get?').fill('I got 80,000g');
  await page.getByRole('button', { name: 'Send', exact: true }).click();

  await expect(page.getByText('An admin will look at it. Confirm the payout when the gold is right.')).toBeVisible();
  expect(sent[sent.length - 1]).toEqual({ path: '/booster-payments/p-1/flag-amount', body: { reason: 'I got 80,000g' } });
});

test('the example of a code is as long as a real one', async ({ page }) => {
  for (const [role, path] of [['booster', '/booster/earnings'], ['advertiser', '/advertiser/earnings']]) {
    const waits = { id: 'p-1', amount: 5000, admin_name: 'Boss', status: 'awaiting_confirmation', created_at: ORDER.created_at, sent_at: ORDER.created_at, confirmed_at: null, expires_at: '2126-12-27T18:30:00' };
    await open(page, role, path, { answers: {
      '/advertiser-payments/my-payments': { total_earned: 0, pending: [waits], confirmed: [] }, '/booster-payments/my-payments': { total_earned: 0, pending: [waits], confirmed: [] },
    } });
    await expect(page.getByPlaceholder(/^e\.g\., PAY-[A-HJKMNP-Z2-9]{8}$/)).toBeVisible();
  }
});

test('who takes no orders, a review and an order made to measure have one name each', () => {
  const before = /Currently Busy|Available Now|^Busy$|Rate Now|Rate Your|[Ff]eedback|\[Custom( Order)?\]|Unknown Service/;
  expect(SOURCES.flatMap((file) => said(file).filter((words) => before.test(words)).map((words) => `${file}: ${words}`))).toEqual([]);
  // The name of an order is the one of the API, and what it is called without one is written once
  const own = /service_name(?:!|\?)? *(?:\?\?|\|\|) *'|service\?\.name \|\| '|'away'/;
  expect(SOURCES.filter((file) => !file.endsWith('status.ts')).flatMap((file) => readFileSync(file, 'utf8').split('\n')
    .flatMap((line, at) => (own.test(line) ? [`${file}:${at + 1} ${line.trim()}`] : [])))).toEqual([]);
});

test('a count, a percentage and a category are written in one way', () => {
  const lines = (own: RegExp, but?: RegExp) => SOURCES.filter((file) => !/utils.format\.ts$/.test(file)).flatMap((file) => readFileSync(file, 'utf8').split('\n')
    .flatMap((line, at) => (own.test(line) && !but?.test(line) ? [`${file}:${at + 1} ${line.trim()}`] : [])));

  expect(lines(/[a-z]\$?\{[^{}]*\? (?:'' : '[a-z]|'[a-z]+' : '')|\} [a-z]+\(s\)/)).toEqual([]);  // order{n === 1 ? '' : 's'} and bundle(s)
  // {n} orders. Not the {total} of "2 of 8 orders", nor what is never one: a limit, the points of a weight, and the minutes of a list
  const many = /(?<!\} of \$?|\/\$?)\{[^{}]+\} (?:(?:more|completed|custom) )*(?:orders|services|uses|rolls|minutes|days|payments|payouts|customers|reviews|items|points|transactions)\b/;
  expect(lines(many, /max_rows|max_orders|\{points\}|\{value\} more minutes|\{payments\} payments wait|cat\.name\} services|seats_taken === 1/)).toEqual([]);
  expect(lines(/\}%|toFixed\(\d\)%/, /width|height|style|left:/)).toEqual([]);
  expect(lines(/'MYTHIC_PLUS', label|>Mythic\+<|ategory[\w?!.]*\.replace\(|c\.replace\(\/_/, /dispute/i)).toEqual([]);
});

test('one order is not "1 orders", and a category has its name', async ({ page }) => {
  await open(page, 'admin', '/admin/payments/transactions', { answers: {
    '/transactions': { transactions: [], total: 0 },
    '/transactions/stats/summary': { total_payments_received: 1, top_receiving_characters: [{ character: 'Bank', realm: 'Draenor', total_gold: 5000, transaction_count: 1 }] },
  } });
  await expect(page.getByText('1 transaction', { exact: true })).toBeVisible();

  const sale = {
    id: 'sale-1', name: 'Weekend', description: null, banner_image_url: null, discount_type: 'percentage', discount_value: 15, applies_to: 'category', category: 'MYTHIC_PLUS',
    service_ids: null, starts_at: '2026-12-01T10:00:00', ends_at: '2126-12-01T10:00:00', is_active: true, max_uses: null, times_used: 1, show_on_homepage: true, homepage_priority: 0,
    time_remaining_seconds: 1800, is_available: true, created_at: '2026-12-01T10:00:00',
  };
  await open(page, 'admin', '/admin/catalog/bundles', { answers: { '/marketing/flash-sales/all': { flash_sales: [sale, { ...sale, id: 'sale-2', name: 'Winter', category: 'GIFT_CARD' }] }, '/marketing/bundles/all': { bundles: [] } } });
  const card = page.locator('.bg-wow-accent').filter({ hasText: 'Weekend' });
  await expect(card).toContainText('Applies to: Mythic+');
  await expect(card).toContainText('15% off');
  await expect(card.getByText('1 use', { exact: true })).toBeVisible();
  // One that is not sold any more has no name in the table, and the word of the program is not one
  await expect(page.locator('.bg-wow-accent').filter({ hasText: 'Winter' })).toContainText('Applies to: Gift Card');
});

test('a list says who takes orders now with the words of Discord', async ({ page }) => {
  const booster = (name: string, is_available: boolean) => ({
    id: name, discord_username: name, discord_avatar: null, is_available, average_rating: 5, total_completed: 1, booster_bio: null, booster_specialties: ['mythic_plus'], badges: [], trust_score: null,
  });
  await open(page, 'customer', '/', { answers: { '/customer/boosters': [booster('Áña', true), booster('Bruno', false)] } });

  const card = (name: string) => page.getByRole('link').filter({ hasText: name });
  await reads(card('Áña'), 'Available', 'green');
  await reads(card('Bruno'), 'Unavailable', 'gray');
  await expect(card('Áña')).toContainText('1 order completed');
  await expect(card('Áña')).toContainText('Mythic+');
});

test('no page shows the word of the program for a state', () => {
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' }).map((file) => join('src', file)).filter((file) => /\.tsx$/.test(file));
  // What is written between braces as it comes: {order.status}, {status}, {a.status.replace('_', ' ')}, {names[status] || a.status}.
  // And in a list that is joined: [name, a.status].join(' · ').
  const words = String.raw`[\w.?!]*(?:\b|_)(?:status|(?:from|to)_value)\b[!?]?(?:\.\w+\([^{}]*\))*`;
  const said = new RegExp(`(?<![=$\\w])\\{(?:[^{}=]*(?:\\|\\||\\?\\?)\\s*)?${words}(?:\\s*(?:\\|\\||\\?\\?)[^{}]*)?\\}|[?:] ${words}\\}|[\\[,]\\s*${words}\\s*(?:,[^\\n{}]*)?\\](?:\\.\\w+\\([^()]*\\))*\\.join\\(|\\.status[!?]?\\.(?:replace|toUpperCase|split)\\(`, 'g');
  const found = sources.flatMap((file) => {
    const text = readFileSync(file, 'utf8');
    return [...text.matchAll(said)].map((match) => `${file}:${text.slice(0, match.index).split('\n').length} ${match[0].trim()}`);
  });

  // What the pages showed before, so that the search is known to find it
  for (const raw of ["{order.status}", "{status}", "{payment.status.toUpperCase().replace('_', ' ')}", "{NAMES[dispute.status]?.label || dispute.status}",
    "{one.status === 'cancelled' ? 'Cancelled attempt' : one.status.replace('_', ' ')}", "{t.from_value || '-'}", "{t.to_value}",
    "{[m.role === 'lead' && 'Leader', m.plays && NAMES[m.plays], m.status].filter(Boolean).join(' · ')}", "{[m.status, NAMES[m.plays]].join(', ')}"]) {
    expect(raw.match(said), raw).not.toBeNull();
  }
  expect(sources.length).toBeGreaterThan(60);
  expect(found).toEqual([]);
});

/** A state with this name, in the colour that everybody uses for it. */
async function reads(where: Locator, name: string, colour: string) {
  await expect(where.getByText(name, { exact: true }).first()).toHaveClass(new RegExp(`bg-${colour}-500/20 text-${colour}-400`));
}

const APPLICATION = {
  id: 'app-1', discord_id: '900000000000000009', discord_username: 'Hopeful', created_at: ORDER.created_at, reviewed_at: null, admin_notes: null,
  updated_at: ORDER.created_at, reviewed_by: null, character_name: 'Thrall', character_realm: 'Illidan', region: 'eu', status: 'pending',
  experience_description: 'Years of raids', specialties: ['raid'], hours_per_week: 10, raiderio_url: null, warcraftlogs_url: null,
  previous_communities: null, languages: ['English'], why_join: 'To sell', other: null,
};

for (const [kind, title] of [['booster', 'Booster Application'], ['advertiser', 'Advertiser Application']] as const) {
  test(`the applications say their state with its name: ${kind}`, async ({ page }) => {
    const applications = [['pending', 'Pending', 'yellow'], ['reviewing', 'Reviewing', 'blue'], ['approved', 'Approved', 'green'], ['rejected', 'Rejected', 'red']];
    const rows = applications.map(([status]) => ({ ...APPLICATION, id: status, discord_username: `Who ${status}`, status }));
    await open(page, 'admin', `/admin/people/applications?tab=${kind}s`, { answers: { [`/admin/${kind}-applications`]: rows } });

    for (const [status, name, colour] of applications) {
      const row = page.getByRole('row').filter({ hasText: `Who ${status}` });
      await reads(row, name, colour);
      await row.click();
      const panel = page.getByRole('dialog', { name: title });
      await reads(panel, name, colour);
      await panel.getByRole('button', { name: 'Close panel' }).click();
    }
  });
}

test('the operations and the disputes say each state with its name', async ({ page }) => {
  const at = ORDER.created_at;
  const answers = {
    '/operations/sla/breaches': { breaches: [['b-1', 'breached'], ['b-2', 'resolved']].map(([id, status]) => ({
      id, order_id: id, order_number: `WOW-${id}`, breach_type: 'start', expected_by: at, actual_at: null, status, time_over_minutes: 5, created_at: at,
    })) },
    '/operations/disputes': { disputes: [['d-1', 'under_review'], ['d-2', 'escalated']].map(([id, status]) => ({
      id, order_id: ORDER.id, order_number: 'WOW-7', customer_id: 'user-1', customer_name: 'Eva', booster_id: null, booster_name: null,
      category: 'behavior', subject: `About ${id}`, status, assigned_to: null, assigned_name: null, resolution_type: null,
      created_at: at, resolved_at: null, evidence_count: 0, team: null,
    })) },
    '/operations/disputes/d-1': {
      id: 'd-1', order_id: ORDER.id, order_number: 'WOW-7', customer: { id: 'user-1', name: 'Eva', avatar: null }, booster: null, team: null,
      category: 'behavior', subject: 'About d-1', description: 'Very', status: 'under_review', resolution: null, evidence: [], messages: [], created_at: at,
    },
    '/operations/disputes/stats': { total: 2, open: 2, resolved: 0, resolution_rate: 0, by_category: {} },
    '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
  };
  await open(page, 'admin', '/admin/analytics/operations', { answers });
  for (const [row, name, colour] of [['WOW-b-1', 'Late', 'red'], ['WOW-b-2', 'Resolved', 'green']]) await reads(page.getByRole('row').filter({ hasText: row }), name, colour);

  await open(page, 'admin', '/admin/orders/disputes', { answers });
  for (const [row, name, colour] of [['About d-1', 'Under Review', 'blue'], ['About d-2', 'Escalated', 'red']]) {
    await reads(page.getByRole('row').filter({ hasText: row }), name, colour);
  }
  await page.getByText('About d-1').click();
  await expect(page.getByRole('dialog', { name: 'About d-1' }).getByText('Under Review', { exact: true })).toBeVisible();
});

test('a booster reads the name of the state of what they earn', async ({ page }) => {
  const job = { order_id: 'o-1', order_number: 'WOW-E1', run_number: null, service_name: 'Heroic Raid', character_name: 'Thrall', character_realm: 'Illidan', gold_amount: 13000, status: 'pending', completed_at: null, rating: null };
  await open(page, 'booster', '/booster/orders', { answers: {
    '/orders/': { orders: [], total: 0, page: 1, page_size: 100 },
    '/orders/my-completed': { jobs: [job, { ...job, order_id: 'o-2', order_number: 'WOW-E2', status: 'confirmed' }], total: 2, page: 1, page_size: 10 },
  } });

  const row = (text: string) => page.getByText(text, { exact: true }).locator('../..');
  await reads(row('WOW-E1'), stateOf('earning', 'pending').label, 'yellow');
  await reads(row('WOW-E2'), stateOf('earning', 'confirmed').label, 'green');
});

/** The orders of a booster: the API gives those of one status each time. */
const theirs = <T extends { status: string }>(page: Page, orders: T[]) => async () => { await page.route(/:8000\/orders\/\?/, (route) => {
  const status = new URL(route.request().url()).searchParams.get('status');
  const found = orders.filter((order) => order.status === status);
  return route.fulfill({ json: { orders: found, total: found.length, page: 1, page_size: 20 } });
}); };

test('a booster reads the name of the state of their orders', async ({ page }) => {
  await open(page, 'booster', '/booster/orders', { before: theirs(page, [
    { ...ORDER, id: 'o-1', order_number: 'WOW-A' }, { ...ORDER, id: 'o-2', order_number: 'WOW-B', assembly_status: 'ready' },
    { ...ORDER, id: 'o-3', order_number: 'WOW-C', assembly_status: null, required_boosters: 1 },
  ]) });

  for (const [number, { label }, colour] of [
    ['WOW-A', assemblyStatus('assembling'), 'yellow'], ['WOW-B', assemblyStatus('ready'), 'blue'],
  ] as const) await reads(page.getByText(number, { exact: true }).locator('../..'), label, colour);
  // The one of one booster is under Assigned, and that says it
  await expect(page.getByRole('region', { name: 'Assigned' }).getByRole('button', { name: /WOW-C/ })).not.toContainText(orderStatus('confirmed').label);
});

test('a customer chooses the order of a dispute with the name of its state', async ({ page }) => {
  await open(page, 'customer', '/disputes', { answers: {
    '/orders/': { orders: [{ ...ORDER, status: 'in_progress', service: { name: 'Heroic Raid' } }], total: 1, page: 1, page_size: 20 },
    '/operations/disputes/my': { disputes: [] },
  } });

  await page.getByRole('button', { name: 'Open a Dispute' }).click();
  await expect(page.locator('option').filter({ hasText: 'WOW-7' })).toHaveText('WOW-7 - Heroic Raid (In Progress)');
});

test('the panel of a team says how each one is with its name', async ({ page }) => {
  await open(page, 'booster', '/booster/orders', { team: { members: [
    { ...LEADER, mine: true }, member('place-2', 'Bea', 'healer', { status: 'invited' }), member('place-3', 'Cid', 'mdps'),
  ] } });

  const theirs = await panel(page);
  for (const text of ['Leader · Tank · Active', 'Healer · Invited', 'Melee DPS · Accepted']) {
    await expect(theirs.getByText(text, { exact: true })).toBeVisible();
  }
});

const MATE = { ...ORDER.order_boosters[0], id: 'place-2', booster_id: 'booster-2', role: 'mdps', plays: 'mdps', status: 'invited', booster_discord_username: 'Bea' };

for (const [status, assembly] of [['confirmed', 'assembling'], ['confirmed', 'ready'], ['cancelled', 'ready'], ['completed', 'completed']]) {
  test(`the team has the name and the colour of its badge: ${status}, ${assembly}`, async ({ page }) => {
    const order = { ...ORDER, status, assembly_status: assembly, order_boosters: [...ORDER.order_boosters, MATE] };
    await open(page, 'admin', '/admin/orders', { answers: { '/orders/': { orders: [order], total: 1, page: 1, page_size: 100 } } });
    await page.getByText('WOW-7', { exact: true }).first().click();

    const team = page.getByRole('heading', { name: 'Team', exact: true }).locator('..');
    await expect(team).toContainText('Leader · Tank');
    await expect(team).toContainText('Melee DPS');
    await expect(team).not.toContainText('MDPS');
    // It was green here and blue in the badge next to it. In an order that takes nobody, its own status says it all.
    const { label, className } = assemblyStatus(assembly);
    const state = team.getByText(label, { exact: true });
    if (status === 'confirmed') await expect(state).toHaveClass(new RegExp(className.replace(/\//g, '\\/')));
    else await expect(state).toHaveCount(0);
  });
}

for (const [status, assembly, says] of [
  ['rolling', null, 'Finding a team leader'], ['confirmed', 'assembling', 'The leader is recruiting the team.'],
  ['confirmed', 'ready', 'Team ready to start'], ['in_progress', 'in_progress', null],
] as const) {
  // The bot says the same sentences in /my-status (bot/tests/test_same_words.py).
  test(`the customer reads how the team goes: ${status}, ${assembly}`, async ({ page }) => {
    const order = { ...ORDER, status, assembly_status: assembly, filled_slots: 2, booster_names: ['Ana', 'Bea'] };
    await open(page, 'customer', `/lookup?order=${ORDER.order_number}`, { answers: { [`/orders/lookup/${ORDER.order_number}`]: order } });

    const team = page.getByRole('region', { name: 'Team', exact: true });
    await expect(team).toContainText('2/5 boosters');
    await expect(team.getByRole('listitem')).toHaveText(['Ana', 'Bea']);
    if (says) await expect(team).toContainText(says);
    else await expect(team.getByRole('paragraph')).toHaveCount(0);
  });
}

test('the order of one booster has no team, nor a leader', async ({ page }) => {
  const order = { ...ORDER, status: 'in_progress', required_boosters: 1, assembly_status: null, current_step: 'waiting_completion', booster_names: ['Ana'] };
  await open(page, 'customer', `/lookup?order=${ORDER.order_number}`, { answers: { [`/orders/lookup/${ORDER.order_number}`]: order } });

  await expect(page.getByText('Booster', { exact: true }).locator('..')).toHaveText('BoosterAna');
  await expect(page.getByRole('region', { name: 'Team', exact: true })).toHaveCount(0);
  await expect(page.getByText('Leader')).toHaveCount(0);
  // The last stage is in the line too
  await expect(page.locator('[aria-current="step"]')).toContainText(BOOST_STEPS[5].label);
  for (const said of await page.getByText(/^(Waiting for|Awaiting) Completion$/).all()) await expect(said).toHaveText(BOOST_STEPS[5].label);
});

test('a booster reads one name for the page of what they earn', async ({ page }) => {
  await open(page, 'booster', '/booster/earnings');

  await expect(page.getByRole('navigation').getByRole('link', { name: 'Earnings' }).first()).toBeVisible();
  await expect(page.getByRole('navigation').getByRole('link', { name: 'Payments' })).toHaveCount(0);
});

test('the leader starts a team', async ({ page }) => {
  await open(page, 'booster', '/booster/orders', { team: { status: 'ready', free: {}, members: [{ ...LEADER, mine: true }, member('place-2', 'Bea', 'healer')] } });
  const section = await panel(page);

  await expect(section.getByRole('button', { name: 'Start Team' })).toBeVisible();
  // It was green here too
  const { label, className } = assemblyStatus('ready');
  await expect(section.getByText(label, { exact: true })).toHaveClass(new RegExp(className.replace(/\//g, '\\/')));
});

test('a booster leaves a team', async ({ page }) => {
  const { sent } = await open(page, 'booster', '/booster/orders', { team: {
    leader: false, manager: false, candidates: [], members: [LEADER, member('place-2', 'Bea', 'healer', { mine: true })],
  } });
  await (await panel(page)).getByRole('button', { name: 'Leave' }).click();

  const question = page.getByRole('alertdialog', { name: 'Leave Team' });
  await question.getByRole('button', { name: 'Leave' }).click();
  await expect.poll(() => sent.map(({ path }) => path)).toEqual([`${TEAM_PATH}/place-2/leave`]);
});

test('the payouts of the boosters say the status of an order as the orders do', async ({ page }) => {
  // It had its own colours, and the word of the program.
  const orders = ['completed', 'in_progress'].map((status) => ({
    id: status, order_id: status, order_booster_id: null, order_number: `WOW-${status}`, status, service_name: 'Heroic Raid', booster_id: 'booster-1',
    booster_name: 'Ana', booster_avatar: null, gold_paid: 100000, booster_earnings: 13000, paid_out: 0, unpaid: 13000, payment_status: 'unpaid',
    payout_status: null, required_boosters: 1, created_at: ORDER.created_at, completed_at: null,
  }));
  await open(page, 'admin', '/admin/payments/booster?tab=orders', { answers: {
    '/admin/booster-earnings': { orders, booster_totals: [] }, '/booster-payments': { payments: [], total: 0 },
    '/booster-payments/queue': { queue: [], active_payments: [] },
  } });

  for (const { order_number, status } of orders) {
    const { label, className } = orderStatus(status);
    const colour = new RegExp(className.replace(/\//g, '\\/'));
    await expect(page.getByRole('row').filter({ hasText: order_number }).getByText(label, { exact: true })).toHaveClass(colour);
    await page.getByRole('row').filter({ hasText: order_number }).getByText('Heroic Raid').click();  // its number opens the order
    const detail = page.getByText('Order Status', { exact: true }).locator('..');
    await expect(detail.getByText(label, { exact: true })).toHaveClass(colour);
    await page.getByRole('button', { name: 'Close panel' }).click();
  }
});

test('the admin can list the orders of every status', async ({ page }) => {
  await open(page, 'admin', '/admin/orders');

  const filter = page.getByRole('combobox').filter({ hasText: 'All Statuses' });
  await expect(filter.locator('option')).toHaveText(['All Statuses', ...STATES.map((status) => orderStatus(status).label)]);
});

test('the page has the invitation to the Discord server', async ({ page }) => {
  await open(page, 'customer', '/');

  // index.html takes it from vite.config.ts, as the pages do.
  const about = JSON.parse(await page.locator('script[type="application/ld+json"]').first().textContent() ?? '{}');
  expect(about.sameAs).toEqual(['https://discord.gg/sNNhdhGRXB']);
  await expect(page.locator('a[href="https://discord.gg/sNNhdhGRXB"]').first()).toBeAttached();
});

test('the invitation to the Discord server is written once', () => {
  const places = [...readdirSync('src', { recursive: true, encoding: 'utf8' }).map((file) => join('src', file)), 'index.html', 'vite.config.ts']
    .filter((file) => /\.(tsx?|html)$/.test(file) && /discord\.gg\//.test(readFileSync(file, 'utf8')));

  expect(places).toEqual(['vite.config.ts']);
});
