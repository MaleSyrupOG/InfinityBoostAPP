import { expect, test, type Locator, type Page } from '@playwright/test';
import { BUYER, FAVOURITE, fitsTheScreen, isOnTheScreen, open, ORDER, sayWhere, SCREENS, SERVICE } from './shop';
import { CLASSES, inDays, RUN } from './raids-data';

/** The pages of a customer, and what they share with the panels of the boosters and of the advertisers: first what has to be done, each thing said once and
 *  with one name, and a window, a form, an empty list and a bar that are the same everywhere. The API is mocked. */

const PHONE = SCREENS['a phone'], LAPTOP = SCREENS['a laptop'];
const NO = (detail: string, status = 400) => () => ({ status, json: { detail } });
const AT = '2026-12-26T18:30:00', PATH = '/lookup?order=WOW-0100', LOOKUP = '/orders/lookup/WOW-0100';
const main = (page: Page) => page.getByRole('main');
const box = async (what: Locator) => (await what.boundingBox())!;
const y = async (what: Locator) => (await box(what)).y;
const step = (to_value: string, more: object = {}) => ({ id: to_value, order_id: ORDER.id, transition_type: 'status', from_value: null, to_value, actor_type: 'system', reason: null, created_at: AT, ...more });
const HISTORY = `/orders/${ORDER.id}/history`, HAS_REVIEW = `/customer/orders/${ORDER.id}/has-review`;
const lookup = (page: Page, more: object = {}, answers: object = {}, user: object = BUYER) => open(page, PATH, { user, answers: { [LOOKUP]: { ...ORDER, ...more }, [HISTORY]: [step('pending')], ...answers } });
const fact = (page: Page, name: string) => page.locator('dl > div').filter({ has: page.getByText(name, { exact: true }) }).locator('dd');
const PAID = { status: 'confirmed', gold_paid: 80_000 };
const DONE = { ...PAID, status: 'completed', completed_at: AT, booster_id: 'b-1', booster_names: ['Ana'] };
const refund = (status: string, amount = 80_000) => ({ status, amount, sent_at: AT, expires_at: inDays(1), confirmed_at: status === 'refunded' ? AT : null });

const order = (n: number, more: object = {}) => ({ ...ORDER, id: `order-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, ...DONE, booster_discord_username: 'Ana', given_back: 0, order_boosters: [], ...more });
const listOf = (orders: object[], total = orders.length) => ({ orders, total, page: 1, page_size: 10 });
const TIERS = [['bronze', 'Bronze', '#CD7F32'], ['silver', 'Silver', '#C0C0C0'], ['gold', 'Gold', '#FFD700']] as const;
const LOYALTY = {
  current_tier: 'silver', current_tier_display: 'Silver', current_color: '#C0C0C0', current_discount: 3, total_orders: 9, completed_orders: 5, orders_that_count: 5, total_gold_spent: 900_000, next_tier: 'gold',
  next_tier_display: 'Gold', next_tier_orders_required: 15, orders_left: 10, orders_progress_pct: 0,
  tier_benefits: TIERS.map(([tier, display_name, color], n) => ({ tier, display_name, color, min_completed_orders: n * 5, discount_percentage: n * 3, is_current: n === 1, is_next: n === 2 })),
};
const milestone = (n: number, more: object = {}) => ({ milestone: `m-${n}`, label: `Step ${n}`, icon: '🏅', order_threshold: n * 10, reward_type: 'bonus_gold', reward_value: 5000, description: null, is_achieved: false, achieved_at: null, orders_remaining: n * 10 - 5, ...more });
const change = (more: object = {}) => ({ id: 'c-1', old_tier: 'bronze', new_tier: 'silver', trigger: 'order_completion', triggered_by_name: null, reason: 'Promoted after completing order WOW-0001', created_at: AT, ...more });
const changes = (...items: object[]) => ({ items, total_count: items.length, page: 1, page_size: 20 });
const MINE = {
  '/customer/tier': LOYALTY, '/customer/milestones': { achievements: [], orders_that_count: 5, available_milestones: [milestone(1, { reward_type: 'badge', reward_value: 0 }), milestone(2)] },
  '/customer/loyalty-balance': { balance: 500, has_balance: true }, '/customer/tier/history': changes(change()), '/customer/favorites': [], 'GET /orders/': listOf([order(1)]),
};
const rewards = (page: Page) => page.getByRole('region', { name: 'Rewards' });

const BOOSTER = { ...BUYER, id: 'b-1', role: 'booster', roles: ['customer', 'booster'], said_specialties: ['raid'], wow_roles: [] };
const SELLER = { ...BUYER, id: 's-1', role: 'advertiser', roles: ['customer', 'advertiser'] };
const BOSS = { ...BUYER, id: 'a-1', role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const NOTHING_MEASURED = { total_completions: 0, average_rating: null, review_count: 0, avg_response_time_minutes: null, acceptance_rate: null };
const OF_BOOSTER = {
  '/orders/assigned': [], '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 }, '/orders/rolling/active': [], '/orders/queue': [], '/orders/recommended': [], '/raids/crew': [],
  'GET /orders/': listOf([]), '/orders/my-performance': NOTHING_MEASURED, '/orders/my-earnings': { pending_earnings: 0, on_its_way: 0, confirmed_earnings: 0, lifetime_earnings: 0 },
  '/booster-payments/my-payments': { pending: [], confirmed: [] }, '/booster-payments/my-history': { payments: [] as object[], total: 0, page: 1, page_size: 20 },
};
const ADVERTISER_TIER = {
  current_tier: 'bronze', current_tier_display: 'Bronze', current_color: '#CD7F32', current_rate_display: '15%', orders_30d: 0, completion_rate: null as number | null, next_tier: 'silver', next_tier_display: 'Silver',
  next_tier_orders_required: 10, next_tier_completion_required: 0.8, orders_progress_pct: 0, completion_progress_pct: 0,
  tier_benefits: TIERS.map(([tier, display_name, color], n) => ({ tier, display_name, color, commission_rate_display: `${15 + n * 5}%`, how_to_reach: '10 completed orders in 30 days', is_current: n === 0, is_next: n === 1 })),
};
const OF_ADVERTISER = {
  '/advertiser/earnings': { owes: 0, unpaid: 0, pay_back_to: null, current_rate: 0.15, to_hand_over: { gold: 0, orders: 0 }, commissions: { not_done: 0, waiting: 0, paid: 0 }, collects_in: [] },
  '/advertiser/orders': listOf([]), '/advertiser/tier': ADVERTISER_TIER, '/advertiser/tier/history': changes(),
};
const PERSON = { id: 'b-1', discord_username: 'Ana', discord_avatar: null, booster_bio: null, booster_specialties: [], total_completed: 0, average_rating: null, is_available: true, badges: [], trust_score: null, trust_breakdown: null };
const dispute = (n: number, more: object = {}) => ({
  id: `d-${n}`, order_id: `order-${n}`, order_number: `WOW-${String(n).padStart(4, '0')}`, service_name: 'Mythic+ 10', can_open: true, category: 'service_quality', subject: `Problem ${n}`, description: 'It ended late.',
  status: 'open', resolution_type: null, resolution_notes: null, refund_amount: null, refund_balance: null, discord_channel_id: null, created_at: AT, updated_at: AT, resolved_at: null, ...more,
});
const disputes = (...list: object[]) => ({ '/operations/disputes/my': { disputes: list, total: list.length, page: 1, page_size: 20 } });

// -------------------------------------------------------------------------------------------- nothing, and waiting (44)

const EMPTY: [string, object | null, object, string, RegExp | null, string | null][] = [
  // the page, whoever looks, the answers, its title, its next step and a box that would filter nothing
  ['/dashboard', BUYER, { 'GET /orders/': listOf([]) }, 'No Orders Yet', /^Browse Services$/, 'Search'],
  ['/disputes', BUYER, disputes(), 'No Disputes Yet', /^Open a Dispute$/, null],
  ['/advertiser/orders', SELLER, OF_ADVERTISER, 'No Orders Yet', /^Book Order$/, 'Status'],
  ['/booster/earnings', BOOSTER, OF_BOOSTER, 'No Payouts Yet', null, 'From'],
  ['/booster/performance', BOOSTER, OF_BOOSTER, 'No Figures Yet', /^See Available Orders$/, null],
  ['/booster/performance?tab=trends', BOOSTER, { ...OF_BOOSTER, '/orders/my-performance/trends': { data: [], comparison: {}, start_date: AT, end_date: AT, granularity: 'week' } }, 'No Figures Yet', /^See Available Orders$/, 'From'],
  ['/services', null, { '/games': [] }, 'No Games Yet', null, null],
  ['/', null, { '/customer/boosters': [] }, 'No Boosters Yet', null, null],
  ['/boosters/b-1', null, { '/customer/boosters/b-1': PERSON, '/customer/boosters/b-1/reviews': { reviews: [], total: 0, page: 1, page_size: 10 } }, 'No Reviews Yet', null, null],
];
for (const [path, user, answers, title, next, filter] of EMPTY) {
  test(`${path} with nothing has one title, its next step once and nothing to filter`, async ({ page }) => {
    await open(page, path, { user, answers: answers as Record<string, object> });

    await expect(main(page).getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(page.getByText(/Check back soon|at the moment|haven't|this filter|Get started/i)).toHaveCount(0);
    if (next) await expect(main(page).getByRole('link', { name: next }).or(main(page).getByRole('button', { name: next }))).toHaveCount(1);
    if (path !== '/') await expect(main(page).getByRole('link', { name: 'New Order' })).toHaveCount(0);
    if (filter) await expect(page.getByLabel(filter, { exact: true })).toHaveCount(0);
  });
}

const PAYOUT = { id: 'p-1', amount: 52_000, status: 'confirmed', admin_name: 'Carla', sent_at: AT, created_at: AT, confirmed_at: AT, expires_at: AT, payment_code: 'PAY-1' };
const BOOKED = { id: 'o-1', order_number: 'WOW-0001', status: 'completed', service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Draenor', customer_name: 'Leo', total_gold: 100_000, advertiser_cut: 15_000, commission_paid: 0, commission_state: 'waiting', commission_rate_display: '15%', created_at: AT, hand_over: null as object | null };
const found = (name: string, ...rows: object[]) => (_: unknown, asked: URLSearchParams) => {
  const isAsked = ['status', 'search'].some((one) => asked.get(one));
  return { json: { [name]: isAsked ? [] : rows, total: isAsked ? 0 : rows.length, page: 1, page_size: 20 } };
};
for (const [path, user, answers, there, filter, title] of [
  ['/dashboard', BUYER, { 'GET /orders/': found('orders', order(1)) }, 'WOW-0001', (page: Page) => page.getByLabel('Status', { exact: true }).selectOption('cancelled'), 'No Orders Match Your Filters'],
  ['/advertiser/orders', SELLER, { ...OF_ADVERTISER, '/advertiser/orders': found('orders', BOOKED) }, 'WOW-0001', (page: Page) => page.getByLabel('Status', { exact: true }).selectOption('cancelled'), 'No Orders Match Your Filters'],
  ['/booster/earnings', BOOSTER, { ...OF_BOOSTER, '/booster-payments/my-history': found('payments', PAYOUT) }, 'PAY-1', (page: Page) => page.getByPlaceholder(/PAY-/).last().fill('PAY-9'), 'No Payouts Match Your Filters'],
] as const) {
  test(`${path} says that it is the filter, and takes it off`, async ({ page }) => {
    await open(page, path, { user, answers: answers as Record<string, any> });
    await expect(main(page).getByText(there).first()).toBeVisible();

    await filter(page);
    await expect(main(page).getByRole('heading', { name: title })).toBeVisible();
    await expect(page.getByText(/None of your|No (Orders|Payouts) (Yet|Found)/)).toHaveCount(0);
    const says = await box(main(page).getByRole('heading', { name: title }));
    expect(await y(main(page).getByRole('button', { name: 'Clear Filters' })) - says.y - says.height).toBeGreaterThanOrEqual(16);
    await main(page).getByRole('button', { name: 'Clear Filters' }).click();

    await expect(main(page).getByText(there).first()).toBeVisible();
  });
}

test('the search of the payouts keeps the keyboard when it is emptied, and nothing says that there are none', async ({ page }) => {
  await open(page, '/booster/earnings', { user: BOOSTER, answers: { ...OF_BOOSTER, '/booster-payments/my-history': found('payments', PAYOUT) } });
  const search = page.getByLabel('Search by code');
  await search.fill('9');
  await expect(main(page).getByRole('heading', { name: 'No Payouts Match Your Filters' })).toBeVisible();
  await page.evaluate(() => new MutationObserver(() => {
    if (document.body.textContent!.includes('No Payouts Yet')) document.body.dataset.saidNone = 'true';
  }).observe(document.body, { childList: true, subtree: true, characterData: true }));

  await search.press('Backspace');

  await expect(main(page).getByText('PAY-1')).toBeVisible();
  await expect(search).toBeFocused();
  await expect(page.locator('body')).not.toHaveAttribute('data-said-none');
});

for (const [path, user, answers, held, says] of [
  ['/dashboard', BUYER, MINE, /:8000\/orders\/\?/, 'Loading your orders...'], ['/disputes', BUYER, {}, /:8000\/operations\/disputes\/my/, 'Loading your disputes...'],
  ['/advertiser/orders', SELLER, OF_ADVERTISER, /:8000\/advertiser\/orders/, 'Loading your orders...'],
] as const) {
  test(`${path} waits with the sign of the brand and its sentence`, async ({ page }) => {
    await open(page, '/terms', { user, answers: answers as Record<string, object> });
    await page.route(held, () => {});
    await page.goto(path);

    await expect(main(page).getByText(says, { exact: true })).toBeVisible();
    await expect(main(page).getByRole('img', { name: 'Loading' })).toBeVisible();
  });
}

for (const [path, held] of [['/booster/queue', /:8000\/orders\/(rolling|queue)/], ['/booster/orders', /:8000\/orders\/(assigned|my-completed|\?)/]] as const) {
  test(`the list of ${path} waits with grey rows, and not with the shape of a page`, async ({ page }) => {
    await page.setViewportSize(LAPTOP);
    await open(page, '/terms', { user: BOOSTER, answers: OF_BOOSTER });
    await page.route(held, () => {});
    await page.goto(path);

    const rows = main(page).getByRole('status', { name: 'Loading' }).locator('> *');
    await expect(rows).toHaveCount(3);
    const [first, last] = [await box(rows.first()), await box(rows.last())];
    expect([last.x, last.width, last.height]).toEqual([first.x, first.width, first.height]);
    await expect(main(page).getByText(/^Loading/)).toHaveCount(0);
  });
}

// ------------------------------------------------------------------------------------------ the windows of a customer (46)

const BALANCES = { '/marketing/affiliate/balance': { balance: 40_000, has_balance: true }, '/customer/loyalty-balance': { balance: 500, has_balance: true }, '/customer/discount-preview': { discount_percentage: 3, tier_display: 'Moon', color: '#C0C0C0', takes_code: true } };
const OPTION = { id: 'op-1', name: 'Key Level', option_type: 'select', choices: [{ value: '10', label: '+10', price_modifier: 1 }, { value: '12', label: '+12', price_modifier: 1.5 }], is_required: false, sort_order: 1, min_value: null, max_value: null, price_per_unit: null, boolean_price: null };
const CHARACTER = { id: 'c-1', name: 'Árthás', realm: 'Silvermoon', region: 'eu', faction: 'alliance', character_class: 'paladin', is_default: false };
const REVIEW = { id: 'r-1', order_id: ORDER.id, rating: 4, comment: 'On time', is_public: true, communication_rating: 5, speed_rating: null, skill_rating: null, would_recommend: true, created_at: AT, updated_at: null };

/** Each window: its page, the button that opens it, its name, something that is written in it and how that is read again. */
const WINDOWS: Record<string, { go: (page: Page) => Promise<unknown>; opener: (page: Page) => Locator; name: string; write: (it: Locator) => Promise<unknown>; isThere: (it: Locator) => Promise<unknown> }> = {
  'an order': {
    go: (page) => open(page, `/service/${SERVICE.id}`, { answers: { [`/services/${SERVICE.id}`]: { ...SERVICE, options: [OPTION] }, ...BALANCES, '/customer/characters': [CHARACTER] } }),
    opener: (page) => page.getByRole('button', { name: 'Order Now' }), name: 'Place Order',
    write: async (it) => { await it.getByLabel(/^Character Name/).fill('Thráll'); await sayWhere(it, { region: 'US', faction: 'Horde' }); await it.getByLabel(/^Additional Notes/).fill('In the evening'); await it.getByRole('checkbox', { name: /milestone balance/ }).check(); },
    isThere: async (it) => { await expect(it.getByLabel(/^Character Name/)).toHaveValue('Thráll'); for (const one of ['US', 'Horde']) await expect(it.getByRole('radio', { name: one, exact: true })).toBeChecked(); await expect(it.getByLabel(/^Additional Notes/)).toHaveValue('In the evening'); await expect(it.getByRole('checkbox', { name: /milestone balance/ })).toBeChecked(); },
  },
  'a new dispute': {
    go: (page) => open(page, '/disputes', { answers: { ...disputes(dispute(1)), 'GET /orders/': listOf([order(2)]) } }), opener: (page) => page.getByRole('button', { name: 'Open a Dispute' }), name: 'Open a Dispute',
    write: (it) => it.getByLabel('Subject').fill('It was late'), isThere: (it) => expect(it.getByLabel('Subject')).toHaveValue('It was late'),
  },
  'a dispute': {
    go: (page) => open(page, '/disputes', { answers: { ...disputes(dispute(1)), '/operations/disputes/d-1': { ...dispute(1), evidence: [], messages: [], resolution: null } } }), opener: (page) => page.getByRole('button', { name: 'Problem 1' }), name: 'Problem 1',
    write: async () => {}, isThere: (it) => expect(it).toContainText('It ended late.'),
  },
  'a review': {
    go: (page) => lookup(page, DONE, { [HAS_REVIEW]: { has_review: false } }), opener: (page) => page.getByRole('button', { name: 'Leave a Review' }), name: 'Leave a Review',
    write: async (it) => { await it.getByRole('group', { name: 'Overall Rating' }).getByRole('button', { name: '4 of 5 stars' }).click(); await it.getByRole('textbox').fill('Kind'); },
    isThere: async (it) => { await expect(it.getByRole('group', { name: 'Overall Rating' }).getByRole('button', { name: '4 of 5 stars' })).toHaveAttribute('aria-pressed', 'true'); await expect(it.getByRole('textbox')).toHaveValue('Kind'); },
  },
  'a review that is changed': {
    go: (page) => lookup(page, DONE, { [HAS_REVIEW]: { has_review: true }, [`/customer/orders/${ORDER.id}/review`]: REVIEW }), opener: (page) => page.getByRole('button', { name: 'Edit Review' }), name: 'Edit Your Review',
    write: (it) => it.getByRole('textbox').fill('Very kind'), isThere: async (it) => { await expect(it.getByRole('textbox')).toHaveValue('Very kind'); await expect(it.getByRole('group', { name: 'Communication' }).getByRole('button', { name: '5 of 5 stars' })).toHaveAttribute('aria-pressed', 'true'); },
  },
  'a favorite': {
    go: (page) => lookup(page), opener: (page) => page.getByRole('button', { name: 'Save as Favorite' }), name: 'Save as Favorite',
    write: (it) => it.getByLabel('Name').fill('My key'), isThere: (it) => expect(it.getByLabel('Name')).toHaveValue('My key'),
  },
};
for (const [what, { go, opener, name, write, isThere }] of Object.entries(WINDOWS)) {
  test(`the window of ${what} starts with its name and its close button, and what was written stays when it is closed`, async ({ page }) => {
    await page.setViewportSize(PHONE);
    await go(page);
    const it = page.getByRole('dialog', { name, exact: true }), close = it.getByRole('button', { name: 'Close', exact: true });

    await opener(page).click();
    await expect(close).toBeFocused();
    await isOnTheScreen(close);
    const top = await box(it);
    expect(await y(it.getByRole('heading', { name, exact: true }))).toBeLessThan(top.y + 40);
    await write(it);
    await isOnTheScreen(close);
    await page.keyboard.press('Escape');
    await expect(it).toHaveCount(0);
    await expect(opener(page)).toBeFocused();

    await opener(page).click();
    await isThere(it);
    await page.mouse.click(4, 4);  // outside of it
    await expect(it).toHaveCount(0);
  });

  test(`every box in the window of ${what} has a name, and every menu starts with "Choose"`, async ({ page }) => {
    await go(page);
    await opener(page).click();
    const it = page.getByRole('dialog', { name, exact: true });
    await expect(it).toBeVisible();

    for (const one of await it.locator('input:not([type=file]), select, textarea').all()) await expect(one).toHaveAccessibleName(/\S/);
    for (const menu of await it.locator('select').all()) {
      const first = await menu.locator('option').first().textContent();
      if (await menu.inputValue() === '') expect(first).toMatch(/^(Choose |New Character$)/);
    }
    await expect(it.getByText(/\(Optional\)|^Select /)).toHaveCount(0);
  });
}

for (const [what, path, name, doing] of [
  ['a review', '/customer/reviews', 'Submit Review', 'Sending...'], ['a favorite', '/customer/favorites', 'Save', 'Saving...'], ['a new dispute', '/operations/disputes', 'Submit Dispute', 'Opening...'],
] as const) {
  test(`${what} that is on its way is not sent twice if its window is closed meanwhile`, async ({ page }) => {
    const { go, opener, name: title, write } = WINDOWS[what], it = page.getByRole('dialog', { name: title, exact: true });
    await go(page);
    await page.route((url) => url.port === '8000' && url.pathname === path, () => {});  // nobody answers
    await opener(page).click();
    await write(it);
    if (what === 'a new dispute') {
      await it.getByLabel('Order').selectOption('order-2');
      await it.getByLabel('Category').selectOption('timing');
      await it.getByLabel('Description').fill('Two hours');
    }
    await it.getByRole('button', { name, exact: true }).click();
    await page.keyboard.press('Escape');

    await opener(page).click();

    await expect(it.getByRole('button', { name: doing })).toBeDisabled();
  });
}

test('an order that is opened from another one keeps what it was filled in with', async ({ page }) => {
  await open(page, `/service/${SERVICE.id}?favorite=fav-1`);
  const it = page.getByRole('dialog', { name: 'Place Order' });
  await expect(it.getByLabel(/^Character Name/)).toHaveValue('Árthás');
  await it.getByLabel(/^Realm/).fill('Draenor');
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(it.getByLabel(/^Character Name/)).toHaveValue('Árthás');
  await expect(it.getByLabel(/^Realm/)).toHaveValue('Draenor');
  await expect(it.getByTestId('reorder-banner')).toContainText('My weekly key');
});

test('the code that a customer wrote over the one of a link is still there when the window opens again', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('infinity_referral_code', 'PARTNER');
    localStorage.setItem('infinity_referral_expiry', String(Date.now() + 86_400_000));
  });
  await open(page, `/service/${SERVICE.id}`, { answers: { ...BALANCES, '/customer/referral/check': { kind: 'friend', message: 'It gives you 5,000g' } } });
  const code = page.getByRole('dialog', { name: 'Place Order' }).getByLabel(/code \(optional\)$/);
  for (const [was, written] of [['PARTNER', 'FRIEND26'], ['FRIEND26', '']]) {
    await page.getByRole('button', { name: 'Order Now' }).click();
    await expect(code).toHaveValue(was);
    await code.fill(written);
    await page.keyboard.press('Escape');
  }

  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(code).toHaveValue('');
});

test('what was written for a service is not in the window of another one', async ({ page }) => {
  const OTHER = { ...SERVICE, id: '00000000-0000-0000-0000-000000000098', name: 'Arena 2v2' }, name = page.getByRole('dialog', { name: 'Place Order' }).getByLabel(/^Character Name/);
  await open(page, `/service/${SERVICE.id}`, { answers: { '/services': [SERVICE, OTHER], '/services/all': [SERVICE, OTHER], [`/services/${OTHER.id}`]: OTHER, [`/services/${OTHER.id}/price`]: { total_gold: 80_000, full_price: 80_000, sale_name: null } } });
  const goTo = (path: string) => page.evaluate((path) => { history.pushState(null, '', path); dispatchEvent(new PopStateEvent('popstate')); }, path);
  await expect(page.getByRole('heading', { name: SERVICE.name, level: 1 })).toBeVisible();
  await goTo(`/service/${OTHER.id}`);
  await expect(page.getByRole('heading', { name: 'Arena 2v2', level: 1 })).toBeVisible();
  await page.getByRole('button', { name: 'Order Now' }).click();
  await name.fill('Thráll');
  await page.keyboard.press('Escape');

  await goTo(`/service/${SERVICE.id}`);  // it was read already, so the page does not wait for it
  await expect(page.getByRole('heading', { name: SERVICE.name, level: 1 })).toBeVisible();
  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(name).toHaveValue('');
});

test('what each one of something costs is said in the same words on the page of a service and in its window', async ({ page }) => {
  await open(page, `/service/${SERVICE.id}`, { answers: { [`/services/${SERVICE.id}`]: { ...SERVICE, options: [{ ...OPTION, name: 'Levels', option_type: 'number', choices: null, min_value: 1, max_value: 10, price_per_unit: 5000 }] } } });
  await expect(main(page).getByText('5,000g per unit')).toBeVisible();

  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(page.getByRole('dialog').getByText('5,000g per unit')).toBeVisible();
});

// -------------------------------------------------------------------------------------------------- one sum (47)

/** An admin gave the tier Silver another name (Moon, in BALANCES), and the name of the API has the one of before. */
const SEAT_PRICE = { seat: 80_000, full_seat: 80_000, item: 0, price: 80_000, loyalty_discount_gold: 2_400, loyalty_discount_display: 'Silver discount (3%)', affiliate_balance: 40_000, loyalty_balance: 500, affiliate_balance_used: 0, loyalty_balance_used: 0, to_pay: 77_600 };
const SUMS: [string, (page: Page) => Promise<Locator>, string][] = [
  ['the window of an order', async (page) => {
    await open(page, `/service/${SERVICE.id}`, { answers: { ...BALANCES, [`/services/${SERVICE.id}/price`]: { total_gold: 80_000, full_price: 90_000, sale_name: 'Winter Sale' } } });
    await page.getByRole('button', { name: 'Order Now' }).click();
    return page.getByRole('dialog');
  }, 'Service90,000g|Winter Sale−10,000g'],
  ['the form of a seat', async (page) => {
    await open(page, '/raids/12', { answers: { ...BALANCES, '/raids/12': RUN, '/raids/12/seat': { run: RUN, cannot_buy: null, seat: null }, '/config/classes': CLASSES,
      '/raids/12/seat/price': (choice) => ({ json: { ...SEAT_PRICE, ...(choice.use_affiliate_balance ? { affiliate_balance_used: 40_000, loyalty_balance_used: 500, to_pay: 37_100 } : {}) } }) } });
    await page.getByRole('button', { name: 'Buy a seat' }).click();
    return page.getByRole('form', { name: 'Buy a seat' });
  }, 'Seat80,000g'],
];
for (const [what, go, price] of SUMS) for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`${what} has a tick for each balance, and one sum right over its button, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const it = await go(page), button = it.getByRole('button', { name: /^Order for/ });
    await expect(button).toHaveText('Order for 77,600g');

    for (const balance of ['affiliate balance (40,000g)', 'milestone balance (500g)']) await it.getByRole('checkbox', { name: `Use my ${balance}` }).check();

    await expect(button).toHaveText('Order for 37,100g');
    const lines = (await it.getByRole('group', { name: 'Price' }).locator('dl > div').allTextContents()).join('|');
    expect(lines).toBe(`${price}|Moon discount (3%)−2,400g|Affiliate balance−40,000g|Milestone balance−500g|You pay37,100g`);
    const sum = await box(it.getByRole('group', { name: 'Price' }));
    expect(await y(button) - (sum.y + sum.height)).toBeLessThan(100);
    await expect(it.getByText('You pay', { exact: true })).toHaveCount(1);
    await expect(it.getByText(/Original price|Service price|Affiliate credit|Gold to pay|available$/)).toHaveCount(0);
    await expect(it.getByRole('switch')).toHaveCount(0);
  });
}

// ------------------------------------------------------------------------------------ what a customer fills in (48)

test('the form of a dispute says over its button what is missing, and what is required has a star', async ({ page }) => {
  await WINDOWS['a new dispute'].go(page);
  await page.getByRole('button', { name: 'Open a Dispute' }).click();
  const it = page.getByRole('dialog'), send = it.getByRole('button', { name: 'Submit Dispute' });

  await expect(it.getByText('Still missing: Order, Category, Subject, Description')).toBeVisible();
  await expect(send).toBeDisabled();
  for (const name of ['Order', 'Category', 'Subject', 'Description']) await expect(it.getByText(`${name} *`, { exact: true })).toBeVisible();
  await it.getByLabel('Order').selectOption('order-2');
  await it.getByLabel('Category').selectOption('timing');
  await it.getByLabel('Subject').fill('It was late');
  await expect(it.getByText('Still missing: Description')).toBeVisible();
  await it.getByLabel('Description').fill('Two hours');

  await expect(it.getByText('Still missing')).toHaveCount(0);
  await expect(send).toBeEnabled();
});

test('the region and the faction of a saved character are open, and nothing is chosen for them', async ({ page }) => {
  const { asked } = await open(page, '/settings', { answers: { 'GET /customer/characters': [], 'POST /customer/characters': CHARACTER, '/config/classes': CLASSES } });
  const saved = page.getByRole('region', { name: 'Saved Characters' }), posts = () => asked.filter(({ method, path }) => method === 'POST' && path === '/customer/characters');
  await saved.getByRole('button', { name: '+ Add Character' }).click();
  await expect(saved.locator('input[type=radio]:checked')).toHaveCount(0);
  await expect(saved.getByLabel('Class (optional)').locator('option').first()).toHaveText('Choose a class');

  await saved.getByLabel('Name').fill('Árthás');
  await saved.getByRole('button', { name: 'Save Character' }).click();
  await expect(saved.getByRole('alert')).toHaveText(['Realm is required', 'Region is required', 'Faction is required']);
  await expect(saved.getByLabel('Realm')).toBeFocused();
  expect(posts()).toEqual([]);

  await saved.getByLabel('Realm').fill('Silvermoon');
  await sayWhere(saved);
  await saved.getByRole('button', { name: 'Save Character' }).click();

  await expect(page.getByText('Character saved', { exact: true })).toBeVisible();
  expect(posts().map(({ body }) => body)).toEqual([expect.objectContaining({ name: 'Árthás', realm: 'Silvermoon', region: 'eu', faction: 'alliance' })]);
});

// --------------------------------------------------------------------------- the page of an order: first what has to be done (49)

const steps = (page: Page) => main(page).getByRole('list').filter({ hasText: 'Booster Assigned' });
const back = (page: Page) => page.getByRole('region', { name: 'Order refund' });
const SEAT = {
  run_number: 12, run_name: 'RUN-12', run_status: 'scheduled', raid: 'The Abyss', start_at: RUN.start_at, estimated_minutes: 150, cancel_until: RUN.cancel_until, sales_close_at: RUN.sales_close_at, seat: 'VIP', description: '', item: null, item_description: null,
  leader: 'Ana', leader_character: null, can_cancel: true, can_say_absent: false, is_absent: false, can_pay: true, hold: false, no_seat_left: null, returned: 0, return_why: '',
};
const OVER = { ...SEAT, run_status: 'completed', can_cancel: false, can_pay: false, bosses_killed: 6, bosses_total: 8, item_result: null as string | null, returned: 30_000, return_why: '2 of 8 bosses were left', can_review: true };

for (const [status, isFirst] of [['awaiting_confirmation', true], ['expired', true], ['pending', false]] as const) {
  for (const [what, more] of [['an order', { status: 'cancelled', gold_paid: 80_000 }], ['a seat', { ...DONE, seat: OVER }]] as const) {
    test(`the refund of ${what} that is ${status} is ${isFirst ? 'the first thing' : 'after how it goes'}`, async ({ page }) => {
      await lookup(page, { ...more, refund: refund(status) });
      await expect(back(page)).toBeVisible();

      const before = await y(page.getByRole('heading', { name: 'Order Details' })) > await y(back(page));
      expect(before).toBe(isFirst);
      if (what === 'a seat' && isFirst) expect(await y(page.getByRole('region', { name: 'Your seat' }))).toBeGreaterThan(await y(back(page)));
    });
  }
}

test('a payment that was not confirmed says it in the words of its notice', async ({ page }) => {
  await lookup(page, { payment_rejection_reason: 'Nobody traded that amount' });

  const said = page.getByRole('alert').filter({ hasText: 'Payment Not Confirmed' });
  await expect(said).toContainText('We could not confirm your payment: Nobody traded that amount');
  await expect(said).toContainText('Send it and press I Sent the Gold again.');
  await expect(page.getByText(/Rejected|not verified|resubmit|resolve the issue/)).toHaveCount(0);
});

for (const [who, user, more, says] of [
  ['its customer', BUYER, {}, 'You said that you sent the gold. An admin is checking it.'], ['an admin', BOSS, {}, 'The customer said that they sent the gold. An admin is checking it.'],
] as const) {
  test(`a payment that was sent says to ${who} who looks at it now`, async ({ page }) => {
    await lookup(page, { payment_submitted_at: AT, ...more }, {}, user);

    await expect(page.getByText(says)).toBeVisible();
    await expect(page.getByText(/Payment Submitted|Awaiting admin|Submitted:/)).toHaveCount(0);
  });
}

/** In each question: the button that opens it, the answer that leaves it and the one that goes on. */
const QUESTIONS: [string, (page: Page) => Promise<unknown>, string, string, string][] = [
  ['the payment', (page) => lookup(page), 'I Sent the Gold', 'Not Yet', 'Yes, I Sent It'],
  ['cancelling an order', (page) => lookup(page), 'Cancel this order', 'Keep It', 'Yes, Cancel Order'],
  ['cancelling a seat', (page) => lookup(page, { ...PAID, seat: SEAT }), 'Cancel seat', 'Keep It', 'Yes, cancel my seat'],
  ['the gold of an advertiser', (page) => lookup(page, { verification_code: undefined, customer_id: 'user-9', advertiser_id: SELLER.id, hand_over: {
    state: 'to_collect', is_cancelled: false, kept: 0, left: 68_000, customer: 'Leo', price: 80_000, keep: 12_000, commission: 12_000, rate_display: '15%', arrived: 0, code: 'PAY-1', is_late: false, only_customer_says: false, can_say_paid: false, owes: 0,
  } }, {}, SELLER), 'I Have the Gold', 'Not Yet', 'Yes'],
];
for (const [what, go, opens, leaves, goesOn] of QUESTIONS) {
  test(`in the question of ${what} the button that leaves is first, and the main one at its right`, async ({ page }) => {
    await go(page);
    await page.getByRole('button', { name: opens, exact: true }).click();
    const question = page.getByRole('alertdialog');

    const [no, yes] = [await box(question.getByRole('button', { name: leaves, exact: true })), await box(question.getByRole('button', { name: goesOn, exact: true }))];
    expect(yes.x).toBeGreaterThanOrEqual(no.x + no.width);
    expect(yes.y).toBe(no.y);
    await question.getByRole('button', { name: leaves, exact: true }).click();
    await expect(question).toHaveCount(0);
  });
}

for (const [what, more, says] of [
  ['nothing', {}, []],
  ['a part of it', { gold_paid: 30_000 }, ['An admin gives you your 30,000g back in the game.']],
  ['balance', { affiliate_balance_used: 40_000, loyalty_balance_used: 500 }, ['You have your 40,500g of balance again at once.', 'If you owe gold as an affiliate, your affiliate balance pays that first.']],
  ['gold that nobody has found yet', { payment_submitted_at: AT }, ['If you sent its gold already, an admin gives it back when it arrives.']],
  ['gold that their advertiser has', { payment_submitted_at: AT, collected_by: { name: 'Bruno', has: 80_000, can_say_paid: false } }, ['Bruno has your 80,000g. They hand it to an admin, who gives it back to you.']],
] as const) {
  test(`whoever cancels an order after they paid ${what} reads what happens to it`, async ({ page }) => {
    await lookup(page, more);
    await page.getByRole('button', { name: 'Cancel this order' }).click();

    await expect(page.getByRole('alertdialog').locator('p')).toHaveText(['This order ends, and it cannot be opened again.', ...says].join(' '));
  });
}

for (const [what, more, links] of [
  ['an order that is done', DONE, [['button', 'Reorder this service', '/service/'], ['link', 'Open a Dispute', '/disputes']]],
  ['one with a dispute', { ...DONE, open_dispute_id: 'd-1' }, [['button', 'Reorder this service', '/service/'], ['link', 'See the Dispute', '/disputes']]],
  ['a bundle that is on sale', { ...DONE, bundle_id: 'bundle-1', bundle_on_sale: true, service_name: '[BUNDLE] Weekly Pack' }, [['button', 'Reorder this bundle', '/bundle/bundle-1'], ['link', 'Open a Dispute', '/disputes']]],
  ['a bundle that is not sold any more', { ...DONE, bundle_id: 'bundle-1', bundle_on_sale: false, service_name: '[BUNDLE] Weekly Pack' }, [['link', 'Open a Dispute', '/disputes']]],
  ['one that is not paid', {}, []], ['one that was cancelled', { status: 'cancelled' }, []],
] as const) {
  test(`the page of ${what} ends with the links of its row in My Orders`, async ({ page }) => {
    const answers = { ...disputes(dispute(1)), '/operations/disputes/d-1': { ...dispute(1), evidence: [], messages: [], resolution: null } };
    await lookup(page, more, answers);
    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    const names = /^(Reorder this (service|bundle)|Open a Dispute|See the Dispute)$/;
    const there = main(page).getByRole('button', { name: names }).or(main(page).getByRole('link', { name: names }));
    await expect(there).toHaveCount(links.length);

    for (const [role, name, to] of links) {
      await main(page).getByRole(role, { name }).click();
      await expect(page).toHaveURL(new RegExp(to.replace(/\//g, '\\/')));
      await page.goBack();
      await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    }
  });
}

test('who does an order is not offered to order it again, nor a dispute', async ({ page }) => {
  await lookup(page, { ...DONE, customer_id: 'user-9' }, {}, BOOSTER);

  await expect(fact(page, 'Completed')).toBeVisible();
  await expect(main(page).getByText(/Reorder|Dispute/)).toHaveCount(0);
});

test('the time that a customer asked for is in the details of their order', async ({ page }) => {
  await lookup(page, { ...PAID, scheduled_for: '2027-01-03T20:00:00' });

  await expect(fact(page, 'Requested Time')).toHaveText(/^Jan [34], 2027, \d\d:\d\d\s[AP]M$/);
});

// ------------------------------------------------------------------------------------------- cancelled (50)

for (const [what, more] of [['an order', {}], ['a seat', { seat: { ...SEAT, can_cancel: false, can_pay: false } }]] as const) {
  test(`${what} that was cancelled has its badge at the top, and under it only when and why`, async ({ page }) => {
    await lookup(page, { ...more, status: 'cancelled', loyalty_balance_used: 500 }, { [HISTORY]: [step('pending'), step('cancelled', { reason: 'You asked us to' })] });

    await expect(main(page).getByText('Cancelled', { exact: true })).toBeVisible();
    await expect(main(page).getByText(/^On Dec 2\d, 2026, \d\d:\d\d\s[AP]M\. Reason: You asked us to$/)).toBeVisible();
    await expect(page.getByText(/Order Cancelled|This seat is cancelled/)).toHaveCount(0);
    await expect(fact(page, 'Milestone balance')).toHaveText('−500gBack in your account');
  });
}

for (const [who, user, milestone] of [['its customer', BUYER, '−500gBack in your account'], ['an admin', BOSS, '−500gGiven back']] as const) {
  test(`the balance of a cancelled order is said to ${who} without what is not true`, async ({ page }) => {
    await lookup(page, { status: 'cancelled', affiliate_balance_used: 40_000, loyalty_balance_used: 500 }, {}, user);

    await expect(fact(page, 'Milestone balance')).toHaveText(milestone);
    await expect(fact(page, 'Affiliate balance')).toHaveText('−40,000gGiven back');  // it can have paid what they owed
    // On a phone too, the amount is whole and under the ones of the other lines
    await page.setViewportSize({ width: 390, height: 900 });
    const edges = await Promise.all(['Milestone balance', 'Affiliate balance', 'Total'].map((name) => fact(page, name).evaluate((one) => {
      const gold = document.createRange();
      gold.selectNodeContents(document.createTreeWalker(one, NodeFilter.SHOW_TEXT).nextNode()!);
      return [gold.getClientRects().length, Math.round(gold.getBoundingClientRect().right)];
    })));
    expect(edges).toEqual(edges.map(() => [1, edges[2][1]]));
  });
}

/** What is read aloud when it changes, and is on the page before it does: one that comes with its text is not read. */
const markWhatIsReadAloud = (page: Page) => page.evaluate(() => document.querySelectorAll('[aria-live], [role=status]').forEach((one) => {
  if (getComputedStyle(one).display !== 'none') one.setAttribute('data-was-there', '');
}));
const isReadAloud = (says: Locator) => says.evaluate((one) => !!one.closest('[data-was-there]'));

for (const [what, more, cancels] of [
  ['an order', {}, async (page: Page) => { await page.getByRole('button', { name: 'Cancel this order' }).click(); await page.getByRole('button', { name: 'Yes, Cancel Order' }).click(); }],
  ['a seat', { ...PAID, seat: SEAT }, async (page: Page) => { await page.getByRole('button', { name: 'Cancel seat' }).click(); await page.getByRole('button', { name: 'Yes, cancel my seat' }).click(); }],
] as const) {
  test(`who hears the page is told that ${what} was cancelled while it was open`, async ({ page }) => {
    let isCancelled = false;
    const cancelled = { ...ORDER, ...more, ...('seat' in more && { seat: { ...SEAT, can_cancel: false } }), status: 'cancelled' }, cancel = () => { isCancelled = true; return { json: cancelled }; };
    await lookup(page, more, {
      [LOOKUP]: () => ({ json: isCancelled ? cancelled : { ...ORDER, ...more } }), [HISTORY]: () => ({ json: [step('pending'), ...(isCancelled ? [step('cancelled')] : [])] }),
      [`/orders/${ORDER.id}/cancel`]: cancel, '/raids/12/seat/cancel': cancel,
    });
    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    await markWhatIsReadAloud(page);

    await cancels(page);

    for (const says of [main(page).getByText('Cancelled', { exact: true }), main(page).getByText(/^On Dec 2\d, 2026/)]) {
      await expect(says).toBeVisible();
      expect(await isReadAloud(says)).toBe(true);
    }
  });
}

test('an admin reads that an old order was cancelled, although nobody wrote when', async ({ page }) => {
  await open(page, `/admin/orders/${ORDER.id}`, { user: BOSS, answers: { [`/orders/${ORDER.id}`]: { ...ORDER, status: 'cancelled', customer: BUYER, booster: null, service: SERVICE, order_boosters: [], gold_to_give: 0 }, [HISTORY]: [] } });

  await expect(main(page).locator('.card').filter({ has: page.getByRole('heading', { name: 'Progress', exact: true }) })).toContainText('Cancelled');
});

// ---------------------------------------------------------------------------------- gold that came back (51)

test('a list says once of each order that its gold goes back, or that it is back', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([
    order(1, { seat: OVER, refund: refund('awaiting_confirmation', 30_000) }), order(2, { seat: OVER, refund: refund('refunded', 30_000), given_back: 30_000 }),
    order(3, { seat: OVER, refund: null }),  // all of it was balance
    order(4, { status: 'cancelled', refund: refund('refunded'), given_back: 80_000 }), order(5, { status: 'cancelled', refund: refund('pending') }),
    order(6, { seat: { ...OVER, returned: 150_000 }, refund: refund('pending', 50_000), given_back: 100_000 }),  // a dispute gave more, later
  ]) } });
  const row = (n: number) => page.getByRole('row').filter({ hasText: `WOW-000${n}` });

  await expect(row(1)).toContainText('30,000g goes back to you');
  await expect(row(1)).toContainText('Awaiting Confirmation');
  await expect(row(1)).not.toContainText('Given back');
  for (const n of [2, 3]) {
    await expect(row(n)).toContainText('Given back: 30,000g');
    await expect(row(n)).not.toContainText(/goes back|Refunded/);
  }
  await expect(row(4)).toContainText('Given back: 80,000g');
  await expect(row(4)).toContainText('Refunded');
  await expect(row(5)).toContainText('80,000g goes back to you');
  await expect(row(6).getByText('50,000g goes back to you', { exact: true })).toBeVisible();
  await expect(row(6).getByText('Given back: 100,000g', { exact: true })).toBeVisible();
});

for (const [what, more, says] of [
  ['is to come', { refund: refund('pending', 30_000) }, 'This run is over: 6 of 8 bosses died. 30,000g goes back to you.'],
  ['is theirs again', { refund: refund('refunded', 30_000), given_back: 30_000 }, 'This run is over: 6 of 8 bosses died. You got 30,000g back.'],
  ['was balance', { refund: null }, 'This run is over: 6 of 8 bosses died. You got 30,000g back.'],
  ['is of an item', { refund: null, seat: { ...OVER, bosses_killed: 8, item_result: 'not_given', return_why: 'The item did not drop' } }, 'This run is over: 8 of 8 bosses died and your item did not drop. You got 30,000g back.'],
  ['was decided by a dispute', { refund: null, seat: { ...OVER, return_why: '2 of 8 bosses were left. A dispute decided it' } }, 'This run is over: 6 of 8 bosses died. You got 30,000g back. A dispute decided it.'],
] as const) {
  test(`the page of a seat says once the gold that ${what}`, async ({ page }) => {
    await lookup(page, { ...DONE, seat: OVER, ...more });
    const seat = page.getByRole('region', { name: 'Your seat' });

    await expect(seat.getByText(says, { exact: true })).toBeVisible();
    await expect(page.getByText(/bosses were left/)).toHaveCount(0);
    await expect(page.getByText(/You got/)).toHaveCount(says.includes('You got') ? 1 : 0);
    await expect(page.getByText(/Receipt confirmed/)).toHaveCount(0);
  });
}

test('the gold of a seat that had come twice is said when it is back, although the run gave nothing back', async ({ page }) => {
  await lookup(page, { ...DONE, seat: { ...OVER, bosses_killed: 8, returned: 0, return_why: '' }, refund: refund('refunded', 5_000), given_back: 5_000 });

  await expect(page.getByRole('region', { name: 'Your seat' })).toContainText('This run is over: 8 of 8 bosses died.');
  await expect(page.getByText(/^You got 5,000g back on /)).toBeVisible();
});

test('the page of a cancelled order says once that its gold is back, and when', async ({ page }) => {
  await lookup(page, { status: 'cancelled', gold_paid: 0, given_back: 80_000, refund: refund('refunded') });

  await expect(page.getByText(/^You got 80,000g back on Dec 2\d, 2026, \d\d:\d\d\s[AP]M\.$/)).toBeVisible();
  await expect(page.getByText(/Receipt confirmed|Given Back|Refunded/)).toHaveCount(0);
});

test('who hears the page is told that the gold is back once they say so', async ({ page }) => {
  await lookup(page, { status: 'cancelled', refund: refund('awaiting_confirmation') }, { [`/orders/${ORDER.id}/refund/confirm`]: refund('refunded') });
  await back(page).getByLabel(/^Refund Code/).fill('REF-1');
  await back(page).getByRole('checkbox').check();
  await markWhatIsReadAloud(page);

  await back(page).getByRole('button', { name: 'Confirm Refund' }).click();

  const says = page.getByText(/^You got 80,000g back on /);
  await expect(says).toBeVisible();
  expect(await isReadAloud(says)).toBe(true);
});

// ------------------------------------------------------------------------------------------ the steps of an order (52)

const PLAYING = { ...DONE, status: 'in_progress', completed_at: null, current_step: 'waiting' };
const FOLLOWED = [step('pending'), step('confirmed'), step('rolling'), step('waiting', { transition_type: 'step' })];
for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`the steps of an order are one list, each one with its hour on its line, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await lookup(page, PLAYING, { [HISTORY]: FOLLOWED });
    const all = steps(page).getByRole('listitem');
    await expect(all).toHaveCount(10);

    const places = await Promise.all((await all.all()).map(box));
    expect(new Set(places.map(({ x }) => Math.round(x))).size).toBe(1);
    for (let n = 1; n < places.length; n++) expect(places[n].y).toBeGreaterThanOrEqual(places[n - 1].y + places[n - 1].height);
    for (const time of await all.locator('time').all()) {
      expect(await time.evaluate((one) => parseFloat(getComputedStyle(one).fontSize))).toBeGreaterThanOrEqual(12);
      expect((await box(time)).height).toBeLessThan(20);  // in one line
    }
    await expect(all.first()).toContainText('Done');  // for who hears it: the dot has only a colour
    await expect(all.last()).not.toContainText('Done');
  });
}

test('an admin reads the steps with the names of the staff, and a customer with theirs', async ({ page }) => {
  const names = ['Pending', 'Confirmed', 'Rolling', 'Waiting to Start'], whole = { ...ORDER, ...PLAYING, customer: BUYER, booster: BOOSTER, service: SERVICE, order_boosters: [], gold_to_give: 0 };
  await open(page, `/admin/orders/${ORDER.id}`, { user: BOSS, answers: { [`/orders/${ORDER.id}`]: whole, [HISTORY]: FOLLOWED } });
  const progress = main(page).locator('.card').filter({ has: page.getByRole('heading', { name: 'Progress', exact: true }) });
  for (const [n, name] of names.entries()) await expect(progress.getByRole('listitem').nth(n)).toContainText(name);
  await expect(progress).not.toContainText(/Pending Payment|Payment Confirmed|Finding Booster|Booster Assigned/);

  await lookup(page, PLAYING, { [HISTORY]: FOLLOWED });
  for (const [n, name] of ['Pending Payment', 'Payment Confirmed', 'Finding Booster', 'Booster Assigned'].entries()) await expect(steps(page).getByRole('listitem').nth(n)).toContainText(name);
});

// ----------------------------------------------------------------------------------------- the disputes of a customer (53)

test('an order with a dispute leads to it, and the form does not offer it', async ({ page }) => {
  await open(page, '/dashboard', { answers: { ...MINE, ...disputes(dispute(1)), 'GET /orders/': listOf([order(1, { open_dispute_id: 'd-1' }), order(2)]), '/operations/disputes/d-1': { ...dispute(1), evidence: [], messages: [], resolution: null } } });
  const row = (n: number) => main(page).locator('tr, li').filter({ hasText: `WOW-000${n}` });
  await expect(row(2).getByRole('link', { name: 'Open a Dispute' })).toBeVisible();
  await expect(row(1).getByRole('link', { name: 'Open a Dispute' })).toHaveCount(0);

  await row(1).getByRole('link', { name: 'See the Dispute' }).click();
  await expect(page.getByRole('dialog', { name: 'Problem 1' })).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Open a Dispute' }).click();

  await expect(page.getByRole('dialog').getByLabel('Order').locator('option')).toHaveText(['Choose an order', /WOW-0002/]);

  await page.goto('/disputes?order=order-1');  // an older link
  await expect(page.getByRole('dialog').getByLabel('Order').locator('option')).toHaveCount(2);
  await expect(page.getByRole('dialog')).toContainText('Still missing: Order');
});

test('the category and the end of a dispute have their names, and its payment is the one of that day', async ({ page }) => {
  const ended = dispute(1, { status: 'resolved', resolution_type: 'partial_refund', refund_amount: 10_000, resolved_at: AT });
  await open(page, '/disputes', { answers: { ...disputes(ended), '/operations/disputes/d-1': {
    ...ended, evidence: [], messages: [], resolution: { type: 'partial_refund', notes: null, refund_amount: 10_000, refund_balance: null, resolved_at: AT }, context: { payment_status: { gold_paid: 50_000, total_gold: 50_000, is_paid: true } },
  } } });
  for (const says of ['Service Quality', 'Partial Refund: 10,000g']) await expect(main(page).getByText(says, { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Problem 1' }).click();
  const it = page.getByRole('dialog');
  for (const says of ['Service Quality', 'Partial Refund: 10,000g', 'Paid when it was opened: 50,000g of 50,000g']) await expect(it.getByText(says, { exact: true })).toBeVisible();
  await expect(it.getByText(/Payment Status|service quality|partial refund|support team/)).toHaveCount(0);
});

test('a new dispute promises only what is done', async ({ page }) => {
  await WINDOWS['a new dispute'].go(page);
  await page.getByRole('button', { name: 'Open a Dispute' }).click();

  await expect(page.getByRole('dialog')).toContainText('An admin reads it and answers you in its Discord ticket.');
  await expect(page.getByText(/24 hours/)).toHaveCount(0);
});

test('a customer with many disputes reads all of them', async ({ page }) => {
  await open(page, '/disputes', { answers: { '/operations/disputes/my': (_, asked) => {
    const at = Number(asked.get('page') ?? 1);
    return { json: { disputes: [dispute(at)], total: 21, page: at, page_size: 20 } };
  } } });
  await expect(main(page).getByText('Problem 1')).toBeVisible();

  await page.getByRole('button', { name: 'Next' }).click();

  await expect(main(page).getByText('Problem 2')).toBeVisible();
  await expect(page.getByText('Page 2 of 2, 21 disputes')).toBeVisible();
});

test('the next page of the disputes is read from its beginning', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/disputes', { answers: { '/operations/disputes/my': (_, asked) => {
    const at = Number(asked.get('page') ?? 1);
    return { json: { disputes: Array.from({ length: 20 }, (_one, n) => dispute(at * 100 + n)), total: 40, page: at, page_size: 20 } };
  } } });

  await page.getByRole('button', { name: 'Next' }).click();

  await expect(main(page).getByText('Problem 200')).toBeInViewport();
  await isOnTheScreen(page.getByRole('heading', { name: 'My Disputes' }));
});

test('a dispute that the API refuses says why in its form, with what was written', async ({ page }) => {
  await open(page, '/disputes', { answers: { ...disputes(dispute(1)), 'GET /orders/': listOf([order(2)]), 'POST /operations/disputes': NO('This order has a dispute already', 409) } });
  await page.getByRole('button', { name: 'Open a Dispute' }).click();
  const it = page.getByRole('dialog');
  await it.getByLabel('Order').selectOption('order-2');
  await it.getByLabel('Category').selectOption('timing');
  await it.getByLabel('Subject').fill('It was late');
  await it.getByLabel('Description').fill('Two hours');
  await it.getByRole('button', { name: 'Submit Dispute' }).click();

  await expect(it.getByRole('alert')).toHaveText('This order has a dispute already');
  await expect(page.getByText('This order has a dispute already')).toHaveCount(1);
  await expect(it.getByLabel('Description')).toHaveValue('Two hours');

  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Open a Dispute' }).click();
  await expect(it.getByLabel('Description')).toHaveValue('Two hours');
  await expect(it.getByRole('alert')).toHaveCount(0);
});

test('the hour of a dispute is not cut before its AM or PM', async ({ page }) => {
  await WINDOWS['a dispute'].go(page);
  await page.getByRole('button', { name: 'Problem 1' }).click();

  for (const name of ['Opened', 'Last Updated']) expect(await fact(page, name).textContent()).toMatch(/\d\d:\d\d\u00a0[AP]M$/);
});

// ------------------------------------------------------------------------------------------------- the reviews (54)

const stars = (it: Locator, name: string) => it.getByRole('group', { name, exact: true }).getByRole('button');
for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`each star says which one it is, if it is the one and where the keyboard is, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await WINDOWS['a review'].go(page);
    await page.getByRole('button', { name: 'Leave a Review' }).click();
    const it = page.getByRole('dialog');

    for (const name of ['Overall Rating', 'Communication', 'Speed', 'Skill']) {
      await expect(stars(it, name)).toHaveCount(5);
      for (const [n, star] of (await stars(it, name).all()).entries()) {
        await expect(star).toHaveAccessibleName(`${n + 1} of 5 stars`);
        await expect(star).toHaveAttribute('aria-pressed', 'false');
        const { width, height } = await box(star);
        expect(Math.min(width, height)).toBeGreaterThanOrEqual(size === 'a phone' ? 44 : 24);
      }
    }
    await stars(it, 'Overall Rating').nth(3).focus();
    await page.keyboard.press('Tab');
    const ring = await stars(it, 'Overall Rating').nth(4).evaluate((one) => getComputedStyle(one).outlineStyle + getComputedStyle(one).boxShadow);
    expect(ring).not.toBe('nonenone');
    await page.keyboard.press('Enter');
    await expect(stars(it, 'Overall Rating').nth(4)).toHaveAttribute('aria-pressed', 'true');
    expect(await it.evaluate((one) => one.scrollWidth - one.clientWidth)).toBe(0);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const [what, answers, opener, send, says, path] of [
  ['a new review', { [HAS_REVIEW]: { has_review: false } }, 'Leave a Review', 'Submit Review', 'Review sent', '/customer/reviews'],
  ['a review that is changed', { [HAS_REVIEW]: { has_review: true }, [`/customer/orders/${ORDER.id}/review`]: REVIEW }, 'Edit Review', 'Update Review', 'Review updated', '/customer/reviews/r-1'],
] as const) {
  test(`${what} that the API refuses says why under its form, and once it is taken it says so`, async ({ page }) => {
    let isTaken = false;
    await lookup(page, DONE, { ...answers, [path]: () => (isTaken ? { json: REVIEW } : { status: 400, json: { detail: 'A review can be changed for 30 days' } }) });
    await page.getByRole('button', { name: opener }).click();
    const it = page.getByRole('dialog');
    await stars(it, 'Overall Rating').nth(3).click();
    await it.getByRole('button', { name: send }).click();
    await expect(it.getByRole('alert')).toHaveText('A review can be changed for 30 days');

    isTaken = true;
    await it.getByRole('button', { name: send }).click();

    await expect(page.getByText(says, { exact: true })).toBeVisible();
    await expect(it).toHaveCount(0);
  });
}

test('a review whose comment is emptied has none, and the rest of it stays', async ({ page }) => {
  let review = REVIEW as object;
  const { asked } = await lookup(page, DONE, {
    [HAS_REVIEW]: { has_review: true }, [`/customer/orders/${ORDER.id}/review`]: () => ({ json: review }), 'PUT /customer/reviews/r-1': (body: object) => ({ json: (review = { ...review, ...body }) }),
  });
  await expect(main(page).getByText('On time', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Edit Review' }).click();
  const it = page.getByRole('dialog');
  await it.getByLabel(/Your Comment/).fill('');
  await it.getByRole('button', { name: 'Update Review' }).click();

  await expect(page.getByText('Review updated', { exact: true })).toBeVisible();
  expect(asked.find(({ method, path }) => method === 'PUT' && path === '/customer/reviews/r-1')?.body).toMatchObject({ comment: null, rating: 4 });
  await expect(main(page).getByText('Your Review')).toBeVisible();
  await expect(main(page).getByText('On time', { exact: true })).toHaveCount(0);
});

test('a review says which stars it needs, and what its button waits for', async ({ page }) => {
  await WINDOWS['a review'].go(page);
  await page.getByRole('button', { name: 'Leave a Review' }).click();
  const it = page.getByRole('dialog'), send = it.getByRole('button', { name: 'Submit Review' });
  await expect(it.getByText('Overall Rating *', { exact: true })).toBeVisible();
  for (const name of ['Communication', 'Speed', 'Skill']) await expect(it.getByText(`${name} (optional)`, { exact: true })).toBeVisible();

  await stars(it, 'Skill').nth(3).click();
  await expect(it.getByText('Still missing: Overall Rating')).toBeVisible();
  await expect(send).toBeDisabled();
  await expect(send).toHaveAccessibleDescription('Still missing: Overall Rating');

  await stars(it, 'Overall Rating').nth(3).click();
  await expect(it.getByText('Still missing')).toHaveCount(0);
  await expect(send).toBeEnabled();
});

test('a review that cannot be read says so, and is asked again', async ({ page }) => {
  let isBack = false;
  await lookup(page, DONE, { [HAS_REVIEW]: { has_review: true }, [`/customer/orders/${ORDER.id}/review`]: () => (isBack ? { json: REVIEW } : { status: 500, json: { detail: 'Down' } }) });
  const failed = page.getByRole('alert').filter({ hasText: "We couldn't load your review." });
  await expect(failed).toBeVisible({ timeout: 15_000 });

  isBack = true;
  await failed.getByRole('button', { name: 'Try again' }).click();

  await expect(page.getByRole('button', { name: 'Edit Review' })).toBeVisible();
});

// ------------------------------------------------------------------------------------------------------ the bell (55)

const notice = (n: number, more: object = {}) => ({ id: `n-${n}`, type: 'order_confirmed', title: `Notice ${n}`, message: `It says ${n}`, is_read: false, created_at: AT, order_number: null, url: null, ...more });
test('a press anywhere in a notice opens its page, and one without a page has no hand', async ({ page }) => {
  await page.setViewportSize(PHONE);
  const { asked } = await open(page, '/dashboard', { answers: { ...MINE, '/notifications': { notifications: [notice(1, { order_number: 'WOW-0100' }), notice(2)], total: 2 } } });
  await page.getByRole('button', { name: 'Notifications' }).click();
  const hand = (n: number) => page.getByText(`It says ${n}`).evaluate((one) => getComputedStyle(one).cursor);
  await expect(page.getByText('It says 1')).toBeVisible();
  expect([await hand(1), await hand(2)]).toEqual(['pointer', 'auto']);
  await expect(page.getByRole('button', { name: 'Mark All as Read' })).toBeVisible();
  for (const one of await page.getByRole('button', { name: 'Delete notification' }).all()) {
    const { width, height } = await box(one);
    expect(Math.min(width, height)).toBeGreaterThanOrEqual(44);
  }

  await page.getByText('It says 2').click();
  await expect(page.getByText('It says 2')).toBeVisible();  // nothing to open
  await page.getByText('It says 1').click();

  await expect(page).toHaveURL(PATH);
  await expect(page.getByText('It says 1')).toHaveCount(0);
  await expect.poll(() => asked.filter(({ path }) => path === '/notifications/n-1/read').length).toBe(1);
});

// ------------------------------------------------------------------------- what fails, what is saved and what is deleted (56)

const AFFILIATE = { enrolled: true, conversion_rate: 0, recent_earnings: [], referrals: [], affiliate: { id: 'a1', referral_code: 'PARTNER', custom_code: null, active_code: 'PARTNER', tier: 'bronze', total_referrals: 0, successful_referrals: 0, total_gold_generated: 0, total_earnings: 0, available_balance: 0, owes: 0, lifetime_payouts: 0, is_active: true, is_verified: false, referral_link: '?ref=PARTNER' } };
test('the code of an affiliate says why it was not taken, and when it was', async ({ page }) => {
  let isTaken = false;
  await open(page, '/affiliate', { answers: { '/marketing/affiliate/me': AFFILIATE, '/marketing/affiliate/tiers': { tiers: [] }, 'POST /marketing/affiliate/custom-code': () => (isTaken ? { json: {} } : { status: 422, json: { detail: 'A code has only letters and numbers' } }) } });
  await page.getByLabel('Your Own Code').fill('A-B');
  await page.getByRole('button', { name: 'Set Code' }).click();
  await expect(main(page).getByRole('alert')).toHaveText('A code has only letters and numbers');
  await expect(page.getByLabel('Your Own Code')).toHaveAccessibleDescription(/A code has only letters and numbers/);

  isTaken = true;
  await page.getByRole('button', { name: 'Set Code' }).click();
  await expect(page.getByText('Code saved', { exact: true })).toBeVisible();
});

for (const [what, path, name, says] of [
  ['a character', '/settings', 'Árthás-Silvermoon', 'Character deleted'], ['a favorite', '/dashboard', 'My weekly key', 'Favorite deleted'],
] as const) {
  test(`${what} is deleted once its name was read, and a refusal is said`, async ({ page }) => {
    const deletes = what === 'a character' ? '/customer/characters/c-1' : '/customer/favorites/fav-1';
    let isTaken = false;
    const { asked } = await open(page, path, { answers: { ...MINE, '/customer/characters': [CHARACTER], '/customer/favorites': [FAVOURITE], [`DELETE ${deletes}`]: () => (isTaken ? { json: {} } : { status: 409, json: { detail: 'It is in use' } }) } });
    const opener = main(page).getByRole('button', { name: /^Delete / });
    await expect(page.getByText('Remove', { exact: true })).toHaveCount(0);
    const question = page.getByRole('alertdialog');

    await opener.click();
    await expect(question).toContainText(name);
    await question.getByRole('button', { name: 'Cancel' }).click();
    expect(asked.filter(({ method }) => method === 'DELETE')).toEqual([]);

    await opener.click();
    await question.getByRole('button', { name: 'Delete', exact: true }).click();
    await expect(page.getByText('It is in use')).toBeVisible();
    isTaken = true;
    if (await question.count() === 0) await opener.click();
    await question.getByRole('button', { name: 'Delete', exact: true }).click();

    await expect(page.getByText(says, { exact: true })).toBeVisible();
    await expect(question).toHaveCount(0);
  });
}

test('the question before a delete fits, with a name of a hundred letters', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/favorites': [{ ...FAVOURITE, name: 'W'.repeat(100) }] } });
  await main(page).getByRole('button', { name: /^Delete / }).click();

  const question = page.getByRole('alertdialog');
  await expect(question).toContainText('WWW');
  expect(await question.evaluate((one) => one.scrollWidth - one.clientWidth)).toBe(0);
});

test('favorites that cannot be read are not left out without a word', async ({ page }) => {
  let isBack = false;
  await open(page, '/dashboard', { answers: { ...MINE, '/customer/favorites': () => (isBack ? { json: [FAVOURITE] } : { status: 500, json: { detail: 'Down' } }) } });
  const card = page.getByRole('region', { name: 'Favorites' });
  await expect(card.getByRole('alert')).toContainText("We couldn't load your favorites.", { timeout: 15_000 });

  isBack = true;
  await card.getByRole('button', { name: 'Try again' }).click();

  await expect(card).toContainText('My weekly key');
});

test('what is saved is said in the short form', async ({ page }) => {
  await open(page, '/settings', { answers: { 'PATCH /auth/me': {}, '/customer/characters': [CHARACTER], 'PUT /customer/characters/c-1': CHARACTER, 'PATCH /customer/characters/c-1': CHARACTER } });
  await page.getByRole('button', { name: 'Save Changes' }).click();
  await expect(page.getByText('Settings saved', { exact: true })).toBeVisible();
  await expect(page.getByText(/successfully/)).toHaveCount(0);

  await page.getByRole('button', { name: 'Edit Árthás' }).click();
  await page.getByLabel('Realm').fill('Draenor');
  await page.getByRole('button', { name: 'Save Character' }).click();
  await expect(page.getByText('Character saved', { exact: true })).toBeVisible();

  await lookup(page, {}, { [`/orders/${ORDER.id}/cancel`]: { ...ORDER, status: 'cancelled' } });
  await page.getByRole('button', { name: 'Cancel this order' }).click();
  await page.getByRole('button', { name: 'Yes, Cancel Order' }).click();
  await expect(page.getByText('Order cancelled', { exact: true })).toBeVisible();
});

test('settings that are not saved say why next to their button', async ({ page }) => {
  await open(page, '/settings', { answers: { 'PATCH /auth/me': NO('That is not a BattleTag', 422) } });
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(main(page).getByRole('alert')).toHaveText('That is not a BattleTag');
});

// ------------------------------------------------------------------------------------------------------- Settings (57)

test('Settings has the boxes of the app, and says only what is true', async ({ page }) => {
  await open(page, '/settings', { user: { ...BOOSTER, email: null, battle_tag: null, email_order_updates: true }, answers: { '/customer/characters': [] } });
  await expect(page.getByRole('heading', { name: 'Settings', level: 1 })).toBeVisible();

  await expect(page.getByText(BUYER.discord_username, { exact: true }).last()).toBeVisible();
  await expect(main(page).locator('input:disabled')).toHaveCount(0);  // their name in Discord is a text
  for (const name of ['Email (optional)', 'BattleTag (optional)']) {
    const it = page.getByRole('textbox', { name, exact: true });
    expect(await it.evaluate((one) => getComputedStyle(one).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)');
    await page.getByText(name, { exact: true }).click();
    await expect(it).toBeFocused();
  }
  await expect(page.getByRole('checkbox', { name: /Order Updates/ })).toBeChecked();
  await expect(main(page)).toContainText('The changes of your orders, by email');
  await expect(main(page)).toContainText('Leaders and admins see them when they build a team.');
  await expect(page.getByText(/Battle Tag|account-related|Choose which emails|helps match/)).toHaveCount(0);
});

for (const width of [360, 390]) {
  test(`each tick of Settings has its word inside its box, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await open(page, '/settings', { user: BOOSTER, answers: { '/customer/characters': [] } });
    const ticks = main(page).locator('label').filter({ has: page.getByRole('checkbox') });
    await expect(ticks.filter({ hasText: 'Achievements' })).toBeVisible();

    for (const tick of await ticks.all()) {
      const room = await tick.evaluate((one) => {
        const words = document.createRange();
        words.selectNodeContents(one.lastElementChild!);
        return one.getBoundingClientRect().right - words.getBoundingClientRect().right;
      });
      expect(room, (await tick.textContent())!).toBeGreaterThanOrEqual(12);
    }
  });
}

// -------------------------------------------------------------------------------------------- the list of My Orders (58)

for (const width of [1280, 1366]) {
  test(`a row of My Orders does not cut its date nor its buttons, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 768 });
    const seat = { ...OVER, start_at: '2027-01-09T19:00:00' };
    await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([
      order(1, { screenshot_count: 2, loyalty_discount_gold: 2_400 }), order(2, { seat, refund: refund('awaiting_confirmation', 1_250_000), total_gold: 2_500_000 }), order(3, { booster_discord_username: 'Ñandúàéîõü_with_a_long_name' }),
      order(4, { status: 'cancelled', refund: refund('awaiting_confirmation') }),
    ]) } });
    const row = (n: number) => page.getByRole('row').filter({ hasText: `WOW-000${n}` });
    await expect(row(1)).toContainText('−2,400g discount');

    for (const n of [1, 2, 3, 4]) expect((await box(row(n).getByText(/^Dec 2\d, /).first())).height, `the date of ${n}`).toBeLessThan(20);
    for (const name of ['Reorder this service', 'Open a Dispute', 'Screenshots (2)']) {
      expect((await box(row(1).getByRole('button', { name }).or(row(1).getByRole('link', { name })))).height, name).toBeLessThan(20);
    }
    expect(await page.locator('table').evaluate((one) => one.scrollWidth - one.parentElement!.clientWidth)).toBeLessThanOrEqual(0);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

for (const width of [390, 768, 1366]) {
  test(`what can be done with an order has one size in its row of My Orders, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([order(1, { screenshot_count: 2 }), order(2, { status: 'confirmed', seat: { ...OVER, can_cancel: true } })]) } });
    const actions = main(page).getByRole('link', { name: /^(View|Open a Dispute|Cancel seat)$/i }).or(main(page).getByRole('button', { name: /^(Reorder this service|Screenshots \(2\))$/ }));
    await expect(actions).toHaveCount(7);

    const sizes = await actions.evaluateAll((all) => all.map((one) => getComputedStyle(one).fontSize));
    expect(new Set(sizes).size, sizes.join(' ')).toBe(1);
    expect(parseFloat(sizes[0])).toBeGreaterThanOrEqual(12);
  });
}

test('My Orders shows ten orders to begin with, and more if somebody wants', async ({ page }) => {
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': (_, query) => ({ json: listOf(Array.from({ length: Number(query.get('page_size')) }, (_order, n) => order(n + 1)), 60) }) } });
  await expect(main(page).getByText('Page 1 of 6, 60 orders')).toBeVisible();
  await expect(main(page).locator('tbody tr')).toHaveCount(10);

  await page.getByLabel(/Show/).selectOption('25');

  await expect(main(page).locator('tbody tr')).toHaveCount(25);
});

test('on a phone the search has the whole line, and an order without a booster has no line for one', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([order(1), order(2, { status: 'cancelled', booster_discord_username: null }), order(3, { status: 'rolling', booster_discord_username: null })]) } });
  const card = (n: number) => main(page).locator('li').filter({ hasText: `WOW-000${n}` });
  await expect(card(1)).toContainText('BoosterAna');
  await expect(card(2)).not.toContainText('Booster');
  await expect(card(3)).toContainText('Not assigned yet');

  const [search, from, until] = await Promise.all(['Search', 'Ordered from', 'Ordered until'].map((name) => box(page.getByLabel(name, { exact: true }))));
  expect(search.width).toBeGreaterThan(from.width * 1.8);
  expect(from.y).toBe(until.y);
  await expect(page.getByLabel('Status', { exact: true }).locator('option')).toHaveText(['All Statuses', 'Pending Payment', 'Payment Confirmed', 'Finding Booster', 'In Progress', 'Completed', 'Cancelled']);
});

// ------------------------------------------------------------------------------------------ rewards, tiers and bars (59)

const look = (bar: Locator) => bar.evaluate((one) => {
  const { backgroundColor, height, borderTopLeftRadius } = getComputedStyle(one);
  return { backgroundColor, height, isRound: parseFloat(borderTopLeftRadius) > 2 };
});
test('every bar is the same: thin, round and with an empty part that is seen', async ({ page }) => {
  const seen: Record<string, object> = {};
  await open(page, '/dashboard', { answers: MINE });
  for (const name of ['Progress to the next tier', 'Progress to Step 1']) seen[name] = await look(page.getByRole('meter', { name }));
  await open(page, '/advertiser/tier/history', { user: SELLER, answers: OF_ADVERTISER });
  for (const name of ['Completed orders in 30 days', 'Completion rate']) seen[name] = await look(page.getByRole('meter', { name }));
  await lookup(page, { ...PAID, required_boosters: 4, filled_slots: 1, assembly_status: 'assembling' });
  seen.team = await look(page.getByRole('meter', { name: 'Confirmed boosters' }));

  const looks = new Set(Object.values(seen).map((one) => JSON.stringify(one)));
  expect(Object.keys(seen)).toHaveLength(5);
  expect([...looks]).toHaveLength(1);
  expect([...looks][0]).toContain('"height":"6px","isRound":true');
  await expect(page.locator('progress')).toHaveCount(0);
});

for (const [status, assembly_status, isThere] of [['confirmed', 'assembling', true], ['rolling', null, true], ['confirmed', 'ready', false], ['in_progress', 'in_progress', false], ['completed', 'completed', false]] as const) {
  test(`the bar of a team is ${isThere ? '' : 'not '}there while its order is ${status}${assembly_status ? ` and its team ${assembly_status}` : ''}`, async ({ page }) => {
    await lookup(page, { ...PAID, status, assembly_status, required_boosters: 4, filled_slots: 4, booster_names: ['Ana'] });

    await expect(page.getByRole('region', { name: 'Team', exact: true })).toContainText('4/4 boosters');
    await expect(page.getByRole('meter', { name: 'Confirmed boosters' })).toHaveCount(isThere ? 1 : 0);
  });
}

test('the rewards say which balance it is, what it is for and that Gold is a tier', async ({ page }) => {
  await open(page, '/dashboard', { answers: MINE });

  await expect(rewards(page)).toContainText('Milestone balance: 500g, for your next orders');
  await expect(rewards(page)).toContainText('10 more completed orders to the Gold tier');
  await expect(rewards(page)).toContainText('5,000g bonus');
  await expect(rewards(page)).not.toContainText('Recognition');
});

for (const [what, tier, says] of [
  ['nobody has ordered', {}, ['0 of 10', '— (80% needed)']], ['some were completed', { orders_30d: 3, completion_rate: 0.75, orders_progress_pct: 30, completion_progress_pct: 94 }, ['3 of 10', '75% (80% needed)']],
] as const) {
  test(`the tier of an advertiser says its goal once, when ${what}`, async ({ page }) => {
    await open(page, '/advertiser/tier/history', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/tier': { ...ADVERTISER_TIER, ...tier } } });
    const card = page.getByRole('region', { name: 'Your tier status' });

    await expect(card).toContainText('15% of the gold paid');
    for (const one of says) await expect(card.getByText(one, { exact: true })).toBeVisible();
    await expect(card.getByText('Completed orders in 30 days', { exact: true })).toBeVisible();
    await expect(card).toContainText('Next tier: Silver');
    await expect(card).not.toContainText(/10 completed orders in 30 days|0% \(80|Commission rate/);
  });
}

test('the goals of an advertiser are not broken word by word on a tablet', async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await open(page, '/advertiser/tier/history', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/tier': { ...ADVERTISER_TIER, orders_30d: 3, completion_rate: 0.75 } } });

  for (const says of ['3 of 10', '75% (80% needed)', 'Completed orders in 30 days']) expect((await box(page.getByText(says, { exact: true }))).height, says).toBeLessThan(24);
});

for (const [who, go] of [
  ['a customer', (page: Page, answers: object) => open(page, '/dashboard?section=tier-history', { answers: { ...MINE, '/customer/tier/history': answers } })],
  ['an advertiser', (page: Page, answers: object) => open(page, '/advertiser/tier/history', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/tier/history': answers } })],
] as const) {
  test(`the changes of the tier of ${who} say only why, and nothing in one line`, async ({ page }) => {
    await go(page, changes(change(), change({ id: 'c-2', old_tier: 'silver', new_tier: 'gold', trigger: 'admin_override', reason: null })));
    const list = main(page).getByRole('listitem').filter({ hasText: '→' });
    await expect(list).toHaveText([/^BronzeSilver?.*|Bronze→Silver/, /Silver→Gold/]);
    await expect(list.first()).toContainText('Promoted after completing order WOW-0001');
    await expect(page.getByText(/Order Completion|Admin Override|Scheduled/)).toHaveCount(0);

    await go(page, changes());
    await expect(main(page).getByText('Your tier has not changed yet', { exact: true })).toBeVisible();
    await expect(page.getByText(/advance|No tier changes/)).toHaveCount(0);
  });
}

test('the badge of a tier is news only when it is new', async ({ page }) => {
  await open(page, '/advertiser/tier/history', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/tier/history': changes(change()) } });
  await expect(main(page).getByText('Promoted after completing order WOW-0001')).toBeVisible();

  await expect(page.getByRole('status').filter({ hasText: /Bronze|Silver/ })).toHaveCount(0);
});

test('the list of a booster starts at the height of the order that is open next to it', async ({ page }) => {
  await page.setViewportSize(LAPTOP);
  await open(page, '/booster/orders', { user: BOOSTER, answers: { ...OF_BOOSTER, 'GET /orders/': (_: unknown, asked: URLSearchParams) => ({ json: listOf(asked.get('status') === 'confirmed' ? [TEAMED] : []) }), '/orders/o-7/team': TEAM } });
  await page.getByRole('button', { name: /WOW-0007/ }).click();
  await expect(page.getByRole('region', { name: 'Order WOW-0007' })).toBeVisible();

  const list = await y(main(page).locator('.card').filter({ has: page.getByRole('button', { name: /WOW-0007/ }) }).first());
  expect(Math.abs(list - await y(page.getByRole('region', { name: 'Order WOW-0007' })))).toBeLessThan(2);
});

// --------------------------------------------------------------------------------------- favorites and characters (61)

test('a favorite has one name, and says where it is and how often it was used', async ({ page }) => {
  await lookup(page, {}, { 'POST /customer/favorites': FAVOURITE });
  await page.getByRole('button', { name: 'Save as Favorite' }).click();
  const it = page.getByRole('dialog', { name: 'Save as Favorite' });
  await expect(it).toContainText('It is in My Orders, to order it again.');
  await expect(it).toContainText('Árthás-Argent Dawn (EU Alliance)');
  await it.getByLabel('Name').fill('My key');
  await it.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Favorite saved', { exact: true })).toBeVisible();

  await open(page, '/dashboard', { answers: { ...MINE, '/customer/favorites': [{ ...FAVOURITE, times_used: 3, last_used_at: '2026-12-29T12:00:00' }, { ...FAVOURITE, id: 'fav-2', name: 'New one', times_used: 0 }] } });
  const card = page.getByRole('region', { name: 'Favorites' });
  await expect(card).toContainText('Used 3 times, last on Dec 29, 2026');
  await expect(card.getByText('Never used', { exact: true })).toBeVisible();
  await expect(card.getByText('Árthás-Argent Dawn (EU Alliance)')).toHaveCount(2);
  await expect(page.getByText(/Quick Reorder|Template|configuration|Used \dx|@/)).toHaveCount(0);
});

test('a character is written in one way, with its faction in words', async ({ page }) => {
  const WHOLE = 'Árthás-Silvermoon (EU Alliance)', characters = { '/customer/characters': [CHARACTER], '/config/classes': CLASSES };
  await open(page, '/settings', { answers: characters });
  await expect(page.getByRole('region', { name: 'Saved Characters' })).toContainText(WHOLE);

  await open(page, `/service/${SERVICE.id}`, { answers: characters });
  await page.getByRole('button', { name: 'Order Now' }).click();
  await expect(page.getByLabel('Saved Character').locator('option')).toHaveText(['New Character', WHOLE]);

  await open(page, '/raids/12', { answers: { ...characters, '/raids/12': RUN, '/raids/12/seat': { run: RUN, cannot_buy: null, seat: null }, '/raids/12/seat/price': SEAT_PRICE } });
  await page.getByRole('button', { name: 'Buy a seat' }).click();
  await expect(page.getByLabel('One of your characters').locator('option')).toHaveText(['Write another one', WHOLE]);
});

// --------------------------------------------------------------------------------------------------- fingers (65)

const TEAMED = { ...ORDER, id: 'o-7', order_number: 'WOW-0007', ...PAID, required_boosters: 5, assembly_status: 'assembling', booster_id: 'b-1', my_payout: 10_000, order_boosters: [] };
const TEAM = { leader: true, manager: true, admin: false, required: 5, status: 'assembling', deadline: null, free: null, candidates: [], members: [
  { id: 'm-1', booster_id: 'b-1', name: 'Bruna', role: 'lead', plays: 'tank', status: 'accepted', mine: true, delivery: null, problem: null }, { id: 'm-2', booster_id: 'b-2', name: 'Cid', role: 'member', plays: 'rdps', status: 'invited', mine: false, delivery: 'sent', problem: null },
] };
const FINGERS: [string, (page: Page) => Promise<unknown>, (string | RegExp)[]][] = [
  ['the filters of the shop', (page) => open(page, '/services?search=key&price_min=1&price_max=900000', { user: null }), ['Clear search filter', 'Clear price filter', 'Clear All']],
  ['the page of an order', (page) => lookup(page), ['Save as Favorite']],
  ['a review', (page) => WINDOWS['a review that is changed'].go(page), ['Edit Review']],
  ['a row of My Orders', (page) => open(page, '/dashboard', { answers: { ...MINE, 'GET /orders/': listOf([order(1, { screenshot_count: 2 })]) } }), ['View', 'Reorder this service', 'Open a Dispute', 'Screenshots (2)']],
  ['the orders of an advertiser', (page) => open(page, '/advertiser/orders', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/orders': listOf([
    { ...BOOKED, hand_over: { state: 'to_hand_over', is_cancelled: false, kept: 0, left: 85_000 } }, { ...BOOKED, id: 'o-2', order_number: 'WOW-0002', hand_over: { state: 'to_collect', is_cancelled: false, kept: 0, left: 1 } },
  ]) } }), ['Hand Over 85,000g', 'You collect it']],
  ['a payout of a booster', async (page) => { await open(page, '/booster/earnings', { user: BOOSTER, answers: { ...OF_BOOSTER, '/booster-payments/my-payments': { pending: [{ ...PAYOUT, status: 'awaiting_confirmation', payment_code: null }], confirmed: [] } } }); await page.getByRole('button', { name: /Wrong/ }).click(); }, ['Cancel', 'Send']],
  ['the team of a booster', async (page) => { await open(page, '/booster/orders', { user: BOOSTER, answers: { ...OF_BOOSTER, 'GET /orders/': (_: unknown, asked: URLSearchParams) => ({ json: listOf(asked.get('status') === 'confirmed' ? [TEAMED] : []) }), '/orders/o-7/team': TEAM } }); await page.getByRole('button', { name: /WOW-0007/ }).click(); }, ['Withdraw']],
  ['the dates of a booster', (page) => open(page, '/booster/performance?tab=trends', { user: BOOSTER, answers: { ...OF_BOOSTER, '/orders/my-performance': { ...NOTHING_MEASURED, total_completions: 4 }, '/orders/my-performance/trends': { data: [], comparison: {}, start_date: AT, end_date: AT, granularity: 'week' } } }), ['Last 4 Weeks', 'Year to Date', 'Weekly', 'Monthly']],
  ['the question of what they boost', (page) => open(page, '/booster/queue', { user: { ...BOOSTER, said_specialties: null }, answers: OF_BOOSTER }), ['I would rather not say it']],
];
for (const [what, go, names] of FINGERS) {
  test(`there is room for a finger on a phone in ${what}`, async ({ page }) => {
    await page.setViewportSize(PHONE);
    await go(page);

    for (const name of names) {
      const it = main(page).getByRole('button', { name, exact: true }).or(main(page).getByRole('link', { name, exact: true })).first();
      await expect(it).toBeVisible();
      expect(Math.round((await box(it)).height), String(name)).toBeGreaterThanOrEqual(44);
    }
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('the gold that an advertiser has to hand over is a button of the card, and opens its order', async ({ page }) => {
  await page.setViewportSize(PHONE);
  await open(page, '/advertiser/orders', { user: SELLER, answers: { ...OF_ADVERTISER, '/advertiser/orders': listOf([{ ...BOOKED, order_number: 'WOW-0100', hand_over: { state: 'to_hand_over', is_cancelled: false, kept: 0, left: 85_000 } }]) } });
  const it = page.getByRole('link', { name: 'Hand Over 85,000g' });
  expect(await it.evaluate((one) => [getComputedStyle(one).backgroundColor, parseFloat(getComputedStyle(one).fontSize) >= 14])).toEqual(['rgb(255, 209, 0)', true]);

  await it.click();
  await expect(page).toHaveURL(PATH);
});
