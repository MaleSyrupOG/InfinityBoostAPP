import { expect, test, type Page } from '@playwright/test';
import { isOnTheScreen, open, ORDER, SCREENS, SERVICE, sayWhere } from './shop';

/** Whatever a customer orders, they are at the page of their new order after it, with what they have to do now on the screen. */

const inWindow = async (page: Page) => {
  await page.getByRole('dialog').getByLabel(/character name/i).fill('Árthás');
  await page.getByRole('dialog').getByLabel(/realm/i).fill('Argent Dawn');
  await sayWhere(page.getByRole('dialog'));
  await page.getByRole('dialog').getByRole('button', { name: /^order for/i }).click();
};
const WAYS: Record<string, { path: string; order: (page: Page) => Promise<void>; made?: object; now?: string }> = {
  'a service': {
    path: `/service/${SERVICE.id}`,
    order: async (page) => { await page.getByRole('button', { name: 'Order Now' }).click(); await inWindow(page); },
  },
  'a service of the catalogue': {
    path: '/services?game=game-1',
    order: async (page) => { await page.getByRole('article').getByRole('button', { name: 'Order', exact: true }).click(); await inWindow(page); },
  },
  'a pack': {
    path: '/bundle/bundle-1',
    order: async (page) => {
      await page.getByRole('button', { name: 'Order This Bundle' }).click();
      await page.getByPlaceholder('Your character name').fill('Árthás');
      await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Argent Dawn');
      await sayWhere(page);
      await page.getByRole('button', { name: 'Order for 80,000g' }).click();
    },
  },
  'a Custom Order': {
    path: '/services?game=game-1&category=custom_order',
    order: async (page) => {
      const form = page.locator('form').filter({ hasText: 'Submit Custom Order' });
      await form.getByRole('textbox', { name: 'What You Need' }).fill('A raid');
      await form.getByRole('combobox', { name: 'Category' }).selectOption('RAID');
      await sayWhere(form);
      await form.locator('textarea').fill('Heroic, with loot');
      await form.getByRole('button', { name: 'Submit Custom Order' }).click();
    },
    made: { ...ORDER, service_id: undefined, service_name: undefined, total_gold: 0, needs_price: true },
    now: 'Custom Order - Awaiting Quote:',
  },
  'a favourite': {
    path: '/dashboard',
    order: async (page) => { await page.getByRole('button', { name: 'Reorder', exact: true }).click(); await inWindow(page); },
  },
};

for (const [screen, size] of Object.entries(SCREENS)) {
  for (const [what, { path, order, made = ORDER, now = 'How to Pay:' }] of Object.entries(WAYS)) {
    test(`after ordering ${what} on ${screen}, the page of the order says what to do now`, async ({ page }) => {
      await page.setViewportSize(size);
      const { asked } = await open(page, path, { answers: { 'POST /orders/': made, '/orders/lookup/WOW-0100': made } });

      await order(page);

      await expect(page).toHaveURL('/lookup?order=WOW-0100');
      await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
      await isOnTheScreen(page.getByText(now));
      if (now === 'How to Pay:') await isOnTheScreen(page.getByRole('button', { name: 'I Sent the Gold' }));
      await expect(page.getByText('Order WOW-0100 created')).toBeVisible();
      await expect(page.getByRole('dialog')).toHaveCount(0);
      expect(asked.filter(({ method, path: to }) => method === 'POST' && /^\/orders\/$|reorder$/.test(to))).toHaveLength(1);
    });
  }
}

for (const [what, { path, order }] of Object.entries(WAYS)) {
  test(`${what} is not ordered twice while the page of the order is on its way`, async ({ page }) => {
    const { asked } = await open(page, path);
    await page.waitForLoadState('networkidle');
    let come = () => {};
    const held = new Promise<void>((resolve) => { come = resolve; });
    await page.route(/OrderLookup/, async (route) => { await held; await route.continue(); });  // a slow connection

    await order(page);
    await expect(page.getByText('Order WOW-0100 created')).toBeVisible();
    await expect(page.getByRole('button', { name: /Creating|Submitting|^\.\.\.$/ })).toBeDisabled();
    come();

    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    expect(asked.filter(({ method, path: to }) => method === 'POST' && /^\/orders\/$|reorder$/.test(to))).toHaveLength(1);
  });
}

// ------------------------------------------------------------------------------------------------ a saved character

const SAVED = { id: 'c-1', name: 'Árthás', realm: 'Argent Dawn', region: 'eu', faction: 'alliance', character_class: null, is_default: true };

for (const [what, agrees] of [['is updated if they ask for it', true], ['stays as it was if they do not', false]] as const) {
  test(`a saved character that was changed in an order ${what}`, async ({ page }) => {
    const { asked } = await open(page, `/service/${SERVICE.id}`, { answers: { 'GET /customer/characters': [SAVED], 'PATCH /customer/characters/c-1': SAVED } });
    await page.getByRole('button', { name: 'Order Now' }).click();
    const form = page.getByRole('dialog'), update = form.getByRole('checkbox', { name: 'Save these changes in Árthás too' });
    await form.getByLabel('Select saved character').selectOption('c-1');
    await expect(form.getByLabel(/character name/i)).toHaveValue('Árthás');
    await expect(update).toHaveCount(0);  // nothing was changed

    await form.getByLabel(/realm/i).fill('Draenor');
    await expect(update).not.toBeChecked();
    if (agrees) await update.check();
    await form.getByRole('button', { name: /^order for/i }).click();

    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    // It is asked for before the page of the order is
    const changes = asked.filter(({ method, path }) => method !== 'GET' && path.startsWith('/customer/characters'));
    expect(changes).toEqual(agrees ? [{ method: 'PATCH', path: '/customer/characters/c-1', body: { realm: 'Draenor' } }] : []);
  });
}

// ---------------------------------------------------------------------------------------- an answer that takes its time

test('an answer that comes while they write another order does not take it away, and says where the first one is', async ({ page }) => {
  const other = { ...SERVICE, id: '00000000-0000-0000-0000-000000000098', name: 'Level 80' };
  await open(page, '/services?game=game-1', {
    answers: { '/services': [SERVICE, other], [`/services/${other.id}/price`]: { total_gold: 80000, full_price: 80000, sale_name: null } },
  });
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('http://localhost:8000/orders/', async (route) => { await held; await route.fulfill({ json: ORDER }); });
  const card = (name: string) => page.getByRole('article', { name: new RegExp(name.replace('+', '\\+')) }).getByRole('button', { name: 'Order', exact: true });
  await card(SERVICE.name).click();
  await inWindow(page);
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await card(other.name).click();
  await page.getByRole('dialog').getByLabel(/character name/i).fill('Jaina');

  answer();

  const said = page.getByText('Order WOW-0100 created');
  await expect(said).toBeVisible();
  await expect(page.getByRole('dialog').getByLabel(/character name/i)).toHaveValue('Jaina');
  await expect(page).toHaveURL(/\/services/);
  await page.getByRole('button', { name: 'See it' }).click();
  await expect(page).toHaveURL('/lookup?order=WOW-0100');
});

test('an answer that comes while they write a Custom Order does not take it away either', async ({ page }) => {
  await open(page, '/services?game=game-1');
  let answer = () => {};
  const held = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('http://localhost:8000/orders/', async (route) => { await held; await route.fulfill({ json: ORDER }); });
  await page.getByRole('article').getByRole('button', { name: 'Order', exact: true }).click();
  await inWindow(page);
  await page.getByRole('dialog').getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('tab', { name: 'Custom Order' }).click();
  const request = page.locator('form').filter({ hasText: 'Submit Custom Order' }).locator('textarea');
  await request.fill('Heroic, with loot');

  answer();

  await expect(page.getByText('Order WOW-0100 created')).toBeVisible();
  await expect(page.getByRole('button', { name: 'See it' })).toBeVisible();
  await expect(request).toHaveValue('Heroic, with loot');
});
