import { expect, test, type Page } from '@playwright/test';

/** The API can refuse an order with a list: one reason for each field with a wrong value. Every form shows the reasons,
 *  not the list, which would break the page. The API is mocked. */

const NAME = 'The character name must have 2 to 50 letters, digits, spaces, apostrophes or hyphens';
const ID = 'A Discord ID has 17 to 20 digits. In Discord, right-click the person and choose Copy User ID';
const refusal = (...reasons: string[]) => ({
  detail: reasons.map((reason) => ({ type: 'value_error', loc: ['body', 'some_field'], msg: `Value error, ${reason}`, input: 'x' })),
});

const USER = {
  id: 'u1', discord_id: '1', discord_username: 'Somebody', role: 'admin', roles: ['customer', 'advertiser', 'admin'],
  is_owner: true, is_guild_member: true, has_seen_walkthrough: true,
};
const SERVICE = {
  id: 's1', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: 'A key', plain_description: null, price_eu: 50000,
  price_us: 50000, price_kr: 0, price_tw: 0, is_active: true, sort_order: 1, estimated_minutes: 30, image_url: null,
  default_boosters_required: 1, role_template: null, options: [], game: null, created_at: '2026-12-01T10:00:00',
};
const GAME = { id: 'game-1', name: 'Retail', slug: 'retail', subtitle: null, is_active: true, sort_order: 1, service_count: 1, image_url: null };
const BUNDLE = {
  id: 'bundle-1', name: 'Weekly Pack', description: 'Three keys.', image_url: null, discount_type: 'percentage', discount_value: 10,
  price: 120000, is_active: true, starts_at: null, ends_at: null, max_purchases: null, times_purchased: 1, is_available: true,
  game_id: null, required_boosters: 1, role_template: null, items: [],
};
const ORDER = {
  id: 'o1', order_number: 'WOW-0042', verification_code: 'PAY-1', customer_id: 'u1', booster_id: null, service_id: 's1', service_name: 'Mythic+ 10',
  bundle_id: null, status: 'completed', total_gold: 50000, needs_price: false, paid_with_balance: false, gold_paid: 50000,
  selected_options: null, character_name: 'Thr@ll', character_realm: 'Draenor', character_class: null, faction: 'horde',
  region: 'eu', notes: null, created_at: '2026-12-01T10:00:00', updated_at: '2026-12-01T10:00:00', completed_at: '2026-12-01T12:00:00',
  required_boosters: 1, assembly_status: null, current_step: null, version: 1,
};

const CHARACTER = {
  id: 'char-1', name: 'Arthas', realm: 'Silvermoon', region: 'eu', faction: 'alliance', character_class: null, is_default: false,
};

/** Everything that the page tries to create or change is refused with this. */
async function open(page: Page, path: string, answer: object) {
  const broken: string[] = [];
  page.on('pageerror', (error) => broken.push(error.message));
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (['POST', 'PATCH'].includes(route.request().method()) && !pathname.endsWith('/price')) {
      await route.fulfill({ status: 422, json: answer });
      return;
    }
    const answers: Record<string, unknown> = {
      '/auth/me': USER, '/services': [SERVICE], '/services/s1': SERVICE, '/marketing/bundles': { bundles: [BUNDLE] },
      '/services/s1/price': { total_gold: 50000, full_price: 50000, sale_name: null }, '/marketing/bundles/bundle-1': BUNDLE,
      '/advertiser/earnings': { current_rate: 0.15, current_rate_display: '15%', current_tier: 'Bronze' }, '/orders/lookup/WOW-0042': ORDER, '/games': [GAME],
      '/customer/orders/o1/has-review': { has_review: true },  // or its window opens by itself
      '/marketing/affiliate/balance': { balance: 0, has_balance: false }, '/customer/loyalty-balance': { balance: 0, has_balance: false },
      '/customer/discount-preview': { discount_percentage: 0 }, '/customer/characters': [CHARACTER], '/customer/favorites': [],
      '/customer/referral': { reward: null, referrals: [], used: null },  // off: the dashboard shows nothing of it
    };
    if (pathname.startsWith('/marketing/flash-sale')) return route.fulfill({ json: { has_sale: false, sale: null, flash_sales: [] } });
    await route.fulfill(pathname in answers ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  return broken;
}

const field = (page: Page, label: string) => page.locator('div').filter({ has: page.locator(`> label:text-is("${label}")`) }).locator('input').first();

test('an advertiser reads what is wrong with the customer', async ({ page }) => {
  const broken = await open(page, '/advertiser/create', refusal(ID, NAME));
  await field(page, 'Customer Discord ID *').fill('somebody');
  await field(page, 'Character Name *').fill('Thr@ll');
  await field(page, 'Realm *').fill('Draenor');
  await field(page, 'Total Gold *').fill('70000');

  await page.getByRole('button', { name: 'Create Order' }).click();

  await expect(page.getByText(`${ID}. ${NAME}`)).toBeVisible();
  await expect(field(page, 'Character Name *')).toHaveValue('Thr@ll');  // to correct it
  expect(broken).toEqual([]);
});

test('and why a service cannot be booked, which comes as a text', async ({ page }) => {
  await open(page, '/advertiser/create', { detail: 'Service is not available' });
  await field(page, 'Customer Discord ID *').fill('900000000000000555');
  await field(page, 'Character Name *').fill('Thrall');
  await field(page, 'Realm *').fill('Draenor');
  await field(page, 'Total Gold *').fill('70000');

  await page.getByRole('button', { name: 'Create Order' }).click();

  await expect(page.getByText('Service is not available')).toBeVisible();
});

test('the window of a service says what is wrong with the name', async ({ page }) => {
  const broken = await open(page, '/service/s1?order=true', refusal(NAME));
  await page.locator('#order-character-name').fill('Thr@ll');
  await page.locator('#order-realm').fill('Draenor');
  await expect(page.locator('form button[type="submit"]')).toBeEnabled();

  await page.locator('form button[type="submit"]').click();

  await expect(page.getByText(NAME, { exact: true })).toBeVisible();
  expect(broken).toEqual([]);
});

test('so does the page of a bundle', async ({ page }) => {
  const broken = await open(page, '/bundle/bundle-1', refusal(NAME));
  await page.getByRole('button', { name: 'Order This Bundle' }).click();
  await page.getByPlaceholder('Your character name').fill('Thr@ll');
  await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Draenor');

  await page.getByRole('button', { name: 'Order for 120,000g' }).click();

  await expect(page.getByText(`Failed to create order: ${NAME}`)).toBeVisible();
  expect(broken).toEqual([]);
});

test('and a custom request', async ({ page }) => {
  await open(page, '/services?game=game-1&category=custom_order', refusal(NAME));
  const form = page.locator('form').filter({ hasText: 'Submit Custom Order' });
  await form.locator('input[required]').first().fill('A raid');
  await form.locator('textarea').fill('Heroic, with loot');

  await form.getByRole('button', { name: 'Submit Custom Order' }).click();

  await expect(page.getByText(NAME)).toBeVisible();
});

test('a favourite of an older order says why it cannot be saved', async ({ page }) => {
  const broken = await open(page, '/lookup?order=WOW-0042', refusal(NAME));
  await page.getByRole('button', { name: 'Save as Favorite' }).click();
  await page.getByPlaceholder(/^Mythic\+ 10 - /).fill('Mine');

  await page.getByRole('button', { name: 'Save', exact: true }).click();

  await expect(page.getByText(NAME)).toBeVisible();
  expect(broken).toEqual([]);
});

test('the window that asks for a review does not open over the one of a favourite', async ({ page }) => {
  await open(page, '/', refusal(NAME));
  let answer = () => {};
  const isOpen = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('**/customer/orders/o1/has-review', async (route) => {
    await isOpen;
    await route.fulfill({ json: { has_review: false } });
  });
  await page.goto('/lookup?order=WOW-0042');
  const review = page.getByRole('heading', { name: 'Leave a Review' });
  await page.getByRole('button', { name: 'Save as Favorite' }).click();
  answer();
  await expect(page.getByText('How was your experience?')).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(review).toHaveCount(0);

  await page.getByRole('button', { name: 'Cancel', exact: true }).click();

  await expect(review).toBeVisible();
});

test.describe('the order form of an admin', () => {
  const fill = async (page: Page, customer: string) => {
    await page.getByRole('button', { name: 'Create Order' }).click();
    const form = page.getByRole('dialog', { name: 'Create Order' });
    await form.getByPlaceholder('e.g., 123456789012345678').fill(customer);
    await form.getByRole('combobox').first().selectOption(SERVICE.id);
    await form.getByPlaceholder('e.g., 100000').fill('100000');
    await form.getByPlaceholder('CharacterName').fill('Thr@ll');
    await form.getByPlaceholder('Silvermoon').fill('Draenor');
    await form.getByLabel('Faction *').selectOption('horde');
    await form.getByLabel('Region *').selectOption('eu');
    return { form, submit: form.getByRole('button', { name: 'Create Order' }) };
  };

  test('asks for a whole Discord ID before it sends anything', async ({ page }) => {
    await open(page, '/admin/orders', refusal(ID));
    const hint = page.getByText('A Discord ID has 17 to 20 digits', { exact: true });

    const { form, submit } = await fill(page, '12345');
    await expect(hint).toBeVisible();
    await expect(submit).toBeDisabled();

    await form.getByPlaceholder('e.g., 123456789012345678').fill('900000000000000555');
    await expect(hint).toHaveCount(0);
    await expect(submit).toBeEnabled();
  });

  test('asks for the faction and the region, and takes none for granted', async ({ page }) => {
    await open(page, '/admin/orders', refusal(ID));
    const { form, submit } = await fill(page, '900000000000000555');
    await expect(submit).toBeEnabled();

    for (const [name, chosen] of [['Faction *', 'alliance'], ['Region *', 'us']]) {
      await form.getByLabel(name).selectOption('');
      await expect(submit).toBeDisabled();
      await form.getByLabel(name).selectOption(chosen);
      await expect(submit).toBeEnabled();
    }

    await form.getByRole('button', { name: 'Cancel' }).click();
    await page.getByRole('button', { name: 'Create Order' }).click();
    await expect(form.getByLabel('Faction *')).toHaveValue('');
    await expect(form.getByLabel('Region *')).toHaveValue('');
  });

  test('shows the reasons of the API', async ({ page }) => {
    const broken = await open(page, '/admin/orders', refusal(ID, NAME));
    const { submit } = await fill(page, '900000000000000555');

    await submit.click();

    await expect(page.getByText(`${ID}. ${NAME}`, { exact: true })).toBeVisible();
    expect(broken).toEqual([]);
  });
});

test('a new character that cannot be saved says why, until the form is closed', async ({ page }) => {
  const broken = await open(page, '/dashboard', refusal(NAME));
  await page.getByRole('button', { name: '+ Add Character' }).click();
  const form = page.locator('form').filter({ hasText: 'Save Character' });
  await form.locator('input[type="text"]').first().fill('Thr@ll');
  await form.locator('input[type="text"]').nth(1).fill('Draenor');

  await form.getByRole('button', { name: 'Save Character' }).click();

  await expect(form.getByRole('alert')).toHaveText(NAME);
  await expect(form.locator('input[type="text"]').first()).toHaveValue('Thr@ll');  // to correct it
  await page.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: '+ Add Character' }).click();
  await expect(form.getByRole('alert')).toHaveCount(0);
  expect(broken).toEqual([]);
});

test('and so does one that is changed', async ({ page }) => {
  const broken = await open(page, '/dashboard', refusal(NAME));
  await page.getByRole('button', { name: 'Edit Arthas' }).click();
  await page.locator('#edit-name-char-1').fill('Thr@ll');

  await page.getByRole('button', { name: 'Save changes to Arthas' }).click();

  await expect(page.getByRole('alert')).toHaveText(NAME);
  expect(broken).toEqual([]);
});
