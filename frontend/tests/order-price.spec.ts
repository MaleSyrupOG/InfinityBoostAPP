import { test, expect, type Page } from '@playwright/test';
import { sayWhere } from './shop';

// The price shown is the price charged. The API works it out; the order window only asks for it.

const SERVICE = {
  id: '00000000-0000-0000-0000-0000000000a1', name: 'Weekly Key', category: 'MYTHIC_PLUS',
  description: 'A key in time.', plain_description: null, price_eu: 1000, price_us: 2000, price_kr: 0, price_tw: 0,
  is_active: true, image_url: null, sort_order: 1, default_boosters_required: 1, game_id: 'game-1',
  created_at: '2026-01-01T00:00:00', estimated_minutes: 60, game: { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null },
  options: [
    { id: 'o1', service_id: 'a1', name: 'Key Level', option_type: 'select', is_required: false, sort_order: 1,
      choices: { items: [{ value: '10', label: 'Ten', price_modifier: 1 }, { value: '12', label: 'Twelve', price_modifier: 1.5 }] },
      min_value: null, max_value: null, price_per_unit: null, boolean_price: null },
    { id: 'o2', service_id: 'a1', name: 'Stream', option_type: 'boolean', is_required: false, sort_order: 2,
      choices: null, min_value: null, max_value: null, price_per_unit: null, boolean_price: 50 },
    { id: 'o3', service_id: 'a1', name: 'Extra Runs', option_type: 'number', is_required: false, sort_order: 3,
      choices: null, min_value: 10, max_value: 20, price_per_unit: 10, boolean_price: null },
  ],
};
const SALE = {
  id: 'sale-1', name: 'Weekend', discount_type: 'percentage', discount_value: 7, applies_to: 'all', category: null,
  service_ids: null, is_active: true, starts_at: '2026-01-01T00:00:00', ends_at: '2099-01-01T00:00:00',
};
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};

type Reply = { status?: number; body: unknown };
type Asked = { region: string; selected_options?: Record<string, unknown> };

/** A small API: `price` answers what the window asks and `order` what it buys. */
async function mockApi(page: Page, replies: { price: (asked: Asked) => Reply; order?: (sent: Record<string, unknown>) => Reply; discount?: number }) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const reply = ((): Reply => {
      if (path === '/auth/me') return { body: { id: 'u1', discord_id: '1', discord_username: 'Buyer', role: 'customer', roles: ['customer'], is_guild_member: true } };
      if (path === `/services/${SERVICE.id}/price`) return replies.price(request.postDataJSON());
      if (path === `/services/${SERVICE.id}`) return { body: SERVICE };
      if (path === '/services') return { body: [SERVICE] };
      if (path === '/services/categories') return { body: [] };
      if (path.startsWith('/games')) return { body: [{ ...SERVICE.game, is_active: true, sort_order: 1, service_count: 1 }] };
      if (path.startsWith('/marketing/flash-sales/for-service/')) return { body: { has_sale: true, sale: SALE } };
      if (path === '/marketing/flash-sales') return { body: { flash_sales: [SALE] } };
      if (path === '/customer/discount-preview') return { body: { discount_percentage: replies.discount ?? 0, tier_display: 'Silver', color: '#C0C0C0' } };
      if (path === '/orders/' && request.method() === 'POST') return replies.order!(request.postDataJSON());
      return { body: [] };
    })();
    await route.fulfill({ status: reply.status ?? 200, headers: cors, contentType: 'application/json', body: JSON.stringify(reply.body) });
  });
}

/** The same rules as the API: 7 % less on the service, half as much again for a twelve, 50 for the stream and 10 a run. */
function priced({ selected_options: options = {} }: Asked): Reply {
  const runs = Number(options['Extra Runs'] ?? 0);
  if (runs && runs < 10) return { status: 400, body: { detail: `Value ${runs} for option 'Extra Runs' is below minimum 10` } };
  const add = (price: number) => Math.floor(price * (options['Key Level'] === '12' ? 1.5 : 1)) + (options.Stream ? 50 : 0) + runs * 10;
  return { body: { total_gold: add(930), full_price: add(1000), sale_name: 'Weekend' } };
}

const window_ = (page: Page) => page.getByRole('dialog');
const buy = (page: Page) => window_(page).locator('button[type="submit"]');

async function openWindow(page: Page) {
  await page.goto(`/service/${SERVICE.id}`);
  await page.getByRole('button', { name: 'Order Now' }).click();
}

async function fillCharacter(page: Page) {
  await page.getByLabel(/^Character Name/).fill('Arthas');
  await page.getByLabel(/^Realm/).fill('Silvermoon');
  await sayWhere(window_(page));
}

test('the service page and the order window show the same reduced price', async ({ page }) => {
  await mockApi(page, { price: priced });
  await page.goto(`/service/${SERVICE.id}`);
  await expect(page.locator('.text-4xl')).toHaveText('930g');

  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(buy(page)).toHaveText('Order for 930g');
  await expect(window_(page).locator('.line-through')).toHaveText('1,000g');
  await expect(window_(page).getByText('Weekend')).toBeVisible();
});

test('the paid options are in the price before ordering, and the order asks for that price', async ({ page }) => {
  let sent: Record<string, unknown> = {};
  await mockApi(page, {
    price: priced,
    order: (data) => { sent = data; return { status: 400, body: { detail: 'Stop here' } }; },
  });
  await openWindow(page);
  await window_(page).getByLabel('Key Level').selectOption('12');
  await window_(page).getByRole('checkbox').check();
  await expect(buy(page)).toHaveText('Order for 1,445g');

  await fillCharacter(page);
  await buy(page).click();

  await expect(window_(page).getByRole('alert')).toHaveText('Stop here');
  expect(sent).toMatchObject({ expected_price: 1445, selected_options: { 'Key Level': '12', Stream: true } });
});

test('the loyalty discount comes after the sale, on the cards, the page and the order window', async ({ page }) => {
  await mockApi(page, { price: priced, discount: 10 });
  await page.goto('/services?game=game-1');
  await expect(page.getByRole('article', { name: 'Weekly Key - 837g' }).getByText('837g')).toBeVisible();
  await expect(page.getByText('Silver -10%')).toBeVisible();

  await page.goto(`/service/${SERVICE.id}`);
  await expect(page.locator('.text-4xl')).toHaveText('837g');
  await expect(page.getByText('Your Silver tier saves you 93g on this service')).toBeVisible();

  await page.getByRole('button', { name: 'Order Now' }).click();
  await expect(buy(page)).toHaveText('Order for 837g');
});

test('a number that is still being typed is not priced or reported as wrong', async ({ page }) => {
  const asked: unknown[] = [];
  await mockApi(page, { price: (choice) => { asked.push(choice.selected_options?.['Extra Runs']); return priced(choice); } });
  await page.clock.install({ time: '2026-06-01T10:00:00Z' });
  await openWindow(page);
  await expect(buy(page)).toHaveText('Order for 930g');

  await page.clock.pauseAt('2026-06-01T10:01:00Z');
  await window_(page).getByLabel('Extra Runs').press('1');
  await expect(buy(page)).toHaveText('Checking price...');
  await expect(buy(page)).toBeDisabled();
  await page.clock.runFor(200);
  await window_(page).getByLabel('Extra Runs').press('2');
  await page.clock.resume();

  await expect(buy(page)).toHaveText('Order for 1,050g');
  expect(asked.filter(Boolean)).toEqual([12]);
});

test('when the sale ends with the window open the customer sees the new price before buying', async ({ page }) => {
  let ended = false;
  await mockApi(page, {
    price: (asked) => (ended ? { body: { total_gold: 1000, full_price: 1000, sale_name: null } } : priced(asked)),
    order: () => { ended = true; return { status: 409, body: { detail: 'The price is now 1,000g. Please check it and order again.' } }; },
  });
  await openWindow(page);
  await expect(buy(page)).toHaveText('Order for 930g');
  await fillCharacter(page);
  await buy(page).click();

  await expect(window_(page).getByText('The price is now 1,000g. Please check it and order again.')).toBeVisible();
  await expect(buy(page)).toHaveText('Order for 1,000g');
  await expect(buy(page)).toBeEnabled();
});

test('the window says all that is missing, before and after trying to order', async ({ page }) => {
  const sent: Record<string, unknown>[] = [];
  await mockApi(page, { price: priced, order: (order) => { sent.push(order); return { status: 400, body: { detail: 'Not today' } }; } });
  const required = { ...SERVICE, options: SERVICE.options.map((option) => ({ ...option, is_required: true })) };
  await page.route(`http://localhost:8000/services/${SERVICE.id}`, (route) => route.fulfill({ status: 200, headers: cors, json: required }));
  await openWindow(page);
  await expect(window_(page).getByText('Still missing: Character Name, Realm, Region, Faction, Key Level, Stream, Extra Runs')).toBeVisible();
  await fillCharacter(page);
  await expect(window_(page).getByText('Still missing: Key Level, Stream, Extra Runs', { exact: true })).toBeVisible();
  await expect(buy(page)).toHaveAccessibleDescription('Still missing: Key Level, Stream, Extra Runs');

  await buy(page).click();
  for (const name of ['Key Level', 'Stream', 'Extra Runs']) {
    await expect(window_(page).getByRole('alert').filter({ hasText: `${name} is required` })).toBeVisible();
    await expect(page.getByLabel(name)).toHaveAccessibleDescription(new RegExp(`${name} is required$`));
  }
  await expect(page.getByLabel('Key Level')).toBeFocused();
  expect(sent).toEqual([]);

  await page.getByLabel('Key Level').selectOption('10');
  await page.getByLabel('Extra Runs').fill('10');
  await expect(window_(page).getByText('Still missing: Stream')).toBeVisible();
  await buy(page).click();
  await expect(page.getByLabel('Stream')).toBeFocused();
  await page.getByLabel('Stream').check();
  await expect(window_(page).getByText('Stream is required')).toHaveCount(0);
  await expect(window_(page).getByText('Still missing')).toHaveCount(0);

  await buy(page).click();
  await expect(window_(page).getByText('Not today')).toBeVisible();
  expect(sent[0]).toMatchObject({ selected_options: { 'Key Level': '10', 'Extra Runs': 10, Stream: true } });
});

test('nothing can be bought without a price', async ({ page }) => {
  let broken = true;
  await mockApi(page, { price: (asked) => (broken ? { status: 400, body: { detail: 'Value 9 exceeds maximum 5' } } : priced(asked)) });
  await openWindow(page);

  await expect(window_(page).getByText('Value 9 exceeds maximum 5')).toBeVisible();
  await expect(buy(page)).toBeDisabled();

  broken = false;
  await window_(page).getByRole('button', { name: 'Try again' }).click();
  await expect(buy(page)).toHaveText('Order for 930g');
});

test('a choice that multiplies the price is not shown as gold', async ({ page }) => {
  await mockApi(page, { price: priced });
  await page.goto(`/service/${SERVICE.id}`);
  await expect(page.getByText('Twelve')).toHaveText('Twelve x1.5');
  await expect(page.getByText('Ten', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Order Now' }).click();
  await expect(window_(page).getByLabel('Key Level').locator('option')).toHaveText(['Choose Key Level', 'Ten', 'Twelve (x1.5)']);
});

test('the service cards show the reduced price', async ({ page }) => {
  await mockApi(page, { price: priced });
  await page.goto('/services?game=game-1');

  await expect(page.getByText('930g', { exact: true })).toBeVisible();
});
