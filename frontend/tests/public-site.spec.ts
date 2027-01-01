import { readdirSync, readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { siteOf, withItsAddress } from '../site';
import { BUNDLE, BUYER, fitsTheScreen, open, sayWhere, SERVICE } from './shop';

/** The public pages: the list of services, its bundles and its Custom Order, what the home page leads to, what does not exist, and what the
 *  search engines and the links that are shared read. The API is mocked. */

const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: 'Midnight', is_active: true, sort_order: 1, service_count: 1, image_url: null };
const OTHER = { ...GAME, id: 'game-2', name: 'Classic', slug: 'classic', subtitle: null };
const TWO = { '/games': [GAME, OTHER] };
const CATEGORIES = [['MYTHIC_PLUS', 'Mythic+', '🔑'], ['RAID', 'Raids', '⚔️'], ['PVP', 'PvP', '🏆'], ['LEVELING', 'Leveling', '📈'], ['ACHIEVEMENT', 'Achievements', '🏅']]
  .map(([slug, name, icon]) => ({ slug, name, icon, service_count: 12 }));
const SIZES = [390, 768, 1366];
const choice = (page: Page) => page.getByRole('heading', { name: 'Choose Your Game' });
const list = (page: Page) => page.getByRole('heading', { name: 'Our Services' });
const tab = (page: Page, name: string) => page.getByRole('tab', { name });

// ------------------------------------------------------------------------------------------------ one game, or two

test('with one game the list opens at once, and going back from a service is the list again', async ({ page }) => {
  await open(page, '/services', { user: null });
  await expect(list(page)).toBeVisible();
  await expect(choice(page)).toHaveCount(0);
  await expect(page.getByRole('link', { name: '← Games' })).toHaveCount(0);

  await page.getByRole('article').getByRole('link').first().click();
  await expect(page).toHaveURL(`/service/${SERVICE.id}?game=game-1`);
  await page.getByRole('link', { name: '← Services' }).click();

  await expect(page).toHaveURL('/services?game=game-1');
  await expect(page.getByRole('article')).toHaveCount(1);
});

for (const how of ['the mouse', 'the keyboard']) {
  test(`with a second game it is chosen first with ${how}, and its services remember it`, async ({ page }) => {
    const ofGame = (_: unknown, query: URLSearchParams) => ({ json: [{ ...SERVICE, game_id: query.get('game_id') }] });
    await open(page, '/services', { user: null, answers: { ...TWO, '/services': ofGame } });
    await expect(choice(page)).toBeVisible();
    await expect(list(page)).toHaveCount(0);

    const classic = page.getByRole('button', { name: /Classic/ });
    if (how === 'the mouse') await classic.click();
    else {
      await classic.focus();
      await page.keyboard.press('Enter');
    }
    await expect(page).toHaveURL('/services?game=game-2');
    await page.getByRole('article').getByRole('link').first().click();
    await page.getByRole('link', { name: '← Services' }).click();
    await expect(page).toHaveURL('/services?game=game-2');

    await page.getByRole('link', { name: '← Games' }).click();
    await expect(choice(page)).toBeVisible();
  });
}

test('a link to a category goes on to it once the game is chosen', async ({ page }) => {
  await open(page, '/services?category=RAID', { user: null, answers: { ...TWO, '/services/categories': CATEGORIES } });

  await page.getByRole('button', { name: /Retail/ }).click();

  await expect(tab(page, 'Raids')).toHaveAttribute('aria-selected', 'true');
});

test('the address of a game that is not there any more does not leave an empty list', async ({ page }) => {
  await open(page, '/services?game=gone', { user: null });
  await expect(page.getByRole('article')).toHaveCount(1);

  await open(page, '/services?game=gone', { user: null, answers: TWO });
  await expect(choice(page)).toBeVisible();
});

// ------------------------------------------------------------------------------------------------ the list

for (const width of SIZES) {
  test(`every tab is whole on the screen at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/services', { user: null, answers: { '/services/categories': CATEGORIES } });
    await expect(page.getByRole('tab')).toHaveCount(CATEGORIES.length + 3);

    for (const one of await page.getByRole('tab').all()) {
      const { x, width: wide } = (await one.boundingBox())!;
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x + wide).toBeLessThanOrEqual(width);
    }
    const nav = page.getByRole('navigation', { name: 'Service categories' });
    expect(await nav.evaluate((one) => one.scrollWidth - one.clientWidth)).toBeLessThanOrEqual(0);  // nothing is out of it, to be looked for
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

const DEAR = {
  ...SERVICE, name: 'Mythic Raid', price_eu: 1_250_400, default_boosters_required: 1,
};
for (const width of SIZES) {
  test(`every price is exact, also in a sale and with a tier, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const sale = {
      id: 's-1', name: 'Winter', discount_type: 'percentage', discount_value: 10, applies_to: 'services', service_ids: [DEAR.id], category: null, is_active: true,
      starts_at: '2020-01-01T00:00:00', ends_at: '2120-01-01T00:00:00',
    };
    await open(page, '/services?price_max=9999999', { answers: {
      '/services': [DEAR, { ...SERVICE, id: 'other', price_eu: 60_000 }], '/marketing/flash-sales': { flash_sales: [sale] },
      '/customer/discount-preview': { discount_percentage: 3, tier_display: 'Silver', color: '#C0C0C0' },
    } });
    const [dear, other] = [page.getByRole('article', { name: /^Mythic Raid/ }), page.getByRole('article', { name: /^Mythic\+ 10/ })];

    await expect(dear).toContainText('1,250,400g');
    await expect(dear).toContainText('1,091,600g');  // 10% off, and 3% off what is left
    await expect(other).toContainText('60,000g');
    await expect(other).toContainText('58,200g');
    await expect(page.getByText('Max: 9,999,999g')).toBeVisible();
    await expect(page.getByRole('main').getByText(/\d[KM]\b/)).toHaveCount(0);
    for (const card of [dear, other]) {
      const [box, button] = [(await card.boundingBox())!, (await card.getByRole('button').boundingBox())!];
      expect(button.x + button.width).toBeLessThanOrEqual(box.x + box.width);
      expect(await card.evaluate((one) => one.scrollWidth - one.clientWidth)).toBeLessThanOrEqual(0);
    }
  });
}

// ------------------------------------------------------------------------------------------------ Custom Order

for (const width of SIZES) {
  test(`Custom Order has no filters and asks for the region once, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/services?category=custom_order');
    await expect(page.getByRole('heading', { name: 'Create Your Custom Order' })).toBeVisible();

    await expect(page.getByLabel('Search services')).toHaveCount(0);
    await expect(page.getByRole('button', { name: /Price Range/ })).toHaveCount(0);
    await expect(page.getByRole('group', { name: /Region/ })).toHaveCount(1);
    await expect(page.getByText(/within minutes|Personalized Quote|Fast Response/)).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);

    await tab(page, 'All Services').click();
    await expect(page.getByLabel('Search services')).toBeVisible();
    await expect(page.getByRole('group', { name: /Region/ })).toHaveCount(1);
  });
}

for (const where of ['form', 'header']) test(`who writes a Custom Order and signs in with the button of the ${where} goes on with what they wrote`, async ({ page }) => {
  await page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
  const { asked } = await open(page, '/services?category=custom_order', {
    user: null, answers: { '/auth/oauth-state': { state: 'nonce-1' }, 'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user: BUYER } },
  });
  const form = page.locator('form').filter({ hasText: 'What You Need' });
  const [what, name, details] = [form.getByRole('textbox', { name: 'What You Need' }), form.getByPlaceholder('Your character name'), form.getByPlaceholder(/^Tell us exactly/)];
  await what.fill('A raid & "more"');
  await form.getByRole('combobox').selectOption('RAID');
  await name.fill('Árthás');
  await details.fill('Heroic,\nwith loot');
  await sayWhere(form, { region: 'US', faction: 'Horde' });
  await expect(form.getByText('Still to choose')).toHaveCount(0);  // they can sign in at any moment
  await (where === 'form' ? form.getByRole('button', { name: 'Sign In to Order' }) : page.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' })).click();
  await expect(page).toHaveURL(/^https:\/\/discord\.com\//);

  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
  await page.goto('/auth/callback?code=code&state=nonce-1');

  await expect(what).toHaveValue('A raid & "more"');
  await expect(name).toHaveValue('Árthás');
  await expect(details).toHaveValue('Heroic,\nwith loot');
  await expect(form.getByRole('combobox')).toHaveValue('RAID');
  await form.getByRole('button', { name: 'Submit Custom Order' }).click();
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  const sent = asked.filter(({ method, path }) => method === 'POST' && path === '/orders/').map(({ body }) => body);
  expect(sent).toEqual([expect.objectContaining({ region: 'us', faction: 'horde', character_name: 'Árthás' })]);

  // Once: the next one starts empty, and the browser keeps nothing of it
  await page.goto('/services?category=custom_order');
  await expect(what).toHaveValue('');
  expect(await page.evaluate(() => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]))).not.toContain('Árthás');
});

for (const where of ['in a computer that is busy', 'in another tab, as the app of Discord does on a phone']) test(`what they wrote is there too when they come back ${where}`, async ({ page }) => {
  // A browser ends a page that is slow to leave, and what it does at the last moment is not done
  await page.addInitScript(() => window.addEventListener('pagehide', () => { const since = Date.now(); while (Date.now() - since < 1500); }));
  await page.context().route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
  const answers = { '/auth/oauth-state': { state: 'nonce-1' }, 'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user: BUYER } };
  await open(page, '/services?category=custom_order', { user: null, answers });
  await page.getByPlaceholder('Your character name').fill('Árthás');
  await sayWhere(page, { region: 'US', faction: 'Horde' });
  await page.getByRole('button', { name: 'Sign In to Order' }).click();
  await expect(page).toHaveURL(/^https:\/\/discord\.com\//);

  const back = where.includes('another tab') ? await page.context().newPage() : page;
  if (back !== page) await open(back, '/legal', { user: null, answers });
  await back.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
  await back.goto('/auth/callback?code=code&state=nonce-1');

  await expect(back.getByPlaceholder('Your character name')).toHaveValue('Árthás');
  await expect(back.getByRole('radio', { name: 'Horde', exact: true })).toBeChecked();
  expect(await back.evaluate(() => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]))).not.toContain('Árthás');
});

test('who signs out with a Custom Order that is half written leaves nothing of it in the browser', async ({ page }) => {
  await open(page, '/services?category=custom_order', { answers: { '/auth/logout': {} } });
  await page.getByPlaceholder('Your character name').fill('Árthás');

  await page.getByRole('banner').getByRole('button', { name: /Zoë/ }).click();
  await page.getByRole('button', { name: 'Sign Out' }).click();
  await expect(page).toHaveURL('/');

  await expect(page.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' })).toBeVisible();
  expect(await page.evaluate(() => JSON.stringify([{ ...sessionStorage }, { ...localStorage }]))).not.toContain('Árthás');
});

test('choosing the region does not send a Custom Order that is written already', async ({ page }) => {
  const { asked } = await open(page, '/services?category=custom_order&region=eu');
  const form = page.locator('form').filter({ hasText: 'What You Need' });
  await form.getByRole('textbox', { name: 'What You Need' }).fill('A raid');
  await form.getByPlaceholder(/^Tell us exactly/).fill('Heroic');
  await form.getByRole('combobox').selectOption('RAID');
  await sayWhere(form, { region: 'US' });

  await expect(form.getByRole('button', { name: 'Submit Custom Order' })).toBeEnabled();
  expect(asked.filter(({ method }) => method === 'POST')).toEqual([]);
});

// ------------------------------------------------------------------------------------------------ bundles

for (const [from, to] of [['/bundles', '/services?category=bundles'], ['/bundles?region=us', '/services?region=us&category=bundles'], ['/bundles/bundle-1?region=us', '/bundle/bundle-1?region=us']]) {
  test(`${from} is ${to}`, async ({ page }) => {
    await open(page, from, { user: null });

    await expect(page).toHaveURL(to);
    await expect(page.getByText('Weekly Pack').first()).toBeVisible();
  });
}

test('the page of a pack leads back to the tab of its game, which has no filters that do nothing', async ({ page }) => {
  await open(page, '/bundle/bundle-1', { user: null, answers: TWO });

  await page.getByRole('link', { name: '← Bundles' }).click();

  await expect(page).toHaveURL('/services?category=bundles&game=game-1');
  await expect(tab(page, 'Bundles')).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByLabel('Search services')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'View Bundle' })).toHaveCount(1);
});

// ------------------------------------------------------------------------------------------------ the home page and a booster

for (const [title, category] of [['Mythic+ Dungeons', 'MYTHIC_PLUS'], ['Raid Boosts', 'RAID'], ['PvP Services', 'PVP']]) {
  test(`the card of ${title} opens its category`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await open(page, '/', { user: null, answers: { '/services/categories': CATEGORIES } });

    await page.getByRole('link', { name: title }).click();

    await expect(page).toHaveURL(`/services?category=${category}`);
    await expect(page.getByRole('tab', { selected: true })).toContainText(CATEGORIES.find(({ slug }) => slug === category)!.name);
  });
}

const booster = (n: number) => ({
  id: `b-${n}`, discord_username: `Booster ${n}`, discord_avatar: null, booster_bio: null, booster_specialties: ['raid'], total_completed: 42, average_rating: 4.5,
  is_available: true, badges: [], trust_score: 80, trust_breakdown: null,
});

test('the home page promises no loot, and no button of it leads somewhere else than it says', async ({ page }) => {
  await open(page, '/', { user: null, answers: { '/customer/boosters': Array.from({ length: 8 }, (_, n) => booster(n)) } });
  await expect(page.getByRole('link', { name: /Booster 0/ })).toBeAttached();

  await expect(page.getByText(/guaranteed/i)).toHaveCount(0);
  await expect(page.getByRole('link', { name: /View All.*Boosters/ })).toHaveCount(0);
});

test('a booster with a long name is whole on a phone, in the home page', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, '/', { user: null, answers: { '/customer/boosters': [{ ...booster(1), discord_username: 'Zoë_Ñúñez_with_a_very_long_name' }] } });
  const card = page.getByRole('link', { name: /Zoë_Ñúñez/ });

  await expect(card).toBeAttached();
  const { x, width } = (await card.boundingBox())!;
  expect(x + width).toBeLessThanOrEqual(390);
});

for (const width of SIZES) {
  test(`the profile of a booster says each thing once, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    const who = { ...booster(1), discord_username: 'Zoë_Ñúñez_with_a_very_long_name', booster_specialties: ['mythic_plus', 'raid', 'pvp'] };
    await open(page, '/boosters/b-1', { user: null, answers: { '/customer/boosters/b-1': who, '/customer/boosters/b-1/reviews': { reviews: [], total: 0, page: 1, page_size: 10 } } });
    const main = page.getByRole('main').last();
    await expect(main.getByRole('heading', { level: 1 })).toHaveText(who.discord_username);

    for (const once of ['4.5', '42', 'Mythic+', 'PvP', 'Available']) await expect(main.getByText(once, { exact: true })).toHaveCount(1);
    await expect(main.getByTitle('Available')).toHaveCount(0);
    await expect(main.getByText(/Response Time|N\/A|Specialties/)).toHaveCount(0);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('a new booster is called new once', async ({ page }) => {
  const who = { ...booster(1), total_completed: 0, average_rating: null, trust_score: null, badges: [{ key: 'VERIFIED', name: 'Verified', icon: 'award', description: '' }] };
  await open(page, '/boosters/b-1', { user: null, answers: { '/customer/boosters/b-1': who, '/customer/boosters/b-1/reviews': { reviews: [], total: 0, page: 1, page_size: 10 } } });

  await expect(page.getByText('New Booster', { exact: false })).toHaveCount(1);
  await expect(page.getByText('N/A')).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ what does not exist

const NOTHING = () => ({ status: 404, json: { detail: 'Not found' } });
const NO_ID = () => ({ status: 422, json: { detail: [{ loc: ['path', 'id'], msg: 'Input should be a valid UUID', type: 'uuid_parsing' }] } });
const FAILS = () => ({ status: 503, json: { detail: 'No' } });
const GONE: [string, string, string, string, string][] = [  // what it is, its address, what the API is asked for, and where there are others
  ['Page', '/no-such-page', '', 'Browse Services', '/services'],
  ['Service', '/service/gone?game=game-1', '/services/gone', 'Browse Services', '/services?game=game-1'],
  ['Bundle', '/bundle/gone', '/marketing/bundles/gone', 'Browse Bundles', '/services?category=bundles'],
  ['Booster', '/boosters/gone', '/customer/boosters/gone', 'Browse Services', '/services'],
];
for (const [what, path, asks, others, to] of GONE) {
  for (const width of [390, 1366]) {
    test(`${what} that does not exist has the look of all of them at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      for (const answer of asks ? [NOTHING, NO_ID] : [NOTHING]) {
        await open(page, path, { user: null, answers: asks ? { [asks]: answer } : {} });
        const main = page.getByRole('main');

        await expect(main.getByRole('heading')).toHaveText([`${what} Not Found`]);
        await expect(main.getByText('404', { exact: true })).toBeVisible();
        await expect(main.getByRole('link')).toHaveText(['Back to Home', others]);
        await expect(main.getByRole('link', { name: others })).toHaveAttribute('href', to);
        await expect(page.locator('meta[name="robots"]').last()).toHaveAttribute('content', /noindex/);
        expect(await main.innerText()).not.toMatch(/\p{Extended_Pictographic}/u);
        expect(await fitsTheScreen(page)).toBe(true);
      }
    });
  }
  if (asks) test(`${what} that could not be read is not one that does not exist`, async ({ page }) => {
    await open(page, path, { user: null, answers: { [asks]: FAILS } });

    await expect(page.getByRole('main').getByRole('alert')).toContainText(`We couldn't load this ${what.toLowerCase()}.`);
    await expect(page.getByRole('main').getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(page.getByText('not found')).toHaveCount(0);
  });
}

test('an order that does not exist has it too, with the way to the list of them', async ({ page }) => {
  await open(page, '/lookup?order=WOW-9999', { answers: { '/orders/lookup/WOW-9999': NOTHING } });
  const main = page.getByRole('main');

  await expect(main.getByRole('heading')).toHaveText(['Order Not Found']);
  await expect(main.getByText('404', { exact: true })).toBeVisible();
  await expect(main.getByText('There is no order WOW-9999. Check its number.')).toBeVisible();
  await main.getByRole('link', { name: 'My Orders' }).click();
  await expect(page).toHaveURL('/dashboard');
  await expect(main.getByText('404', { exact: true })).toHaveCount(0);
});

// ------------------------------------------------------------------------------------------------ search engines and shared links

const pages = [...readFileSync('public/sitemap.xml', 'utf8').matchAll(/<loc>https:\/\/infinityboost\.me(\/[^<]*)<\/loc>/g)].map(([, path]) => path);

test('the sitemap has the pages that anybody can open, and each one is there', async ({ page }) => {
  expect(pages).toEqual(expect.arrayContaining(['/', '/services', '/raids', '/join-team', '/affiliate', '/terms', '/privacy', '/legal']));
  for (const path of pages) {
    await open(page, path, { user: null });
    await expect(page.getByRole('main').getByRole('heading', { level: 1 }).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: /not found|sign in first/i })).toHaveCount(0);
    await expect(page).toHaveURL(path);  // one that sends to another is not a page
  }
});

test('the page that is a choice of another one is not in it', () => {
  expect(pages.filter((path) => /advertiser/.test(path))).toEqual([]);
  expect(readFileSync('public/robots.txt', 'utf8')).not.toContain('/become-advertiser');
});

test('the search of the search engines is the one of Services', async ({ page }) => {
  await open(page, '/', { user: null });
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
  const targets = (await page.locator('script[type="application/ld+json"]').allTextContents()).map((text) => JSON.parse(text))
    .filter((about) => about['@type'] === 'WebSite').map((about) => about.potentialAction.target as string);
  expect(targets.length).toBeGreaterThan(1);  // the one of index.html, and the one of the page

  for (const target of targets) {
    const { pathname, search } = new URL(target.replace('{search_term_string}', 'key'));
    await open(page, pathname + search, { user: null });
    await expect(page.getByLabel('Search services')).toHaveValue('key');
  }
});

test('what a search engine and a shared link read of a page has the address of the website that it is in', async ({ page }) => {
  // The one of the setting to sign in, also in what is there before the page is drawn
  const SITE = 'http://127.0.0.1:49321';
  await open(page, `/service/${SERVICE.id}`, { user: null });
  await expect(page.getByRole('heading', { level: 1, name: SERVICE.name })).toBeVisible();

  await expect(page.locator('link[rel="canonical"]').last()).toHaveAttribute('href', `${SITE}/service/${SERVICE.id}`);
  await expect(page.locator('meta[property="og:url"]').last()).toHaveAttribute('content', `${SITE}/service/${SERVICE.id}`);
  const head = await page.locator('head').innerHTML();
  expect(head).toContain(`<link rel="canonical" href="${SITE}/">`);
  expect(head).toContain(`"logo": "${SITE}/icons/icon.svg"`);
  expect(head).not.toMatch(/infinityboost\.me|%SITE_URL%/);
});

test('the address of the website is written once, and it is the one of today when the build does not say another', () => {
  const API = 'https://api.infinityboost.me', SITE = 'https://infinityboost.me';
  expect(siteOf({})).toBe(SITE);
  expect(siteOf({ VITE_DISCORD_REDIRECT_URI: '/auth/callback' })).toBe(SITE);
  expect(siteOf({ VITE_DISCORD_REDIRECT_URI: 'https://boost.example/auth/callback' })).toBe('https://boost.example');

  // The files that the build copies as they are, but for the address
  const [robots, sitemap] = ['robots.txt', 'sitemap.xml'].map((file) => readFileSync(`public/${file}`, 'utf8'));
  const env = { VITE_DISCORD_REDIRECT_URI: 'https://boost.example/auth/callback', VITE_API_URL: 'https://api.boost.example' };
  expect(withItsAddress(robots, {})).toBe(robots);
  // An API that is a path of the website, which is also what the pages call when nobody says another: the list is the one of the website
  for (const url of ['/api', '', undefined]) expect(withItsAddress(robots, { ...env, VITE_API_URL: url })).toContain('Sitemap: https://boost.example/sitemap.xml');
  expect(withItsAddress(robots, env)).toContain('Sitemap: https://api.boost.example/sitemap.xml');
  expect(withItsAddress(sitemap, env)).toContain('<loc>https://boost.example/services</loc>');
  for (const file of [robots, sitemap]) for (const url of [env.VITE_API_URL, '/api', undefined]) expect(withItsAddress(file, { ...env, VITE_API_URL: url })).not.toContain('infinityboost.me');

  // The legal texts are of this website, and name it
  const code = [...readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((file) => !/(LegalNotice|PrivacyPolicy|TermsOfService)\.tsx$/.test(file)).map((file) => `src/${file}`),
    'index.html', 'vite.config.ts', 'serveHeaders.ts', 'site.ts'];
  expect(code.filter((file) => /\.(tsx?|js|html)$/.test(file) && readFileSync(file, 'utf8').includes('infinityboost.me'))).toEqual(['site.ts']);
});

test('nothing that a search engine or a shared link reads sells gold or promises anything', () => {
  // Gold is only how an order is paid. The API has its own (backend/tests/test_seo.py)
  const wrong = /wow gold|gold (boost|raid|payment)|(for|earn) (in-game |wow )?gold|\b(best|fast|safe|legit|reliable|premium|guaranteed?)\b|100%/i;
  const pages = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((path) => /\.tsx$/.test(path)).map((path) => `src/${path}`);
  const said = pages.flatMap((path) => [...readFileSync(path, 'utf8').matchAll(/<SEO\b[\s\S]*?\/>/g)].map(([seo]) => `${path}: ${seo}`));
  expect(said.length).toBeGreaterThan(15);
  expect(said.filter((seo) => wrong.test(seo))).toEqual([]);

  const kinds = ['Mythic+', 'Raids', 'PvP', 'Leveling', 'Achievements', 'Bundles', 'Raid Runs'];
  const index = readFileSync('index.html', 'utf8');
  for (const path of ['index.html', 'public/sitemap.xml', 'public/manifest.json', '../whitelabel/templates/index.html.template', '../whitelabel/tenants/example/tenant.yaml']) {
    const text = readFileSync(path, 'utf8').replace(/<style>[\s\S]*?<\/style>/g, '');
    expect(text.match(wrong), path).toBeNull();
    expect(text.replace(/<!DOCTYPE|<!--/g, '').match(/!/), path).toBeNull();
  }
  // It names what there is, with the names of the shop, and nothing else
  expect([...index.matchAll(/"itemOffered": \{\s*"@type": "Service",\s*"name": "([^"]+)"/g)].map(([, name]) => name)).toEqual(kinds);
  expect([...index.matchAll(/<li>(?:<strong>)?([^<:]+)/g)].map(([, name]) => name)).toEqual([...kinds, ...kinds]);
});

test('the pages, and the picture of a link that is shared, are for Midnight', async ({ page, request }) => {
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((path) => /\.tsx?$/.test(path)).map((path) => `src/${path}`);
  for (const path of [...sources, 'index.html', 'public/sitemap.xml', 'public/robots.txt', 'public/manifest.json']) {
    expect(readFileSync(path, 'utf8'), path).not.toMatch(/war.within|\bTWW\b|before midnight arrives/i);
  }
  for (const path of ['/', '/services']) {
    await open(page, path, { user: null });
    await expect(page.locator('meta[property="og:image"]').last()).toHaveAttribute('content', 'http://127.0.0.1:49321/og-image.png');  // the website of this build
  }
  await page.goto('/');
  await expect(page.getByRole('main')).toContainText('for Midnight');
  const [width, height] = await page.evaluate(async () => {
    const picture = new Image();
    picture.src = '/og-image.png';
    await picture.decode();
    return [picture.naturalWidth, picture.naturalHeight];
  });
  expect([width, height]).toEqual([1200, 630]);  // as the websites that show a link ask for it
});

test('the example of the local demo is in English', () => {
  expect(readFileSync('../local/seed.py', 'utf8')).not.toMatch(/prueba|ficticio|Se vende/);
  expect(readFileSync('src/main.tsx', 'utf8')).not.toMatch(/Cambiar perfil|simulado/);
});
