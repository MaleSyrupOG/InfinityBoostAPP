import { test, expect } from '@playwright/test';

test('an unknown address explains itself and leads back', async ({ page }) => {
  await page.goto('/no-such-page');
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
  await page.getByRole('link', { name: 'Back to home' }).click();
  await expect(page).toHaveURL(/\/$/);
});

for (const [name, path] of [['login', '/login'], ['webhooks', '/admin/system/webhooks']]) {
  test(`the old ${name} address is not a blank page`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
  });
}
