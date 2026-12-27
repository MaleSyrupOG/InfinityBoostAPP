import { expect, test, type Page } from '@playwright/test';

/** The application to be an advertiser. The API is mocked, with the answers of routers/advertiser_applications.py. */

const USER = {
  id: 'u1', discord_id: '900000000000000321', discord_username: 'newadvertiser', role: 'customer', roles: ['customer'],
  is_guild_member: true, has_seen_walkthrough: true,
};

/** Answers the applications one after the other. */
async function open(page: Page, ...answers: { status: number; json: object }[]) {
  const sent: Record<string, unknown>[] = [];
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'fake-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname === '/advertiser-applications' && route.request().method() === 'POST') {
      sent.push(route.request().postDataJSON());
      return route.fulfill(answers[sent.length - 1]);
    }
    const reads: Record<string, unknown> = {
      '/auth/me': USER, [`/advertiser-applications/check/${USER.discord_id}`]: { has_applied: false, can_reapply: true },
    };
    await route.fulfill(pathname in reads ? { json: reads[pathname] } : { status: 404, json: { detail: 'Not mocked' } });
  });
  await page.goto('/become-advertiser');
  const form = page.locator('form').filter({ hasText: 'Submit Application' });
  await form.getByPlaceholder('Your main character').fill('Thrall');
  await form.getByPlaceholder('e.g., Ravencrest').fill('Illidan');
  await form.getByPlaceholder('e.g., English, Spanish, German').fill('English');
  await form.getByPlaceholder(/^Tell us a bit/).fill('I know a lot of people who buy');
  return { sent, form };
}

test('somebody reads what is wrong in their application, corrects it and sends it again', async ({ page }) => {
  // What FastAPI answers to a field with a wrong value: a list, and not a text. It took the page down.
  const { sent, form } = await open(page, {
    status: 422,
    json: { detail: [{ type: 'value_error', loc: ['body', 'why_join'], msg: 'Value error, Please provide more detail', input: '...' }] },
  }, { status: 200, json: { id: 'a1', status: 'pending' } });
  await form.getByRole('button', { name: 'Submit Application' }).click();

  await expect(page.getByText('Please provide more detail', { exact: true })).toBeVisible();
  await expect(form.getByPlaceholder('Your main character')).toHaveValue('Thrall'); // to correct it
  await form.getByPlaceholder(/^Tell us a bit/).fill('I know a lot of people who buy every week');
  await form.getByRole('button', { name: 'Submit Application' }).click();

  await expect(page.getByRole('heading', { name: 'Application Submitted!' })).toBeVisible();
  expect(sent[1]).toMatchObject({ character_name: 'Thrall', languages: ['English'], why_join: 'I know a lot of people who buy every week' });
});

for (const [name, answer, shown] of [
  ['the reason in a text', { status: 400, json: { detail: 'You already have a pending application. Please wait for review.' } },
    'You already have a pending application. Please wait for review.'],
  // The rules of the library do not say what they are about.
  ['the field that is too long', { status: 422, json: { detail: [{ type: 'string_too_long', loc: ['body', 'region'], msg: 'String should have at most 10 characters' }] } },
    'region: String should have at most 10 characters'],
  ['that it failed when there is no reason', { status: 502, json: {} }, 'Failed to submit application. Please try again.'],
] as const) {
  test(`the form shows ${name}`, async ({ page }) => {
    const { form } = await open(page, answer);
    await form.getByRole('button', { name: 'Submit Application' }).click();

    await expect(page.getByText(shown, { exact: true })).toBeVisible();
  });
}
