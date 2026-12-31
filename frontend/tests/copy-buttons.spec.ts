import { expect, test, type Page } from '@playwright/test';
import { ORDER, open } from './team-page';

/** Every Copy button says what the browser answered: it said "Copied!" also when nothing was copied. The card of the friends is in
 *  friend-reward.spec.ts. The API is mocked. */

const at = ORDER.created_at;
const TIER = { name: 'Bronze', commission_rate: 0.05, min_referrals: 0, discount: 0, perks: [] };
const AFFILIATE = {
  id: 'aff-1', referral_code: 'ANA1', custom_code: null, active_code: 'ANA1', tier: 'bronze', tier_info: TIER, next_tier: null, total_referrals: 0,
  successful_referrals: 0, total_gold_generated: 0, total_earnings: 0, available_balance: 0, lifetime_payouts: 0, is_active: true,
  is_verified: false, referral_link: '/?ref=ANA1',
};
const EARNING = {
  id: 'seller-1', discord_username: 'Seller', completed_orders: 2, total_earnings: 8000, total_paid: 0, unpaid: 8000, unpaid_order_ids: [], waiting: 8000, waiting_order_ids: [],
};
const PAYOUT = {
  id: 'pay-1', amount: 8000, status: 'awaiting_confirmation', admin_id: 'admin-1', admin_name: 'Boss', created_at: at, sent_at: at, confirmed_at: null,
  expires_at: '2126-12-27T18:30:00', order_ids: [], order_numbers: [], orders: [], wrong_amount: null, payment_code: null, notes: null,
};

/** Answers a POST of the API, which the others do not. */
const answer = (page: Page, path: string, json: object) => async () => {
  await page.route((url) => url.origin === 'http://localhost:8000' && url.pathname === path,
    (route) => (route.request().method() === 'POST' ? route.fulfill({ json }) : route.fallback()));
};

const advertiserPays = {
  '/admin/advertiser-earnings': { advertisers: [EARNING] },
  '/advertiser-payments/open': { payments: [{ ...PAYOUT, advertiser_id: 'seller-1', advertiser_name: 'Seller' }], total: 1 },
  '/advertiser-payments/pay-1/code': { payment_code: 'ADV-VIEW42', expires_at: PAYOUT.expires_at },
};

const PLACES: { what: string; copied: string; said: string; show: (page: Page) => Promise<unknown>; button?: string }[] = [
  {
    what: 'the link of an affiliate', copied: '/?ref=ANA1', said: 'Link copied', button: 'Copy',
    show: (page) => open(page, 'customer', '/affiliate', { answers: { '/marketing/affiliate/me': {
      enrolled: true, affiliate: AFFILIATE, recent_earnings: [], referrals: [], pending_earnings: 0, confirmed_earnings: 0, conversion_rate: 0,
    } } }),
  },
  {
    what: 'the new code of an advertiser', copied: 'ADV-TEST42', said: 'Code copied',
    show: async (page) => {
      await open(page, 'admin', '/admin/payments/advertiser', {
        answers: advertiserPays, before: answer(page, '/advertiser-payments/initiate', { payment_code: 'ADV-TEST42' }),
      });
      await page.getByRole('button', { name: 'Pay Now' }).click();
      await page.getByRole('button', { name: 'Generate Code' }).click();
    },
  },
  {
    what: 'the code of a payout to an advertiser', copied: 'ADV-VIEW42', said: 'Code copied',
    show: async (page) => {
      await open(page, 'admin', '/admin/payments/advertiser', { answers: advertiserPays });
      await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click();
      await page.getByRole('button', { name: 'View Code' }).click();
    },
  },
  {
    what: 'the code of a payout to a booster', copied: 'PAY-VIEW42', said: 'Code copied',
    show: async (page) => {
      await open(page, 'admin', '/admin/payments/booster', { answers: {
        '/admin/booster-earnings': { orders: [], booster_totals: [] }, '/booster-payments/queue': { queue: [], active_payments: [{ ...PAYOUT, booster_id: 'booster-1', booster_name: 'Ana' }] },
        '/booster-payments/pay-1/code': { payment_code: 'PAY-VIEW42', expires_at: PAYOUT.expires_at },
      } });
      await page.getByRole('region', { name: 'Active Payouts' }).getByRole('button', { name: 'Manage' }).click();
      await page.getByRole('button', { name: 'View Code' }).click();
    },
  },
  {
    what: 'the key of a partner', copied: 'ib_key_42', said: 'Key copied',
    show: async (page) => {
      await open(page, 'admin', '/admin/system/partners', { before: answer(page, '/admin/partners', { id: 'p-1', name: 'Guild', api_key: 'ib_key_42' }) });
      await page.getByRole('button', { name: /Create|Add|New/ }).first().click();
      const form = page.getByRole('dialog', { name: 'Create API Partner' });
      await form.getByPlaceholder('e.g., Community XYZ').fill('Guild');
      await form.getByRole('button', { name: /Create/ }).click();
    },
  },
];

const copy = (page: Page, button = 'Copy to clipboard') => page.getByRole('button', { name: button, exact: true });
const NO = 'Your browser does not let the page copy it';

for (const { what, copied, said, show, button } of PLACES) {
  test(`${what} is copied, and it says so`, async ({ page, context }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await show(page);
    await copy(page, button).click();

    await expect(page.getByText(said, { exact: true })).toBeVisible();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(copied);
    await expect(page.getByText(NO)).toHaveCount(0);
  });

  test(`${what} was not copied, and it does not say that it was`, async ({ page }) => {
    // The browser can refuse it, and without https there is no clipboard at all.
    await page.addInitScript(() => Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: () => Promise.reject(new DOMException('Write permission denied.', 'NotAllowedError')) },
    }));
    await show(page);
    await copy(page, button).click();

    await expect(page.getByText(NO)).toBeVisible();
    await expect(page.getByText(/copied/i)).toHaveCount(0);
    await expect(page.locator('.lucide-check.text-green-400')).toHaveCount(0);
  });
}
