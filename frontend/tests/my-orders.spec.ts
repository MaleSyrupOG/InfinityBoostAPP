import { expect, test, type Page } from '@playwright/test';
import { BUYER, FAVOURITE, SCREENS, fitsTheScreen, isOnTheScreen, open } from './shop';

/** The page of a customer is My Orders: their orders first, and then what those orders give them, in one card. The numbers are the ones of
 *  the API (backend/tests/test_customer_page.py), which is mocked here. */

const LONG = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý';
const SIZES = { ...SCREENS, 'a tablet': { width: 768, height: 1024 } };
const order = (n: number, more: object = {}) => ({
  id: `order-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, status: 'completed', service_name: 'Heroic Raid', service_id: 's-1', total_gold: 80_000, gold_paid: 80_000, given_back: 0,
  needs_price: false, paid_with_balance: false, booster_discord_username: LONG, required_boosters: 1, character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde',
  created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00', ...more,
});
const TIERS = [['bronze', 'Bronze', 0, 0], ['silver', 'Silver', 5, 3], ['gold', 'Gold', 15, 5]] as const;
const tier = (more: object = {}) => ({
  current_tier: 'bronze', current_tier_display: 'Bronze', current_color: '#CD7F32', current_discount: 0, total_orders: 6, completed_orders: 4, total_gold_spent: 1_240_000, next_tier: 'silver',
  next_tier_display: 'Silver', next_tier_orders_required: 5, orders_left: 1, orders_progress_pct: 80,
  tier_benefits: TIERS.map(([one, display_name, min_completed_orders, discount_percentage], n) => ({
    tier: one, display_name, color: '#C0C0C0', min_completed_orders, discount_percentage, is_current: n === 0, is_next: n === 1,
  })), ...more,
});
const milestone = (n: number, order_threshold: number, is_achieved: boolean) => ({
  milestone: `m-${n}`, label: `Step ${n}`, icon: '🏅', order_threshold, reward_type: 'bonus_gold', reward_value: 5000 * n, description: null, is_achieved,
  achieved_at: is_achieved ? '2026-12-20T10:00:00' : null, orders_remaining: is_achieved ? 0 : order_threshold - 4,
});
const change = (n: number) => ({
  id: `c-${n}`, old_tier: 'bronze', new_tier: 'silver', trigger: 'order_completion', triggered_by_name: null, reason: `Promoted after completing order WOW-000${n}`, created_at: `2026-12-0${n}T10:00:00`,
});
const MINE = {
  '/customer/tier': tier(), '/customer/milestones': { achievements: [], available_milestones: [milestone(1, 1, true), milestone(2, 10, false), milestone(3, 25, false)], completed_orders: 4 },
  '/customer/loyalty-balance': { balance: 7_500, has_balance: true }, '/customer/tier/history': { items: [change(1)], total_count: 1, page: 1, page_size: 20 }, '/customer/favorites': [],
  '/customer/referral': { referral_code: 'ZOE', link: 'https://boost.test/?ref=ZOE', reward: 'A part of their first order', how_it_works: 'It is balance', total_referrals: 0, total_reward: 0, referrals: [], used: null, can_use_code: false },
};
const listOf = (orders: object[], total = orders.length) => ({ orders, total, page: 1, page_size: 25 });
const rewards = (page: Page) => page.getByRole('region', { name: 'Rewards' });
const card = (page: Page, number: string) => page.getByRole('main').locator('tr, li').filter({ hasText: number });

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const [how, orders] of [['no order', []], ['many orders', Array.from({ length: 25 }, (_, n) => order(n + 1))]] as const) {
    test(`the page of a customer with ${how} is called My Orders and starts with them, on ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([...orders], orders.length && 60) } });

      await expect(page.getByRole('heading', { name: 'My Orders', level: 1 })).toBeVisible();
      await expect(page).toHaveTitle('My Orders | Infinity Boost');
      const first = orders.length ? card(page, 'WOW-0001') : page.getByText("You haven't placed any orders yet.");
      await expect(first).toBeInViewport();
      await expect(rewards(page)).toContainText('Bronze');
      const y = async (what: ReturnType<typeof page.locator>) => (await what.boundingBox())!.y;
      expect(await y(first)).toBeLessThan(await y(rewards(page)));
      expect(await y(rewards(page))).toBeLessThan(await y(page.getByRole('region', { name: 'Bring a friend' })));
      if (orders.length) await expect(page.getByText('Page 1 of 3, 60 orders')).toBeVisible();
      await expect(page.getByText(/Dashboard|Order History|Avg Rating Given|Total Gold Spent|Battle Tag|Saved Characters|No Favorites Yet/)).toHaveCount(0);
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }
}

test('on a tablet each order has its gold and its buttons on the screen, with a long name too', async ({ page }) => {
  await page.setViewportSize(SIZES['a tablet']);
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([order(1, { screenshot_count: 2 }), order(2, { status: 'pending', gold_paid: 0 })]) } });

  for (const what of [card(page, 'WOW-0001').getByText('80,000g'), card(page, 'WOW-0001').getByRole('button', { name: 'Screenshots (2)' }), card(page, 'WOW-0002').getByText('Paid: 0g')]) await isOnTheScreen(what);
  await expect(card(page, 'WOW-0001')).toContainText('Dec 26');
});

test('an order is looked for by its number or by what it is, and the dates say what they are', async ({ page }) => {
  const asked: URLSearchParams[] = [];
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': (_, query) => {
    asked.push(query);
    return { json: listOf(query.get('search') ? [order(7)] : [order(1), order(2)]) };
  } } });
  await expect(card(page, 'WOW-0001')).toBeVisible();

  await page.getByLabel('Search', { exact: true }).fill('wow-0007');

  await expect(card(page, 'WOW-0007')).toBeVisible();
  await expect(card(page, 'WOW-0001')).toHaveCount(0);
  const last = asked[asked.length - 1];
  expect([last.get('search'), last.get('my_orders'), last.get('page')]).toEqual(['wow-0007', 'true', '1']);
  for (const name of ['Status', 'Ordered from', 'Ordered until']) {
    await expect(page.locator('label').filter({ hasText: name })).toBeVisible();
    await expect(page.getByLabel(name, { exact: true })).toBeEditable();
  }
});

test('orders that cannot be read are not an empty list', async ({ page }) => {
  let isBack = false;
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': () => (isBack ? { json: listOf([order(1)]) } : { status: 500, json: { detail: 'No' } }) } });

  await expect(page.getByRole('alert').filter({ hasText: "We couldn't load your orders." })).toBeVisible();
  await expect(page.getByText(/You haven't placed any orders yet|Browse Services|No orders match/)).toHaveCount(0);
  isBack = true;
  await page.getByRole('main').getByRole('button', { name: 'Try again' }).click();

  await expect(card(page, 'WOW-0001')).toBeVisible();
});

// ---------------------------------------------------------------------------------------------------- the gold of each one

test('a list says what was paid only while there is something to pay, and what went back', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const refund = { status: 'refunded', amount: 80_000, sent_at: null, expires_at: null, confirmed_at: '2026-12-27T10:00:00' };
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([
    order(1, { status: 'pending', gold_paid: 30_000 }), order(2, { status: 'cancelled', gold_paid: 0 }), order(3, { status: 'cancelled', gold_paid: 0, given_back: 80_000, refund }),
    order(4, { gold_paid: 60_000, given_back: 20_000 }), order(5, { status: 'in_progress', gold_paid: 0 }),  // an admin confirmed it without writing its gold down
  ]) } });
  const total = (number: string) => page.getByRole('row').filter({ hasText: number }).getByRole('cell').nth(4);

  await expect(total('WOW-0001')).toHaveText('80,000gPaid: 30,000g');
  await expect(total('WOW-0002')).toHaveText('80,000g');
  await expect(total('WOW-0003')).toHaveText('80,000gGiven back: 80,000g');
  await expect(total('WOW-0004')).toHaveText('80,000gGiven back: 20,000g');
  await expect(total('WOW-0005')).toHaveText('80,000g');
});

// ------------------------------------------------------------------------------------------------------------ the rewards

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`one card has the tier, what is left for the next one and the milestones with their balance, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await open(page, '/dashboard', { answers: MINE });

    await expect(rewards(page)).toContainText('1 more completed order to Silver');  // the sentence of /profile
    await expect(rewards(page)).toContainText('4 completed orders, worth 1,240,000g');
    await expect(rewards(page).getByText(/4 completed|4 of 5|5 completed orders needed/)).toHaveCount(1);
    await expect(rewards(page)).toContainText('Balance: 7,500g');
    await expect(page.getByRole('region', { name: 'Bring a friend' })).not.toContainText('7,500g');
    await expect(rewards(page)).toContainText('1/3 achieved');
    await expect(rewards(page)).toContainText('6 to go');
    await expect(page.getByRole('heading', { name: /tier|milestones/i })).toHaveCount(1);
    await rewards(page).getByRole('button', { name: 'View all tiers' }).click();
    await expect(rewards(page)).toContainText('5% off');
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('in the highest tier there is nothing left to count', async ({ page }) => {
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/tier': tier({ current_tier_display: 'Diamond', current_discount: 12, next_tier: null, next_tier_display: null, next_tier_orders_required: null, orders_left: null, orders_progress_pct: 100 }) } });

  await expect(rewards(page)).toContainText('You have the highest tier.');
  await expect(rewards(page)).not.toContainText('more completed order');
  await expect(rewards(page).getByRole('meter', { name: /next tier/i })).toHaveCount(0);
});

for (const [before, after, says] of [
  [0, 1, "Congratulations! You've reached Silver tier! You now get 3% off all orders."], [1, 0, null],
] as const) {
  test(`a tier that goes ${says ? 'up is said while the page is open, and once' : 'down is not said'}`, async ({ page }) => {
    const is = (n: number) => tier({ current_tier: TIERS[n][0], current_tier_display: TIERS[n][1], current_discount: TIERS[n][3] });
    let now: number = before;
    await page.clock.install();
    await open(page, '/dashboard', { answers: { ...MINE, '/customer/tier': () => ({ json: is(now) }) } });
    await expect(rewards(page)).toContainText(TIERS[before][3] ? '3% discount' : 'No discount yet');
    const said = page.getByText(/Congratulations|You've reached/);
    await expect(said).toHaveCount(0);  // the first time that it is read is not a change

    now = after;
    await page.clock.runFor(31_000);

    await expect(rewards(page)).toContainText(TIERS[after][3] ? '3% discount' : 'No discount yet');
    if (says) await expect(page.getByText(says)).toBeVisible();
    await expect(said).toHaveCount(says ? 1 : 0);
  });
}

test('a part of the rewards that cannot be read says so, and the other one is there', async ({ page }) => {
  let isBack = false;
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/tier': () => (isBack ? { json: tier() } : { status: 500, json: { detail: 'No' } }) } });
  await expect(rewards(page).getByRole('alert')).toContainText("We couldn't load your loyalty tier.");
  await expect(rewards(page)).toContainText('Step 1');

  isBack = true;
  await rewards(page).getByRole('button', { name: 'Try again' }).click();

  await expect(rewards(page)).toContainText('1 more completed order to Silver');
});

test('the changes of tier open in the card, and close', async ({ page }) => {
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/tier/history': (_, query) => ({ json: {
    items: [change(Number(query.get('page') ?? 1))], total_count: 21, page: Number(query.get('page') ?? 1), page_size: 20,
  } }) } });
  const button = rewards(page).getByRole('button', { name: 'Tier changes' });
  await expect(rewards(page).getByText('WOW-0001')).toHaveCount(0);

  await button.click();
  await expect(rewards(page).getByText('Promoted after completing order WOW-0001')).toBeVisible();
  await rewards(page).getByRole('button', { name: 'Next' }).click();
  await expect(rewards(page).getByText('Promoted after completing order WOW-0002')).toBeVisible();
  await expect(page).toHaveURL('/dashboard');

  await button.click();
  await expect(rewards(page).getByText('WOW-0002')).toHaveCount(0);
});

test('nobody who has never changed of tier reads an empty list', async ({ page }) => {
  await open(page, '/dashboard?section=tier-history', { answers: { ...MINE, '/customer/tier/history': { items: [], total_count: 0, page: 1, page_size: 20 } } });

  await expect(rewards(page)).toContainText('Your tier has not changed yet.');
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  for (const [what, path, says] of [
    ['a notice of a milestone', '/dashboard?section=milestones', 'Milestones'], ['the address of the history', '/dashboard/tier/history', 'Promoted after completing order WOW-0001'],
  ]) {
    test(`${what} shows it under the orders, however late they come, on ${size}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      let come = () => {};
      const orders = new Promise<void>((resolve) => { come = resolve; });
      await open(page, '/', { answers: MINE });
      await page.route((url) => url.port === '8000' && url.pathname === '/orders/', async (route) => {
        await orders;
        await route.fulfill({ json: listOf(Array.from({ length: 25 }, (_, n) => order(n + 1))) });
      });
      await page.goto(path);
      await expect(rewards(page)).toContainText('Milestones');
      come();
      await expect(card(page, 'WOW-0025')).toBeAttached();

      await isOnTheScreen(rewards(page).getByText(says).first());
    });
  }
}

test('whoever looks for something in their orders after a notice stays with them', async ({ page }) => {
  await open(page, '/dashboard?section=milestones', { answers: { ...MINE, 'GET /orders/': (_, query) => ({ json: listOf(query.get('status') ? [order(7)] : Array.from({ length: 25 }, (_, n) => order(n + 1))) }) } });
  await isOnTheScreen(rewards(page).getByRole('heading', { name: 'Milestones' }));

  await page.getByLabel('Status', { exact: true }).scrollIntoViewIfNeeded();
  await page.getByLabel('Status', { exact: true }).selectOption('Completed');

  await expect(card(page, 'WOW-0001')).toHaveCount(0);
  await page.waitForTimeout(500);  // time to go somewhere else
  await isOnTheScreen(card(page, 'WOW-0007').getByText('WOW-0007'));
});

test('a notice opens the milestones from My Orders too, also a second time', async ({ page }) => {
  const notice = { id: 'n-1', type: 'milestone_achieved', title: 'Milestone Achieved: Step 1', message: 'You did it', is_read: true, created_at: '2026-12-30T10:00:00', order_number: null, url: '/dashboard?section=milestones' };
  await open(page, '/dashboard', { answers: { ...MINE, '/notifications': { notifications: [notice], total: 1 }, 'GET /orders/': listOf(Array.from({ length: 25 }, (_, n) => order(n + 1))) } });
  await expect(card(page, 'WOW-0001')).toBeVisible();

  for (let times = 0; times < 2; times++) {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.getByRole('button', { name: 'Notifications' }).click();
    await page.getByRole('link', { name: 'Open', exact: true }).click();
    await isOnTheScreen(rewards(page).getByRole('heading', { name: 'Milestones' }));
  }
});

// ------------------------------------------------------------------------------------ what is there only if there is some

test('the favorites are there when there is one', async ({ page }) => {
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/favorites': [FAVOURITE] } });
  await expect(page.getByText('Quick Reorder (1)')).toBeVisible();

  await open(page, '/dashboard', { answers: MINE });
  await expect(rewards(page)).toContainText('Bronze');
  await expect(page.getByText(/Quick Reorder|Favorites/)).toHaveCount(0);
});

for (const [size, viewport] of Object.entries(SIZES)) {
  test(`the characters of a customer are in Settings, and a new one has no faction nor region that nobody said, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const { asked } = await open(page, '/settings', { answers: {
      'GET /customer/characters': [{ id: 'c-1', name: LONG, realm: 'Pozzodell’Eternità', region: 'eu', faction: 'horde', character_class: 'paladin', is_default: true }],
      'POST /customer/characters': { id: 'c-2' },
    } });
    const saved = page.getByRole('region', { name: 'Saved Characters' });
    await expect(saved).toContainText(LONG);

    await saved.getByRole('button', { name: '+ Add Character' }).click();
    for (const [label, says] of [['Region', 'Choose the region'], ['Faction', 'Choose the faction']]) {
      await expect(saved.getByLabel(label, { exact: true }).locator('option:checked')).toHaveText(says);
    }
    await saved.getByLabel('Character Name').fill('Árthás');
    await saved.getByLabel('Realm').fill('Draenor');
    await saved.getByRole('button', { name: 'Save Character' }).click();
    await expect(saved.getByLabel('Region', { exact: true })).toBeFocused();
    expect(asked.filter(({ method, path }) => method === 'POST' && path === '/customer/characters')).toEqual([]);

    await saved.getByLabel('Region', { exact: true }).selectOption('eu');
    await saved.getByLabel('Faction', { exact: true }).selectOption('alliance');
    await saved.getByRole('button', { name: 'Save Character' }).click();
    await expect.poll(() => asked.find(({ method, path }) => method === 'POST' && path === '/customer/characters')?.body).toMatchObject({ name: 'Árthás', region: 'eu', faction: 'alliance' });
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('Settings asks for nothing that is not used', async ({ page }) => {
  const { asked } = await open(page, '/settings', { user: { ...BUYER, email: 'zoe@example.com', battle_tag: null, email_order_updates: true }, answers: { 'PATCH /auth/me': {} } });

  await expect(page.getByText('Order Updates')).toBeVisible();
  await expect(page.getByText(/Marketing|Promotions/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect.poll(() => asked.find(({ method }) => method === 'PATCH')?.body).toEqual({ email: 'zoe@example.com', battle_tag: null, email_order_updates: true });
});

// ---------------------------------------------------------------------------------------------------------------- the bell

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`the bell brings the notices of before, and sends nobody to a page without them, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const all = Array.from({ length: 45 }, (_, n) => ({
      id: `n-${n}`, type: 'progress_update', title: `Notice ${n + 1}`, message: LONG, is_read: true, created_at: '2026-12-30T10:00:00', order_number: null, url: null,
    }));
    const { tells } = await open(page, '/', { answers: { '/notifications': (_, query) => ({ json: { notifications: all.slice(0, Number(query.get('page_size'))), total: all.length, unread_count: 0 } }) } });
    await page.getByRole('button', { name: 'Notifications' }).click();
    const more = page.getByRole('button', { name: 'Show more' });
    await expect(page.getByText(/^Notice \d+$/)).toHaveCount(10);
    const bell = page.getByRole('heading', { name: 'Notifications' }).locator('../..');
    await expect(bell.getByRole('link')).toHaveCount(0);

    await more.click();
    await expect(page.getByText(/^Notice \d+$/)).toHaveCount(30);
    await expect(page.getByText('Notice 1', { exact: true })).toBeAttached();

    // One that arrives does not take away the ones that they asked for
    all.unshift({ ...all[0], id: 'n-new', title: 'Notice 99' });
    await tells('notification', { notification_type: 'progress_update' });
    await expect(page.getByText('Notice 99')).toBeAttached();
    await expect(page.getByText(/^Notice \d+$/)).toHaveCount(30);
    await more.click();
    await expect(page.getByText(/^Notice \d+$/)).toHaveCount(46);
    await expect(more).toHaveCount(0);
  });
}

test('notices that cannot be read leave the ones that were there', async ({ page }) => {
  const all = Array.from({ length: 45 }, (_, n) => ({
    id: `n-${n}`, type: 'progress_update', title: `Notice ${n + 1}`, message: 'It goes on', is_read: true, created_at: '2026-12-30T10:00:00', order_number: null, url: null,
  }));
  let works: number[] = [];
  await open(page, '/', { answers: { '/notifications': (_, query) => {
    const size = Number(query.get('page_size'));
    return works.includes(size) ? { json: { notifications: all.slice(0, size), total: all.length, unread_count: 0 } } : { status: 500, json: { detail: 'No' } };
  } } });
  const notices = page.getByText(/^Notice \d+$/);

  await page.getByRole('button', { name: 'Notifications' }).click();
  await expect(page.getByText("We couldn't load your notifications.")).toBeVisible();
  await expect(page.getByText('No notifications yet')).toHaveCount(0);
  works = [10];
  await page.getByRole('button', { name: 'Try again', exact: true }).click();
  await expect(notices).toHaveCount(10);

  await page.getByRole('button', { name: 'Show more' }).click();
  const again = page.getByRole('button', { name: "We couldn't load more. Try again" });
  await expect(again).toBeVisible();
  await expect(notices).toHaveCount(10);

  works = [10, 30];
  await again.click();
  await expect(notices).toHaveCount(30);
  await expect(page.getByRole('button', { name: 'Show more' })).toBeVisible();
});
