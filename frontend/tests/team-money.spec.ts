import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { ORDER, open } from './team-page';

/** A team is rated, paid and answers for its order as a team, and an order for one booster reads as always. */

const MEMBER = '00000000-0000-4000-8000-000000000099';

const done = (boosters: number) => ({ ...ORDER, status: 'completed', required_boosters: boosters, filled_slots: boosters });

/** The customer follows a finished order. */
async function lookup(page: Page, boosters: number) {
  await open(page, 'customer', '/lookup?order=WOW-7', { answers: {
    '/orders/lookup/WOW-7': done(boosters), [`/customer/orders/${ORDER.id}/has-review`]: { has_review: false },
  } });
  await page.getByRole('button', { name: 'Leave a Review' }).click();
  await expect(page.getByRole('heading', { name: 'Leave a Review' })).toBeVisible();
}

test('the customer is asked about the team', async ({ page }) => {
  await lookup(page, 5);

  await expect(page.getByText('Would you recommend this team?')).toBeVisible();
  await expect(page.getByText('A team of 5 did your order. Your review counts for all of them.')).toBeVisible();
});

test('with one booster, about them', async ({ page }) => {
  await lookup(page, 1);

  await expect(page.getByText('Would you recommend this booster?')).toBeVisible();
  await expect(page.getByText('Your review counts for all of them.')).toHaveCount(0);
});

const review = (id: string, comment: string, team_size: number) => ({
  id, order_id: `order-${id}`, order_number: 'WOW-7', rating: 4, comment, is_public: true, customer_id: 'user-1', customer_name: 'Eva',
  customer_avatar: null, booster_id: MEMBER, booster_name: 'Bea', booster_avatar: null, service_name: 'Heroic Raid',
  created_at: '2026-12-26T10:00:00', updated_at: null, is_verified: true, communication_rating: null, speed_rating: null,
  skill_rating: null, would_recommend: true, team_size,
});
const REVIEWS = [review('1', 'All of them were great', 5), review('2', 'Very fast', 1)];

test('the profile of a member says which reviews are of a team', async ({ page }) => {
  await open(page, 'customer', `/boosters/${MEMBER}`, { answers: {
    [`/customer/boosters/${MEMBER}`]: {
      id: MEMBER, discord_username: 'Bea', discord_avatar: null, booster_bio: null, booster_specialties: [], total_completed: 2,
      average_rating: 4, is_available: true, badges: [], trust_score: null, trust_breakdown: null,
    },
    [`/customer/boosters/${MEMBER}/reviews`]: { reviews: REVIEWS, total: 2, page: 1, page_size: 10 },
  } });

  const card = (text: string) => page.locator('.card').filter({ hasText: text }).last();
  await expect(card('All of them were great')).toContainText('For a team of 5');
  await expect(card('Very fast')).not.toContainText('team');
});

test('the admins read who led the team of a review', async ({ page }) => {
  await open(page, 'admin', '/admin/people/reviews', { answers: { '/admin/reviews': {
    reviews: REVIEWS, stats: {
      total_reviews: 2, average_rating: 4, average_communication: 0, average_speed: 0, average_skill: 0, recommend_rate: 100,
      rating_distribution: { 1: 0, 2: 0, 3: 0, 4: 2, 5: 0 },
    },
  } } });

  await expect(page.getByText('Team of 5, led by')).toHaveCount(1);
  await expect(page.getByText('Booster', { exact: true })).toHaveCount(1);
  await page.getByText('All of them were great').click();
  await expect(page.getByRole('dialog').getByText('Team of 5, led by')).toBeVisible();
});

const dispute = (more: object = {}) => ({
  id: 'dispute-1', order_id: ORDER.id, order_number: 'WOW-7', customer_id: 'user-1', customer_name: 'Eva', booster_id: 'booster-1',
  booster_name: 'Ana', category: 'behavior', subject: 'One of them was rude', status: 'open', assigned_to: null,
  assigned_name: null, resolution_type: null, created_at: '2026-12-26T10:00:00', resolved_at: null, evidence_count: 0,
  team: null, ...more,
});
const TEAM = [
  { booster_id: 'booster-1', name: 'Ana', plays: 'tank', state: 'leader' },
  { booster_id: 'booster-2', name: 'Bea', plays: 'healer', state: 'member' },
  { booster_id: 'booster-3', name: 'Cid', plays: null, state: 'member' },
  { booster_id: 'booster-4', name: 'Dan', plays: 'mdps', state: 'former' },
];

async function openDispute(page: Page, more: object) {
  await open(page, 'admin', '/admin/orders/disputes', { answers: {
    '/operations/disputes': { disputes: [dispute(more)] },
    '/operations/disputes/dispute-1': {
      ...dispute(more), customer: { id: 'user-1', name: 'Eva', avatar: null }, booster: { id: 'booster-1', name: 'Ana' }, description: 'Very',
      resolution: null, evidence: [], messages: [],
    },
    '/operations/disputes/stats': { total: 1, open: 1, resolved: 0, resolution_rate: 0, by_category: {} },
  } });
  await page.getByText('One of them was rude').click();
  return page.getByRole('dialog', { name: 'One of them was rude' });
}

test('a dispute shows the admins the whole team, and who left it', async ({ page }) => {
  const panel = await openDispute(page, { team: TEAM });

  const team = panel.getByRole('list', { name: 'Team' });
  await expect(team.getByRole('listitem')).toHaveText([
    'Ana · Leader · Tank', 'Bea · Healer', 'Cid', 'Dan · Former member · Melee DPS',
  ]);
  await expect(panel.getByText('Booster', { exact: true })).toHaveCount(0);
  // A warning is for one account: the panel says which.
  await expect(panel.locator('option', { hasText: 'Booster Warning' })).toHaveText('Booster Warning (Ana)');
});

test('a dispute with one booster is as before', async ({ page }) => {
  const panel = await openDispute(page, {});

  await expect(panel.getByText('Booster', { exact: true })).toBeVisible();
  await expect(panel.getByRole('list', { name: 'Team' })).toHaveCount(0);
  await expect(panel.locator('option', { hasText: 'Booster Warning' })).toHaveText('Booster Warning');
  await expect(panel.locator('option', { hasText: 'Refund' })).toHaveText(['Full Refund', 'Partial Refund']);
  await expect(panel.getByLabel('Refund Amount')).toBeVisible();
});

for (const [is_closed, says] of [[false, 'when an admin closes the run'], [true, 'The boosters keep their share']] as const) {
  test(`a dispute of a seat says when its gold goes back, with its run ${is_closed ? 'closed' : 'to close'}`, async ({ page }) => {
    const panel = await openDispute(page, { run: { name: 'RUN-12', is_closed, price: 1200000 } });

    await expect(panel).toContainText('It is a seat of RUN-12, which costs 1,200,000g');
    await expect(panel).toContainText(says);
  });
}

for (const [run, gives_back, says, not] of [
  [{ is_closed: false }, { gold: 200000, balance: 50000, is_cancelled: false }, 'A full refund of WOW-7 is 250,000g: 200,000g of gold and 50,000g of balance. A part of it is gold first.',
    /at once|Give the gold in the game/],
  [{ is_closed: true }, { gold: 0, balance: 50000, is_cancelled: false }, 'A full refund of WOW-7 is 50,000g of balance. The balance is of the customer again at once.', /Give the gold in the game/],
  [{ is_closed: false }, { gold: 1200000, balance: 0, is_cancelled: true }, 'It is a seat of RUN-12.A full refund of WOW-7 is 1,200,000g of gold. The order is cancelled, so its gold goes back in '
    + 'Refund, on the page of the order', /when an admin closes the run|costs/],
  [{ is_closed: false }, { gold: 0, balance: 0, is_cancelled: true }, 'It is a seat of RUN-12.Nothing is left to give back of WOW-7.', /when an admin closes the run|costs/],
] as const) {
  test(`a dispute of a seat says what is left of it: ${gives_back.gold} and ${gives_back.balance}${gives_back.is_cancelled ? ', cancelled' : run.is_closed ? ', closed' : ''}`, async ({ page }) => {
    const panel = await openDispute(page, { run: { name: 'RUN-12', price: 1200000, ...run }, gives_back });

    await expect(panel).toContainText(says);
    await expect(panel).not.toContainText(not);
  });
}

for (const [whose, words] of [['theirs', 'GOLD_OF_YOUR_OWN'], ['that they rolled for, or are invited to', 'GOLD_OF_WHAT_YOU_DO']]) {
  test(`a dispute of an order ${whose} gives gold back with another admin`, async ({ page }) => {
    const another_writes = readFileSync('../backend/app/permissions.py', 'utf8').match(new RegExp(`^${words} = "(.+?)"`, 'm'))![1];
    const panel = await openDispute(page, { another_writes });

    await expect(panel).toContainText(another_writes);
    await expect(panel.locator('option', { hasText: 'Refund' })).toHaveCount(0);
    await expect(panel.getByLabel('Refund Amount')).toHaveCount(0);
    await expect(panel.getByRole('button', { name: 'Resolve Dispute' })).toBeVisible();
  });
}

test('who did an order reads that another admin solves its dispute', async ({ page }) => {
  const panel = await openDispute(page, { is_about_them: true });

  await expect(panel).toContainText(readFileSync('../backend/app/routers/operations.py', 'utf8').match(/"(You did this order, .+?)"/)![1]);
  await expect(panel.getByRole('button', { name: 'Resolve Dispute' })).toHaveCount(0);
});

const KEY = {
  id: '00000000-0000-4000-8000-000000000002', name: 'Weekly Key', category: 'RAID', description: 'A run.', plain_description: null,
  price_eu: 100000, price_us: 100000, price_kr: 0, price_tw: 0, is_active: true, image_url: null, sort_order: 1, options: [],
  estimated_minutes: 60, default_boosters_required: 1, role_template: null, game_id: null, game: null, created_at: '2026-01-01T00:00:00',
};

test('the preview of the payout says what each one gets of it', async ({ page }) => {
  await open(page, 'admin', '/admin/orders', { answers: { '/services': [KEY], '/config': { booster_earnings_rate: 0.65 } } });
  await page.getByRole('button', { name: 'Create Order' }).click();
  const form = page.getByRole('dialog', { name: 'Create Order' });
  await form.getByPlaceholder('e.g., 100000').fill('100000');

  await expect(form.getByText('Per Booster (65%)', { exact: true })).toBeVisible();
  await form.getByLabel('Boosters needed').fill('5');
  await expect(form.getByText('Per Booster (65% split between 5)', { exact: true })).toBeVisible();
  await expect(form.getByText('13,000g', { exact: true })).toBeVisible();
});
