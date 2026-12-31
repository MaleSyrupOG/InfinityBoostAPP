import { test, expect } from '@playwright/test';

test('an unknown address explains itself and leads back', async ({ page }) => {
  await page.goto('/no-such-page');
  await expect(page.getByRole('heading', { level: 1, name: 'Page Not Found' })).toBeVisible();
  await page.getByRole('link', { name: 'Back to Home' }).click();
  await expect(page).toHaveURL(/\/$/);
});

for (const [name, path] of [['login', '/login'], ['webhooks', '/admin/system/webhooks']]) {
  test(`the old ${name} address is not a blank page`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: 'Page Not Found' })).toBeVisible();
  });
}
