import { expect, test, type Page } from '@playwright/test';
import { RUN } from './raids-data';
import { BUYER, open, SERVICE } from './shop';

/** When the API cannot say who is signed in, because it asks to wait or does not answer, nobody goes out: the page says so where it is.
 *  Only a session that is over does. The API is mocked. */

const PAGES = {
  'the admins': ['/admin/orders', { ...BUYER, discord_username: 'Boss', role: 'admin', roles: ['customer', 'admin'], is_owner: true }, 'All Orders'],
  'the boosters': ['/booster/earnings', { ...BUYER, role: 'booster', roles: ['customer', 'booster'] }, 'Earnings'],
  'the advertisers': ['/advertiser/orders', { ...BUYER, role: 'advertiser', roles: ['customer', 'advertiser'] }, 'My Orders'],
  'a customer': ['/dashboard', BUYER, 'My Orders'],
} as const;
type Says = { status: number; json?: object; headers?: Record<string, string> } | 'nothing';
const BUSY: Says = { status: 429, json: { detail: 'Rate limit exceeded. Please try again later.' }, headers: { 'Retry-After': '60' } };

/** Opens `path` with an API that answers `says` to who is signed in. It can change, and counts how many times it is asked. */
async function as(page: Page, path: string, user: object, says: Says, answers: Record<string, object> = {}) {
  const session = { me: says, refresh: { status: 401, json: { detail: 'Refresh token has been revoked' } } as Says, asked: 0, renewed: 0 };
  await page.addInitScript(() => { if (!sessionStorage.getItem('began')) { localStorage.setItem('refresh_token', 'fake-refresh'); sessionStorage.setItem('began', 'yes'); } });
  await open(page, '/legal', { user, answers });  // so that the routes of below go before its own
  const answer = (which: 'me' | 'refresh') => async (route: Parameters<Parameters<Page['route']>[1]>[0]) => {
    if (which === 'me') session.asked += 1; else session.renewed += 1;
    const what = session[which];
    // What the browser lets a page of another origin read, as the API says it
    return what === 'nothing' ? route.abort() : route.fulfill({ ...what, headers: { ...what.headers, 'Access-Control-Allow-Origin': '*', 'Access-Control-Expose-Headers': 'Retry-After' } });
  };
  await page.route('http://localhost:8000/auth/me', answer('me'));
  await page.route((url) => url.pathname === '/auth/refresh', (route) => (route.request().method() === 'OPTIONS' ? route.fulfill({ status: 200, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*' } }) : answer('refresh')(route)));
  await page.goto(path);
  return session;
}
const said = (page: Page) => page.getByRole('alert').filter({ hasText: "We couldn't load your account." });
const tokens = (page: Page) => page.evaluate(() => [localStorage.getItem('token'), localStorage.getItem('refresh_token')]);

for (const [whose, [path, user, title]] of Object.entries(PAGES)) {
  test(`too many requests take nobody out of the page of ${whose}, and it opens by itself when the API said`, async ({ page }) => {
    await page.clock.install();
    const session = await as(page, path, user, BUSY);

    await expect(said(page)).toHaveCount(1);
    await expect(said(page).getByRole('button', { name: 'Try again' })).toBeVisible();
    await expect(page).toHaveURL(path);
    expect(await tokens(page)).toEqual(['fake-jwt-token', 'fake-refresh']);
    await expect(page.getByRole('button', { name: 'Sign in with Discord' })).toHaveCount(0);

    session.me = { status: 200, json: user };
    const before = session.asked;
    await page.clock.fastForward(55_000);
    expect(session.asked).toBe(before);  // not before it said
    await page.clock.fastForward(6_000);

    await expect(page.getByRole('main').getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(said(page)).toHaveCount(0);
    await expect(page).toHaveURL(path);
  });
}

test('it waits again each time that the API asks for it', async ({ page }) => {
  await page.clock.install();
  const session = await as(page, '/admin', PAGES['the admins'][1], BUSY);
  await expect(said(page)).toBeVisible();

  for (let time = 0; time < 2; time += 1) {
    const before = session.asked;
    await page.clock.fastForward(61_000);
    await expect.poll(() => session.asked).toBeGreaterThan(before);
    await expect(said(page).getByRole('button', { name: 'Try again' })).toBeEnabled();
  }
  await expect(page).toHaveURL('/admin');
});

for (const [why, says] of [['does not answer', 'nothing'], ['fails', { status: 503, json: { detail: 'No' } }]] as const) {
  test(`a server that ${why} takes nobody out, and Try again asks it once more`, async ({ page }) => {
    const session = await as(page, '/booster/earnings', PAGES['the boosters'][1], says);
    await expect(said(page)).toBeVisible();
    await expect(page.getByText(/by itself/)).toHaveCount(0);  // nobody said when

    await said(page).getByRole('button', { name: 'Try again' }).click();
    await expect(said(page).getByRole('button', { name: 'Try again' })).toBeEnabled();
    await expect(page).toHaveURL('/booster/earnings');
    session.me = { status: 200, json: PAGES['the boosters'][1] };
    await said(page).getByRole('button', { name: 'Try again' }).click();

    await expect(page.getByRole('heading', { name: 'Earnings', exact: true })).toBeVisible();
    expect(await tokens(page)).toEqual(['fake-jwt-token', 'fake-refresh']);
  });
}

for (const [whose, [path, user]] of Object.entries(PAGES)) {
  test(`a session that is over asks to sign in first in the page of ${whose}`, async ({ page }) => {
    await as(page, path, user, { status: 401, json: { detail: 'Invalid authentication token' } });

    await expect(page.getByRole('heading', { name: 'Sign In First' })).toBeVisible();
    await expect(page).toHaveURL(path);
    await expect(said(page)).toHaveCount(0);
    expect(await page.evaluate(() => localStorage.getItem('refresh_token'))).toBeNull();
    await expect(page.getByRole('button', { name: 'Sign in with Discord' }).first()).toBeVisible();
  });
}

test('a session that could not be renewed because of too many requests is not over', async ({ page }) => {
  await page.clock.install();
  const admin = PAGES['the admins'][1];
  const session = await as(page, '/admin', admin, BUSY);
  await expect(said(page)).toBeVisible();
  session.me = { status: 401, json: { detail: 'Invalid authentication token' } };  // the token of 15 minutes ended
  session.refresh = BUSY;

  await page.reload();
  await expect.poll(() => session.renewed).toBeGreaterThan(0);
  await expect(said(page)).toBeVisible();
  await expect(page).toHaveURL('/admin');
  expect(await tokens(page)).toEqual(['fake-jwt-token', 'fake-refresh']);

  session.refresh = { status: 200, json: { access_token: 'new-token', refresh_token: 'new-refresh' } };
  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill(route.request().headers().authorization === 'Bearer new-token' ? { json: admin } : { status: 401, json: {} }));
  await page.clock.fastForward(61_000);
  await expect(page.getByRole('heading', { name: 'Command Center' })).toBeVisible();
  expect(await tokens(page)).toEqual(['new-token', 'new-refresh']);
});

test('the website says it over its page, does not ask to sign in again, and a private page does not say that nobody is', async ({ page }) => {
  await page.clock.install();
  const session = await as(page, '/terms', BUYER, BUSY);
  await expect(said(page)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Terms of Service' }).first()).toBeVisible();  // what is for everybody is there
  await expect(page.getByRole('button', { name: 'Sign in with Discord' })).toHaveCount(0);

  for (const path of ['/settings', '/disputes', '/lookup?order=WOW-0100']) {
    await page.goto(path);
    await expect(said(page)).toHaveCount(1);
    await expect(page.getByText(/log in|logged in/i)).toHaveCount(0);
  }
  session.me = { status: 200, json: BUYER };
  await page.clock.fastForward(61_000);
  await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();  // and the order that was asked for opens
});

/** Opens `path` with an API that is slower than the page: the page is there, and it is not known yet who they are. Returns how it answers. */
async function slowly(page: Page, path: string, user: object) {
  await open(page, '/legal', { user });
  let answer = () => {};
  const answered = new Promise<void>((resolve) => { answer = resolve; });
  await page.route('http://localhost:8000/auth/me', async (route) => { await answered; await route.fallback(); });
  await page.goto(path);
  await expect(page.getByRole('contentinfo')).toBeVisible();  // it is painted with the page, and not before
  return answer;
}

test('a page that is there before the API says who they are does not take them out', async ({ page }) => {
  const answer = await slowly(page, '/dashboard', BUYER);
  answer();

  await expect(page.getByRole('main').getByRole('heading', { name: 'My Orders', exact: true })).toBeVisible();
  await expect(page).toHaveURL('/dashboard');
});

const BOOSTER = {
  ...PAGES['the boosters'][1], email: 'zoe@example.com', battle_tag: 'Zoë#1234', email_order_updates: false, wow_roles: ['tank', 'healer'],
};
for (const when of ['after too many requests', 'when the API is slower than the page']) {
  test(`Settings has what is saved of the account ${when}, and saves that`, async ({ page }) => {
    if (when === 'after too many requests') {
      await page.clock.install();
      const session = await as(page, '/settings', BOOSTER, BUSY);
      await expect(said(page)).toBeVisible();
      session.me = { status: 200, json: BOOSTER };
      await page.clock.fastForward(61_000);
    } else (await slowly(page, '/settings', BOOSTER))();

    await expect(page.getByPlaceholder('your@email.com')).toHaveValue('zoe@example.com');
    await expect(page.getByPlaceholder('YourTag#1234')).toHaveValue('Zoë#1234');
    for (const [name, isOn] of [[/^Order Updates/, false], ['Tank', true], ['Healer', true], ['Melee DPS', false]] as const) {
      await expect(page.getByRole('checkbox', { name })).toBeChecked({ checked: isOn });
    }
    let saved: object | undefined;
    await page.route('http://localhost:8000/auth/me', (route) => {
      if (route.request().method() !== 'PATCH') return route.fallback();
      saved = route.request().postDataJSON();
      return route.fulfill({ json: BOOSTER });
    });
    await page.getByRole('button', { name: 'Save Changes' }).click();
    await expect(page.getByText('Settings saved successfully!')).toBeVisible();  // the form stays while the account is read again
    expect(saved).toEqual({ email_order_updates: false, wow_roles: ['tank', 'healer'] });  // the email and the tag only if they changed
  });
}

const ASKS_TO_SIGN_IN = /log ?in\b|sign in/i;
for (const [what, path, button] of [
  ['a service in the catalogue', '/services?game=game-1', 'Order'],
  ['the page of a service', `/service/${SERVICE.id}`, 'Order Now'],
  ['the page of a pack', '/bundle/bundle-1', 'Order This Bundle'],
  ['a raid run', '/raids/12', 'Buy a seat'],
] as const) {
  test(`the button of ${what} waits until it is known who they are, and sends nobody to sign in again`, async ({ page }) => {
    await page.clock.install();
    const session = await as(page, path, BUYER, BUSY, { '/raids/12': RUN, '/raids/12/seat': { run: RUN, cannot_buy: null, seat: null } });
    const order = page.getByRole('main').getByRole('button', { name: button, exact: true });

    await expect(said(page)).toHaveCount(1);
    await expect(order).toBeDisabled();
    await expect(page.getByRole('main').getByText(ASKS_TO_SIGN_IN)).toHaveCount(0);

    session.me = { status: 200, json: BUYER };
    await page.clock.fastForward(61_000);
    await expect(order).toBeEnabled();
  });
}

const FREE = { state: 'open', applied_at: null, answered_at: null };
for (const [what, path, isThere, opens] of [
  ['Become an Advertiser', '/become-advertiser', (page: Page) => page.getByRole('heading', { name: 'How It Works' }), (page: Page) => page.getByRole('button', { name: 'Submit Application' })],
  ['Join Our Team', '/join-team?as=both', (page: Page) => page.getByRole('heading', { name: 'How It Works' }), (page: Page) => page.getByRole('button', { name: 'Submit Both Applications' })],
  ['Custom Order', '/services?game=game-1&category=custom_order', (page: Page) => page.getByRole('textbox', { name: 'What You Need' }), (page: Page) => page.getByRole('button', { name: 'Submit Custom Order' })],
  ['Affiliate', '/affiliate', (page: Page) => page.getByRole('heading', { name: 'How It Works' }), (page: Page) => page.getByRole('button', { name: 'Become an Affiliate' })],
] as const) {
  test(`${what} does not say that a login is needed while it is not known who they are`, async ({ page }) => {
    await page.clock.install();
    const session = await as(page, path, BUYER, BUSY, {
      '/applications/mine': { booster: FREE, advertiser: FREE }, '/marketing/affiliate/me': { enrolled: false },
    });

    await expect(isThere(page)).toBeVisible();  // what is for everybody is there
    await expect(said(page)).toHaveCount(1);
    await expect(page.getByRole('main').getByText(ASKS_TO_SIGN_IN)).toHaveCount(0);
    await expect(page.getByRole('region', { name: 'Your application' })).toHaveCount(0);  // nor an empty box in its place

    session.me = { status: 200, json: BUYER };
    await page.clock.fastForward(61_000);
    await expect(opens(page)).toBeVisible();
  });
}

test('what was read stays when it is read again and fails, and who leaves is out', async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const session = await as(page, '/settings', BUYER, { status: 200, json: BUYER });
  await page.route('http://localhost:8000/auth/me', (route) => (route.request().method() === 'PATCH' ? route.fulfill({ json: BUYER }) : route.fallback()));
  await expect(page.getByRole('button', { name: /^Save/ })).toBeVisible();  // who they are was read once
  session.me = BUSY;
  const before = session.asked;
  await page.getByRole('button', { name: /^Save/ }).click();
  await expect.poll(() => session.asked).toBeGreaterThan(before);

  await expect(page.getByRole('button', { name: /^Save/ })).toBeVisible();
  await expect(said(page)).toHaveCount(0);
  await page.getByRole('banner').getByRole('button', { name: 'Zoë' }).click();
  await page.getByRole('button', { name: 'Sign Out', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Sign in with Discord' }).first()).toBeVisible();
  await expect(said(page)).toHaveCount(0);
  const then = session.asked;
  await page.clock.fastForward(120_000);
  expect(session.asked).toBe(then);
});
