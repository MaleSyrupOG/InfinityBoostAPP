import { readFileSync, readdirSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LONG, manyOfEach, nothingYet } from './panel-lists-data';
import { BUNDLE, SCREENS, SERVICE, fitsTheScreen, open } from './shop';

declare const Buffer: { from(text: string, how: 'base64'): any };

/** The catalogue as the admins write it, the partners and Bulk Import: something is On or Off, what is created is created everywhere, a picture is an
 *  image, and no form has a word of a programmer. And what every page of the panel does in one way. The API is mocked. */

const BOSS = { ...ADMIN, is_owner: true };
const main = (page: Page) => page.getByRole('main');
const go = (page: Page, path: string, more: object = {}, all: object = manyOfEach().answers) => open(page, path, { user: BOSS, answers: { ...all, ...CATALOG, ...more } });
const notice = (page: Page) => page.locator('[data-sonner-toast]').first();
const dialog = (page: Page, name?: string) => page.getByRole('dialog', name ? { name, exact: true } : undefined);

const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==', 'base64');
const IMAGE = { name: 'one.png', mimeType: 'image/png', buffer: PNG };
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: 'Midnight', description: 'The game', is_active: true, sort_order: 0, service_count: 1, image_url: null as string | null, categories: [] };
const KEY = { ...SERVICE, price_eu: 80000, price_us: 85000, price_kr: 50000, price_tw: 1_250_000 };
const RAID = { ...SERVICE, id: 'raid-1', name: 'Heroic Raid', category: 'RAID', raid_max_players: 20, price_eu: 120000, price_us: 0, price_kr: 0, price_tw: 0, raid_prices: [] };
const PACK = { ...BUNDLE, price_eu: 80000, price_us: 0, price_kr: 0, price_tw: 0 };
const SALE = {
  id: 'sale-1', name: 'Winter Sale', description: null, banner_image_url: null, discount_type: 'percentage', discount_value: 15, applies_to: 'all', category: null, service_ids: null, starts_at: '2026-12-01T10:00:00',
  ends_at: '2126-12-01T10:00:00', is_active: true, max_uses: null, times_used: 0, show_on_homepage: true, homepage_priority: 0,
};
const PARTNER = { id: 'p-1', name: 'Community XYZ', permissions: ['catalog:read', 'orders:create'], rate_limit_per_minute: 60, max_unpaid_orders: 20, is_active: true, created_at: '2026-12-01T10:00:00', revoked_at: null, last_used_at: null, order_count: 3, unpaid_orders: 1 };
const CATALOG = {
  '/games/all': [GAME], '/services/all': [KEY, RAID], '/marketing/bundles/all': { bundles: [PACK] }, '/marketing/flash-sales/all': { flash_sales: [SALE] }, '/admin/partners': [PARTNER],
};

/** What the catalogue has: where it is, what it is called, and its route in the API. */
const THINGS = [
  { what: 'Game', path: '/admin/catalog/games', name: GAME.name, api: '/games/game-1', part: '/games' },
  { what: 'Service', path: '/admin/catalog/services', name: KEY.name, api: `/services/${KEY.id}`, part: '/services' },
  { what: 'Bundle', path: '/admin/catalog/bundles', name: PACK.name, api: '/marketing/bundles/bundle-1', part: '/marketing/bundles' },
  { what: 'Flash Sale', path: '/admin/catalog/bundles', name: SALE.name, api: '/marketing/flash-sales/sale-1', part: '/marketing/flash-sales' },
];
const cardOf = (page: Page, name: string) => main(page).getByRole('article', { name, exact: true });

for (const { what, path, name, api } of THINGS) {
  test(`a ${what.toLowerCase()} is On or Off, and the notice says which`, async ({ page }) => {
    const { asked } = await go(page, path, { [`PUT ${api}`]: {}, [`PATCH ${api}`]: {} });
    const card = cardOf(page, name);

    await expect(card.getByText('On', { exact: true })).toBeVisible();
    await card.getByRole('button', { name: 'Turn Off' }).click();
    await expect(notice(page)).toHaveText(new RegExp(`^${what[0]}${what.slice(1).toLowerCase()} turned off$`));
    expect(asked.find(({ method }) => ['PUT', 'PATCH'].includes(method))!.body).toEqual({ is_active: false });
    await expect(main(page).getByText(/disable|enable|inactive|^active$/i)).toHaveCount(0);
  });

  test(`Create ${what} is called the same in its button, in its form and in its notice, and it is first on a phone`, async ({ page }) => {
    await page.setViewportSize(SCREENS['a phone']);
    await go(page, path);
    const button = main(page).getByRole('button', { name: `Create ${what}`, exact: true });

    await expect(button.locator('svg')).toBeVisible();
    await expect(button).not.toContainText('+');
    const { width } = (await button.boundingBox())!;
    expect(width).toBeGreaterThan(300);
    await button.click();
    const form = dialog(page, `Create ${what}`);
    await expect(form.getByRole('button', { name: `Create ${what}`, exact: true })).toBeVisible();
    if (what !== 'Flash Sale') await expect(form).toContainText('You can add an image once it is saved.');
    // Every box has its name
    for (const box of await form.locator('input:not([type=hidden]), select, textarea').filter({ visible: true }).all()) {
      expect(await box.evaluate((one: HTMLInputElement) => !!one.labels?.length || !!one.getAttribute('aria-label')), await box.evaluate((one) => one.outerHTML.slice(0, 120))).toBe(true);
    }
    await expect(form).not.toContainText(/backend|frontend|scope|jargon|active/i);
  });
}

test('of a list with something off, what is off is grey and not a failure', async ({ page }) => {
  await go(page, '/admin/catalog/services', { '/services/all': [{ ...KEY, is_active: false }] });
  const card = cardOf(page, KEY.name);

  await expect(card.getByText('Off', { exact: true })).toHaveClass(/text-gray-400/);
  await expect(card.getByRole('button', { name: 'Turn On' })).toBeVisible();
});

test('a service that is turned off says which bundles are not sold without it', async ({ page }) => {
  await go(page, '/admin/catalog/services', { [`PUT /services/${KEY.id}`]: { ...KEY, affected_bundles: [{ id: 'b', name: 'Weekly Pack' }] } });
  await cardOf(page, KEY.name).getByRole('button', { name: 'Turn Off' }).click();

  await expect(notice(page)).toContainText('Service turned off');
  await expect(notice(page)).toContainText('1 bundle has it, and is not in the shop meanwhile: Weekly Pack');
});

for (const { what, path, name, api } of THINGS.slice(0, 3)) {
  test(`the image of a ${what.toLowerCase()} goes up and comes off with the same words, also when it fails`, async ({ page }) => {
    let image: string | null = null, isBroken = false;
    const now = () => ({ image_url: image });
    await page.route('https://pictures.test/**', (route) => route.fulfill({ contentType: 'image/png', body: PNG }));
    await go(page, path, {
      '/games/all': () => ({ json: [{ ...GAME, ...now() }] }), '/services/all': () => ({ json: [{ ...KEY, ...now() }] }), '/marketing/bundles/all': () => ({ json: { bundles: [{ ...PACK, ...now() }] } }),
    });
    // A file is not JSON, which is what the answers of the others read
    await page.route((url) => url.pathname === `${api}/image`, async (route) => {
      if (isBroken) return route.fulfill({ status: 500, json: { detail: 'The disk is full' } });
      image = route.request().method() === 'POST' ? 'https://pictures.test/a.png' : null;
      return route.fulfill({ json: now() });
    });
    await cardOf(page, name).getByRole('button', { name: 'Edit' }).click();
    const form = dialog(page);
    await expect(form).not.toContainText('once it is saved');

    await form.getByLabel('Upload Image').setInputFiles(IMAGE);
    await expect(notice(page)).toHaveText('Image uploaded');
    await expect(form.getByRole('img', { name })).toBeVisible();
    isBroken = true;
    for (const [does, says] of [[() => form.getByLabel('Replace Image').setInputFiles(IMAGE), 'Failed to upload the image'], [async () => {
      await form.getByRole('button', { name: 'Remove Image' }).click();
      await page.getByRole('alertdialog', { name: 'Remove Image' }).getByRole('button', { name: 'Remove Image' }).click();
    }, 'Failed to remove the image']] as const) {
      await does();
      await expect(notice(page)).toContainText(says);
      await expect(notice(page)).toContainText('The disk is full');
    }
    await expect(form.getByRole('img', { name })).toBeVisible();  // it is still there
    isBroken = false;
    await form.getByRole('button', { name: 'Remove Image' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: 'Remove Image' }).click();
    await expect(notice(page)).toHaveText('Image removed');
    await expect(form.getByRole('img', { name })).toHaveCount(0);
  });
}

test('while the image of a card goes up the card says it, and nobody sends another one', async ({ page }) => {
  let answer = () => {};
  const waits = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('https://pictures.test/**', (route) => route.fulfill({ contentType: 'image/png', body: PNG }));
  await go(page, '/admin/catalog/games', { '/games/all': [{ ...GAME, image_url: 'https://pictures.test/a.png' }] });
  await page.route((url) => url.pathname === '/games/game-1/image', async (route) => { await waits; await route.fulfill({ json: {} }); });
  const card = cardOf(page, GAME.name);

  await card.getByLabel('Replace the image of Retail').setInputFiles(IMAGE);
  await expect(card.getByRole('status')).toHaveText('Uploading...');
  await expect(card.locator('input[type=file]')).toHaveCount(0);
  await expect(card.getByRole('button', { name: 'Remove the image of Retail' })).toHaveCount(0);
  answer();
  await expect(notice(page)).toHaveText('Image uploaded');
  await expect(card.getByRole('button', { name: 'Remove the image of Retail' })).toBeVisible();
});

for (const width of [390, 768, 1024, 1366]) {
  test(`the days of a sale and of a bundle are whole in their boxes at ${width} pixels`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const what of ['Bundle', 'Flash Sale']) {
      await go(page, '/admin/catalog/bundles');
      await main(page).getByRole('button', { name: `Create ${what}`, exact: true }).click();
      for (const name of [/^Start Time/, /^End Time/]) expect((await dialog(page).getByLabel(name).boundingBox())!.width, what).toBeGreaterThan(215);
    }
  });
}

for (const width of [768, 1024, 1366]) {
  test(`the main button of a page is at the end of its line at ${width} pixels, also where its filters do not fit in one`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const [path, name] of [['/admin/catalog/services', 'Create Service'], ['/admin/catalog/bundles', 'Create Bundle'], ['/admin/orders', 'Create Order'], ['/admin/system/partners', 'Create Partner']]) {
      await go(page, path);
      const button = main(page).getByRole('button', { name, exact: true });
      await expect(button).toBeVisible();
      const { right, edge } = await button.evaluate((one) => {
        const card = one.closest('.card') ?? document.querySelector('main .card')!, itself = card.contains(one);
        return { right: one.getBoundingClientRect().right, edge: card.getBoundingClientRect().right - (itself ? parseFloat(getComputedStyle(card).paddingRight) + parseFloat(getComputedStyle(card).borderRightWidth) : 0) };
      });
      expect(Math.abs(edge - right), path).toBeLessThanOrEqual(1);
    }
  });
}

test('Services says that there are none, and that none matches, with the way back', async ({ page }) => {
  await go(page, '/admin/catalog/services', { '/services/all': [] });
  await expect(main(page).getByRole('heading', { name: 'No Services Yet' })).toBeVisible();

  await page.unrouteAll({ behavior: 'ignoreErrors' });
  await go(page, '/admin/catalog/services', { '/services/all': [{ ...KEY, game_id: 'game-1' }] });
  await main(page).getByRole('combobox', { name: 'Game' }).selectOption('Unassigned');
  await expect(main(page).getByRole('heading', { name: 'No Services Match Your Filters' })).toBeVisible();
  await main(page).getByRole('button', { name: 'Clear Filters' }).click();
  await expect(main(page).getByRole('article')).toHaveCount(1);
});

test('a price does not break in two, and the one of a raid says from where it starts', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await go(page, '/admin/catalog/services');

  await expect(cardOf(page, KEY.name)).toContainText('EU 80,000g · US 85,000g · KR 50,000g · TW 1,250,000g');
  await expect(cardOf(page, RAID.name)).toContainText('EU from 120,000g');
  for (const price of ['EU 80,000g', 'KR 50,000g', 'TW 1,250,000g']) {
    expect(await cardOf(page, KEY.name).getByText(price, { exact: true }).evaluate((one) => new Set([...one.getClientRects()].map(({ top }) => top)).size), price).toBe(1);
  }
});

test('the card of a game says neither its slug nor its place in the list: they are in Edit', async ({ page }) => {
  await go(page, '/admin/catalog/games');
  await expect(cardOf(page, 'Retail')).toContainText('1 service');
  await expect(cardOf(page, 'Retail')).not.toContainText(/slug|order/i);

  await cardOf(page, 'Retail').getByRole('button', { name: 'Edit' }).click();
  await expect(dialog(page).getByLabel('Slug')).toHaveValue('retail');
  await expect(dialog(page).getByLabel('Sort Order')).toHaveValue('0');
});

// ----------------------------------------------------------------------------------------------------------- Partners

test('what a partner can do is said in words, in the list and in the form', async ({ page }) => {
  const { asked } = await go(page, '/admin/system/partners', { 'POST /admin/partners': { ...PARTNER, api_key: 'key-1' } });
  const row = main(page).getByRole('row').filter({ hasText: 'Community XYZ' });

  await expect(main(page).getByRole('columnheader', { name: 'Permissions' })).toBeVisible();
  await expect(row).toContainText(/Read the catalog\s*Create orders/);
  await main(page).getByRole('button', { name: 'Create Partner' }).click();
  const form = dialog(page, 'Create Partner');
  for (const name of ['Read the catalog', 'Create orders', 'Read orders']) await expect(form.getByRole('checkbox', { name })).toBeVisible();
  await expect(form.getByLabel('Requests per Minute')).toHaveValue('60');
  await expect(page.locator('body')).not.toContainText(/catalog:read|scope|req\/min/i);
  await form.getByLabel('Partner Name').fill('Guild of Zoë');
  await form.getByRole('checkbox', { name: 'Read orders' }).check();
  await form.getByRole('button', { name: 'Create Partner' }).click();
  await expect(notice(page)).toHaveText('Partner created');
  expect(asked.find(({ method }) => method === 'POST')!.body.permissions).toEqual(['catalog:read', 'orders:read']);
});

// -------------------------------------------------------------------------------------------------------- Bulk Import

const TEMPLATE = {
  columns: [{ name: 'service_name', required: true, description: 'An active service, as in the catalogue' }, { name: 'notes', required: false, description: 'What else there is to know' }], example: 'a,b', max_rows: 500, max_mb: 1,
};

test('Bulk Import begins with the template, which is the first step', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await go(page, '/admin/orders/import', { '/admin/bulk-import/template': TEMPLATE });
  const template = main(page).getByRole('button', { name: 'Download Template CSV' }), box = main(page).getByText('Select CSV file');

  expect((await template.boundingBox())!.y).toBeLessThan((await box.boundingBox())!.y);
  await expect(main(page).getByRole('row').filter({ hasText: 'service_name' }).getByText('Required', { exact: true })).toHaveClass(/text-white/);
  await expect(main(page).getByRole('row').filter({ hasText: 'notes' }).getByText('Optional', { exact: true })).toHaveClass(/text-gray-400/);
});

test('if the template cannot be read, Bulk Import says it and offers no file of it', async ({ page }) => {
  await go(page, '/admin/orders/import', { '/admin/bulk-import/template': () => ({ status: 500, json: {} }) });

  await expect(main(page).getByRole('alert')).toContainText("We couldn't load the template.", { timeout: 20_000 });
  await expect(main(page).getByRole('button', { name: 'Download Template CSV' })).toHaveCount(0);
  await expect(main(page).getByText('Select CSV file')).toBeVisible();  // whoever has it can go on
});

test('the template of the services says it too when it does not come', async ({ page }) => {
  await go(page, '/admin/catalog/services', { '/services/import/template': () => ({ status: 500, json: { detail: 'No' } }) });
  await main(page).getByRole('button', { name: 'Import JSON' }).click();
  await dialog(page).getByRole('button', { name: 'Download Template' }).click();

  await expect(notice(page)).toContainText('Failed to download the template');
});

// --------------------------------------------------------------------------------------------- the same in every page

const EVERY = [
  '/admin/orders', '/admin/orders/disputes', '/admin/orders/import', '/admin/raids', '/admin/payments/booster', '/admin/payments/advertiser', '/admin/payments/transactions', '/admin/payments/receivers', '/admin/payments/rates',
  '/admin/people/users', '/admin/people/applications', '/admin/people/reviews', '/admin/analytics/revenue', '/admin/analytics/operations', '/admin/catalog/games', '/admin/catalog/services', '/admin/catalog/bundles',
  '/admin/system/partners', '/admin/system/audit',
];
for (const path of EVERY) {
  test(`the title is over the cards, first of all, and the name of a part is under it: ${path}`, async ({ page }) => {
    await go(page, path, { '/admin/bulk-import/template': TEMPLATE, '/admin/users': [], '/admin/raids': { runs: [] }, '/analytics/booster-performance': [], '/analytics/revenue': { total_revenue: 1000, total_orders: 3, average_order_value: 300, revenue_change_percent: null, daily: [] } });
    const title = main(page).getByRole('heading', { level: 1 });

    await expect(title).toBeVisible();
    expect(await title.evaluate((one) => [!!one.closest('.card'), !!(one.compareDocumentPosition(document.querySelector('main .card')!) & Node.DOCUMENT_POSITION_FOLLOWING)])).toEqual([false, true]);
    await page.waitForLoadState('networkidle');
    // The parts of a page have one look
    for (const part of await main(page).getByRole('heading', { level: 2 }).all()) await expect(part).toHaveClass(/^text-lg sm:text-xl font-bold$/);
  });
}

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  for (const path of ['/admin/catalog/games', '/admin/system/partners', '/admin/payments/receivers', '/admin/orders/import', '/admin/raids']) {
    test(`nothing goes over the edge on ${size}: ${path}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await go(page, path, { '/admin/bulk-import/template': TEMPLATE, '/games/all': [GAME, { ...GAME, id: 'g2', name: LONG, is_active: false }], '/admin/partners': [PARTNER, { ...PARTNER, id: 'p-2', name: LONG }] });
      await expect(main(page).getByRole('heading', { level: 1 })).toBeVisible();
      await page.waitForLoadState('networkidle');
      expect(await fitsTheScreen(page)).toBe(true);
      expect(await main(page).evaluate((one) => one.scrollWidth <= one.clientWidth)).toBe(true);
    });
  }
}

// From 768 on the menu of the panel is beside the page, so the page is narrower than on a phone on its side
for (const width of [390, 640, 768, 1024, 1366]) {
  test(`nothing goes out of its card in the catalogue at ${width} pixels, and no dot is alone between two prices`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    for (const [path, name] of [['/admin/catalog/games', GAME.name], ['/admin/catalog/services', KEY.name], ['/admin/catalog/bundles', SALE.name]]) {
      await go(page, path, { '/services/all': [KEY, RAID, { ...KEY, id: 'k-2', name: LONG }], '/marketing/bundles/all': { bundles: [{ ...PACK, price_us: 85000, price_kr: 60000, price_tw: 1_250_000 }] } });
      await expect(cardOf(page, name)).toBeVisible();
      expect(await main(page).getByRole('article').evaluateAll((cards) => cards.flatMap((card) => {
        const edge = card.getBoundingClientRect().right;
        return [...card.querySelectorAll('*')].filter((one) => one.getBoundingClientRect().right > edge + 0.5).map((one) => one.textContent!.slice(0, 40));
      })), path).toEqual([]);
      expect(await main(page).getByText('·', { exact: true }).count(), path).toBe(0);
      for (const button of await main(page).getByRole('article').getByRole('button').filter({ hasText: /./ }).all()) {
        expect(await button.evaluate((one) => {
          const text = document.createRange();
          text.selectNodeContents(one);
          return new Set([...text.getClientRects()].map(({ top }) => Math.round(top))).size;
        }), `${path}: ${await button.textContent()}`).toBeLessThanOrEqual((await button.locator('svg').count()) ? 2 : 1);
      }
    }
  });
}

test('what is pressed in the catalogue has room for a finger', async ({ page }) => {
  await page.setViewportSize(SCREENS['a phone']);
  await page.route('https://pictures.test/**', (route) => route.fulfill({ contentType: 'image/png', body: PNG }));
  const image_url = 'https://pictures.test/a.png';
  for (const path of ['/admin/catalog/games', '/admin/catalog/services', '/admin/catalog/bundles', '/admin/system/partners']) {
    await go(page, path, { '/games/all': [{ ...GAME, image_url }], '/services/all': [{ ...KEY, image_url }] });
    await expect(main(page).getByRole('button').first()).toBeVisible();
    await page.waitForLoadState('networkidle');
    for (const one of await main(page).locator('button, label:has(input[type=file])').filter({ visible: true }).all()) {
      const { height } = (await one.boundingBox())!;
      expect(height, `${path}: ${await one.evaluate((it) => it.outerHTML.slice(0, 160))}`).toBeGreaterThanOrEqual(43.9);
    }
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    await page.route('https://pictures.test/**', (route) => route.fulfill({ contentType: 'image/png', body: PNG }));
  }
});

test('without anything, the catalogue says what there is to do', async ({ page }) => {
  await go(page, '/admin/catalog/games', { '/games/all': [] }, nothingYet());
  await expect(main(page).getByRole('heading', { name: 'No Games Yet' })).toBeVisible();
  await go(page, '/admin/catalog/bundles', { '/marketing/bundles/all': { bundles: [] }, '/marketing/flash-sales/all': { flash_sales: [] } }, nothingYet());
  for (const none of ['No bundles yet', 'No flash sales yet']) await expect(main(page).getByText(none, { exact: true })).toBeVisible();
});

// ------------------------------------------------------------------------------------------------------- in the code

/** The files of the panel of the admins. */
const ours = ['src/pages/admin', 'src/components/admin', 'src/components/addon'].flatMap((folder) => readdirSync(folder, { recursive: true, encoding: 'utf8' })
  .filter((name) => /\.tsx?$/.test(name)).map((name) => [`${folder}/${name.replace(/\\/g, '/')}`, readFileSync(`${folder}/${name}`, 'utf8')] as const));
const without = (rule: RegExp) => ours.filter(([, text]) => rule.test(text)).map(([name]) => name);

test('in the panel no button has a colour of its own, no box is drawn by hand and nothing is written under 12 pixels', () => {
  expect(ours.length).toBeGreaterThan(80);
  expect(without(/hover:bg-(?:green|yellow|blue|red|orange|gray)-(?:600|700|800)/), 'btn-primary, btn-secondary or btn-danger').toEqual([]);
  expect(without(/bg-wow-accent border border-gray-600/), '.input').toEqual([]);
  expect(without(/text-\[(?:\d|1[01])px\]/), 'text-xs').toEqual([]);
  expect(without(/fontSize: (?:\d|1[01])\b/), 'fontSize 12').toEqual([]);
  expect(without(/N\/A|>-<|(?:\?\?|:) '-'/), 'an em dash').toEqual([]);
  expect(without(/<label className="block/), 'Field').toEqual([]);
  expect(without(/(?:\+ (?:Add|Schedule|Create)|Select [a-z]+\.\.\.|successfully)/), 'the words of the app').toEqual([]);
  // Of the prices only one is, and it says so under them
  const unmarked = ours.flatMap(([name, text]) => (text.match(/<Field\b(?:[^>{]|\{(?:[^{}]|\{[^{}]*\})*\})*>/g) ?? []).filter((field) => !/\b(?:required|optional)\b|`Price /.test(field)).map((field) => `${name}: ${field}`));
  expect(unmarked, 'required or optional').toEqual([]);
});
