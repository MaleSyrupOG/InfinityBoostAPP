import { expect, test, type Page, type Route } from '@playwright/test';

/** The page that creates orders from a CSV file. The API is mocked: its rules have their own tests. */

// Playwright wants one for a file, and the project does not have the types of Node.
declare const Buffer: { from(text: string): any; alloc(size: number, fill: string): any };

const admin = (permissions: string[]) => ({
  id: 'admin-1', discord_id: '900000000000000003', discord_username: 'Import Admin', discord_avatar: null,
  role: 'admin', roles: ['customer', 'admin'], admin_permissions: permissions,
  is_guild_member: true, is_banned: false, has_seen_walkthrough: true,
});

const TEMPLATE = {
  columns: [
    { name: 'service_name', required: true, description: 'Name of an active service' },
    { name: 'faction', required: true, description: 'Faction: alliance or horde' },
    { name: 'total_gold', required: false, description: 'Price in gold' },
  ],
  example: 'service_name,faction,total_gold\nMythic+ 10 Key,horde,200000',
  max_rows: 500,
  max_mb: 1,
};

const CSV = 'service_name,faction,total_gold\nMythic+ 10 Key,horde,\n';
const MIXED = {
  total_rows: 3, successful: 2, failed: 1, errors: [{ row: 3, error: 'region: Use one of these: eu, us, kr, tw' }],
};
const ALL_WRONG = {
  total_rows: 2, successful: 0, failed: 2,
  errors: [{ row: 2, error: 'faction: It is empty' }, { row: 3, error: "service_name: No active service is called 'Nope'" }],
};
const ALL_RIGHT = { total_rows: 3, successful: 3, failed: 0, errors: [] };

/** `answers` are the ones of the import, in order. The list it returns has the files that arrived. */
async function open(page: Page, answers: ((route: Route) => Promise<void>)[] = [], permissions = ['MANAGE_ORDERS']) {
  const files: string[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/admin/bulk-import/orders' && route.request().method() === 'POST') {
      files.push(route.request().postData() ?? '');
      await answers[files.length - 1](route);
      return;
    }
    await route.fulfill({
      json: pathname === '/auth/me' ? admin(permissions) : pathname === '/admin/bulk-import/template' ? TEMPLATE : [],
    });
  });
  await page.goto('/admin/orders/import');
  const refused = page.getByText("You don't have permission to manage the orders.");
  await expect(page.getByRole('heading', { name: 'Bulk Import' }).or(refused)).toBeVisible();
  return files;
}

const says = (json: object, status = 200) => (route: Route) => route.fulfill({ status, json });
const input = (page: Page) => page.locator('input[type="file"]');
const choose = (page: Page, text = CSV, name = 'orders.csv') =>
  input(page).setInputFiles({ name, mimeType: 'text/csv', buffer: Buffer.from(text) });
const results = (page: Page) => page.getByRole('heading', { name: 'Import Results' }).locator('..');
const notice = (page: Page, text: string | RegExp) => page.locator('[data-sonner-toast]').filter({ hasText: text });
/** What stays in the page, and not a notice that goes away. */
const refusal = (page: Page, text: string) => page.getByRole('alert').filter({ hasText: text });

test('shows the columns of the template and what happens with the orders', async ({ page }) => {
  await open(page);

  const row = (name: string) => page.getByRole('row').filter({ hasText: name });
  await expect(row('service_name')).toContainText('Required');
  await expect(row('faction')).toContainText('Required');
  await expect(row('faction')).toContainText('alliance or horde');
  await expect(row('total_gold')).toContainText('Optional');
  await expect(page.getByText('Up to 500 orders and 1 MB in each file')).toBeVisible();
  await expect(page.getByText(/cancelled if it does not arrive in time.*No ticket is opened in Discord/)).toBeVisible();
});

test('a file with some wrong rows says which ones, why, and that the rest is done', async ({ page }) => {
  await open(page, [says(MIXED)]);

  await choose(page);

  const result = results(page);
  await expect(result).toContainText('Total rows: 3');
  await expect(result).toContainText('Successful: 2');
  await expect(result).toContainText('Failed: 1');
  await expect(result).toContainText('Row 3: region: Use one of these: eu, us, kr, tw');
  await expect(notice(page, '2 of 3 orders imported')).toBeVisible();
  // Whoever corrects this file and sends it again would create the other two twice.
  await expect(result).toContainText('they will be created twice');
});

test('a file where nothing is right shows no success', async ({ page }) => {
  await open(page, [says(ALL_WRONG)]);

  await choose(page);

  const result = results(page);
  await expect(result).toContainText('Row 2: faction: It is empty');
  await expect(result).toContainText("Row 3: service_name: No active service is called 'Nope'");
  await expect(notice(page, 'No orders were imported')).toBeVisible();
  await expect(notice(page, /\d orders? imported/)).toHaveCount(0);
  await expect(result).not.toContainText('twice');
});

test('a file with only the names of the columns says that it has no orders', async ({ page }) => {
  await open(page, [says({ total_rows: 0, successful: 0, failed: 0, errors: [] })]);

  await choose(page);

  await expect(notice(page, 'The file has no orders')).toBeVisible();
  await expect(notice(page, /\d orders? imported/)).toHaveCount(0);
});

test('a file that is all right says so', async ({ page }) => {
  const files = await open(page, [says(ALL_RIGHT)]);

  await choose(page, CSV, 'Pedidos.CSV');

  await expect(notice(page, '3 of 3 orders imported')).toBeVisible();
  await expect(results(page)).not.toContainText('Errors');
  expect(files).toHaveLength(1);
  expect(files[0]).toContain('Mythic+ 10 Key,horde,');
});

test('the same file can be chosen again once it is corrected', async ({ page }) => {
  const files = await open(page, [says(ALL_WRONG), says(ALL_RIGHT)]);
  await choose(page);
  await expect(results(page)).toContainText('Row 2');

  // A browser says nothing when somebody chooses the file that the field already has.
  await expect(input(page)).toHaveValue('');
  await choose(page, CSV.replace(',horde,', ',alliance,'));

  await expect(results(page)).toContainText('Successful: 3');
  await expect(results(page)).not.toContainText('Row 2');
  expect(files).toHaveLength(2);
  expect(files[1]).toContain('alliance');
});

test('a file that is refused shows the reason and not the result of the one before', async ({ page }) => {
  const reason = 'Nothing was imported. These columns are missing from the first row: faction';
  await open(page, [says(MIXED), says({ detail: reason }, 400)]);
  await choose(page);
  await expect(results(page)).toBeVisible();

  await choose(page);

  await expect(refusal(page, reason)).toBeVisible();
  await expect(results(page)).toHaveCount(0);
});

test('the reason of a refused file stays, whole, until another one is chosen', async ({ page }) => {
  // It says how to correct the first row: whoever does it needs more than the seconds that a notice lasts.
  const reason = 'Nothing was imported. These columns are not known: Precio, Prioridad, '
    + `${'a'.repeat(39)}…. The valid ones are: service_name, character_name, character_realm, region, faction, customer_discord_id, customer_name, notes, total_gold`;
  await page.clock.install();
  await open(page, [says({ detail: reason }, 400), says(ALL_RIGHT)]);
  await choose(page);
  await expect(refusal(page, 'The valid ones are')).toHaveText(new RegExp(reason.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

  await page.clock.fastForward(60_000);

  const shown = refusal(page, reason);
  await expect(shown).toBeVisible();
  expect(await shown.evaluate((box) => [box.scrollWidth <= box.clientWidth, box.scrollHeight <= box.clientHeight])).toEqual([true, true]);

  await choose(page, CSV);
  await expect(results(page)).toBeVisible();
  await expect(shown).toHaveCount(0);
});

test('a file that the page does not send does not keep the result of the one before', async ({ page }) => {
  const files = await open(page, [says(MIXED)]);
  await choose(page);
  await expect(results(page)).toBeVisible();

  await choose(page, CSV, 'orders.xlsx');

  await expect(notice(page, 'It is not a CSV file')).toBeVisible();
  await expect(results(page)).toHaveCount(0);
  expect(files).toHaveLength(1);
});

test('a file over the limit of the API is not sent', async ({ page }) => {
  const files = await open(page, [says(ALL_RIGHT)]);
  // The page takes the limit from the template: without it, the file would be sent for the API to refuse.
  await expect(page.getByText('1 MB in each file')).toBeVisible();
  const send = (size: number) =>
    input(page).setInputFiles({ name: 'orders.csv', mimeType: 'text/csv', buffer: Buffer.alloc(size, 'x') });

  await send(1024 * 1024 + 1);
  await expect(notice(page, 'It can have 1 MB at most.')).toBeVisible();
  expect(files).toHaveLength(0);

  await send(1024 * 1024);
  await expect(results(page)).toBeVisible();
  expect(files).toHaveLength(1);
});

test('a second file waits for the first', async ({ page }) => {
  let finish = () => {};
  const finished = new Promise<void>((resolve) => { finish = resolve; });
  await open(page, [async (route) => { await finished; await says(ALL_RIGHT)(route); }]);

  await choose(page);

  await expect(page.getByText('Importing orders...')).toBeVisible();
  await expect(input(page)).toBeDisabled();
  finish();
  await expect(notice(page, '3 of 3 orders imported')).toBeVisible();
  await expect(input(page)).toBeEnabled();
});

for (const { permission, links } of [{ permission: 'MANAGE_ORDERS', links: 1 }, { permission: 'VIEW_AUDIT_LOGS', links: 0 }]) {
  test(`an admin with ${permission} ${links ? 'finds' : 'does not find'} it in the menu`, async ({ page }) => {
    await open(page, [], [permission]);

    await expect(page.getByRole('link', { name: 'Command Center' })).toBeVisible();
    await expect(page.getByRole('complementary').getByRole('link', { name: 'Bulk Import' })).toHaveCount(links);
    if (!links) await expect(page.getByRole('link', { name: 'Bulk Import' })).toHaveCount(0);  // nor the route of the page that it cannot use
  });
}
