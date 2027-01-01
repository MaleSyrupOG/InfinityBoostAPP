import { expect, test, type Page } from '@playwright/test';

/** Rates & Rewards: what advertisers earn, the loyalty tiers, the milestones and the reward for a friend. The API is mocked,
 *  with the answers of routers/admin/tiers.py and milestones.py: a change is refused if it does not say when what it read
 *  was saved. */

const ADMIN = {
  id: 'admin-1', discord_id: '100003', discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'],
  is_owner: true, has_seen_walkthrough: true, is_guild_member: true,
};
const AT = '2026-12-28T10:00:00.123456';
const PATHS = {
  tiers: '/admin/tiers', loyalty: '/admin/loyalty-tiers', milestones: '/admin/milestone-configs', friend: '/admin/referral-reward',
};
type Row = Record<string, unknown> & { updated_at: string };

function advertiserTiers(): Row[] {
  const levels = [
    ['bronze', 1500, 0, 0, 'From the start'],
    ['silver', 2000, 10, 0.8, '10 completed orders in 30 days, with a completion rate of 80%'],
    ['diamond', 3200, null, 0.9, 'Given by an admin'],
  ] as const;
  return levels.map(([level, rate, orders, completed, reached]) => ({
    id: level, tier_level: level, display_name: level[0].toUpperCase() + level.slice(1), min_orders_30d: orders,
    min_completion_rate: completed, how_to_reach: reached, commission_rate_bp: rate, commission_rate_display: `${rate / 100}%`,
    booster_rate_bp: 6500, platform_rate_bp: 3500 - rate, color: '#C0C0C0', sort_order: 1, is_active: true, is_own: false, updated_at: AT,
  }));
}
const loyaltyTiers = (): Row[] => ([['bronze', 0, 0], ['silver', 5, 3]] as const).map(([level, orders, off]) => ({
  id: `l-${level}`, tier_level: level, display_name: level[0].toUpperCase() + level.slice(1), min_completed_orders: orders,
  discount_percentage: off, color: '#C0C0C0', sort_order: 1, is_active: true, is_own: false, updated_at: AT,
}));
const milestones = (): Row[] => [
  { milestone: 'first_order', label: 'First Order!', order_threshold: 1, reward_type: 'recognition', reward_value: 0, description: 'Welcome!', most_gold: 2000 },
  { milestone: 'fifth_order', label: 'Regular!', order_threshold: 5, reward_type: 'bonus_gold', reward_value: 500,
    description: "You've completed 5 orders! 500 gold bonus credited to your account.", most_gold: 10000 },
].map((one) => ({ ...one, id: one.milestone, icon: null, is_active: true, retroactive: false, created_at: AT, updated_at: AT }));

/** One row, and not a list: there is only one reward. */
const friendReward = (): Row => ({
  id: 'reward', rate_bp: 1000, max_gold: 50000, is_active: true, booster_rate_bp: 6500, affiliate_rate_bp: 1500, updated_at: AT,
});

interface Server {
  rows: Record<string, Row[]>;
  sent: { path: string; body: Record<string, unknown> }[];
  /** Answers the next change with this. */
  refuse?: { status: number; detail: unknown };
  /** The changes are answered when this ends. */
  hold?: Promise<void>;
  /** What loading fails with. */
  down?: number;
}

async function open(page: Page, user: object = ADMIN): Promise<Server> {
  const server: Server = {
    rows: {
      [PATHS.tiers]: advertiserTiers(), [PATHS.loyalty]: loyaltyTiers(), [PATHS.milestones]: milestones(), [PATHS.friend]: [friendReward()],
    },
    sent: [],
  };
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/auth/me') return route.fulfill({ json: user });
    if (route.request().method() === 'PUT') {
      const [, path, key] = pathname === PATHS.friend ? [, pathname, undefined] : pathname.match(/^(.+)\/([^/]+)$/)!;
      const body = route.request().postDataJSON();
      const row = server.rows[path!].find((one) => (one.tier_level ?? one.milestone) === key)!;
      await server.hold;
      if (server.refuse) {
        const { status, detail } = server.refuse;
        server.refuse = undefined;
        return route.fulfill({ status, json: { detail } });
      }
      if (body.updated_at !== row.updated_at) {
        const name = row.display_name ?? row.label;
        return route.fulfill({
          status: 409, json: { detail: `Somebody changed ${name} after you opened it. Load what is saved now, and then change it` },
        });
      }
      server.sent.push({ path: pathname, body });
      Object.assign(row, body, { updated_at: '2026-12-28T11:00:00.654321' });
      if (path === PATHS.tiers) row.platform_rate_bp = 3500 - Number(row.commission_rate_bp);
      return route.fulfill({ json: row });
    }
    if (pathname in server.rows) {
      const json = pathname === PATHS.friend ? server.rows[pathname][0] : server.rows[pathname];
      return route.fulfill(server.down ? { status: server.down, json: { detail: 'No' } } : { json });
    }
    return route.fulfill({ json: pathname === '/admin/stats' ? { total_orders: 0, orders_by_status: {}, total_gold_earned: 0, orders_today: 0 } : [] });
  });
  await page.goto('/admin/payments/rates');
  return server;
}

const section = (page: Page, title: string) => page.getByRole('region', { name: title, exact: true });
const row = (page: Page, title: string, name: string) => section(page, title).getByRole('listitem').filter({ hasText: name });
const panel = (page: Page) => page.getByRole('dialog');
const save = (page: Page) => panel(page).getByRole('button', { name: 'Save', exact: true });
const saved = (page: Page, name: string) => expect(page.getByText(`${name} saved`)).toBeVisible();

async function edit(page: Page, title: string, name: string) {
  await section(page, title).getByRole('button', { name: `Edit ${name}` }).click();
  await expect(panel(page)).toBeVisible();
}

test('what their own tier gets is for another admin to change, and the rest of it is not', async ({ page }) => {
  const server = await open(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_TIERS'] });
  server.rows[PATHS.tiers][1].is_own = server.rows[PATHS.loyalty][1].is_own = true;
  await page.reload();
  const says = 'This is what your own tier gets: another admin, or the owner, changes it.';

  for (const [title, box] of [['Advertiser Rates', 'Rate (%)'], ['Loyalty Tiers', 'Discount (%)']]) {
    await edit(page, title, 'Silver');
    await expect(panel(page).getByRole('textbox', { name: box, exact: true })).toBeDisabled();
    await expect(panel(page)).toContainText(says);
    await panel(page).getByRole('button', { name: 'Close panel' }).click();
    await expect(panel(page)).toHaveCount(0);
  }
  await edit(page, 'Advertiser Rates', 'Diamond');
  await expect(panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true })).toBeEnabled();
  await expect(panel(page)).not.toContainText(says);
  await panel(page).getByRole('button', { name: 'Close panel' }).click();
  await edit(page, 'Loyalty Tiers', 'Silver');
  await panel(page).getByLabel('Completed Orders').fill('6');
  await save(page).click();
  await expect.poll(() => server.sent.map(({ body }) => body)).toEqual([{ updated_at: AT, discount_percentage: 3, min_completed_orders: 6 }]);
});

test('a milestone says how much it can give, and is not saved with more', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Milestones', 'Regular!');
  const gold = panel(page).getByRole('textbox', { name: 'Gold', exact: true });
  await expect(gold).toHaveAccessibleDescription('10,000g at most: what the platform keeps of the smallest orders that count, less what the other milestones give.');

  await gold.fill('10001');
  await expect(panel(page).getByRole('alert')).toHaveText('It can give 10,000g at most: more than that, and the platform would lose gold.');
  await expect(save(page)).toBeDisabled();
  await gold.fill('10000');
  await expect(save(page)).toBeEnabled();

  // With other orders it is another limit, and the API says which one
  await panel(page).getByLabel('Completed Orders').fill('4');
  await expect(gold).toHaveAccessibleDescription('');
  server.refuse = { status: 422, detail: 'Its 4 orders leave the platform 8,000g at least, so it can give 8,000g at most: with 10,000g it would lose gold' };
  await save(page).click();
  await expect(panel(page).getByRole('alert')).toHaveText('Its 4 orders leave the platform 8,000g at least, so it can give 8,000g at most: with 10,000g it would lose gold');
});

test('a reward of before that is over it stays while nobody changes what it gives', async ({ page }) => {
  const server = await open(page);
  server.rows[PATHS.milestones][1].reward_value = 50000;
  await page.reload();
  await edit(page, 'Milestones', 'Regular!');
  await panel(page).getByLabel('Name').fill('Five!');

  await save(page).click();

  await expect.poll(() => server.sent.map(({ body }) => body.reward_value)).toEqual([50000]);
});

for (const width of [390, 1440]) {
  test.describe(`at ${width} px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test('an admin finds the page in the menu and reads what is left of each order', async ({ page }) => {
      await open(page);
      await page.goto('/admin');
      if (width < 768) await page.getByRole('button', { name: 'Open navigation' }).click();
      await page.getByRole('link', { name: 'Rates & Rewards' }).filter({ visible: true }).click();
      await expect(page).toHaveURL(/\/admin\/payments\/rates$/);

      await expect(page.getByRole('main').getByRole('region')).toHaveCount(4);
      const silver = row(page, 'Advertiser Rates', 'Silver');
      await expect(silver).toContainText('20%');
      await expect(silver).toContainText('10 completed orders in 30 days, with a completion rate of 80%');
      await expect(silver).toContainText('200,000g for the advertiser, 150,000g left for the platform');
      await expect(row(page, 'Advertiser Rates', 'Diamond')).toContainText('Given by an admin');
      await expect(row(page, 'Loyalty Tiers', 'Silver')).toContainText('They pay 970,000g');
      await expect(row(page, 'Milestones', 'Regular!')).toContainText('500g');
      const friend = row(page, 'Reward for a Friend', 'Each of the two');
      await expect(friend).toContainText('10%');
      await expect(friend).toContainText('Of the first completed order that the friend makes themselves, up to 50,000g');
      // Who is paid for bringing the customer, in each kind of order.
      await expect(section(page, 'Advertiser Rates')).not.toContainText('before the commission');
      await expect(section(page, 'Reward for a Friend')).toContainText('An order that an advertiser books gives no reward');
      await expect(friend).toContainText('Left for the platform: 100,000g of an order of 1,000,000g, and 0g of one of 25,000g');
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
      expect(await page.locator('main').evaluate((main) => main.scrollWidth - main.clientWidth)).toBeLessThanOrEqual(0);
    });

    test('an admin changes a rate, and reads before saving that existing orders keep theirs', async ({ page }) => {
      const server = await open(page);
      await edit(page, 'Advertiser Rates', 'Silver');
      const order = panel(page).getByRole('table', { name: 'An order of 1,000,000g' });
      await expect(order).toContainText('Boosters, 65%. It cannot be changed here650,000g');
      await expect(panel(page)).toContainText('existing orders keep their rate');
      // Who is paid for bringing the customer, in this kind of order
      await expect(panel(page)).toContainText('On these orders no affiliate or friend is paid.');
      await expect(save(page)).toBeDisabled(); // nothing changed yet

      await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('22.5');
      await expect(order).toContainText('Advertiser225,000g');
      await expect(order).toContainText('Left for the platform125,000g');
      await save(page).click();

      await saved(page, 'Silver');
      await expect(panel(page)).toHaveCount(0);
      expect(server.sent).toEqual([{ path: '/admin/tiers/silver', body: {
        updated_at: AT, commission_rate_bp: 2250, min_orders_30d: 10, min_completion_rate: 0.8,
      } }]);
      await expect(row(page, 'Advertiser Rates', 'Silver')).toContainText('125,000g left for the platform');
    });

    test('an admin without the permission has no link, and the page says why', async ({ page }) => {
      const server = await open(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_PAYMENTS'] });
      server.rows = {}; // the API would refuse them, and nothing asks for them

      await expect(page.getByRole('alert')).toContainText("You don't have permission to manage rates and rewards.");
      await expect(page.getByRole('alert')).toContainText('The owner of the website can give you “Manage Tiers” in Users.');
      await expect(page.getByRole('main').getByRole('region')).toHaveCount(0);
      if (width < 768) await page.getByRole('button', { name: 'Open navigation' }).click();
      await expect(page.getByRole('link', { name: 'Transactions' }).filter({ visible: true })).toBeVisible();
      await expect(page.getByRole('link', { name: 'Rates & Rewards' })).toHaveCount(0);
    });
  });
}

test('an admin who can only manage tiers sees that page and nothing else of the payments', async ({ page }) => {
  await open(page, { ...ADMIN, is_owner: false, admin_permissions: ['MANAGE_TIERS'] });

  await expect(page.getByRole('complementary').getByRole('link', { name: 'Rates & Rewards' }).filter({ visible: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Transactions' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'Audit Log' })).toHaveCount(0); // neither in the menu nor in the page
  await expect(row(page, 'Advertiser Rates', 'Bronze')).toBeVisible();
});

test('a rate that takes more than the price is refused before it is sent', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Advertiser Rates', 'Diamond');

  await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('35.01');
  await expect(panel(page).getByRole('alert')).toHaveText('The boosters get 65% of the price, so an advertiser can get 35% at most.');
  await expect(panel(page).getByRole('table')).toContainText('Left for the platform-100g');
  await expect(save(page)).toBeDisabled();
  for (const wrong of ['', '0', '-1', '12.345', 'ten']) {
    await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill(wrong);
    await expect(panel(page).getByRole('alert')).toHaveText('Write the rate as a percentage, with two decimals at most.');
  }

  await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('35');
  await expect(panel(page).getByRole('alert')).toHaveCount(0);
  await expect(panel(page).getByRole('table')).toContainText('Left for the platform0g');
  await save(page).click();
  await saved(page, 'Diamond');
  expect(server.sent[0].body).toMatchObject({ commission_rate_bp: 3500, min_orders_30d: null });
});

test('the owner decides whether orders lead to a tier', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Advertiser Rates', 'Diamond');
  await expect(panel(page).getByLabel('Completed Orders in 30 Days')).toHaveValue('');
  await expect(panel(page).getByLabel('Completion Rate (%)')).toHaveCount(0);

  await panel(page).getByLabel('Completed Orders in 30 Days').fill('100');
  await panel(page).getByLabel('Completion Rate (%)').fill('95');
  await save(page).click();
  await saved(page, 'Diamond');
  await edit(page, 'Advertiser Rates', 'Bronze'); // where everybody starts
  await expect(panel(page)).toContainText('Every advertiser starts here.');
  await expect(panel(page).getByLabel('Completed Orders in 30 Days')).toHaveCount(0);

  expect(server.sent.map(({ body }) => [body.min_orders_30d, body.min_completion_rate])).toEqual([[100, 0.95]]);
});

test('a completion rate that is no longer asked for neither stops the change nor is saved', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Advertiser Rates', 'Silver');
  await panel(page).getByLabel('Completion Rate (%)').fill('850');
  await expect(panel(page).getByRole('alert')).toHaveText('Write the completion rate as a percentage from 0 to 100.');

  await panel(page).getByLabel('Completed Orders in 30 Days').fill('');
  await expect(panel(page).getByLabel('Completion Rate (%)')).toHaveCount(0);
  await expect(panel(page).getByRole('alert')).toHaveCount(0);
  await save(page).click();

  await saved(page, 'Silver');
  expect(server.sent[0].body).toMatchObject({ min_orders_30d: null, min_completion_rate: 0.8 });
});

test('what the API refuses is read in the form, which keeps what was written', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Loyalty Tiers', 'Silver');
  await panel(page).getByLabel('Completed Orders').fill('20');
  server.refuse = { status: 422, detail: 'Gold has to ask for more completed orders than Silver: 15 is not more than 20' };
  await save(page).click();

  await expect(panel(page).getByRole('alert')).toHaveText('Gold has to ask for more completed orders than Silver: 15 is not more than 20');
  await expect(panel(page).getByLabel('Completed Orders')).toHaveValue('20');
  await panel(page).getByLabel('Completed Orders').fill('8');
  await expect(panel(page).getByRole('alert')).toHaveCount(0);
  await save(page).click();

  await saved(page, 'Silver');
  expect(server.sent).toEqual([{ path: '/admin/loyalty-tiers/silver', body: { updated_at: AT, discount_percentage: 3, min_completed_orders: 8 } }]);
});

test('nothing can be written over what is being saved', async ({ page }) => {
  const server = await open(page);
  let answer = () => {};
  server.hold = new Promise((resolve) => { answer = resolve; });
  server.refuse = { status: 422, detail: 'Not that one' };
  await edit(page, 'Advertiser Rates', 'Silver');
  const rate = panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true });
  await rate.fill('22');
  await save(page).click();

  await expect(panel(page).getByRole('button', { name: 'Saving...' })).toBeDisabled();
  await expect(rate).toBeDisabled();
  answer();

  await expect(panel(page).getByRole('alert')).toHaveText('Not that one');
  await expect(rate).toBeEnabled();
  await expect(rate).toHaveValue('22');
});

for (const [how, refuse, told] of [
  ['saved', undefined, 'Silver saved'],
  ['refused', { status: 409, detail: 'Somebody changed Silver after you opened it.' }, 'Silver was not saved: Somebody changed Silver after you opened it.'],
] as const) {
  test(`who closes the form reads that it was ${how}, and keeps the one that they opened after it`, async ({ page }) => {
    const server = await open(page);
    let answer = () => {};
    server.hold = new Promise((resolve) => { answer = resolve; });
    server.refuse = refuse;
    await edit(page, 'Advertiser Rates', 'Silver');
    await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('22');
    await save(page).click();
    await panel(page).getByRole('button', { name: 'Close panel' }).click();
    await edit(page, 'Advertiser Rates', 'Diamond');
    await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('31');
    answer();

    await expect(page.getByText(told, { exact: true })).toBeVisible();
    await expect(panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true })).toHaveValue('31');
    await expect(panel(page).getByRole('alert')).toHaveCount(0);
  });
}

test('who comes second reads what the first one saved before changing it', async ({ page, context }) => {
  const server = await open(page);
  await edit(page, 'Advertiser Rates', 'Silver');
  Object.assign(server.rows[PATHS.tiers][1], { commission_rate_bp: 2100, updated_at: '2026-12-28T10:30:00.000001' });
  // The list behind loads again on its own when the connection comes back. That does not count as reading it.
  await context.setOffline(true);
  await context.setOffline(false);
  await expect(row(page, 'Advertiser Rates', 'Silver')).toContainText('21%');
  await expect(panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true })).toHaveValue('20');

  await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('19');
  await save(page).click();
  await expect(panel(page).getByRole('alert')).toContainText('Somebody changed Silver after you opened it.');
  await expect(save(page)).toBeDisabled();
  expect(server.sent).toEqual([]);

  await panel(page).getByRole('button', { name: 'Load what is saved' }).click();
  await expect(panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true })).toHaveValue('21');
  await panel(page).getByRole('textbox', { name: 'Rate (%)', exact: true }).fill('19');
  await save(page).click();
  await saved(page, 'Silver');
  expect(server.sent.map(({ body }) => [body.commission_rate_bp, body.updated_at])).toEqual([[1900, '2026-12-28T10:30:00.000001']]);
});

test('a milestone says what it changes, and its text does not keep the gold of before', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Milestones', 'Regular!');
  await expect(panel(page)).toContainText('whoever has it keeps what they got, and gets nothing more');

  await panel(page).getByLabel('Gold').fill('700');
  const text = panel(page).getByLabel('What the Customer Reads');
  await expect(panel(page).getByText('It still says 500: write the new gold here too.')).toBeVisible();
  await text.fill('700 gold for you');
  await expect(panel(page).getByText(/It still says/)).toHaveCount(0);
  await panel(page).getByLabel('Give it at once').check();
  await save(page).click();

  await saved(page, 'Regular!');
  expect(server.sent[0]).toEqual({ path: '/admin/milestone-configs/fifth_order', body: {
    updated_at: AT, label: 'Regular!', order_threshold: 5, reward_type: 'bonus_gold', reward_value: 700, description: '700 gold for you',
    icon: '', is_active: true, retroactive: true,
  } });

  await edit(page, 'Milestones', 'Regular!');
  await panel(page).getByLabel('Gold').fill('7000'); // another number that has the old one inside
  await text.fill('7,000 gold for you');
  await expect(panel(page).getByText(/It still says/)).toHaveCount(0);
  await text.fill('700 gold for you');
  await panel(page).getByLabel('Reward').selectOption('recognition');
  await expect(panel(page).getByLabel('Gold')).toHaveCount(0);
  await expect(panel(page).getByText('It still says 700, and this gives no gold.')).toBeVisible();
  await text.fill('Thank you');
  await expect(panel(page).getByText(/It still says/)).toHaveCount(0);
  await panel(page).getByLabel('On', { exact: true }).uncheck();
  await save(page).click();
  await expect(row(page, 'Milestones', 'Regular!')).toContainText('Off');
  expect(server.sent[1].body).toMatchObject({ reward_type: 'recognition', reward_value: 0, description: 'Thank you', is_active: false });
});

for (const [status, says] of [[500, "We couldn't load the advertiser rates."], [403, "You don't have permission to view the advertiser rates."]] as const) {
  test(`a load that fails with ${status} is not an empty list`, async ({ page }) => {
    const server = await open(page);
    await expect(row(page, 'Advertiser Rates', 'Bronze')).toBeVisible();
    server.down = status;
    await page.reload();

    await expect(section(page, 'Advertiser Rates').getByRole('alert')).toContainText(says);
  });
}

test('the reward for a friend can be turned off with a rate that loses gold', async ({ page }) => {
  const server = await open(page);
  server.rows[PATHS.friend][0].booster_rate_bp = 7000; // more than when the rate was saved
  await page.reload();
  await edit(page, 'Reward for a Friend', 'Each of the two');
  await expect(save(page)).toBeDisabled();
  await expect(panel(page).getByRole('alert')).toContainText('each of the two can get 7.5% at most');

  await panel(page).getByLabel('On', { exact: true }).uncheck();
  await panel(page).getByLabel('Rate for Each One (%)').fill('100.01');
  await expect(save(page)).toBeDisabled();
  await panel(page).getByLabel('Rate for Each One (%)').fill('10');
  await save(page).click();

  await expect(row(page, 'Reward for a Friend', 'Each of the two')).toContainText('Off');
  expect(server.sent.map(({ body }) => body)).toEqual([{ updated_at: AT, rate_bp: 1000, max_gold: 50000, is_active: false }]);
});

test('the reward for a friend says what is left of a large order and of a small one', async ({ page }) => {
  const server = await open(page);
  await edit(page, 'Reward for a Friend', 'Each of the two');
  const left = (size: string) => panel(page).getByRole('table', { name: `An order of ${size}` });
  await expect(left('1,000,000g')).toContainText('Affiliate of the customer, up to 15%150,000g');
  await expect(left('1,000,000g')).toContainText('The two of them, 50,000g each100,000g');
  await expect(left('25,000g')).toContainText('Left for the platform0g');
  await expect(panel(page)).toContainText('Whoever used a code before gets what they were promised');

  await panel(page).getByLabel('Rate for Each One (%)').fill('10.01');
  await expect(panel(page).getByRole('alert')).toHaveText(
    'The boosters get 65% of the price and an affiliate up to 15%, so each of the two can get 10% at most.',
  );
  await expect(save(page)).toBeDisabled();
  await panel(page).getByLabel('Rate for Each One (%)').fill('7.5');
  await panel(page).getByLabel('Most Gold for Each One').fill('0');
  await expect(panel(page).getByRole('alert')).toHaveText('Write the most gold as a whole number, 1 or more.');
  await panel(page).getByLabel('Most Gold for Each One').fill('30000');
  await expect(left('1,000,000g')).toContainText('Left for the platform140,000g');
  await expect(left('25,000g')).toContainText('The two of them, 1,875g each3,750g');
  await expect(left('25,000g')).toContainText('Left for the platform1,250g');
  await save(page).click();

  await saved(page, 'Each of the two');
  await edit(page, 'Reward for a Friend', 'Each of the two');
  await panel(page).getByLabel('On', { exact: true }).uncheck();
  await save(page).click();
  await expect(row(page, 'Reward for a Friend', 'Each of the two')).toContainText('Off');
  expect(server.sent).toEqual([
    { path: PATHS.friend, body: { updated_at: AT, rate_bp: 750, max_gold: 30000, is_active: true } },
    { path: PATHS.friend, body: { updated_at: '2026-12-28T11:00:00.654321', rate_bp: 750, max_gold: 30000, is_active: false } },
  ]);
});
