import { expect, test, type Page } from '@playwright/test';
import { ADMIN, manyOfEach } from './panel-lists-data';
import { ORDER, SCREENS, fitsTheScreen, open } from './shop';

/** The bell is on every page. A notice can have any text, because it says what somebody wrote, and what fails in the bell stays in it. */

const notice = (id: string, message: unknown) => ({
  id, type: 'progress_update', title: 'Update on WOW-0001', message, order_id: 'o-1', order_number: 'WOW-0001', url: null, is_read: false, created_at: '2026-12-26T18:30:00',
});
const bell = (page: Page) => page.getByRole('banner').getByRole('button', { name: 'Notifications' });
const answers = (...notifications: object[]) => ({
  'GET /orders/': { orders: [ORDER], total: 1, page: 1, page_size: 25 },
  '/notifications': { notifications, total: notifications.length }, '/notifications/unread-count': { unread_count: notifications.length },
});

test('a notice with a time that is no date is read as it was written, next to the others', async ({ page }) => {
  await open(page, '/dashboard', { answers: answers(notice('n-1', 'Order WOW-0001: <t:99999999999999:f>'), notice('n-2', 'Order WOW-0001: the first boss')) });

  await bell(page).click();

  await expect(page.getByText('Order WOW-0001: <t:99999999999999:f>')).toBeVisible();
  await expect(page.getByText('Order WOW-0001: the first boss')).toBeVisible();
  await expect(page.getByText('Something went wrong')).toHaveCount(0);
});

test('when the bell fails the page stays', async ({ page }) => {
  await open(page, '/dashboard', { answers: answers(notice('n-1', null)) });
  await expect(page.getByText(ORDER.order_number).first()).toBeVisible();

  await bell(page).click();

  const failed = page.getByRole('alert').filter({ hasText: "We couldn't load your notifications." });
  await expect(failed).toBeVisible();
  await expect(page.getByText(ORDER.order_number).first()).toBeVisible();
  await expect(page.getByText('Something went wrong')).toHaveCount(0);
  await failed.getByRole('button', { name: 'Try again' }).click();
  await expect(bell(page)).toBeVisible();
  await expect(bell(page)).toHaveText('1');  // how many are waiting to be read
  await expect(failed).toHaveCount(0);
});

for (const [size, viewport] of Object.entries(SCREENS)) {
  test(`what the bell says when it fails fits in the header of a page and of a panel, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    for (const path of ['/dashboard', '/admin/orders']) {
      await page.unrouteAll();
      await open(page, path, { user: ADMIN, answers: { ...manyOfEach().answers, ...answers(notice('n-1', null)) } });
      await bell(page).click();
      const failed = page.getByRole('alert').filter({ hasText: "We couldn't load your notifications." });
      await expect(failed).toBeVisible();

      const header = (await page.getByRole('banner').boundingBox())!, words = (await failed.boundingBox())!;
      expect(words.y, path).toBeGreaterThanOrEqual(header.y);
      expect(words.y + words.height, path).toBeLessThanOrEqual(header.y + header.height);
      expect(await fitsTheScreen(page), path).toBe(true);
    }
  });
}
