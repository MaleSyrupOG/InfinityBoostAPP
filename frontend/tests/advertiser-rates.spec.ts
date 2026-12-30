import { expect, test, type Page } from '@playwright/test';

/** What an advertiser reads about their rate and their tier. The API says it: no page has a rate of its own. */

const ADVERTISER = {
  id: 'adv-1', discord_id: '100004', discord_username: 'Seller', role: 'advertiser', roles: ['customer', 'advertiser'],
  is_guild_member: true, has_seen_walkthrough: true,
};
const RULES = {
  Bronze: ['15.00%', 'From the start'],
  Silver: ['20.00%', '10 completed orders in 30 days, with a completion rate of 80%'],
  Platinum: ['30.00%', '50 completed orders in 30 days, with a completion rate of 90%'],
  Diamond: ['32.00%', 'Given by an admin'],
};
type Tier = keyof typeof RULES;

function progress(current: Tier, next: Tier | null) {
  return {
    current_tier: current.toLowerCase(), current_tier_display: current, current_rate_bp: 1500, current_rate_display: RULES[current][0],
    current_color: '#CD7F32', orders_30d: 4, completion_rate: 0.5, completion_rate_display: '50.0%', next_tier: next?.toLowerCase() ?? null,
    next_tier_display: next, next_tier_orders_required: next && 10, next_tier_completion_required: next && 0.8,
    orders_progress_pct: next ? 40 : 0, completion_progress_pct: next ? 62.5 : 0,
    tier_benefits: (Object.keys(RULES) as Tier[]).map((name) => ({
      tier: name.toLowerCase(), display_name: name, commission_rate_display: RULES[name][0], how_to_reach: RULES[name][1], color: '#CD7F32',
      is_current: name === current, is_next: name === next,
    })),
  };
}

async function open(page: Page, path: string, answers: Record<string, unknown>, user: object | null = ADVERTISER) {
  await page.routeWebSocket('**/ws/orders', () => {});
  if (user) await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    const all: Record<string, unknown> = { '/auth/me': user, '/marketing/bundles': { bundles: [] }, '/services': [], ...answers };
    await route.fulfill(all[pathname] ? { json: all[pathname] } : { status: 503, json: { detail: 'Not now' } });
  });
  await page.goto(path);
}

const card = (page: Page) => page.getByRole('region', { name: 'Your tier status' });

for (const width of [390, 1440]) {
  test(`the tiers say their rate and how they are reached, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/advertiser/tier/history', { '/advertiser/tier': progress('Bronze', 'Silver') });

    await expect(card(page)).toContainText(`Next tier: Silver — ${RULES.Silver[1]}`);
    await expect(card(page)).toContainText('4 of 10 orders');
    await card(page).getByRole('button', { name: 'View all tiers' }).click();
    for (const name of Object.keys(RULES) as Tier[]) {
      await expect(card(page).locator('.grid > div').filter({ hasText: name })).toContainText(RULES[name].join(''));
    }
  });
}

test('a completion rate with decimals is told with them', async ({ page }) => {
  await open(page, '/advertiser/tier/history', {
    '/advertiser/tier': { ...progress('Bronze', 'Silver'), completion_rate: 0.8235, next_tier_completion_required: 0.825 },
  });

  await expect(card(page)).toContainText('82.35% (82.5% needed)');
});

for (const [current, says] of [
  ['Platinum', 'You have reached the highest tier that orders lead to. An admin gives the ones above.'],
  ['Diamond', 'You have reached the highest tier. Keep up the great work!'],
] as const) {
  test(`nothing says that orders lead further than ${current}`, async ({ page }) => {
    await open(page, '/advertiser/tier/history', { '/advertiser/tier': progress(current, null) });

    await expect(card(page)).toContainText(says);
    await expect(card(page).getByRole('meter')).toHaveCount(0);
  });
}

test('nobody is told to do anything to keep a tier', async ({ page }) => {
  // An older API can still send the warning. Nobody goes down a tier by itself: only an admin changes it.
  await open(page, '/advertiser/tier/history', { '/advertiser/tier': {
    ...progress('Silver', 'Platinum'), grace_period_active: true, grace_period_message: 'Complete 10 more orders to maintain Silver tier',
  } });

  await expect(card(page)).toContainText('Next tier: Platinum');
  await expect(page.getByText(/maintain|keep your tier/i)).toHaveCount(0);
  await expect(card(page).getByRole('alert')).toHaveCount(0);
});

test('an advertiser reads the name of the state of what they are paid', async ({ page }) => {
  const payment = { amount: 5000, admin_name: 'Boss', created_at: '2026-12-26T10:00:00', confirmed_at: null, expires_at: '2126-12-27T18:30:00' };
  await open(page, '/advertiser/earnings', { '/advertiser-payments/my-payments': {
    total_earned: 5000, pending: [{ ...payment, id: 'p-1', status: 'awaiting_confirmation' }, { ...payment, id: 'p-2', status: 'pending' }],
    confirmed: [{ ...payment, id: 'p-3', status: 'confirmed' }],
  } });

  for (const [name, colour] of [['Awaiting Confirmation', 'yellow'], ['Code ready', 'blue'], ['Confirmed', 'green']]) {
    await expect(page.locator('main').getByText(name, { exact: true })).toHaveClass(new RegExp(`bg-${colour}-500/20 text-${colour}-400`));
  }
});

test('the form of an order says what the advertiser earns with the rate of their tier', async ({ page }) => {
  await open(page, '/advertiser/create', {
    '/advertiser/earnings': { current_rate: 0.29, current_rate_display: '29.00%', current_tier: 'Platinum' },
  });
  await page.locator('input[type=number]').first().fill('100');

  // 0.29 times 100 is a little less than 29 for the browser, and the API says 29.
  await expect(page.getByText('Your earnings: 29g (29.00%, Platinum)')).toBeVisible();
});

test('without the rate, the form of an order guesses nothing', async ({ page }) => {
  await open(page, '/advertiser/create', {});
  await page.locator('input[type=number]').first().fill('100000');

  await expect(page.getByRole('button', { name: 'Create Order' })).toBeVisible();
  await expect(page.getByText('Your earnings')).toHaveCount(0);
});

for (const width of [390, 1440]) {
  test(`who thinks about becoming an advertiser reads the rates of now, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/become-advertiser', { '/config': { booster_earnings_rate: 0.65, schedule_max_days: 60, advertiser_rates:
      (Object.keys(RULES) as Tier[]).map((name) => ({
        tier: name.toLowerCase(), name, rate_display: RULES[name][0].replace('.00', ''), how_to_reach: RULES[name][1],
      })),
    } }, null);

    const rates = page.getByRole('region', { name: 'What You Earn' });
    await expect(rates.getByRole('listitem')).toHaveText([
      'Bronze15%From the start', `Silver20%${RULES.Silver[1]}`, `Platinum30%${RULES.Platinum[1]}`, 'Diamond32%Given by an admin',
    ]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
}

test('without the rates, the page of the application still opens', async ({ page }) => {
  await open(page, '/become-advertiser', {}, null);

  await expect(page.getByRole('heading', { name: 'Become an Advertiser' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'What You Earn' })).toHaveCount(0);
});
