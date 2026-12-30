/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { BOOST_STEPS } from '../src/utils/boostSteps';
import { assemblyStatus, orderStatus } from '../src/utils/status';
import { LEADER, ORDER, TEAM_PATH, member, open, panel } from './team-page';

/** The same thing has the same name, colour and icon on every page, and in Discord: bot/tests/test_looks.py reads the tables of
 *  this web. The API is mocked. */

const STATES = ['pending', 'confirmed', 'rolling', 'in_progress', 'completed', 'cancelled'];

test('an icon means one thing', () => {
  const icons = STATES.map((status) => orderStatus(status).icon);

  expect(new Set(icons).size).toBe(STATES.length);
  // A stage with the name of a status has its icon, and the tick is only of what is paid.
  for (const status of ['in_progress', 'completed']) {
    expect(BOOST_STEPS.find((step) => step.value === status)?.icon).toBe(orderStatus(status).icon);
  }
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
  experience_description: 'Years of raids', specialties: ['raid'], hours_per_week: 10, raiderio_url: null, warcraftlogs_url: null, payment_preference: 'trade',
  experience_level: 'some_experience', previous_communities: null, languages: ['English'], availability: '10', why_join: 'To sell',
};

for (const [kind, title] of [['booster', 'Booster Application'], ['advertiser', 'Advertiser Application']] as const) {
  test(`the applications say their state with its name: ${kind}`, async ({ page }) => {
    const applications = [['pending', 'Pending', 'yellow'], ['reviewing', 'Reviewing', 'blue'], ['approved', 'Approved', 'green'], ['rejected', 'Rejected', 'red']];
    const rows = applications.map(([status]) => ({ ...APPLICATION, id: status, discord_username: `Who ${status}`, status }));
    await open(page, 'admin', '/admin/people/applications', { answers: { [`/admin/${kind}-applications`]: rows } });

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
      category: 'behavior', subject: `About ${id}`, status, priority: 1, assigned_to: null, assigned_name: null, resolution_type: null,
      created_at: at, resolved_at: null, evidence_count: 0, message_count: 0, team: null,
    })) },
    '/operations/disputes/d-1': {
      id: 'd-1', order_id: ORDER.id, order_number: 'WOW-7', customer: { id: 'user-1', name: 'Eva', avatar: null }, booster: null, team: null,
      category: 'behavior', subject: 'About d-1', description: 'Very', status: 'under_review', priority: 1, resolution: null, evidence: [], messages: [], created_at: at,
    },
    '/operations/disputes/stats': { total: 2, open: 2, resolved: 0, resolution_rate: 0, by_category: {} },
    '/operations/shifts': { shifts: [['s-1', 'available'], ['s-2', 'completed']].map(([id, status]) => ({
      id, booster_id: id, booster_name: `Who ${id}`, start_time: at, end_time: at, status, specialties: [], max_orders: 3, orders_taken: 0, notes: null,
    })) },
    '/operations/booster-recommendations': { factors: [], about_unknown: '', min_rating: 4, max_orders: 5, recommendations: [] },
  };
  await open(page, 'admin', '/admin/analytics/operations', { answers });
  for (const [row, name, colour] of [
    ['WOW-b-1', 'Breached', 'red'], ['WOW-b-2', 'Resolved', 'green'], ['Who s-1', 'Available', 'green'], ['Who s-2', 'Completed', 'gray'],
  ]) await reads(page.getByRole('row').filter({ hasText: row }), name, colour);

  await open(page, 'admin', '/admin/orders/disputes', { answers });
  for (const [row, name, colour] of [['About d-1', 'Under Review', 'blue'], ['About d-2', 'Escalated', 'red']]) {
    await reads(page.getByRole('row').filter({ hasText: row }), name, colour);
  }
  await page.getByText('About d-1').click();
  await expect(page.getByRole('dialog', { name: 'About d-1' }).getByText('Under Review', { exact: true })).toBeVisible();
});

test('a booster reads the name of the state of what they earn and of what they are paid', async ({ page }) => {
  const entry = { order_id: 'o-1', order_number: 'WOW-E1', service_name: 'Heroic Raid', gold_amount: 13000, status: 'pending', completed_at: null };
  const payout = { amount: 5000, admin_name: 'Boss', payment_code: null, sent_at: null, confirmed_at: null, created_at: ORDER.created_at, expires_at: null };
  const payments = [
    ['awaiting_confirmation', 'Awaiting Confirmation', 'yellow'], ['confirmed', 'Confirmed', 'green'], ['cancelled', 'Cancelled attempt', 'red'],
  ];
  await open(page, 'booster', '/booster/earnings', { answers: {
    '/orders/my-earnings': {
      pending_earnings: 13000, confirmed_earnings: 0, lifetime_earnings: 13000,
      recent_entries: [entry, { ...entry, order_id: 'o-2', order_number: 'WOW-E2', status: 'confirmed' }],
    },
    '/booster-payments/my-payments': { total_earned: 0, pending: [], confirmed: [] },
    '/booster-payments/my-history': { payments: payments.map(([status]) => ({ ...payout, id: status, admin_name: `By ${status}`, status })), total: 3, page: 1, page_size: 20 },
  } });

  const row = (text: string) => page.getByText(text, { exact: true }).locator('../..');
  await reads(row('WOW-E1'), 'Pending', 'yellow');
  await reads(row('WOW-E2'), 'Confirmed', 'green');
  for (const [status, name, colour] of payments) await reads(row(`from By ${status}`), name, colour);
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
    { ...ORDER, id: 'o-4', order_number: 'WOW-D', status: 'completed', assembly_status: 'completed' },
  ]) });

  for (const [number, { label }, colour] of [
    ['WOW-A', assemblyStatus('assembling'), 'yellow'], ['WOW-B', assemblyStatus('ready'), 'blue'], ['WOW-C', orderStatus('confirmed'), 'blue'],
    ['WOW-D', orderStatus('completed'), 'green'],
  ] as const) await reads(page.getByText(number, { exact: true }).locator('../..'), label, colour);
});

test('a customer chooses the order of a dispute, and reads what happened to it, with the names of the states', async ({ page }) => {
  const dispute = {
    id: 'dispute-1', order_id: ORDER.id, order_number: 'WOW-7', category: 'behavior', subject: 'One of them was rude', description: 'Very',
    status: 'under_review', priority: 1, created_at: ORDER.created_at, updated_at: ORDER.created_at, evidence_urls: [],
  };
  const change = { type: 'status', actor_type: 'admin', created_at: ORDER.created_at };
  await open(page, 'customer', '/disputes', { answers: {
    '/orders/': { orders: [{ ...ORDER, status: 'in_progress', service: { name: 'Heroic Raid' } }], total: 1, page: 1, page_size: 20 },
    '/operations/disputes/my': { disputes: [dispute] },
    '/operations/disputes/dispute-1': { ...dispute, context: {
      timeline: [
        { ...change, from_value: null, to_value: 'pending' }, { ...change, from_value: 'confirmed', to_value: 'in_progress' },
        { ...change, type: 'step', from_value: 'waiting', to_value: 'final_stage' },
      ],
      sla_breaches: [{ breach_type: 'start', status: 'breached', time_over_minutes: 5 }],
    } },
  } });

  await page.getByRole('button', { name: 'Open New Dispute' }).click();
  await expect(page.locator('option').filter({ hasText: 'WOW-7' })).toHaveText('WOW-7 - Heroic Raid (In Progress)');
  await page.reload();
  await page.getByText('One of them was rude').click();
  const history = page.getByText('Order Timeline', { exact: true }).locator('..');
  await expect(history).toContainText('Pending Payment');
  await expect(history).toContainText('Payment Confirmed→In Progress');
  await expect(history).toContainText('Waiting to Start→Final Stage');
  await reads(page.getByText('SLA Records', { exact: true }).locator('..'), 'Breached', 'red');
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
  await open(page, 'customer', `/lookup?order=${ORDER.order_number}`, { answers: {
    [`/orders/lookup/${ORDER.order_number}`]: order,
    [`/orders/${ORDER.id}/tracking`]: { ...order, step_name: 'Waiting for Completion', step_description: 'Ready to be marked complete', step_updated_at: null },
  } });

  await expect(page.getByText('Booster', { exact: true }).locator('..')).toHaveText('BoosterAna');
  await expect(page.getByRole('region', { name: 'Team', exact: true })).toHaveCount(0);
  await expect(page.getByText('Leader')).toHaveCount(0);
  // The last stage was not in the list of the tracker, so it had no icon and the bar went back to nothing.
  const tracker = page.getByRole('heading', { name: /Live Tracking/ });
  await expect(tracker).toContainText(BOOST_STEPS[5].icon);
  await expect(page.getByText(BOOST_STEPS[5].label).first()).toBeVisible();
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

test('the pays of the boosters say the status of an order as the orders do', async ({ page }) => {
  // It had its own colours, and the word of the program.
  const orders = ['completed', 'in_progress'].map((status) => ({
    id: status, order_id: status, order_booster_id: null, order_number: `WOW-${status}`, status, service_name: 'Heroic Raid', booster_id: 'booster-1',
    booster_name: 'Ana', booster_avatar: null, gold_paid: 100000, booster_earnings: 13000, paid_out: 0, unpaid: 13000, payment_status: 'unpaid',
    payout_status: null, required_boosters: 1, created_at: ORDER.created_at, completed_at: null,
  }));
  await open(page, 'admin', '/admin/payments/booster', { answers: {
    '/admin/booster-earnings': { orders, booster_totals: [] }, '/booster-payments': { payments: [], total: 0 },
    '/booster-payments/queue': { queue: [], active_payments: [] },
  } });

  for (const { order_number, status } of orders) {
    const { label, className } = orderStatus(status);
    const colour = new RegExp(className.replace(/\//g, '\\/'));
    await expect(page.getByRole('row').filter({ hasText: order_number }).getByText(label, { exact: true })).toHaveClass(colour);
    await page.getByText(order_number, { exact: true }).first().click();
    const detail = page.getByText('Order Status', { exact: true }).locator('..');
    await expect(detail.getByText(label, { exact: true })).toHaveClass(colour);
    await page.getByRole('button', { name: 'Close panel' }).click();
  }
});

test('the admin can list the orders of every status', async ({ page }) => {
  await open(page, 'admin', '/admin/orders');

  const filter = page.getByRole('combobox').filter({ hasText: 'All Status' });
  await expect(filter.locator('option')).toHaveText(['All Status', ...STATES.map((status) => orderStatus(status).label)]);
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
