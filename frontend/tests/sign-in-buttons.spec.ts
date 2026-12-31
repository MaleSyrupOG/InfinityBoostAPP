import { expect, test, type Page } from '@playwright/test';
import { BUYER, open, sayWhere } from './shop';

/** Who is not signed in presses the button of what they want, signs in with Discord, and goes on with it on the same page. */

const SERVICE_PATH = '/service/00000000-0000-0000-0000-000000000099';
const orderWindow = (page: Page) => page.getByRole('dialog').getByRole('button', { name: 'Order for 80,000g' });

for (const [what, path, button, goesOn, back] of [
  ['a service in the catalogue', '/services?game=game-1&category=MYTHIC_PLUS&search=key%3A+10', 'Sign In to Order', orderWindow, /^\/services\?game=game-1&category=MYTHIC_PLUS&search=key%3A\+10/],
  ['the page of a service', SERVICE_PATH, 'Sign In to Order', orderWindow, /^\/service\/0+-/],
  ['the page of a pack', '/bundle/bundle-1?region=us', 'Sign In to Order', (page: Page) => page.getByPlaceholder('Your character name'), /^\/bundle\/bundle-1\?region=us/],
] as const) {
  for (const width of [390, 1366]) {
    test(`the button of ${what} signs in and comes back to it, at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
      const { asked } = await open(page, path, {
        user: null,
        answers: { '/auth/oauth-state': { state: 'nonce-1' }, 'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user: BUYER } },
      });

      // The header has its own button, which only comes back to the page
      await page.getByRole('main').getByRole('button', { name: button, exact: true }).click();
      await expect(page).toHaveURL(/^https:\/\/discord\.com\/api\/oauth2\/authorize\?.*state=nonce-1/);

      await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
      await page.goto('/auth/callback?code=code&state=nonce-1');

      await expect(goesOn(page)).toBeVisible();
      const { pathname, search } = new URL(page.url());
      expect(pathname + search).toMatch(back);
      expect(asked.filter(({ method, path: to }) => method === 'POST' && to === '/orders/')).toEqual([]);
    });
  }
}

test('if the login does not answer they read it, and stay where they were', async ({ page }) => {
  await open(page, '/services?game=game-1', { user: null, answers: { '/auth/oauth-state': () => ({ status: 503, json: { detail: 'No' } }) } });

  await page.getByRole('button', { name: 'Sign In to Order', exact: true }).click();

  await expect(page.getByText('Unable to connect to authentication service. Please try again.')).toBeVisible();
  await expect(page).toHaveURL(/\/services\?game=game-1$/);
});

for (const [what, path, isThere, field] of [
  ['the catalogue', '/services?game=game-1&order=00000000-0000-0000-0000-000000000099', 'Order', 'dialog'],
  ['the page of a service', `${SERVICE_PATH}?order=true`, 'Order Now', 'dialog'],
  ['the page of a pack', '/bundle/bundle-1?region=us&order=true', 'Order This Bundle', 'main'],
] as const) {
  test(`what opened by itself in ${what} does not open again, loaded again or back from the order`, async ({ page }) => {
    await open(page, path);
    const name = page.getByRole(field).locator('input[type="text"]').first();
    const isClosed = async () => {
      await expect(page.getByRole('main').getByRole('button', { name: isThere, exact: true }).first()).toBeVisible();
      await expect(page.getByRole('button', { name: /^Order for/ })).toHaveCount(0);
      expect(new URL(page.url()).searchParams.has('order')).toBe(false);
    };
    await expect(name).toBeVisible();

    await page.reload();
    await isClosed();

    // And what they order after it is not asked for again when they come back
    await page.goto(path);
    await name.fill('Árthás');
    await page.getByRole(field).locator('input[type="text"]').nth(1).fill('Argent Dawn');
    await sayWhere(page.getByRole(field));
    await page.getByRole('button', { name: /^Order for/ }).click();
    await expect(page.getByRole('heading', { name: 'WOW-0100' })).toBeVisible();
    await page.goBack();
    await isClosed();
  });
}
