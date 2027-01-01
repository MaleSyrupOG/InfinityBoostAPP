/// <reference path="./node.d.ts" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { BUYER, open } from './shop';

/** Who has no picture, or one that does not load, is the first letter of their name, on the web and in the three panels. The API is mocked. */

const GONE = 'https://cdn.discordapp.com/avatars/1/gone.png', THERE = '/logo.webp';
const BOSS = { ...BUYER, id: 'admin-1', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const at = '2026-12-26T18:30:00';
const person = (name: string, discord_avatar: string | null) => ({ ...BUYER, id: name, discord_id: name, discord_username: name, discord_avatar, created_at: at, updated_at: at, total_completed: 0, total_advertised_gold: 0, average_rating: null, advertiser_tier: 'bronze' });
/** The letter next to the name of somebody. */
const letter = (page: Page, name: string, where = page.locator('body')) => where.getByText(name, { exact: true }).filter({ visible: true }).first()
  .locator('xpath=ancestor::*[.//*[@data-avatar]][1]').locator('[data-avatar]').first();

/** It is this letter, and it is painted. */
async function isLetter(avatar: Locator, says: string) {
  await expect(avatar).toHaveAttribute('data-letter', says);
  expect(await avatar.evaluate((one) => [getComputedStyle(one, '::before').content, one.clientWidth > 10])).toEqual([`"${says}"`, true]);
}

test('the list of the users has a picture or a letter for everybody', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await open(page, '/admin/people/users', { user: BOSS, answers: { '/admin/users': [person('árthás', null), person('Zoë', GONE), person('Bruno', THERE), person('🎲dice', null), person('_xX', null)] } });
  const main = page.getByRole('main');

  for (const [name, says] of [['árthás', 'Á'], ['Zoë', 'Z'], ['🎲dice', '🎲'], ['_xX', '_']]) await isLetter(letter(page, name, main), says);
  await expect(letter(page, 'Bruno', main)).toHaveAttribute('src', THERE);
  expect(await main.locator('img').evaluateAll((all) => all.filter((one) => !(one as HTMLImageElement).naturalWidth).length)).toBe(0);  // none is broken
  await main.getByText('Zoë', { exact: true }).first().click();
  await isLetter(letter(page, 'Zoë', page.getByRole('dialog')), 'Z');
});

test('a new picture is tried although the one of before did not load', async ({ page }) => {
  let picture = GONE;
  await page.clock.install();
  await open(page, '/admin/people/users', { user: BOSS, answers: {
    '/admin/users': () => ({ json: [{ ...person('Zoë', picture), id: 'zoe' }] }), 'PATCH /admin/users/zoe': { roles_in_discord: true },
  } });
  await isLetter(letter(page, 'Zoë', page.getByRole('main')), 'Z');

  picture = THERE;
  await page.getByRole('main').getByText('Zoë', { exact: true }).first().click();
  await page.getByRole('dialog').getByRole('checkbox', { name: 'Booster' }).click();  // what an admin saves is read again

  await expect(letter(page, 'Zoë', page.getByRole('main'))).toHaveAttribute('src', THERE);
});

for (const [where, path, user] of [
  ['the website', '/', person('Zoë', GONE)], ['the admins', '/admin', { ...BOSS, discord_username: 'Zoë', discord_avatar: GONE }],
  ['the boosters', '/booster/queue', { ...person('Zoë', null), role: 'booster', roles: ['booster'] }],
  ['the advertisers', '/advertiser/orders', { ...person('Zoë', GONE), role: 'advertiser', roles: ['advertiser'] }],
] as const) {
  test(`who is signed in is a letter in the header of ${where}`, async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await open(page, path, { user });

    await isLetter(letter(page, 'Zoë', page.getByRole('banner')), 'Z');
  });
}

test('the boosters of the website and of the orders are a letter too', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const booster = { ...person('Ñoño', GONE), is_available: true, average_rating: 5, total_completed: 1, booster_bio: null, booster_specialties: [], badges: [] };
  await open(page, '/', { user: null, answers: { '/customer/boosters': [booster] } });
  await isLetter(letter(page, 'Ñoño', page.getByRole('main')), 'Ñ');

  const order = { id: 'o-1', order_number: 'WOW-0001', status: 'in_progress', service_name: 'Mythic+ 10', total_gold: 5, gold_paid: 5, customer_discord_username: 'Zoë', customer_discord_avatar: GONE, booster_id: 'Ñoño', order_boosters: [], required_boosters: 1, created_at: at };
  await open(page, '/admin/orders', { user: BOSS, answers: { 'GET /orders/': { orders: [order], total: 1, page: 1, page_size: 20 }, '/admin/boosters': [booster] } });
  await isLetter(letter(page, 'Zoë', page.getByRole('main')), 'Z');
  await isLetter(letter(page, 'Ñoño', page.getByRole('main')), 'Ñ');
});

for (const width of [390, 768, 1366]) for (const path of ['/admin/orders', '/admin/people/reviews', '/admin/payments/booster']) {
  test(`somebody who was deleted is a letter, and their name opens nothing, at ${width} px: ${path}`, async ({ page }) => {
    // As the API gives the history of an account that is gone (accounts.py): it has no picture, and it is no booster any more
    const GONE_NAME = 'Deleted user', long = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý';
    const order = { id: 'o-1', order_number: 'WOW-0001', status: 'completed', service_name: 'Mythic+ 10', total_gold: 5, gold_paid: 5, customer_discord_username: GONE_NAME, customer_discord_avatar: null, booster_id: 'gone', order_boosters: [{ id: 'p-1', booster_id: 'gone', booster_name: GONE_NAME, role: 'lead', status: 'completed' }], required_boosters: 1, created_at: at };
    const review = { id: 'r-1', order_id: 'o-1', order_number: 'WOW-0001', rating: 5, comment: null, is_public: true, customer_name: GONE_NAME, customer_avatar: null, booster_name: GONE_NAME, booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', created_at: at, updated_at: null };
    const total = { booster_id: 'gone', booster_name: GONE_NAME, booster_avatar: null, total_earnings: 5, total_paid: 5, total_unpaid: 0, pending_payout: 0, order_count: 1 };
    const answers = {
      'GET /orders/': { orders: [order], total: 1, page: 1, page_size: 20 }, '/admin/boosters': [person(long, null)], '/admin/reviews': { reviews: [review], stats: null },
      '/admin/booster-earnings': { orders: [], booster_totals: [total] }, '/booster-payments/queue': { queue: [], active_payments: [] }, '/booster-payments': { payments: [], total: 0 },
    };
    await page.setViewportSize({ width, height: 844 });
    await open(page, path, { user: BOSS, answers });
    const main = page.getByRole('main');

    await isLetter(letter(page, GONE_NAME, main), 'D');
    await expect(main.getByRole('link').filter({ hasText: GONE_NAME })).toHaveCount(0);
  });
}

const LONG = 'WWÑandúcórrêveïdîlêWWÁéíóúWWÇüœß';  // as long as one of Discord can be, and wide
const long = { ...person(LONG, null), id: 'long' };
for (const [path, user] of [
  ['/', null], ['/boosters/long', null], ['/join-team?as=both', long], ['/join-team?as=booster', { ...long, is_guild_member: false }],
  ['/admin/people/reviews', BOSS], ['/admin/payments/booster', BOSS], ['/admin/people/users', BOSS],
] as const) {
  test(`the longest name fits next to its picture on a phone: ${path}, ${user ? user.roles[user.roles.length - 1] : 'signed out'}`, async ({ page }) => {
    const booster = { ...long, is_available: true, average_rating: 5, total_completed: 1, booster_bio: null, booster_specialties: [], badges: [], recent_reviews: [], reviews: [] };
    const review = { id: 'r-1', order_id: 'o-1', order_number: 'WOW-0001', rating: 5, comment: 'Fast', is_public: true, customer_name: LONG, customer_avatar: null, booster_name: LONG, booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', created_at: at, updated_at: null };
    const total = { booster_id: 'long', booster_name: LONG, booster_avatar: null, total_earnings: 5, total_paid: 5, total_unpaid: 0, pending_payout: 0, order_count: 1 };
    const answers = {
      '/customer/boosters': [booster], '/customer/boosters/long': booster, '/admin/users': [long], '/admin/reviews': { reviews: [review], stats: null },
      '/applications/mine': { booster: { state: 'open' }, advertiser: { state: 'has_role' } },
      '/admin/booster-earnings': { orders: [], booster_totals: [total] }, '/booster-payments/queue': { queue: [], active_payments: [] }, '/booster-payments': { payments: [], total: 0 },
    };
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, path, { user, answers });
    const names = page.getByRole('main').getByText(LONG).filter({ visible: true });
    await expect(names.first()).toBeVisible();
    if (path === '/admin/people/users') {
      await names.first().click();
      await expect(page.getByRole('dialog').getByText(LONG).first()).toBeVisible();
    }
    for (const name of await page.locator('main, [role=dialog]').getByText(LONG).filter({ visible: true }).all()) {
      // Its letters, and not its box, which can be smaller than them
      const right = await name.evaluate((one) => {
        const text = document.createRange(), around = one.closest('.card, .bg-wow-accent, li, [role=dialog]')!;
        text.selectNodeContents(one);
        const letters = getComputedStyle(one).textOverflow === 'ellipsis' ? one : text;  // what does not fit is cut there, and it is seen
        return letters.getBoundingClientRect().right - around.getBoundingClientRect().right;
      });
      expect(right).toBeLessThanOrEqual(0);
    }
  });
}

test('All Orders names a booster who was deleted, in the list, in its panel and in the file', async ({ page }) => {
  // The list of the boosters has only who is one now: the order says who did it
  const order = { id: 'o-1', order_number: 'WOW-0001', status: 'completed', service_name: 'Mythic+ 10', total_gold: 5, gold_paid: 5, customer_discord_username: 'Zoë', customer_discord_avatar: null, booster_id: 'gone', booster_discord_username: 'Deleted user', booster_discord_avatar: null, order_boosters: [], required_boosters: 1, character_name: 'Árthás', character_realm: 'Argent Dawn', region: 'eu', faction: 'horde', created_at: at, updated_at: at };
  const answers = { 'GET /orders/': { orders: [order], total: 1, page: 1, page_size: 20 }, '/admin/boosters': [person('Ñoño', null)] };
  for (const width of [390, 768, 1366]) {
    await page.setViewportSize({ width, height: 844 });
    await open(page, '/admin/orders', { user: BOSS, answers });
    await isLetter(letter(page, 'Deleted user', page.getByRole('main')), 'D');
  }
  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export CSV' }).click()]);
  expect(readFileSync((await file.path())!, 'utf8').split('\r\n')[1]).toContain(',Deleted user,');

  await page.getByRole('main').getByText('WOW-0001').click();
  const panel = page.getByRole('dialog', { name: 'Order WOW-0001' });
  await expect(panel.getByText('Deleted user', { exact: true })).toHaveCount(1);
  await expect(panel.getByText('Unknown')).toHaveCount(0);
});

/** The cells that a sheet makes of a file. In Spain and in half of Europe it cuts a line where there is a ';'. */
function cellsOf(text: string, separator: string): string[] {
  const cells: string[] = [];
  for (let at = 0; at <= text.length; at++) {
    let cell = '';
    if (text[at] === '"') {
      for (at++; at < text.length && (text[at] !== '"' || text[at + 1] === '"'); at++) cell += text[at] === '"' ? text[at++] : text[at];
      at++;
    }
    while (at < text.length && text[at] !== separator && !'\r\n'.includes(text[at])) cell += text[at++];
    cells.push(cell);
  }
  return cells;
}

test('a name in the file of a table is only text for whoever opens it as a sheet', async ({ page }) => {
  const inside = ['x;=1+1;y', 'x\t=1+1', 'x\n=1+1', 'x; @Bea', 'x;"=1+1"', 'x,;-Ana-', '1;-500', 'x;=', '1;2', 'Azjol-Nerub', '-500'];
  const names = ['=1+1', '+34 600', '-Ana-', '@Bea', '\t=2+2', '-', 'Zoë = Bea', ...inside];
  const orders = names.map((name, i) => ({
    id: `o-${i}`, order_number: `WOW-000${i}`, status: 'completed', service_name: 'Mythic+ 10', total_gold: 5, gold_paid: 5, customer_discord_username: name,
    customer_discord_avatar: null, booster_id: null, created_at: '2026-12-20T10:00:00', updated_at: '2026-12-20T10:00:00',
  }));
  await open(page, '/admin/orders', { user: BOSS, answers: { 'GET /orders/': { orders, total: names.length, page: 1, page_size: 20 }, '/admin/boosters': [] } });
  await expect(page.getByRole('main').getByText('WOW-0006')).toBeVisible();

  const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Export CSV' }).click()]);

  const text = readFileSync((await file.path())!, 'utf8');
  for (const said of [",'=1+1,", ",'+34 600,", ",'-Ana-,", ",'@Bea,", ",\t'=2+2,", ',-,', ',Zoë = Bea,', ",x;'=1+1;y,", ',1;2,', ',Azjol-Nerub,', ',-500,']) {
    expect(text).toContain(said);
  }
  for (const separator of [',', ';', '\t']) {
    expect(cellsOf(text, separator).filter((cell) => /^\s*[=+\-@]\s*\S/.test(cell) && !/^-?\d*$/.test(cell))).toEqual([]);
  }
});

test('no page paints the picture of somebody by itself', () => {
  const sources = readdirSync('src', { recursive: true, encoding: 'utf8' }).filter((file) => file.endsWith('.tsx')).map((file) => join('src', file));
  // <img src={user.discord_avatar} ...>, also in several lines
  const own = /<img[^>]*src=\{[^}]*avatar[^}]*\}/i;

  expect(own.test('<img\n  src={user.discord_avatar}\n  alt=""')).toBe(true);
  expect(sources.length).toBeGreaterThan(100);
  expect(sources.filter((file) => own.test(readFileSync(file, 'utf8')))).toEqual([]);
});
