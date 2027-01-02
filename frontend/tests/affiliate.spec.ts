import { expect, test, type Page } from '@playwright/test';
import { BUYER, fitsTheScreen, open } from './shop';

/** The affiliate program and Bring a Friend are two programs. The page of the first one says what each tier gives and asks for, as the API has it,
 *  and that it is balance for their own orders. Each one says what the other is. The API is mocked. */

const TIERS = [
  { tier: 'bronze', name: 'Bronze', min_referrals: 0, min_total_gold: 0, commission_rate: 4, color: '#CD7F32' },
  { tier: 'silver', name: 'Silver', min_referrals: 1, min_total_gold: 250_000, commission_rate: 6.5, color: '#C0C0C0' },
  { tier: 'gold', name: 'Gold', min_referrals: 30, min_total_gold: 12_345_000, commission_rate: 11, color: '#FFD700' },
];
const FRIEND = '7.5% of the first order that they make themselves, for each of you, up to 30,000g';
const CONFIG = { booster_earnings_rate: 0.65, friend_reward: FRIEND as string | null };
const ENROLLED = {
  enrolled: true, conversion_rate: 50, recent_earnings: [],
  affiliate: {
    id: 'a1', referral_code: 'PARTNER', custom_code: null, active_code: 'PARTNER', tier: 'silver', tier_info: TIERS[1], next_tier: TIERS[2], total_referrals: 4,
    successful_referrals: 2, total_gold_generated: 300_000, total_earnings: 19_500, available_balance: 7_500, owes: 0, lifetime_payouts: 0, is_active: true, is_verified: false,
    referral_link: '?ref=PARTNER',
  },
  referrals: [{ id: 'r1', customer_name: 'Zoë***', created_at: '2026-12-20T10:00:00', has_purchased: true, total_purchases: 1, total_gold_spent: 50_000 }],
};
const WHO = { 'a visitor': [null, {}], 'a customer who can join': [BUYER, { enrolled: false }], 'an affiliate': [BUYER, ENROLLED] } as const;
const show = (page: Page, who: keyof typeof WHO, config = CONFIG) => open(page, '/affiliate', {
  user: WHO[who][0], answers: { '/marketing/affiliate/tiers': { tiers: TIERS }, '/marketing/affiliate/me': WHO[who][1], '/config': config },
});
const main = (page: Page) => page.getByRole('main');
const tier = (page: Page, name: string) => page.getByRole('table', { name: 'What You Earn' }).getByRole('row').filter({ hasText: name });

for (const who of Object.keys(WHO) as (keyof typeof WHO)[]) {
  for (const width of [390, 768, 1366]) {
    test(`${who} reads what each tier gives and asks for at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      await show(page, who);

      await expect(tier(page, 'Bronze')).toContainText('4%');
      await expect(tier(page, 'Bronze')).toContainText('From the start');
      await expect(tier(page, 'Silver')).toContainText('6.5%');
      await expect(tier(page, 'Silver')).toContainText('1 customer with a completed order, and 250,000g in all their orders');
      await expect(tier(page, 'Gold')).toContainText('11%');
      await expect(tier(page, 'Gold')).toContainText('30 customers with a completed order, and 12,345,000g in all their orders');
      await expect(page.getByText('Your tier')).toHaveCount(who === 'an affiliate' ? 1 : 0);
      expect(await fitsTheScreen(page)).toBe(true);
    });
  }

  test(`${who} reads that it is balance, and nothing that does not exist`, async ({ page }) => {
    await show(page, who);
    await expect(tier(page, 'Bronze')).toBeVisible();

    await expect(main(page)).toContainText('It pays your own orders here: no gold is sent to you in the game');
    await expect(main(page)).toContainText('Your code only works before their first order. If an advertiser has booked an order for them, it is too late for your code.');
    await expect(main(page)).not.toContainText('You owe');
    // An order that a balance pays whole gives none, so it is not of every order
    await expect(main(page)).toContainText('The commission and the tiers count the gold paid for each order, after discounts and without the balance used in it.');
    await expect(main(page)).not.toContainText(/(every|each) (order|boost) that|of each order/i);
    await expect(main(page)).not.toContainText(/click|payout|weekly|monthly|dedicated|passive|real-time|minimum|earn (gold|commission)/i);
    // The words of the other program are not here, but in the line that says what it is
    const other = page.getByRole('note');
    await expect(other).toContainText(`Bring a Friend is a separate program: ${FRIEND}`);
    expect((await main(page).innerText()).replace(await other.innerText(), '')).not.toMatch(/friend|referr?al/i);
    await expect(other.getByRole('link', { name: 'My Orders' })).toHaveAttribute('href', '/dashboard');
  });
}

test('while there is no reward for a friend, the page does not send anybody to it', async ({ page }) => {
  await show(page, 'an affiliate', { ...CONFIG, friend_reward: null });
  await expect(tier(page, 'Bronze')).toBeVisible();

  await expect(page.getByText(/friend/i)).toHaveCount(0);
});

test('the numbers of an affiliate are what they earned and what is left, and where they are', async ({ page }) => {
  await show(page, 'an affiliate');

  await expect(tier(page, 'Silver')).toContainText('Your tier');
  await expect(main(page)).toContainText('You have 2 customers with a completed order, and 300,000g in all their orders.');
  await expect(main(page)).toContainText(/Earned\s*19,500g/);
  await expect(main(page)).toContainText(/Balance\s*7,500g/);
  await expect(page.getByText(/Pending Earnings|Confirmed Earnings/)).toHaveCount(0);
});

for (const [what, gold, colour] of [['gold', 7_500, 'rgb(255, 209, 0)'], ['white when there is none', 0, 'rgb(255, 255, 255)']] as const) {
  test(`what an affiliate earned and their balance are ${what}, as on every page`, async ({ page }) => {
    await open(page, '/affiliate', { answers: {
      '/marketing/affiliate/tiers': { tiers: TIERS }, '/config': CONFIG,
      '/marketing/affiliate/me': { ...ENROLLED, affiliate: { ...ENROLLED.affiliate, total_earnings: gold, available_balance: gold } },
    } });

    const figures = main(page).getByText(gold ? '7,500g' : '0g', { exact: true });
    await expect(figures).toHaveCount(2);
    for (const one of await figures.all()) await expect(one).toHaveCSS('color', colour);
  });
}

for (const width of [390, 768, 1366]) {
  test(`an affiliate who had used a commission that was taken back reads what they owe and why, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await open(page, '/affiliate', { answers: {
      '/marketing/affiliate/tiers': { tiers: TIERS }, '/config': CONFIG, '/marketing/affiliate/me': { ...ENROLLED, affiliate: { ...ENROLLED.affiliate, available_balance: 0, owes: 1_234_567 } },
    } });

    await expect(main(page).getByRole('status')).toHaveText(
      'You owe 1,234,567g in all. It comes off your next commissions. A commission that you had used was taken back, because its order was cancelled or undone.');
    await expect(main(page)).toContainText(/Balance\s*0g/);
    expect(await fitsTheScreen(page)).toBe(true);
  });
}

test('one presentation: who is signed in joins with the button that asks the visitor to sign in', async ({ page }) => {
  await page.route('https://discord.com/**', (route) => route.fulfill({ contentType: 'text/html', body: 'Discord asks' }));
  await open(page, '/affiliate', { user: null, answers: {
    '/marketing/affiliate/tiers': { tiers: TIERS }, '/config': CONFIG, '/marketing/affiliate/me': { enrolled: false }, '/auth/oauth-state': { state: 'nonce-1' },
    'POST /auth/discord': { access_token: 'token', refresh_token: 'again', user: BUYER },
  } });
  await expect(tier(page, 'Bronze')).toBeVisible();
  const read = (await main(page).innerText()).replace(/Sign in with Discord/, '');

  await main(page).getByRole('button', { name: 'Sign in with Discord' }).click();
  await expect(page).toHaveURL(/^https:\/\/discord\.com\//);
  await page.route('http://localhost:8000/auth/me', (route) => route.fulfill({ json: BUYER }));
  await page.goto('/auth/callback?code=code&state=nonce-1');

  await expect(page).toHaveURL('/affiliate');
  await expect(main(page).getByRole('button', { name: 'Become an Affiliate' })).toBeVisible();
  await expect(tier(page, 'Bronze')).toBeVisible();
  expect((await main(page).innerText()).replace(/Become an Affiliate/, '')).toBe(read);
});

test('the tiers that could not be read are not no tiers', async ({ page }) => {
  await open(page, '/affiliate', { user: null, answers: { '/marketing/affiliate/tiers': () => ({ status: 503, json: { detail: 'No' } }), '/config': CONFIG } });

  await expect(main(page).getByRole('alert')).toContainText("We couldn't load the tiers.");
});

test('an affiliate whose account could not be read is not asked to join', async ({ page }) => {
  let isBack = false;
  await open(page, '/affiliate', { answers: {
    '/marketing/affiliate/tiers': { tiers: TIERS }, '/config': CONFIG,
    '/marketing/affiliate/me': () => (isBack ? { json: ENROLLED } : { status: 503, json: { detail: 'No' } }),
  } });
  await expect(main(page).getByRole('alert')).toContainText("We couldn't load your affiliate account.");
  await expect(page.getByRole('button', { name: 'Become an Affiliate' })).toHaveCount(0);
  expect(await fitsTheScreen(page)).toBe(true);

  isBack = true;
  await main(page).getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByRole('heading', { name: 'Affiliate Dashboard' })).toBeVisible();
});

test('who cannot join reads why', async ({ page }) => {
  await open(page, '/affiliate', { answers: {
    '/marketing/affiliate/tiers': { tiers: TIERS }, '/config': CONFIG, '/marketing/affiliate/me': { enrolled: false },
    'POST /marketing/affiliate/enroll': () => ({ status: 400, json: { detail: 'Already enrolled as affiliate' } }),
  } });

  await page.getByRole('button', { name: 'Become an Affiliate' }).click();

  await expect(page.getByText('Already enrolled as affiliate')).toBeVisible();
});

test('Bring a Friend says what the affiliate program is', async ({ page }) => {
  await open(page, '/dashboard', { answers: {
    '/customer/referral': {
      referral_code: 'ANASCODE', link: 'https://boost.test/?ref=ANASCODE', reward: FRIEND, how_it_works: 'It goes to your milestone balance.', total_referrals: 0, total_reward: 0,
      referrals: [], used: null, can_use_code: false,
    },
  } });
  const card = page.getByRole('region', { name: 'Bring a Friend' });

  await expect(card).toContainText('The affiliate program is a separate one: you earn a commission on the orders that your customers make themselves, as balance for your own. Its code only works before their first order too.');
  await expect(card.getByRole('link', { name: 'affiliate program' })).toHaveAttribute('href', '/affiliate');
});
