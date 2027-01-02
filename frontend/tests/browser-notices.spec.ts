import { expect, test, type Page } from '@playwright/test';
import { fitsTheScreen, hasNoPopUp, isOnTheScreen, open, SCREENS } from './shop';

/** The notifications of a browser are turned on and off in one place, Settings, and the box that offers them says so. What a session that ends
 *  does with them is in sign-out.spec.ts, and how the API keeps them in backend/tests/test_push.py. */

const ENDPOINT = 'https://fcm.googleapis.com/fcm/send/of-this-browser';
type Permission = 'default' | 'granted' | 'denied';

/** A browser with the worker that gets them. What it is asked for says `answers`, and whether they are on stays when the page is opened again. */
async function aBrowser(page: Page, { permission = 'default', isOn = false, answers = 'granted', turnsOff = true }: { permission?: Permission; isOn?: boolean; answers?: Permission; turnsOff?: boolean } = {}) {
  await page.addInitScript(([endpoint, permission, isOn, answers, turnsOff]) => {
    if (!localStorage.getItem('permission')) { localStorage.setItem('permission', permission); localStorage.setItem('is_on', String(isOn)); }
    const subscription = {
      endpoint, toJSON: () => ({ endpoint, keys: { p256dh: 'a-key', auth: 'a-secret' } }),
      unsubscribe: async () => { if (turnsOff) localStorage.setItem('is_on', 'false'); return turnsOff; },
    };
    const registration = { pushManager: {
      getSubscription: async () => (localStorage.getItem('is_on') === 'true' ? subscription : null),
      subscribe: async () => { localStorage.setItem('is_on', 'true'); return subscription; },
    } };
    Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: {
      ready: Promise.resolve(registration), getRegistration: async () => registration, register: async () => registration, addEventListener: () => {},
    } });
    Object.defineProperty(Notification, 'permission', { configurable: true, get: () => localStorage.getItem('permission') });
    Notification.requestPermission = async () => { localStorage.setItem('permission', answers); return answers; };
  }, [ENDPOINT, permission, isOn, answers, turnsOff] as const);
}

const API = {
  '/push/vapid-public-key': { publicKey: 'AAAA' }, 'POST /push/subscribe': { id: 's-1' }, 'GET /push/subscriptions': [{ id: 's-0', endpoint: 'https://another' }, { id: 's-1', endpoint: ENDPOINT }],
  'DELETE /push/subscriptions/s-1': { message: 'Subscription deleted successfully' },
};
/** The API fails at `path`. */
const without = (path: string) => ({ ...API, [path]: () => ({ status: 500, json: { detail: 'No' } }) });
const section = (page: Page) => page.getByRole('region', { name: 'Notifications of This Browser' });
const button = (page: Page, name: string) => section(page).getByRole('button', { name, exact: true });
const said = (page: Page, text: string | RegExp) => page.locator('[data-sonner-toast]').filter({ hasText: text });

test('they are turned on and off in Settings, and the API forgets a browser that turned them off', async ({ page }) => {
  await aBrowser(page);
  const { asked } = await open(page, '/settings', { answers: API });
  const sent = () => asked.filter(({ method, path }) => method !== 'GET' && path.startsWith('/push')).map(({ method, path, body }) => [method, path, body?.endpoint]);

  await button(page, 'Turn On').click();
  await expect(said(page, 'Notifications are on')).toBeVisible();
  await expect(button(page, 'Turn On')).toHaveCount(0);
  expect(sent()).toEqual([['POST', '/push/subscribe', ENDPOINT]]);

  await button(page, 'Turn Off').click();
  await expect(said(page, 'Notifications are off')).toBeVisible();
  await expect(button(page, 'Turn On')).toBeVisible();
  await expect.poll(sent).toEqual([['POST', '/push/subscribe', ENDPOINT], ['DELETE', '/push/subscriptions/s-1', undefined]]);
  expect(await page.evaluate(() => localStorage.getItem('is_on'))).toBe('false');
});

test('who turned them off is not asked again at once, and can turn them on again', async ({ page }) => {
  await page.clock.install();
  await aBrowser(page, { permission: 'granted', isOn: true });
  await open(page, '/settings', { answers: API });
  await button(page, 'Turn Off').click();
  await expect(button(page, 'Turn On')).toBeVisible();

  await page.reload();
  await expect(button(page, 'Turn On')).toBeVisible();
  await page.clock.fastForward(20_000);
  await expect(page.getByText('Enable notifications')).toHaveCount(0);
});

test('the box that offers them says where they are turned off, and is not there once they are on', async ({ page }) => {
  await page.clock.install();
  await aBrowser(page);
  await open(page, '/settings', { answers: API });
  await expect(button(page, 'Turn On')).toBeVisible();
  await page.clock.fastForward(11_000);

  await page.getByRole('button', { name: 'Enable', exact: true }).click();

  await expect(said(page, 'Notifications are on. You can turn them off in Settings')).toBeVisible();
  await expect(button(page, 'Turn Off')).toBeVisible();  // both say the same
  await expect(page.getByText('Enable notifications')).toHaveCount(0);
});

test('one that blocks them says it, also when they say no now', async ({ page }) => {
  await aBrowser(page, { answers: 'denied' });
  await open(page, '/settings', { answers: API });
  await button(page, 'Turn On').click();

  await expect(section(page)).toContainText('This browser blocks them for this website. Allow them in its settings, and then turn them on here.');
  await expect(section(page).getByRole('button')).toHaveCount(0);
  await expect(page.locator('[data-sonner-toast]')).toHaveCount(0);
});

test('what does not work is said, and nothing changes', async ({ page }) => {
  await aBrowser(page, { permission: 'granted', isOn: true, turnsOff: false });
  const { asked } = await open(page, '/settings', { answers: API });
  await button(page, 'Turn Off').click();

  await expect(section(page).getByRole('alert')).toHaveText('They could not be turned off. Please try again.');
  await expect(button(page, 'Turn Off')).toBeEnabled();
  expect(asked.filter(({ method }) => method === 'DELETE')).toEqual([]);
});

for (const [what, path] of [['the API does not take them', 'POST /push/subscribe'], ['their key cannot be read', '/push/vapid-public-key']]) {
  test(`they are off when ${what}, and it says so`, async ({ page }) => {
    await aBrowser(page);
    await open(page, '/settings', { answers: without(path) });
    await button(page, 'Turn On').click();

    await expect(section(page).getByRole('alert')).toHaveText('They could not be turned on. Please try again.');
    await expect(section(page)).toContainText('They are off now.');
    await expect(button(page, 'Turn On')).toBeVisible();
    expect(await page.evaluate(() => localStorage.getItem('is_on'))).toBe('false');  // a browser that is on and that nobody sends to
  });
}

test('a browser that stays on without the API says that they are not on yet, and its button tries again', async ({ page }) => {
  await aBrowser(page, { turnsOff: false });
  let fails = true;
  await open(page, '/settings', { answers: { ...API, 'POST /push/subscribe': () => (fails ? { status: 500, json: { detail: 'No' } } : { json: { id: 's-1' } }) } });
  await button(page, 'Turn On').click();

  await expect(section(page).getByRole('alert')).toHaveText('They could not be turned on. Please try again.');
  await expect(section(page)).toContainText('They are not on yet.');
  fails = false;
  await button(page, 'Turn On').click();

  await expect(said(page, 'Notifications are on')).toBeVisible();
  await expect(section(page)).toContainText('They are on now.');
  await expect(button(page, 'Turn Off')).toBeVisible();
});

test('a page that could not tell the API of this browser says that they are not on yet', async ({ page }) => {
  await aBrowser(page, { permission: 'granted', isOn: true });
  let fails = true;
  const { asked } = await open(page, '/settings', { answers: { ...API, 'POST /push/subscribe': () => (fails ? { status: 500, json: { detail: 'No' } } : { json: { id: 's-1' } }) } });

  await expect(section(page)).toContainText('They are not on yet.');
  await expect(section(page).getByRole('alert')).toHaveCount(0);  // they pressed nothing
  const before = asked.filter(({ path }) => path === '/push/subscribe').length;
  fails = false;
  await button(page, 'Turn On').click();

  await expect(section(page)).toContainText('They are on now.');
  expect(asked.filter(({ path }) => path === '/push/subscribe').length).toBe(before + 1);
});

for (const isThere of [false, true]) {
  test(`the box does not offer them to who chose in Settings ${isThere ? 'while it was there' : 'before it came'}`, async ({ page }) => {
    await page.clock.install();
    await aBrowser(page);
    await open(page, '/settings', { answers: API });
    await expect(button(page, 'Turn On')).toBeVisible();
    if (isThere) await page.clock.fastForward(11_000);
    await expect(page.getByText('Enable notifications')).toHaveCount(isThere ? 1 : 0);

    await button(page, 'Turn On').click();
    await button(page, 'Turn Off').click();
    await expect(button(page, 'Turn On')).toBeVisible();
    await page.clock.fastForward(11_000);
    await page.clock.runFor(500);

    await expect(page.getByText('Enable notifications')).toHaveCount(0);
  });
}

test('the box goes away when they could not be turned on in Settings, which says it', async ({ page }) => {
  await page.clock.install();
  await aBrowser(page);
  await open(page, '/settings', { answers: without('POST /push/subscribe') });
  await expect(button(page, 'Turn On')).toBeVisible();
  await page.clock.fastForward(11_000);
  await expect(page.getByText('Enable notifications')).toBeVisible();
  await button(page, 'Turn On').click();

  await expect(section(page).getByRole('alert')).toBeVisible();
  await expect(page.getByText('Enable notifications')).toHaveCount(0);  // with it they could be on under that alert
});

for (const answers of ['granted', 'denied'] as const) {
  test(`the box says that they could not be turned on, but not to who ${answers === 'denied' ? 'said no' : 'did not say no'}`, async ({ page }) => {
    await page.clock.install();
    await aBrowser(page, { answers });
    await open(page, '/settings', { answers: without('POST /push/subscribe') });
    await expect(button(page, 'Turn On')).toBeVisible();
    await page.clock.fastForward(11_000);
    await page.getByRole('button', { name: 'Enable', exact: true }).click();

    await expect(page.getByText('Enable notifications')).toHaveCount(0);
    if (answers === 'denied') return hasNoPopUp(page);
    await expect(said(page, 'Notifications could not be turned on. You can try again in Settings.')).toBeVisible();
    await expect(button(page, 'Turn On')).toBeVisible();
  });
}

for (const permission of ['default', 'denied'] as const) {
  test(`a website that has no keys to send them offers them nowhere, with the permission ${permission}`, async ({ page }) => {
    await page.clock.install();
    await aBrowser(page, { permission });
    const { asked } = await open(page, '/settings', { answers: { ...API, '/push/vapid-public-key': { publicKey: null } } });
    const askedForIt = () => asked.filter(({ path }) => path === '/push/vapid-public-key').length;
    await expect.poll(askedForIt).toBe(1);
    await expect(page.getByRole('region', { name: 'Where You Are Signed In' })).toBeVisible();
    await page.clock.fastForward(11_000);
    await page.clock.runFor(500);

    await expect(section(page)).toHaveCount(0);
    await expect(page.getByText('Enable notifications')).toHaveCount(0);
    expect(askedForIt()).toBe(1);  // the answer is the same while the page is open
  });
}

test('the page of a visitor does not ask for the key', async ({ page }) => {
  await aBrowser(page);
  const { asked } = await open(page, '/services', { user: null, answers: API });
  await expect(page.getByRole('heading', { name: 'Our Services' })).toBeVisible();
  await page.waitForLoadState('networkidle');
  expect(asked.filter(({ path }) => path.startsWith('/push'))).toEqual([]);
});

test('one that cannot get them is not offered them, in Settings nor in the box of every page', async ({ page }) => {
  await page.clock.install();
  await open(page, '/settings', { answers: API });  // without the worker, as on a computer that develops the website
  await expect(page.getByRole('region', { name: 'Where You Are Signed In' })).toBeVisible();
  await page.clock.fastForward(11_000);
  await page.clock.runFor(500);

  await expect(section(page)).toHaveCount(0);
  await expect(page.getByText('Enable notifications')).toHaveCount(0);  // it would wait for ever
});

for (const [screen, size] of Object.entries(SCREENS)) {
  test(`the button is on ${screen} whole, and the keyboard presses it`, async ({ page }) => {
    await page.setViewportSize(size);
    await aBrowser(page);
    await open(page, '/settings', { answers: API });
    await button(page, 'Turn On').focus();
    await isOnTheScreen(button(page, 'Turn On'));
    if (screen === 'a phone') expect((await button(page, 'Turn On').boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await page.keyboard.press('Enter');

    await expect(button(page, 'Turn Off')).toBeFocused();
    expect(await fitsTheScreen(page)).toBe(true);
  });
}
