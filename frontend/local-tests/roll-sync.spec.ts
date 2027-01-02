import { expect, test, type Page, type WebSocket } from '@playwright/test';

type Booster = { page: Page; id: string; socket: WebSocket; reloads: number };

// A page groups the live messages and refreshes at most every 2 s. By itself it asks for the rolls every 15 s, and for its lists once a minute.
const LIVE = { timeout: 3500 };

test('Two boosters follow a solo roll live until its winner declines, wins again and accepts', { tag: '@roll' }, async ({ browser, baseURL }, testInfo) => {
  test.skip(!testInfo.project.metadata.disposableDemo, 'Needs a fresh disposable local stack');
  // Two whole rounds: CI gives them 10 seconds each, the demo a minute.
  test.setTimeout(240_000);
  expect(baseURL).toBe('http://127.0.0.1:13000');

  async function profile(role: string) {
    const page = await browser.newPage({ baseURL, serviceWorkers: 'block' });
    await page.route('**/*', route =>
      new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort());
    await page.goto('/api/local/profiles');
    await expect(page.locator('[data-role="' + role + '"]')).toBeVisible();
    // Log in without loading a dashboard: the API counts the requests of every page here as one address.
    const id = await page.evaluate(async role => {
      const session = await fetch('/api/local/session/' + role, { method: 'POST', headers: { 'X-Local-Demo': '1' } });
      const { access_token, refresh_token } = await session.json();
      localStorage.setItem('token', access_token);
      localStorage.setItem('refresh_token', refresh_token);
      const me = await fetch('/api/auth/me', { headers: { Authorization: 'Bearer ' + access_token } });
      return (await me.json()).id as string;
    }, role);
    expect(id).toBeTruthy();
    return { page, id };
  }

  async function api(page: Page, path: string, body?: object) {
    const result = await page.evaluate(async ({ path, body }) => {
      const r = await fetch('/api' + path, {
        method: body ? 'POST' : 'GET',
        headers: { Authorization: 'Bearer ' + localStorage.getItem('token'), 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      return { status: r.status, data: await r.json() };
    }, { path, body });
    expect(result.status, path).toBe(200);
    return result.data;
  }

  /** A booster with the available orders open. From here on it is never loaded again. */
  async function booster(role: string): Promise<Booster> {
    const { page, id } = await profile(role);
    const connected = page.waitForEvent('websocket');
    await page.goto('/booster/queue');
    const person = { page, id, socket: await connected, reloads: 0 };
    page.on('load', () => { person.reloads += 1; });
    return person;
  }

  /** The next live message about the order that reaches this page. Ask for it before causing it. */
  function hears({ socket }: Booster, type: string, status?: string, timeout = 5000) {
    return socket.waitForEvent('framereceived', {
      timeout,
      predicate: ({ payload }) => {
        const message = JSON.parse(payload.toString());
        return message.type === type && [message.data.id, message.data.order_id].includes(order.id)
          && (!status || message.data.status === status);
      },
    });
  }

  const listed = ({ page }: Booster) => page.getByText(order.order_number, { exact: true });
  const section = ({ page }: Booster, name: string) => page.getByRole('link', { name: new RegExp('^' + name) });

  async function openRound(person: Booster) {
    await listed(person).first().click();
    await expect(person.page.getByText('No one has rolled yet')).toBeVisible();
  }

  const ROLES = { tank: 'Tank', healer: 'Healer', mdps: 'Melee DPS', rdps: 'Ranged DPS' };
  type Role = keyof typeof ROLES;

  async function roll({ page, id }: Booster, role: Role) {
    const answer = page.waitForResponse(r => r.url().endsWith(path + '/roll'));
    await page.getByRole('button', { name: ROLES[role], exact: true }).click();
    const response = await answer;
    expect(response.status()).toBe(200);
    const round = await response.json();
    expect(round.current_rolls.find((r: { booster_id: string }) => r.booster_id === id).role).toBe(role);
    // By the clock of the server: the one of this machine may be a little off.
    const left = Date.parse(round.roll_ends_at + 'Z') - Date.parse(response.headers()['date']);
    return { ...round, left, at: Date.now() };
  }

  type Round = Awaited<ReturnType<typeof roll>>;

  /** The page shows these rolls and no others, highest first, each with its role. */
  async function shows({ page }: Booster, rolls: Round['current_rolls']) {
    await expect(page.getByText(new RegExp(`^${rolls.length} boosters? (has|have) rolled$`))).toBeVisible(LIVE);
    for (const [i, { booster_username, role, roll_value }] of rolls.entries()) {
      const row = page.getByRole('main').locator('div').filter({ hasText: new RegExp(`^#${i + 1}${booster_username}${ROLES[role as Role]}${roll_value}$`) });
      await expect(row.last()).toBeVisible(LIVE);
    }
  }

  /** Nobody ends the round: the backend does at its deadline, and both open pages follow. */
  async function closesByItself(round: Round, winner: Booster, other: Booster) {
    await Promise.all([winner, other].map(person => hears(person, 'order_update', 'confirmed', round.left + 10_000)));
    // Never before the deadline. The server's clock came in whole seconds.
    expect(Date.now() - round.at).toBeGreaterThan(round.left - 1500);
    await expect(section(winner, 'My Orders')).toHaveText('My Orders1', LIVE);
    await expect(listed(other)).toHaveCount(0, LIVE);
    await expect(section(other, 'My Orders')).toHaveText('My Orders');
    expect(await api(admin.page, path)).toMatchObject({ status: 'confirmed', booster_id: winner.id });
    await section(winner, 'My Orders').click();
    await listed(winner).first().click();
  }

  const customer = await profile('customer');
  const admin = await profile('admin');
  const order = await api(customer.page, '/orders/', {
    service_id: '11111111-2222-4333-8444-000000000001', character_name: 'Rolltest',
    character_realm: 'Silvermoon', region: 'eu', faction: 'alliance',
  });
  await customer.page.close();
  const path = '/orders/' + order.id;
  expect(order.required_boosters).toBe(1);
  await api(admin.page, '/transactions', {
    type: 'payment', order_id: order.id, gold_amount: 50000, arrived_before: 0,
    character_received: 'Localtest', realm_received: 'Silvermoon', without_code: true,
  });
  // The local bot opens the roll of a paid order.
  await expect.poll(async () => (await api(admin.page, path)).status, { timeout: 18_000 }).toBe('rolling');
  const first = await booster('booster');
  const second = await booster('booster2');
  await openRound(first);
  await openRound(second);

  const [winner, other, round] = await test.step('Each roll reaches the page of the other booster at once', async () => {
    // The page asks for the rolls again 15 s after an answer. Until then only the live message can bring this one.
    await second.page.waitForResponse(r => r.url().endsWith(path + '/rolls'));
    const polled = Date.now();
    const heard = hears(second, 'rolling_update');
    const opening = await roll(first, 'tank');
    await heard;
    await shows(second, opening.current_rolls);
    expect(Date.now() - polled).toBeLessThan(5000);

    const answered = hears(first, 'rolling_update');
    const last = await roll(second, 'rdps');
    await answered;
    expect(last.current_rolls).toHaveLength(2);
    // The first roll set the deadline, and no other moves it.
    expect(last.roll_ends_at).toBe(opening.roll_ends_at);
    for (const person of [first, second]) await shows(person, last.current_rolls);
    return last.current_rolls[0].booster_id === first.id ? [first, second, last] : [second, first, last];
  });

  await test.step('The round closes at its deadline and the winner declines', async () => {
    await closesByItself(round, winner, other);
    const offeredAgain = Promise.all([winner, other].map(person => hears(person, 'order_update', 'rolling', 15_000)));
    await winner.page.getByRole('button', { name: 'Decline', exact: true }).click();
    await expect(winner.page.getByRole('heading', { name: 'Decline Order?' })).toBeVisible();
    const declined = winner.page.waitForResponse(r => r.url().endsWith(path + '/decline-assignment'));
    await winner.page.getByRole('button', { name: 'Decline Order' }).click();
    expect((await declined).status()).toBe(200);
    await expect(listed(winner)).toHaveCount(0);
    // The bot offers the free order again, and the rolls of the first round are gone.
    await offeredAgain;
    await expect(listed(other)).toBeVisible(LIVE);
    await openRound(other);
  });

  await test.step('Whoever declined can roll again, wins and accepts', async () => {
    await section(winner, 'Available Orders').click();
    await openRound(winner);
    const heard = hears(other, 'rolling_update');
    const again = await roll(winner, 'healer');
    await heard;
    expect(again.current_rolls).toHaveLength(1);
    await shows(other, again.current_rolls);
    await closesByItself(again, winner, other);

    const started = hears(other, 'order_update', 'in_progress');
    const accepted = winner.page.waitForResponse(r => r.url().endsWith(path + '/accept-assignment'));
    await winner.page.getByRole('button', { name: 'Accept Order' }).click();
    expect((await accepted).status()).toBe(200);
    await started;
    expect(await api(admin.page, path)).toMatchObject({ status: 'in_progress', booster_id: winner.id });
    // It is still open: now it is one of the orders that they play
    await expect(winner.page.getByText(/In Progress \(\d+\)$/)).toBeVisible();
    await expect(winner.page.getByRole('button', { name: 'Advance to: Preparing' })).toBeVisible();
    await expect(listed(other)).toHaveCount(0);
  });

  expect([winner.reloads, other.reloads]).toEqual([0, 0]);
  await Promise.all([admin, winner, other].map(({ page }) => page.close()));
});
