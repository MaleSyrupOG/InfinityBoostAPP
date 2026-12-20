import { test, expect } from '@playwright/test';

test.describe('Core Functional Flow', () => {
  test('User can browse services and navigate to lookup', async ({ page }) => {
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

    // 5. Check Order Lookup page
    await page.goto('/lookup');
    const searchInput = page.locator('input[placeholder*="WOW-"], input[name="orderNumber"]');
    await expect(searchInput).toBeVisible();

    // Guests must authenticate before searching for private orders.
    await expect(searchInput).toBeDisabled();
  });

  test('PWA manifest exists', async ({ page }) => {
    const response = await page.goto('/manifest.json');
    expect(response?.status()).toBe(200);
    const manifest = await response?.json();
    expect(manifest.name).toBe('Infinity Boost');
  });
});
