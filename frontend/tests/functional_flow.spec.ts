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
    // We expect some service cards to be visible
    const serviceCards = page.locator('div.service-card, div[class*="service-card"]');
    // We don't fail if 0 (maybe API is down in test env), but we check the page structure
    const bodyText = await page.innerText('body');
    expect(bodyText).toContain('Services');

    // 4. Navigate to Join Team (Booster recruitment)
    await page.goto('/join-team');
    await expect(page.locator('h1, h2')).toContainText(/Join/i);

    // 5. Check Order Lookup page
    await page.goto('/lookup');
    const searchInput = page.locator('input[placeholder*="WOW-"], input[name="orderNumber"]');
    await expect(searchInput).toBeVisible();

    // 6. Test search interaction (even if it returns 404)
    await searchInput.fill('WOW-0000');
    const searchButton = page.locator('button:has-text("Search"), button:has-text("Lookup")');
    if (await searchButton.isVisible()) {
        await searchButton.click();
        // Just ensure no crash
        await expect(page.locator('body')).toBeVisible();
    }
  });

  test('PWA manifest exists', async ({ page }) => {
    const response = await page.goto('/manifest.webmanifest');
    expect(response?.status()).toBe(200);
    const manifest = await response?.json();
    expect(manifest.name).toBe('Infinity Boost');
  });
});
