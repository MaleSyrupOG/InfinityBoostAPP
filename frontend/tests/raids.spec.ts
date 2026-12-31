import { expect, test, type Page } from '@playwright/test';
import { ABYSS_NAME, inDays, RAID, RUN } from './raids-data';

/** The raid runs that anybody can see, and the raid in the catalogue: it says "from" and leads to its runs, because nobody orders
 *  one on its own. The API is mocked. Where the prices come from and who can sell a raid is in the tests of the backend. */

const CUSTOMER = {
  id: 'user-001', discord_id: '123456789', discord_username: 'Carla', discord_avatar: null, role: 'customer', roles: ['customer'],
  is_guild_member: true,
};
const GAME = { id: 'wow', name: 'World of Warcraft', slug: 'wow', subtitle: null, is_active: true, image_url: null, categories: null };
const KEY = {
  ...RAID, id: '00000000-0000-4000-8000-000000000010', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', price_eu: 50000, raid_max_players: null, raid_prices: [],
};
const CATEGORIES = [
  { name: 'Mythic+', slug: 'MYTHIC_PLUS', icon: '🔑', service_count: 1 }, { name: 'Raids', slug: 'RAID', icon: '⚔️', service_count: 1 },
];

/** Opens a page. `answers` is read at each request, so a test can change what the API says. */
async function open(page: Page, path: string, answers: Record<string, unknown> = {}, isSignedIn = false) {
  const asked: string[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  if (isSignedIn) await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  const known: Record<string, unknown> = {
    ...(isSignedIn ? { '/auth/me': CUSTOMER, '/customer/discount-preview': { discount_percentage: 5, tier_display: 'Gold', color: '#fff' } } : {}),
    '/games': [GAME], '/services/categories': CATEGORIES, '/services': [KEY, RAID], [`/services/${RAID.id}`]: RAID, '/raids': [RUN], '/raids/12': RUN,
    '/marketing/bundles': { bundles: [] }, '/marketing/flash-sales': { flash_sales: [] },
    [`/marketing/flash-sales/for-service/${RAID.id}`]: { has_sale: false, sale: null },
  };
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, search } = new URL(route.request().url());
    asked.push(pathname + search);
    const answer = answers[pathname] ?? known[pathname];
    if (typeof answer === 'number') return route.fulfill({ status: answer, json: { detail: 'No' } });
    await route.fulfill(answer ? { json: answer } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return asked;
}

const fitsTheScreen = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
/** How this browser writes a moment of the API, with its zone. */
const moment = (page: Page, value: string) => page.evaluate((at) => new Date(`${at}Z`).toLocaleString('en-US', {
  weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
}), value);

// ------------------------------------------------------------------------------------------- the runs

test.describe('in Madrid', () => {
  test.use({ timezoneId: 'Europe/Madrid' });

  test('the list says when each run is on the clock of whoever reads it, and what is left', async ({ page }) => {
    await open(page, '/raids', { '/raids': [RUN, { ...RUN, number: 13, name: 'RUN-13', region: 'us', armor: null, seats_left: 0, sales: 'closed' }] });
    const first = page.getByRole('article', { name: 'RUN-12' });

    await expect(first).toContainText(ABYSS_NAME);
    const when = await moment(page, RUN.start_at);
    expect(when).toMatch(/(08|09):00 PM GMT\+[12]$/);
    await expect(first.getByText(when, { exact: true })).toBeVisible();
    await expect(first).toContainText('6 of 8 seats left · Plate');
    await expect(first).toContainText('400,000g');
    await expect(first).not.toContainText('Sales closed');
    await expect(page.getByRole('article', { name: 'RUN-13' })).toContainText('Sales closed · Full');
    await first.getByRole('link', { name: 'See RUN-12' }).click();
    await expect(page).toHaveURL('/raids/12');
  });
});

test('the runs of one region, and of one raid', async ({ page }) => {
  const asked = await open(page, `/raids?raid=${RAID.id}`, { '/raids': [RUN, { ...RUN, number: 13, name: 'RUN-13', region: 'us' }] });
  await expect(page.getByRole('article')).toHaveCount(2);
  expect(asked).toContain(`/raids?service_id=${RAID.id}`);

  await page.getByRole('group', { name: 'Region' }).getByRole('button', { name: 'US' }).click();
  await expect(page.getByRole('article')).toHaveCount(1);
  await expect(page.getByRole('article', { name: 'RUN-13' })).toBeVisible();
  await page.getByRole('button', { name: 'KR' }).click();
  await expect(page.getByText('No runs match this right now.')).toBeVisible();
  await page.getByRole('link', { name: 'See every run' }).click();
  await expect(page).toHaveURL('/raids');
});

test('no runs, and runs that cannot be read', async ({ page }) => {
  const answers: Record<string, unknown> = { '/raids': 500 };
  await open(page, '/raids', answers);
  await expect(page.getByRole('alert')).toContainText("We couldn't load the raid runs.", { timeout: 15_000 });

  answers['/raids'] = [];
  await page.getByRole('button', { name: 'Try again' }).click();

  await expect(page.getByRole('heading', { name: 'No Runs Scheduled' })).toBeVisible();
});

test('a run says everything that it sells, and its button asks for an account', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12': {
    ...RUN, sale: { name: 'Weekend', ends_at: inDays(2) }, sells: [{ ...RUN.sells[0], price: 1080000 }, ...RUN.sells.slice(1)],
  } });

  await expect(page.getByRole('heading', { level: 1, name: ABYSS_NAME })).toBeVisible();
  const facts = page.getByRole('region', { name: 'The run' });
  await expect(facts).toContainText(await moment(page, RUN.start_at));
  await expect(facts).toContainText('~2h 30m');
  await expect(facts).toContainText('6 of 8 left');
  // What is promised is who gets it, and never that all the loot will be plate
  await expect(facts).toContainText('All the plate that drops is for the customers');
  await expect(facts).toContainText(`Until ${await moment(page, RUN.cancel_until)}`);
  const vip = page.getByRole('region', { name: 'Seats', exact: true }).getByRole('listitem').first();
  await expect(vip).toContainText('1,200,000g');
  await expect(vip).toContainText('1,080,000g');
  await expect(vip).toContainText('2 left');
  const item = page.getByRole('region', { name: 'On Top of a Seat' });
  await expect(item).toContainText('+ 200,000g');
  await expect(item).toContainText('Sold out');
  await expect(page.getByText(/Weekend: the seats are on sale until/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in to buy a seat' })).toBeEnabled();
});

test('a run is read again every 30 seconds', async ({ page }) => {
  await page.clock.install();
  const answers: Record<string, unknown> = {};
  await open(page, '/raids/12', answers);
  await expect(page.getByText('6 of 8 left')).toBeVisible();

  answers['/raids/12'] = { ...RUN, seats_left: 5 };
  await page.clock.fastForward(31_000);

  await expect(page.getByText('5 of 8 left')).toBeVisible();
});

test('a run that is over says it, and sells nothing', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12': { ...RUN, status: 'cancelled', sales: 'closed' } });

  await expect(page.getByText('Cancelled', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /Buy a seat|Sign in to buy|Sales closed/ })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Seats', exact: true })).toHaveCount(0);
  const facts = page.getByRole('region', { name: 'The run' });
  await expect(facts).toContainText(await moment(page, RUN.start_at));
  await expect(facts).not.toContainText('of 8');  // nothing is left of it, and nobody gets its loot
  await expect(facts).not.toContainText('Loot');
});

test('the sales of a run can be closed, and its limit to cancel can have passed', async ({ page }) => {
  await open(page, '/raids/12', { '/raids/12': { ...RUN, sales: 'closed', cancel_until: '2026-01-01T10:00:00' } });

  await expect(page.getByRole('button', { name: 'Sales closed' })).toBeDisabled();
  await expect(page.getByText('A seat can no longer be cancelled for gold')).toBeVisible();
});

for (const path of ['/raids/99', '/raids/none', '/raids/0']) {
  test(`${path} is no run`, async ({ page }) => {
    await open(page, path);

    await expect(page.getByRole('heading', { name: 'Run Not Found' })).toBeVisible();
    await page.getByRole('link', { name: 'See the Runs' }).click();
    await expect(page.getByRole('article', { name: 'RUN-12' })).toBeVisible();
  });
}

test('a run is found by its name too, and goes back to the raids of the shop', async ({ page }) => {
  await open(page, '/raids/RUN-12');
  await expect(page.getByRole('heading', { level: 1, name: ABYSS_NAME })).toBeVisible();

  await page.getByRole('link', { name: '← Services' }).click();
  await expect(page).toHaveURL('/services?category=RAID');
  await expect(page.getByRole('tab', { selected: true })).toContainText('Raids');
});

for (const width of [768, 820, 1024, 1280]) {
  for (const who of ['a visitor', 'an admin']) {
    test(`the header fits for ${who} at ${width} pixels`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      const admin = {
        ...CUSTOMER, discord_username: 'Ñandúcórreve'.repeat(3).slice(0, 32), discord_avatar: '/logo.webp', role: 'admin', roles: ['customer', 'admin'],
        is_owner: true, has_seen_walkthrough: true,
      };
      await open(page, '/raids', { '/auth/me': admin }, who === 'an admin');
      await expect(page.getByRole('article', { name: 'RUN-12' })).toBeVisible();
      const header = page.getByRole('banner'), links = header.getByRole('navigation').getByRole('link');
      const account = header.getByRole('button', { name: who === 'an admin' ? admin.discord_username : 'Sign in with Discord' });
      const isInTheHeader = width >= 1024;  // on a tablet the links are in the menu, and the account stays
      await expect(links).toHaveCount(!isInTheHeader ? 0 : who === 'an admin' ? 7 : 4);

      const row = [header.getByText('Boost', { exact: true }), ...await links.all(), ...(who === 'an admin' ? [header.getByRole('button', { name: 'Notifications' })] : []), account];
      const boxes = await Promise.all(row.map(async (one) => (await one.boundingBox())!));
      for (const [n, box] of boxes.entries()) {
        expect(box.height).toBeLessThanOrEqual(48);
        if (n > 0) expect(box.x, `${n} starts after the one before it`).toBeGreaterThanOrEqual(boxes[n - 1].x + boxes[n - 1].width);
      }
      for (const box of boxes.slice(1, 1 + await links.count())) expect(box.height).toBeLessThan(30);  // in one line
      expect(await fitsTheScreen(page)).toBe(true);
      if (isInTheHeader) return;
      await header.getByRole('button', { name: 'Toggle menu' }).click();
      await links.filter({ hasText: /^Affiliate$/ }).click();
      await expect(page).toHaveURL('/affiliate');
    });
  }
}

test('the longest names fit in a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const long = 'Ésta-es-la-raid-con-el-nombre-más-largo-que-cabe-en-la-columna'.padEnd(100, 'ñ');
  const run = {
    ...RUN, service: { ...RUN.service, name: long, description: long.repeat(3) },
    sells: Array.from({ length: 40 }, (_, n) => ({ ...RUN.sells[n % 3], id: `l-${n}`, name: long, description: long, price: 999999999, full_price: 999999999 })),
  };
  await open(page, '/raids', { '/raids': [run], '/raids/12': run });
  await expect(page.getByRole('article', { name: 'RUN-12' })).toBeVisible();
  expect(await fitsTheScreen(page)).toBe(true);

  await page.getByRole('link', { name: 'See RUN-12' }).click();
  await expect(page.getByRole('region', { name: 'Seats', exact: true })).toBeVisible();
  expect(await fitsTheScreen(page)).toBe(true);
});

// --------------------------------------------------------------------------------- the raid in the catalogue

for (const isSignedIn of [false, true]) {
  test(`the catalogue says "From" and leads to the runs, ${isSignedIn ? 'signed in' : 'without an account'}`, async ({ page }) => {
    await open(page, '/services?game=wow', {}, isSignedIn);
    const raid = page.getByRole('article', { name: new RegExp(ABYSS_NAME) });

    await expect(raid).toContainText(/Price in EU\s*From\s*400,000g|Price in EU\s*400,000g\s*From/);
    await expect(raid.getByRole('button')).toHaveCount(0);  // nothing to order here
    const other = page.getByRole('article', { name: /Mythic\+ 10/ });
    await expect(other).not.toContainText(/from/i);
    await expect(other.getByRole('button', { name: isSignedIn ? 'Order' : 'Sign In to Order' })).toBeVisible();

    await raid.getByRole('link', { name: 'See Runs' }).click();
    await expect(page).toHaveURL(`/raids?raid=${RAID.id}`);
  });
}

test('the page of a raid shows its price list and leads to its runs', async ({ page }) => {
  await open(page, `/service/${RAID.id}?order=true`, {}, true);

  await expect(page.getByText('Price in EU')).toBeVisible();
  await expect(page.getByText(/^From\s*380,000g$/)).toBeVisible();  // 5% off, with their tier
  const list = page.getByRole('region', { name: 'What the Runs Sell' });
  await expect(list.getByRole('listitem')).toHaveCount(3);  // what is off is not sold
  await expect(list).toContainText('+ 200,000g');
  await expect(list).not.toContainText('Old type');
  await expect(page.getByRole('dialog')).toHaveCount(0);  // the window of the orders never opens for a raid
  await expect(page.getByRole('button', { name: /Order Now/ })).toHaveCount(0);

  await page.getByRole('button', { name: 'US region' }).click();
  await expect(list.getByRole('listitem')).toHaveCount(2);  // Shared loot has no price there
  await page.getByRole('link', { name: 'See the Runs' }).click();
  await expect(page).toHaveURL(`/raids?raid=${RAID.id}`);
});

test('a raid without a seat for a region says it, and not that it costs nothing', async ({ page }) => {
  const sale = { id: 's-1', name: 'Weekend', discount_type: 'percentage', discount_value: 10, applies_to: 'all', is_active: true, starts_at: inDays(-1), ends_at: inDays(2) };
  const raid = { ...RAID, price_eu: 0, raid_prices: [{ ...RAID.raid_prices[0], price_eu: 0 }] };
  await open(page, `/service/${RAID.id}`, { [`/services/${RAID.id}`]: raid, [`/marketing/flash-sales/for-service/${RAID.id}`]: { has_sale: true, sale } }, true);

  await expect(page.getByText('No seat is listed for EU. A run there can have its own price.')).toBeVisible();
  await expect(page.getByText(/^0g$|^From|% off|tier saves you/)).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'See the Runs' })).toBeVisible();

  await page.getByRole('button', { name: 'US region' }).click();
  await expect(page.getByText('Price in US')).toBeVisible();
  await expect(page.getByText(/^From/)).toBeVisible();
  await expect(page.getByText(/^No seat is listed/)).toHaveCount(0);
});

test('a sale lowers the seats of the page and not the items', async ({ page }) => {
  const sale = { id: 's-1', name: 'Weekend', discount_type: 'percentage', discount_value: 10, applies_to: 'all', is_active: true, starts_at: inDays(-1), ends_at: inDays(2) };
  await open(page, `/service/${RAID.id}`, { [`/marketing/flash-sales/for-service/${RAID.id}`]: { has_sale: true, sale } });
  const list = page.getByRole('region', { name: 'What the Runs Sell' });

  await expect(list).toContainText('1,080,000g');
  await expect(list).toContainText('360,000g');
  await expect(list).toContainText('+ 200,000g');
});
