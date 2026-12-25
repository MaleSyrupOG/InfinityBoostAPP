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

  test('fonts are served by the app', async ({ page }) => {
    const external: string[] = [];
    page.on('request', request => {
      if (/fonts\.(googleapis|gstatic)\.com/.test(request.url())) external.push(request.url());
    });
    await page.reload();
    const loaded = await page.evaluate(async () => {
      const faces = await Promise.all(
        ['Cinzel Variable', 'Inter Variable'].map(name => document.fonts.load(`700 16px "${name}"`)));
      return faces.map(face => face.length > 0);
    });
    expect(loaded).toEqual([true, true]);
    expect(external).toEqual([]);
    expect(await styleOf(page, 'h1', '', 'font-family')).toContain('Cinzel Variable');
  });

  test('secondary text meets WCAG AA on both surfaces', async ({ page }) => {
    const ratios = await page.evaluate(() => {
      const context = document.createElement('canvas').getContext('2d')!;
      const luminance = (name: string) => {
        context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        context.fillRect(0, 0, 1, 1);
        const [r, g, b] = [...context.getImageData(0, 0, 1, 1).data].slice(0, 3)
          .map(v => v / 255).map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const text = luminance('--color-gray-500') + 0.05;
      return ['--color-wow-card', '--color-wow-accent'].map(name => text / (luminance(name) + 0.05));
    });
    for (const ratio of ratios) expect(ratio).toBeGreaterThanOrEqual(4.5);
  });

  test('zoom is allowed and reduced motion is respected', async ({ page }) => {
    await expect(page.locator('meta[name=viewport]')).toHaveAttribute('content', 'width=device-width, initial-scale=1.0');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const duration = await styleOf(page, 'div', 'animate-marquee', 'animation-duration');
    expect(parseFloat(duration)).toBeLessThan(0.01);
  });
});
