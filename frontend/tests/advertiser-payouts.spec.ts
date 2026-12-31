import { expect, test, type Page } from '@playwright/test';
import { SCREENS, fitsTheScreen, hasNoPopUp, open } from './shop';

/** What an advertiser is paid, as Earnings of a booster: the payouts that wait with the box for the code of one, and the ones that ended. The API is
 *  mocked. What of it is in the list is in backend/tests/test_advertiser_payouts.py. */

const SELLER = {
  id: 'seller-1', discord_id: '1', discord_username: 'Bruno', discord_avatar: null, role: 'advertiser', roles: ['customer', 'advertiser'], is_guild_member: true,
  has_seen_walkthrough: true,
};
const LONG = 'Ñandúcórrêveïdîlê_Áéíóú_Çüœßõãñý';
const payout = (n: number, status: string, more: object = {}) => ({
  id: `p-${n}`, amount: 1000 + n, status, admin_name: `By ${n}`, created_at: '2126-12-20T12:00:00', sent_at: null, confirmed_at: null, expires_at: '2126-12-27T18:30:00', is_expired: false, kind: 'payout',
  kept_order_number: null, kept_order_cancelled: false, ...more,
});
const SENT = { sent_at: '2126-12-22T12:00:00' }, DONE = { confirmed_at: '2126-12-23T12:00:00' };

async function openPayouts(page: Page, said: { pending?: object[]; confirmed?: object[] }, answers: object = {}) {
  const server = await open(page, '/advertiser/earnings', { user: SELLER, answers: {
    '/advertiser/earnings': { commissions: {}, unpaid: 0, owes: 0 }, '/advertiser-payments/my-payments': () => ({ json: { pending: said.pending ?? [], confirmed: said.confirmed ?? [], total_earned: 7000 } }), ...answers,
  } });
  await expect(page.getByRole('main').getByRole('heading', { name: 'Payouts', level: 1 })).toBeVisible();
  return server;
}

const active = (page: Page) => page.getByRole('region', { name: 'Active Payouts' }), history = (page: Page) => page.getByRole('region', { name: 'Payout History' });
const button = (page: Page) => page.getByRole('main').getByRole('button', { name: 'Confirm Payout' });

test('each payout that waits says who gave it, until when its code works and what its state is', async ({ page }) => {
  await openPayouts(page, { pending: [payout(1, 'awaiting_confirmation', SENT), payout(2, 'pending'), payout(3, 'expired', SENT)] });

  await expect(active(page).getByRole('heading', { level: 2 })).toHaveText('Active Payouts');
  await expect(active(page).getByRole('listitem')).toHaveText([
    /^1,001g\s*Awaiting Confirmation\s*From By 1 · Sent Dec 22, 2126\s*Expires Dec 27, 2126, \d{2}:\d{2}\s[AP]M$/,
    /^1,002g\s*Code Ready\s*From By 2 · Started Dec 20, 2126\s*Expires Dec 27, 2126, \d{2}:\d{2}\s[AP]M$/,
    /^1,003g\s*Expired\s*From By 3 · Sent Dec 22, 2126\s*Its gold was sent\. Ask an admin for a new code\.$/,
  ]);
  for (const [name, colour] of [['Awaiting Confirmation', 'yellow'], ['Code Ready', 'blue'], ['Expired', 'red']]) {
    await expect(active(page).getByText(name, { exact: true })).toHaveClass(new RegExp(`bg-${colour}-500/20 text-${colour}-400`));
  }
});

test('there is nowhere to write a code when nothing waits for one', async ({ page }) => {
  for (const pending of [[], [payout(1, 'expired', SENT)]]) {
    await openPayouts(page, { pending });
    await expect(active(page)).toHaveCount(pending.length);
    await expect(history(page).getByRole('heading', { name: 'No Payouts Yet' })).toBeVisible();
    await expect(button(page)).toHaveCount(0);
  }
  await openPayouts(page, { pending: [payout(1, 'pending')] });  // an admin can give the code before they say that they sent it
  await expect(button(page)).toBeVisible();
});

test('a payout that is confirmed says its gold, and a wrong code says why next to its box', async ({ page }) => {
  const said = { pending: [payout(1, 'awaiting_confirmation', SENT)], confirmed: [] as object[] };
  await openPayouts(page, said, { 'POST /advertiser-payments/confirm': ({ payment_code }: { payment_code: string }) => {
    if (payment_code !== 'PAY-RIGHT') return { status: 404, json: { detail: 'Invalid payout code' } };
    said.confirmed = said.pending.splice(0).map((one) => ({ ...one, status: 'confirmed', ...DONE }));
    return { json: { amount: 1001 } };
  } });
  const code = active(page).getByLabel(/^Payout Code/), popup = page.locator('[data-sonner-toast]');
  await expect(code).toHaveAttribute('aria-required', 'true');
  await code.fill('pay-wrong');
  await button(page).click();
  await expect(active(page).getByRole('alert')).toHaveText('Invalid payout code');
  await hasNoPopUp(page);

  await code.fill('pay-right');
  await button(page).click();
  await expect(popup).toHaveText(/^\s*Payout of 1,001g confirmed\s*$/);
  await expect(active(page)).toHaveCount(0);
  await expect(history(page).getByRole('listitem')).toHaveText([/^\+1,001g\s*from By 1\s*Confirmed Dec 23, 2126$/]);
});

for (const [size, viewport] of Object.entries({ ...SCREENS, 'a tablet': { width: 768, height: 1024 } })) {
  test(`the history says what each one was, and nobody confirmed what was kept or paid back, on ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openPayouts(page, { confirmed: [
      payout(1, 'confirmed', { ...DONE, admin_name: LONG }), payout(2, 'confirmed', { ...DONE, kind: 'kept', kept_order_number: 'WOW-0012', kept_order_cancelled: true }),
      payout(3, 'confirmed', { ...DONE, kind: 'paid_back', amount: -5000 }), payout(4, 'confirmed', { ...DONE, kind: 'paid_back', amount: -2000, kept_order_number: 'WOW-0014' }),
    ] });

    await expect(history(page).getByRole('listitem')).toHaveText([
      new RegExp(`^\\+1,001g\\s*from ${LONG}\\s*Confirmed Dec 23, 2126$`), /^\+1,002g\s*kept from WOW-0012, which was cancelled\s*Dec 23, 2126$/,
      /^−5,000g\s*paid back\s*Dec 23, 2126$/, /^−2,000g\s*paid back, kept from WOW-0014\s*Dec 23, 2126$/,
    ]);
    await expect(page.getByText(/Total Confirmed Payouts|7,000g/)).toHaveCount(0);  // the one of My Orders counts what they kept too
    expect(await fitsTheScreen(page)).toBe(true);
    expect(await page.getByRole('main').evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(true);
  });
}
