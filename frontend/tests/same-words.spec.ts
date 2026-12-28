/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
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
    const order = { ...ORDER, status, assembly_status: assembly, filled_slots: 2 };
    await open(page, 'customer', `/lookup?order=${ORDER.order_number}`, { answers: { [`/orders/lookup/${ORDER.order_number}`]: order } });

    const team = page.getByRole('region', { name: 'Team', exact: true });
    await expect(team).toContainText('2/5 boosters');
    if (says) await expect(team).toContainText(says);
    else await expect(team.getByRole('paragraph')).toHaveCount(0);
  });
}

test('the order of one booster has no team, nor a leader', async ({ page }) => {
  const order = { ...ORDER, status: 'in_progress', required_boosters: 1, assembly_status: null, current_step: 'waiting_completion' };
  await open(page, 'customer', `/lookup?order=${ORDER.order_number}`, { answers: {
    [`/orders/lookup/${ORDER.order_number}`]: order,
    [`/orders/${ORDER.id}/tracking`]: { ...order, step_name: 'Waiting for Completion', step_description: 'Ready to be marked complete', step_updated_at: null },
  } });

  await expect(page.getByRole('heading', { name: 'Booster', exact: true })).toBeVisible();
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
