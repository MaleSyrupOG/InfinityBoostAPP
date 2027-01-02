import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, open, SCREENS } from './shop';

/** Every private page says the same to who is not signed in, and its button comes back to the page that was asked for, with all of its address.
 *  So a link of Discord to an order works for who was signed out. It never leads out of this website. */

const BOOSTER = { ...BUYER, role: 'booster', roles: ['customer', 'booster'] };
const SELLER = { ...BUYER, role: 'advertiser', roles: ['customer', 'advertiser'] };
const ADMIN = { ...BUYER, role: 'admin', roles: ['customer', 'admin'], is_owner: true };
const PAGES: [string, object, (page: Page) => ReturnType<Page['getByRole']>, string?][] = [
  ['/lookup?order=WOW-0100', BUYER, (page) => page.getByRole('heading', { name: 'WOW-0100' })],
  // Without an order it is the list of them
  ['/lookup', BUYER, (page) => page.getByRole('heading', { name: 'My Orders' }), '/dashboard'],
  ['/dashboard?section=milestones', BUYER, (page) => page.getByRole('main').getByRole('heading', { level: 1 })],
  ['/dashboard/tier/history', BUYER, (page) => page.getByRole('heading', { name: 'My Orders' }), '/dashboard?section=tier-history'],
  ['/settings#specialties', BOOSTER, (page) => page.getByRole('button', { name: /^Save/ })],
  // It opens the form of that order, and cleans its address
  ['/disputes?order=order-1', BUYER, (page) => page.getByRole('heading', { name: /Open.*Dispute/ }), '/disputes'],
  ['/booster/orders?tab=completed', BOOSTER, (page) => page.getByRole('heading', { name: 'My Orders' })],
  ['/advertiser/orders?status=cancelled', SELLER, (page) => page.getByRole('heading', { name: 'My Orders' })],
  ['/admin/orders?status=pending&at=2026-12-30T10:00:00', ADMIN, (page) => page.getByRole('heading', { name: 'All Orders' })],
];

const first = (page: Page) => page.getByRole('heading', { level: 1, name: 'Sign In First' });
const signIn = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Sign in with Discord' });
const withDiscord = (user: object) => ({
  '/auth/oauth-state': { state: 'nonce-1' }, 'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user },
});
const atDiscord = (page: Page) => page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));

/** Discord sends them back, and the API knows them from now on. */
async function comeBack(page: Page, user: object) {
  await expect(page).toHaveURL(/^https:\/\/discord\.com\/api\/oauth2\/authorize\?.*state=nonce-1/);
  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: user }));
  await page.goto('/auth/callback?code=code&state=nonce-1');
}

for (const [path, user, isThere, then = path] of PAGES) {
  test(`${path} asks to sign in first, and comes back to it`, async ({ page }) => {
    await atDiscord(page);
    const { asked } = await open(page, path, { user: null, answers: withDiscord(user) });

    await expect(first(page)).toBeVisible();
    await expect(page).toHaveURL(path);
    await expect(page.locator('meta[name="robots"]').last()).toHaveAttribute('content', /noindex/);
    // Nothing private was asked for, nor said in another way
    expect(asked.map((one) => one.path).filter((one) => /^\/(orders|customer\/(?!reviews|boosters)|operations|admin|advertiser|booster)/.test(one))).toEqual([]);
    await expect(page.getByText(/please log in|you need to be logged in/i)).toHaveCount(0);

    await signIn(page).click();
    await comeBack(page, user);

    await expect(isThere(page).first()).toBeVisible();
    await expect(page).toHaveURL(then);
    await expect(first(page)).toHaveCount(0);
  });
}

for (const [screen, size] of Object.entries(SCREENS)) {
  test(`it is on the screen, and the keyboard uses it, on ${screen}`, async ({ page }) => {
    await page.setViewportSize(size);
    await atDiscord(page);
    for (const path of ['/settings', '/admin/orders']) {
      await open(page, path, { user: null, answers: withDiscord(BUYER) });
      await expect(signIn(page)).toBeInViewport({ ratio: 1 });
      expect(await fitsTheScreen(page)).toBe(true);
      await expect(page.getByRole('main').getByRole('link', { name: 'Back to Home' })).toHaveAttribute('href', '/');
    }
    await signIn(page).focus();
    await page.keyboard.press('Enter');
    await expect(page).toHaveURL(/^https:\/\/discord\.com\//);
  });
}

test('who is signed in and cannot open a panel is not asked to sign in again', async ({ page }) => {
  await open(page, '/admin/orders', { user: BUYER });

  await expect(page).toHaveURL('/');
  await expect(first(page)).toHaveCount(0);
});

for (const [from, to] of [['/services?category=RAID', '/services?category=RAID'], ['/', '/dashboard']]) {
  test(`the button of the header signs in from ${from} and goes to ${to}`, async ({ page }) => {
    await atDiscord(page);
    await open(page, from, { user: null, answers: withDiscord(BUYER) });

    await page.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' }).click();
    await comeBack(page, BUYER);

    await expect(page).toHaveURL(to);
  });
}

// ------------------------------------------------------------------------------------------- an answer of another sign-in

const NOT_OURS = 'This Sign-In Cannot Go On';
/** What this browser asked for, as the page saves it. */
const signIn_ = (state: string, to = '/services', minutes = 0) => ({ state, to, minutes });
const save = (page: Page, asked: ReturnType<typeof signIn_>[]) => page.evaluate((all) => localStorage.setItem('oauth_sign_ins', JSON.stringify(
  all.map(({ state, to, minutes }) => ({ state, to, at: Date.now() - minutes * 60_000 })))), asked);

for (const [what, asked, state] of [
  ['that nobody asked for here', [], 'theirs'], ['that is not the one of here', [signIn_('ours')], 'theirs'], ['without its mark', [signIn_('ours')], null],
  ['of a while ago', [signIn_('ours', '/services', 11)], 'ours'], ['with a name of the program', [signIn_('ours')], 'constructor'],
] as const) {
  for (const user of [null, BUYER]) {
    test(`a sign-in ${what} does not go on, ${user ? 'and whoever is signed in stays so' : 'and nobody is signed in'}`, async ({ page }) => {
      await atDiscord(page);
      const { asked: sent } = await open(page, '/legal', { user, answers: withDiscord({ ...BUYER, id: 'another', discord_username: 'Another' }) });
      await save(page, [...asked]);

      await page.goto(`/auth/callback?code=theirs${state ? `&state=${state}` : ''}`);

      const refusal = page.getByRole('alert').filter({ hasText: NOT_OURS });
      await expect(refusal).toContainText('It did not start in this browser, or it was used already. Nothing has changed here.');
      expect(sent.filter((one) => one.path === '/auth/discord')).toEqual([]);
      expect(await page.evaluate(() => localStorage.getItem('token'))).toBe(user ? 'fake-jwt-token' : null);
      if (user) await expect(page.getByRole('banner').getByText(BUYER.discord_username)).toBeVisible();

      await refusal.getByRole('button', { name: 'Sign in with Discord' }).click();
      await expect(page).toHaveURL(/^https:\/\/discord\.com\/.*state=nonce-1/);
    });
  }
}

test('a sign-in is used once', async ({ page }) => {
  const { asked } = await open(page, '/legal', { user: null, answers: withDiscord(BUYER) });
  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
  await save(page, [signIn_('nonce-1')]);
  await page.goto('/auth/callback?code=code&state=nonce-1');
  await expect(page).toHaveURL('/services');

  await page.goto('/auth/callback?code=code&state=nonce-1');

  await expect(page.getByRole('alert').filter({ hasText: NOT_OURS })).toBeVisible();
  expect(asked.filter((one) => one.path === '/auth/discord')).toHaveLength(1);
  expect(await page.evaluate(() => localStorage.getItem('oauth_sign_ins'))).toBeNull();
});

for (const [status, detail, says] of [
  [403, 'Your account has been banned. Ask an admin why.', 'Your account has been banned. Ask an admin why.'],
  [400, 'Invalid or expired OAuth state', 'Something went wrong on the way back from Discord. Please try again.'],
  // It is of nobody's account: they try again when Discord answers
  [503, 'Discord does not answer now. Try again in a minute.', 'Discord does not answer now. Try again in a minute.'],
] as const) {
  test(`whoever cannot sign in reads ${status === 403 ? 'why' : 'what helps'}, after a ${status}`, async ({ page }) => {
    await open(page, '/legal', { user: null, answers: { ...withDiscord(BUYER), 'POST /auth/discord': () => ({ status, json: { detail } }) } });
    await save(page, [signIn_('nonce-1')]);

    await page.goto('/auth/callback?code=code&state=nonce-1');

    await expect(page.getByRole('heading', { name: 'Sign-In Failed' })).toBeVisible();
    await expect(page.getByText(says)).toBeVisible();
    // Trying again is no help to who was refused
    await expect(signIn(page)).toHaveCount(status === 403 ? 0 : 1);
    await expect(page.getByRole('main').getByRole('link', { name: 'Back to Home' })).toHaveClass(status === 403 ? /btn-primary/ : /btn-secondary/);
  });
}

for (const [what, answer] of [['the API fails', 'code=code&'], ['they press Cancel in Discord', 'error=access_denied&'], ['Discord sends no code', '']] as const) {
  test(`when ${what} the button signs in again, and goes to the page that they came from`, async ({ page }) => {
    let fails = true, given = 0;
    await atDiscord(page);
    await open(page, '/services?category=PVP', { user: null, answers: {
      ...withDiscord(BUYER), '/auth/oauth-state': () => ({ json: { state: `nonce-${++given}` } }),
      'POST /auth/discord': () => (fails ? { status: 503, json: { detail: 'No' } } : { json: { access_token: 'token', refresh_token: 'again', user: BUYER } }),
    } });
    await page.getByRole('banner').getByRole('button', { name: 'Sign in with Discord' }).click();
    await expect(page).toHaveURL(/state=nonce-1/);
    await page.goto(`/auth/callback?${answer}state=nonce-1`);

    await expect(page.getByRole('heading', { name: 'Sign-In Failed' })).toBeVisible();
    fails = false;
    await signIn(page).click();
    await expect(page).toHaveURL(/state=nonce-2/);
    await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
    await page.goto('/auth/callback?code=code&state=nonce-2');

    await expect(page).toHaveURL('/services?category=PVP');
  });
}

test('two sign-ins at once go on, each one to its page, and also in another tab', async ({ page, context }) => {
  let given = 0;
  await atDiscord(page);
  await open(page, '/lookup?order=WOW-0100', { user: null, answers: { ...withDiscord(BUYER), '/auth/oauth-state': () => ({ json: { state: `nonce-${++given}` } }) } });
  await signIn(page).click();
  await expect(page).toHaveURL(/state=nonce-1/);
  await page.goto('/settings');
  await signIn(page).click();
  await expect(page).toHaveURL(/state=nonce-2/);

  // The app of Discord opens the answer in a tab of its own
  for (const [state, to] of [['nonce-1', '/lookup?order=WOW-0100'], ['nonce-2', '/settings']]) {
    const tab = await context.newPage();
    await open(tab, '/legal', { user: null, answers: { ...withDiscord(BUYER), '/auth/me': BUYER } });
    await tab.goto(`/auth/callback?code=code&state=${state}`);
    await expect(tab).toHaveURL(to);
    await tab.close();
  }
});

const OUT = ['https://evil.test/x', '//evil.test/x', '/\\evil.test/x', '/\t/evil.test/x', '/.//evil.test/x', '\\\\evil.test', 'javascript:alert(1)', 'evil.test', ''];
for (const [saved, goes] of [...OUT.map((one) => [one, '/dashboard']), ['/lookup?order=WOW-0100&at=12:30#top', '/lookup?order=WOW-0100&at=12:30#top']]) {
  test(`after signing in, ${JSON.stringify(saved)} leads to ${goes}`, async ({ page }) => {
    const left: string[] = [];
    await page.route(/evil\.test/, (route) => { left.push(route.request().url()); return route.fulfill({ body: 'Out' }); });
    await open(page, '/legal', { user: null, answers: withDiscord(BUYER) });
    await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
    await page.evaluate((url) => localStorage.setItem('oauth_sign_ins', JSON.stringify([{ state: 'nonce-1', to: url, at: Date.now() }])), saved);

    await page.goto('/auth/callback?code=code&state=nonce-1');

    await expect(page).toHaveURL(goes);
    expect(left).toEqual([]);
  });
}

// ------------------------------------------------------------------------------------------------ the local demo

/** Its page of profiles is Discord there: it is given the page that was asked for. */
for (const [asked, goes] of [
  ['/lookup?order=WOW-0100', '/lookup?order=WOW-0100'], [null, '/services'], ['//evil.test/x', '/services'], ['/\\evil.test', '/services'], ['/.//evil.test', '/services'],
] as const) {
  test(`choosing a profile of the demo with ${asked} opens ${goes}`, async ({ page }) => {
    const left: string[] = [];
    await page.route(/evil\.test/, (route) => { left.push(route.request().url()); return route.fulfill({ body: 'Out' }); });
    await open(page, '/legal', { user: BUYER });
    await page.route((url) => url.pathname === '/local/', (route) => route.fulfill({ contentType: 'text/html', body: readFileSync('../local/profiles.html', 'utf8') }));
    await page.route((url) => url.pathname === '/api/local/session/customer', (route) => route.fulfill({ json: { access_token: 'token', refresh_token: 'again' } }));
    await page.goto(asked ? `/local/?to=${encodeURIComponent(asked)}` : '/local/');

    await page.locator('[data-role="customer"]').click();

    await expect(page).toHaveURL(goes);
    expect(left).toEqual([]);
  });
}
