import { test, expect, type Page } from '@playwright/test';

async function styleOf(page: Page, tag: string, className: string, property: string) {
  return page.evaluate(([tag, className, property]) => {
    const element = document.createElement(tag);
    element.className = className;
    document.body.append(element);
    const value = getComputedStyle(element).getPropertyValue(property);
    element.remove();
    return value;
  }, [tag, className, property]);
}

test.describe('Visual foundations', () => {
  test.beforeEach(async ({ page }) => { await page.goto('/terms'); });

  test('utilities override the shared classes', async ({ page }) => {
    expect(await styleOf(page, 'input', 'input pl-9', 'padding-left')).toBe('36px');
    expect(await styleOf(page, 'button', 'btn-primary px-4', 'padding-left')).toBe('16px');
  });

  test('shared classes keep their defaults', async ({ page }) => {
    expect(await styleOf(page, 'input', 'input', 'padding-left')).toBe('16px');
    expect(await styleOf(page, 'button', 'btn-primary', 'padding-left')).toBe('20px');
  });
});
