import { expect, test, type Page, type WebSocketRoute } from '@playwright/test';
import { sayWhere } from './shop';

/** The code of a friend on the web: My Orders shows it, with its link, and takes one, and so does the order window. The API
 *  is mocked, with the answers of services/referral_service.py. The rule comes from there: no text here has the numbers. */

const THEIRS = '7.5% of the first order that they make themselves, for each of you, up to 30,000g';
const YOURS = '7.5% of the first order that you make yourself, for each of you, up to 30,000g';
const HOW = 'It counts the gold paid for that order. The reward goes to your milestone balance, and it is not taken back.';
const NOT_VALID = 'This code is not valid. Check it with whoever gave it to you';
const LINK = 'https://boost.test/?ref=ANASCODE';
const SERVICE = {
  id: 's1', name: 'Mythic+ 10', category: 'MYTHIC_PLUS', description: 'A key', plain_description: null, price_eu: 50000,
  price_us: 50000, price_kr: 0, price_tw: 0, is_active: true, sort_order: 1, estimated_minutes: 30, image_url: null,
  default_boosters_required: 1, role_template: null, options: [], game: null, created_at: '2026-12-01T10:00:00',
};
const INFO = {
  referral_code: 'ANASCODE', link: LINK as string | null, reward: THEIRS as string | null, how_it_works: HOW, total_referrals: 0, total_reward: 0,
  referrals: [] as object[], used: null as object | null, can_use_code: true,
};

interface Server {
  info: typeof INFO;
  balance: number;
  /** Until their first order. */
  takesCode: boolean;
  /** What each code answers in the order window, and in the dashboard. */
  codes: Record<string, { status?: number; json: object }>;
  down: boolean;
  sent: { path: string; code?: string | null; body?: Record<string, unknown> }[];
  hear: (type: string, data?: object) => void;
}

async function open(page: Page, path: string, changes: Partial<typeof INFO> = {}): Promise<Server> {
  const sockets: WebSocketRoute[] = [];
  const server: Server = {
    info: { ...INFO, ...changes }, balance: 2500, takesCode: true, codes: {}, down: false, sent: [],
    hear: (type, data = {}) => sockets[sockets.length - 1].send(JSON.stringify({ type, data })),
  };
  await page.routeWebSocket('**/ws/orders', (ws) => { sockets.push(ws); });
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    const code = searchParams.get('code');
    if (pathname === '/customer/referral/check' || pathname === '/customer/referral/apply') {
      server.sent.push({ path: pathname, code });
      return route.fulfill(server.codes[code ?? ''] ?? { status: 400, json: { detail: NOT_VALID } });
    }
    if (pathname === '/orders/' && route.request().method() === 'POST') {
      server.sent.push({ path: pathname, body: route.request().postDataJSON() });
      return route.fulfill({ json: {
        id: 'o1', order_number: 'WOW-0100', verification_code: 'PAY-1', status: 'pending', total_gold: 50000, needs_price: false,
        paid_with_balance: false, affiliate_balance_used: 0, payment_due_at: null, required_boosters: 1,
      } });
    }
    if (pathname === '/customer/referral' && server.down) return route.fulfill({ status: 500, json: { detail: 'No' } });
    const answers: Record<string, unknown> = {
      '/auth/me': {
        id: 'u1', discord_id: '1', discord_username: 'Ana', discord_avatar: null, role: 'customer', roles: ['customer'],
        is_guild_member: true, has_seen_walkthrough: true,
      },
      '/config': { booster_earnings_rate: 0.65, friend_reward: server.info.reward },
      '/customer/referral': server.info, '/customer/loyalty-balance': { balance: server.balance, has_balance: server.balance > 0 },
      '/customer/milestones': { achievements: [], available_milestones: [], orders_that_count: 0 },
      '/customer/characters': [], '/customer/discount-preview': { discount_percentage: 0, takes_code: server.takesCode }, '/customer/favorites': [],
      '/marketing/affiliate/balance': { balance: 0, has_balance: false }, '/orders/': { orders: [], total: 0, page: 1, page_size: 25 },
      '/services/s1': SERVICE, '/services': [SERVICE], '/services/s1/price': { total_gold: 50000, full_price: 50000, sale_name: null },
    };
    return route.fulfill(pathname in answers ? { json: answers[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(path);
  await expect.poll(() => sockets.length).toBeGreaterThan(0);
  return server;
}

const card = (page: Page) => page.getByRole('region', { name: 'Bring a Friend' });
const rewards = (page: Page) => page.getByRole('region', { name: 'Rewards' });  // it has the balance that the reward goes to

for (const width of [390, 1440]) {
  test(`a customer finds their code, its link and what they give, at ${width} px`, async ({ page, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/dashboard', {
      total_referrals: 2, total_reward: 30000, can_use_code: false,
      referrals: [
        { username: 'Leo', joined_at: '2026-12-20T10:00:00', promise: THEIRS, claimed: false, reward: 0 },
        { username: 'Somebody_with_a_very_long_name_12', joined_at: '2026-12-19T10:00:00', promise: THEIRS, claimed: true, reward: 30000 },
      ],
      used: { promise: YOURS, claimed: true, reward: 1200 },
    });

    await expect(card(page)).toContainText(THEIRS);
    await expect(card(page)).toContainText(HOW);
    await expect(rewards(page)).toContainText('Milestone balance: 2,500g');
    await expect(card(page).getByRole('listitem').filter({ hasText: 'Leo' })).toContainText(`Waiting for their order: ${THEIRS}`);
    await expect(card(page).getByRole('listitem').filter({ hasText: 'Somebody' })).toContainText('You got 30,000g');
    await expect(card(page)).toContainText('You used the code of a friend, and you got 1,200g');
    await expect(card(page).getByRole('textbox')).toHaveCount(0);
    await expect(card(page)).toContainText('Friends who open your link do not need to type the code.');
    for (const [button, said, copied] of [['Copy Link', 'Link copied', LINK], ['Copy Code', 'Code copied', 'ANASCODE']]) {
      await card(page).getByRole('button', { name: button }).click();
      await expect(page.getByText(said)).toBeVisible();
      expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(copied);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  });
}

for (const button of ['Copy Link', 'Copy Code']) {
  test(`a browser that does not let the page copy says so: ${button}`, async ({ page }) => {
    // Without https there is no clipboard at all.
    await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', { value: undefined }));
    await open(page, '/dashboard');

    await card(page).getByRole('button', { name: button }).click();

    await expect(page.getByText('Your browser does not let the page copy it')).toBeVisible();
  });
}

test('a new customer uses the code of a friend, and reads why one is not valid', async ({ page }) => {
  const server = await open(page, '/dashboard');
  server.codes.FRIENDLY = { json: { success: true, reward: YOURS, how_it_works: HOW } };
  const field = card(page).getByLabel('Did a friend give you their code?');
  await field.fill('nobodys');
  await card(page).getByRole('button', { name: 'Use Code' }).click();
  await expect(card(page).getByRole('alert')).toHaveText(NOT_VALID);

  await field.fill(' friendly ');
  await expect(card(page).getByRole('alert')).toHaveCount(0);
  Object.assign(server.info, { can_use_code: false, used: { promise: YOURS, claimed: false, reward: 0 } });
  await card(page).getByRole('button', { name: 'Use Code' }).click();

  await expect(card(page)).toContainText(`You used the code of a friend, and it waits for your order: ${YOURS}`);
  await expect(field).toHaveCount(0);
  expect(server.sent).toEqual([
    { path: '/customer/referral/apply', code: 'NOBODYS' }, { path: '/customer/referral/apply', code: 'FRIENDLY' },
  ]);
});

test('an open dashboard hears that the friend completed their order', async ({ page }) => {
  const friend = { username: 'Leo', joined_at: '2026-12-20T10:00:00', promise: THEIRS, claimed: false, reward: 0 };
  const server = await open(page, '/dashboard', { total_referrals: 1, referrals: [friend] });
  await expect(card(page)).toContainText('Waiting for their order');

  Object.assign(server.info, { total_reward: 9000, referrals: [{ ...friend, claimed: true, reward: 9000 }] });
  server.balance = 11500;
  server.hear('notification', { notification_type: 'referral_reward', title: 'You got 9,000g', message: 'Leo completed an order, and you got 9,000g for bringing them.' });
  server.hear('balance_update');

  await expect(page.getByText('You got 9,000g', { exact: true }).first()).toBeVisible();
  await expect(card(page).getByRole('listitem')).toContainText('You got 9,000g');
  await expect(rewards(page)).toContainText('Milestone balance: 11,500g');
});

test('while the reward is off the dashboard offers none, and keeps the ones that were promised', async ({ page }) => {
  const how = 'There is no reward for bringing a friend now. Whoever used a code before still gets what they were promised.';
  const off = { reward: null, link: null, how_it_works: how, can_use_code: false };
  const server = await open(page, '/dashboard', off);
  await expect(rewards(page)).toBeVisible();
  await expect(card(page)).toHaveCount(0); // nothing of theirs to show

  Object.assign(server.info, { total_referrals: 1, referrals: [{ username: 'Leo', joined_at: '2026-12-20T10:00:00', promise: THEIRS, claimed: false, reward: 0 }] });
  await page.reload();

  await expect(card(page)).toContainText(how);
  await expect(card(page).getByRole('listitem')).toContainText(THEIRS);
  await expect(card(page).getByText('ANASCODE')).toHaveCount(0);
  await expect(card(page).getByRole('button', { name: /copy/i })).toHaveCount(0);
});

test('a code that could not be read is not an empty card', async ({ page }) => {
  const server = await open(page, '/dashboard');
  await expect(card(page)).toContainText('ANASCODE');
  server.down = true;
  await page.reload();
  await expect(card(page).getByRole('alert')).toContainText("We couldn't load your code.");

  server.down = false;
  await card(page).getByRole('button', { name: 'Try again' }).click();
  await expect(card(page)).toContainText('ANASCODE');
});

// ----------------------------------------------------------------------------------------------- the order window

const code = (page: Page) => page.getByLabel(/affiliate or friend's code/i);

async function fill(page: Page) {
  await page.getByLabel(/^Character Name/).fill('Arthas');
  await page.getByLabel(/^Realm/).fill('Silvermoon');
  await sayWhere(page);
}
const send = (page: Page) => page.getByRole('button', { name: /^order for/i }).click();
const lastOrder = ({ sent }: Server) => sent.filter(({ path }) => path === '/orders/').slice(-1)[0].body!; // the check of a code can come later

test('the order window says what a code gives, and sends it', async ({ page }) => {
  const server = await open(page, '/service/s1?order=true');
  server.codes.FRIENDLY = { json: { kind: 'friend', message: `The code of a friend: ${YOURS}` } };
  await fill(page);
  await code(page).fill('friendly');

  await expect(page.getByText(`The code of a friend: ${YOURS}`)).toBeVisible();
  await send(page);

  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server)).toMatchObject({ referral_code: 'FRIENDLY' });
});

/** The part of a link that is of the page: the tests have their own address. */
const pathOf = (link: string) => new URL(link).pathname + new URL(link).search;

test('whoever opens the link of a friend finds the code written in their order', async ({ page }) => {
  const server = await open(page, pathOf(LINK));
  server.codes.ANASCODE = { json: { kind: 'friend', message: `The code of a friend: ${YOURS}` } };
  await expect(page).toHaveURL('/'); // the page keeps the code
  await page.goto('/service/s1?order=true');
  await expect(code(page)).toHaveValue('ANASCODE');
  await expect(page.getByText(`The code of a friend: ${YOURS}`)).toBeVisible();
  await fill(page);

  await send(page);

  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server)).toMatchObject({ referral_code: 'ANASCODE' });
});

test('whoever opens the link of a friend and then signs in has used the code', async ({ page }) => {
  const tracked: object[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.route((url) => url.origin === 'http://localhost:8000', (route) => {
    const { pathname } = new URL(route.request().url());
    const user = {
      id: 'u1', discord_id: '1', discord_username: 'Leo', discord_avatar: null, role: 'customer', roles: ['customer'],
      is_guild_member: true, has_seen_walkthrough: true,
    };
    if (pathname === '/marketing/affiliate/track-referral') {
      tracked.push(route.request().postDataJSON());
      return route.fulfill({ json: { success: true } });
    }
    if (pathname === '/auth/discord') return route.fulfill({ json: { access_token: 'token', refresh_token: 'again', user } });
    if (pathname === '/auth/me') return route.fulfill({ json: user });
    return route.fulfill({ status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto(pathOf(LINK));
  await expect(page).toHaveURL('/');
  await page.evaluate(() => {
    localStorage.setItem('oauth_sign_ins', JSON.stringify([{ state: 'nonce', to: '/services', at: Date.now() }]));
  });

  await page.goto('/auth/callback?code=code&state=nonce');

  await expect(page).toHaveURL('/services');
  expect(tracked).toEqual([expect.objectContaining({ code: 'ANASCODE' })]);
  expect(await page.evaluate(() => localStorage.getItem('infinity_referral_code'))).toBeNull(); // it is not asked for again
});

test('a code that is not valid says so in its field, and nothing is ordered with it', async ({ page }) => {
  const server = await open(page, '/service/s1?order=true');
  await fill(page);
  await code(page).fill('nobodys');
  await expect(page.getByText(NOT_VALID)).toBeVisible();
  await expect(code(page)).toHaveAttribute('aria-invalid', 'true');

  await send(page);
  await expect(code(page)).toBeFocused();
  expect(server.sent.filter(({ path }) => path === '/orders/')).toEqual([]);

  await code(page).fill('');
  await expect(page.getByText(NOT_VALID)).toHaveCount(0);
  await send(page);
  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server).referral_code).toBeUndefined();
});

test('while the reward is off the order window asks for no friend, and takes the code of an affiliate', async ({ page }) => {
  const server = await open(page, '/service/s1?order=true', { reward: null });
  server.codes.PARTNER = { json: { kind: 'affiliate', message: 'The code of an affiliate. You pay the same with it' } };
  const field = page.getByLabel('Affiliate code (Optional)');
  await expect(field).toBeVisible();
  await expect(page.getByRole('dialog')).not.toContainText(/friend/i);
  await fill(page);
  await field.fill('partner');
  await expect(page.getByText('The code of an affiliate. You pay the same with it')).toBeVisible();

  await send(page);

  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server)).toMatchObject({ referral_code: 'PARTNER' });
});

for (const [used, kept] of [['FRIENDLY', 'PARTNER'], ['PARTNER', null]] as const) {
  test(`an order with the code ${used} ${kept ? 'keeps' : 'uses'} the one of the link`, async ({ page }) => {
    await page.addInitScript(() => {
      if (sessionStorage.getItem('put')) return;
      sessionStorage.setItem('put', '1');
      localStorage.setItem('infinity_referral_code', 'PARTNER');
      localStorage.setItem('infinity_referral_expiry', String(Date.now() + 1e9));
    });
    const server = await open(page, '/service/s1?order=true');
    server.codes.PARTNER = { json: { kind: 'affiliate', message: 'The code of an affiliate. You pay the same with it' } };
    server.codes.FRIENDLY = { json: { kind: 'friend', message: `The code of a friend: ${YOURS}` } };
    await expect(code(page)).toHaveValue('PARTNER');
    await fill(page);
    await code(page).fill(used);

    await send(page);

    await expect(page).toHaveURL(/\/lookup\?order=/);
    expect(lastOrder(server)).toMatchObject({ referral_code: used });
    expect(await page.evaluate(() => localStorage.getItem('infinity_referral_code'))).toBe(kept);
  });
}

test('whoever has ordered before is not asked for a code, and the one that they came with is still sent', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('infinity_referral_code', 'PARTNER');
    localStorage.setItem('infinity_referral_expiry', String(Date.now() + 1e9));
  });
  const server = await open(page, '/');
  server.takesCode = false;
  server.codes.PARTNER = { json: { kind: 'affiliate', message: 'The code of an affiliate. You pay the same with it' } };
  await page.goto('/service/s1?order=true');
  await fill(page);
  await expect(page.getByRole('dialog').getByLabel('Additional Notes')).toBeVisible();
  await expect(page.getByLabel(/code \(optional\)$/)).toHaveCount(0);
  await expect(page.getByRole('dialog')).not.toContainText(/code/i);

  await send(page);

  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server)).toMatchObject({ referral_code: 'PARTNER' });
});

test('the code of a link that they cannot use does not stop their order', async ({ page }) => {
  /** They did not write it: the page keeps it for a month, and whoever has ordered before cannot use one. */
  await page.addInitScript(() => {
    if (sessionStorage.getItem('put')) return;
    sessionStorage.setItem('put', '1');
    localStorage.setItem('infinity_referral_code', 'OLDLINK');
    localStorage.setItem('infinity_referral_expiry', String(Date.now() + 1e9));
  });
  const server = await open(page, '/services?category=MYTHIC_PLUS&service=s1');
  server.codes.OLDLINK = { status: 400, json: { detail: 'You already used the code of a friend' } };
  await page.goto('/service/s1?order=true');
  await fill(page);
  await expect(page.getByRole('button', { name: /^order for/i })).toBeEnabled();
  await expect.poll(() => server.sent.some(({ code: sent }) => sent === 'OLDLINK')).toBe(true);
  await expect(code(page)).toHaveValue('');
  await expect(page.getByText('You already used the code of a friend')).toHaveCount(0);

  await send(page);

  await expect(page).toHaveURL(/\/lookup\?order=/);
  expect(lastOrder(server).referral_code).toBeUndefined();
  expect(await page.evaluate(() => localStorage.getItem('infinity_referral_code'))).toBeNull();
});
