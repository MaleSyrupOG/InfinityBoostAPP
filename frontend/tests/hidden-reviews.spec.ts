import { expect, test, type Page } from '@playwright/test';
import { ADMIN, LONG } from './panel-lists-data';
import { fitsTheScreen, isOnTheScreen, open } from './shop';

/** An admin hides a review and shows it again, with a question before. The list says which ones are hidden and who did it. The API is mocked. */

const review = (n: number, more: object = {}) => ({
  id: `review-${n}`, order_id: `00000000-0000-4000-8000-00000000000${n}`, order_number: `WOW-000${n}`, customer_id: 'user-1', customer_name: 'Zoë', customer_avatar: null,
  booster_id: 'booster-1', booster_name: 'Bea', booster_avatar: null, team_size: 1, service_name: 'Mythic+ 10', rating: n, communication_rating: null, speed_rating: null,
  skill_rating: null, would_recommend: null, comment: `Opinion number ${n}`, is_public: true, hidden: null as object | null, created_at: '2026-12-20T10:00:00', updated_at: null, ...more,
});

/** The page with these reviews, which the API changes as it is asked to. `refuses`: why it does not. `answers`: of the other pages. */
async function reviews(page: Page, rows: ReturnType<typeof review>[], refuses?: string, path = '/admin/people/reviews', answers = {}) {
  const change = (row: ReturnType<typeof review>) => (body: { is_hidden: boolean }) => {
    if (refuses) return { status: 403, json: { detail: refuses } };
    row.hidden = body.is_hidden ? { by: 'Áña', at: '2026-12-30T10:00:00' } : null;
    return { json: { id: row.id, hidden: row.hidden } };
  };
  return open(page, path, { user: ADMIN, answers: {
    ...answers,
    '/admin/reviews': () => {
      const shown = rows.filter(({ hidden }) => !hidden);
      return { json: { reviews: rows, total: rows.length, stats: {
        total_reviews: rows.length, average_rating: shown.length ? 5 : null, average_communication: null, average_speed: null, average_skill: null, recommend_rate: null,
        rating_distribution: Object.fromEntries([1, 2, 3, 4, 5].map((stars) => [stars, shown.filter(({ rating }) => rating === stars).length])),
      } } };
    },
    ...Object.fromEntries(rows.map((row) => [`PUT /admin/reviews/${row.id}/hidden`, change(row)])),
  } });
}

const row = (page: Page, n: number) => page.getByRole('main').getByText(`Opinion number ${n}`).locator('xpath=ancestor::div[contains(@class, "cursor-pointer")]');
const panel = (page: Page) => page.getByRole('dialog', { name: 'Review Detail' });
const question = (page: Page) => page.getByRole('alertdialog');
const changes = (asked: { method: string; path: string; body: any }[]) => asked.filter(({ method }) => method === 'PUT').map(({ path, body }) => [path, body]);

test('a review is hidden after a question, says who did it, and is shown again the same way', async ({ page }) => {
  const { asked } = await reviews(page, [review(5), review(1)]);
  await expect(row(page, 1).getByText('Public', { exact: true })).toBeVisible();
  await expect(page.getByText('Hidden', { exact: true })).toHaveCount(0);

  await row(page, 1).click();
  await panel(page).getByRole('button', { name: 'Hide Review' }).click();
  await expect(question(page)).toContainText('Hide this review?');
  await expect(question(page)).toContainText('Nobody reads it in Home nor in the profile of Bea, and it does not count in their average. Zoë still reads it as theirs. You can show it again.');
  await question(page).getByRole('button', { name: 'Cancel' }).click();
  expect(changes(asked)).toEqual([]);

  await panel(page).getByRole('button', { name: 'Hide Review' }).click();
  await question(page).getByRole('button', { name: 'Hide Review' }).click();
  await expect(question(page)).toHaveCount(0);
  await expect(panel(page)).toContainText(/Hidden\s*by Áña, Dec 30, 2026/);
  expect(changes(asked)).toEqual([['/admin/reviews/review-1/hidden', { is_hidden: true }]]);
  await panel(page).getByRole('button', { name: 'Close panel' }).click();
  await expect(row(page, 1).getByText('Hidden', { exact: true })).toBeVisible();
  await expect(row(page, 1).getByText('Public', { exact: true })).toHaveCount(0);
  await expect(row(page, 5).getByText('Public', { exact: true })).toBeVisible();

  await row(page, 1).click();
  await panel(page).getByRole('button', { name: 'Show Review' }).click();
  await expect(question(page)).toContainText('Show this review again?');
  await expect(question(page)).toContainText('Anybody can read it again in Home and in the profile of Bea, and it counts in their average.');
  await question(page).getByRole('button', { name: 'Show Review' }).click();
  await expect(panel(page).getByText('Public', { exact: true })).toBeVisible();
  await expect(panel(page)).not.toContainText('Áña');
  expect(changes(asked)[1]).toEqual(['/admin/reviews/review-1/hidden', { is_hidden: false }]);
});

test('Home says it at once, without opening the website again', async ({ page }) => {
  const rows = [review(5), review(1)], shown = () => rows.filter(({ hidden }) => !hidden);
  await reviews(page, rows, undefined, '/', {
    '/customer/reviews': () => ({ json: shown() }),
    '/customer/boosters': () => ({ json: [{
      id: 'booster-1', discord_username: 'Bea', discord_avatar: null, booster_bio: null, booster_specialties: [], badges: [], is_available: true, total_completed: 2,
      average_rating: shown().reduce((sum, { rating }) => sum + rating, 0) / shown().length,
    }] }),
  });
  const said = page.getByRole('region', { name: 'Reviews' }).getByRole('listitem'), card = page.getByRole('link', { name: /Bea/ }).filter({ hasText: 'completed' });
  await expect(said).toHaveCount(2);
  await expect(card).toContainText('3.0');

  await page.getByRole('banner').getByRole('link', { name: 'Admin', exact: true }).click();
  await page.getByRole('link', { name: 'Reviews', exact: true }).click();
  await row(page, 1).click();
  await panel(page).getByRole('button', { name: 'Hide Review' }).click();
  await question(page).getByRole('button', { name: 'Hide Review' }).click();
  await expect(panel(page)).toContainText('Hidden');
  await panel(page).getByRole('button', { name: 'Close panel' }).click();
  await page.getByRole('link', { name: 'View website' }).click();

  await expect(said).toHaveCount(1);
  await expect(said).toContainText('Opinion number 5');
  await expect(card).toContainText('5.0');
});

test('what the question says is true of a private one, of a team and of one without a booster', async ({ page }) => {
  await reviews(page, [
    review(1, { is_public: false }), review(2, { team_size: 3 }), review(3, { booster_id: null, booster_name: null }),
    review(4, { is_public: false, hidden: { by: 'Boss', at: '2026-12-30T10:00:00' } }), review(5, { comment: null, hidden: { by: 'Boss', at: '2026-12-30T10:00:00' } }),
  ]);
  for (const [n, says] of [
    [1, 'Its customer left it private, so nobody reads it now, and it does not count in the average of Bea. Zoë still reads it as theirs. You can show it again.'],
    [2, 'Nobody reads it in Home nor in the profiles of the team of 3, and it does not count in their averages. Zoë still reads it as theirs. You can show it again.'],
    [3, 'Nobody reads it in Home. Zoë still reads it as theirs. You can show it again.'],
    [4, 'Its customer left it private, so nobody reads it now, and it counts in the average of Bea.'],
    [5, 'Anybody can read it again in the profile of Bea, and it counts in their average.'],  // without a text it was never in Home
  ] as const) {
    await page.getByRole('main').getByRole('link', { name: `WOW-000${n}` }).locator('xpath=ancestor::div[contains(@class, "cursor-pointer")]').click({ position: { x: 5, y: 5 } });
    await panel(page).getByRole('button', { name: n > 3 ? 'Show Review' : 'Hide Review' }).click();
    await expect(question(page).locator('#confirm-action-message')).toHaveText(says);
    await page.keyboard.press('Escape');
    await page.keyboard.press('Escape');
    await expect(panel(page)).toHaveCount(0);
  }
});

test('who did the order reads that another admin does it, where the button would be', async ({ page }) => {
  await reviews(page, [review(1, { is_about_them: true }), review(2, { is_about_them: false })]);
  await row(page, 1).click();
  await expect(panel(page)).toContainText('You did this order, or led it, so another admin hides its review or shows it again.');
  await expect(panel(page).getByRole('button', { name: /^(Hide|Show) Review$/ })).toHaveCount(0);
  await panel(page).getByRole('button', { name: 'Close panel' }).click();

  await row(page, 2).click();
  await expect(panel(page).getByRole('button', { name: 'Hide Review' })).toBeVisible();
  await expect(panel(page)).not.toContainText('another admin');
});

test('a refusal says why, and the review stays as it was', async ({ page }) => {
  await reviews(page, [review(1)], 'Your admin account has no permission to manage orders.');
  await row(page, 1).click();
  await panel(page).getByRole('button', { name: 'Hide Review' }).click();
  await question(page).getByRole('button', { name: 'Hide Review' }).click();

  await expect(page.getByText('has no permission to manage orders')).toBeVisible();
  await expect(panel(page).getByText('Public', { exact: true })).toBeVisible();
});

test('the bars are of the ones that count, and with none of them there are no numbers', async ({ page }) => {
  const rows = [review(5), review(1), review(1, { id: 'review-9', comment: 'Opinion number 9', hidden: { by: 'Boss', at: '2026-12-30T10:00:00' } })];
  await reviews(page, rows);
  const bars = page.locator('.card').filter({ has: page.getByRole('heading', { name: 'Rating Distribution' }) }).locator('.bg-wow-gold');

  await expect(bars).toHaveCount(5);
  await expect.poll(() => bars.evaluateAll((all) => all.map((bar) => (bar as HTMLElement).style.width))).toEqual(['50%', '0%', '0%', '0%', '50%']);

  for (const one of rows) one.hidden = { by: 'Boss', at: '2026-12-30T10:00:00' };
  await page.reload();
  await expect.poll(() => bars.evaluateAll((all) => all.map((bar) => (bar as HTMLElement).style.width))).toEqual(['0%', '0%', '0%', '0%', '0%']);
  await expect(page.getByRole('main')).not.toContainText('NaN');
});

for (const width of [390, 768, 1366]) {
  test(`with long names all of it fits at ${width} px, and the button is on the screen`, async ({ page }) => {
    await page.setViewportSize({ width, height: 700 });
    await reviews(page, [review(1, { customer_name: LONG, booster_name: LONG, comment: `Opinion number 1 ${'ñandú '.repeat(80)}`, hidden: { by: LONG, at: '2026-12-30T10:00:00' } })]);

    await page.getByRole('main').getByText('Opinion number 1').click();
    await isOnTheScreen(panel(page).getByRole('button', { name: 'Show Review' }));
    expect(await fitsTheScreen(page)).toBe(true);
    expect(await panel(page).evaluate((dialog) => [...dialog.querySelectorAll('div')].some((one) => one.scrollWidth > one.clientWidth + 1 && getComputedStyle(one).overflowX !== 'visible'))).toBe(false);
    await panel(page).getByRole('button', { name: 'Show Review' }).click();
    await isOnTheScreen(question(page).getByRole('button', { name: 'Show Review' }));
  });
}
