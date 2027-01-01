import { expect, test, type Page } from '@playwright/test';

/** What somebody takes off their own account, what an admin reads before they delete one, and what a dispute gives back. The API is mocked:
 *  what it does with it is in backend/tests/test_deleted_people.py and test_dispute_refunds.py. */

const person = (role: string, changes: object = {}) => ({
  id: `${role}-1`, discord_id: '900000000000000002', discord_username: 'Live Person', discord_avatar: null, role, roles: ['customer', role],
  is_owner: role === 'admin', is_guild_member: true, is_banned: false, has_seen_walkthrough: true, email: 'one@example.com', battle_tag: 'One#1234',
  email_order_updates: true, wow_roles: [], ...changes,
});

/** `answers` by path, or by method and path. Returns what the page sent. */
async function open(page: Page, role: string, path: string, answers: Record<string, unknown> = {}) {
  const sent: { what: string; body: unknown }[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const what = `${route.request().method()} ${new URL(route.request().url()).pathname}`;
    if (!what.startsWith('GET')) sent.push({ what, body: route.request().postDataJSON() });
    const answer = answers[what] ?? answers[what.replace('GET ', '')];
    if (answer instanceof Error) await route.fulfill({ status: 500, json: { detail: answer.message } });
    else await route.fulfill({ json: answer ?? (what.endsWith(' /auth/me') ? person(role) : []) });
  });
  await page.goto(path);
  return sent;
}

test('an email and a Battle.net tag that are emptied in Settings are saved empty', async ({ page }) => {
  const sent = await open(page, 'customer', '/settings');
  await page.getByPlaceholder('your@email.com').fill('');
  await page.getByPlaceholder('YourTag#1234').fill('  ');

  await page.getByRole('button', { name: /Save/ }).click();

  await expect(page.getByText('Settings saved')).toBeVisible();
  const [saved] = sent.filter((one) => one.what === 'PATCH /auth/me');
  expect(saved.body).toEqual({ email: null, battle_tag: null, email_order_updates: true });
});

test('Settings says why an email is not saved', async ({ page }) => {
  const why = 'This is not an email address. It looks like name@example.com';
  await open(page, 'customer', '/settings');
  await page.route('http://localhost:8000/auth/me', (route) => (route.request().method() !== 'PATCH' ? route.fallback() : route.fulfill({
    status: 422, json: { detail: [{ type: 'value_error', loc: ['body', 'email'], msg: `Value error, ${why}` }] },
  })));
  await page.getByPlaceholder('your@email.com').fill('one@example');

  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByRole('alert').filter({ hasText: why })).toBeVisible();
  await expect(page.getByText('Settings saved')).toHaveCount(0);
  // It is not a notice that goes away: they have to correct it
  await page.waitForTimeout(3_500);
  await expect(page.getByText(why)).toBeVisible();
});

test('what an account had before does not stop the rest of Settings from being saved', async ({ page }) => {
  const sent = await open(page, 'customer', '/settings', { '/auth/me': person('customer', { battle_tag: 'Zug', email: 'zug at home' }) });
  await expect(page.getByPlaceholder('YourTag#1234')).toHaveValue('Zug');
  await page.getByText('Order Updates').click();

  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Settings saved')).toBeVisible();
  const [saved] = sent.filter((one) => one.what === 'PATCH /auth/me');
  expect(saved.body).toEqual({ email_order_updates: false });
});

test('Settings waits for what the account has, and does not take off what nobody touched', async ({ page }) => {
  const mine = person('booster', { battle_tag: null, email_order_updates: false, wow_roles: ['healer'] });
  const sent = await open(page, 'booster', '/', { '/auth/me': mine });
  let answer = () => {};
  const asked = new Promise<void>((resolve) => { answer = resolve; });
  // Slower than the code of the page: as somebody who comes from a link, and whose session has to be renewed first
  await page.route('http://localhost:8000/auth/me', async (route) => {
    if (route.request().method() === 'GET') await asked;
    await route.fallback();
  });
  await page.goto('/settings');
  await page.waitForLoadState('load');
  await page.waitForTimeout(500);
  await expect(page.getByPlaceholder('your@email.com')).toHaveCount(0);
  await expect(page.getByText('Please log in')).toHaveCount(0);
  answer();

  await expect(page.getByPlaceholder('your@email.com')).toHaveValue('one@example.com');
  await page.getByPlaceholder('YourTag#1234').fill('One#1234');
  await page.getByRole('button', { name: 'Save Changes' }).click();

  await expect(page.getByText('Settings saved')).toBeVisible();
  const [saved] = sent.filter((one) => one.what === 'PATCH /auth/me');
  expect(saved.body).toEqual({ battle_tag: 'One#1234', email_order_updates: false, wow_roles: ['healer'] });
});

// ------------------------------------------------------------------------------------------------ deleting somebody

const BRUNO = {
  ...person('booster'), id: 'b-1', discord_username: 'Bruno', admin_permissions: null, advertiser_tier: 'bronze', average_rating: null,
  ban_reason: null, is_available: true, referral_code: null, total_advertised_gold: 0, total_completed: 3, created_at: '2026-12-01T10:00:00',
};

async function askToDelete(page: Page, deletion: unknown, changes: object = {}, admin: object = {}) {
  const sent = await open(page, 'admin', '/admin/people/users', {
    '/auth/me': person('admin', admin),
    '/admin/users': [{ ...BRUNO, ...changes }], '/admin/users/b-1/deletion': deletion,
    'DELETE /admin/users/b-1': { message: 'Bruno has been removed, here and in Discord', discord: true },
  });
  await page.getByText('Bruno').first().click();
  await page.getByRole('button', { name: 'Delete User' }).click();
  return { sent, question: page.getByRole('alertdialog') };
}
const deleted = (sent: { what: string }[]) => sent.filter((one) => one.what.startsWith('DELETE')).length;

test('the question says what goes, what stays, and what nobody can delete from here', async ({ page }) => {
  const { sent, question } = await askToDelete(page, { open: [], orders: {}, has_history: true, balance: 1500 });

  await expect(question).toContainText('This deletes the data of Bruno for good. It cannot be undone.');
  await expect(question).toContainText('their name, picture, email, Battle.net tag, Discord ID and IP addresses');
  await expect(question).toContainText('Of a review only its stars stay');
  await expect(question).toContainText('Their orders, the gold and the payouts stay as they are, under “Deleted user”');
  await expect(question).toContainText('1,500g of balance');
  await expect(question).toContainText('Discord keeps what is there: their messages, the ones of the bot that name them, the tickets and the copies of the tickets. Delete those by hand');
  await expect(question).toContainText('If they sign in again, they start as somebody new');
  const button = question.getByRole('button', { name: 'Delete', exact: true });
  await expect(button).toBeDisabled();

  await question.getByRole('textbox').fill('DELETE');
  await button.click();

  await expect(page.locator('[data-sonner-toast]').filter({ hasText: 'Bruno has been removed, here and in Discord' })).toBeVisible();
  expect(deleted(sent)).toBe(1);
});

test('the question says only what is true of this account', async ({ page }) => {
  const { question } = await askToDelete(page, { open: [], orders: {}, has_history: false, balance: 0 }, { is_banned: true });

  await expect(question).toContainText('for good');
  await expect(question).not.toContainText('Deleted user');
  await expect(question).not.toContainText(/balance|owe/);
  await expect(question).toContainText('The ban here goes with the account. The one of the Discord server stays');
});

test('an affiliate who owes gold is not deleted, and the question says how much', async ({ page }) => {
  const { sent, question } = await askToDelete(page, { open: ['Bruno owes 2,000g as an affiliate. Their next commissions pay it, or an admin who has Manage Payments too forgives it in their panel'], orders: {}, has_history: true, balance: 0 });

  await expect(question).toContainText('Bruno cannot be deleted yet. This is still open:');
  await expect(question.getByRole('listitem')).toHaveText(['Bruno owes 2,000g as an affiliate. Their next commissions pay it, or an admin who has Manage Payments too forgives it in their panel']);
  await expect(question).not.toContainText('forgotten');
  await expect(question.getByRole('button')).toHaveText(['Close']);
  expect(deleted(sent)).toBe(0);
});

test('while something is open it says all of it, and there is nothing to confirm', async ({ page }) => {
  const open_ = ['An order is not over: WOW-1', '6,500g that they earned as a booster is not paid'];
  const { question } = await askToDelete(page, { open: open_, orders: { 'WOW-1': 'o-1' }, has_history: true, balance: 0 });

  await expect(question).toContainText('Bruno cannot be deleted yet');
  for (const one of open_) await expect(question.getByRole('listitem').filter({ hasText: one })).toBeVisible();
  await expect(question.getByRole('textbox')).toHaveCount(0);
  await expect(question.getByRole('button')).toHaveText(['Close']);
});

/** The number of an order that a partner sent has letters too (partner.py). */
const OPEN = {
  open: ['Orders are not over: PTR-9A3F0B12CD, PTR-A93F0B12CD, WOW-1, WOW-2 and 3 more', 'Their seat in a raid run is not over: RUN-12 (WOW-3)'],
  orders: { 'PTR-9A3F0B12CD': 'p-1', 'PTR-A93F0B12CD': 'p-2', 'WOW-1': 'o-1', 'WOW-2': 'o-2', 'WOW-3': 'o-3' }, has_history: true, balance: 0,
};

for (const width of [390, 768, 1366]) {
  test(`each number that is open opens its order or its raid run, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const { question } = await askToDelete(page, OPEN);

    for (const line of OPEN.open) await expect(question.getByRole('listitem').filter({ hasText: line })).toBeVisible();
    expect(await question.getByRole('link').evaluateAll((all) => all.map((one) => [one.textContent, one.getAttribute('href')]))).toEqual([
      ['PTR-9A3F0B12CD', '/admin/orders/p-1'], ['PTR-A93F0B12CD', '/admin/orders/p-2'],
      ['WOW-1', '/admin/orders/o-1'], ['WOW-2', '/admin/orders/o-2'], ['RUN-12', '/admin/raids/12'], ['WOW-3', '/admin/orders/o-3'],
    ]);
    const over = await question.evaluate((box) => [...box.querySelectorAll('*')].filter((one) => one.getBoundingClientRect().right > box.getBoundingClientRect().right).length);
    expect(over).toBe(0);

    await question.getByRole('link', { name: 'WOW-2' }).click();
    await expect(page).toHaveURL('/admin/orders/o-2');
    await expect(page.getByRole('alertdialog')).toHaveCount(0);
  });
}

test('an admin who cannot open the orders reads their numbers', async ({ page }) => {
  const { question } = await askToDelete(page, OPEN, {}, { is_owner: false, admin_permissions: ['MANAGE_USERS'] });

  for (const line of OPEN.open) await expect(question.getByRole('listitem').filter({ hasText: line })).toBeVisible();
  await expect(question.getByRole('link')).toHaveCount(0);
});

test('nobody is deleted without knowing what is open', async ({ page }) => {
  const { question } = await askToDelete(page, new Error('The database went away'));

  await expect(question).toContainText('Could not read what is open');
  await expect(question.getByRole('button', { name: 'Delete', exact: true })).toHaveCount(0);
});

// -------------------------------------------------------------------------------------------------- a dispute

const DISPUTE = {
  id: 'dispute-1', order_id: 'order-1', order_number: 'WOW-7', category: 'timing', subject: 'Late', description: 'Nobody came', status: 'resolved',
  resolution_type: 'full_refund', resolution_notes: 'They are right', refund_amount: 100000, refund_balance: 40000, discord_channel_id: null,
  created_at: '2026-12-26T10:00:00', updated_at: '2026-12-26T10:00:00', resolved_at: '2026-12-27T10:00:00',
};
/** As the API gives one alone: how it ended is apart, and who is in it has a name and a picture. */
const alone = ({ resolution_type, resolution_notes, refund_amount, refund_balance, resolved_at, ...one }: typeof DISPUTE | Record<string, unknown>, more: object = {}) => ({
  ...one, customer: { id: 'u', name: 'Eva', avatar: null }, booster: null, team: null, assigned_to: null, evidence: [], messages: [], context: null,
  resolution: resolution_type ? { type: resolution_type, notes: resolution_notes, refund_amount, refund_balance, resolved_at } : null, ...more,
});
const PANEL = { '/operations/disputes/stats': { total: 1, open: 1, resolved: 0, resolution_rate: 0, by_category: {} } };

for (const width of [390, 768, 1366]) {
  test(`the longest names do not run over what is next to them in the panel of a dispute, at ${width} px`, async ({ page }) => {
    const LONG = 'WWÑandúcórrêveïdîlêWWÁéíóúWWÇüœß';  // as long as one of Discord can be, and wide
    const whole = alone({ ...DISPUTE, status: 'open', resolution_type: null }, {
      customer: { id: 'u', name: LONG, avatar: null }, booster: { id: 'b', name: LONG }, run: null, gives_back: { gold: 60000, balance: 40000, is_cancelled: false }, another_writes: null,
    });
    await page.setViewportSize({ width, height: 844 });
    await open(page, 'admin', '/admin/orders/disputes?dispute=dispute-1', { ...PANEL, '/operations/disputes': { disputes: [] }, '/operations/disputes/dispute-1': whole });
    const panel = page.getByRole('dialog');

    await expect(panel.getByText(LONG)).toHaveCount(2);
    const over = await panel.evaluate((box, name) => {
      // Its letters, and not its box, which can be smaller than them. All at once: the panel comes in from the side
      const letters = (one: Element) => {
        const text = document.createRange();
        text.selectNodeContents(one);
        return text.getBoundingClientRect();
      };
      return [...box.querySelectorAll('span')].filter((one) => one.textContent === name).flatMap((one) => [
        letters(one.previousElementSibling!).right - letters(one).left, letters(one).right - box.getBoundingClientRect().right,
      ]);
    }, LONG);
    expect(over).toHaveLength(4);
    expect(Math.max(...over)).toBeLessThanOrEqual(0);
  });
}

for (const [balance, says] of [[40000, '100,000g, 40,000g of it as balance'], [100000, '100,000g as balance'], [0, '100,000g'], [null, '100,000g']] as const) {
  test(`the customer reads how a dispute gave back ${balance} of balance`, async ({ page }) => {
    const dispute = { ...DISPUTE, refund_balance: balance };
    await open(page, 'customer', '/disputes', {
      '/operations/disputes/my': { disputes: [dispute] }, '/operations/disputes/dispute-1': alone(dispute),
    });

    await expect(page.getByText(`Full Refund: ${says}`, { exact: true })).toBeVisible();
    await page.getByText('Late', { exact: true }).first().click();
    await expect(page.getByRole('dialog').getByText(`Full Refund: ${says}`, { exact: true })).toBeVisible();
  });

  test(`and so does the admin who opens it later: ${balance}`, async ({ page }) => {
    const dispute = { ...DISPUTE, refund_balance: balance };
    await open(page, 'admin', '/admin/orders/disputes?dispute=dispute-1', {
      ...PANEL, '/operations/disputes': { disputes: [] }, '/operations/disputes/dispute-1': alone(dispute, { run: null, gives_back: null, another_writes: null }),
    });

    await expect(page.getByRole('dialog').getByText('Refund', { exact: true }).locator('..')).toHaveText(`Refund${says}`);
  });
}

for (const [gives_back, says] of [
  [{ gold: 60000, balance: 0, is_cancelled: true }, 'A full refund of WOW-7 is 60,000g of gold.'],
  [{ gold: 60000, balance: 40000 }, 'A full refund of WOW-7 is 100,000g: 60,000g of gold and 40,000g of balance. A part of it is gold first.'],
  [{ gold: 60000, balance: 0 }, 'A full refund of WOW-7 is 60,000g of gold.'],
  [{ gold: 0, balance: 40000 }, 'A full refund of WOW-7 is 40,000g of balance.'],
  [{ gold: 0, balance: 0 }, 'Nothing is left to give back of WOW-7.'],
  [{ gold: 20000, balance: 40000, waits_for_payment: true }, 'WOW-7 waits for its payment, so a full refund is only what has arrived, 60,000g: 20,000g of gold and 40,000g of balance.'],
  [{ gold: 0, balance: 40000, waits_for_payment: true }, 'WOW-7 waits for its payment, so a full refund is only what has arrived: 40,000g of balance.'],
  [{ gold: 0, balance: 0, waits_for_payment: true }, 'WOW-7 waits for its payment, and there is nothing to give back.'],
] as [{ gold: number; balance: number; is_cancelled?: boolean; waits_for_payment?: boolean }, string][]) {
  test(`the admin reads what goes back before they solve it: ${gives_back.gold} and ${gives_back.balance}${gives_back.is_cancelled ? ', cancelled' : gives_back.waits_for_payment ? ', not paid yet' : ''}`, async ({ page }) => {
    const dispute = { ...DISPUTE, status: 'open', resolution_type: null };
    const gold = { run: null, gives_back, another_writes: null };
    await open(page, 'admin', '/admin/orders/disputes', { ...PANEL, '/operations/disputes': { disputes: [{
      ...dispute, customer_id: 'u', customer_name: 'Eva', booster_id: null, booster_name: null, assigned_to: null, assigned_name: null, evidence_count: 0,
      team: null, ...gold,
    }] }, '/operations/disputes/dispute-1': alone(dispute, gold) });
    await page.getByText('Late', { exact: true }).first().click();

    await expect(page.getByText(says)).toBeVisible();
    const how = page.getByText('The balance is of the customer again at once.');
    await expect(how).toHaveCount(gives_back.balance ? 1 : 0);
    const cancelled = !!gives_back.is_cancelled;
    await expect(page.getByText('Give the gold in the game, and write it down in the order as a refund.')).toHaveCount(gives_back.gold && !cancelled ? 1 : 0);
    // The API refuses to write that one down by hand
    await expect(page.getByText('its gold goes back in Refund, on the page of the order, and the customer confirms it with a code.')).toHaveCount(cancelled ? 1 : 0);
  });
}
