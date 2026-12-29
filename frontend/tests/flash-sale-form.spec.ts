import { test, expect, type Page } from '@playwright/test';

// The admin reads and writes their own time. The API keeps UTC without a zone, and accepts a date with one.
// In Spain the clock changes on 28 March and on 31 October 2027.
test.use({ timezoneId: 'Europe/Madrid' });

const SALE = {
  id: 'sale-1', name: 'Weekend', description: null, banner_image_url: null, discount_type: 'percentage', discount_value: 20,
  applies_to: 'all', category: null, service_ids: null, starts_at: '2027-03-27T19:00:00', ends_at: '2027-03-28T18:00:00',
  is_active: true, max_uses: 25, times_used: 0, show_on_homepage: false, homepage_priority: 7, time_remaining_seconds: 0,
  is_available: false, created_at: '2026-12-01T00:00:00',
};
const cors = {
  'access-control-allow-origin': 'http://127.0.0.1:49321', 'access-control-allow-credentials': 'true',
  'access-control-allow-headers': '*, authorization, content-type, x-csrf-token, x-requested-with', 'access-control-allow-methods': '*',
};

type Reply = { status: number; body: unknown };

/** The admin catalogue with this sale. Returns what the form sends. `reply` answers it. */
async function openCatalogue(page: Page, sale: object = SALE, reply: () => Reply = () => ({ status: 200, body: { flash_sale: SALE } })) {
  const sent: Array<Record<string, unknown>> = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route('http://localhost:8000/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: cors });
    const answers: Record<string, unknown> = {
      '/auth/me': {
        id: 'u1', discord_id: '1', discord_username: 'Admin', role: 'admin', roles: ['customer', 'admin'], is_guild_member: true,
        admin_permissions: ['*'], has_seen_walkthrough: true,
      },
      '/marketing/flash-sales/all': { flash_sales: [sale] }, '/marketing/bundles/all': { bundles: [] },
      '/operations/shifts': { shifts: [{
        id: 'shift-1', booster_id: 'b1', booster_name: 'Ana', start_time: '2027-03-27T23:30:00', end_time: '2027-03-28T03:00:00',
        status: 'available', specialties: [], max_orders: 3, orders_taken: 0, notes: null,
      }] },
    };
    // No figures: the page of the shifts leaves their cards out.
    const empty = path.startsWith('/operations/') ? null : [];
    let answer: Reply = { status: 200, body: answers[path] ?? empty };
    if (request.method() !== 'GET') {
      sent.push(request.postDataJSON());
      answer = reply();
    }
    await route.fulfill({ status: answer.status, headers: cors, contentType: 'application/json', body: JSON.stringify(answer.body) });
  });
  await page.goto('/admin/catalog/services');
  return sent;
}

const form = (page: Page) => page.getByRole('dialog');
const card = (page: Page) => page.locator('.bg-wow-accent').filter({ hasText: 'Weekend' });
const start = (page: Page) => form(page).getByLabel('Start Time');
const end = (page: Page) => form(page).getByLabel('End Time');
/** The moment that the API understands. */
const utc = (value: unknown) => new Date(/Z$|[+-]\d\d:\d\d$/.test(String(value)) ? String(value) : `${value}Z`).toISOString();

async function openEdit(page: Page) {
  await card(page).getByRole('button', { name: 'Edit' }).click();
}
const save = (page: Page) => form(page).getByRole('button', { name: 'Save Changes' }).click();

for (const { change, from, to, starts, ends } of [
  { change: 'March', from: '2027-03-27T20:00', to: '2027-03-28T20:00', starts: '2027-03-27T19:00:00.000Z', ends: '2027-03-28T18:00:00.000Z' },
  { change: 'October', from: '2027-10-30T20:00', to: '2027-10-31T20:00', starts: '2027-10-30T18:00:00.000Z', ends: '2027-10-31T19:00:00.000Z' },
]) {
  test(`a sale over the change of hour in ${change} starts and ends when the admin says`, async ({ page }) => {
    const sent = await openCatalogue(page);
    await page.getByRole('button', { name: '+ Add Flash Sale' }).click();
    await expect(form(page).getByText('Europe/Madrid')).toBeVisible(); // the form says whose time it is
    await form(page).getByLabel('Sale Name').fill('Spring');
    await form(page).getByLabel('Discount Value').fill('15');
    await start(page).fill(from);
    await end(page).fill(to);
    await form(page).getByRole('button', { name: 'Create Flash Sale' }).click();

    await expect(form(page)).toHaveCount(0);
    expect([utc(sent[0].starts_at), utc(sent[0].ends_at)]).toEqual([starts, ends]);
  });
}

for (const { name, starts_at, ends_at, shown } of [
  { name: 'in March', starts_at: '2027-03-27T19:00:00', ends_at: '2027-03-28T18:00:00', shown: ['2027-03-27T20:00', '2027-03-28T20:00'] },
  { name: 'in October', starts_at: '2027-10-30T18:00:00', ends_at: '2027-10-31T19:00:00', shown: ['2027-10-30T20:00', '2027-10-31T20:00'] },
  // 02:30 happens twice that night: what the field shows does not say which one it is
  { name: 'in the hour that is repeated', starts_at: '2027-10-31T00:30:00', ends_at: '2027-10-31T01:30:00', shown: ['2027-10-31T02:30', '2027-10-31T02:30'] },
  { name: 'with seconds', starts_at: '2027-06-01T10:00:15', ends_at: '2027-06-01T10:00:45.500000', shown: ['2027-06-01T12:00', '2027-06-01T12:00'] },
]) {
  test(`saving a sale ${name} without touching its dates does not move them`, async ({ page }) => {
    const sent = await openCatalogue(page, { ...SALE, starts_at, ends_at });
    await openEdit(page);
    await expect(start(page)).toHaveValue(shown[0]);
    await expect(end(page)).toHaveValue(shown[1]);

    await form(page).getByLabel('Sale Name').fill('Another name');
    await save(page);

    await expect(form(page)).toHaveCount(0);
    expect(sent[0]).toMatchObject({ name: 'Another name' });
    expect([utc(sent[0].starts_at), utc(sent[0].ends_at)]).toEqual([utc(starts_at), utc(ends_at)]);
  });
}

test('changing the end of a sale leaves its start', async ({ page }) => {
  const sent = await openCatalogue(page);
  await openEdit(page);
  await end(page).fill('2027-03-29T09:15');
  await save(page);

  await expect(form(page)).toHaveCount(0);
  expect([utc(sent[0].starts_at), utc(sent[0].ends_at)]).toEqual(['2027-03-27T19:00:00.000Z', '2027-03-29T07:15:00.000Z']);
});

test('saving a sale keeps its limit and its place on the homepage', async ({ page }) => {
  const sent = await openCatalogue(page);
  await openEdit(page);
  await expect(form(page).getByLabel(/Max Uses/)).toHaveValue('25');
  await save(page);
  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject({ max_uses: 25, show_on_homepage: false });

  await openEdit(page);
  await form(page).getByLabel('Show on Homepage').selectOption('true');
  await form(page).getByLabel(/Max Uses/).fill('0'); // the form says that it means without a limit
  await save(page);
  await expect(form(page)).toHaveCount(0);
  expect(sent[1]).toMatchObject({ max_uses: 0, show_on_homepage: true, homepage_priority: 7 });
});

test('the description and the banner of a sale can be taken off', async ({ page }) => {
  const texts = { description: 'Two days only', banner_image_url: 'https://example.com/banner.jpg' };
  const sent = await openCatalogue(page, { ...SALE, ...texts });
  await openEdit(page);
  await save(page);
  await expect(form(page)).toHaveCount(0);
  expect(sent[0]).toMatchObject(texts);

  await openEdit(page);
  await form(page).getByLabel('Description (optional)').fill('');
  await form(page).getByLabel('Banner Image URL (optional)').fill('');
  await save(page);
  await expect(form(page)).toHaveCount(0);
  expect(sent[1]).toMatchObject({ description: null, banner_image_url: null });
});

test('a form that opens late does not take the keys of whoever already writes in it', async ({ page }) => {
  // The panel moved the focus to its close button in the next frame. When that frame came late, the key that deletes went to the
  // button, and the text that the admin thought they had deleted was saved.
  await openCatalogue(page, { ...SALE, description: 'Two days only' });
  await expect(card(page)).toBeVisible();
  await page.evaluate(() => {
    const now = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (run) => window.setTimeout(() => now(run), 400);
  });
  await openEdit(page);
  const description = form(page).getByLabel('Description (optional)');
  await description.focus();
  await description.selectText();
  await page.waitForTimeout(700);
  await page.keyboard.press('Delete');

  await expect(description).toBeFocused();
  await expect(description).toHaveValue('');
});

test('a panel that opens has the focus, and Escape closes it', async ({ page }) => {
  await openCatalogue(page);
  await openEdit(page);

  await expect(form(page).getByRole('button', { name: 'Close panel' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(form(page)).toHaveCount(0);
});

for (const { name, reply, said } of [
  { name: 'a bad discount', said: 'Percentage discount cannot exceed 100',
    reply: { status: 422, body: { detail: [{ type: 'value_error', loc: ['body'], msg: 'Value error, Percentage discount cannot exceed 100' }] } } },
  { name: 'a field with a wrong value', said: 'homepage_priority: Input should be greater than or equal to 0',
    reply: { status: 422, body: { detail: [{ type: 'greater_than_equal', loc: ['body', 'homepage_priority'], msg: 'Input should be greater than or equal to 0' }] } } },
  { name: 'an end before the start', said: 'The sale must end after it starts', reply: { status: 422, body: { detail: 'The sale must end after it starts' } } },
  { name: 'another sale at the same time', said: 'Overlapping flash sale exists: Black Friday',
    reply: { status: 409, body: { detail: { message: 'Overlapping flash sale exists', conflicting_sale: { id: 'x', name: 'Black Friday' } } } } },
  { name: 'a failure without a reason', said: 'Request failed with status code 502', reply: { status: 502, body: '' } },
]) {
  test(`the form says why the API refuses ${name}`, async ({ page }) => {
    const answers: Reply[] = [reply, { status: 200, body: { flash_sale: SALE } }];
    const sent = await openCatalogue(page, SALE, () => answers.shift()!);
    await openEdit(page);
    await form(page).getByLabel('Discount Value').fill('55');
    await save(page);

    await expect(form(page).getByRole('alert')).toHaveText(said);
    await expect(form(page).getByLabel('Discount Value')).toHaveValue('55'); // nothing has to be typed again
    await save(page);
    await expect(form(page)).toHaveCount(0);
    expect(sent).toHaveLength(2);

    await openEdit(page);
    await expect(form(page).getByRole('alert')).toHaveCount(0);
  });
}

test('the form itself refuses an end before the start', async ({ page }) => {
  const sent = await openCatalogue(page);
  await openEdit(page);
  await end(page).fill('2027-03-27T19:59');
  await save(page);

  await expect(form(page).getByRole('alert')).toHaveText('End time must be after start time');
  expect(sent).toEqual([]);
});

test('the shifts of the boosters are read as UTC', async ({ page }) => {
  await openCatalogue(page);
  await page.goto('/admin/analytics/operations');

  await expect(page.getByRole('row', { name: /Ana/ })).toContainText('3/28/2027, 12:30:00 AM');
  await expect(page.getByRole('row', { name: /Ana/ })).toContainText('3/28/2027, 5:00:00 AM');
});
