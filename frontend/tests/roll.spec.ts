import { test, expect, type ConsoleMessage, type Page } from '@playwright/test';

function isNetworkError(text: string): boolean {
  const networkPatterns = [
    'Failed to fetch', 'NetworkError', 'ERR_CONNECTION_REFUSED',
    'net::ERR_', 'Load failed', 'AxiosError', 'Request failed',
    'Network Error', '401', '403', '404', '500',
    'CORS policy', 'Access-Control-Allow-Origin',
    'WebSocket error', 'WebSocket connection',
  ];
  const lower = text.toLowerCase();
  return networkPatterns.some((p) => lower.includes(p.toLowerCase()));
}

function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error' && !isNetworkError(msg.text())) {
      errors.push(msg.text());
    }
  });
  return errors;
}

function isApiRequest(route: { request: () => { resourceType: () => string } }): boolean {
  const type = route.request().resourceType();
  return type === 'fetch' || type === 'xhr';
}

const MOCK_BOOSTER = {
  id: 'booster-001',
  discord_id: '200001',
  discord_username: 'TestBooster',
  discord_avatar: null,
  role: 'booster',
  roles: ['customer', 'booster'],
  is_guild_member: true,
};

const futureDate = new Date(Date.now() + 5 * 60 * 1000).toISOString();

function makeMockRollingOrder(overrides: Record<string, unknown> = {}) {
  return {
    id: '00000000-0000-0000-0000-000000000100',
    order_number: 'WOW-0100',
    verification_code: 'ABC123',
    customer_id: 'cust-001',
    booster_id: null,
    advertiser_id: null,
    service_id: 'svc-001',
    status: 'rolling',
    total_gold: 100000,
    my_payout: 65000,
    gold_paid: 0,
    selected_options: null,
    character_name: 'Rollchar',
    character_realm: 'Silvermoon',
    character_class: 'Warrior',
    faction: 'horde',
    region: 'eu',
    notes: null,
    discord_channel_id: null,
    created_at: '2026-03-01T12:00:00',
    updated_at: '2026-03-01T12:00:00',
    completed_at: null,
    payment_submitted_at: null,
    payment_rejection_reason: null,
    roll_ends_at: futureDate,
    roll_count: 2,
    service_name: 'Mythic+ 10 Carry',
    customer_discord_username: null,
    customer_discord_avatar: null,
    assembly_status: null,
    required_boosters: 1,
    current_step: null,
    order_boosters: [],
    version: 1,
    reorder_from_id: null,
    ...overrides,
  };
}

function makeMockRolls(includeMyRoll = false) {
  const rolls = [
    {
      id: 'roll-001',
      booster_id: 'booster-002',
      booster_username: 'OtherBooster',
      roll_value: 87,
      rolled_at: '2026-03-01T12:01:00',
    },
    {
      id: 'roll-002',
      booster_id: 'booster-003',
      booster_username: 'ThirdBooster',
      roll_value: 42,
      rolled_at: '2026-03-01T12:02:00',
    },
  ];

  if (includeMyRoll) {
    rolls.push({
      id: 'roll-003',
      booster_id: 'booster-001',
      booster_username: 'TestBooster',
      roll_value: 73,
      rolled_at: '2026-03-01T12:03:00',
    });
    rolls.sort((a, b) => b.roll_value - a.roll_value);
  }

  return rolls;
}

async function setupRollingMocks(
  page: Page,
  rollingOrders: unknown[] = [],
  rolls: unknown[] = [],
) {
  await page.route('**/auth/me', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(MOCK_BOOSTER),
    });
  });

  await page.route('**/orders/rolling/active', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(rollingOrders),
    });
  });

  await page.route('**/orders/*/rolls', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(rolls),
    });
  });

  await page.route('**/orders/queue', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });

  await page.route('**/orders/?*', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ orders: [], total: 0, page: 1, page_size: 20 }),
    });
  });

  await page.addInitScript(() => {
    localStorage.setItem('token', 'mock-jwt-token');
  });
}

const ROLES = ['Tank', 'Healer', 'Melee DPS', 'Ranged DPS'];
const roleButtons = (page: Page) => page.getByRole('group', { name: 'Roll as' }).getByRole('button');

/** An open round where the test says when the roll is answered. */
async function openRound(page: Page, before: unknown[] = []) {
  const order = makeMockRollingOrder();
  await setupRollingMocks(page, [order], before);
  const round = { sent: [] as unknown[], rolls: before, answer: () => {} };
  const answered = new Promise<void>(resolve => { round.answer = resolve; });
  await page.route('**/orders/*/rolls', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(round.rolls) });
  });
  await page.route('**/orders/*/roll', async (route) => {
    if (!isApiRequest(route)) return route.fallback();
    const body = route.request().postDataJSON();
    round.sent.push(body);
    await answered;
    const mine = {
      id: 'roll-003', booster_id: MOCK_BOOSTER.id, booster_username: 'TestBooster', role: body?.role,
      roll_value: 73, rolled_at: '2026-03-01T12:03:00',
    };
    round.rolls = [mine, ...before];
    await route.fulfill({
      status: 200, contentType: 'application/json',
      body: JSON.stringify({
        order_id: order.id, order_number: order.order_number, roll_value: 73,
        current_rolls: round.rolls, roll_ends_at: futureDate,
      }),
    });
  });
  await page.goto('/booster/queue');
  await page.getByText('Mythic+ 10 Carry').click();
  await expect(roleButtons(page)).toHaveText(ROLES);
  return round;
}

test.describe('Available Orders — the role of a roll', () => {
  for (const [label, role] of [['Tank', 'tank'], ['Healer', 'healer'], ['Melee DPS', 'mdps'], ['Ranged DPS', 'rdps']]) {
    test(`one click on ${label} rolls with that role and shows it in both places`, async ({ page }) => {
      const round = await openRound(page);
      round.answer();

      await page.getByRole('button', { name: label, exact: true }).click();

      await expect(page.getByTestId('your-roll')).toHaveText(new RegExp(`^You Rolled73as ${label}`));
      await expect(page.getByTestId('roll-row')).toHaveText([`#1TestBooster${label}73`]);
      expect(round.sent).toEqual([{ role }]);
    });
  }

  test('no role can be pressed twice, even if the list of rolls cannot be read after the roll', async ({ page }) => {
    const round = await openRound(page);
    const buttons = ROLES.map(name => page.getByRole('button', { name, exact: true }));
    await page.route('**/orders/*/rolls', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({ status: 429, contentType: 'application/json', body: '{"detail":"Too many requests"}' });
    });

    await buttons[1].click();

    for (const button of buttons) await expect(button).toBeDisabled();
    const relisted = page.waitForResponse(r => r.url().endsWith('/rolls'));
    round.answer();
    await relisted;
    await expect(page.getByText('You rolled 73 as Healer', { exact: true })).toBeVisible();
    // The answer to the roll has the list too. Without it the buttons would be back, for a roll that is stored.
    await expect(page.getByTestId('your-roll')).toContainText('as Healer');
    await expect(page.getByTestId('roll-row')).toHaveText(['#1TestBoosterHealer73']);
    await expect(roleButtons(page)).toHaveCount(0);
    expect(round.sent).toEqual([{ role: 'healer' }]);
  });

  test('who said that it was paid reads why somebody else does it, and has no roles to press', async ({ page }) => {
    const why = 'You said that this order was paid, or raised its price after that, so somebody else does it';
    await setupRollingMocks(page, [makeMockRollingOrder({ cannot_roll: why })], []);
    await page.goto('/booster/queue');
    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByText(`${why}.`)).toBeVisible();
    await expect(roleButtons(page)).toHaveCount(0);
  });

  test('a refused roll says why and lets them choose again', async ({ page }) => {
    await openRound(page);
    await page.route('**/orders/*/roll', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({ status: 403, contentType: 'application/json', body: '{"detail":"Not eligible for this roll"}' });
    });

    await page.getByRole('button', { name: 'Tank', exact: true }).click();

    await expect(page.getByText('Not eligible for this roll')).toBeVisible();
    for (const button of await roleButtons(page).all()) await expect(button).toBeEnabled();
  });

  test('the roles work with the keyboard, in order', async ({ page }) => {
    const round = await openRound(page);
    await page.getByRole('button', { name: 'Tank', exact: true }).focus();
    for (const name of ROLES.slice(1)) {
      await page.keyboard.press('Tab');
      await expect(page.getByRole('button', { name, exact: true })).toBeFocused();
    }

    await page.keyboard.press('Enter');

    await expect.poll(() => round.sent).toEqual([{ role: 'rdps' }]);
  });

  test('a roll from before there were roles shows no empty mark', async ({ page }) => {
    const [first, second] = makeMockRolls();
    const old = { ...second, booster_id: MOCK_BOOSTER.id, booster_username: 'TestBooster', role: null };
    await setupRollingMocks(page, [makeMockRollingOrder()], [{ ...first, role: 'mdps' }, old]);
    await page.goto('/booster/queue');
    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByTestId('roll-row')).toHaveText(['#1OtherBoosterMelee DPS87', '#2TestBooster42']);
    await expect(page.getByTestId('your-roll')).toHaveText('You Rolled42');
    // Only the rank and the name: no empty element that would leave a gap.
    await expect(page.getByTestId('roll-row').nth(1).locator('span')).toHaveCount(3);
  });

  test('the four roles and a long name fit on a phone', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const [first] = makeMockRolls();
    await openRound(page, [{ ...first, booster_username: 'W'.repeat(32), role: 'rdps' }]);

    const boxes = [];
    for (const button of await roleButtons(page).all()) {
      await button.scrollIntoViewIfNeeded();
      const box = (await button.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(390);
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(await button.evaluate(e => e.scrollWidth <= e.clientWidth)).toBe(true);
      boxes.push(box);
    }
    // Two rows of two, all of them equally wide.
    expect(new Set(boxes.map(box => Math.round(box.x))).size).toBe(2);
    expect(new Set(boxes.map(box => Math.round(box.width))).size).toBe(1);
    const row = page.getByTestId('roll-row');
    await expect(row).toContainText('Ranged DPS');
    expect(await row.evaluate(e => e.scrollWidth <= e.clientWidth)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

test.describe('Available Orders — Roll UI', () => {
  test('offers the four roles when order is selected and not yet rolled', async ({ page }) => {
    const order = makeMockRollingOrder();
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();
    await expect(roleButtons(page)).toHaveText(ROLES);

    expect(errors).toEqual([]);
  });

  test('payout amount is visible in detail panel for rolling orders (AC #1)', async ({ page }) => {
    const order = makeMockRollingOrder();
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();

    // Payout should be visible before they roll: the API sends it
    await expect(page.getByText('Your Payout', { exact: true }).locator('..')).toContainText('65,000g');
    await expect(roleButtons(page)).toHaveCount(4);

    expect(errors).toEqual([]);
  });

  test('after mock roll success, shows "You Rolled: XX" state', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rollsAfter = makeMockRolls(true);

    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    // Mock roll endpoint
    await page.route('**/orders/*/roll', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      if (route.request().method() !== 'POST') return route.fallback();
      rolled = true;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          order_id: order.id,
          order_number: order.order_number,
          roll_value: 73,
          current_rolls: rollsAfter,
          roll_ends_at: futureDate,
        }),
      });
    });

    // After roll, update the rolls endpoint to include my roll
    let rolled = false;
    await page.route('**/orders/*/rolls', async (route) => {
      if (!isApiRequest(route)) return route.fallback();
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(rolled ? rollsAfter : []),
      });
    });

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();
    await expect(roleButtons(page)).toHaveText(ROLES);

    // Click a role: that is the roll
    await page.getByRole('button', { name: 'Tank', exact: true }).click();

    // Should show rolled state (exact match to avoid toast collision)
    await expect(page.getByText('You Rolled', { exact: true })).toBeVisible();
    await expect(page.locator('.text-4xl.font-bold.text-wow-gold')).toContainText('73');

    expect(errors).toEqual([]);
  });

  test('roll leaderboard displays ranked entries', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rolls = makeMockRolls(true);

    await setupRollingMocks(page, [order], rolls);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();

    // Leaderboard should show entries
    await expect(page.getByText('3 boosters have rolled')).toBeVisible();
    // Use main content area to avoid sidebar collision
    const main = page.getByRole('main');
    await expect(main.getByText('OtherBooster')).toBeVisible();
    await expect(main.getByText('ThirdBooster')).toBeVisible();
    await expect(main.getByText('TestBooster')).toBeVisible();

    // Rank indicators
    await expect(page.getByText('#1')).toBeVisible();
    await expect(page.getByText('#2')).toBeVisible();
    await expect(page.getByText('#3')).toBeVisible();

    expect(errors).toEqual([]);
  });

  test('roll button not shown after rolling — shows result instead', async ({ page }) => {
    const order = makeMockRollingOrder();
    const rolls = makeMockRolls(true);

    await setupRollingMocks(page, [order], rolls);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();

    // Should show rolled result, NOT the roll button
    await expect(page.getByText('You Rolled')).toBeVisible();
    await expect(roleButtons(page)).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Tank', exact: true })).toHaveCount(0);

    expect(errors).toEqual([]);
  });

  test('empty rolls state shows "No one has rolled yet"', async ({ page }) => {
    const order = makeMockRollingOrder({ roll_count: 0 });
    await setupRollingMocks(page, [order], []);
    const errors = collectErrors(page);

    await page.goto('/booster/queue');
    await expect(page.getByRole('heading', { name: 'Available Orders', exact: true })).toBeVisible();

    await page.getByText('Mythic+ 10 Carry').click();

    await expect(page.getByText('No one has rolled yet')).toBeVisible();

    expect(errors).toEqual([]);
  });
});
