import { expect, test, type Locator, type Page } from '@playwright/test';
import { BUNDLE, BUYER, fitsTheScreen, open, SERVICE } from './shop';
import { inDays, RAID, RUN } from './raids-data';

/** The website for whoever looks before they order: a load that failed is not an empty list, the shop shows what it sells in the region, a price is the
 *  one that they pay, and each thing has one name and one look. The API is mocked. */

const NO = () => ({ status: 503, json: { detail: 'No' } });
const GAME = { id: 'game-1', name: 'World of Warcraft', slug: 'wow', subtitle: 'Midnight', is_active: true, sort_order: 1, service_count: 1, image_url: null };
const PVP = { ...SERVICE, id: '00000000-0000-4000-8000-000000000001', name: 'Arena 2v2', category: 'PVP', price_kr: 0 };
const KEY = { ...SERVICE, price_kr: 0 };
const ABYSS = { ...RAID, game_id: 'game-1' };
const FORGE = { ...ABYSS, id: '00000000-0000-4000-8000-000000000092', name: 'Heroic Manaforge' };
const SOLD = [KEY, PVP, ABYSS, FORGE];
const NAMES = { MYTHIC_PLUS: 'Mythic+', RAID: 'Raids', PVP: 'PvP', LEVELING: 'Leveling', ACHIEVEMENT: 'Achievements' };
const regionOf = (asked: URLSearchParams) => asked.get('region') ?? 'eu';
/** As the API: each category counts what the region sells, and a bundle has the price of the region. */
const SHOP = {
  '/games': [GAME], '/marketing/flash-sales': { flash_sales: [] as object[] }, '/raids': [RUN],
  '/services': (_: unknown, asked: URLSearchParams) => ({ json: SOLD.filter(({ category, name }) => (!asked.get('category') || category === asked.get('category')) && name.toLowerCase().includes((asked.get('search') ?? '').toLowerCase())) }),
  '/services/categories': (_: unknown, asked: URLSearchParams) => ({ json: Object.entries(NAMES).map(([slug, name]) => ({
    slug, name, icon: '🔑', service_count: SOLD.filter((one) => one.category === slug && (one as any)[`price_${regionOf(asked)}`] > 0).length,
  })) }),
  '/marketing/bundles': (_: unknown, asked: URLSearchParams) => ({ json: { bundles: [{ ...BUNDLE, price: regionOf(asked) === 'kr' ? 0 : 80000 }] } }),
  [`/services/${ABYSS.id}`]: ABYSS,
};
const SILVER = { '/customer/discount-preview': { discount_percentage: 3, tier_display: 'Silver', color: '#C0C0C0' } };
const main = (page: Page) => page.getByRole('main');
const tabs = (page: Page) => page.getByRole('tab');
const moment = (page: Page, value: string) => page.evaluate((at) => new Date(`${at}Z`).toLocaleString('en-US', {
  weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
}), value);
const touches = async (one: Locator, other: Locator) => {
  const [a, b] = [(await one.boundingBox())!, (await other.boundingBox())!];
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
};

// ------------------------------------------------------------------------------------------------ a failed load

const BOOSTER = { ...BUYER, id: 'b-1', role: 'booster', roles: ['customer', 'booster'], said_specialties: ['raid'] };
const SELLER = { ...BUYER, id: 's-1', role: 'advertiser', roles: ['customer', 'advertiser'] };
const PERSON = { id: 'b-1', discord_username: 'Ana', discord_avatar: null, booster_bio: null, booster_specialties: ['raid'], total_completed: 42, average_rating: 4.5, is_available: true, badges: [], trust_score: 80, trust_breakdown: null };
const EARNS = { owes: 0, unpaid: 0, pay_back_to: null, current_rate: 0.15, to_hand_over: { gold: 0, orders: 0 }, commissions: { not_done: 0, waiting: 0, paid: 0 }, collects_in: [] };
const PLAYS = { id: 'o-7', order_number: 'WOW-0007', status: 'in_progress', required_boosters: 1, booster_id: 'b-1', order_boosters: [], total_gold: 80000, my_payout: 52000, service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Draenor', region: 'eu', faction: 'alliance', notes: null, created_at: '2026-12-26T18:30:00' };
const ofBooster = (order?: object) => ({
  '/orders/assigned': [], '/orders/my-completed': { jobs: [], total: 0, page: 1, page_size: 10 }, '/orders/rolling/active': [], '/orders/queue': [], '/orders/recommended': [], '/raids/crew': [], '/booster/raids': [],
  'GET /orders/': (_: unknown, asked: URLSearchParams) => ({ json: { orders: order && asked.get('status') === (order as { status: string }).status ? [order] : [], total: 1, page: 1, page_size: 20 } }),
});
const opens = (number: string) => (page: Page) => page.getByRole('button', { name: new RegExp(number) }).click();

const FAILS: [string, object | null, Record<string, any>, string, ((page: Page) => Promise<unknown>)?][] = [
  ['/services', null, { ...SHOP, '/games': NO }, 'the games'],
  ['/services', null, { ...SHOP, '/services': NO }, 'the services'],
  ['/services?category=bundles', null, { ...SHOP, '/marketing/bundles': NO }, 'the bundles'],
  ['/', null, { '/customer/boosters': NO }, 'the boosters'],
  ['/boosters/b-1', null, { '/customer/boosters/b-1': PERSON, '/customer/boosters/b-1/reviews': NO }, 'the reviews'],
  ['/disputes', BUYER, { '/operations/disputes/my': NO }, 'your disputes'],
  ['/settings', BUYER, { '/customer/characters': NO }, 'your characters'],
  ['/advertiser/earnings', SELLER, { '/advertiser/earnings': EARNS, '/advertiser-payments/my-payments': NO }, 'your payouts'],
  ['/advertiser/create', SELLER, { '/advertiser/earnings': EARNS, '/services': NO }, 'the services'],
  ['/advertiser/tier/history', SELLER, { '/advertiser/earnings': EARNS, '/advertiser/tier/history': NO }, 'the changes of your tier'],
  ['/advertiser/tier/history', SELLER, { '/advertiser/earnings': EARNS, '/advertiser/tier': NO }, 'your tier'],
  ['/booster/performance', BOOSTER, { '/orders/my-performance': NO }, 'your performance'],
  ['/booster/performance?tab=trends', BOOSTER, { '/orders/my-performance/trends': NO }, 'your performance'],
  ['/booster/orders', BOOSTER, { ...ofBooster(PLAYS), '/orders/o-7/tracking': NO }, 'the progress of this order', opens('WOW-0007')],
  ['/booster/orders', BOOSTER, { ...ofBooster({ ...PLAYS, required_boosters: 5 }), '/orders/o-7/team': NO }, 'the team', opens('WOW-0007')],
  ['/booster/queue', BOOSTER, { ...ofBooster(), '/orders/rolling/active': [{ ...PLAYS, status: 'rolling', booster_id: null, roll_ends_at: inDays(1), roll_count: 0 }], '/orders/o-7/rolls': NO }, 'the rolls', opens('WOW-0007')],
];
for (const [path, user, answers, what, go] of FAILS) {
  test(`${path} says that ${what} did not load, and not that there is nothing`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await open(page, path, { user, answers });
    await go?.(page);

    const failed = page.getByRole('alert').filter({ hasText: `We couldn't load ${what}.` });
    await expect(failed).toBeVisible({ timeout: 20_000 });
    await expect(failed.getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(page.getByText(/^No (services|games|bundles|boosters|reviews|saved|trend|tier|one)|No (Disputes|Payouts|Performance|Bundles|Services)|Check back soon|Failed to load|unavailable|Refresh team/i)).toHaveCount(0);
  });
}

test('the list of an advertiser that was read stays when only its refresh fails', async ({ page }) => {
  let isDown = false;
  const order = { id: 'o-1', order_number: 'WOW-0001', status: 'completed', service_name: 'Mythic+ 10', character_name: 'Árthás', character_realm: 'Draenor', customer_name: 'Zoë', total_gold: 80000, advertiser_cut: 12000, commission_paid: 0, commission_state: 'waiting', commission_rate_display: '15%', created_at: '2026-12-26T18:30:00' };
  const { asked } = await open(page, '/advertiser/orders', { user: SELLER, answers: {
    '/advertiser/earnings': EARNS, '/advertiser/orders': () => (isDown ? NO() : { json: { orders: [order], total: 1, page: 1, page_size: 25 } }),
  } });
  await expect(main(page).getByText('WOW-0001')).toBeVisible();
  const reads = () => asked.filter(({ path }) => path === '/advertiser/orders').length, menu = page.getByRole('navigation');
  await menu.getByRole('link', { name: 'Tier Progress' }).first().click();
  await expect(page.getByRole('heading', { level: 1, name: 'Tier Progress' })).toBeVisible();

  isDown = true;
  const before = reads();
  await menu.getByRole('link', { name: 'My Orders' }).first().click();  // it is read again, over what was read before

  await expect.poll(reads, { timeout: 15_000 }).toBe(before + 2);  // and once more, before it says that it failed
  await page.waitForTimeout(300);
  await expect(main(page).getByText('WOW-0001')).toBeVisible();
  await expect(page.getByText("We couldn't load your orders.")).toHaveCount(0);
});

test('the bar of an advertiser is grey while their tier loads, and is not there if it fails, also while it is asked for again', async ({ page }) => {
  await page.clock.install();
  await open(page, '/advertiser/orders', { user: SELLER, answers: { '/advertiser/earnings': EARNS, '/advertiser/orders': { orders: [], total: 0, page: 1, page_size: 25 } } });
  let asks = 0, fail = () => {};
  const isHeld = new Promise<void>((done) => { fail = done; });
  // The third one is the one of half a minute later, after the one that failed and its second try
  await page.route(/:8000\/advertiser\/tier(\?|$)/, async (route) => { asks += 1; if (asks === 1) await isHeld; if (asks !== 3) await route.fulfill(NO()); });
  await page.reload();
  const bar = page.getByRole('region', { name: 'Your commission', exact: true });
  await expect(bar).toHaveCount(1);
  await expect(bar.locator('.animate-pulse')).toBeVisible();
  await expect(bar).toHaveText('');

  fail();
  await expect(bar).toHaveCount(0);
  await page.clock.fastForward(31_000);
  await expect.poll(() => asks).toBe(3);
  await page.waitForTimeout(300);
  await expect(bar).toHaveCount(0);
});

test('the menu of Book Order says that the services are loading', async ({ page }) => {
  await open(page, '/advertiser/orders', { user: SELLER, answers: { '/advertiser/earnings': EARNS, '/advertiser/orders': { orders: [], total: 0, page: 1, page_size: 25 } } });
  let give = () => {};
  const held = new Promise<void>((done) => { give = done; });
  await page.route(/:8000\/services(\?|$)/, async (route) => { await held; await route.fulfill({ json: [KEY] }); });
  await page.getByRole('navigation').getByRole('link', { name: 'Book Order' }).first().click();
  await page.getByRole('radio', { name: 'EU', exact: true }).check();

  const first = page.getByLabel(/^Service or Bundle/).locator('option').first();
  await expect(first).toHaveText('Loading the services...');
  give();
  await expect(first).toHaveText('Custom Order');
});

// ------------------------------------------------------------------------------------------------ the shop

test('the shop has only the tabs with something inside for the region, and the one of the address', async ({ page }) => {
  await open(page, '/services', { user: null, answers: SHOP });
  await expect(tabs(page)).toHaveText(['All Services', 'Bundles', 'Mythic+1', 'Raids2', 'PvP1', 'Custom Order']);

  await page.getByRole('button', { name: 'KR region' }).click();
  await expect(tabs(page)).toHaveText(['All Services', 'Custom Order']);
  await expect(main(page).getByRole('heading', { name: 'No Services in KR Yet' })).toBeVisible();
  await expect(main(page)).toContainText('Choose another region.');
  await expect(page.getByRole('article')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'View Bundle' })).toHaveCount(0);

  await open(page, '/services?category=PVP&region=kr', { user: null, answers: SHOP });
  await expect(tabs(page)).toHaveText(['All Services', 'PvP', 'Custom Order']);
  await expect(main(page).getByRole('heading', { name: 'No PvP Services in KR Yet' })).toBeVisible();

  await open(page, '/services?category=bundles&region=kr', { user: null, answers: SHOP });
  await expect(tabs(page)).toHaveText(['All Services', 'Bundles', 'Custom Order']);
  await expect(main(page).getByRole('heading', { name: 'No Bundles in KR Yet' })).toBeVisible();
});

test('while another region is read the tabs stay where they are, and no price of the one before does', async ({ page }) => {
  await open(page, '/services', { user: null, answers: SHOP });
  const all = ['All Services', 'Bundles', 'Mythic+1', 'Raids2', 'PvP1', 'Custom Order'];
  await expect(tabs(page)).toHaveText(all);
  await expect(page.getByRole('link', { name: 'View Bundle' })).toBeVisible();
  let asks = 0, give = () => {};
  const held = new Promise<void>((done) => { give = done; });
  await page.route(/:8000\/(marketing\/bundles|services\/categories)\?.*region=us/, async (route) => { asks += 1; await held; await route.fallback(); });

  await page.getByRole('button', { name: 'US region' }).click();

  await expect.poll(() => asks).toBe(2);
  await expect(page.getByRole('link', { name: 'View Bundle' })).toHaveCount(0);
  await expect(page.getByRole('article')).toHaveCount(4);  // the services of the new region are there
  await expect(tabs(page)).toHaveText(all);
  give();
  await expect(page.getByRole('link', { name: 'View Bundle' })).toBeVisible();
  await expect(tabs(page)).toHaveText(all);
});

test('bundles that could not be read keep their tab, which says it, and nobody is sent to another region', async ({ page }) => {
  await open(page, '/services?region=kr', { user: null, answers: { ...SHOP, '/marketing/bundles': NO } });
  const failed = page.getByRole('alert').filter({ hasText: "We couldn't load the bundles." });
  await expect(failed).toBeVisible({ timeout: 20_000 });
  await expect(main(page).getByText(/No .* Yet|Choose another region/)).toHaveCount(0);

  await expect(tabs(page)).toHaveText(['All Services', 'Bundles', 'Custom Order']);
  await tabs(page).filter({ hasText: 'Bundles' }).click();
  await expect(failed).toBeVisible();
});

test('an empty list that was read stays when only its refresh fails', async ({ page }) => {
  let isDown = false;
  const { asked } = await open(page, '/services?region=kr', { user: null, answers: { ...SHOP, '/services': (body: unknown, about: URLSearchParams) => (isDown ? NO() : SHOP['/services'](body, about)) } });
  const empty = main(page).getByRole('heading', { name: 'No Services in KR Yet' }), reads = () => asked.filter(({ path }) => path === '/services').length;
  await expect(empty).toBeVisible();
  isDown = true;
  const before = reads();

  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));  // they come back to the page

  await expect.poll(reads, { timeout: 15_000 }).toBe(before + 2);  // and once more, before it says that it failed
  await page.waitForTimeout(300);
  await expect(empty).toBeVisible();
});

test('an address with a category that is not sold any more opens the whole shop', async ({ page }) => {
  await open(page, '/services?category=GOLD', { user: null, answers: { ...SHOP, '/services': (_: unknown, asked: URLSearchParams) => (asked.get('category') ? { status: 422, json: { detail: 'No' } } : { json: SOLD }) } });

  await expect(page.getByRole('tab', { selected: true })).toHaveText('All Services');
  await expect(page.getByRole('article')).toHaveCount(SOLD.length);
});

test('the tab says the category, and what is taken off a search stays in it', async ({ page }) => {
  await open(page, '/services?category=PVP&search=zzz', { user: null, answers: SHOP });

  await expect(page.getByText(/^Category:/)).toHaveCount(0);
  await expect(main(page).getByRole('heading', { name: 'No Services Match Your Filters' })).toBeVisible();
  await main(page).getByRole('button', { name: 'Clear Filters' }).click();

  await expect(page).toHaveURL('/services?category=PVP');
  await expect(page.getByRole('article', { name: /Arena 2v2/ })).toBeVisible();
});

test('a raid says when its next run in the region is, or that there is none, before anybody presses', async ({ page }) => {
  await open(page, '/services?category=RAID', { user: null, answers: SHOP });
  const card = (name: string) => page.getByRole('article', { name: new RegExp(name) });

  await expect(card('Venomous Abyss')).toContainText(`Next run: ${await moment(page, RUN.start_at)}`);
  await expect(card('Venomous Abyss')).toContainText(/From\s*400,000g/);
  await expect(card('Heroic Manaforge')).toContainText('No run in EU yet');
  await page.getByRole('button', { name: 'US region' }).click();
  await expect(card('Venomous Abyss')).toContainText('No run in US yet');  // the one that comes is of EU

  await expect(card('Venomous Abyss').getByRole('link', { name: 'See Runs' })).toHaveAttribute('href', `/raids?raid=${ABYSS.id}`);
  await main(page).getByRole('link', { name: 'See all raid runs' }).click();
  await expect(page).toHaveURL('/raids');
  await main(page).getByRole('link', { name: '← Services' }).click();
  await expect(page).toHaveURL('/services?category=RAID');
});

test('runs that could not be read are not no runs', async ({ page }) => {
  await open(page, '/services?category=RAID', { user: null, answers: { ...SHOP, '/raids': NO } });
  await expect(page.getByRole('article')).toHaveCount(2);

  await page.waitForTimeout(500);
  await expect(page.getByText(/No run in|Next run/)).toHaveCount(0);
});

test('the page of a raid says it too, and the empty list of runs leads to something that can be bought', async ({ page }) => {
  await open(page, `/service/${ABYSS.id}`, { user: null, answers: { ...SHOP, '/raids': [] } });
  await expect(main(page).first()).toContainText('No run in EU yet');
  await expect(page.getByRole('region', { name: 'What the Runs Sell' })).toContainText('Each run lists which of these it sells, and its price can differ.');

  await page.getByRole('link', { name: 'See the Runs' }).click();
  await expect(page.getByText('No runs match this right now.')).toBeVisible();
  await expect(page.getByText('Buy a seat in a scheduled run and play with other customers. Times are in your time zone.')).toBeVisible();
  await main(page).getByRole('link', { name: 'Browse Services' }).click();
  await expect(page).toHaveURL('/services');
});

for (const width of [768, 1366]) {
  test(`the prices and the buttons of a row are on one line at ${width} px, with a picture and without one`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route('http://pictures.test/**', (route) => route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="4"/>' }));
    const many = [KEY, { ...KEY, id: 'k-2', name: 'A key with a much longer name than the others have', image_url: 'http://pictures.test/a.svg', price_eu: 1_250_000 }, { ...KEY, id: 'k-3', plain_description: null, description: 'x', default_boosters_required: 4 }];
    await open(page, '/services', { user: null, answers: { ...SHOP, '/services': many } });
    await expect(page.getByRole('article')).toHaveCount(3);
    await expect(page.getByRole('article').nth(1).getByRole('img')).toBeVisible();
    await expect(page.getByRole('article').first().getByRole('img')).toHaveCount(0);  // the icon of its category

    /** The end of each one, by the row that its card is in. */
    const ends = async (what: (card: Locator) => Locator) => Promise.all((await page.getByRole('article').all()).map(async (card) => {
      const { y, height } = (await what(card).boundingBox())!;
      return [Math.round((await card.boundingBox())!.y), Math.round(y + height)];
    }));
    for (const what of [(card: Locator) => card.getByRole('button'), (card: Locator) => card.getByText(/^[\d,]+g$/)]) {
      const rows = await ends(what);
      for (const [top, end] of rows) if (top === rows[0][0]) expect(end).toBe(rows[0][1]);
    }
    for (const one of await page.getByRole('article').getByRole('button').all()) expect((await one.boundingBox())!.height).toBeLessThan(50);  // its words are in one line
    await expect(page.getByRole('article').first()).toContainText('Price in EU');
    await expect(main(page).getByText(/server/i)).toHaveCount(0);
  });
}

test('a service that is not sold in the region has no price there, and not one of nothing', async ({ page }) => {
  const sale = { id: 's-1', name: 'Winter', description: null, discount_type: 'percentage', discount_value: 10, applies_to: 'all', category: null, service_ids: null, is_active: true, starts_at: '2020-01-01T00:00:00', ends_at: inDays(2) };
  await open(page, `/service/${SERVICE.id}?region=kr`, { answers: { ...SILVER, [`/services/${SERVICE.id}`]: KEY, [`/marketing/flash-sales/for-service/${SERVICE.id}`]: { has_sale: true, sale } } });
  await expect(page.getByText('This service is not available in the KR region')).toBeVisible();

  await expect(main(page).getByText(/(?<![\d,])0g|saves you|10% off|Price in/)).toHaveCount(0);
  await page.getByRole('button', { name: 'EU region' }).click();
  await expect(main(page).last()).toContainText('69,840g');  // 10% off, and then 3%
  await expect(page.getByText('Your Silver tier saves you 2,160g on this service')).toBeVisible();
});

test('the way back from a service is the tab that it was opened in', async ({ page }) => {
  await open(page, '/services?category=PVP', { user: null, answers: { ...SHOP, [`/services/${PVP.id}`]: PVP } });
  for (const [from, to] of [['/services?category=PVP', '/services?game=game-1&category=PVP'], ['/services', '/services?game=game-1']]) {
    await page.goto(from);
    await page.getByRole('article', { name: /Arena 2v2/ }).getByRole('link').click();
    await expect(page.getByRole('heading', { level: 1, name: 'Arena 2v2' })).toBeVisible();
    await main(page).last().getByRole('link', { name: '← Services' }).click();
    await expect(page).toHaveURL(to);
  }
});

test('a service says how long it takes, and has no promise under its button', async ({ page }) => {
  await open(page, `/service/${SERVICE.id}`, { user: null, answers: { [`/services/${SERVICE.id}`]: { ...SERVICE, estimated_minutes: 30 } } });

  await expect(page.getByText('Takes ~30 min')).toBeVisible();
  await expect(page.getByText('Price in EU')).toBeVisible();
  await expect(page.getByText(/Secure Payment|Fast Delivery|Support on Discord/)).toHaveCount(0);
  await expect(page.getByText('Questions?')).toBeVisible();
  await expect(main(page).last().getByRole('link', { name: 'Ask us in Discord' })).toHaveAttribute('href', /discord/);
});

test('a service that is not sold any more has the look of what is gone', async ({ page }) => {
  await open(page, `/service/${SERVICE.id}`, { user: null, answers: { [`/services/${SERVICE.id}`]: { ...SERVICE, is_active: false } } });

  await expect(main(page).getByRole('heading')).toHaveText(['Service Unavailable']);
  await expect(main(page)).toContainText('Mythic+ 10 is not sold any more.');
  await expect(main(page).getByRole('link')).toHaveText(['Back to Home', 'Browse Mythic+ Services']);
  await expect(main(page).getByRole('link', { name: 'Browse Mythic+ Services' })).toHaveClass(/btn-primary/);
  expect(await main(page).innerText()).not.toMatch(/\p{Extended_Pictographic}|404/u);
});

// ------------------------------------------------------------------------------------------------ a bundle and a Custom Order

test('the price of a bundle and the one of its button are what they pay', async ({ page }) => {
  const { asked } = await open(page, '/bundle/bundle-1?region=eu', { answers: { ...SILVER, '/marketing/bundles/bundle-1': { ...BUNDLE, regular_price: 100000, times_purchased: 5 } } });
  await expect(main(page)).toContainText('77,600g');
  await expect(main(page)).toContainText('Your Silver tier saves you 2,400g on this bundle');
  await expect(main(page).getByText(/checkout/)).toHaveCount(0);
  await expect(main(page).getByText(/save/i)).toHaveText(['Save 20%', 'Your Silver tier saves you 2,400g on this bundle']);  // once each
  await expect(main(page).getByText('Bought 5 times')).toBeVisible();
  await expect(main(page).getByText(/popular|players? bought|BUNDLE DEAL/i)).toHaveText(['Bundle Deal']);
  const [regular, its] = await Promise.all(['Regular Price', 'Bundle Price'].map(async (name) => (await main(page).getByText(name, { exact: true }).boundingBox())!.y));
  expect(regular).toBeCloseTo(its, 0);

  await page.getByRole('button', { name: 'Order This Bundle' }).click();
  await expect(page.getByText('Still to choose: Character Name, Realm, Faction')).toBeVisible();
  for (const name of ['Character Name', 'Realm']) await expect(page.getByRole('textbox', { name })).toHaveAttribute('aria-required', 'true');
  await page.getByRole('textbox', { name: 'Character Name' }).fill('Árthás');
  await page.getByRole('textbox', { name: 'Realm' }).fill('Draenor');
  await page.getByRole('radio', { name: 'Horde' }).check();
  await expect(page.getByRole('textbox', { name: 'Notes (optional)' })).toBeVisible();
  await page.getByRole('button', { name: 'Order for 77,600g' }).click();

  // The API works out the discount by itself, and checks the price of the bundle
  await expect.poll(() => asked.filter(({ method, path }) => method === 'POST' && path === '/orders/').map(({ body }) => body.expected_price)).toEqual([80000]);
});

test('a bundle that was bought once does not count it', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { user: null, answers: { '/marketing/bundles/bundle-1': { ...BUNDLE, times_purchased: 1 } } });
  await expect(page.getByRole('button', { name: 'Sign In to Order' })).toBeVisible();

  await expect(page.getByText(/^Bought/)).toHaveCount(0);
});

test('a Custom Order chooses nothing for them, and says what is missing', async ({ page }) => {
  await open(page, '/services?category=custom_order', { answers: SHOP });
  const form = page.locator('form').filter({ hasText: 'What You Need' });

  await expect(form.getByRole('combobox', { name: 'Category' })).toHaveValue('');
  await expect(form.getByRole('combobox', { name: 'Category' }).locator('option').first()).toHaveText('Choose a category');
  await expect(form.getByText('Still to choose: What You Need, Category, Region, Faction, Details')).toBeVisible();
  for (const name of ['Your Budget in Gold (optional)', 'Character Name (optional)', 'Realm (optional)']) await expect(form.getByRole('textbox', { name })).toBeVisible();
  await expect(main(page)).toContainText('An admin reads it and gives you a price in your Discord ticket.');
  await expect(main(page)).not.toContainText(/our team|personalized|!/i);

  await form.getByRole('textbox', { name: 'What You Need' }).fill('A raid');
  await form.getByRole('combobox', { name: 'Category' }).selectOption('RAID');
  await form.getByRole('radio', { name: 'EU' }).check();
  await form.getByRole('radio', { name: 'Horde' }).check();
  await expect(form.getByText('Still to choose: Details')).toBeVisible();
  await form.getByRole('textbox', { name: 'Details' }).fill('Heroic');
  await expect(form.getByText(/^Still to choose/)).toHaveCount(0);
  await expect(form.getByRole('button', { name: 'Submit Custom Order' })).toBeEnabled();
});

// ------------------------------------------------------------------------------------------------ who is not in the Discord server

const OUTSIDE = { ...BUYER, is_guild_member: false };
const first = (page: Page) => main(page).getByRole('heading', { name: 'Join Our Discord Server First' });

test('who is not in the server after signing in asks again, and goes on to the page that they came from', async ({ page }) => {
  await page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
  let isIn = false, given = 0;
  await open(page, '/services?category=PVP', { user: null, answers: {
    ...SHOP, '/auth/oauth-state': () => ({ json: { state: `nonce-${++given}` } }),
    'POST /auth/discord': () => (isIn ? { json: { access_token: 'token', refresh_token: 'again', user: BUYER } } : { status: 403, json: { detail: 'DISCORD_MEMBERSHIP_REQUIRED' } }),
  } });
  await page.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' }).click();
  await expect(page).toHaveURL(/state=nonce-1/);
  await page.goto('/auth/callback?code=code&state=nonce-1');

  await expect(first(page)).toBeVisible();
  await expect(main(page).getByRole('link', { name: 'Join Discord' })).toHaveClass(/btn-primary/);
  await expect(main(page).getByText(/log(ging)? in|log ?out|membership/i)).toHaveCount(0);
  isIn = true;
  await main(page).getByRole('button', { name: 'I Have Joined It' }).click();
  await expect(page).toHaveURL(/state=nonce-2/);
  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
  await page.goto('/auth/callback?code=code&state=nonce-2');

  await expect(page).toHaveURL('/services?category=PVP');
});

for (const path of ['/services?category=PVP', '/join-team?as=booster']) {
  test(`who left the server asks again in ${path}, and stays there`, async ({ page }) => {
    let who: object = OUTSIDE;
    await open(page, path, { user: OUTSIDE, answers: { ...SHOP, '/auth/me': () => ({ json: who }), '/applications/mine': { booster: { state: 'open' }, advertiser: { state: 'open' } } } });
    await expect(first(page)).toBeVisible();
    await expect(main(page).getByRole('link', { name: 'Join Discord' })).toHaveClass(/btn-primary/);

    await main(page).getByRole('button', { name: 'I Have Joined It' }).click();
    await expect(main(page).getByText('Discord does not have you in it yet. It can take a minute.')).toBeVisible();
    who = BUYER;
    await main(page).getByRole('button', { name: 'I Have Joined It' }).click();

    await expect(first(page)).toHaveCount(0);
    await expect(page).toHaveURL(path);
  });
}

test('the Discord server is said before anybody signs in', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page, '/settings', { user: null });
  await expect(main(page)).toContainText('You need an account to see this page. We bring you back here after you sign in.');
  await expect(main(page)).toContainText('You have to be in our Discord server');

  await open(page, '/', { user: null });
  await expect(main(page)).toContainText('To order it, join our Discord server and sign in with Discord.');
  await main(page).getByRole('link', { name: 'Custom Order' }).click();
  await expect(page).toHaveURL('/services?category=custom_order');
});

// ------------------------------------------------------------------------------------------------ the header, the menus and the footer

for (const width of [390, 1366]) {
  test(`the menu says which page is open, and has no raids of its own, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page, '/services', { answers: SHOP });
    const button = page.getByRole('button', { name: 'Toggle menu' });
    if (width === 390) {
      await expect(button).toHaveAttribute('aria-expanded', 'false');
      await button.click();
      await expect(button).toHaveAttribute('aria-expanded', 'true');
    }
    const links = page.getByRole('banner').getByRole('navigation').getByRole('link');

    await expect(links.filter({ hasText: 'Services' })).toHaveAttribute('aria-current', 'page');
    await expect(links.filter({ hasText: 'Home' })).not.toHaveAttribute('aria-current', 'page');
    await expect(page.locator('header, footer').getByRole('link', { name: /raid/i })).toHaveCount(0);
    if (width === 1366) await page.getByRole('banner').getByRole('button', { name: /Zoë/ }).click();
    await expect(page.getByRole('banner').getByRole('link', { name: 'My Disputes' })).toHaveAttribute('href', '/disputes');
    await expect(page.getByRole('banner').getByRole('button', { name: 'Sign Out' })).toBeVisible();
    expect(await page.getByRole('banner').innerText()).not.toMatch(/\p{Extended_Pictographic}/u);
    if (width === 390) for (const one of await page.locator('header nav a, header nav button, footer ul a').filter({ visible: true }).all()) expect((await one.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  });
}

test('Services is the page that is open in what it sells too', async ({ page }) => {
  await open(page, `/service/${SERVICE.id}`, { user: null, answers: SHOP });
  for (const path of [`/service/${SERVICE.id}`, '/bundle/bundle-1', '/raids', '/services?category=RAID']) {
    await page.goto(path);
    await expect(page.getByRole('banner').getByRole('navigation').locator('[aria-current="page"]')).toHaveText(['Services']);
  }
  await page.goto('/affiliate');
  await expect(page.getByRole('banner').getByRole('navigation').locator('[aria-current="page"]')).toHaveText(['Affiliate']);
});

for (const user of [null, BUYER]) {
  test(`on a tablet the menu does not say again what the header has, for ${user ? 'who is signed in' : 'a visitor'}`, async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await open(page, '/services', { user, answers: SHOP });
    await page.getByRole('button', { name: 'Toggle menu' }).click();
    const header = page.getByRole('banner');

    await expect(header.getByRole('navigation').getByRole('link')).toHaveText(['Home', 'Services', 'Affiliate', 'Join Team']);
    await expect(header.getByRole('button', { name: 'Sign in with Discord' })).toHaveCount(user ? 0 : 1);
    if (!user) return;
    await header.getByRole('button', { name: /Zoë/ }).click();
    for (const name of ['My Orders', 'My Disputes', 'Settings']) await expect(header.getByRole('link', { name })).toHaveCount(1);
    await expect(header.getByRole('button', { name: 'Sign Out' })).toHaveCount(1);
  });
}

test('the footer says once how one pays, and its button is the one of the top', async ({ page }) => {
  await open(page, '/', { user: null });
  const footer = page.getByRole('contentinfo');

  expect((await footer.innerText()).match(/gold|currency/gi)).toHaveLength(1);
  await expect(footer.getByRole('link', { name: 'Join Discord' })).toBeVisible();
  await expect(footer).toContainText(`© ${new Date().getFullYear()} Infinity Boost`);
  for (const name of ['Join Our Community', 'Join Server', 'View All Services']) await expect(page.getByText(name)).toHaveCount(0);
});

for (const width of [390, 768]) {
  test(`the contents of a legal page are a closed list over its text at ${width} px, and nothing covers the text or the arrow`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await open(page, '/terms', { user: null });
    const contents = main(page).getByRole('button', { name: 'Contents' });
    await expect(contents).toHaveAttribute('aria-expanded', 'false');
    expect((await contents.boundingBox())!.y).toBeLessThan((await main(page).locator('section').first().boundingBox())!.y);
    await contents.click();
    await expect(contents).toHaveAttribute('aria-expanded', 'true');
    for (const one of await main(page).getByRole('listitem').getByRole('button').filter({ visible: true }).all()) expect((await one.boundingBox())!.height).toBeGreaterThanOrEqual(44);

    await main(page).getByRole('listitem').getByRole('button').filter({ visible: true }).last().click();
    await expect(contents).toHaveAttribute('aria-expanded', 'false');
    const up = page.getByRole('button', { name: 'Back to top' });
    await expect(up).toBeVisible();
    await page.evaluate(() => window.dispatchEvent(new Event('beforeinstallprompt')));
    const install = page.getByText('Install app').locator('../../..');
    await expect(install).toBeVisible({ timeout: 6000 });
    expect(await touches(install, up)).toBe(false);
    expect((await page.getByRole('button', { name: 'Dismiss install prompt' }).boundingBox())!.width).toBeGreaterThanOrEqual(44);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

// ------------------------------------------------------------------------------------------------ the banners, Home and a booster

for (const width of [390, 768, 1366]) {
  test(`the X of We're Hiring has its own room at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await open(page, '/', { user: null });
    const close = main(page).getByRole('button', { name: 'Dismiss' });
    await expect(close).toBeVisible();

    const { width: wide, height } = (await close.boundingBox())!;
    expect(Math.min(wide, height)).toBeGreaterThanOrEqual(44);
    for (const name of ['Become a Booster', 'Become an Advertiser']) expect(await touches(close, main(page).getByRole('link', { name })), name).toBe(false);
    await expect(main(page).getByText('New', { exact: true })).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);
    if (width === 1366) return;
    const { x, width: long } = (await main(page).getByRole('heading', { name: "We're Hiring" }).boundingBox())!;
    expect(x + long / 2).toBeCloseTo(width / 2, 0);  // in the centre, as all that is around it
  });
}

test('a sale says how many days are left, and opens what it is about', async ({ page }) => {
  await page.clock.install({ time: new Date('2026-12-20T10:00:00Z') });
  const sale = { id: 's-1', name: 'Winter', description: null, discount_type: 'percentage', discount_value: 10, applies_to: 'category', category: 'PVP', service_ids: null, is_active: true, starts_at: '2026-12-01T00:00:00', ends_at: '2026-12-23T14:05:06' };
  await open(page, '/', { user: null, answers: { ...SHOP, '/marketing/flash-sales': { flash_sales: [sale] } } });
  const banner = page.getByRole('region', { name: 'Flash Sale' });

  await expect(banner.getByRole('timer')).toHaveText(/^3 days\s*04:0\d:\d\d$/);
  await expect(banner).toContainText('10% off');
  await banner.getByRole('link', { name: 'Browse Services' }).click();
  await expect(page).toHaveURL('/services?category=PVP');
});

test('who asks for less movement has every part of Home from the start, and its picture stays', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page, '/', { user: null });
  await expect(page.getByRole('heading', { name: 'How It Works' })).toBeAttached();

  const faint = () => page.evaluate(() => [...document.querySelectorAll('main h2, main h3')].filter((one) => {
    for (let at: Element | null = one; at; at = at.parentElement) if (getComputedStyle(at).opacity !== '1') return true;
    return false;
  }).map((one) => one.textContent));
  await expect.poll(faint).toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 400));
  await page.waitForTimeout(300);
  expect(await page.locator('main section [style*="Singularity"]').evaluate((one) => getComputedStyle(one).transform)).toMatch(/^(none|matrix\(1, 0, 0, 1, 0, 0\))$/);
});

test('the reviews of a booster have the pages of every list, and one name for each thing', async ({ page }) => {
  const review = { id: 'r-1', order_id: 'o-1', rating: 5, comment: 'Kind', is_public: true, customer_name: 'Zoë', booster_id: 'b-1', booster_name: 'Ana', team_size: 1, service_name: 'Mythic+ 10', created_at: '2026-12-20T10:00:00', updated_at: null, is_verified: true, communication_rating: null, speed_rating: null, skill_rating: null, would_recommend: true };
  const answers = { '/customer/boosters/b-1': PERSON, '/customer/boosters/b-1/reviews': { reviews: [review], total: 25, page: 1, page_size: 10 }, '/customer/reviews': [review], '/customer/boosters': [PERSON] };
  await open(page, '/boosters/b-1', { user: null, answers });

  await expect(page.getByText('Page 1 of 3, 25 reviews')).toBeVisible();
  await expect(page.getByText('Average Rating')).toBeVisible();
  await expect(page.getByText('Verified Purchase')).toBeVisible();
  await page.getByRole('button', { name: 'Next' }).click();
  await expect(page).toHaveURL('/boosters/b-1?page=2');

  await open(page, '/', { user: null, answers });
  await expect(page.getByRole('region', { name: 'Reviews' })).toContainText('Verified Purchase');
  await expect(page.getByTitle('Available')).toHaveCount(0);  // its badge says it
  await expect(page.getByText('Available', { exact: true })).toHaveCount(1);
});

// ------------------------------------------------------------------------------------------------ the two programs

const RATES = [['Bronze', '15%', 'From the start'], ['Silver', '20%', '10 orders in 30 days']].map(([name, rate_display, how_to_reach]) => ({ tier: name.toLowerCase(), name, rate_display, how_to_reach }));
const CONFIG = { booster_earnings_rate: 0.65, friend_reward: '7.5% for each of you', what_counts: 'Orders of 10,000g or more count', advertiser_rates: RATES };
const TIERS = [{ tier: 'bronze', name: 'Bronze', min_referrals: 0, min_total_gold: 0, commission_rate: 5, color: '#CD7F32' }];
const AFFILIATE = {
  enrolled: true, conversion_rate: 33.3, recent_earnings: [], affiliate: {
    id: 'a1', referral_code: 'PARTNER', custom_code: null, active_code: 'PARTNER', tier: 'bronze', tier_info: TIERS[0], next_tier: null, total_referrals: 3, successful_referrals: 1, total_gold_generated: 0, total_earnings: 19_500,
    available_balance: 7_500, owes: 0, lifetime_payouts: 0, is_active: true, is_verified: false, referral_link: '?ref=PARTNER',
  }, referrals: [{ id: 'r1', customer_name: 'Zoë***', created_at: '2026-12-20T10:00:00', has_purchased: true, total_purchases: 2, total_gold_spent: 50_000 }],
};

test('Affiliate and Join Our Team show their tiers in one table, and say that they are two programs', async ({ page }) => {
  await open(page, '/affiliate', { user: null, answers: { '/config': CONFIG, '/marketing/affiliate/tiers': { tiers: TIERS } } });
  const heads = page.getByRole('table', { name: 'What You Earn' }).getByRole('columnheader');
  await expect(heads).toHaveText(['Tier', 'Commission', 'Requirements']);
  await expect(main(page)).toContainText('Advertisers have a separate program, with their own tiers.');

  await open(page, '/join-team?as=advertiser', { user: null, answers: { '/config': CONFIG } });
  await expect(heads).toHaveText(['Tier', 'Commission', 'Requirements']);
  await expect(main(page)).toContainText('The affiliate program is a separate one, with its own tiers.');
  await expect(main(page).getByRole('link', { name: 'affiliate program' })).toHaveAttribute('href', '/affiliate');
  await expect(main(page)).toContainText('You need an account to apply. We bring you back here after you sign in.');
});

for (const width of [390, 768, 1366]) {
  test(`an affiliate reads who came, and copies the link and the code, at ${width} px`, async ({ page, context }) => {
    await page.setViewportSize({ width, height: 844 });
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await open(page, '/affiliate', { answers: { '/config': CONFIG, '/marketing/affiliate/tiers': { tiers: TIERS }, '/marketing/affiliate/me': AFFILIATE } });

    await expect(main(page)).toContainText(/1 of 3\s*who came/);
    const names = ['Customers Who Ordered', 'Conversion Rate', 'Earned', 'Balance'].map((name) => main(page).getByText(name, { exact: true }));
    const [a, b, c, d] = await Promise.all(names.map(async (name) => Math.round((await name.boundingBox())!.y)));
    expect([b, c, d]).toEqual(width < 1024 ? [a, c, c] : [a, a, a]);  // the names of a row are on one line
    await expect(main(page).getByText('Purchased')).toHaveCount(0);
    const customers = page.getByRole('region', { name: 'Your Customers' });
    await expect(customers.getByRole('listitem')).toHaveCount(width === 390 ? 1 : 0);
    await expect(customers).toContainText('50,000g');
    for (const what of ['Link', 'Code']) {
      await main(page).getByRole('button', { name: `Copy ${what}` }).click();
      await expect(page.getByText(`${what} copied`)).toBeVisible();
    }
    expect(await fitsTheScreen(page)).toBe(true);
  });
}
