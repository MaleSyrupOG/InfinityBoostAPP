import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { SCREENS, fitsTheScreen, hasNoPopUp, isOnTheScreen, open } from './shop';

/** Book Order, as `/book-order`: an advertiser says where the character of their customer plays before what they buy, because its price
 *  depends on it. Nothing is chosen for them. The API is mocked. */

const SELLER = {
  id: 'seller-1', discord_id: '1', discord_username: 'Bruno', discord_avatar: null, role: 'advertiser', roles: ['customer', 'advertiser'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const KEY = '00000000-0000-0000-0000-000000000010', ONLY_EU = '00000000-0000-0000-0000-000000000011';
const service = (id: string, name: string, [price_eu, price_us, price_kr, price_tw]: number[]) => ({
  id, name, category: 'MYTHIC_PLUS', description: '', plain_description: null, price_eu, price_us, price_kr, price_tw, is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1,
  role_template: null, game_id: null, created_at: '2026-01-01T00:00:00', estimated_minutes: null, options: [], game: null,
});
const PACKS: Record<string, number> = { eu: 120_000, us: 108_000 };

async function openForm(page: Page, more: Parameters<typeof open>[2] = {}) {
  const server = await open(page, '/advertiser/create', { user: SELLER, answers: {
    '/services': [service(KEY, 'Mythic+ 10', [80_000, 75_000, 0, 0]), service(ONLY_EU, 'Áççentüated Raid', [500_000, 0, 0, 0])],
    '/marketing/bundles': (_, query) => ({ json: { bundles: [{ id: 'pack-1', name: 'Weekly Pack', price: PACKS[query.get('region') ?? ''] ?? 0, items: [], is_available: true }] } }),
    '/advertiser/earnings': { commissions: {}, current_rate: 0.15, current_rate_display: '15%', current_tier: 'Bronze', collects_in: [] },
    'POST /advertiser/orders': { id: 'o-1', order_number: 'WOW-0077', status: 'pending', total_gold: 1, message: '' }, ...more.answers,
  } });
  await expect(page.getByRole('main').getByRole('heading', { name: 'Book Order', level: 1 })).toBeVisible();
  return { ...server, booked: () => server.asked.filter(({ method, path }) => method === 'POST' && path === '/advertiser/orders').map(({ body }) => body) };
}

const box = (page: Page, label: string | RegExp) => page.getByRole('main').getByLabel(label);
const what = (page: Page) => box(page, /^Service or Bundle/), gold = (page: Page) => box(page, 'Total Gold *');
/** Where the character of the customer plays: the options are in sight, as in the form of the customers. */
const one = (page: Page, name: string) => page.getByRole('main').getByRole('radio', { name, exact: true });
const inRegion = (page: Page, name: string) => one(page, name).check(), ofFaction = inRegion;
const missing = (page: Page) => page.getByRole('main').getByText(/^Still to choose:/);
const send = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Book Order' });

async function fillCustomer(page: Page) {
  await box(page, 'Customer Discord ID *').fill('900000000000000555');
  await box(page, 'Character Name *').fill('Thräll');
  await box(page, 'Realm *').fill('Illidan');
}

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`nobody chooses the region nor the faction for them, and what is sold waits for the region, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openForm(page);

    await expect(page).toHaveTitle('Book Order | Infinity Boost');
    const options = page.getByRole('main').getByRole('group').getByRole('radio');
    await expect(options).toHaveCount(6);
    for (const [name, all] of [['Region *', ['EU', 'US', 'KR', 'TW']], ['Faction *', ['Alliance', 'Horde']]] as const) {
      const labels = page.getByRole('group', { name }).locator('label');
      await expect(labels).toHaveText([...all]);
      expect(new Set(await labels.evaluateAll((each) => each.map((label) => label.getBoundingClientRect().top))).size, `${name} in one line`).toBe(1);
    }
    await expect(page.getByRole('main').getByRole('radio', { checked: true })).toHaveCount(0);
    await expect(what(page)).toBeDisabled();
    await expect(what(page).locator('option:checked')).toHaveText('Choose the region first');
    expect((await one(page, 'EU').boundingBox())!.y).toBeLessThan((await what(page).boundingBox())!.y);
    expect(await fitsTheScreen(page)).toBe(true);

    await inRegion(page, 'EU');

    await expect(what(page).locator('option')).toHaveText(['Custom Order', 'Mythic+ 10 (80,000g)', 'Áççentüated Raid (500,000g)', 'Weekly Pack (120,000g)']);
    await expect(what(page)).toBeEnabled();
  });
}

test('a service writes its price as a pack does, and it can still be changed', async ({ page }) => {
  const { booked } = await openForm(page);
  await fillCustomer(page);
  await inRegion(page, 'EU');
  await ofFaction(page, 'Alliance');

  await what(page).selectOption(KEY);
  await expect(gold(page)).toHaveValue('80000');
  await expect(page.getByText('Your commission: 12,000g (15%, Bronze)')).toBeVisible();
  await what(page).selectOption('bundle:pack-1');
  await expect(gold(page)).toHaveValue('120000');
  await what(page).selectOption(KEY);
  await gold(page).fill('70000');
  await send(page).click();

  await expect(page.getByRole('status')).toContainText('WOW-0077');
  expect(booked()).toEqual([expect.objectContaining({ service_id: KEY, region: 'eu', faction: 'alliance', total_gold: 70_000 })]);
  expect(booked()[0]).not.toHaveProperty('expected_price');  // they agreed it with their customer
});

test('another region has other prices: the one that they agreed stays, and the one of the list follows it', async ({ page }) => {
  await openForm(page);
  await inRegion(page, 'EU');
  await what(page).selectOption(KEY);

  await inRegion(page, 'US');
  await expect(what(page).locator('option:checked')).toHaveText('Mythic+ 10 (75,000g)');
  await expect(gold(page)).toHaveValue('75000');
  await expect(what(page).locator('option')).toHaveText(['Custom Order', 'Mythic+ 10 (75,000g)', 'Weekly Pack (108,000g)']);  // the raid is not sold there

  await gold(page).fill('60000');
  await inRegion(page, 'EU');
  await expect(what(page).locator('option:checked')).toHaveText('Mythic+ 10 (80,000g)');
  await expect(gold(page)).toHaveValue('60000');
});

test('a pack is not sent with the price of the region of before, also if the ones of the new region cannot be read', async ({ page }) => {
  let isBack = false;
  const { booked } = await openForm(page, { answers: { '/marketing/bundles': (_, query) => {
    const region = query.get('region') ?? '';
    return region === 'us' && !isBack ? { status: 500, json: { detail: 'No' } }
      : { json: { bundles: [{ id: 'pack-1', name: 'Weekly Pack', price: PACKS[region] ?? 0, items: [], is_available: true }] } };
  } } });
  await fillCustomer(page);
  await ofFaction(page, 'Horde');
  await inRegion(page, 'EU');
  await what(page).selectOption('bundle:pack-1');
  await expect(gold(page)).toHaveValue('120000');

  await inRegion(page, 'US');

  await expect(gold(page)).toHaveValue('');
  await expect(what(page).locator('option:checked')).toHaveText('Weekly Pack');  // it is still what they chose
  await expect(missing(page)).toHaveText('Still to choose: Total Gold');
  await expect(send(page)).toBeDisabled();
  await expect(page.getByText("We couldn't load the bundles of this region.")).toBeVisible();
  await expect(gold(page)).toHaveValue('');
  expect(booked()).toEqual([]);

  isBack = true;
  await page.getByRole('main').getByRole('button', { name: 'Try again' }).click();
  await expect(gold(page)).toHaveValue('108000');
  await expect(what(page).locator('option:checked')).toHaveText('Weekly Pack (108,000g)');
  await send(page).click();
  await expect(page.getByRole('status')).toContainText('WOW-0077');
  expect(booked()).toEqual([expect.objectContaining({ bundle_id: 'pack-1', region: 'us', total_gold: 108_000 })]);
});

test('the same price in the two regions is written too', async ({ page }) => {
  await openForm(page, { answers: { '/services': [service(KEY, 'Mythic+ 10', [80_000, 80_000, 0, 0])] } });
  await inRegion(page, 'EU');
  await what(page).selectOption(KEY);
  await expect(gold(page)).toHaveValue('80000');

  await inRegion(page, 'US');

  await expect(gold(page)).toHaveValue('80000');
});

test('a service that is on sale has the price of the website', async ({ page }) => {
  const sale = {
    id: 'sale-1', name: 'Weekend', discount_type: 'percentage', discount_value: 25, applies_to: 'services', category: null, service_ids: [KEY], starts_at: '2026-01-01T00:00:00',
    ends_at: '2126-01-01T00:00:00', is_active: true,
  };
  await openForm(page, { answers: { '/marketing/flash-sales': { flash_sales: [{ ...sale, id: 'sale-0', service_ids: null, applies_to: 'all', ends_at: '2026-01-02T00:00:00' }, sale] } } });
  await inRegion(page, 'EU');

  await expect(what(page).locator('option')).toHaveText(['Custom Order', 'Mythic+ 10 (60,000g)', 'Áççentüated Raid (500,000g)', 'Weekly Pack (120,000g)']);
  await what(page).selectOption(KEY);
  await expect(gold(page)).toHaveValue('60000');
});

test('a sale that ended while they booked says it, and its service has its whole price', async ({ page }) => {
  const why = 'The sale of this service has ended. The price is now 80,000g. Please check it and order again.';
  const sale = {
    id: 'sale-1', name: 'Weekend', discount_type: 'percentage', discount_value: 25, applies_to: 'services', category: null, service_ids: [KEY], starts_at: '2026-01-01T00:00:00',
    ends_at: '2126-01-01T00:00:00', is_active: true,
  };
  let sales = [sale];
  const { booked } = await openForm(page, { answers: {
    '/marketing/flash-sales': () => ({ json: { flash_sales: sales } }),
    'POST /advertiser/orders': ({ expected_price }: { expected_price?: number }) => {
      if (expected_price === 80_000) return { json: { id: 'o-1', order_number: 'WOW-0077', status: 'pending', total_gold: 80_000, message: '' } };
      sales = [];
      return { status: 409, json: { detail: why } };
    },
  } });
  await fillCustomer(page);
  await inRegion(page, 'EU');
  await ofFaction(page, 'Horde');
  await what(page).selectOption(KEY);
  await expect(gold(page)).toHaveValue('60000');
  await send(page).click();

  await expect(page.getByText(why)).toBeVisible();
  await expect(gold(page)).toHaveValue('80000');
  await send(page).click();
  await expect(page.getByRole('status')).toContainText('WOW-0077');
  expect(booked().map(({ total_gold, expected_price }) => [total_gold, expected_price])).toEqual([[60_000, 60_000], [80_000, 80_000]]);
});

test('what is not sold in the new region is taken off', async ({ page }) => {
  await openForm(page);
  await inRegion(page, 'EU');
  await what(page).selectOption(ONLY_EU);

  await inRegion(page, 'US');

  await expect(page.getByText('Áççentüated Raid is not for sale in US')).toBeVisible();
  await expect(what(page)).toHaveValue('');
  await expect(gold(page)).toHaveValue('');
});

test('what is missing is said over the button, which waits for it, and after an order it asks for all of it again', async ({ page }) => {
  const { booked } = await openForm(page);
  await expect(missing(page)).toHaveText('Still to choose: Customer Discord ID, Region, Faction, Character Name, Realm, Total Gold');
  await fillCustomer(page);
  await gold(page).fill('50000');
  await expect(missing(page)).toHaveText('Still to choose: Region, Faction');
  await expect(send(page)).toBeDisabled();
  await inRegion(page, 'KR');
  await ofFaction(page, 'Horde');
  await expect(missing(page)).toHaveCount(0);
  await box(page, /^Custom Service Name/).fill('A level');
  await send(page).click();

  await expect(page.getByRole('status')).toContainText('WOW-0077');
  expect(booked()).toEqual([expect.objectContaining({ service_name: 'A level', region: 'kr', faction: 'horde', total_gold: 50_000 })]);
  for (const what of [box(page, 'Customer Discord ID *'), gold(page), box(page, 'Character Name *')]) await expect(what).toHaveValue('');
  await expect(page.getByRole('main').getByRole('radio', { checked: true })).toHaveCount(0);
  await expect(what(page)).toBeDisabled();
});

test('a custom order has a box for its name, and what is in the list has none', async ({ page }) => {
  const { booked } = await openForm(page);
  const name = box(page, /^Custom Service Name/);
  await expect(name).toHaveCount(0);  // the menu waits for the region
  await inRegion(page, 'EU');
  const example = 'e.g., Mythic+ 10, Arena 2v2';  // a raid is only sold in its runs
  await expect(name).toHaveAttribute('placeholder', example);
  // And /book-order asks for it with the same one
  expect(readFileSync('../bot/cogs/advertiser.py', 'utf8').match(/label="Service Description",\s+placeholder="(.+?)"/)![1]).toBe(example);

  for (const id of [KEY, 'bundle:pack-1']) {
    await what(page).selectOption(id);
    await expect(name).toHaveCount(0);
  }
  await expect(page.getByRole('main')).not.toContainText('[BUNDLE]');
  await fillCustomer(page);
  await ofFaction(page, 'Horde');
  await send(page).click();
  await expect(page.getByRole('status')).toContainText('WOW-0077');
  expect(booked()).toEqual([expect.objectContaining({ bundle_id: 'pack-1', service_name: '[BUNDLE] Weekly Pack' })]);
});

test('the ID of a customer says where it is, who can have an order and how it is written', async ({ page }) => {
  await openForm(page);
  const id = box(page, 'Customer Discord ID *'), hint = page.locator(`[id="${await id.getAttribute('aria-describedby')}"]`);
  await expect(hint).toContainText('In Discord, right-click the person and choose Copy User ID.');
  await expect(hint).toContainText('turn on Developer Mode in User Settings > Advanced');
  await expect(hint).toContainText('in our server');
  await expect(hint).toContainText('17 to 20 digits');

  await id.fill('12345');
  await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);  // they are still writing it
  await id.blur();
  // What is wrong with this one: how one is written is under the box already
  await expect(page.getByRole('main').getByRole('alert')).toHaveText('This one has 5 digits');
  await id.fill('Thräll');
  await expect(page.getByRole('main').getByRole('alert')).toHaveText('It can only have digits');
  await expect(missing(page)).toContainText('Customer Discord ID');
  await id.fill('900000000000000555');
  await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
  await expect(missing(page)).not.toContainText('Customer Discord ID');
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`what was booked is said once, at the top of the page, with who has to pay it, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openForm(page);
    await fillCustomer(page);
    await inRegion(page, 'EU');
    await ofFaction(page, 'Alliance');
    await what(page).selectOption(KEY);
    await send(page).click();

    const says = page.getByRole('status');
    await expect(says).toHaveText('Order WOW-0077 is booked. Now your customer has to pay it.');
    await isOnTheScreen(says.getByRole('link', { name: 'WOW-0077' }));
    await isOnTheScreen(page.getByRole('heading', { name: 'Book Order', level: 1 }));
    await expect(says.getByRole('link')).toHaveAttribute('href', '/lookup?order=WOW-0077');
    await hasNoPopUp(page);
  });
}

test('why an order was not booked stays next to the button, with what they wrote', async ({ page }) => {
  await openForm(page, { answers: { 'POST /advertiser/orders': () => ({ status: 400, json: { detail: 'Your customer is not in our Discord server' } }) } });
  await fillCustomer(page);
  await inRegion(page, 'EU');
  await ofFaction(page, 'Alliance');
  await gold(page).fill('50000');
  await send(page).click();

  await expect(page.getByRole('main').getByRole('alert')).toHaveText('Your customer is not in our Discord server');
  await expect(box(page, 'Character Name *')).toHaveValue('Thräll');
  await hasNoPopUp(page);
});

test('every box is one of the design', async ({ page }) => {
  await openForm(page);
  await inRegion(page, 'EU');
  for (const it of await page.getByRole('main').locator('form').locator('input:not([type="radio"]), select, textarea').all()) await expect(it).toHaveClass(/(^|\s)(input|select)(\s|$)/);
  await expect(send(page)).toHaveClass(/btn-primary/);
});
