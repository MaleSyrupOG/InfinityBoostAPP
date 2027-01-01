import { expect, test, type Locator, type Page } from '@playwright/test';
import { fitsTheScreen, open, ORDER, sayWhere, SCREENS, SERVICE } from './shop';

/** Who receives the gold of an order, and who can invite them in the game, depend on the region and the faction of their character. So no form
 *  has one chosen that they did not say. What they said before is there: in the page, in a saved character or in the order that they repeat. */

interface Form { path: string; place: (page: Page) => Locator; fill: (page: Page) => Promise<void>; send: RegExp; asks: 'as it is sent' | 'before' }

const inWindow = async (page: Page) => {
  await page.getByRole('dialog').getByLabel(/character name/i).fill('Árthás');
  await page.getByRole('dialog').getByLabel(/realm/i).fill('Argent Dawn');
};
const FORMS: Record<string, Form> = {
  'a service': { path: `/service/${SERVICE.id}?order=true`, place: (page) => page.getByRole('dialog'), fill: inWindow, send: /^Order for/, asks: 'as it is sent' },
  'a service of the catalogue': { path: `/services?order=${SERVICE.id}`, place: (page) => page.getByRole('dialog'), fill: inWindow, send: /^Order for/, asks: 'as it is sent' },
  'a pack': {
    path: '/bundle/bundle-1?order=true', place: (page) => page.getByRole('main'), send: /^Order for/, asks: 'before',
    fill: async (page) => {
      await page.getByPlaceholder('Your character name').fill('Árthás');
      await page.getByPlaceholder('e.g., Illidan, Ragnaros').fill('Argent Dawn');
    },
  },
  'Custom Order': {
    path: '/services?category=custom_order', place: (page) => page.locator('form').filter({ hasText: 'Submit Custom Order' }), send: /^Submit Custom Order$/,
    asks: 'before',
    fill: async (page) => {
      await page.getByRole('textbox', { name: 'What You Need' }).fill('A raid');
      await page.getByPlaceholder(/^Tell us exactly/).fill('Heroic, with loot');
      await page.getByRole('combobox', { name: 'Category' }).selectOption('RAID');
    },
  },
};
const chosen = (place: Locator) => place.getByRole('radio', { checked: true });
const orders = (asked: { method: string; path: string; body: any }[]) => asked.filter(({ method, path }) => method === 'POST' && path === '/orders/').map(({ body }) => body);

for (const [screen, size] of Object.entries(SCREENS)) {
  for (const [what, { path, place, fill, send, asks }] of Object.entries(FORMS)) {
    test(`the form of ${what} has no region and no faction chosen, and asks for them, on ${screen}`, async ({ page }) => {
      await page.setViewportSize(size);
      const { asked } = await open(page, path);
      const form = place(page), button = form.getByRole('button', { name: send });
      await expect(form.getByRole('group', { name: /^Region/ })).toHaveCount(1);
      await expect(form.getByRole('group', { name: /^Faction/ })).toHaveCount(1);
      await fill(page);

      await expect(chosen(form)).toHaveCount(0);
      if (asks === 'before') {
        await expect(form.getByText('Still to choose: Region, Faction')).toBeVisible();
        await expect(button).toBeDisabled();
      } else {
        await button.click();
        await expect(form.getByRole('alert')).toHaveText([/Region is required/, /Faction is required/]);
        await expect(form.getByRole('group', { name: /^Region/ })).toBeFocused();
      }
      expect(orders(asked)).toEqual([]);
      expect(await fitsTheScreen(page)).toBe(true);

      await sayWhere(form, { region: 'US', faction: 'Horde' });
      await expect(form.getByText('Still to choose')).toHaveCount(0);
      await expect(form.getByRole('alert')).toHaveCount(0);
      await button.click();

      await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
      expect(orders(asked)).toEqual([expect.objectContaining({ region: 'us', faction: 'horde' })]);
    });
  }
}

for (const [what, { path, place }] of Object.entries(FORMS)) {
  test(`the form of ${what} has the region that they had said, and no faction`, async ({ page }) => {
    await open(page, `${path}&region=us`);
    await expect(chosen(place(page))).toHaveCount(1);
    await expect(place(page).getByRole('radio', { name: 'US', exact: true })).toBeChecked();

    // And the one of another day, which the browser keeps
    await page.evaluate(() => localStorage.setItem('preferred_region', 'kr'));
    await page.goto(path);
    await expect(place(page).getByRole('radio', { name: 'KR', exact: true })).toBeChecked();
    await expect(chosen(place(page))).toHaveCount(1);
  });
}

test('the arrows and the space choose them too', async ({ page }) => {
  await open(page, FORMS['a service'].path);
  const form = page.getByRole('dialog');
  await form.getByRole('radio', { name: 'EU', exact: true }).focus();
  await page.keyboard.press('Space');
  await page.keyboard.press('ArrowRight');
  await expect(form.getByRole('radio', { name: 'US', exact: true })).toBeChecked();
  await expect(chosen(form)).toHaveCount(1);
});

const SAVED = { id: 'c-1', name: 'Thráll', realm: 'Illidan', region: 'us', faction: 'horde', character_class: null, is_default: true };

test('a saved character says its region and its faction, and the price is the one of its region', async ({ page }) => {
  const prices: Record<string, number> = { eu: 80000, us: 72000 };
  const { asked } = await open(page, FORMS['a service'].path, { answers: {
    'GET /customer/characters': [SAVED],
    [`/services/${SERVICE.id}/price`]: (body) => ({ json: { total_gold: prices[body.region], full_price: prices[body.region], sale_name: null } }),
  } });
  const form = page.getByRole('dialog');
  await form.getByLabel('Saved Character').selectOption('c-1');

  await expect(form.getByRole('radio', { name: 'US', exact: true })).toBeChecked();
  await expect(form.getByRole('radio', { name: 'Horde', exact: true })).toBeChecked();
  await form.getByRole('button', { name: 'Order for 72,000g' }).click();
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  expect(orders(asked)).toEqual([expect.objectContaining({ region: 'us', faction: 'horde', character_name: 'Thráll', expected_price: 72000 })]);

  // Another one, which nobody has saved, starts with nothing
  await page.goto(FORMS['a service'].path);
  await form.getByLabel('Saved Character').selectOption('c-1');
  await form.getByLabel('Saved Character').selectOption('');
  await expect(chosen(form)).toHaveCount(0);
});

test('a saved character of a region where the service is not sold does not say it', async ({ page }) => {
  const here = { ...SERVICE, price_us: 0 };
  await open(page, FORMS['a service'].path, { answers: { 'GET /customer/characters': [SAVED], [`/services/${SERVICE.id}`]: here } });
  const form = page.getByRole('dialog');
  await expect(form.getByRole('radio', { name: 'US', exact: true })).toHaveCount(0);
  await form.getByLabel('Saved Character').selectOption('c-1');

  await expect(chosen(form)).toHaveCount(1);  // the faction
  await expect(form.getByText('This character is on US')).toBeVisible();
});

const KOREAN = { ...SAVED, id: 'c-2', name: 'Jaina', region: 'kr', faction: 'alliance', is_default: false };
const NOT_IN_KR = { ...SERVICE, price_kr: 0 };

for (const [before, path, first] of [['that they had said', `${FORMS['a service'].path}&region=us`, null], ['of another character', FORMS['a service'].path, 'c-1']] as const) {
  test(`a saved character of a region where the service is not sold does not take the one ${before}`, async ({ page }) => {
    const { asked } = await open(page, path, { answers: { 'GET /customer/characters': [SAVED, KOREAN], [`/services/${SERVICE.id}`]: NOT_IN_KR } });
    const form = page.getByRole('dialog'), region = form.getByRole('group', { name: /^Region/ });
    if (first) await form.getByLabel('Saved Character').selectOption(first);
    await expect(region.getByRole('radio', { name: 'US', exact: true })).toBeChecked();

    await form.getByLabel('Saved Character').selectOption('c-2');

    await expect(chosen(region)).toHaveCount(0);
    await expect(form.getByText('Save these changes in Jaina too')).toHaveCount(0);  // they changed nothing of it
    await form.getByRole('button', { name: /^Order for/ }).click();
    await expect(form.getByRole('alert')).toHaveText([/Region is required/]);
    expect(orders(asked)).toEqual([]);
  });
}

test('an order that is repeated where the service is not sold any more asks for the region', async ({ page }) => {
  const { asked } = await open(page, `/service/${SERVICE.id}?reorder=order-9`, { answers: {
    [`/services/${SERVICE.id}`]: NOT_IN_KR,
    '/orders/order-9': { ...ORDER, id: 'order-9', status: 'completed', region: 'kr', faction: 'horde', character_class: null, selected_options: null, notes: null },
  } });
  const form = page.getByRole('dialog');
  await expect(form.getByRole('radio', { name: 'Horde', exact: true })).toBeChecked();
  await form.getByRole('button', { name: /^Order for/ }).click();

  await expect(form.getByRole('alert')).toHaveText([/Region is required/]);
  expect(orders(asked)).toEqual([]);
});

test('the order that they repeat says both, and their notes of then without who booked it', async ({ page }) => {
  const { asked } = await open(page, `/service/${SERVICE.id}?reorder=order-9`, { answers: {
    '/orders/order-9': { ...ORDER, id: 'order-9', status: 'completed', region: 'kr', faction: 'horde', character_class: null, selected_options: null, notes: '[Booked by advertiser: Bruno]\nBe quick' },
  } });
  const form = page.getByRole('dialog');
  await expect(form.getByRole('radio', { name: 'KR', exact: true })).toBeChecked();
  await expect(form.getByRole('radio', { name: 'Horde', exact: true })).toBeChecked();
  await form.getByRole('button', { name: /^Order for/ }).click();

  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
  expect(orders(asked)).toEqual([expect.objectContaining({ region: 'kr', faction: 'horde', notes: 'Be quick' })]);
});

test('the window that is closed and opened again has what they said, and nothing else', async ({ page }) => {
  await open(page, FORMS['a service'].path);
  const form = page.getByRole('dialog');
  await sayWhere(form);
  await form.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('button', { name: 'Order Now' }).click();

  await expect(form.getByRole('group', { name: /^Faction/ })).toBeVisible();
  await expect(chosen(form)).toHaveCount(2);
});
