import { expect, test, type Page } from '@playwright/test';

/** An advertiser sells a bundle only where the catalogue does. The API is mocked: the price is the one of the region. */

const ADVERTISER = {
  id: 'adv-1', discord_id: '100004', discord_username: 'Seller', role: 'advertiser', roles: ['customer', 'advertiser'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const PRICES: Record<string, Record<string, number>> = {
  'Weekly Pack': { eu: 120000, us: 108000, kr: 0, tw: 0 }, 'Asia Pack': { eu: 0, us: 0, kr: 90000, tw: 90000 },
};

async function open(page: Page, { refuse }: { refuse?: string } = {}) {
  const sent: Record<string, unknown>[] = [];
  let sold = Object.keys(PRICES);
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    if (pathname === '/advertiser/orders' && route.request().method() === 'POST') {
      sent.push(route.request().postDataJSON());
      if (refuse) {
        sold = [];
        return route.fulfill({ status: 400, json: { detail: refuse } });
      }
      return route.fulfill({ json: { id: 'o1', order_number: 'WOW-0001', status: 'pending', total_gold: 1, message: '' } });
    }
    const region = searchParams.get('region') ?? 'eu';
    const answers: Record<string, unknown> = {
      '/auth/me': ADVERTISER, '/services': [],
      '/marketing/bundles': { bundles: sold.map((name) => ({
        id: name, name, description: 'Keys', discount_type: 'flat', discount_value: 1, price: PRICES[name][region], items: [], is_available: true,
      })) },
      '/advertiser/earnings': { current_rate: 0.15, current_rate_display: '15%', current_tier: 'Bronze' },
    };
    await route.fulfill({ json: answers[pathname] ?? null });
  });
  await page.goto('/advertiser/create');
  return sent;
}

const field = (page: Page, label: string) => page.locator('div').filter({ has: page.locator(`> label:text-is("${label}")`) }).locator('input, select').first();
const what = (page: Page) => field(page, 'Service or Bundle (optional)');
const region = (page: Page) => field(page, 'Region *');
const gold = (page: Page) => field(page, 'Total Gold *');
const name = (page: Page) => field(page, 'Custom Service Name');
const offered = async (page: Page) => (await what(page).locator('optgroup[label=Bundles] option').allTextContents()).map((text) => text.trim());

async function fillCustomer(page: Page) {
  await field(page, 'Customer Discord ID *').fill('900000000000000555');
  await region(page).selectOption('eu');
  await field(page, 'Faction *').selectOption('horde');
  await field(page, 'Character Name *').fill('Thrall');
  await field(page, 'Realm *').fill('Illidan');
}

test('only the bundles that are sold in the region are offered', async ({ page }) => {
  await open(page);
  await region(page).selectOption('eu');
  await expect.poll(() => offered(page)).toEqual(['Weekly Pack (120,000g)']);

  await region(page).selectOption('kr');

  await expect.poll(() => offered(page)).toEqual(['Asia Pack (90,000g)']);
});

test('changing the region takes off a bundle that is not sold there', async ({ page }) => {
  const sent = await open(page);
  await fillCustomer(page);
  await what(page).selectOption('bundle:Weekly Pack');
  await expect(gold(page)).toHaveValue('120000');
  await gold(page).fill('115000');

  await region(page).selectOption('us');  // it is sold here: the price is the one they agreed
  await expect.poll(() => offered(page)).toEqual(['Weekly Pack (108,000g)']);
  await expect(what(page)).toHaveValue('bundle:Weekly Pack');
  await expect(gold(page)).toHaveValue('115000');

  await region(page).selectOption('tw');

  await expect(page.getByText('Weekly Pack is not for sale in TW')).toBeVisible();
  await expect(what(page)).toHaveValue('');
  await expect(name(page)).toHaveValue('');
  await expect(gold(page)).toHaveValue('');

  await what(page).selectOption('bundle:Asia Pack');
  await page.getByRole('button', { name: 'Book Order' }).click();
  await expect(page.getByText('Order created successfully!')).toBeVisible();
  expect(sent.map(({ bundle_id, service_name, region, total_gold }) => [bundle_id, service_name, region, total_gold])).toEqual([
    ['Asia Pack', '[BUNDLE] Asia Pack', 'tw', 90000],
  ]);
});

test('what the advertiser wrote for a custom order stays when the region changes', async ({ page }) => {
  await open(page);
  await name(page).fill('Heroic Raid');
  await gold(page).fill('70000');

  await region(page).selectOption('kr');
  await expect.poll(() => offered(page)).toEqual(['Asia Pack (90,000g)']);

  await expect(name(page)).toHaveValue('Heroic Raid');
  await expect(gold(page)).toHaveValue('70000');
});

test('a bundle that was sold out meanwhile is no longer offered', async ({ page }) => {
  await open(page, { refuse: 'This bundle is sold out' });
  await fillCustomer(page);
  await what(page).selectOption('bundle:Weekly Pack');
  await page.getByRole('button', { name: 'Book Order' }).click();

  await expect(page.getByText('This bundle is sold out')).toBeVisible();
  await expect.poll(() => offered(page)).toEqual([]);
  await expect(what(page)).toHaveValue('');
  await expect(field(page, 'Character Name *')).toHaveValue('Thrall');
});
