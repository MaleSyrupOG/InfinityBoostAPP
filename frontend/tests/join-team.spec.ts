import { expect, test, type Page } from '@playwright/test';

/** The application to be a booster. The API is mocked, with the answers of backend/tests/test_request_bodies.py. */

const USER = {
  id: 'u1', discord_id: '900000000000000321', discord_username: 'newbooster', role: 'customer', roles: ['customer'],
  is_guild_member: true, has_seen_walkthrough: true,
};
const PROFILE = 'https://raider.io/characters/eu/illidan/Thrall';

/** Answers the applications one after the other. */
async function open(page: Page, ...answers: { status: number; json: object }[]) {
  const sent: Record<string, unknown>[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/booster-applications' && route.request().method() === 'POST') {
      sent.push(route.request().postDataJSON());
      return route.fulfill(answers[sent.length - 1]);
    }
    const reads: Record<string, unknown> = {
      '/auth/me': USER, [`/booster-applications/check/${USER.discord_id}`]: { has_applied: false, can_reapply: true },
    };
    await route.fulfill(pathname in reads ? { json: reads[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto('/join-team');
  await page.getByRole('button', { name: /^⚔️ Booster/ }).click();
  await page.getByPlaceholder('Character name').fill('Thrall');
  await page.getByPlaceholder('e.g., Illidan').fill('Illidan');
  await page.getByRole('main').getByText('Raids', { exact: true }).click();
  await page.getByPlaceholder(/^Describe your experience/).fill('Ten years of keys and raids');
  return sent;
}

const link = (page: Page) => page.getByPlaceholder('https://raider.io/characters/...');
const send = (page: Page) => page.getByRole('button', { name: 'Submit Application' }).click();

test('somebody reads what is wrong in their application, corrects it and sends it again', async ({ page }) => {
  // What FastAPI answers to a field with a wrong value: a list, and not a text.
  const sent = await open(page, {
    status: 422,
    json: { detail: [{ type: 'value_error', loc: ['body', 'raiderio_url'], msg: 'Value error, URL domain must be one of: raider.io', input: 'https://example.com/x' }] },
  }, { status: 200, json: { id: 'a1', status: 'pending' } });
  await link(page).fill('https://example.com/x');
  await send(page);

  await expect(page.getByText('URL domain must be one of: raider.io', { exact: true })).toBeVisible();
  await link(page).fill(PROFILE);
  await send(page);

  await expect(page.getByRole('heading', { name: 'Application Submitted!' })).toBeVisible();
  expect(sent[1]).toEqual({
    discord_id: USER.discord_id, discord_username: 'newbooster', character_name: 'Thrall', character_realm: 'Illidan', region: 'EU',
    experience_description: 'Ten years of keys and raids', specialties: ['raid'], hours_per_week: 10, raiderio_url: PROFILE,
    warcraftlogs_url: '', payment_preference: 'trade',
  });
});

for (const [name, answer, shown] of [
  ['the reason in a text', { status: 400, json: { detail: 'You already have a pending application. Please wait for review.' } },
    'You already have a pending application. Please wait for review.'],
  ['that it failed when there is no reason', { status: 502, json: {} }, 'Failed to submit application. Please try again.'],
] as const) {
  test(`the form shows ${name}`, async ({ page }) => {
    await open(page, answer);
    await send(page);

    await expect(page.getByText(shown)).toBeVisible();
  });
}
