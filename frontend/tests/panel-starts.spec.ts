import { expect, test, type Page } from '@playwright/test';
import { SCREENS, fitsTheScreen, open } from './shop';

/** The panels of the boosters and of the advertisers start with what they came for: no page has the numbers of the others over it.
 *  What an advertiser owes, and that their tier changed, is said wherever they are. The API is mocked. */

const PERSON = { id: 'p-1', discord_id: '1', discord_avatar: null, is_guild_member: true, has_seen_walkthrough: true };
const BOOSTER = { ...PERSON, discord_username: 'Bruno', role: 'booster', roles: ['customer', 'booster'] };
const SELLER = { ...PERSON, discord_username: 'Ada', role: 'advertiser', roles: ['customer', 'advertiser'] };
const listOf = (orders: object[]) => ({ orders, total: orders.length, page: 1, page_size: 20 });
const FOR_BOOSTERS = {
  '/orders/queue': [], '/orders/recommended': [], '/orders/rolling/active': [], '/orders/assigned': [], 'GET /orders/': listOf([]), '/raids/crew': [],
  '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 }, '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 },
};
const TIERS = [['bronze', 'Bronze', 15], ['silver', 'Silver', 18], ['gold', 'Gold', 20]] as const;
const tier = (current: number) => ({
  current_tier: TIERS[current][0], current_tier_display: TIERS[current][1], current_rate_bp: TIERS[current][2] * 100, current_rate_display: `${TIERS[current][2]}%`,
  current_color: '#C0C0C0', orders_30d: 14, completion_rate: 0.875, completion_rate_display: '87.5%', next_tier: 'gold', next_tier_display: 'Gold',
  next_tier_orders_required: 30, next_tier_completion_required: 0.85, orders_progress_pct: 46, completion_progress_pct: 100,
  tier_benefits: TIERS.map(([one, display_name, rate], n) => ({
    tier: one, display_name, commission_rate_display: `${rate}%`, how_to_reach: 'Some orders', color: '#C0C0C0', is_current: n === current, is_next: n === current + 1,
  })),
});
const EARNINGS = {
  total_orders: 46, completed_orders: 38, total_gold_generated: 3_800_000, total_earnings: 684_000, pending_earnings: 0, paid_out: 612_000, unpaid: 72_000, owes: 0,
  pay_back_to: null, to_hand_over: { gold: 0, orders: 0 }, collects_in: [], current_tier: 'Silver', current_rate: 0.18, current_rate_display: '18%',
};
const FOR_SELLERS = {
  '/advertiser/orders': listOf([]), '/advertiser/earnings': EARNINGS, '/advertiser/tier': tier(1), '/advertiser/tier/history': { items: [], total_count: 0, page: 1, page_size: 20 },
  '/advertiser/commission-pipeline': {
    pending: { count: 0, total_commission_gold: 0, entries: [] }, confirmed: { count: 0, total_commission_gold: 0, entries: [] }, paid: { count: 0, total_commission_gold: 0, entries: [] },
    current_tier: 'Silver', current_rate_display: '18%',
  },
  '/advertiser-payments/my-payments': { pending: [], confirmed: [], total_earned: 0 },
};
const PAGES = ['/advertiser/orders', '/advertiser/create', '/advertiser/commissions', '/advertiser/earnings', '/advertiser/tier/history'];
const debts = (page: Page) => page.getByRole('list', { name: 'What you owe' }).getByRole('listitem');

for (const [size, viewport] of Object.entries(SCREENS)) {
  for (const [path, first] of [['/booster/queue', 'Available'], ['/booster/orders', 'My Orders'], ['/booster/earnings', 'Earnings']]) {
    test(`a booster starts with their page on ${size}: ${path}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await open(page, path, { user: BOOSTER, answers: FOR_BOOSTERS });
      await expect(page.getByRole('main').getByText(first).first()).toBeVisible();

      for (const name of ['Assembling', 'Active', 'Pending', 'Completed']) await expect(page.getByText(name, { exact: true }).filter({ visible: true })).toHaveCount(0);
      const main = (await page.getByRole('main').boundingBox())!;
      expect(main.y).toBeLessThan(60);  // the header, and nothing else
    });
  }
}

test('the page of the orders of a booster has the numbers that the bar had', async ({ page }) => {
  const order = (n: number, status: string) => ({
    id: `o-${n}`, order_number: `WOW-000${n}`, status, service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Draenor', region: 'eu', faction: 'horde',
    total_gold: 1000, my_payout: 650, required_boosters: 1, assembly_status: null, created_at: '2026-12-26T10:00:00', order_boosters: [],
  });
  const lists: Record<string, object[]> = { confirmed: [order(1, 'confirmed')], in_progress: [order(2, 'in_progress'), order(3, 'in_progress')] };
  await open(page, '/booster/queue', { user: BOOSTER, answers: FOR_BOOSTERS });
  await page.route((url) => url.pathname === '/orders/' && url.port === '8000', (route) => route.fulfill({
    json: listOf(lists[new URL(route.request().url()).searchParams.get('status') ?? ''] ?? []),
  }));
  await page.route((url) => url.pathname === '/orders/my-completed', (route) => route.fulfill({ json: { jobs: [{
    order_id: 'o-4', order_number: 'WOW-0004', run_number: null, service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Draenor', completed_at: null, gold_amount: 650, status: 'pending', rating: null,
  }], total: 41, page: 1, page_size: 10 } }));
  await page.goto('/booster/orders');

  for (const said of [/Assigned \(1\)/, /In Progress \(2\)/, /Completed \(41\)/]) await expect(page.getByText(said)).toBeVisible();
});

test('the card of the tier is only in Tier Progress, and the other pages have one line', async ({ page }) => {
  for (const path of PAGES) {
    await open(page, path, { user: SELLER, answers: FOR_SELLERS });
    const line = page.getByRole('region', { name: 'Your commission' });

    await expect(line).toHaveText(/^Silver\s*18%\s*Unpaid\s*72,000g$/);
    await expect(page.getByRole('region', { name: 'Your tier status' })).toHaveCount(path.endsWith('/tier/history') ? 1 : 0);
    for (const name of ['Total Orders', 'Completed', 'Earnings']) await expect(line.getByText(name, { exact: true })).toHaveCount(0);
    await expect(debts(page)).toHaveCount(0);
  }
});

test('what an advertiser owes is said in every page, and each thing opens the page that ends it', async ({ page }) => {
  for (const path of PAGES) {
    await open(page, path, { user: SELLER, answers: { ...FOR_SELLERS, '/advertiser/earnings': { ...EARNINGS, unpaid: 0, owes: 5_000, to_hand_over: { gold: 1_082_000, orders: 2 } } } });

    await expect(debts(page)).toHaveText([/^You Owe\s*5,000g$/, /^To Hand Over\s*1,082,000g, 2 orders$/]);
    await expect(page.getByRole('region', { name: 'Your commission' }).getByText('Unpaid')).toHaveCount(0);
  }
  await debts(page).nth(0).getByRole('link').click();
  await expect(page).toHaveURL('/advertiser/earnings');
  await debts(page).nth(1).getByRole('link').click();
  await expect(page).toHaveURL('/advertiser/orders');
});

for (const [before, after, says] of [[1, 2, "Congratulations! You've been promoted to Gold!"], [1, 0, 'Your tier has been updated to Bronze.']] as const) {
  test(`a tier that changes is said wherever they are, and once: ${says}`, async ({ page }) => {
    await page.clock.install();
    let now = before as number;
    await open(page, '/advertiser/create', { user: SELLER, answers: { ...FOR_SELLERS, '/advertiser/tier': () => ({ json: tier(now) }) } });
    await expect(page.getByRole('region', { name: 'Your commission' })).toContainText(TIERS[before][1]);
    await page.locator('aside').getByRole('link', { name: 'Payouts' }).filter({ visible: true }).click();
    await expect(page.getByText(says)).toHaveCount(0);  // going to another page is not a change

    now = after;
    await page.clock.runFor(31_000);

    await expect(page.getByText(says)).toBeVisible();
    await page.locator('aside').getByRole('link', { name: 'Tier Progress' }).filter({ visible: true }).click();
    await expect(page.getByRole('region', { name: 'Your tier status' })).toContainText(TIERS[after][1]);
    await expect(page.getByText(says)).toHaveCount(1);
  });
}

test('the progress of a tier says what is needed, and not a part of a percentage', async ({ page }) => {
  await open(page, '/advertiser/tier/history', { user: SELLER, answers: FOR_SELLERS });
  const card = page.getByRole('region', { name: 'Your tier status' });

  await expect(card).toContainText('87.5% (85% needed)');
  await expect(card).toContainText('14 of 30 orders');
  await expect(card).not.toContainText('% of ');
  await expect(card.getByRole('link', { name: 'View tier history' })).toHaveCount(0);  // it is this page
});

test('on a phone the page of an advertiser starts at the top, also with something to pay', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await open(page, '/advertiser/orders', { user: SELLER, answers: { ...FOR_SELLERS, '/advertiser/earnings': { ...EARNINGS, owes: 1_250_000, to_hand_over: { gold: 1_082_000, orders: 12 } } } });
  await expect(debts(page)).toHaveCount(2);

  const title = (await page.getByRole('heading', { name: 'My Orders' }).boundingBox())!;
  expect(title.y).toBeLessThan(260);
  expect(await fitsTheScreen(page)).toBe(true);
});
