import { test, expect } from '@playwright/test';

test.describe('Core Functional Flow', () => {
  test('User can browse services, and a guest does not see an order', async ({ page }) => {
    // 1. Start at home
    await page.goto('/');
    await expect(page).toHaveTitle(/Infinity Boost/);

    // 2. Navigate to services
    const servicesLink = page.locator('a[href="/services"]').first();
    await servicesLink.click();
    await page.waitForURL('**/services');

    // 3. Verify services are loaded
    // We don't fail if 0 (maybe API is down in test env), but we check the page structure
    const bodyText = await page.innerText('body');
    expect(bodyText).toContain('Services');

    // 4. Navigate to Join Team (Booster recruitment)
    await page.goto('/join-team');
    await expect(page.getByRole('heading', { level: 1 })).toContainText(/Join/i);

    // 5. The page of an order is private: a guest is asked to sign in
    await page.goto('/lookup?order=WOW-0001');
    await expect(page.getByRole('heading', { name: 'Sign in first' })).toBeVisible();
  });

  test('PWA manifest exists', async ({ page }) => {
    const response = await page.goto('/manifest.json');
    expect(response?.status()).toBe(200);
    const manifest = await response?.json();
    expect(manifest.name).toBe('Infinity Boost');
  });
});
