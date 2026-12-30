import { expect, test, type Page } from '@playwright/test';

/** What people write is shown as they wrote it, and what looks like HTML in it is only text. The API gives it without the codes
 *  of HTML (backend/tests/test_as_written.py), so nothing but React stands between it and the page. The API is mocked. */

const TAGS = `<script>window.ran = 1</script> <img src="x" onerror="window.ran = 1">`;
const WROTE = `I'd pay & wait: ${TAGS}`;
const APPLICANT = {
  id: 'application-1', discord_id: '900000000000000090', discord_username: "o'neill & co", discord_message_id: null, character_name: 'Thrall',
  character_realm: "Mal'Ganis", region: 'EU', status: 'rejected', reviewed_by: 'boss-1', reviewed_at: '2026-12-28T10:00:00',
  admin_notes: `Notes: ${WROTE}`, created_at: '2026-12-27T10:00:00', updated_at: '2026-12-28T10:00:00',
};
const LINK = 'https://raider.io/characters/eu/malganis/Thrall?a=1&b=2';
const REVIEW = {
  id: 'review-1', order_id: 'order-001', order_number: 'WOW-0100', customer_id: 'user-001', customer_name: 'Customer', customer_avatar: null,
  booster_id: 'booster-1', booster_name: 'Booster', booster_avatar: null, team_size: 1, service_name: `[Custom] ${WROTE}`.slice(0, 59), rating: 5,
  communication_rating: 5, speed_rating: 5, skill_rating: 5, would_recommend: true, comment: WROTE, is_public: true,
  created_at: '2026-12-28T10:00:00', updated_at: null, is_verified: true,
};
const ORDER = {
  id: 'order-001', order_number: 'WOW-0100', verification_code: null, status: 'pending', total_gold: 0, needs_price: true, gold_paid: 0,
  character_name: 'Arthas', character_realm: 'Silvermoon', character_class: null, faction: 'alliance', region: 'eu', customer_id: 'user-001',
  booster_id: null, advertiser_id: null, service_id: null, service_name: REVIEW.service_name, selected_options: null,
  notes: `Custom Request: ${WROTE}`, discord_channel_id: null, created_at: '2026-12-26T18:30:00', updated_at: '2026-12-26T18:30:00',
  completed_at: null, payment_submitted_at: null, payment_rejection_reason: null, roll_ends_at: null, roll_count: 0, assembly_status: null,
  required_boosters: 1,
};
const COUNTS = { pending: 0, reviewing: 0, approved: 0, rejected: 1, total: 1 };
const ANSWERS: Record<string, unknown> = {
  '/auth/me': {
    id: 'user-001', discord_id: '900000000000000004', discord_username: 'Boss', discord_avatar: null, role: 'admin',
    roles: ['customer', 'admin'], is_owner: true, is_guild_member: true, has_seen_walkthrough: true,
  },
  '/admin/booster-applications': [{
    ...APPLICANT, experience_description: WROTE, specialties: ['raid'], hours_per_week: 10, raiderio_url: LINK, warcraftlogs_url: null,
    payment_preference: 'trade',
  }],
  '/admin/advertiser-applications': [{
    ...APPLICANT, id: 'application-2', experience_level: 'some', languages: ["Gaeilge (it's Irish)"], availability: '10-20', previous_communities: WROTE,
    why_join: `Because: ${WROTE}`,
  }],
  '/admin/booster-applications/stats': COUNTS, '/admin/advertiser-applications/stats': COUNTS,
  '/admin/reviews': { reviews: [REVIEW], stats: null }, '/orders/lookup/WOW-0100': ORDER,
  '/orders/': { orders: [ORDER], total: 1, page: 1, page_size: 100 },
  '/customer/boosters/booster-1': {
    id: 'booster-1', discord_username: 'Booster', discord_avatar: null, booster_bio: null, booster_specialties: [], total_completed: 1,
    average_rating: 5, is_available: true,
  },
  '/customer/boosters/booster-1/reviews': { reviews: [REVIEW], total: 1, page: 1, page_size: 10 },
};

async function open(page: Page, path: string) {
  await page.routeWebSocket('**/ws/orders', () => {});
  await page.addInitScript(() => localStorage.setItem('token', 'mock-jwt-token'));
  await page.route((url) => url.origin === 'http://localhost:8000', async (route) => {
    await route.fulfill({ json: ANSWERS[new URL(route.request().url()).pathname] ?? [] });
  });
  await page.goto(path);
}

/** The whole text can be read, and nothing of it is a part of the page. */
async function isOnlyText(page: Page, ...texts: string[]) {
  for (const text of texts) await expect(page.getByText(text).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.locator('img[src="x"]')).toHaveCount(0);
  await expect(page.getByText(/&(?:#x27|amp|lt|gt|quot);/)).toHaveCount(0);
  expect(await page.evaluate(() => (window as unknown as { ran?: number }).ran)).toBeUndefined();
}

test('an application of a booster, with its notes', async ({ page }) => {
  await open(page, '/admin/people/applications');

  await page.getByText("o'neill & co").first().click();

  await isOnlyText(page, WROTE, `Notes: ${WROTE}`, "Thrall-Mal'Ganis");
  await expect(page.getByRole('link', { name: LINK })).toHaveAttribute('href', LINK);
});

test('an application of an advertiser', async ({ page }) => {
  await open(page, '/admin/people/applications');

  const names = page.getByText("o'neill & co");
  await expect(names).toHaveCount(2);  // each table comes on its own, and the one of the advertisers is the last
  await names.last().click();

  await isOnlyText(page, `Because: ${WROTE}`, `Notes: ${WROTE}`, "Gaeilge (it's Irish)");
});

test('the request of a custom order, and its name', async ({ page }) => {
  await open(page, '/lookup?order=WOW-0100');
  await isOnlyText(page, ORDER.notes);
  await page.unrouteAll();

  await open(page, '/admin/orders');
  await isOnlyText(page, ORDER.service_name);
});

test('a review, in the panel and in the page of its booster', async ({ page }) => {
  for (const path of ['/admin/people/reviews', '/boosters/booster-1']) {
    await open(page, path);
    await isOnlyText(page, WROTE, REVIEW.service_name);
    await page.unrouteAll();
  }
});
